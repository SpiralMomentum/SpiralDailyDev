import contextlib
import io
import unittest
from pathlib import Path

from PIL import Image

import marketing_auto.__main__ as cli
from marketing_auto.autofix.loop import ComboKey, build_preset, measure_all
from marketing_auto.bridge import PREMIUM_STYLES, STYLES, WEB_STYLES, load_app, shots_of
from marketing_auto.copygen.lint import web_errors
from marketing_auto.copygen.prompt import build_messages
from marketing_auto.inputs import combos_for, load_facts, voice_names
from marketing_auto.normalize import normalize
from marketing_auto.normalize.headline import emphasize
from marketing_auto.web import browser, shoot, sites

SLIDES = [{"headline": "아이스크림 쌓기", "body": "보기와 똑같이 쌓아 보세요", "screen": "ice"},
          {"headline": "한붓그리기 도전", "body": "모든 선을 지나 보세요", "screen": "stroke"},
          {"headline": "두뇌 퍼즐", "body": "숫자, 기억, 모양", "screen": ["brain", "levels"]},
          {"headline": "1분만에 즐겨요", "body": "회원가입 없이 시작해요", "screen": "ice"}]


class SitesTest(unittest.TestCase):
    def test_site_profile(self):
        app = load_app("gyubgames")
        self.assertTrue(sites.is_web(app))
        self.assertFalse(sites.is_web(load_app("daily_memo")))
        shots = shots_of(app)
        mobile = [p for p in shots if not p.name.startswith(sites.PC_PREFIX)]
        self.assertEqual(shots[:len(mobile)], mobile)      # 프로필의 shot 번호는 휴대폰 사진을 가리킨다
        self.assertEqual({e["shot"] for e in app["screens"].values()}, set(range(len(mobile))))
        self.assertTrue(all(sites.pc_shot(p).is_file() for p in mobile))

    def test_site_id_stays_in_folder(self):
        for bad in ("../x", "/etc", "A", "a/b", ""):
            with self.assertRaises(ValueError):
                sites.site_dir(bad)
            self.assertFalse(sites.is_site(bad))


class InputsTest(unittest.TestCase):
    def test_combos(self):
        app = load_app("gyubgames")
        listed = combos_for(app, ["facts"])
        self.assertEqual({s for _, s in listed}, {*PREMIUM_STYLES, *WEB_STYLES})
        self.assertIn(("facts", "cover_3d"), combos_for(app, ["facts"], [("facts", "cover_3d")]))
        self.assertEqual(len(voice_names(app)), 4)

    def test_app_never_gets_web_styles(self):
        for name in ("daily_memo", "luck_insight"):
            combos = combos_for(load_app(name), ["facts"], [("facts", "web_duo")])
            self.assertFalse({s for _, s in combos} & set(WEB_STYLES))

    def test_prompt_wording(self):
        web, app = (build_messages(load_app(n), "facts", "", load_facts(n))[0]["content"] for n in ("gyubgames", "daily_memo"))
        self.assertIn("웹 서비스 홍보", web)
        self.assertNotIn("앱 스토어", web)
        self.assertIn("앱 스토어 홍보", app)
        self.assertNotIn("웹사이트", app)

    def test_web_words(self):
        self.assertEqual(web_errors(SLIDES), [])
        self.assertEqual(len(web_errors([{"headline": "앱을 켜요", "body": "설치 없이"}])), 2)
        self.assertEqual(web_errors([{"headline": "눈앞에 보여요", "body": "앞에서"}]), [])


class PlanTest(unittest.TestCase):
    def plan(self, style, aspect):
        app, shots = load_app("gyubgames"), shots_of(load_app("gyubgames"))
        slides, prof, done = normalize(SLIDES, app, load_facts("gyubgames"), shots, shots, STYLES[style], aspect)
        return slides, build_preset(ComboKey("facts", style, aspect), slides, prof, done), shots

    def test_whole_pages_without_repeat(self):
        slides, _, _ = self.plan("web_duo", "1:1")
        self.assertEqual([s["screen"] for s in slides[:3]], ["ice", "stroke", "brain"])
        self.assertNotIn(slides[3]["screen"], {"ice", "stroke"})      # 모델이 같은 화면을 또 골라도 바꾼다
        self.assertTrue(all("with" not in s for s in slides))

    def test_no_warnings(self):
        for style in WEB_STYLES:
            for aspect in ("1:1", "9:16"):
                _, preset, shots = self.plan(style, aspect)
                self.assertEqual([r["warnings"] for r in measure_all(preset, shots)], [[]] * 4, (style, aspect))

    def test_unit_is_emphasized(self):
        self.assertEqual(emphasize("1분만에\n완료"), "[[1분]]만에\n완료")
        self.assertEqual(emphasize("난이도는\n5단계예요"), "난이도는\n[[5단계]]예요")


