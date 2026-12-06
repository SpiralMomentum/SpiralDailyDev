"""입력(사실 목록, 말투, 조합) 테스트."""
from __future__ import annotations

import unittest

import marketing_auto.bridge  # noqa: F401
from marketing_auto.bridge import load_app
from marketing_auto.copygen.lint import lint_slides
from marketing_auto.inputs import (
    Fact, combos_for, existing_voices, facts_numbers, load_facts,
    load_voice_defs, video_combos,
)

APPS = ("daily_memo", "luck_insight", "world_of_beast")
# 기존 카피 중 lint 를 통과하지 못하는 문장. (앱, 말투) -> {lint 메시지: 사유}.
# 스펙 8절: 기존 쪽 렌더는 막지 않는다. 숫자 사실 부족이 아니라 lint 규칙과의 불일치라서 여기에 기록한다.
KNOWN_EXISTING_VIOLATIONS: dict[tuple[str, str], dict[str, str]] = {
    ("daily_memo", "maker"): {
        "slide[1].body: 한 줄 19자 > 18자":
            "'입력 칸은 두 개, 버튼은 하나예요' 가 19자 (기존 문장 길이 초과)",
    },
    ("luck_insight", "mutter"): {
        "slide[0].headline: 말투 위반 '아침마다'":
            "부사 '아침마다' 의 '다' 를 해라체 어미로 오인 (lint 말투 규칙 오탐 의심)",
    },
}


def app(name):
    return load_app(name)


class InputsTest(unittest.TestCase):
    def test_combos_daily_memo(self):
        a = app("daily_memo")
        self.assertEqual(len(combos_for(a, existing_voices(a))), 23)

    def test_combos_fallback(self):
        # 계획서는 32 로 적었으나 STYLES 는 15개 -> 2 x 15 = 30 (STYLES 길이로 계산)
        n = len(marketing_auto.bridge.STYLES)
        self.assertEqual(n, 15)
        self.assertEqual(len(combos_for(app("luck_insight"), ["mutter", "facts"])), 2 * n)

    def test_combos_fallback_sorted(self):
        c = combos_for(app("luck_insight"), ["mutter", "facts"])
        self.assertEqual(c, sorted(c))

    def test_combos_drops_unknown_voice(self):
        c = combos_for(app("daily_memo"), ["mutter"])
        self.assertTrue(c and all(v == "mutter" for v, _ in c))

    def test_legacy_excluded(self):
        self.assertNotIn("legacy_ig_carousel", existing_voices(app("daily_memo")))
        self.assertEqual(list(existing_voices(app("daily_memo"))),
                         ["mutter", "maker", "question", "facts"])

    def test_video_combos(self):
        self.assertEqual(video_combos([("a", "x"), ("b", "y"), ("c", "z")]),
                         [("a", "x"), ("b", "y")])

    def test_voice_defs(self):
        d = load_voice_defs()
        self.assertEqual(set(d), {"mutter", "maker", "question", "facts"})
        self.assertEqual(d["facts"], "사실 나열. 숫자와 기능 이름 위주로 짧게")

    def test_facts_screens_exist(self):
        for name in APPS:
            facts = load_facts(name)
            self.assertTrue(facts)
            self.assertIsInstance(facts[0], Fact)

    def test_facts_numbers(self):
        self.assertEqual(facts_numbers(load_facts("luck_insight")), frozenset({1, 4}))

    def test_existing_copy_passes_lint(self):
        for name in APPS:
            a = app(name)
            nums = facts_numbers(load_facts(name))
            for voice, slides in existing_voices(a).items():
                with self.subTest(app=name, voice=voice):
                    errs = lint_slides(slides, screens=a["screens"], facts_numbers=nums,
                                       app_name=a["name"], register=a["register"])
                    known = KNOWN_EXISTING_VIOLATIONS.get((name, voice), {})
                    self.assertEqual([e for e in errs if e not in known], [])
                    self.assertEqual(set(known) - set(errs), set(), "낡은 예외 항목")


if __name__ == "__main__":
    unittest.main()
