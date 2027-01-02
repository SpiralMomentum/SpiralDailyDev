import json
import os
import tempfile
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

from hub import engine, rest, slack, store
from hub.contract import Channel, Published

ENV = {"SLACK_BOT_TOKEN": "xoxb-secret", "SLACK_CHANNEL_ID": "C1", "SLACK_APPROVER_IDS": "U1, U2"}


class FakeSlack:
    """transport 대역. 요청을 기록하고 메서드별로 응답한다."""

    def __init__(self):
        self.calls, self.reactions, self.fail, self.n = [], [], {}, 0

    def __call__(self, req, timeout):
        u = urllib.parse.urlsplit(req.full_url)
        name = u.path.rsplit("/", 1)[-1]
        raw = req.data or b""
        ctype = req.get_header("Content-type") or ""
        params = dict(urllib.parse.parse_qsl(u.query or (raw.decode() if "urlencoded" in ctype else "")))
        self.calls.append((name, params, req))
        if name in self.fail:
            f = self.fail[name]
            if isinstance(f, Exception):
                raise f
            return rest.Response(200, {}, json.dumps({"ok": False, "error": f}).encode())
        self.n += 1
        return rest.Response(200, {}, json.dumps({
            "chat.postMessage": {"ok": True, "channel": "C1", "ts": f"{self.n}.0"},
            "files.getUploadURLExternal": {"ok": True, "upload_url": "https://files.slack.com/upload/v1/abc", "file_id": "F1"},
            "reactions.get": {"ok": True, "message": {"reactions": self.reactions}},
        }.get(name, {"ok": True})).encode())

    def named(self, name):
        return [c for c in self.calls if c[0] == name]


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.slack = FakeSlack()
        ch = Channel(id="fake", label="Fake", types={"text": (0, 0), "image": (1, 1)}, text_max=99999,
                     publish=lambda e, p: Published("1"))
        for p in (mock.patch.dict(os.environ, {"MKT_STATE_DIR": str(self.dir / "state")}),
                  mock.patch.object(engine, "get_channel", return_value=ch),
                  mock.patch.object(rest, "transport", self.slack)):
            p.start()
            self.addCleanup(p.stop)

    def pending(self, **kw):
        p = store.create(**{"app": "a", "channel": "fake", "type": "text", "text": "hi", **kw})
        return engine.submit(p["id"])

    def request(self, env=ENV):
        return slack.request_approvals(env, sleep=lambda s: None)

    def react(self, **names):
        self.slack.reactions = [{"name": k, "users": v, "count": len(v)} for k, v in names.items()]


class Request(Base):
    def test_message_escaped_and_sent_once(self):
        p = self.pending(text="<!channel> a & b", link="https://a.com/", scheduled_at="2027-01-05T10:00:00+09:00")
        self.assertEqual(self.request(), [p["id"]])
        self.assertEqual(self.request(), [])
        (_, params, req), = self.slack.named("chat.postMessage")
        self.assertEqual(req.full_url, "https://slack.com/api/chat.postMessage")
        self.assertEqual(req.get_header("Authorization"), "Bearer xoxb-secret")
        self.assertIn("&lt;!channel&gt; a &amp; b", params["text"])
        self.assertNotIn("<!", params["text"])
        for want in ("2027-01-05T01:00:00+00:00", "utm_source=fake", "fake"):
            self.assertIn(want, params["text"])
        self.assertNotIn("link_names", params)
        self.assertNotIn("xoxb", (self.dir / "state/slack.json").read_text())

    def test_image_uploaded_to_thread(self):
        img = self.dir / "a.png"
        img.write_bytes(b"PNGDATA")
        self.pending(type="image", media=[str(img)])
        self.request()
        self.assertEqual(self.slack.named("files.getUploadURLExternal")[0][1], {"filename": "1.png", "length": "7"})
        up = self.slack.named("abc")[0][2]
        self.assertEqual((up.data, up.get_header("Authorization")), (b"PNGDATA", None))
        done = self.slack.named("files.completeUploadExternal")[0][1]
        self.assertEqual((json.loads(done["files"]), done["channel_id"], done["thread_ts"]),
                         ([{"id": "F1", "title": "1.png"}], "C1", "1.0"))

    def test_failed_attachment_blocks_approval_then_retries_in_same_thread(self):
        img = self.dir / "a.png"
        img.write_bytes(b"x")
        p = self.pending(type="image", media=[str(img)])
        self.slack.fail = {"files.completeUploadExternal": "internal_error"}
        self.react(white_check_mark=["U1"])
        self.request()
        self.assertEqual(slack.collect_approvals(ENV), [])
        self.assertEqual(store.get(p["id"])["status"], "pending")
        self.slack.fail = {}
        self.request()
        self.assertEqual(len(self.slack.named("chat.postMessage")), 1)
        self.assertEqual(slack.collect_approvals(ENV), [{"id": p["id"], "decision": "white_check_mark"}])

    def test_long_body_is_clipped_with_full_text_file(self):
        self.pending(text="<" * 5000)
        self.request()
        self.assertLess(len(self.slack.named("chat.postMessage")[0][1]["text"]), 4000)
        self.assertEqual(self.slack.named("abc")[0][2].data, b"<" * 5000)

    def test_no_approvers_sends_and_reads_nothing(self):
        self.pending()
        env = {**ENV, "SLACK_APPROVER_IDS": " , "}
        self.assertEqual((self.request(env), slack.collect_approvals(env), self.slack.calls), ([], [], []))


