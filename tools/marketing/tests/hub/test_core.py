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

    def test_edit_rejects_stale_and_tags_link(self):
        p = store.create(app="a", channel="fake", type="text", text="hi")
        seen = store.content_key(p)
        new = store.edit(p["id"], expected_key=seen, link="https://a.com/")
        self.assertIn("utm_source=fake", new["link"])
        with self.assertRaises(store.StoreError):
            store.edit(p["id"], expected_key=seen, text="late")

    def test_delete(self):
        gone = []
        self.use(channel(lambda e, p: Published("m1", "u"), delete=lambda e, m: gone.append(m)))
        pid = self.approved()
        with self.assertRaises(store.StoreError):
            engine.delete(pid, self.ENV)
        engine.publish(pid, self.ENV)
        self.assertEqual(engine.delete(pid, self.ENV)["status"], "deleted")
        self.assertEqual(gone, ["m1"])


class Registered(unittest.TestCase):
    """실제 채널 정의 전체에 대한 검사."""

    def test_env_example_is_current(self):
        from common.envfile import MARKETING_DIR
        from hub.commands.posts import env_template
        self.assertEqual((MARKETING_DIR / "env.example").read_text(encoding="utf-8"), env_template())

    def test_every_channel_complete(self):
        from hub.registry import all_channels, renderer
        for c in all_channels().values():
            with self.subTest(c.id):
                self.assertTrue(callable(renderer(c.id)))
                self.assertTrue(c.setup_steps)
                self.assertTrue(c.manual or (c.publish and c.check))

    def test_workflow_has_every_key(self):
        from common.envfile import MARKETING_DIR
        from hub.registry import all_channels
        wf = (MARKETING_DIR.parents[1] / ".github/workflows/marketing.yaml").read_text(encoding="utf-8")
        self.assertEqual([k.name for c in all_channels().values() for k in c.env
                          if not k.default and f"{k.name}: " not in wf], [])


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

    def test_http_bad_token_not_leaked(self):
        for url, head in (("https://x/tok 123", {}), ("https://127.0.0.1:1/", {"Authorization": "tok 123\nx"})):
            with self.assertRaises(ChannelError) as c:
                rest.request("GET", url, label="L", headers=head)
            self.assertNotIn("tok", str(c.exception))
            self.assertNotIsInstance(c.exception, AmbiguousPublish)

    def test_http_truncated_final_is_ambiguous(self):
        import http.client
        with mock.patch.object(rest, "transport", side_effect=http.client.IncompleteRead(b"")):
            with self.assertRaises(AmbiguousPublish):
                rest.request("POST", "https://x", label="L", final=True)

    def test_save_env_concurrent(self):
        from concurrent.futures import ThreadPoolExecutor
        from pathlib import Path
        from common.envfile import parse_env
        from hub.env import save_env
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / ".env"
            with ThreadPoolExecutor(8) as ex:
                list(ex.map(lambda i: save_env({f"K{i}": str(i)}, path), range(40)))
            self.assertEqual(len(parse_env(path.read_text())), 40)
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
