import unittest

from qsc_live_better.portal import Pause, option_index, person_matches


class PeopleTest(unittest.TestCase):
    def index(self, *options):
        return option_index(options, "示例甲", "活动组织者", "示例学院")

    def test_formatting_and_exact_names(self):
        for text in ("示例甲（示例学院）", " 示例甲 (示例学院) ", "示例甲\n（示例\u00a0学院）", "示例甲"):
            with self.subTest(text=text):
                self.assertEqual(self.index("示例甲乙（示例学院）", text), 1)
                self.assertTrue(person_matches(text, "示例甲", "示例学院"))

    def test_disambiguate_by_unit(self):
        self.assertEqual(self.index("示例甲（其他学院）", "示例甲（示例学院）"), 1)
        self.assertFalse(person_matches("示例甲（其他学院）", "示例甲", "示例学院"))

    def test_stop_on_conflicts_and_duplicates(self):
        for options in ([], ["示例甲（其他学院）"], ["示例甲（示例学院）"]*2,
                        ["示例甲乙（示例学院）"], ["示例甲", "示例甲"]):
            with self.subTest(options=options), self.assertRaises(Pause):
                self.index(*options)

    def test_department_also_uses_exact_match(self):
        self.assertEqual(option_index(["示例学院分院", "示例学院"], "示例学院", "单位"), 1)
