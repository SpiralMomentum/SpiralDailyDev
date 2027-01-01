"""카피 lint 테스트."""
from __future__ import annotations

import unittest

import marketing_auto.bridge  # noqa: F401
from marketing_auto.copygen.lint import lint_slides, numbers_in

SCREENS = {"a": {}, "b": {}, "c": {}, "d": {}}


def ok_slides():
    return [
        {"headline": "메모는\n[[짧게]]", "body": "바로 적어요", "screen": "a"},
        {"headline": "그게 전부예요", "body": "미, 메모", "screen": "b"},
        {"headline": "{{app.name}}", "body": "", "screen": ["a", "b"]},
        {"headline": "오늘 메모", "body": "칸은 두 개예요", "screen": "c", "with": ["d"]},
    ]


def lint(slides, facts=frozenset({2})):
    return lint_slides(slides, screens=SCREENS, facts_numbers=facts,
                       app_name="데일리", register="honorific")


def with_(idx, **kw):
    s = ok_slides()
    s[idx] = {**s[idx], **kw}
    return s


class LintTest(unittest.TestCase):
    def has(self, slides, kw, facts=frozenset({2})):
        self.assertTrue(any(kw in e for e in lint(slides, facts)), lint(slides, facts))

    def test_screen_name_leak(self):
        name = next(iter(SCREENS))
        bad = ok_slides()
        bad[0] = {**bad[0], "body": f"화면: {name}"}
        errs = lint(bad)
        self.assertEqual(sum("화면 이름" in e for e in errs), 2)
        self.assertFalse(any("화면 이름" in e for e in lint(ok_slides())))

    def test_ok(self):
        self.assertEqual(lint(ok_slides()), [])

    def test_slide_count(self):
        self.has(ok_slides()[:3], "장 수")

    def test_three_headline_lines(self):
        self.has(with_(0, headline="a\nb\nc"), "줄 수")

    def test_line_19_chars(self):
        self.has(with_(0, headline="가" * 19), "19자 > 18자")
        self.assertEqual(lint(with_(0, headline="[[가]]" + "가" * 17)), [])

    def test_app_name_expanded_for_length(self):
        self.has(with_(0, body="{{app.name}}" + "가" * 16), "19자 > 18자")

    def test_two_emphasis(self):
        self.has(with_(0, headline="[[a]] [[b]]"), "강조")
        self.has(with_(0, headline="[[a"), "강조")

    def test_unknown_screen(self):
        self.has(with_(0, screen="nope"), "화면")

    def test_empty_screen_list(self):
        self.has(with_(0, screen=[]), "화면 목록이 비어")

    def test_app_name_exact_ok(self):
        self.assertEqual(lint(with_(0, body="데일리 써요")), [])

    def test_app_name_variants_flagged(self):
        for bad in ("데 일리 써요", "데일 리", "데-일리", "데,일리"):
            with self.subTest(bad=bad):
                self.has(with_(0, body=bad), "앱 이름")

    def test_app_name_token_other_than_app_name(self):
        self.has(with_(0, body="{{app.title}}"), "앱 이름")

    def test_three_side_by_side(self):
        self.has(with_(0, screen=["a", "b"], **{"with": ["c", "d"]}), "합계")

    def test_two_plus_one_ok(self):
        self.assertFalse(any("합계" in e for e in lint(with_(0, screen=["a", "b"], **{"with": ["c"]}))))

    def test_three_side_by_side_list(self):
        self.has(with_(0, screen=["a", "b", "c"]), "나란히")

    def test_banned_word(self):
        self.has(with_(0, headline="가장 쉬운 메모"), "금지어")

    def test_hapsyo_ending(self):
        self.has(with_(0, body="바로 시작합니다"), "말투")
        self.has(with_(0, body="시작할까요 [[좋니까]]"), "말투")
        self.assertEqual(lint(with_(0, body="그게 전부예요\n미, 메모")), [])

    def test_honorific_declarative_endings(self):
        for body in ("직접 만들었다", "앱이 기억한다", "좋냐"):
            with self.subTest(body=body):
                self.has(with_(0, body=body), "말투")

    def test_honorific_no_false_positive(self):
        for body in ("아침마다", "바다"):
            with self.subTest(body=body):
                self.assertFalse(any("말투" in e for e in lint(with_(0, body=body))))

    def test_missing_key(self):
        s = ok_slides()
        del s[0]["screen"]
        self.has(s, "screen")

    def test_number_not_in_facts(self):
        self.has(with_(0, body="버튼은 3개예요"), "숫자")
        self.assertEqual(lint(with_(0, body="칸은 두 개예요")), [])
        self.has(with_(0, body="한 마리"), "숫자")

    def test_numbers_in(self):
        self.assertEqual(numbers_in("카드 한 장에 [[2개]], 하나만"), {1, 2})

    def test_numbers_in_native_word_boundary(self):
        self.assertEqual(numbers_in("열심히 둘러봐요"), frozenset())
        self.assertEqual(numbers_in("하나만 고르면 돼요"), {1})
        self.assertEqual(numbers_in("둘뿐이에요"), {2})
        self.assertEqual(numbers_in("열 개"), {10})

    def test_numbers_in_more_particles(self):
        self.assertEqual(numbers_in("하나로 끝"), {1})
        self.assertEqual(numbers_in("셋과 넷"), {3, 4})
        for text, n in (("둘의", 2), ("하나에", 1), ("둘와", 2), ("셋라도", 3),
                        ("하나부터", 1), ("셋까지", 3)):
            self.assertEqual(numbers_in(text), {n}, text)
        self.assertEqual(numbers_in("하나로운"), frozenset())

    def test_garbage_types_return_errors(self):
        for kw in ({"headline": 3}, {"body": None}, {"body": ["a"]}, {"screen": 5},
                   {"screen": [1]}, {"screen": {"a": 1}}, {"with": "a"}, {"with": [1]}):
            self.has(with_(1, **kw), "필드 형식")

    def test_non_dict_slide_returns_error(self):
        s = ok_slides()
        s[2] = "문자열"
        self.has(s, "slide[2]")

    def test_banned_word_after_app_name_expansion(self):
        errs = lint_slides(ok_slides(), screens=SCREENS, facts_numbers=frozenset({2}),
                           app_name="최고메모", register="honorific")
        self.assertTrue(any("금지어 '최고'" in e for e in errs), errs)


if __name__ == "__main__":
    unittest.main()
