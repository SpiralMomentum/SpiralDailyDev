"""카피 생성(프롬프트, 재시도) 테스트."""
from __future__ import annotations

import json
import unittest

import marketing_auto.bridge  # noqa: F401
from marketing_auto.bridge import load_app
from marketing_auto.copygen import lint
from marketing_auto.copygen.generate import VoiceResult, generate_copy, generate_voice
from marketing_auto.copygen.prompt import SCHEMA, build_messages
from marketing_auto.inputs import existing_voices, load_facts, load_voice_defs
from marketing_auto.llm import FixtureProvider, ProviderUnavailable

APP = load_app("daily_memo")
FACTS = load_facts("daily_memo")

GOOD = json.dumps({"slides": [
    {"headline": "제목 쓰고\n[[내용]] 쓰고", "body": "추가 버튼이면 끝", "screen": "form"},
    {"headline": "칸은\n[[두 개]]뿐", "body": "버튼은 하나예요", "screen": "form"},
    {"headline": "수정일과 생성일은\n저절로 남아요", "body": "", "screen": "list_top"},
    {"headline": "{{app.name}}", "body": "메모만 적어요", "screen": ["list_top", "dates"]},
]}, ensure_ascii=False)
BAD_19 = json.dumps({"slides": [
    {"headline": "가나다라마바사아자차카타파하가나다라마", "body": "", "screen": "form"},
] * 4}, ensure_ascii=False)


class Recorder:
    name, model = "rec", "rec"

    def __init__(self, inner):
        self.inner, self.calls = inner, []

    def generate(self, messages, schema):
        self.calls.append(messages)
        return self.inner.generate(messages, schema)


def gen(responses, **kw):
    return generate_voice(FixtureProvider(responses), APP, "mutter", "혼잣말", FACTS, **kw)


