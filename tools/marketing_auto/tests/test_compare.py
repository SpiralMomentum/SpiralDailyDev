"""전후 비교 테스트. 실제 luck_insight 로 `only` 조합 2개(+ 9:16 2개)만 돌린다.
fixture 모델에 기존 카피를 그대로 먹이면 after 의 수정 전 지표가 before 지표와 같아야 한다(렌더러 공유)."""
from __future__ import annotations

import contextlib
import copy
import hashlib
import io
import json
import re
import tempfile
import unittest
import warnings
from pathlib import Path

import marketing_auto.bridge  # noqa: F401
from marketing_auto import pipeline
from marketing_auto.bridge import MARKETING_DIR, load_app
from marketing_auto.compare import baseline, report
from marketing_auto.inputs import existing_voices, load_facts
from marketing_auto.tests.test_pipeline import (APP_ID, EXPECTED_1x1, EXPECTED_9x16, ONLY, VOICES, _cli,
                                                _fixture_file, _sha_tree, fixture_provider)

APP = load_app(APP_ID)
FACTS = load_facts(APP_ID)


def _combo(cid, warns, metrics, aspect="1:1", files=("a.jpg",)):
    return {"id": cid, "aspect": aspect, "files": list(files), "fixes": [], "escalations": [],
            "warnings_initial": warns, "metrics_initial": metrics, "warnings": warns, "metrics": metrics}


M = {"visible_height_pct": 70.0, "empty_band_pct": 10.0, "min_screen_scale": 0.5,
     "contrast_headline": 9.0, "contrast_body": 4.6}
W_HEIGHT = "화면 노출 높이 50.0% < 하한 60.0%"
W_BAND = "보이는 화면의 빈 구간 40.0% > 상한 30.0% (suggest-crop 으로 크롭 위치 재계산)"


class BuildTest(unittest.TestCase):
    def setUp(self):
        self.before = {"app": APP_ID, "seconds": 3.0, "combos": [
            _combo("x_1x1", [[W_HEIGHT], [W_BAND], [], [W_HEIGHT]], [{**M, "visible_height_pct": 50.0}, M, M, M]),
            _combo("y_1x1", [[], [], [], []], [M] * 4)]}
        self.after = {"app": APP_ID, "provider": "fixture", "model": "m", "llm_calls": 2, "regenerations": 1,
                      "fixes_applied": 3, "escalated": 1, "seconds": 9.0, "combos": [
            _combo("x_1x1", [[], [W_BAND], [], []], [M] * 4),
            _combo("z_1x1", [[], [], [], []], [M] * 4)]}
        self.bv = {"v": [{"headline": "가", "body": "나", "screen": "home"}]}
        self.av = {"v": [{"headline": "다", "body": "라", "screen": "home"}]}

    def _build(self):
        return report.build(self.before, self.after, APP, FACTS, before_voices=self.bv, after_voices=self.av)

    def test_build_counts(self):
        r = self._build()
        self.assertEqual((r["totals"]["warnings_before"], r["totals"]["warnings_after"]), (3, 1))
        self.assertEqual(sum(r["totals"]["kinds_before"].values()), 3)
        self.assertEqual(sum(r["totals"]["kinds_after"].values()), 1)
        self.assertEqual(len(r["totals"]["kinds_before"]), 2)  # 노출 높이 2건 + 빈 구간 1건
        self.assertEqual(sorted(r["totals"]["kinds_before"].values()), [1, 2])
        x = r["combos"][0]
        self.assertEqual((x["warnings_before"], x["warnings_after"]), (3, 1))
        self.assertEqual(x["metrics_before"]["visible_height_pct"], 50.0)
        self.assertEqual(x["metrics_after"]["visible_height_pct"], 70.0)
        self.assertEqual(x["metrics_after"]["contrast_min"], 4.6)
        self.assertEqual(x["metrics_after"]["empty_band_pct"], 10.0)
        self.assertEqual(r["limits"], "사실 여부는 숫자·금지어만 자동 검사함")
        self.assertEqual(r["run_info"]["llm_calls"], 2)
        self.assertEqual((r["run_info"]["seconds_before"], r["run_info"]["seconds_after"]), (3.0, 9.0))

    def test_totals_only_over_common_combos(self):
        # before-only y(경고 0), after-only z(경고 2) 를 더해도 합계는 공통 조합 x 만 센다
        self.before["combos"][1] = _combo("y_1x1", [[W_HEIGHT]] * 4, [M] * 4)
        self.after["combos"][1] = _combo("z_1x1", [[W_BAND]] * 4, [M] * 4)
        t = self._build()["totals"]
        self.assertEqual((t["warnings_before"], t["warnings_after"]), (3, 1))
        self.assertEqual(sum(t["kinds_before"].values()), 3)
        self.assertEqual(t["combos_common"], 1)
        self.assertEqual((t["combos_before_only"], t["combos_after_only"]), (1, 1))

    def test_failed_voices_carried(self):
        self.after["voices"] = {
            "ok": {"attempts": 1, "ok": True, "errors": []},
            "mutter": {"attempts": 3, "ok": False, "errors": ["slide[2].body: 한 줄 19자 > 18자"]},
            "facts": {"attempts": 1, "ok": True, "errors": [],
                      "regen": {"attempts": 1, "ok": False, "errors": ["JSON 형식 오류: x"]}}}
        r = self._build()
        self.assertEqual(r["failed_voices"], [
            {"voice": "mutter", "stage": "generate", "attempts": 3, "errors": ["slide[2].body: 한 줄 19자 > 18자"]},
            {"voice": "facts", "stage": "regen", "attempts": 1, "errors": ["JSON 형식 오류: x"]}])
        self.assertEqual(self._build_no_voices()["failed_voices"], [])

    def _build_no_voices(self):
        return report.build(self.before, {k: v for k, v in self.after.items() if k != "voices"},
                            APP, FACTS, before_voices=self.bv, after_voices=self.av)

    def test_one_sided_combos_are_kept(self):
        ids = {c["id"]: c for c in self._build()["combos"]}
        self.assertEqual(list(ids), ["x_1x1", "y_1x1", "z_1x1"])
        self.assertIsNone(ids["y_1x1"]["warnings_after"])
        self.assertIsNone(ids["y_1x1"]["metrics_after"])
        self.assertIsNone(ids["z_1x1"]["warnings_before"])
        self.assertIsNone(ids["z_1x1"]["files_before"])

    def test_copy_rows_and_lint(self):
        self.av = {"v": [{"headline": "다\n라\n마", "body": "나", "screen": "home"}]}
        row = self._build()["voices"]["v"]
        s = row["slides"][0]
        self.assertEqual((s["headline_before"], s["headline_after"]), ("가", "다\n라\n마"))
        self.assertTrue(any("줄 수" in e for e in s["lint_after"]))
        self.assertTrue(any("줄 수" in e for e in row["lint_after"]))
        self.assertFalse(any("줄 수" in e for e in s["lint_before"]))

    def test_voice_missing_after(self):
        self.av = {}
        row = self._build()["voices"]["v"]
        self.assertIsNone(row["lint_after"])
        self.assertIsNone(row["slides"][0]["headline_after"])

    def test_build_is_pure(self):
        snap = copy.deepcopy((self.before, self.after, self.bv, self.av))
        a, b = self._build(), self._build()
        self.assertEqual(a, b)
        self.assertEqual((self.before, self.after, self.bv, self.av), snap)


