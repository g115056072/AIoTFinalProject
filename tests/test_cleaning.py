"""Tests for raw data invariants and 8-rule data cleaning pipeline."""

import json
import unittest
from pathlib import Path

import pandas as pd

from src.data.loaders import (
    PROCESSED_DIR,
    load_daily_grid_weather,
    load_future_2m_forecast,
    load_unit_generation,
)


class TestDataCleaning(unittest.TestCase):
    def test_merged_daily_dataset_invariants(self) -> None:
        df = load_daily_grid_weather()
        self.assertEqual(len(df), 1339)
        self.assertEqual(df["date"].min().strftime("%Y-%m-%d"), "2023-01-01")
        self.assertEqual(df["date"].max().strftime("%Y-%m-%d"), "2026-08-31")
        # Trace rain (-9.8) must be cleaned to >= 0
        self.assertTrue((df["precip_sum3"] >= 0.0).all())
        for col in ("precip_466920", "precip_467490", "precip_467441"):
            self.assertTrue((df[col] >= 0.0).all())

    def test_cleaning_report_anomalies_and_overlap(self) -> None:
        report_path = PROCESSED_DIR / "cleaning_report.json"
        self.assertTrue(report_path.exists())
        report = json.loads(report_path.read_text(encoding="utf-8"))

        self.assertEqual(report["anomalous_reserve_rows_count"], 6)
        self.assertEqual(len(report["dropped_all_zero_unit_cols"]), 6)
        self.assertEqual(report["overlap_2025_days"], 365)
        self.assertLess(report["overlap_2025_load_mean_rel_error_pct"], 0.05)

        # Light counts match Proposal & DESIGN.md
        self.assertEqual(report["near_3y_light_counts"].get("GREEN"), 1046)
        self.assertEqual(report["near_3y_light_counts"].get("YELLOW"), 50)
        self.assertEqual(report["past_light_counts"].get("GREEN"), 573)
        self.assertEqual(report["past_light_counts"].get("YELLOW"), 35)
        self.assertEqual(report["past_min_reserve_date"], "2025-09-23")
        self.assertAlmostEqual(report["past_min_reserve_rate_pct"], 6.08, places=2)

    def test_unit_generation_and_future_2m(self) -> None:
        df_u = load_unit_generation()
        self.assertEqual(len(df_u), 608)
        for retired_col in ("核一#1", "核一#2", "核二#1", "核二#2", "核三#1", "麥寮#2"):
            self.assertNotIn(retired_col, df_u.columns)
        # Linkou #2 drops to 0 starting 2025-09-15
        sep15 = df_u[df_u["date"] == pd.Timestamp("2025-09-15")].iloc[0]
        self.assertEqual(float(sep15["林口#2"]), 0.0)

        df_f = load_future_2m_forecast()
        self.assertEqual(len(df_f), 6)


if __name__ == "__main__":
    unittest.main()
