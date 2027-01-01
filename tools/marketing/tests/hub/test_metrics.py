import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from hub import metrics, store
from hub.contract import Channel, ChannelError, EnvKey


class Collect(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.calls = []

        def denied(env, mid):
            self.calls.append(mid)
            raise ChannelError("no scope", status=403)

        def ch(cid, fn, env=()):
            return Channel(id=cid, label=cid, types={"text": (0, 0)}, text_max=9, metrics=fn, env=env)
        table = {c.id: c for c in (ch("good", lambda e, m: {"views": 3}), ch("denied", denied), ch("none", None),
                                   ch("unset", lambda e, m: {}, (EnvKey("MKT_Q", "x"),)))}
        for p in (mock.patch.dict(os.environ, {"MKT_STATE_DIR": tmp.name}),
                  mock.patch.object(metrics, "all_channels", lambda: table)):
            p.start()
            self.addCleanup(p.stop)

    def published(self, channel, days=1, media_id="m"):
        p = store.create(app="a", channel=channel, type="text", text="x")
        at = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
        for s in ("pending", "approved", "publishing"):
            store.transition(p["id"], s)
        return store.transition(p["id"], "published", result={"media_id": media_id, "published_at": at})["id"]

    def test_collects_recent_and_reports_reasons(self):
        good, old = self.published("good"), self.published("good", 31)
        skipped = {self.published("none"): "지원하지 않는", self.published("unset"): "MKT_Q",
                   self.published("good", media_id=""): "media_id"}
        out = metrics.collect({})
        self.assertEqual(out["updated"], [{"id": good, "views": 3}])
        self.assertEqual(store.get(good)["metrics"]["latest"]["views"], 3)
        self.assertIsNone(store.get(old)["metrics"])
        self.assertEqual({r["id"] for r in out["skipped"]}, set(skipped))
        for r in out["skipped"]:
            self.assertIn(skipped[r["id"]], r["reason"])

    def test_denied_channel_called_once(self):
        self.published("denied"), self.published("denied")
        out = metrics.collect({})
        self.assertEqual((len(self.calls), len(out["skipped"])), (1, 2))
        self.assertIn("권한 없음", out["skipped"][1]["reason"])


if __name__ == "__main__":
    unittest.main()