class HtmlTest(unittest.TestCase):
    def test_html_written_synthetic(self):
        before = {"app": APP_ID, "seconds": 1.0, "combos": [
            _combo("x_1x1", [[W_HEIGHT], [], [], []], [M] * 4, files=[f"x_{i}.jpg" for i in range(4)]),
            _combo("m_9x16", [[]] * 4, [M] * 4, aspect="9:16", files=["m_9x16.mp4"])]}
        after = {"app": APP_ID, "seconds": 2.0, "combos": [
            _combo("x_1x1", [[]] * 4, [M] * 4, files=[f"x_{i}.jpg" for i in range(4)])],
            "voices": {"mutter": {"attempts": 3, "ok": False, "errors": ["slide[2].body: 한 줄 19자 > 18자"]}}}
        r = report.build(before, after, APP, FACTS, before_voices={"v": [{"headline": "<b>", "body": "b", "screen": "home"}]},
                         after_voices={})
        with tempfile.TemporaryDirectory() as d:
            path = report.write_html(r, Path(d) / "before", Path(d) / "after", Path(d) / "report" / "index.html")
            text = path.read_text(encoding="utf-8")
        self.assertEqual(text.count('<tr class="combo"'), 2)
        self.assertIn('src="../before/x_0.jpg"', text)
        self.assertIn('src="../after/x_3.jpg"', text)
        self.assertIn('<video controls preload="none" src="../before/m_9x16.mp4"', text)
        self.assertIn("없음", text)
        self.assertIn("&lt;b&gt;", text)
        self.assertIn("사실 여부는 숫자·금지어만 자동 검사함", text)
        self.assertIn("공통 조합", text)
        self.assertIn("전에만 있는 조합", text)
        self.assertIn("후에만 있는 조합", text)
        self.assertIn("slide[2].body: 한 줄 19자", text)
        self.assertIn("생성 실패 말투", text)
        self.assertNotIn("http", text.replace("<!doctype", ""))
        self.assertNotIn("<script", text)


class RealRunTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        warnings.filterwarnings("ignore", category=ResourceWarning, message=r"unclosed file .*/assets/shots/")
        warnings.filterwarnings("ignore", category=ResourceWarning, message=r"unclosed file .*/(before|after)/")
        cls.tmp = tempfile.TemporaryDirectory()
        base = Path(cls.tmp.name)
        cls.out, cls.work = base / "out", base / "work"
        cls.tree = {d: _sha_tree(MARKETING_DIR / d) for d in ("apps", "copy")}
        stale = cls.out / APP_ID / "before" / "stale.jpg"
        stale.parent.mkdir(parents=True)
        stale.write_bytes(b"x")
        cls.after = pipeline.run(APP_ID, fixture_provider(), cls.out, cls.work, only=ONLY)
        cls.before = baseline.render_before(APP_ID, cls.out, only=ONLY)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_same_combo_ids(self):
        ids = lambda d: [c["id"] for c in d["combos"]]  # noqa: E731
        self.assertEqual(ids(self.before), ids(self.after))
        self.assertEqual(ids(self.before), EXPECTED_1x1 + EXPECTED_9x16)
        self.assertEqual(self.before["videos"], [f"{i}.mp4" for i in EXPECTED_9x16])

    def test_fixture_with_existing_copy_equals_before(self):
        for b, a in zip(self.before["combos"], self.after["combos"]):
            self.assertEqual(a["metrics_initial"], b["metrics"], b["id"])
            self.assertEqual(a["warnings_initial"], b["warnings"], b["id"])
            self.assertEqual((b["fixes"], b["escalations"]), ([], []))
            self.assertEqual(b["metrics_initial"], b["metrics"])

    def test_before_files_and_clean(self):
        folder = self.out / APP_ID / "before"
        self.assertFalse((folder / "stale.jpg").exists())
        self.assertEqual(json.loads((folder / "run.json").read_text(encoding="utf-8")), self.before)
        for c in self.before["combos"]:
            for f in c["files"]:
                self.assertTrue((folder / f).exists(), f)
        self.assertTrue(all(not n.startswith("v01_") for n in (p.name for p in folder.iterdir())))
        self.assertIsInstance(self.before["seconds"], float)

    def test_report_files_exist(self):
        r = report.build(self.before, self.after, APP, FACTS, before_voices=existing_voices(APP),
                         after_voices=report.load_after_voices(self.work, APP_ID))
        path = report.write_html(r, self.out / APP_ID / "before", self.out / APP_ID / "after",
                                 self.out / APP_ID / "report" / "index.html")
        text = path.read_text(encoding="utf-8")
        self.assertEqual(text.count('<tr class="combo"'), 4)
        srcs = re.findall(r'src="(\.\./[^"]+)"', text)
        self.assertGreaterEqual(len(srcs), 2 * (4 * 2 + 2))
        for s in srcs:
            self.assertTrue((path.parent / s).exists(), s)

    def test_existing_files_untouched(self):
        self.assertEqual({d: _sha_tree(MARKETING_DIR / d) for d in ("apps", "copy")}, self.tree)


class CliCompareTest(unittest.TestCase):
    def test_reuse_after_missing_exit2(self):
        with tempfile.TemporaryDirectory() as d:
            r = _cli("compare", "--app", APP_ID, "--reuse-after", "--only", "facts:screen_contain",
                     "--work", d, "--out", d)
        self.assertEqual(r.returncode, 2, r.stderr)
        out = json.loads(r.stdout)
        self.assertFalse(out["ok"])
        self.assertIn("--reuse-after", out["error"])

    def test_unknown_only_exit2(self):
        with tempfile.TemporaryDirectory() as d:
            r = _cli("compare", "--app", APP_ID, "--only", "mutter:nope", "--llm", "fixture",
                     "--fixture", _fixture_file(d), "--work", d, "--out", d)
        self.assertEqual(r.returncode, 2)
        self.assertIn("알 수 없는 조합", json.loads(r.stdout)["error"])

    def test_compare_with_fixture_then_reuse(self):
        from marketing_auto import __main__ as cli
        warnings.filterwarnings("ignore", category=ResourceWarning)
        with tempfile.TemporaryDirectory() as d:
            argv = ["compare", "--app", APP_ID, "--only", "facts:screen_contain", "--only", "mutter:screen_crop",
                    "--work", d, "--out", d]
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                code = cli.main([*argv, "--llm", "fixture", "--fixture", _fixture_file(d)])
            self.assertEqual(code, 0)
            self.assertEqual(out.getvalue().count("\n"), 1)
            res = json.loads(out.getvalue())
            self.assertTrue(res["ok"])
            self.assertTrue(Path(res["report"]).is_file())
            self.assertEqual(Path(res["report"]), Path(d) / APP_ID / "report" / "index.html")
            self.assertTrue((Path(d) / APP_ID / "report" / "report.json").is_file())
            self.assertIsInstance(res["warnings_before"], int)
            out2 = io.StringIO()
            with contextlib.redirect_stdout(out2), contextlib.redirect_stderr(io.StringIO()):
                code2 = cli.main([*argv, "--reuse-after"])
            self.assertEqual(code2, 0)
            self.assertEqual(json.loads(out2.getvalue())["warnings_after"], res["warnings_after"])


if __name__ == "__main__":
    unittest.main()