class GenerateTest(unittest.TestCase):
    def test_good_fixture_passes_lint(self):
        self.assertEqual(lint.lint_slides(
            json.loads(GOOD)["slides"], screens=APP["screens"],
            facts_numbers=frozenset({1, 2}), app_name=APP["name"], register=APP["register"]), [])

    def test_first_try_ok(self):
        r = gen([GOOD])
        self.assertEqual((r.attempts, r.slides is not None, r.errors), (1, True, ()))
        self.assertIsInstance(r.slides, tuple)

    def test_retry_carries_errors(self):
        rec = Recorder(FixtureProvider([BAD_19, GOOD]))
        r = generate_voice(rec, APP, "mutter", "혼잣말", FACTS)
        self.assertEqual(r.attempts, 2)
        self.assertIsNotNone(r.slides)
        self.assertNotIn("19자", rec.calls[0][1]["content"])
        self.assertIn("19자", rec.calls[1][1]["content"])

    def test_json_error_is_retry_reason(self):
        rec = Recorder(FixtureProvider(["not json", GOOD]))
        r = generate_voice(rec, APP, "mutter", "혼잣말", FACTS)
        self.assertEqual(r.attempts, 2)
        self.assertIn("JSON 형식 오류", rec.calls[1][1]["content"])

    def test_missing_slides_is_retry_reason(self):
        for bad in ('{"foo": 1}', '{"slides": "x"}'):
            rec = Recorder(FixtureProvider([bad, GOOD]))
            r = generate_voice(rec, APP, "mutter", "혼잣말", FACTS)
            self.assertEqual(r.attempts, 2, bad)
            self.assertIn("slides", rec.calls[1][1]["content"])

    def test_garbage_slide_types_do_not_crash(self):
        bad = json.dumps({"slides": [{"headline": 1, "body": [], "screen": 3}] * 4})
        r = gen([bad, GOOD])
        self.assertEqual(r.attempts, 2)

    def test_voice_dropped_after_three_failures(self):
        r = gen(["not json", BAD_19, BAD_19])
        self.assertIsNone(r.slides)
        self.assertEqual(r.attempts, 3)
        self.assertTrue(r.errors)

    def test_initial_errors_seed_first_prompt(self):
        rec = Recorder(FixtureProvider([GOOD]))
        r = generate_voice(rec, APP, "mutter", "혼잣말", FACTS, initial_errors=["slide[2] 캡션 영역 초과, 더 짧게"])
        self.assertEqual(r.attempts, 1)
        self.assertIn("slide[2] 캡션 영역 초과, 더 짧게", rec.calls[0][1]["content"])

    def test_max_attempts_param(self):
        r = gen([BAD_19], max_attempts=1)
        self.assertEqual((r.attempts, r.slides), (1, None))

    def test_provider_errors_propagate(self):
        class Down:
            name, model = "d", "d"

            def generate(self, m, s):
                raise ProviderUnavailable("꺼짐")
        with self.assertRaises(ProviderUnavailable):
            generate_voice(Down(), APP, "mutter", "x", FACTS)

    def test_generate_copy_per_voice(self):
        out = generate_copy(FixtureProvider([GOOD]), APP, {"a": "x", "b": "y"}, FACTS)
        self.assertEqual(set(out), {"a", "b"})
        self.assertTrue(all(isinstance(v, VoiceResult) and v.slides for v in out.values()))

    def test_prompt_has_no_existing_copy(self):
        text = json.dumps(build_messages(APP, "mutter", "혼잣말", FACTS), ensure_ascii=False)
        self.assertNotIn("장보기 목록 적다가", text)
        for slides in existing_voices(APP).values():
            for s in slides:
                for key in ("headline", "body"):
                    for line in str(s.get(key, "")).split("\n"):
                        # 사실 목록 문구와 겹치는 짧은 줄은 사실에서 온 것이므로 제외
                        if len(line) >= 6 and not any(line in f.text for f in FACTS):
                            self.assertNotIn(line, text, line)

    def test_prompt_lists_facts_and_screens(self):
        msgs = build_messages(APP, "mutter", "혼잣말 메모체", FACTS)
        self.assertEqual([m["role"] for m in msgs], ["system", "user"])
        user = msgs[1]["content"]
        for f in FACTS:
            self.assertIn(f.text, user)
            self.assertIn(f.screen, user)
        self.assertIn(APP["name"], user)
        self.assertIn("mutter", user)
        self.assertIn("혼잣말 메모체", user)
        self.assertIn("form_full", user)
        self.assertNotIn("이전 시도", user)
        self.assertFalse(any("__r" in n for n in user.split("쓸 수 있는 화면 이름:")[1].split(", ")))

    def test_prompt_errors_only_when_given(self):
        user = build_messages(APP, "m", "d", FACTS, ["slide[0].headline: 한 줄 19자 > 18자"])[1]["content"]
        self.assertIn("이전 시도", user)
        self.assertIn("19자", user)

    def test_system_prompt_uses_lint_constants(self):
        system = build_messages(APP, "m", "d", FACTS)[0]["content"]
        for word in lint.BANNED:
            self.assertIn(word, system)
        for token in ("{{app.name}}", "[[", "\\n", "해요체", str(lint.MAX_LINE_CHARS),
                      str(lint.MAX_SCREENS_TOTAL), str(lint.MAX_SIDE_BY_SIDE)):
            self.assertIn(token, system)

    def test_schema_shape(self):
        self.assertEqual(SCHEMA["properties"]["slides"]["minItems"], 4)
        self.assertEqual(SCHEMA["required"], ["slides"])

    def test_schema_derived_from_lint(self):
        slides = SCHEMA["properties"]["slides"]
        self.assertEqual((slides["minItems"], slides["maxItems"]), (lint.SLIDE_COUNT, lint.SLIDE_COUNT))
        screen_arr = slides["items"]["properties"]["screen"]["anyOf"][1]
        self.assertEqual(screen_arr["minItems"], 1)

    def test_voice_defs_flow(self):
        out = generate_copy(FixtureProvider([GOOD]), APP, load_voice_defs(), FACTS)
        self.assertEqual(set(out), set(load_voice_defs()))


if __name__ == "__main__":
    unittest.main()
