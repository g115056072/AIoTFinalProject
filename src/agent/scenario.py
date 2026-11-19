"""Scenario simulation engine for generator outages, temperature shocks, and reserve light assessment."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from src.analytics.load_model import ConformalQuantileLoadModel
from src.data.loaders import load_daily_grid_weather, load_future_2m_forecast
from src.knowledge.lights import classify_light
from src.knowledge.unit_kb import UnitKnowledgeBase


def _prob_load_exceeds(threshold_load: float, q10: float, q50: float, q90: float) -> float:
    """Estimate P(L > threshold_load) via piecewise-linear CDF across (q10, q50, q90) + tail decay."""
    if threshold_load <= q10:
        # Tail below q10
        span = max(q50 - q10, 15.0)
        cdf = max(0.01, 0.10 * np.exp((threshold_load - q10) / span))
    elif threshold_load <= q50:
        span = max(q50 - q10, 1e-6)
        cdf = 0.10 + 0.40 * ((threshold_load - q10) / span)
    elif threshold_load <= q90:
        span = max(q90 - q50, 1e-6)
        cdf = 0.50 + 0.40 * ((threshold_load - q50) / span)
    else:
        span = max(q90 - q50, 15.0)
        cdf = min(0.995, 1.0 - 0.10 * np.exp(-(threshold_load - q90) / span))
    return round(float(np.clip(1.0 - cdf, 0.005, 0.995)) * 100.0, 1)


class ScenarioEngine:
    """Computes counterfactual reserve capacity, reserve rate, light status, and outage impacts."""

    def __init__(
        self,
        df_grid: pd.DataFrame | None = None,
        df_future: pd.DataFrame | None = None,
        unit_kb: UnitKnowledgeBase | None = None,
        load_model: ConformalQuantileLoadModel | None = None,
    ) -> None:
        self.df_grid = df_grid if df_grid is not None else load_daily_grid_weather()
        self.df_future = df_future if df_future is not None else load_future_2m_forecast()
        self.unit_kb = unit_kb if unit_kb is not None else UnitKnowledgeBase()

        if load_model is not None and load_model.is_fitted:
            self.load_model = load_model
        else:
            self.load_model = ConformalQuantileLoadModel()
            train_df = self.df_grid[self.df_grid["date"] <= pd.Timestamp("2025-08-31")]
            self.load_model.fit(train_df)

    def get_reference_supply(self, target_date: str, supply_mode: str = "auto") -> dict[str, Any]:
        """Resolve baseline net peak supply (S_ref) for historical or future showcase dates."""
        dt = pd.Timestamp(target_date)

        # Future 2-month forecast showcase window (2026-11-01 to 2026-12-21)
        if pd.Timestamp("2026-11-01") <= dt <= pd.Timestamp("2026-12-21"):
            eligible = self.df_future[self.df_future["date"] <= dt].sort_values("date")
            row = eligible.iloc[-1] if not eligible.empty else self.df_future.iloc[0]
            return {
                "net_supply_wan_kw": round(float(row["net_supply_wan_kw"]), 1),
                "official_load_wan_kw": round(float(row["peak_load_wan_kw"]), 1),
                "source": f"台電未來二個月預測（{row['period_label']}）[2]",
                "is_future_showcase": True,
            }

        exact = self.df_grid[self.df_grid["date"] == dt]
        if exact.empty:
            raise ValueError(f"Date {target_date} is outside available supply data coverage.")

        if supply_mode == "pre_incident_weekday_median":
            anchor = min(dt, pd.Timestamp("2025-09-09")) if pd.Timestamp("2025-09-09") <= dt <= pd.Timestamp("2025-09-25") else dt
            hist = self.df_grid[
                (self.df_grid["date"] < anchor)
                & (self.df_grid["date"] >= anchor - pd.Timedelta(days=42))
                & (self.df_grid["date"].dt.dayofweek == dt.dayofweek)
            ]
            s_ref = float(hist["net_supply_wan_kw"].median()) if not hist.empty else float(exact["net_supply_wan_kw"].iloc[0])
            return {
                "net_supply_wan_kw": round(s_ref, 1),
                "official_load_wan_kw": round(float(exact["peak_load_wan_kw"].iloc[0]), 1),
                "source": f"事故前同星期供電能力中位數（基準日 {anchor.strftime('%Y-%m-%d')} 前）",
                "is_future_showcase": False,
            }

        row = exact.iloc[0]
        return {
            "net_supply_wan_kw": round(float(row["net_supply_wan_kw"]), 1),
            "official_load_wan_kw": round(float(row["peak_load_wan_kw"]), 1),
            "actual_reserve_capacity_wan_kw": round(float(row["reserve_capacity_wan_kw"]), 1),
            "actual_reserve_rate_pct": round(float(row["reserve_rate_pct"]), 2),
            "source": "台電歷史供需實績資料 [1][3]",
            "is_future_showcase": False,
        }

    def run_scenario(
        self,
        target_date: str,
        outage_units: list[str] | None = None,
        load_delta_pct: float = 0.0,
        temp_delta_c: float = 0.0,
        supply_mode: str = "auto",
        use_actual_load: bool = False,
        extra_outage_wan_kw: float = 0.0,
    ) -> dict[str, Any]:
        """Run What-If contingency simulation for target_date."""
        outage_units = outage_units or []
        matched_units, unresolved_units = self.unit_kb.resolve_units(outage_units)

        unit_outage_sum = sum(u["capacity_wan_kw"] for u in matched_units)
        total_outage = round(unit_outage_sum + float(extra_outage_wan_kw), 2)

        supply_info = self.get_reference_supply(target_date, supply_mode=supply_mode)
        s_ref = supply_info["net_supply_wan_kw"]
        s_adj = round(s_ref - total_outage, 2)

        forecast = self.load_model.predict_single(target_date, self.df_grid, temp_delta_c=temp_delta_c)
        scale = 1.0 + float(load_delta_pct) / 100.0
        if use_actual_load and forecast["actual_load_wan_kw"] is not None:
            l_q50 = round(float(forecast["actual_load_wan_kw"]) * scale, 2)
            half_width = (forecast["q90"] - forecast["q10"]) / 2.0
            l_q10 = round(l_q50 - half_width, 2)
            l_q90 = round(l_q50 + half_width, 2)
        else:
            l_q10 = round(forecast["q10"] * scale, 2)
            l_q50 = round(forecast["q50"] * scale, 2)
            l_q90 = round(forecast["q90"] * scale, 2)

        # Baseline (before outage & extra load pct shock, at base forecast)
        base_r_cap = round(s_ref - forecast["q50"], 2)
        base_r_pct = round(base_r_cap * 100.0 / forecast["q50"], 2)
        base_light = classify_light(base_r_cap, base_r_pct)

        # Scenario (after outage & shocks)
        r_cap = round(s_adj - l_q50, 2)
        r_pct = round(r_cap * 100.0 / l_q50, 2)
        light = classify_light(r_cap, r_pct)

        # Uncertainty bounds across load quantiles (worst load q90 -> min reserve; best load q10 -> max reserve)
        r_cap_worst = round(s_adj - l_q90, 2)
        r_pct_worst = round(r_cap_worst * 100.0 / l_q90, 2)
        light_worst = classify_light(r_cap_worst, r_pct_worst)

        r_cap_best = round(s_adj - l_q10, 2)
        r_pct_best = round(r_cap_best * 100.0 / l_q10, 2)
        light_best = classify_light(r_cap_best, r_pct_best)

        # Risk probabilities for hitting Yellow (<10%) or Orange (<=6%)
        prob_below_10 = _prob_load_exceeds(s_adj / 1.10, l_q10, l_q50, l_q90)
        prob_below_6 = _prob_load_exceeds(s_adj / 1.06, l_q10, l_q50, l_q90)

        fast_outage = round(sum(u["capacity_wan_kw"] for u in matched_units if u["ramp_class"] == "FAST"), 2)
        slow_outage = round(sum(u["capacity_wan_kw"] for u in matched_units if u["ramp_class"] == "SLOW"), 2)

        return {
            "date": target_date,
            "peak_type": "日間尖峰",
            "supply": {
                "s_ref_wan_kw": s_ref,
                "s_adj_wan_kw": s_adj,
                "total_outage_wan_kw": total_outage,
                "fast_outage_wan_kw": fast_outage,
                "slow_outage_wan_kw": slow_outage,
                "source": supply_info["source"],
                "is_future_showcase": supply_info["is_future_showcase"],
            },
            "load": {
                "q10_wan_kw": l_q10,
                "q50_wan_kw": l_q50,
                "q90_wan_kw": l_q90,
                "base_q50_wan_kw": forecast["q50"],
                "actual_load_wan_kw": forecast["actual_load_wan_kw"],
                "load_delta_pct": load_delta_pct,
                "temp_delta_c": temp_delta_c,
                "temp_max_mean3": forecast["temp_max_mean3"],
                "weather_source": forecast["weather_source"],
            },
            "outage_units": matched_units,
            "unresolved_units": unresolved_units,
            "baseline": {
                "reserve_capacity_wan_kw": base_r_cap,
                "reserve_rate_pct": base_r_pct,
                "light": base_light,
            },
            "scenario": {
                "reserve_capacity_wan_kw": r_cap,
                "reserve_rate_pct": r_pct,
                "light": light,
                "worst_case_reserve_wan_kw": r_cap_worst,
                "worst_case_rate_pct": r_pct_worst,
                "worst_case_light": light_worst,
                "best_case_reserve_wan_kw": r_cap_best,
                "best_case_rate_pct": r_pct_best,
                "best_case_light": light_best,
                "prob_below_10pct": prob_below_10,
                "prob_below_6pct": prob_below_6,
                "n1_ratio": light["n1_ratio"],
            },
        }
