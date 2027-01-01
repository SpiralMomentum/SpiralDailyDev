"""run 파이프라인과 CLI 테스트 (luck_insight 실제 데이터, 기존 카피를 그대로 응답하는 fixture).

전체 조합은 수 분이 걸려 `only` 로 1:1 조합 2개(+ 9:16 2개)만 돌린다.
- facts x screen_contain: 1:1 에서 3번째 장 노출 높이 경고(R3 수정 대상)
- mutter x screen_crop: 1:1 에서 4번째 장 좌우 여백 경고(side_margin, 수정 규칙 없음 -> 보고)
(2026-12-07 measure_all 측정)
"""
from __future__ import annotations

import contextlib
import copy
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import warnings
from pathlib import Path
from unittest import mock

import yaml

import marketing_auto.bridge  # noqa: F401
from marketing_auto import pipeline
from marketing_auto.autofix.loop import ComboKey, ComboResult
from marketing_auto.bridge import AUTO_DIR, MARKETING_DIR, load_app
from marketing_auto.inputs import existing_voices
from marketing_auto.llm import FixtureProvider

APP_ID = "luck_insight"
APP = load_app(APP_ID)
VOICES = existing_voices(APP)
ONLY = [("mutter", "screen_crop"), ("facts", "screen_contain")]  # 순서는 combos_for 가 정한다
EXPECTED_1x1 = ["facts_screen_contain_1x1", "mutter_screen_crop_1x1"]
EXPECTED_9x16 = ["facts_screen_contain_9x16", "mutter_screen_crop_9x16"]
TOOLS = AUTO_DIR.parent


def fixture_provider() -> FixtureProvider:
    return FixtureProvider([json.dumps({"slides": s}, ensure_ascii=False) for s in VOICES.values()])


def _sha_tree(root: Path) -> dict[str, str]:
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file()}


def _without_seconds(doc: dict) -> dict:
    return {k: v for k, v in doc.items() if k != "seconds"}


class RunTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # tools/marketing(읽기 전용)의 measure_slide 가 스크린샷을 닫지 않아 나는 경고만 끈다
        warnings.filterwarnings("ignore", category=ResourceWarning, message=r"unclosed file .*/assets/shots/")
        # render_to_files 의 validate_file 도 결과 이미지를 닫지 않는다
        warnings.filterwarnings("ignore", category=ResourceWarning, message=r"unclosed file .*/after/")
        cls.tmp = tempfile.TemporaryDirectory()
        base = Path(cls.tmp.name)
        cls.out, cls.work = base / "out", base / "work"
        cls.before = {d: _sha_tree(MARKETING_DIR / d) for d in ("apps", "copy")}
        cls.stale = cls.out / APP_ID / "after" / "stale.jpg"
        cls.stale.parent.mkdir(parents=True)
        cls.stale.write_bytes(b"x")
        cls.doc1 = pipeline.run(APP_ID, fixture_provider(), cls.out, cls.work, only=ONLY)
        cls.after_files = sorted(p.name for p in (cls.out / APP_ID / "after").iterdir())
        cls.doc2 = pipeline.run(APP_ID, fixture_provider(), cls.out, cls.work, only=ONLY)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_run_writes_outputs(self):
        after = self.out / APP_ID / "after"
        on_disk = json.loads((after / "run.json").read_text(encoding="utf-8"))
        self.assertEqual(on_disk, self.doc2)
        ids = [c["id"] for c in self.doc1["combos"]]
        self.assertEqual(ids, EXPECTED_1x1 + EXPECTED_9x16)
        self.assertEqual(sum(n.endswith(".jpg") for n in self.after_files), 2 * 4)
        self.assertEqual([n for n in self.after_files if n.endswith(".mp4")],
                         [f"{i}.mp4" for i in EXPECTED_9x16])
        self.assertNotIn("stale.jpg", self.after_files)
        self.assertEqual(self.doc1["videos"], [f"{i}.mp4" for i in EXPECTED_9x16])
        for c in self.doc1["combos"]:
            for f in c["files"]:
                self.assertTrue((after / f).exists(), f)

    def test_run_json_fields(self):
        d = self.doc1
        self.assertEqual((d["app"], d["provider"], d["model"]), (APP_ID, "fixture", "fixture"))
        self.assertEqual(d["voices"], {v: {"attempts": 1, "ok": True, "errors": []} for v in VOICES})
        self.assertEqual(d["llm_calls"], len(VOICES))
        self.assertEqual(d["regenerations"], 0)
        self.assertEqual(d["fixes_applied"], sum(len(c["fixes"]) for c in d["combos"]))
        self.assertEqual(d["escalated"], sum(len(c["escalations"]) for c in d["combos"]))
        self.assertIsInstance(d["seconds"], float)
        self.assertEqual(d["ok"], not any(any(c["warnings"]) for c in d["combos"]))
        for c in d["combos"]:
            self.assertEqual(set(c), {"id", "aspect", "files", "slides", "fixes", "escalations", "warnings_initial",
                                      "metrics_initial", "warnings", "metrics"})
            self.assertEqual(len(c["warnings_initial"]), 4)
            self.assertEqual(len(c["metrics"]), 4)
        contain = next(c for c in d["combos"] if c["id"] == "facts_screen_contain_1x1")
        self.assertTrue(contain["warnings_initial"][2])  # 노출 높이 경고가 처음엔 있었다
        crop = next(c for c in d["combos"] if c["id"] == "mutter_screen_crop_1x1")
        # 템플릿 정리 전에는 마지막 장에 수정 규칙이 없는 좌우 여백 경고가 있었고, 정리 뒤에는 없다
        self.assertTrue(crop["warnings_initial"][3])
        self.assertEqual((crop["escalations"], crop["warnings"]), ([], [[], [], [], []]))

    def test_work_files(self):
        w = self.work / APP_ID
        doc = yaml.safe_load((w / "copy.yaml").read_text(encoding="utf-8"))
        self.assertEqual(doc["voices"], VOICES)
        self.assertEqual(doc["combos"], [["facts", "screen_contain"], ["mutter", "screen_crop"]])
        lines = (w / "fixes.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), self.doc1["fixes_applied"])
        self.assertTrue(all(json.loads(x)["combo"] for x in lines))
        self.assertTrue(all("before" in json.loads(x) and "patch" in json.loads(x) for x in lines))

    def test_run_is_deterministic(self):
        self.assertEqual(_without_seconds(self.doc1), _without_seconds(self.doc2))

    def test_existing_files_untouched(self):
        self.assertEqual({d: _sha_tree(MARKETING_DIR / d) for d in ("apps", "copy")}, self.before)


class OnlyTest(unittest.TestCase):
    def test_unknown_combo_is_value_error(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError) as cm:
                pipeline.run(APP_ID, fixture_provider(), Path(d), Path(d), only=[("mutter", "nope")])
        self.assertIn("mutter:nope", str(cm.exception))


def _result(key: ComboKey, slides, *, regen: bool, warns=None) -> ComboResult:
    warns = warns or ((), (), (), ())
    return ComboResult(key=key, slides=tuple(slides), profile_add={}, fixes=(), escalations=(),
                       metrics=({},) * 4, warnings=warns, regen_requested=regen)


OVERFLOW = "캡션이 영역을 넘침 (12px)"


class RegenTest(unittest.TestCase):
    """R6 재생성 흐름 (측정·렌더는 가짜로 바꿔 순서만 본다)."""

    def _run(self, responses, fix_side_effect):
        provider = FixtureProvider(responses)
        calls = []

        def fake_fix(key, slides, profile, shots, style=None):
            calls.append((key.id, tuple(s["headline"] for s in slides)))
            return fix_side_effect(key, slides, len(calls))

        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(pipeline, "fix_combo", side_effect=fake_fix), \
                mock.patch.object(pipeline, "measure_all", return_value=[{"metrics": {}, "warnings": []}] * 4), \
                mock.patch.object(pipeline, "render_to_files", return_value=[]), \
                mock.patch.object(pipeline, "render_video", return_value=None), \
                mock.patch.object(pipeline, "kind", side_effect=lambda w: "caption_overflow" if w == OVERFLOW else "x"):
            doc = pipeline.run(APP_ID, provider, Path(d) / "o", Path(d) / "w", only=[("facts", "screen_crop")])
        return doc, calls, provider

    def test_regen_once_then_refix_only_affected(self):
        mutter = json.dumps({"slides": VOICES["mutter"]}, ensure_ascii=False)
        facts = json.dumps({"slides": VOICES["facts"]}, ensure_ascii=False)
        new = copy.deepcopy(VOICES["facts"])
        new[1] = {**new[1], "headline": "결과는\n[[등수]]예요"}
        regen = json.dumps({"slides": new}, ensure_ascii=False)

        def side(key, slides, n):
            if n == 1:  # facts 1:1 첫 수정: 2번째 장 캡션 넘침 -> 재생성 요청
                return _result(key, slides, regen=True, warns=((), (OVERFLOW,), (), ()))
            return _result(key, slides, regen=False)

        doc, calls, _ = self._run([mutter, facts, regen], side)
        self.assertEqual([c[0] for c in calls],
                         ["facts_screen_crop_1x1", "facts_screen_crop_9x16", "facts_screen_crop_1x1"])
        self.assertEqual(calls[2][1][1], "결과는\n[[등수]]예요")
        self.assertEqual(calls[1][1][1], VOICES["facts"][1]["headline"])
        self.assertEqual(doc["regenerations"], 1)
        self.assertEqual(doc["llm_calls"], 3)
        self.assertEqual(doc["voices"]["facts"]["regen"], {"attempts": 1, "ok": True, "errors": []})
        self.assertTrue(doc["ok"])

    def test_regen_prompt_carries_overflow_slides(self):
        seen = []

        class Rec(FixtureProvider):
            def generate(self, messages, schema):
                seen.append(messages[1]["content"])
                return super().generate(messages, schema)

        mutter = json.dumps({"slides": VOICES["mutter"]}, ensure_ascii=False)
        facts = json.dumps({"slides": VOICES["facts"]}, ensure_ascii=False)
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(pipeline, "fix_combo",
                                  side_effect=[_result(ComboKey("facts", "screen_crop", "1:1"), VOICES["facts"],
                                                       regen=True, warns=((), (OVERFLOW,), (), (OVERFLOW,))),
                                               _result(ComboKey("facts", "screen_crop", "9:16"), VOICES["facts"],
                                                       regen=False),
                                               _result(ComboKey("facts", "screen_crop", "1:1"), VOICES["facts"],
                                                       regen=False)]), \
                mock.patch.object(pipeline, "measure_all", return_value=[{"metrics": {}, "warnings": []}] * 4), \
                mock.patch.object(pipeline, "render_to_files", return_value=[]), \
                mock.patch.object(pipeline, "render_video", return_value=None), \
                mock.patch.object(pipeline, "kind", side_effect=lambda w: "caption_overflow" if w == OVERFLOW else "x"):
            pipeline.run(APP_ID, Rec([mutter, facts, facts]), Path(d) / "o", Path(d) / "w",
                         only=[("facts", "screen_crop")])
        self.assertEqual(len(seen), 3)
        self.assertIn("slide[1] 캡션 영역 초과, 더 짧게", seen[2])
        self.assertIn("slide[3] 캡션 영역 초과, 더 짧게", seen[2])

    def test_no_overflow_slide_skips_regen(self):
        mutter = json.dumps({"slides": VOICES["mutter"]}, ensure_ascii=False)
        facts = json.dumps({"slides": VOICES["facts"]}, ensure_ascii=False)

        def side(key, slides, n):
            return _result(key, slides, regen=key.aspect == "1:1")  # 요청은 있으나 넘친 장 경고가 없다

        doc, calls, _ = self._run([mutter, facts], side)
        self.assertEqual(len(calls), 2)
        self.assertEqual((doc["llm_calls"], doc["regenerations"]), (2, 0))
        self.assertNotIn("regen", doc["voices"]["facts"])
        self.assertEqual([(e["rule"], e["slide"], e["reason"]) for e in doc["combos"][0]["escalations"]],
                         [("R6", -1, pipeline.R6_NO_SLIDE)])

    def test_regen_lint_failure_keeps_old_and_escalates(self):
        mutter = json.dumps({"slides": VOICES["mutter"]}, ensure_ascii=False)
        facts = json.dumps({"slides": VOICES["facts"]}, ensure_ascii=False)

        def side(key, slides, n):
            if key.aspect == "1:1":
                return _result(key, slides, regen=True, warns=((), (OVERFLOW,), (), ()))
            return _result(key, slides, regen=False)

        doc, calls, _ = self._run([mutter, facts, "not json"], side)
        self.assertEqual(len(calls), 2)  # 재생성 실패 -> 다시 수정하지 않는다
        self.assertEqual(doc["regenerations"], 1)
        self.assertEqual(doc["voices"]["facts"]["regen"]["ok"], False)
        combo = doc["combos"][0]
        self.assertEqual([(e["rule"], e["slide"]) for e in combo["escalations"]], [("R6", 1)])
        self.assertFalse(doc["ok"])

    def test_regen_uses_exactly_one_attempt(self):
        mutter = json.dumps({"slides": VOICES["mutter"]}, ensure_ascii=False)
        facts = json.dumps({"slides": VOICES["facts"]}, ensure_ascii=False)

        def side(key, slides, n):
            return _result(key, slides, regen=key.aspect == "1:1", warns=((), (OVERFLOW,), (), ()))

        # 재생성 응답이 계속 lint 실패여도 모델은 한 번만 더 부른다 (생성 2 + 재생성 1)
        doc, _, _ = self._run([mutter, facts, "bad", "bad", "bad"], side)
        self.assertEqual(doc["llm_calls"], 3)
        self.assertEqual(doc["voices"]["facts"]["regen"]["attempts"], 1)


def _fixture_file(d: str) -> str:
    f = Path(d) / "fx.yaml"
    f.write_text(yaml.safe_dump(VOICES, allow_unicode=True), encoding="utf-8")
    return str(f)


def _cli(*args, env=None) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(AUTO_DIR), *args], capture_output=True, text=True,
                          env={**os.environ, **(env or {})}, timeout=600)


