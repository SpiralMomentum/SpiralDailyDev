from __future__ import annotations

import copy
import json
import subprocess
import unittest

import marketing_auto.bridge as bridge
from PIL import Image

from marketing_auto.autofix.crop import suggest_for
from marketing_auto.autofix.rules import Escalate, Fix, candidates, new_name, same_shot_names

APP = "apps/daily_memo.yaml"


class RulesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import yaml
        cls.prof = yaml.safe_load((bridge.MARKETING_DIR / APP).read_text(encoding="utf-8"))
        cls.screens = cls.prof["screens"]
        cls.shots = sorted((bridge.MARKETING_DIR / cls.prof["shots_dir"]).glob("*.png"))

    def _eb(self, name):
        return {"extra1": 0.3}.get(name, 0.5)

    def test_suggest_matches_cli(self):
        for name in ("list_top", "form"):
            out = subprocess.run(["python3", "-m", "template", "suggest-crop", "--app", APP, "--screen", name],
                                 cwd=bridge.MARKETING_DIR, capture_output=True, text=True, check=True).stdout
            want = json.loads(out)["suggested"]
            e = self.screens[name]
            got = suggest_for(Image.open(self.shots[e["shot"]]), e.get("crop"))
            self.assertEqual(list(got), want, name)

    def test_r2_order(self):
        c = list(candidates("empty_band", 1, {"screen": "form"}, self.screens, self.shots, self._eb, warning="w"))
        self.assertIsInstance(c[-1], Escalate)
        self.assertEqual(c[-1].warning, "w")
        fixes = [x for x in c if isinstance(x, Fix)]
        steps = [f.step for f in fixes]
        self.assertEqual(steps, sorted(steps))
        step2 = [f for f in fixes if f.step == 2]
        names = [f.slide_patch["screen"] for f in step2]
        self.assertEqual(names, sorted(same_shot_names(self.screens, "form"), key=self._eb))
        self.assertEqual(names[0], "extra1")
        for f in fixes:
            if f.step == 1:
                self.assertIn("form__r2", f.profile_add)
                self.assertEqual(f.slide_patch, {"screen": "form__r2"})

    def test_r2_list_keeps_others(self):
        c = list(candidates("empty_band", 0, {"screen": ["list", "form"]}, self.screens, self.shots, self._eb))
        f2 = [x for x in c if isinstance(x, Fix) and x.step == 2][0]
        self.assertEqual(f2.slide_patch["screen"][0], "list")
        self.assertEqual(len(f2.slide_patch["screen"]), 2)

    def test_r3_taller_first(self):
        c = list(candidates("visible_height", 0, {"screen": "list_top"}, self.screens, self.shots, self._eb))
        self.assertEqual(c[0].step, 1)
        self.assertEqual(c[0].slide_patch, {"screen": "extra3"})
        s2 = [x for x in c if isinstance(x, Fix) and x.step == 2]
        self.assertTrue(s2)
        hs = [round(f.profile_add["list_top__r3"]["crop"][3] - f.profile_add["list_top__r3"]["crop"][1], 2)
              for f in s2[:-1]]
        self.assertEqual(hs, [round(0.63 + 0.01 * k, 2) for k in range(len(hs))])
        self.assertEqual(hs[0], 0.63)
        self.assertEqual(len(s2), 38)  # 0.63 .. 1.00
        self.assertTrue(all(f.profile_add.keys() == {"list_top__r3"} for f in s2))
        self.assertEqual(s2[-1].profile_add["list_top__r3"]["crop"][0::2], [0, 1])
        self.assertIsInstance(c[-1], Escalate)

    def test_r3_keeps_x_range(self):
        screens = {**self.screens, "narrow": {"shot": 0, "crop": [0.1, 0, 0.9, 0.62]}}
        c = list(candidates("visible_height", 0, {"screen": "narrow"}, screens, self.shots, self._eb))
        s2 = [x for x in c if isinstance(x, Fix) and x.step == 2]
        self.assertEqual(len(s2), 38)
        for f in s2:
            cr = f.profile_add["narrow__r3"]["crop"]
            self.assertEqual((cr[0], cr[2]), (0.1, 0.9))

    def test_r3_full_height_has_no_step2(self):
        c = list(candidates("visible_height", 0, {"screen": "list"}, self.screens, self.shots, self._eb))
        self.assertFalse([x for x in c if isinstance(x, Fix) and x.step == 2])

    def test_r4_multi_to_one(self):
        c = list(candidates("scale", 0, {"screen": ["form_full", "saved"]}, self.screens, self.shots, self._eb))
        self.assertEqual(c[0].slide_patch, {"screen": "form_full"})
        self.assertIsInstance(c[-1], Escalate)

    def test_r5_escalates(self):
        c = list(candidates("visible_width", 0, {"screen": "form"}, self.screens, self.shots, self._eb, warning="x"))
        self.assertEqual(len(c), 1)
        self.assertIsInstance(c[0], Escalate)
        self.assertIn("R5", c[0].reason)

    def test_r6_regen(self):
        c = list(candidates("caption_overflow", 0, {"screen": "form"}, self.screens, self.shots, self._eb))
        self.assertEqual(c[0].slide_patch, {"__regen__": True})

    def test_candidates_are_lazy(self):
        it = candidates("visible_height", 0, {"screen": "list_top"}, self.screens, self.shots, self._eb)
        self.assertFalse(isinstance(it, (list, tuple)))
        self.assertEqual(next(it).slide_patch, {"screen": "extra3"})

    def test_new_name_avoids_overlay_collision(self):
        e = {"shot": 1, "crop": [0, 0.04, 1, 0.6]}
        self.assertEqual(new_name(self.screens, "form", "r3", e, 2), "form__r3")
        taken = {**self.screens, "form__r3": e}
        self.assertEqual(new_name(taken, "form", "r3", e, 2), "form__r3")  # 같은 항목이면 같은 이름
        other = {**self.screens, "form__r3": {"shot": 1, "crop": [0, 0.04, 1, 0.7]}}
        self.assertEqual(new_name(other, "form", "r3", e, 2), "form__r3_s2")
        # 후보 계산을 줄이려 높이 0.95 인 화면으로 (단계 2 후보 5개)
        tall = {**self.screens, "tall": {"shot": 1, "crop": [0, 0.04, 1, 0.99]},
                "tall__r3": {"shot": 1, "crop": [0, 0, 1, 0.5]}}
        c = list(candidates("visible_height", 2, {"screen": "tall"}, tall, self.shots, self._eb))
        s2 = [x for x in c if isinstance(x, Fix) and x.step == 2]
        self.assertEqual(len(s2), 5)
        for f in s2:
            self.assertEqual(list(f.profile_add), ["tall__r3_s2"])
            self.assertEqual(f.slide_patch, {"screen": "tall__r3_s2"})

    def test_rules_are_pure(self):
        slide = {"screen": ["list", "form"]}
        before = copy.deepcopy((slide, self.screens))
        for k in ("empty_band", "visible_height", "scale", "caption_overflow", "contrast"):
            list(candidates(k, 0, slide, self.screens, self.shots, self._eb))
        self.assertEqual((slide, self.screens), before)


if __name__ == "__main__":
    unittest.main()