class Collect(Base):
    def test_only_listed_user_can_approve(self):
        p = self.pending()
        self.request()
        self.react(white_check_mark=["U9"])
        self.assertEqual(slack.collect_approvals(ENV), [])
        self.react(white_check_mark=["U9", "U2"])
        slack.collect_approvals(ENV)
        got = store.get(p["id"])
        self.assertEqual((got["status"], got["approval"]["by"]), ("approved", "slack:U2"))
        _, params, req = self.slack.named("reactions.get")[0]
        self.assertEqual((req.get_method(), params), ("GET", {"channel": "C1", "timestamp": "1.0", "full": "true"}))

    def test_reject_wins(self):
        p = self.pending()
        self.request()
        self.react(white_check_mark=["U1"], x=["U2"])
        slack.collect_approvals(ENV)
        self.assertEqual(store.get(p["id"])["status"], "rejected")

    def test_changed_content_needs_new_request(self):
        p = self.pending()
        self.request()
        self.react(white_check_mark=["U1"])
        store.edit(p["id"], text="changed")
        engine.submit(p["id"])
        self.assertEqual(slack.collect_approvals(ENV), [])
        self.assertEqual(store.get(p["id"])["status"], "pending")
        self.assertEqual(self.request(), [p["id"]])

    def test_change_between_check_and_approve_is_refused(self):
        p = self.pending()
        self.request()
        self.react(white_check_mark=["U1"])
        entry = slack.load_state()["requests"][p["id"]]
        store.edit(p["id"], text="changed")
        engine.submit(p["id"])
        out = slack.apply_decision(ENV, p["id"], entry, slack.APPROVE, "U1")
        self.assertIn("내용이 바뀜", out["error"])
        self.assertEqual(store.get(p["id"])["status"], "pending")

    def test_schedule_change_and_new_round_invalidate_request(self):
        p = self.pending()
        self.request()
        entry = slack.load_state()["requests"][p["id"]]
        self.assertTrue(slack.is_current(entry, store.get(p["id"])))
        moved = {**p, "scheduled_at": "2027-02-01T00:00:00+00:00"}
        again = {**p, "history": [*p["history"], {"at": "2030-01-01T00:00:00+00:00", "status": "pending", "note": ""}]}
        self.assertFalse(slack.is_current(entry, moved) or slack.is_current(entry, again))

    def test_slack_down_keeps_pending(self):
        p = self.pending()
        self.request()
        self.slack.fail = {"reactions.get": "fatal_error"}
        self.assertEqual(slack.collect_approvals(ENV), [])
        self.assertEqual(store.get(p["id"])["status"], "pending")

    def test_deleted_message_is_requested_again(self):
        p = self.pending()
        self.request()
        self.slack.fail = {"reactions.get": "message_not_found"}
        slack.collect_approvals(ENV)
        self.assertEqual(self.request(), [p["id"]])


class Notify(Base):
    def test_failure_is_swallowed(self):
        for f in ("channel_not_found", OSError("down")):
            self.slack.fail = {"chat.postMessage": f}
            self.assertFalse(slack.notify(ENV, "x"))
        self.assertFalse(slack.notify({}, "x"))

    def test_once_masked_and_threaded(self):
        p = self.pending()
        self.request()
        env = {**ENV, "MKT_A_TOKEN": "tok-12345"}
        for _ in range(2):
            self.assertTrue(slack.notify_once(env, "k", "bad tok-12345 <!here>", p["id"]))
        sent = [c[1] for c in self.slack.named("chat.postMessage")][1:]
        self.assertEqual([(s["text"], s["thread_ts"]) for s in sent], [("bad *** &lt;!here&gt;", "1.0")])


if __name__ == "__main__":
    unittest.main()
