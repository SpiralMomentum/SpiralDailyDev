import json
import os
import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from hub import engine, runner, slack, store, tokens
from hub.contract import AmbiguousPublish, Channel, ChannelError, EnvKey, Published

PAST = "2020-01-01T00:00:00+00:00"


def later(minutes):
    return datetime.now(timezone.utc) + timedelta(minutes=minutes)


class Base(unittest.TestCase):
    environ = {"MKT_FAKE": "t"}

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.calls, self.outcomes = [], {}
        ch = Channel(id="fake", label="Fake", types={"text": (0, 0)}, text_max=99, env=(EnvKey("MKT_FAKE", "x"),),
                     publish=self.fake_publish)
        self.sent = mock.Mock(return_value=True)
        env = {"MKT_STATE_DIR": str(self.root / "state"), **self.environ}
        for p in (mock.patch.dict(os.environ, env),
                  mock.patch.object(engine, "get_channel", return_value=ch),
                  mock.patch.object(runner, "get_channel", return_value=ch),
                  mock.patch.object(runner, "read_env", lambda: {k: v for k, v in os.environ.items() if k == "MKT_FAKE"}),
                  mock.patch.object(engine, "read_env", lambda: {}),
                  mock.patch.object(tokens, "alert_expiring", return_value=[]),
                  mock.patch.object(slack, "notify_once", self.sent)):
            p.start()
            self.addCleanup(p.stop)

    def fake_publish(self, env, post):
        self.calls.append(post["id"])
        out = self.outcomes.get(post["text"], Published("m", "https://p"))
        if isinstance(out, BaseException):
            raise out
        return out

    def approved(self, text="hi", at=PAST):
        p = store.create(app="a", channel="fake", type="text", text=text, scheduled_at=at)
        engine.submit(p["id"])
        return engine.approve(p["id"], "me", store.content_key(p))["id"]

    def status(self, pid):
        return store.get(pid)["status"]


class RunDue(Base):
    def test_publishes_due_only_and_clears_claim(self):
        a, b = self.approved("a"), self.approved("b", "2099-01-01T00:00:00+00:00")
        out, code = runner.run_due()
        self.assertEqual((code, self.calls, self.status(a), self.status(b)), (0, [a], "published", "approved"))
        self.assertEqual(list((self.root / "state/claims").iterdir()), [])
        self.assertIn("https://p", self.sent.call_args.args[2])

    def test_limit(self):
        for t in "abc":
            self.approved(t)
        runner.run_due(limit=2)
        self.assertEqual(len(self.calls), 2)

    def test_store_error_and_unexpected_error_do_not_stop_others(self):
        a, b, c = self.approved("a"), self.approved("b"), self.approved("c")
        real = engine.publish

        def flaky(pid, env):
            if pid == a:
                raise store.StoreError("막힘")
            if pid == b:
                raise RuntimeError("boom")
            return real(pid, env)
        with mock.patch.object(engine, "publish", flaky):
            out, code = runner.run_due()
        self.assertEqual({r["id"]: r["status"] for r in out["results"]}, {a: "blocked", b: "error", c: "published"})
        self.assertEqual(code, 1)

    def test_dry_run_changes_nothing(self):
        pid = self.approved()
        before = store.get(pid)
        out, _ = runner.run_due(dry_run=True)
        self.assertEqual([r["id"] for r in out["due"]], [pid])
        self.assertEqual((store.get(pid), self.calls, self.sent.called), (before, [], False))

    def test_second_runner_skips(self):
        self.approved()
        with runner.single_run():
            out, _ = runner.run_due()
        self.assertIn("skipped", out)
        self.assertEqual(self.calls, [])


class Retry(Base):
    def test_transient_backoff_then_gives_up(self):
        pid = self.approved("t")
        self.outcomes["t"] = ChannelError("busy", transient=True)
        runner.run_due()
        for n, minutes in enumerate((1, 2, 4, 8), 1):
            failed = store.get(pid)
            base = store.parse_time(failed["error"]["at"])
            self.assertEqual(runner.retry_at(failed), base + timedelta(minutes=minutes))
            runner.run_due(now=base + timedelta(minutes=minutes, seconds=-1))
            self.assertEqual(len(self.calls), n)
            runner.run_due(now=base + timedelta(minutes=minutes))
            self.assertEqual(len(self.calls), n + 1)
        self.assertIsNone(runner.retry_at(store.get(pid)))
        runner.run_due(now=later(999))
        self.assertEqual(len(self.calls), 5)

    def test_not_retried(self):
        self.outcomes.update(amb=AmbiguousPublish("?", transient=True), perm=ChannelError("no"))
        amb, perm = self.approved("amb"), self.approved("perm")
        runner.run_due()
        runner.run_due(now=later(999))
        self.assertEqual((self.status(amb), self.status(perm), len(self.calls)), ("needs_check", "failed", 2))

    def test_invalid_approval_not_retried(self):
        self.outcomes["t"] = ChannelError("busy", transient=True)
        pid = self.approved("t")
        runner.run_due()
        self.assertIsNone(runner.retry_at({**store.get(pid), "text": "x"}))
        self.assertIsNone(runner.retry_at({**store.get(pid), "scheduled_at": None}))


