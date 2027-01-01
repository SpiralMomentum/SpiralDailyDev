"""측정 기반 자동 수정 루프 테스트 (daily_memo 실제 데이터)."""
from __future__ import annotations

import copy
import json
import unittest
import warnings
from unittest import mock

import marketing_auto.bridge  # noqa: F401
from marketing_auto.autofix import loop
from marketing_auto.autofix.loop import ComboKey, ComboResult, build_preset, fix_combo, measure_all
from marketing_auto.autofix.rules import Escalate, Fix
from marketing_auto.bridge import kind, load_app, shots_of
from marketing_auto.inputs import existing_voices

APP = load_app("daily_memo")
SHOTS = shots_of(APP)
VOICES = existing_voices(APP)

# 경고 없는 조합 (1:1 은 maker 말투 전 장 경고 없음, 측정으로 확인)
CLEAN = ComboKey("maker", "screen_crop", "1:1")
# 화면 노출 높이 경고가 나는 실제 조합: 2026-12-07 측정에서 2번째 장(form) 만
# ['화면 노출 높이 ...% < 하한 60%'] 경고. 나머지 장은 경고 없음.
VH = ComboKey("question", "screen_crop", "9:16")
VH_SLIDE = 1
# 같은 말투의 다른 스타일 (누수 검사용)
OTHER = ComboKey("question", "screen_contain", "9:16")


def _kinds(warnings) -> list[str]:
    return [kind(w) for w in warnings]


def _vh_count(rows) -> int:
    return sum(_kinds(r["warnings"]).count("visible_height") for r in rows)


class LoopTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # tools/marketing(읽기 전용)의 measure_slide 가 스크린샷을 닫지 않아 나는 경고만 끈다
        warnings.filterwarnings("ignore", category=ResourceWarning, message=r"unclosed file .*/assets/shots/")
        cls.slides_in = copy.deepcopy(VOICES)
        cls.app_in = copy.deepcopy(APP)
        cls.other_before = measure_all(build_preset(OTHER, VOICES[OTHER.voice], APP), SHOTS)
        # fix_combo 는 조합당 수십 초라 한 번만 돌려 여러 테스트가 같이 쓴다
        cls.vh_result = fix_combo(VH, VOICES[VH.voice], APP, SHOTS)

    def test_combo_id(self):
        self.assertEqual(VH.id, "question_screen_crop_9x16")

    def test_no_warning_no_change(self):
        slides = VOICES[CLEAN.voice]
        before = measure_all(build_preset(CLEAN, slides, APP), SHOTS)
        self.assertFalse(any(r["warnings"] for r in before))
        res = fix_combo(CLEAN, slides, APP, SHOTS)
        self.assertIsInstance(res, ComboResult)
        self.assertEqual(res.fixes, ())
        self.assertEqual(res.escalations, ())
        self.assertEqual(list(res.slides), slides)
        self.assertEqual(dict(res.profile_add), {})
        self.assertFalse(res.regen_requested)
        self.assertEqual(res.warnings, ((),) * len(slides))

    def test_visible_height_fixed_or_escalated(self):
        before = measure_all(build_preset(VH, VOICES[VH.voice], APP), SHOTS)
        self.assertEqual([_kinds(r["warnings"]) for r in before][VH_SLIDE], ["visible_height"])
        res = self.vh_result
        after_vh = sum(_kinds(ws).count("visible_height") for ws in res.warnings)
        escalated = any(e.rule == "R3" for e in res.escalations)
        self.assertTrue(after_vh < _vh_count(before) or escalated, res)
        if res.fixes:
            f = res.fixes[0]
            self.assertEqual((f["round"], f["slide"], f["rule"]), (1, VH_SLIDE, "R3"))
            self.assertLess(len(f["warnings_after"]), len(f["warnings_before"]))
            json.dumps(list(res.fixes), ensure_ascii=False)  # 기록은 JSON 직렬화 가능
        # 최종 지표는 결과 상태를 다시 재면 같은 값
        profile = loop.apply_profile(APP, res.profile_add)
        again = measure_all(build_preset(VH, list(res.slides), profile), SHOTS)
        self.assertEqual(tuple(tuple(r["warnings"]) for r in again), res.warnings)
        self.assertEqual(tuple(r["metrics"] for r in again), res.metrics)

    def test_fix_does_not_leak_to_other_combo(self):
        # setUpClass 에서 VH 조합 fix_combo 전에 잰 OTHER 와, 그 후에 잰 OTHER 가 같아야 한다
        self.assertTrue(self.vh_result.fixes or self.vh_result.escalations)
        after = measure_all(build_preset(OTHER, VOICES[OTHER.voice], APP), SHOTS)
        self.assertEqual(after, self.other_before)
        self.assertEqual(VOICES, self.slides_in)  # 입력을 바꾸지 않는다
        self.assertEqual(APP, self.app_in)

    # VH 장 경고를 없애는 것으로 측정된 크롭 (form 과 같은 shot, 높이 0.60)
    GOOD = {"form__r3": {"shot": 1, "crop": [0, 0.04, 1, 0.64]}}

    def _fake(self, profile_add):
        """VH 장을 form__r3 로 바꾸는 Fix 하나 + Escalate."""
        def fake(kind_, i, slide, screens, shots, empty_band, *, warning=""):
            return [Fix("R3", 2, i, profile_add, {"screen": "form__r3"}),
                    Escalate("R3", i, warning, "fake")]
        return fake

    def test_rollback_when_new_warning(self):
        # 대조군: 같은 Fix 에 독이 없으면 채택된다 (장 VH_SLIDE 의 경고가 줄어든다)
        with mock.patch.object(loop, "candidates", self._fake(self.GOOD)):
            ok = fix_combo(VH, VOICES[VH.voice], APP, SHOTS)
        self.assertEqual([f["patch"] for f in ok.fixes], [{"screen": "form__r3"}])
        self.assertEqual([f["before"] for f in ok.fixes], [{"screen": VOICES[VH.voice][VH_SLIDE]["screen"]}])
        # 독: list_top 을 빈 화면이 많은 shot 3 으로 덮어써 다른 장(0, 2)에 새 경고 kind(empty_band)를
        # 만든다 (측정 확인). 장 VH_SLIDE 경고는 여전히 줄지만 채택되면 안 된다.
        poison = {**self.GOOD, "list_top": {"shot": 3}}
        with mock.patch.object(loop, "candidates", self._fake(poison)):
            res = fix_combo(VH, VOICES[VH.voice], APP, SHOTS)
        self.assertEqual(res.fixes, ())
        self.assertEqual(list(res.slides), VOICES[VH.voice])
        self.assertEqual(dict(res.profile_add), {})
        self.assertEqual([(e.rule, e.slide, e.reason) for e in res.escalations], [("R3", VH_SLIDE, "fake")])
        self.assertTrue(res.escalations[0].warning.startswith("화면 노출 높이"))

    def test_adoptable_rejects_count_increase_on_other_slide(self):
        before = [{"warnings": ["화면 노출 높이 1"]}, {"warnings": ["화면 배율 1"]}]
        ok = [{"warnings": []}, {"warnings": ["화면 배율 1"]}]
        worse = [{"warnings": []}, {"warnings": ["화면 배율 1", "화면 배율 2"]}]  # 종류는 같고 개수만 늘어남
        self.assertTrue(loop.adoptable(before, ok, 0))
        self.assertFalse(loop.adoptable(before, worse, 0))

    def test_no_adopt_when_other_slide_count_grows(self):
        # 실제 측정은 장마다 kind 가 한 번씩만 나와 '같은 kind 개수 증가' 를 만들 수 없어
        # 측정과 프리셋도 가짜로 바꾼다. 장 0 수정이 장 1 경고를 같은 kind 로 하나 더 만든다.
        def fake_preset(key, slides, profile, style=None):
            return {"slides": list(slides)}

        def fake_measure(preset, shots):
            fixed = preset["slides"][0].get("tag")
            one = {"metrics": {}, "warnings": [] if fixed else ["화면 노출 높이 1"]}
            two = {"metrics": {}, "warnings": ["화면 배율 1", *(["화면 배율 2"] if fixed == "bad" else [])]}
            return [one, two]

        def fake_cands(tag):
            def fake(kind_, i, slide, screens, shots, empty_band, *, warning=""):
                return iter([Fix("R3", 1, i, {}, {"tag": tag}), Escalate("R3", i, warning, "fake")])
            return fake

        slides = [{"screen": "form"}, {"screen": "list"}]
        with mock.patch.object(loop, "build_preset", fake_preset), \
                mock.patch.object(loop, "measure_all", fake_measure):
            with mock.patch.object(loop, "candidates", fake_cands("good")):
                ok = fix_combo(VH, slides, APP, SHOTS, max_rounds=1)
            with mock.patch.object(loop, "candidates", fake_cands("bad")):
                bad = fix_combo(VH, slides, APP, SHOTS, max_rounds=1)
        self.assertEqual([f["patch"] for f in ok.fixes], [{"tag": "good"}])
        self.assertEqual([f["before"] for f in ok.fixes], [{"tag": None}])  # 없던 키는 None
        self.assertEqual(bad.fixes, ())
        self.assertEqual([e.reason for e in bad.escalations], ["fake"])

    def test_regen_stops_loop(self):
        def fake(kind_, i, slide, screens, shots, empty_band, *, warning=""):
            return [Fix("R6", 1, i, {}, {"__regen__": True}), Escalate("R6", i, warning, "x")]
        with mock.patch.object(loop, "candidates", fake):
            res = fix_combo(VH, VOICES[VH.voice], APP, SHOTS)
        self.assertTrue(res.regen_requested)
        self.assertEqual((res.fixes, res.escalations), ((), ()))

    def test_rounds_follow_slide_then_warning_order(self):
        # mutter/screen_contain 9:16: 장 1 [노출 높이, 배율], 장 3 [노출 높이] (측정 확인)
        key = ComboKey("mutter", "screen_contain", "9:16")

        def esc_only(kind_, i, slide, screens, shots, empty_band, *, warning=""):
            return [Escalate("X", i, warning, kind_)]
        with mock.patch.object(loop, "candidates", esc_only):
            res = fix_combo(key, VOICES[key.voice], APP, SHOTS, max_rounds=2)
        self.assertEqual([(e.slide, e.reason) for e in res.escalations], [(1, "visible_height"), (1, "scale")])
        self.assertEqual(res.fixes, ())

    def test_idempotent(self):
        res = self.vh_result
        again = fix_combo(VH, list(res.slides), loop.apply_profile(APP, res.profile_add), SHOTS)
        self.assertEqual(again.fixes, ())
        self.assertEqual(again.warnings, res.warnings)


if __name__ == "__main__":
    unittest.main()
