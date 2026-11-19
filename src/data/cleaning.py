"""Data cleaning and validation pipeline implementing all 8 rules from DESIGN.md."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from src.data.generate_raw_data import generate_all_raw_data
from src.data.loaders import PROCESSED_DIR, PROJECT_ROOT, RAW_DIR, load_raw_datasets
from src.knowledge.lights import classify_light

KB_UNITS_PATH = PROJECT_ROOT / "kb" / "units.csv"

NEW_SUPPLEMENTAL_UNITS = [
    ("興達", "興達新#1", "燃氣複循環", 130.0, "FAST", "2025-06", True, "補充新機組 [18]（複循環 130 萬瓩）"),
    ("興達", "興達新#2", "燃氣複循環", 130.0, "FAST", "2025-09", True, "補充新機組 [18]（2025-09-09 試運轉事故 [12]）"),
    ("興達", "興達新#3", "燃氣複循環", 130.0, "FAST", "2026-06", True, "補充新機組 [18]（複循環 130 萬瓩）"),
    ("台中", "台中新#1", "燃氣複循環", 130.0, "FAST", "2026-06", True, "補充新機組 [31]（最大單機 130 萬瓩）"),
    ("台中", "台中新#2", "燃氣複循環", 130.0, "FAST", "2026-10", True, "補充新機組 [31]（最大單機 130 萬瓩）"),
]


def _parse_yyyymmdd(series: pd.Series) -> pd.Series:
    return pd.to_datetime(series.astype(str).str.strip(), format="%Y%m%d")


def clean_weather_station(df: pd.DataFrame, station_code: str) -> tuple[pd.DataFrame, int]:
    """Apply Rule 2 & Rule 5: convert -9.8 trace rain to 0, drop unused pressure/visibility cols."""
    out = pd.DataFrame()
    out["date"] = _parse_yyyymmdd(df["觀測日期"])
    precip_raw = pd.to_numeric(df["降水量(mm)"], errors="coerce")
    trace_count = int((precip_raw == -9.8).sum())
    precip_clean = np.where(precip_raw == -9.8, 0.0, precip_raw)

    out[f"temp_max_{station_code}"] = pd.to_numeric(df["最高氣溫(℃)"], errors="coerce")
    out[f"temp_mean_{station_code}"] = pd.to_numeric(df["平均氣溫(℃)"], errors="coerce")
    out[f"temp_min_{station_code}"] = pd.to_numeric(df["最低氣溫(℃)"], errors="coerce")
    out[f"humidity_{station_code}"] = pd.to_numeric(df["相對溼度(%)"], errors="coerce")
    out[f"precip_{station_code}"] = precip_clean
    out[f"sunshine_{station_code}"] = pd.to_numeric(df["日照時數(hr)"], errors="coerce")
    out[f"wind_{station_code}"] = pd.to_numeric(df["平均風速(m/s)"], errors="coerce")
    return out, trace_count


def clean_all_datasets(
    raw_dir: Path = RAW_DIR,
    processed_dir: Path = PROCESSED_DIR,
    kb_units_path: Path = KB_UNITS_PATH,
    generate_if_missing: bool = True,
) -> dict[str, Any]:
    """Run the full 8-rule cleaning pipeline and persist processed CSVs + audit report."""
    processed_dir.mkdir(parents=True, exist_ok=True)
    kb_units_path.parent.mkdir(parents=True, exist_ok=True)

    if generate_if_missing and not (raw_dir / "near_3y_reserve.csv").exists():
        generate_all_raw_data(raw_dir)

    raw = load_raw_datasets(raw_dir)

    # --- Rule 1 & 5: Clean near_3y_reserve (2023-01-01..2025-12-31, 1096 rows) ---
    near_df = raw["near_3y"].copy()
    near_df["date"] = _parse_yyyymmdd(near_df["日期"])
    near_df["reserve_capacity_wan_kw"] = pd.to_numeric(near_df["備轉容量(萬瓩)"])
    near_df["reserve_rate_pct"] = pd.to_numeric(near_df["備轉容量率(%)"])

    # Rule 7: Back-calculate peak load and net supply from near_3y reserve capacity & rate
    near_df["peak_load_wan_kw"] = (near_df["reserve_capacity_wan_kw"] / (near_df["reserve_rate_pct"] / 100.0)).round(2)
    near_df["net_supply_wan_kw"] = (near_df["peak_load_wan_kw"] + near_df["reserve_capacity_wan_kw"]).round(2)

    near_lights = [classify_light(c, r)["code"] for c, r in zip(near_df["reserve_capacity_wan_kw"], near_df["reserve_rate_pct"])]
    near_light_counts = pd.Series(near_lights).value_counts().to_dict()

    # --- Rule 1, 3, 5: Clean past_power_supply_demand (2025-01-01..2026-08-31, 608 rows) ---
    past_df = raw["past_supply_demand"].copy()
    past_df["date"] = _parse_yyyymmdd(past_df["日期"])
    past_df["net_supply_wan_kw"] = pd.to_numeric(past_df["淨尖峰供電能力(萬瓩)"])
    past_df["peak_load_wan_kw"] = pd.to_numeric(past_df["尖峰負載(萬瓩)"])
    past_df["reserve_capacity_wan_kw"] = pd.to_numeric(past_df["備轉容量(萬瓩)"])
    past_df["raw_reserve_rate_pct"] = pd.to_numeric(past_df["備轉容量率(%)"])
    past_df["reserve_rate_pct"] = (past_df["reserve_capacity_wan_kw"] / past_df["peak_load_wan_kw"] * 100.0).round(2)

    anomalies_mask = (past_df["raw_reserve_rate_pct"] - past_df["reserve_rate_pct"]).abs() > 1.0
    anomalous_records = [
        {
            "date": row["date"].strftime("%Y-%m-%d"),
            "raw_reserve_rate_pct": float(row["raw_reserve_rate_pct"]),
            "recomputed_reserve_rate_pct": float(row["reserve_rate_pct"]),
            "reserve_capacity_wan_kw": float(row["reserve_capacity_wan_kw"]),
            "peak_load_wan_kw": float(row["peak_load_wan_kw"]),
        }
        for _, row in past_df.loc[anomalies_mask].iterrows()
    ]

    # Rule 3: Drop all-zero unit columns
    meta_cols = {"日期", "date", "淨尖峰供電能力(萬瓩)", "尖峰負載(萬瓩)", "備轉容量(萬瓩)", "備轉容量率(%)",
                 "net_supply_wan_kw", "peak_load_wan_kw", "reserve_capacity_wan_kw", "raw_reserve_rate_pct", "reserve_rate_pct"}
    unit_cols = [c for c in past_df.columns if c not in meta_cols]
    all_zero_cols = [c for c in unit_cols if float(pd.to_numeric(past_df[c], errors="coerce").fillna(0.0).abs().sum()) == 0.0]
    active_unit_cols = [c for c in unit_cols if c not in all_zero_cols]

    unit_gen_cleaned = past_df[["date", "net_supply_wan_kw", "peak_load_wan_kw", "reserve_capacity_wan_kw", "reserve_rate_pct"] + active_unit_cols].copy()
    unit_gen_cleaned.to_csv(processed_dir / "unit_generation_cleaned.csv", index=False)

    past_lights = [classify_light(c, r)["code"] for c, r in zip(past_df["reserve_capacity_wan_kw"], past_df["reserve_rate_pct"])]
    past_light_counts = pd.Series(past_lights).value_counts().to_dict()

    # --- Rule 6 & 7: 2025 365-day Overlap Cross-Validation & Merge ---
    overlap = pd.merge(
        near_df[["date", "peak_load_wan_kw", "reserve_capacity_wan_kw", "reserve_rate_pct"]],
        past_df[["date", "peak_load_wan_kw", "reserve_capacity_wan_kw", "reserve_rate_pct", "raw_reserve_rate_pct"]],
        on="date",
        suffixes=("_backcalc", "_past"),
    )
    rel_err = ((overlap["peak_load_wan_kw_backcalc"] - overlap["peak_load_wan_kw_past"]).abs() / overlap["peak_load_wan_kw_past"]) * 100.0
    overlap_mre_pct = round(float(rel_err.mean()), 4)

    # Merge rule: 2023-01-01..2025-12-31 from near_3y (with actual past load/supply if available in 2025? Wait:
    # DESIGN.md Rule 6: "2023-01-01 至 2025-12-31 取近三年檔，2026-01-01 起取主檔；2025 年重疊 365 天用於交叉驗證")
    near_part = near_df[["date", "net_supply_wan_kw", "peak_load_wan_kw", "reserve_capacity_wan_kw", "reserve_rate_pct"]].copy()
    near_part["source"] = "near_3y_backcalc"
    past_2026 = past_df[past_df["date"] >= pd.Timestamp("2026-01-01")][
        ["date", "net_supply_wan_kw", "peak_load_wan_kw", "reserve_capacity_wan_kw", "reserve_rate_pct"]
    ].copy()
    past_2026["source"] = "past_supply_demand"

    merged_grid = pd.concat([near_part, past_2026], ignore_index=True).sort_values("date").reset_index(drop=True)
    merged_grid["light_code"] = [
        classify_light(c, r)["code"] for c, r in zip(merged_grid["reserve_capacity_wan_kw"], merged_grid["reserve_rate_pct"])
    ]
    merged_grid["light_label_zh"] = [
        classify_light(c, r)["label_zh"] for c, r in zip(merged_grid["reserve_capacity_wan_kw"], merged_grid["reserve_rate_pct"])
    ]

    # --- Rule 2: Clean 3 Weather Stations and merge ---
    w_466920, tr_1 = clean_weather_station(raw["weather_466920"], "466920")
    w_467490, tr_2 = clean_weather_station(raw["weather_467490"], "467490")
    w_467441, tr_3 = clean_weather_station(raw["weather_467441"], "467441")

    weather_merged = w_466920.merge(w_467490, on="date").merge(w_467441, on="date")
    weather_merged["temp_max_mean3"] = weather_merged[["temp_max_466920", "temp_max_467490", "temp_max_467441"]].mean(axis=1).round(2)
    weather_merged["temp_mean_mean3"] = weather_merged[["temp_mean_466920", "temp_mean_467490", "temp_mean_467441"]].mean(axis=1).round(2)
    weather_merged["temp_min_mean3"] = weather_merged[["temp_min_466920", "temp_min_467490", "temp_min_467441"]].mean(axis=1).round(2)
    weather_merged["humidity_mean3"] = weather_merged[["humidity_466920", "humidity_467490", "humidity_467441"]].mean(axis=1).round(2)
    weather_merged["precip_sum3"] = weather_merged[["precip_466920", "precip_467490", "precip_467441"]].sum(axis=1).round(2)
    weather_merged["sunshine_mean3"] = weather_merged[["sunshine_466920", "sunshine_467490", "sunshine_467441"]].mean(axis=1).round(2)

    daily_grid_weather = merged_grid.merge(weather_merged, on="date", how="inner")
    daily_grid_weather.to_csv(processed_dir / "daily_grid_weather.csv", index=False)

    # --- Clean future_2m_forecast ---
    fut_df = raw["future_2m"].copy()
    fut_df["date"] = _parse_yyyymmdd(fut_df["日期"])
    fut_df = fut_df.rename(
        columns={
            "旬別": "period_label",
            "預估淨尖峰供電能力(萬瓩)": "net_supply_wan_kw",
            "預估尖峰負載(萬瓩)": "peak_load_wan_kw",
            "預估備轉容量(萬瓩)": "reserve_capacity_wan_kw",
            "預估備轉容量率(%)": "reserve_rate_pct",
        }
    )
    fut_df[["date", "period_label", "net_supply_wan_kw", "peak_load_wan_kw", "reserve_capacity_wan_kw", "reserve_rate_pct"]].to_csv(
        processed_dir / "future_2m_cleaned.csv", index=False
    )

    # --- Rule 4 & 8: Clean plant_units (175 units -> 萬瓩) & append 5 new units -> kb/units.csv ---
    units_raw = raw["plant_units"].copy()
    units_raw["capacity_wan_kw"] = (pd.to_numeric(units_raw["裝置容量(瓩)"]) / 10000.0).round(2)
    comm_str = units_raw["商轉日期"].astype(str).str.strip()
    six_digit_count = int((comm_str.str.len() == 6).sum())
    formatted_comm = [f"{s[:4]}-{s[4:6]}-{s[6:8]}" if len(s) == 8 else f"{s[:4]}-{s[4:6]}" for s in comm_str]

    legacy_units = pd.DataFrame(
        {
            "plant_name": units_raw["電廠名稱"],
            "unit_id": units_raw["機組名稱"],
            "fuel_type": units_raw["能源別"],
            "capacity_wan_kw": units_raw["capacity_wan_kw"],
            "ramp_class": units_raw["快慢速分類"],
            "commissioning_date": formatted_comm,
            "is_new_unit": False,
            "status_note": units_raw["狀態"],
        }
    )
    new_units_df = pd.DataFrame(
        NEW_SUPPLEMENTAL_UNITS,
        columns=["plant_name", "unit_id", "fuel_type", "capacity_wan_kw", "ramp_class", "commissioning_date", "is_new_unit", "status_note"],
    )
    kb_units = pd.concat([legacy_units, new_units_df], ignore_index=True)
    kb_units.to_csv(kb_units_path, index=False, encoding="utf-8-sig")
    kb_units.to_csv(processed_dir / "units_cleaned.csv", index=False, encoding="utf-8-sig")

    # Compute exploratory statistics matching DESIGN.md Section 11
    corr_load_temp = round(float(daily_grid_weather["peak_load_wan_kw"].corr(daily_grid_weather["temp_max_mean3"])), 4)
    corr_rate_temp = round(float(daily_grid_weather["reserve_rate_pct"].corr(daily_grid_weather["temp_max_mean3"])), 4)
    corr_supply_load = round(float(daily_grid_weather["net_supply_wan_kw"].corr(daily_grid_weather["peak_load_wan_kw"])), 4)

    min_row = past_df.loc[past_df["reserve_rate_pct"].idxmin()]

    report = {
        "total_merged_days": int(len(daily_grid_weather)),
        "date_range": {
            "start": daily_grid_weather["date"].min().strftime("%Y-%m-%d"),
            "end": daily_grid_weather["date"].max().strftime("%Y-%m-%d"),
        },
        "near_3y_rows": int(len(near_df)),
        "near_3y_light_counts": near_light_counts,
        "past_supply_demand_rows": int(len(past_df)),
        "past_light_counts": past_light_counts,
        "past_min_reserve_date": min_row["date"].strftime("%Y-%m-%d"),
        "past_min_reserve_rate_pct": float(min_row["reserve_rate_pct"]),
        "anomalous_reserve_rows_count": len(anomalous_records),
        "anomalous_reserve_rows": anomalous_records,
        "dropped_all_zero_unit_cols": all_zero_cols,
        "trace_rain_9_8_converted_count": tr_1 + tr_2 + tr_3,
        "overlap_2025_days": int(len(overlap)),
        "overlap_2025_load_mean_rel_error_pct": overlap_mre_pct,
        "legacy_units_count": int(len(legacy_units)),
        "legacy_total_capacity_wan_kw": round(float(legacy_units["capacity_wan_kw"].sum()), 2),
        "six_digit_hydro_comm_dates": six_digit_count,
        "kb_total_units_with_new": int(len(kb_units)),
        "exploratory_correlations": {
            "load_vs_temp_max_mean3": corr_load_temp,
            "reserve_rate_vs_temp_max_mean3": corr_rate_temp,
            "net_supply_vs_peak_load": corr_supply_load,
        },
    }
    (processed_dir / "cleaning_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    audit = clean_all_datasets()
    print(json.dumps(audit, ensure_ascii=False, indent=2))