class Stale(Base):
    def test_publishing_over_30_minutes(self):
        pid = self.approved()
        store.transition(pid, "publishing")
        runner.run_due(now=later(29))
        self.assertEqual(self.status(pid), "publishing")
        out, code = runner.run_due(now=later(31))
        self.assertEqual((self.status(pid), code, self.calls), ("needs_check", 1, []))
        self.assertIn("확인 필요", self.sent.call_args.args[2])

    def test_leftover_claim_on_approved_post_is_never_published(self):
        pid = self.approved()
        runner.write_claim(pid)
        out, _ = runner.run_due()
        self.assertEqual((out["results"][0]["status"], self.status(pid)), ("claimed", "approved"))
        runner.run_due(now=later(31))
        self.assertEqual((self.status(pid), self.calls), ("needs_check", []))
        self.assertFalse(runner.claim_path(pid).exists())


class Worker(Base):
    def test_continues_after_error(self):
        waits = []
        with mock.patch.object(runner, "run_due", side_effect=[RuntimeError("x"), ({}, 0)]):
            self.assertEqual(runner.worker(60, sleep=waits.append, rounds=2), 2)
        self.assertEqual(waits, [60, 60])


def git(cwd, *a):
    return subprocess.run(["git", "-C", str(cwd), "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *a],
                          check=True, capture_output=True, text=True).stdout


class StateBranch(Base):
    """실제 로컬 bare 저장소로 확인한다 (네트워크 없음)."""
    environ = {"MKT_FAKE": "t", "MKT_STATE_GIT": "1"}

    def setUp(self):
        super().setUp()
        self.remote, seed = self.root / "remote.git", self.root / "seed"
        subprocess.run(["git", "init", "-q", "--bare", str(self.remote)], check=True)
        subprocess.run(["git", "init", "-q", "-b", runner.STATE_BRANCH, str(seed)], check=True)
        git(seed, "commit", "-q", "--allow-empty", "-m", "init")
        git(seed, "push", "-q", str(self.remote), runner.STATE_BRANCH)
        self.state, self.other = self.clone("state"), self.clone("other")

    def clone(self, name):
        subprocess.run(["git", "clone", "-q", "--depth", "1", "-b", runner.STATE_BRANCH, f"file://{self.remote}",
                        str(self.root / name)], check=True, capture_output=True)
        return self.root / name

    def files(self):
        return git(self.remote, "ls-tree", "-r", "--name-only", runner.STATE_BRANCH).split()

    def push_other(self, rel, text):
        git(self.other, "pull", "-q", "--rebase")
        p = self.other / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        git(self.other, "add", "-A")
        git(self.other, "commit", "-q", "-m", "other")
        git(self.other, "push", "-q")

    def test_claim_is_on_remote_before_publish(self):
        pid = self.approved()
        seen = []
        real = self.fake_publish
        ch = Channel(id="fake", label="Fake", types={"text": (0, 0)}, text_max=99,
                     publish=lambda e, p: seen.extend(self.files()) or real(e, p))
        with mock.patch.object(engine, "get_channel", return_value=ch):
            runner.run_due()
        self.assertIn(f"claims/{pid}.json", seen)
        self.assertEqual(self.files(), [f"posts/{pid}.json"])  # 잠금 파일과 끝난 claim 은 남지 않는다
        self.assertIn('"published"', git(self.remote, "show", f"{runner.STATE_BRANCH}:posts/{pid}.json"))

    def test_runner_death_leads_to_needs_check_not_double_post(self):
        pid = self.approved()
        self.outcomes["hi"] = SystemExit()  # 게시 도중 러너가 죽음
        with self.assertRaises(SystemExit):
            runner.run_due()
        fresh = self.clone("fresh")  # 다음 러너는 원격 상태만 본다
        with mock.patch.dict(os.environ, {"MKT_STATE_DIR": str(fresh)}):
            self.assertEqual(self.status(pid), "approved")
            runner.run_due()
            runner.run_due(now=later(31))
            self.assertEqual(self.status(pid), "needs_check")
        self.assertEqual(self.calls, [pid])

    def test_push_failure_stops_publishing(self):
        pid = self.approved()
        with mock.patch.object(runner, "checkpoint", side_effect=[None, store.StoreError("푸시 실패"), None]):
            out, code = runner.run_due()
        self.assertEqual((out["results"][0]["status"], code, self.calls, self.status(pid)),
                         ("checkpoint_failed", 1, [], "approved"))

    def test_rebases_over_other_changes(self):
        self.push_other("media/a.txt", "x")
        pid = self.approved()
        runner.run_due()
        self.assertEqual(self.files(), ["media/a.txt", f"posts/{pid}.json"])

    def test_foreign_claim_blocks_and_later_save_still_works(self):
        pid = self.approved()
        runner.sync_state("post")
        self.push_other(f"claims/{pid}.json", json.dumps({"at": store.now_iso(), "nonce": "other"}))
        self.assertEqual(runner.publish_one(pid, {"MKT_FAKE": "t"})["status"], "checkpoint_failed")
        self.assertEqual(self.calls, [])
        self.approved("second", None)
        self.assertTrue(runner.sync_state("later"))
        self.assertIn(f"claims/{pid}.json", self.files())

    def test_refuses_directory_that_is_not_state_checkout(self):
        sub = self.state / "sub"
        sub.mkdir()
        with mock.patch.dict(os.environ, {"MKT_STATE_DIR": str(sub)}), self.assertRaisesRegex(store.StoreError, "체크아웃이 아님"):
            runner.sync_state("x")


if __name__ == "__main__":
    unittest.main()
