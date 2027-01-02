import contextlib
import io
import os
import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from hub import slack, store, tokens
from hub.contract import Channel, ChannelError, EnvKey, TokenInfo

NOW = datetime.now(timezone.utc)
NEW = "new-token-value"


def channel(cid, days=None, refresh=None, info=None):
    at = (NOW + timedelta(days=days)).isoformat() if days is not None else None
    return Channel(id=cid, label=cid, types={"text": (0, 0)}, text_max=9, env=(EnvKey("MKT_A_TOKEN", "x"),),
                   token_info=info or (lambda e: TokenInfo(at, "n", refresh is not None)), refresh=refresh)


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.env_file = Path(tmp.name) / ".env"
        self.env_file.write_text("# keep\nMKT_A_TOKEN=old-token-value\n")
        self.sent, self.refreshed = [], []
        self.err = io.StringIO()
        clean = {k: v for k, v in os.environ.items() if not k.startswith(("MKT_", "SLACK_", "GITHUB_"))}
        err = contextlib.redirect_stderr(self.err)
        err.__enter__()
        self.addCleanup(err.__exit__, None, None, None)
        for p in (mock.patch.dict(os.environ, {**clean, "MKT_STATE_DIR": tmp.name + "/state"}, clear=True),
                  mock.patch.object(tokens, "ENV_FILE", self.env_file),
                  mock.patch.object(tokens, "read_env", lambda: dict(self.env)),
                  mock.patch.object(slack, "notify", lambda env, text, post_id="": self.sent.append(text) or True)):
            p.start()
            self.addCleanup(p.stop)
        self.env = {"MKT_A_TOKEN": "old-token-value"}

    def use(self, *chs):
        table = {c.id: c for c in chs}
        for name, v in (("all_channels", lambda: table), ("get_channel", table.__getitem__)):
            p = mock.patch.object(tokens, name, v)
            p.start()
            self.addCleanup(p.stop)

    def rotate(self, env):
        self.refreshed.append(1)
        return {"MKT_A_TOKEN": NEW}


class Status(Base):
    def test_rows_and_error_isolated(self):
        def boom(env):
            raise ChannelError("bad old-token-value")
        self.use(channel("ok", 3), channel("none"), channel("bad", info=boom))
        rows = {r["channel"]: r for r in tokens.statuses(self.env, NOW)}
        self.assertEqual(rows["ok"]["days_left"], 3.0)
        self.assertIsNone(rows["none"]["days_left"])
        self.assertIn("***", rows["bad"]["error"])
        self.assertEqual(tokens.statuses({}, NOW)[0]["missing"], ["MKT_A_TOKEN"])

    def test_alert_once_a_day(self):
        self.use(channel("soon", 6.9), channel("far", 8))
        env = {**self.env, "SLACK_BOT_TOKEN": "xoxb-1", "SLACK_CHANNEL_ID": "C"}
        self.assertEqual(tokens.alert_expiring(env, NOW), ["soon"])
        self.assertEqual(tokens.alert_expiring(env, NOW), [])
        self.assertEqual(len(self.sent), 1)
        self.assertNotIn("far", self.sent[0])


