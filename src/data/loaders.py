"""Loaders for raw and processed GridReserve datasets."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = PROJECT_ROOT / "data" / "raw"
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"


def load_raw_datasets(raw_dir: Path = RAW_DIR) -> dict[str, pd.DataFrame]:
    """Load all 7 raw CSV files from data/raw/."""
    required = [
        "near_3y_reserve.csv",
        "past_power_supply_demand.csv",
        "future_2m_forecast.csv",
        "weather_466920.csv",
        "weather_467490.csv",
        "weather_467441.csv",
        "plant_units.csv",
    ]
    missing = [f for f in required if not (raw_dir / f).exists()]
    if missing:
        raise FileNotFoundError(f"Missing raw CSV files in {raw_dir}: {missing}")

    return {
        "near_3y": pd.read_csv(raw_dir / "near_3y_reserve.csv"),
        "past_supply_demand": pd.read_csv(raw_dir / "past_power_supply_demand.csv"),
        "future_2m": pd.read_csv(raw_dir / "future_2m_forecast.csv"),
        "weather_466920": pd.read_csv(raw_dir / "weather_466920.csv"),
        "weather_467490": pd.read_csv(raw_dir / "weather_467490.csv"),
        "weather_467441": pd.read_csv(raw_dir / "weather_467441.csv"),
        "plant_units": pd.read_csv(raw_dir / "plant_units.csv"),
    }


def load_daily_grid_weather(processed_dir: Path = PROCESSED_DIR) -> pd.DataFrame:
    """Load unified 1,339-day cleaned dataset."""
    path = processed_dir / "daily_grid_weather.csv"
    if not path.exists():
        raise FileNotFoundError(f"Processed file not found: {path}. Run `python -m src.data.cleaning` first.")
    df = pd.read_csv(path)
    df["date"] = pd.to_datetime(df["date"])
    return df


def load_unit_generation(processed_dir: Path = PROCESSED_DIR) -> pd.DataFrame:
    """Load cleaned 608-day unit-level generation dataset (2025-01-01 to 2026-08-31)."""
    path = processed_dir / "unit_generation_cleaned.csv"
    if not path.exists():
        raise FileNotFoundError(f"Processed file not found: {path}.")
    df = pd.read_csv(path)
    df["date"] = pd.to_datetime(df["date"])
    return df


def load_future_2m_forecast(processed_dir: Path = PROCESSED_DIR) -> pd.DataFrame:
    """Load cleaned 6-row official 2-month forecast showcase dataset."""
    path = processed_dir / "future_2m_cleaned.csv"
    if not path.exists():
        raise FileNotFoundError(f"Processed file not found: {path}.")
    df = pd.read_csv(path)
    df["date"] = pd.to_datetime(df["date"])
    return df
