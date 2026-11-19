"""Low-reserve day detection and 7-week same-weekday attribution engine."""

from __future__ import annotations

from typing import Any

import pandas as pd

from src.data.loaders import load_unit_generation
from src.knowledge.lights import classify_light

SYSTEM_META_COLS = {
    "date",
    "net_supply_wan_kw",
    "peak_load_wan_kw",
    "reserve_capacity_wan_kw",
    "reserve_rate_pct",
}

DIAGNOSIS_CAVEAT = (
    "注意：歸因分析比較事件日與前 7 週同星期之『尖峰出力變化』；"
    "發電出力不等於可用裝置容量，低出力可能源於機組跳機、計畫性歲修或調度減載。"
)


def detect_low_reserve_days(
    threshold_pct: float = 10.0,
    df_unit_gen: pd.DataFrame | None = None,
) -> list[dict[str, Any]]:
    """Find all days in past_power_supply_demand where reserve_rate_pct < threshold_pct."""
    df = df_unit_gen if df_unit_gen is not None else load_unit_generation()
    low = df[df["reserve_rate_pct"] < threshold_pct].sort_values("reserve_rate_pct")
    results: list[dict[str, Any]] = []
    for _, row in low.iterrows():
        light = classify_light(float(row["reserve_capacity_wan_kw"]), float(row["reserve_rate_pct"]))
        results.append(
            {
                "date": row["date"].strftime("%Y-%m-%d"),
                "weekday": row["date"].day_name(),
                "net_supply_wan_kw": round(float(row["net_supply_wan_kw"]), 1),
                "peak_load_wan_kw": round(float(row["peak_load_wan_kw"]), 1),
                "reserve_capacity_wan_kw": round(float(row["reserve_capacity_wan_kw"]), 1),
                "reserve_rate_pct": round(float(row["reserve_rate_pct"]), 2),
                "light_code": light["code"],
                "light_label_zh": light["label_zh"],
            }
        )
    return results


def attribute_low_reserve(
    target_date: str,
    top_k: int = 5,
    df_unit_gen: pd.DataFrame | None = None,
) -> dict[str, Any]:
    """Compare target_date unit outputs against the mean of the preceding 7 same-weekday days."""
    df = df_unit_gen if df_unit_gen is not None else load_unit_generation()
    target_dt = pd.Timestamp(target_date)
    target_row_df = df[df["date"] == target_dt]
    if target_row_df.empty:
        raise ValueError(f"Date {target_date} is outside unit generation coverage (2025-01-01 to 2026-08-31).")

    target_row = target_row_df.iloc[0]
    baseline_dates = [target_dt - pd.Timedelta(days=7 * w) for w in range(1, 8)]
    baseline_df = df[df["date"].isin(baseline_dates)]

    if baseline_df.empty:
        raise ValueError(f"Insufficient 7-week historical baseline prior to {target_date}.")

    unit_cols = [c for c in df.columns if c not in SYSTEM_META_COLS]
    deltas: list[dict[str, Any]] = []
    for col in unit_cols:
        actual_val = float(target_row[col])
        base_mean = float(baseline_df[col].mean())
        delta = actual_val - base_mean
        delta_pct = (delta / base_mean * 100.0) if base_mean > 0.1 else 0.0
        deltas.append(
            {
                "unit_group": col,
                "actual_wan_kw": round(actual_val, 1),
                "baseline_7w_mean_wan_kw": round(base_mean, 1),
                "delta_wan_kw": round(delta, 1),
                "delta_pct": round(delta_pct, 1),
            }
        )

    # Sort by largest generation drop (most negative delta first)
    drops_sorted = sorted(deltas, key=lambda x: x["delta_wan_kw"])
    gains_sorted = sorted(deltas, key=lambda x: x["delta_wan_kw"], reverse=True)

    supply_base = float(baseline_df["net_supply_wan_kw"].mean())
    load_base = float(baseline_df["peak_load_wan_kw"].mean())
    reserve_base = float(baseline_df["reserve_capacity_wan_kw"].mean())
    rate_base = float(baseline_df["reserve_rate_pct"].mean())

    light = classify_light(float(target_row["reserve_capacity_wan_kw"]), float(target_row["reserve_rate_pct"]))

    return {
        "date": target_date,
        "weekday": target_dt.day_name(),
        "baseline_window": {
            "count": int(len(baseline_df)),
            "dates": [d.strftime("%Y-%m-%d") for d in sorted(baseline_df["date"])],
        },
        "system_comparison": {
            "actual_net_supply_wan_kw": round(float(target_row["net_supply_wan_kw"]), 1),
            "baseline_net_supply_wan_kw": round(supply_base, 1),
            "supply_delta_wan_kw": round(float(target_row["net_supply_wan_kw"]) - supply_base, 1),
            "actual_peak_load_wan_kw": round(float(target_row["peak_load_wan_kw"]), 1),
            "baseline_peak_load_wan_kw": round(load_base, 1),
            "load_delta_wan_kw": round(float(target_row["peak_load_wan_kw"]) - load_base, 1),
            "actual_reserve_capacity_wan_kw": round(float(target_row["reserve_capacity_wan_kw"]), 1),
            "baseline_reserve_capacity_wan_kw": round(reserve_base, 1),
            "actual_reserve_rate_pct": round(float(target_row["reserve_rate_pct"]), 2),
            "baseline_reserve_rate_pct": round(rate_base, 2),
        },
        "light": light,
        "top_drops": drops_sorted[:top_k],
        "top_gains": gains_sorted[:3],
        "all_unit_deltas": drops_sorted,
        "caveat": DIAGNOSIS_CAVEAT,
    }