class Refresh(Base):
    def test_only_due_saved_to_env_file(self):
        self.use(channel("soon", 5, self.rotate), channel("far", 30, self.rotate), channel("never", None, self.rotate, lambda e: TokenInfo(None, "만료 없음")))
        self.assertEqual(tokens.refresh(), [{"channel": "soon", "ok": True, "saved": ["MKT_A_TOKEN"]}])
        self.assertEqual(self.env_file.read_text(), f"# keep\nMKT_A_TOKEN={NEW}\n")
        self.assertEqual(tokens.refresh(), [])  # 1시간 안에는 다시 회전시키지 않는다
        self.assertNotIn(NEW, (store.state_dir() / "tokens.json").read_text() + self.err.getvalue())

    def test_named_channel_ignores_due(self):
        self.use(channel("far", 30, self.rotate), channel("no", 1))
        self.assertTrue(tokens.refresh("far")[0]["ok"])
        with self.assertRaises(store.StoreError):
            tokens.refresh("no")

    def test_needs_refresh_rules(self):
        row = {"refreshable": True, "configured": True, "error": None}
        recent = (NOW - timedelta(minutes=30)).isoformat()
        for left, at, want in ((0.08, recent, False), (0.01, recent, True), (0.08, None, True), (None, None, True), (8, None, False)):
            self.assertEqual(tokens.needs_refresh({**row, "days_left": left}, 7, at, NOW), want, (left, at))

    def test_unconfigured_channel_is_not_refreshed(self):
        self.use(channel("soon", 5, self.rotate))
        self.env = {}
        self.assertEqual((tokens.refresh(), self.refreshed), ([], []))

    def test_empty_result_saves_nothing(self):
        self.use(channel("soon", 5, lambda e: {}))
        self.assertEqual(tokens.refresh()[0]["saved"], [])

    def test_dry_run(self):
        self.use(channel("soon", 5, self.rotate))
        self.assertEqual(tokens.refresh(dry_run=True), [{"channel": "soon", "dry_run": True}])
        self.assertEqual(self.refreshed, [])

    def test_save_failure_is_loud_without_value(self):
        self.use(channel("soon", 5, self.rotate))
        with mock.patch.object(tokens, "save_env", side_effect=OSError("disk")):
            row, = tokens.refresh()
        self.assertEqual((row["ok"], row["lost"]), (False, ["MKT_A_TOKEN"]))
        self.assertIn("저장 실패", self.sent[0])
        self.assertIn("!!!", self.err.getvalue())
        self.assertNotIn(NEW, self.sent[0] + self.err.getvalue() + str(row))


class Github(Base):
    def setUp(self):
        super().setUp()
        os.environ.update(GITHUB_ACTIONS="true", GITHUB_REPOSITORY="o/r", MKT_GH_ENVIRONMENT="marketing")
        self.use(channel("soon", 5, self.rotate))
        self.codes = {}
        self.run = mock.Mock(side_effect=lambda cmd, **kw: subprocess.CompletedProcess(
            cmd, self.codes.get(cmd[2], 0), "", f"denied {kw['input']} pat-12345"))
        for p in (mock.patch.object(tokens.subprocess, "run", self.run), mock.patch.object(tokens.time, "sleep")):
            p.start()
            self.addCleanup(p.stop)

    def test_without_pat_does_not_rotate(self):
        self.assertFalse(tokens.refresh()[0]["ok"])
        self.assertEqual((self.refreshed, self.run.called), ([], False))

    def test_value_goes_through_stdin(self):
        self.env["MKT_GH_SECRETS_PAT"] = "pat-12345"
        self.assertTrue(tokens.refresh()[0]["ok"])
        call = self.run.call_args_list[-1]
        self.assertEqual(call.args[0], ["gh", "secret", "set", "MKT_A_TOKEN", "--repo", "o/r", "--env", "marketing"])
        self.assertEqual((call.kwargs["input"], call.kwargs["env"]["GH_TOKEN"]), (NEW, "pat-12345"))
        self.assertIn("old-token-value", self.env_file.read_text())

    def test_no_access_does_not_rotate(self):
        self.env["MKT_GH_SECRETS_PAT"] = "pat-12345"
        self.codes = {"list": 1}
        self.assertFalse(tokens.refresh()[0]["ok"])
        self.assertEqual(self.refreshed, [])

    def test_set_failure_retries_then_loud(self):
        self.env["MKT_GH_SECRETS_PAT"] = "pat-12345"
        self.codes = {"set": 1}
        row, = tokens.refresh()
        self.assertEqual((row["ok"], self.run.call_count), (False, 4))  # list 1 + set 3
        out = self.err.getvalue() + str(row) + "".join(self.sent)
        self.assertIn("::error::", out)
        self.assertNotIn(NEW, out)
        self.assertNotIn("pat-12345", out)


if __name__ == "__main__":
    unittest.main()