class BrowserTest(unittest.TestCase):
    def test_layout_stays_below_caption_and_inside(self):
        for size, top in (((1080, 1080), 0.397), ((1080, 1920), 0.30)):
            for kind in ("window", "duo", "tilt"):
                for i in range(4):
                    spots = browser.layout(size, kind, i)
                    for s in filter(None, (spots.window, spots.phone)):
                        self.assertGreaterEqual(s.y, size[1] * top)
                        self.assertTrue(0 <= s.x and s.x + s.w <= size[0], (size, kind, i))

    def test_hidden_share(self):
        pc = sites.pc_shot(shots_of(load_app("gyubgames"))[0])
        size = (1080, 1080)
        self.assertEqual(browser.hidden_pct(pc, size, browser.layout(size, "window", 0)), 0.0)
        cover = browser.Layout(browser.Spot(44, 438, 890), browser.Spot(44, 438, 890))
        self.assertGreater(browser.hidden_pct(pc, size, cover), 90)

    def test_window_size(self):
        look = WEB_STYLES["web_window"]["look"]["screen"]
        img = browser.window(Image.new("RGB", (2000, 1360), "white"), 960, "example.com", look)
        self.assertEqual(img.size, (960, 54 + 653))


class ShootTest(unittest.TestCase):
    def test_urls(self):
        for bad in ("file:///etc/passwd", "javascript:alert(1)", "example.com", ""):
            with self.assertRaises(ValueError):
                shoot.check_url(bad)
        self.assertEqual(shoot.check_url("https://example.com"), "https://example.com")

    def test_capture_rules(self):
        ok = {"url": "https://a.com", "shots": [{"name": "home", "path": "/", "steps": [{"click": "a"}]}]}
        self.assertEqual(shoot.check_capture(ok), ok)
        for shots in ([], [{"path": "/"}], [{"name": "a"}, {"name": "a"}], [{"name": "a", "steps": [{"type": "x"}]}]):
            with self.assertRaises(ValueError):
                shoot.check_capture({**ok, "shots": shots})

    def test_capture_stays_in_folder_and_site(self):
        base = {"url": "https://a.com"}
        for shot in ({"name": "../x"}, {"name": "a/b"}, {"name": "/tmp/x"}, {"name": "ok", "path": "file:///etc/passwd"},
                     {"name": "ok", "path": "//b.com/"}, {"name": "ok", "path": "http://localhost:1/"}):
            with self.assertRaises(ValueError, msg=shot):
                shoot.check_capture({**base, "shots": [shot]})

    def test_links(self):
        hrefs = ["/a", "https://a.com/b?x=1", "https://other.com/c", "#top", "mailto:x@a.com", "/a", "/c", "/d"]
        self.assertEqual(shoot.pick_links("https://a.com/", hrefs), ["/a", "/b", "/c"])

    def test_skeleton(self):
        profile, capture = shoot.skeleton("x", "https://a.com/", "제목", None, ["/a"])
        self.assertEqual(profile["screens"], {"home": {"shot": 0}, "page1": {"shot": 1}})
        self.assertEqual(profile["brand"]["primary"], shoot.DEFAULT_COLOR)
        self.assertEqual(shoot.check_capture(capture)["shots"][1]["path"], "/a")

    def test_cli_input_errors(self):
        for argv in (["shoot", "--app", "../x", "--url", "https://a.com"], ["shoot", "--app", "x", "--url", "file:///a"],
                     ["compare", "--app", "gyubgames", "--llm", "command"]):
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(cli.main(argv), 2, argv)


if __name__ == "__main__":
    unittest.main()