class CliTest(unittest.TestCase):
    def test_run_exit2_when_provider_unreachable(self):
        with tempfile.TemporaryDirectory() as d:
            r = _cli("run", "--app", APP_ID, "--llm", "ollama", "--model", "m", "--work", d, "--out", d,
                     env={"MKT_AUTO_OLLAMA_HOST": "http://127.0.0.1:9"})
        self.assertEqual(r.returncode, 2, r.stderr)
        out = json.loads(r.stdout)
        self.assertFalse(out["ok"])
        self.assertIn("ollama serve 실행 필요", out["error"])
        self.assertNotIn("Traceback", r.stderr)

    def test_bad_seed_exit2(self):
        r = _cli("copy", "--app", APP_ID, "--llm", "ollama", "--model", "m", env={"MKT_AUTO_SEED": "x"})
        self.assertEqual(r.returncode, 2)
        self.assertIn("MKT_AUTO_SEED", json.loads(r.stdout)["error"])

    def test_fixture_missing_voice_exit2(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "fx.yaml"
            f.write_text(yaml.safe_dump({"mutter": VOICES["mutter"]}, allow_unicode=True), encoding="utf-8")
            r = _cli("copy", "--app", APP_ID, "--llm", "fixture", "--fixture", str(f))
        self.assertEqual(r.returncode, 2)
        self.assertIn("facts", json.loads(r.stdout)["error"])

    def test_copy_with_fixture(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "fx.yaml"
            f.write_text(yaml.safe_dump(VOICES, allow_unicode=True), encoding="utf-8")
            r = _cli("copy", "--app", APP_ID, "--llm", "fixture", "--fixture", str(f))
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout)
        self.assertTrue(out["ok"])
        self.assertEqual({v: x["slides"] for v, x in out["voices"].items()}, VOICES)

    def test_unknown_app_exit2(self):
        with tempfile.TemporaryDirectory() as d:
            r = _cli("copy", "--app", "no_such_app", "--llm", "fixture", "--fixture", _fixture_file(d))
        self.assertEqual(r.returncode, 2)
        out = json.loads(r.stdout)
        self.assertFalse(out["ok"])
        self.assertIn("no_such_app.yaml", out["error"])

    def test_bad_only_format_exit2(self):
        with tempfile.TemporaryDirectory() as d:
            r = _cli("run", "--app", APP_ID, "--only", "mutter-screen_crop", "--llm", "fixture",
                     "--fixture", _fixture_file(d), "--work", d, "--out", d)
        self.assertEqual(r.returncode, 2)
        self.assertIn("voice:style 형식", json.loads(r.stdout)["error"])

    def test_unknown_only_combo_exit2(self):
        with tempfile.TemporaryDirectory() as d:
            r = _cli("run", "--app", APP_ID, "--only", "mutter:nope", "--llm", "fixture",
                     "--fixture", _fixture_file(d), "--work", d, "--out", d)
        self.assertEqual(r.returncode, 2)
        self.assertIn("알 수 없는 조합: mutter:nope", json.loads(r.stdout)["error"])


class CliRenderErrorTest(unittest.TestCase):
    """렌더 단계 예외는 입력 오류가 아니다: 종료 코드 1, stdout JSON 한 줄 (측정·수정은 가짜)."""

    def _main(self, exc: Exception):
        from marketing_auto import __main__ as cli
        out, err = io.StringIO(), io.StringIO()
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(pipeline, "fix_combo",
                                  side_effect=lambda k, sl, p, sh, style=None: _result(k, sl, regen=False)), \
                mock.patch.object(pipeline, "measure_all", return_value=[{"metrics": {}, "warnings": []}] * 4), \
                mock.patch.object(pipeline, "render_to_files", side_effect=exc), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["run", "--app", APP_ID, "--llm", "fixture", "--fixture", _fixture_file(d),
                             "--only", "facts:screen_crop", "--work", d, "--out", d])
        return code, out.getvalue(), err.getvalue()

    def test_render_oserror_exit1(self):
        code, out, err = self._main(OSError("디스크 가득"))
        self.assertEqual(code, 1)
        self.assertEqual(out.count("\n"), 1)
        self.assertEqual(json.loads(out), {"ok": False, "error": "OSError: 디스크 가득"})
        self.assertIn("Traceback", err)

    def test_render_file_not_found_is_not_input_error(self):
        code, out, _ = self._main(FileNotFoundError("ffmpeg"))
        self.assertEqual(code, 1)
        self.assertFalse(json.loads(out)["ok"])

    def test_render_assertion_exit1(self):
        code, out, _ = self._main(AssertionError("자리표시자 남음"))
        self.assertEqual(code, 1)
        self.assertIn("AssertionError", json.loads(out)["error"])


if __name__ == "__main__":
    unittest.main()
