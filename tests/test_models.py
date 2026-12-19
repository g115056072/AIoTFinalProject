"""Tests for load forecasting anti-leakage, conformal calibration, and attribution."""

import unittest

import pandas as pd

from src.analytics.attribution import attribute_low_reserve, detect_low_reserve_days
from src.analytics.load_model import (
    FORBIDDEN_LEAKAGE_COLS,
    ConformalQuantileLoadModel,
    engineer_features,
    evaluate_quantile_predictions,
)
from src.data.loaders import load_daily_grid_weather


class TestAnalyticsModels(unittest.TestCase):
    def test_feature_anti_leakage(self) -> None:
        df = load_daily_grid_weather().head(20)
        feats = engineer_features(df)
        overlap = set(feats.columns) & FORBIDDEN_LEAKAGE_COLS
        self.assertEqual(overlap, set())

    def test_conformal_quantile_coverage_and_accuracy(self) -> None:
        df = load_daily_grid_weather()
        train = df[df["date"] <= pd.Timestamp("2025-08-31")]
        test = df[df["date"] >= pd.Timestamp("2025-09-01")]
        model = ConformalQuantileLoadModel().fit(train, apply_conformal=True)
        q10, q50, q90 = model.predict(test)

        self.assertTrue((q10 <= q50).all())
        self.assertTrue((q50 <= q90).all())

        metrics = evaluate_quantile_predictions(test["peak_load_wan_kw"].to_numpy(), q10, q50, q90)
        self.assertLess(metrics.mae, 130.0)
        # Split conformal prediction guarantees >= ~80% nominal coverage (conservative spring-summer cal window reaches ~96%)
        self.assertGreaterEqual(metrics.coverage_80_pct, 75.0)
        self.assertLessEqual(metrics.coverage_80_pct, 98.0)

    def test_low_reserve_detection_and_attribution(self) -> None:
        low_days = detect_low_reserve_days(10.0)
        self.assertEqual(len(low_days), 35)
        self.assertEqual(low_days[0]["date"], "2025-09-23")

        diag = attribute_low_reserve("2025-09-23", top_k=5)
        self.assertEqual(diag["top_drops"][0]["unit_group"], "林口#2")
        self.assertLess(diag["top_drops"][0]["delta_wan_kw"], -50.0)


if __name__ == "__main__":
    unittest.main()
