import os
import tempfile
import unittest
from unittest import mock

from hub import engine, rest, store
from hub.contract import AmbiguousPublish, Channel, ChannelError, EnvKey, Published
from hub.env import updated_text
from hub.utm import with_utm


def channel(publish, **kw):
    return Channel(**{"id": "fake", "label": "Fake", "types": {"text": (0, 0)}, "text_max": 20,
                      "env": (EnvKey("MKT_FAKE", "x"),), "publish": publish, **kw})


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = mock.patch.dict(os.environ, {"MKT_STATE_DIR": tmp.name})
        p.start(); self.addCleanup(p.stop)

    def use(self, ch):
        p = mock.patch.object(engine, "get_channel", return_value=ch)
        p.start(); self.addCleanup(p.stop)

    def approved(self, text="hi"):
        p = store.create(app="a", channel="fake", type="text", text=text)
        engine.submit(p["id"])
        return engine.approve(p["id"], "me", store.content_key(p))["id"]


class Publish(Base):
    ENV = {"MKT_FAKE": "t"}

    def test_requires_approval_and_valid_hash(self):
        calls = []
        self.use(channel(lambda e, p: calls.append(1) or Published("1", "u")))
        p = store.create(app="a", channel="fake", type="text", text="hi")
        with self.assertRaises(store.StoreError):
            engine.publish(p["id"], self.ENV)
        pid = self.approved()
        store.edit(pid, text="changed")
        with self.assertRaises(store.StoreError):
            engine.publish(pid, self.ENV)
        self.assertEqual(calls, [])

    def test_approve_rejects_stale_preview(self):
        self.use(channel(None))
        p = store.create(app="a", channel="fake", type="text", text="hi")
        engine.submit(p["id"])
        with self.assertRaises(store.StoreError):
            engine.approve(p["id"], "me", "old")

    def test_success_then_duplicate_blocked(self):
        self.use(channel(lambda e, p: Published("1", "u")))
        self.assertEqual(engine.publish(self.approved(), self.ENV)["status"], "published")
        with self.assertRaisesRegex(store.StoreError, "이미 게시됨"):
            engine.publish(self.approved(), self.ENV)

    def test_error_states(self):
        for exc, want in ((ChannelError("x"), "failed"), (AmbiguousPublish("x"), "needs_check"), (KeyError("x"), "needs_check")):
            def boom(e, p, exc=exc):
                raise exc
            with mock.patch.object(engine, "get_channel", return_value=channel(boom)):
                self.assertEqual(engine.publish(self.approved(want + type(exc).__name__[:3]), self.ENV)["status"], want)

    def test_missing_token_keeps_approved(self):
        self.use(channel(None))
        pid = self.approved()
        with self.assertRaisesRegex(store.StoreError, "MKT_FAKE"):
            engine.publish(pid, {})
        self.assertEqual(store.get(pid)["status"], "approved")

    def test_schedule_edit_keeps_approval_and_due(self):
        self.use(channel(None))
        pid = self.approved()
        self.assertEqual(engine.due(), [])
        store.edit(pid, scheduled_at="2020-01-01T00:00:00+09:00")
        self.assertEqual([p["id"] for p in engine.due()], [pid])


class Helpers(unittest.TestCase):
    def test_utm(self):
        self.assertEqual(with_utm("https://a.com/?x=1&utm_source=k", "x", "m", "c"),
                         "https://a.com/?x=1&utm_source=k&utm_medium=social&utm_campaign=m_c")

    def test_env_text(self):
        self.assertEqual(updated_text("# c\nA=1\nB=2\n", {"A": "9", "C": "3"}), "# c\nA=9\nB=2\nC=3\n")

    def test_http_masks_and_final(self):
        with mock.patch.object(rest, "transport", return_value=rest.Response(500, {}, b"bad tok123")):
            with self.assertRaises(AmbiguousPublish) as c:
                rest.request("POST", "https://x/tok123", label="L", final=True, secrets=["tok123"])
        self.assertNotIn("tok123", str(c.exception))

    def test_http_retry(self):
        seq = [rest.Response(429, {"retry-after": "3"}, b""), rest.Response(200, {}, b"{}")]
        waits = []
        with mock.patch.object(rest, "transport", side_effect=seq):
            rest.request("GET", "https://x", label="L", retries=1, sleep=waits.append)
        self.assertEqual(waits, [3.0])
