import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

from channels import manual
from hub import engine, package, store
from hub.__main__ import main
from hub.contract import Channel, validate_post

CH = {c.id: c for c in manual.CHANNELS}


def post(cid, **kw):
    return {"channel": cid, "type": next(iter(CH[cid].types)), "title": "제목", "text": "본문이에요", "media": [], "link": "", "tags": [], **kw}


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        p = mock.patch.dict(os.environ, {"MKT_STATE_DIR": str(self.dir / "state")})
        p.start(); self.addCleanup(p.stop)
        self.img = self.dir / "a.png"
        Image.new("RGB", (20, 20), "red").save(self.img)


class Channels(unittest.TestCase):
    def test_registered_as_manual(self):
        self.assertEqual(set(CH), {"tiktok", "reddit", "producthunt", "naver_blog", "tistory", "brunch", "clien", "dcinside",
                                   "medium", "kakao"})
        for c in CH.values():
            self.assertTrue(c.manual and c.publish is None and not c.env and c.setup_steps and c.setup_url, c.id)

    def test_cautions(self):
        self.assertIn("워터마크", " ".join(CH["tiktok"].setup_steps))
        self.assertIn("직접홍보 게시판에만", " ".join(CH["clien"].setup_steps))

    def test_render_text(self):
        kw = dict(link="https://a.com", tags=["앱", "#메모"])
        self.assertEqual(manual.render_text(post("naver_blog", **kw)), "본문이에요\n\nhttps://a.com\n\n#앱 #메모")
        self.assertEqual(manual.render_text(post("reddit", **kw)), "본문이에요\n\nhttps://a.com")
        self.assertEqual(manual.render_text(post("tiktok", **kw)), "본문이에요\n\n#앱 #메모")

    def test_tiktok_counts_utf16_and_rejects_link(self):
        ok = post("tiktok", text="가" * 2200, media=["a"])
        self.assertEqual(validate_post(CH["tiktok"], ok), [])
        self.assertTrue(any("UTF-16" in e for e in validate_post(CH["tiktok"], {**ok, "text": "\U0001F600" * 1101})))
        self.assertTrue(any("링크" in e for e in validate_post(CH["tiktok"], {**ok, "link": "https://a.com"})))

    def test_titles(self):
        self.assertEqual(validate_post(CH["clien"], post("clien", title="미, 메모 - 소개")), [])
        self.assertIn("특수문자", validate_post(CH["clien"], post("clien", title="★대박★"))[0])
        self.assertIn("비어", validate_post(CH["reddit"], post("reddit", title="", media=["a"]))[0])
        self.assertIn("61자 > 60", validate_post(CH["producthunt"], post("producthunt", title="a" * 61, media=["a"]))[0])

    def test_limit_includes_link(self):
        e = validate_post(CH["producthunt"], post("producthunt", text="가" * 495, link="https://a.com", media=["a"]))
        self.assertIn("링크·태그 포함", e[0])


class Package(Base):
    def make(self, **kw):
        return store.create(**{"app": "a", "channel": "reddit", "type": "image", "text": "본문이에요", "title": "제목",
                               "media": [str(self.img)], "link": "https://a.com", **kw})

    def test_files_and_default_place(self):
        p = self.make()
        folder = package.build_package(p)
        self.assertEqual(folder, store.state_dir() / "packages" / p["id"])
        self.assertEqual({f.name for f in folder.iterdir()}, {"01.png", "문구.txt", "제목.txt", "체크리스트.md"})
        self.assertEqual((folder / "01.png").read_bytes(), self.img.read_bytes())
        self.assertIn("utm_source=reddit", (folder / "문구.txt").read_text())
        check = (folder / "체크리스트.md").read_text()
        self.assertIn("아직 승인되지 않은", check)
        self.assertIn(CH["reddit"].setup_steps[0], check)

    def test_uses_stored_content_and_approved_has_no_warning(self):
        p = self.make()
        engine.submit(p["id"])
        engine.approve(p["id"], "me", store.content_key(p))
        engine.publish(p["id"], {})
        folder = package.build_package({**p, "text": "바꿔치기"})
        self.assertNotIn("바꿔치기", (folder / "문구.txt").read_text())
        self.assertNotIn("아직 승인되지 않은", (folder / "체크리스트.md").read_text())

    def test_rebuild_replaces_only_own_files(self):
        p = self.make(channel="dcinside", media=[str(self.img)] * 2)
        out = self.dir / "out"
        folder = package.build_package(p, out)
        (folder / "메모.txt").write_text("내 것")
        store.edit(p["id"], media=[str(self.img)])
        package.build_package(p, out)
        self.assertEqual({f.name for f in folder.iterdir()}, {"01.png", "문구.txt", "제목.txt", "체크리스트.md", "메모.txt"})

    def test_url_media_listed(self):
        folder = package.build_package(self.make(media=["https://cdn.example/a.png"]))
        self.assertEqual((folder / "미디어_주소.txt").read_text(), "https://cdn.example/a.png\n")

    def test_rejects_unknown_id_and_api_channel(self):
        for bad in ("../../etc/passwd", "none"):
            with self.assertRaises(store.StoreError):
                package.build_package({"id": bad})
        p = self.make()
        with mock.patch.object(package, "get_channel", return_value=Channel("x", "X", {"text": (0, 0)}, 10)):
            with self.assertRaisesRegex(store.StoreError, "API 로 게시"):
                package.build_package(p)

    def test_cli(self):
        p, buf = self.make(), io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(main(["package", p["id"]]), 0)
            self.assertEqual(main(["package", "../x"]), 2)
        first = json.loads(buf.getvalue().splitlines()[0])
        self.assertIn("문구.txt", first["files"])


if __name__ == "__main__":
    unittest.main()
