"""Boundary and precedence tests for Algorithm 2: ClassifyLight & Unit KB."""

import unittest

from src.knowledge.lights import classify_light
from src.knowledge.unit_kb import UnitKnowledgeBase


class TestLightRulesAndKB(unittest.TestCase):
    def test_absolute_capacity_precedence(self) -> None:
        self.assertEqual(classify_light(49.9, 15.0)["code"], "BLACK")
        self.assertEqual(classify_light(50.0, 12.0)["code"], "BLACK")
        self.assertEqual(classify_light(50.1, 12.0)["code"], "RED")
        self.assertEqual(classify_light(85.0, 2.4)["code"], "RED")
        self.assertEqual(classify_light(90.0, 11.0)["code"], "RED")

    def test_ratio_thresholds(self) -> None:
        self.assertEqual(classify_light(90.1, 5.99)["code"], "ORANGE")
        self.assertEqual(classify_light(150.0, 6.00)["code"], "ORANGE")
        self.assertEqual(classify_light(150.0, 6.01)["code"], "YELLOW")
        self.assertEqual(classify_light(234.4, 6.08)["code"], "YELLOW")
        self.assertEqual(classify_light(320.0, 9.99)["code"], "YELLOW")
        self.assertEqual(classify_light(320.0, 10.00)["code"], "GREEN")
        self.assertEqual(classify_light(500.0, 15.00)["code"], "GREEN")

    def test_n1_ratio_calculation(self) -> None:
        res = classify_light(260.0, 8.0)
        self.assertAlmostEqual(res["n1_ratio"], 2.0, places=2)

    def test_unit_kb_resolution(self) -> None:
        kb = UnitKnowledgeBase()
        summary = kb.summary()
        self.assertEqual(summary["legacy_units"], 175)
        self.assertEqual(summary["new_units"], 5)
        self.assertEqual(summary["total_units"], 180)
        self.assertEqual(summary["max_single_unit_wan_kw"], 130.0)

        matched, unresolved = kb.resolve_units(["興達新2號機", "林口2號機"])
        self.assertEqual(len(matched), 2)
        self.assertEqual(unresolved, [])
        self.assertAlmostEqual(sum(u["capacity_wan_kw"] for u in matched), 210.0, places=1)


if __name__ == "__main__":
    unittest.main()
