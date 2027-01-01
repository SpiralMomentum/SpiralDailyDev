import unittest

from marketing_auto.bridge import STYLES
from marketing_auto.styles import AUTO_STYLES

NAMES_3D = ("cover_3d", "cover_3d_dark", "cover_3d_stack")


class StylesTest(unittest.TestCase):
    def test_only_3d_styles_differ(self):
        self.assertEqual(list(AUTO_STYLES), list(STYLES))
        self.assertEqual({n for n in STYLES if AUTO_STYLES[n] != STYLES[n]}, set(NAMES_3D))

    def test_all_four_slides_are_posed(self):
        for name in NAMES_3D:
            poses = AUTO_STYLES[name]["poses_by_slide"]
            self.assertEqual(len(poses), 4, name)
            for cards in poses:
                self.assertEqual(len(cards), 2 if name == "cover_3d_stack" else 1)
                self.assertTrue(all(abs(p["yaw"]) >= 15 for p in cards), name)

    def test_direction_alternates(self):
        for name in NAMES_3D:
            signs = [cards[-1]["yaw"] > 0 for cards in AUTO_STYLES[name]["poses_by_slide"]]
            self.assertTrue(all(a != b for a, b in zip(signs, signs[1:])), name)

    def test_original_styles_untouched(self):
        self.assertEqual(STYLES["cover_3d"]["poses_by_slide"][1], [])


if __name__ == "__main__":
    unittest.main()
