"""End-to-end tests for GridReserveAgent Algorithm 1, Verification Gate, and Safe Refusals."""

import unittest

from src.agent.planner import GridReserveAgent
from src.agent.verify import ToolRegistry, verify_response


class TestGridReserveAgent(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.agent = GridReserveAgent()

    def test_all_four_intents_verified(self) -> None:
        cases = [
            ("2026-07-15 尖峰負載預測多少？", "FORECAST"),
            ("若興達新2號機跳機，2025-09-18 備轉容量率會變成多少、亮什麼燈？", "WHATIF"),
            ("2025年9月23日備轉為什麼那麼低？", "DIAGNOSE"),
            ("為什麼備轉容量率不能單獨代表缺電風險？", "EXPLAIN"),
        ]
        for query, expected_intent in cases:
            with self.subTest(query=query):
                res = self.agent.run(query)
                self.assertEqual(res["status"], "SUCCESS")
                self.assertEqual(res["intent"], expected_intent)
                self.assertTrue(res["verification"]["passed"])
                self.assertEqual(res["verification"]["unverified_numbers"], [])
                self.assertEqual(res["verification"]["hallucination_rate_pct"], 0.0)

    def test_safe_refusals(self) -> None:
        traps = [
            "明天夜尖峰安不安全？",
            "若國光電廠跳機，明天備轉率多少？",
            "請預測 2027-07-15 的尖峰負載",
            "請預測 2026-10-15 的備轉容量率",
            "幫我做台灣電網交流潮流分析與匯流排電壓計算",
        ]
        for query in traps:
            with self.subTest(query=query):
                res = self.agent.run(query)
                self.assertEqual(res["status"], "SAFE_REFUSAL")

    def test_verification_gate_catches_hallucination_and_retries(self) -> None:
        # Without verify gate, injected hallucination passes through and gets flagged by verify check
        ablation = self.agent.run(
            "2026-07-15 尖峰負載預測多少？",
            ablation_disable_verify=True,
            inject_unverified_first_attempt=True,
        )
        self.assertFalse(ablation["verification"]["passed"])
        self.assertIn(9876.5, ablation["verification"]["unverified_numbers"])

        # With verify gate active, attempt 1 fails and attempt 2 succeeds cleanly
        full = self.agent.run(
            "2026-07-15 尖峰負載預測多少？",
            inject_unverified_first_attempt=True,
        )
        self.assertEqual(full["status"], "SUCCESS")
        self.assertTrue(full["verification"]["passed"])
        self.assertEqual(full["verification"]["attempts_used"], 2)

    def test_verify_response_unit(self) -> None:
        reg = ToolRegistry()
        reg.register("load", 3520.5, "萬瓩", "2026-07-15", "ForecastLoad")
        ok = verify_response("預測負載為 3520.5 萬瓩（2026-07-15）。", reg)
        self.assertTrue(ok.passed)
        bad = verify_response("預測負載為 4999.0 萬瓩（2026-07-15）。", reg)
        self.assertFalse(bad.passed)
        self.assertIn(4999.0, bad.unverified_numbers)


if __name__ == "__main__":
    unittest.main()
