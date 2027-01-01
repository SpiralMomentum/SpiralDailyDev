"""고급형 스타일: 색, 이어지는 배경, 들어 올릴 덩어리, 기존 스타일 불변, 세 앱 x 두 비율."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from PIL import Image, ImageChops, ImageDraw

from marketing_auto import bridge
from marketing_auto.autofix.loop import ComboKey, build_preset, measure_all
from marketing_auto.inputs import combos_for, existing_voices, load_facts
from marketing_auto.normalize import normalize, strip_focus
from marketing_auto.pipeline import ASSETS_DIR
from marketing_auto.premium import PREMIUM_STYLES, dress, lift, register, tall, tones
from marketing_auto.premium.backdrop import BACKDROPS
from marketing_auto.premium.device import settle
from template.checks import contrast
from template.render import render_slide
import variations

APPS = ("daily_memo", "luck_insight", "world_of_beast")
FONTS = bridge.AUTO_DIR / "assets" / "fonts"
SETS = {"light": (tones.light_tones, ("near", "base")), "paper": (tones.paper_tones, ("base",)),
        "solid": (tones.solid_tones, ("base", "disc")), "night": (tones.night_tones, ("base", "top"))}


def slides_of(app):
    voices = existing_voices(app)
    return voices[sorted(voices)[0]]


class TonesTest(unittest.TestCase):
    def test_글자색은_배경과_대비_4_5_이상(self):
        for app_id in APPS:
            primary = bridge.load_app(app_id)["brand"]["primary"]
            for name, (make, grounds) in SETS.items():
                t = make(primary)
                for ground in grounds:
                    for ink in ("ink", "sub"):
                        with self.subTest(app=app_id, tones=name, ground=ground, ink=ink):
                            self.assertGreaterEqual(contrast(t[ink], t[ground]), 4.5)
                    with self.subTest(app=app_id, tones=name, ground=ground, ink="accent"):
                        self.assertGreaterEqual(contrast(t["accent"], t[ground]), 3.0)   # 큰 글자 기준

    def test_hex_왕복(self):
        for color in ("#FFC107", "#123456", "#808080"):
            back = tones.to_hex(tones.to_lch(color))
            self.assertLessEqual(max(abs(int(color[i:i + 2], 16) - int(back[i:i + 2], 16)) for i in (1, 3, 5)), 2)


class BackdropTest(unittest.TestCase):
    def test_이웃한_장의_경계가_이어진다(self):
        size = (360, 360)
        for kind, name in (("flow", "light"), ("discs", "solid"), ("night", "night")):
            t = SETS[name][0]("#FF8F33")
            pages = [BACKDROPS[kind](size, i, 4, t) for i in range(4)]
            for i in range(3):
                left = pages[i].crop((size[0] - 1, 0, size[0], size[1]))
                right = pages[i + 1].crop((0, 0, 1, size[1]))
                gap = list(ImageChops.difference(left, right).convert("L").getdata())
                with self.subTest(kind=kind, seam=i):
                    self.assertLess(sum(gap) / len(gap), 4)

    def test_같은_입력이면_같은_그림(self):
        t = tones.light_tones("#FF8F33")
        self.assertEqual(BACKDROPS["flow"]((120, 120), 1, 4, t).tobytes(), BACKDROPS["flow"]((120, 120), 1, 4, t).tobytes())


class DressTest(unittest.TestCase):
    def test_기존_스타일의_프리셋은_그대로(self):
        app = bridge.load_app("luck_insight")
        slides = slides_of(app)
        for name, style in variations.STYLES.items():
            with self.subTest(style=name):
                before = variations.style_preset("x", slides, app, style)
                self.assertEqual(before, bridge.style_preset("x", slides, app, style))
                self.assertEqual(before, tall(before))

    def test_register_는_한_번만_감싸고_look_이_없으면_원래_함수를_부른다(self):
        table = {k: (lambda canvas, layer, ctx, k=k: k) for k in ("background", "caption", "screen")}
        register(table)
        once = dict(table)
        register(table)
        self.assertEqual(once, table)
        self.assertEqual([table[k](None, {}, None) for k in table], ["background", "caption", "screen"])

    def test_입력을_바꾸지_않는다(self):
        app = bridge.load_app("luck_insight")
        style = PREMIUM_STYLES["premium_flow"]
        base = variations.style_preset("x", slides_of(app), app, style)
        kept = repr(base)
        dress(base, app, style)
        self.assertEqual(kept, repr(base))


class MotionTest(unittest.TestCase):
    def test_고급형만_등장_뒤에_멈춘다(self):
        app = bridge.load_app("luck_insight")
        drift = lambda s: bridge.motion_for(bridge.vertical(bridge.style_preset("x", slides_of(app), app, s))).drift_px  # noqa: E731
        self.assertEqual(drift(PREMIUM_STYLES["premium_flow"]), 0)
        self.assertEqual(drift(bridge.STYLES["screen_crop"]), bridge.Motion().drift_px)


class LiftTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)

    def _image(self, name, draw):
        img = Image.new("RGB", (1000, 1800), "white")
        draw(ImageDraw.Draw(img))
        path = Path(self.dir.name) / name
        img.save(path)
        return str(path)

    @staticmethod
    def _text(d, top, rows=3):
        for r in range(rows):
            for x in range(80, 700, 20):
                d.rectangle((x, top + r * 50, x + 8, top + r * 50 + 28), fill="black")

    def test_구분선_사이의_덩어리를_고른다(self):
        def draw(d):
            for k in range(5):
                d.rectangle((0, k * 300 + 296, 1000, k * 300 + 299), fill="#BBBBBB")
                self._text(d, k * 300 + 60, rows=4 if k == 2 else 2)
        box = lift.pick(self._image("list.png", draw), (0, 0, 1000, 1500))
        self.assertTrue(600 <= box[1] < box[3] <= 900, box)

    def test_빈_화면과_어두운_화면에서는_고르지_않는다(self):
        self.assertIsNone(lift.pick(self._image("empty.png", lambda d: None), (0, 0, 1000, 1500)))

        def dark(d):
            d.rectangle((0, 0, 1000, 1800), fill="#444444")
            self._text(d, 400)
        self.assertIsNone(lift.pick(self._image("dark.png", dark), (0, 0, 1000, 1500)))

    def test_항목_중간에서_시작하면_알아챈다(self):
        def draw(d):
            for k in range(5):
                d.rectangle((0, k * 300 + 296, 1000, k * 300 + 299), fill="#BBBBBB")
                self._text(d, k * 300 + 60)
        path = self._image("items.png", draw)
        self.assertTrue(lift.starts_item(path, 302))
        self.assertFalse(lift.starts_item(path, 400))

    def test_settle_은_글자를_가르지_않는_자리를_고른다(self):
        busy = range(95, 130)
        y = settle(100, 50, (0, 400), lambda v: v not in busy)
        self.assertTrue(y not in busy and y + 50 not in busy, y)


class CombosTest(unittest.TestCase):
    def test_조합을_적어_둔_앱은_지목할_때만_더한다(self):
        app = bridge.load_app("daily_memo")
        base = combos_for(app, ["facts"])
        self.assertFalse([c for c in base if c[1] in PREMIUM_STYLES])
        more = combos_for(app, ["facts"], [("facts", "premium_flow"), ("none", "premium_flow"), ("facts", "no_such")])
        self.assertEqual(more, base + [("facts", "premium_flow")])


class StylesTest(unittest.TestCase):
    def test_글꼴과_라이선스_파일이_있다(self):
        for s in PREMIUM_STYLES.values():
            self.assertTrue(Path(s["font"]).is_file())
        self.assertIn("SIL OPEN FONT LICENSE", (FONTS / "Hahmlet-OFL.txt").read_text(encoding="utf-8").upper())
        self.assertIn("SIL OPEN FONT LICENSE", (FONTS / "Pretendard-LICENSE.txt").read_text(encoding="utf-8").upper())

    def test_입체_스타일은_네_장의_각도가_모두_다르다(self):
        poses = [tuple(p[0].values()) for p in PREMIUM_STYLES["premium_studio3d"]["poses_by_slide"]]
        self.assertEqual(len(set(poses)), 4)
        self.assertTrue(all(abs(yaw) >= 15 for yaw, _, _ in poses))

    def test_세_앱_두_비율에서_대비와_캡션_경고가_없고_그려진다(self):
        with tempfile.TemporaryDirectory() as tmp:
            for app_id in APPS:
                app = bridge.load_app(app_id)
                shots, facts = bridge.shots_of(app), load_facts(app_id)
                plain = strip_focus(shots, Path(tmp) / app_id)
                for name, style in PREMIUM_STYLES.items():
                    for aspect in ("1:1", "9:16"):
                        with self.subTest(app=app_id, style=name, aspect=aspect):
                            done, prof, used = normalize(slides_of(app), app, facts, shots, plain, style, aspect)
                            preset = build_preset(ComboKey("v", name, aspect), done, prof, used)
                            kinds = {bridge.kind(w) for row in measure_all(preset, plain) for w in row["warnings"]}
                            self.assertFalse(kinds & {"contrast", "caption_overflow"}, kinds)
                            img = render_slide(preset, 0, plain, ASSETS_DIR)
                            self.assertEqual(img.size, (1080, 1080 if aspect == "1:1" else 1920))


if __name__ == "__main__":
    unittest.main()
