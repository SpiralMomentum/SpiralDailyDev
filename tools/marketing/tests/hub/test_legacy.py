import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from common import ledger
from hub import legacy, store
from hub.__main__ import main


class Legacy(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "marketing"
        p = mock.patch.dict(os.environ, {"MKT_STATE_DIR": str(Path(tmp.name) / "state")})
        p.start(); self.addCleanup(p.stop)
        self.put("apps/daily.yaml", "")
        self.put("apps/daily_memo.yaml", "")
        self.put("instagram/jobs/a.jpg", "img")
        self.put("instagram/jobs/one.yaml", "name: daily_memo_reel\ntype: image\nmedia: [a.jpg]\ncaption: 본문\n")
        self.put("instagram/jobs/gone.yaml", "name: daily_memo_gone\ntype: reel\nmedia: [none.mp4]\ncaption: 영상\n")
        self.put("instagram/jobs/broken.yaml", "a: [")
        key = ledger.content_key({"type": "image", "media": [str(self.root / "instagram/jobs/a.jpg")], "caption": "본문"})
        self.ledger("instagram", [self.row("11", "image", key=key, job_name="renamed_daily"), self.row("12", "reel", job_name="daily_memo_gone"),
                                  self.row("13", "image"), {"status": "deleted", "media_id": "13"}])
        self.put("threads/jobs/t.yaml", "name: daily_memo_text\ntype: text\ntext: 글\ntopic: 메모앱\nlink: https://a.com/?x=1\n")
        self.ledger("threads", [self.row("21", "text", job_name="daily_memo_text")])

    def put(self, rel, text):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def ledger(self, ch, rows):
        self.put(f"{ch}/state/published.jsonl", "".join(json.dumps(r) + "\n" for r in rows))

    def row(self, mid, kind, **kw):
        return {"status": "published", "key": "k" + mid, "media_id": mid, "permalink": f"https://p/{mid}", "type": kind,
                "published_at": "2026-11-11T15:48:28+0000", "recorded_at": "2026-11-11T15:48:30+00:00", **kw}

    def test_import(self):
        before = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        r = legacy.import_legacy(self.root)
        self.assertEqual(r["created"], ["legacy-instagram-11", "legacy-instagram-12", "legacy-threads-21"])
        self.assertEqual(r["deleted"], 1)
        self.assertEqual(len(r["warnings"]), 2)
        a = store.get("legacy-instagram-11")
        self.assertEqual((a["status"], a["text"], a["legacy"]["match"]), ("published", "본문", "content"))
        self.assertEqual(a["result"], {"media_id": "11", "permalink": "https://p/11", "published_at": "2026-11-11T15:48:28+00:00"})
        self.assertEqual(Path(store.media_paths(a)[0]).read_text(), "img")
        b = store.get("legacy-instagram-12")
        self.assertEqual((b["type"], b["app"], b["media"], b["legacy"]["missing_media"], b["legacy"]["match"]),
                         ("video", "daily_memo", [], ["none.mp4"], "name"))
        c = store.get("legacy-threads-21")
        self.assertEqual((c["tags"], c["link"]), (["메모앱"], "https://a.com/?x=1"))
        self.assertEqual(before, {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()})

    def test_same_shape_as_store_create(self):
        legacy.import_legacy(self.root)
        made = store.create(app="a", channel="threads", type="text", text="x")
        self.assertEqual(set(made) - set(store.get("legacy-threads-21")), set())

    def test_twice_keeps_existing(self):
        legacy.import_legacy(self.root)
        store.set_metrics("legacy-instagram-11", {"views": 5})
        r = legacy.import_legacy(self.root)
        self.assertEqual((r["created"], len(r["skipped"])), ([], 3))
        self.assertEqual(store.get("legacy-instagram-11")["metrics"]["latest"]["views"], 5)
        self.assertEqual(len(store.list_posts()), 3)

    def test_command(self):
        with mock.patch("builtins.print") as out:
            self.assertEqual(main(["import-legacy", "--root", str(self.root)]), 0)
            self.assertEqual(len(json.loads(out.call_args.args[0])["created"]), 3)
            self.assertEqual(main(["import-legacy", "--root", str(self.root / "apps")]), 2)


if __name__ == "__main__":
    unittest.main()
