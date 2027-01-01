import tempfile
import unittest
from pathlib import Path

import marketing_auto.bridge  # noqa: F401
from marketing_auto.bridge import STYLES, load_app, shots_of
from marketing_auto.autofix.loop import ComboKey, build_preset, measure_all
from marketing_auto.inputs import load_facts
from marketing_auto.normalize import normalize, strip_focus
from marketing_auto.normalize.crops import clean_starts, leaves_strip
from marketing_auto.normalize.headline import break_lines, emphasize, fit_size, settle_caption, shape_slide
from marketing_auto.normalize.planner import matching_fact, overlap, shot_choices

NAME = "미, 메모"


class HeadlineTest(unittest.TestCase):
    def test_one_line_is_broken_evenly(self):
        self.assertEqual(break_lines("날짜는 자동으로 남아요", NAME), "날짜는\n자동으로 남아요")

    def test_existing_break_and_short_title_untouched(self):
        self.assertEqual(break_lines("가나\n다라마바", NAME), "가나\n다라마바")
        self.assertEqual(break_lines("별 하나", NAME), "별 하나")

    def test_emphasis_is_not_split(self):
        self.assertIn("[[두 개]]", break_lines("입력 칸은 [[두 개]] 뿐이에요", NAME))

    def test_emphasize_prefers_count(self):
        self.assertEqual(emphasize("추가 버튼은\n하나만 있어요"), "추가 버튼은\n[[하나]]만 있어요")
        self.assertEqual(emphasize("입력 칸은\n두 개예요"), "입력 칸은\n[[두 개]]예요")

    def test_emphasize_word_without_particle(self):
        self.assertEqual(emphasize("날짜는\n자동으로 남아요"), "날짜는\n[[자동으로]] 남아요")
        self.assertEqual(emphasize("어떤 질문을\n하고 싶나요?"), "어떤 [[질문]]을\n하고 싶나요?")

    def test_emphasize_covers_whole_phrase(self):
        self.assertEqual(emphasize("1등 기록을\n모아 보세요"), "[[1등 기록]]을\n모아 보세요")
        self.assertEqual(emphasize("별 하나로\n즐겨찾기"), "[[별 하나]]로\n즐겨찾기")
        self.assertEqual(emphasize("확인해 보세요\n목록과 지도로"), "확인해 보세요\n[[목록과 지도]]로")

    def test_lopsided_break_is_rebalanced_without_splitting_count(self):
        self.assertEqual(break_lines("제목과 내용 두 개 입력칸\n있어요", NAME), "제목과 내용 두 개\n입력칸 있어요")

    def test_count_inside_a_word_is_ignored(self):
        self.assertNotIn("[[한 장]]", emphasize("착한 장보기\n목록이에요"))

    def test_emphasize_skips_app_name_and_keeps_existing(self):
        self.assertEqual(emphasize("혼잣말처럼 적는\n{{app.name}}"), "[[혼잣말]]처럼 적는\n{{app.name}}")
        self.assertEqual(emphasize("[[가나]]\n다라"), "[[가나]]\n다라")

    def test_shape_keeps_letters_and_moves_emphasis_to_headline(self):
        src = {"headline": "날짜는 자동으로 남아요", "body": "[[자동 기록]]\n핵심 기능", "screen": "x"}
        out = shape_slide(src, NAME)
        self.assertEqual(out["body"], "자동 기록 핵심 기능")
        self.assertEqual(out["headline"].count("[["), 1)
        self.assertEqual("".join(out["headline"].replace("[[", "").replace("]]", "").split()), "날짜는자동으로남아요")
        self.assertEqual(src["body"], "[[자동 기록]]\n핵심 기능")

    def test_app_name_is_not_split(self):
        self.assertEqual(emphasize("럭 인사이트", "럭 인사이트"), "[[럭 인사이트]]")

    def test_one_line_title_keeps_body_position(self):
        preset = {"canvas": {"width_px": 1080, "height_px": 1000},
                  "typography": {"headline": {"size_px": 80, "line_height": 1.25}, "families": {"headline": "system_sd_gothic"}},
                  "layers": [{"type": "caption", "margin_top_pct": 8, "margin_x_pct": 7}],
                  "slides": [{"headline": "한 줄"}, {"headline": "두\n줄"}]}
        out = settle_caption(preset)["slides"]
        self.assertEqual(out[0]["layers"]["caption"]["margin_top_pct"], 18.0)
        self.assertEqual(out[1], {"headline": "두\n줄"})

    def test_fit_size_shrinks_only_when_needed(self):
        font = "system_sd_gothic"
        self.assertEqual(fit_size(["짧은\n제목"], NAME, 930, 72, font), 72)
        self.assertLess(fit_size(["가나다라마바사아 자차카타파하거너\n나"], NAME, 930, 72, font), 72)


class PlannerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.app, cls.facts = load_app("daily_memo"), load_facts("daily_memo")
        cls.shots = shots_of(cls.app)
        cls.plain = strip_focus(cls.shots, Path(cls.tmp.name))
        same = {"headline": "날짜는 자동으로 남아요", "body": "수정일과 생성일이 기록돼요"}
        cls.slides = [{**same, "screen": "form", "with": ["list"]}, {**same, "screen": ["form", "list"]},
                      {**same, "screen": "appbar"}, {**same, "screen": "dates", "with": ["item"]}]

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def plan(self, style):
        return normalize(self.slides, self.app, self.facts, self.shots, self.plain, STYLES[style])

    def test_strip_focus_drops_sidecar(self):
        self.assertEqual([p.suffix for p in sorted(Path(self.tmp.name).iterdir())], [".png"] * len(self.shots))

    def test_single_screen_without_warnings_or_cut(self):
        slides, app, style = self.plan("screen_crop")
        self.assertTrue(all(isinstance(s["screen"], str) and "with" not in s for s in slides))
        rows = measure_all(build_preset(ComboKey("v", "screen_crop", "1:1"), slides, app, style), self.plain)
        self.assertEqual([r["warnings"] for r in rows], [[]] * 4)
        for s in slides:
            e = app["screens"][s["screen"]]
            path = str(self.plain[e["shot"]])
            self.assertFalse(leaves_strip(path, 0, round(e["crop"][1] * 2688)))

    def test_stack_always_has_two_different_shots(self):
        slides, app, _ = self.plan("stack_dark")
        for s in slides:
            self.assertEqual(len(s["with"]), 1)
            self.assertNotEqual(app["screens"][s["with"][0]]["shot"], app["screens"][s["screen"]]["shot"])

    def test_same_shot_shows_another_part(self):
        slides, app, _ = self.plan("screen_crop")
        a, b = (app["screens"][slides[i]["screen"]] for i in (2, 3))
        self.assertEqual(a["shot"], b["shot"])
        self.assertNotEqual(a["crop"], b["crop"])

    def test_deterministic_and_input_untouched(self):
        before = repr((self.slides, self.app))
        self.assertEqual(self.plan("edge_diag"), self.plan("edge_diag"))
        self.assertEqual(repr((self.slides, self.app)), before)

    def test_text_only_keeps_profile(self):
        slides, app, _ = self.plan("text_only")
        self.assertEqual(app, self.app)
        self.assertTrue(all("[[" in s["headline"] for s in slides))

    def test_clean_starts_include_top(self):
        self.assertEqual(clean_starts(str(self.plain[0]), 0, 1242)[0], 0)

    def test_overlap(self):
        self.assertEqual(overlap((0, 0, 1, 100), (0, 50, 1, 150)), 0.5)


class ShotChoiceTest(unittest.TestCase):
    def test_matching_fact_wins_when_model_listed_several(self):
        app, facts = load_app("world_of_beast"), load_facts("world_of_beast")
        slide = {"headline": "목록과 지도\n두 가지로 봐요", "body": "", "screen": ["list", "map"]}
        self.assertEqual(matching_fact(slide, facts).screen, "map")
        self.assertEqual(shot_choices(slide, app["screens"], facts), [3, 0])

    def test_unrelated_text_keeps_model_choice(self):
        app, facts = load_app("world_of_beast"), load_facts("world_of_beast")
        self.assertEqual(shot_choices({"headline": "안녕하세요", "body": "", "screen": "detail"}, app["screens"], facts), [1])


class PipelinePlannerTest(unittest.TestCase):
    def test_raw_layout_leaves_model_choice(self):
        from marketing_auto.pipeline import make_planner
        app, slides = load_app("daily_memo"), [{"headline": "가나", "body": "", "screen": ["form", "list"]}]
        plan = make_planner(app, (), shots_of(app), None)(ComboKey("v", "stack_dark", "1:1"), slides)
        self.assertEqual((plan.slides, plan.app, plan.style), (tuple(slides), app, STYLES["stack_dark"]))


if __name__ == "__main__":
    unittest.main()
