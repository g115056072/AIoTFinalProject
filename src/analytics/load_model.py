"""Weather-driven daily peak load forecasting with conformal quantile calibration."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler

from src.data.generate_raw_data import _taiwan_holiday_flag

FORBIDDEN_LEAKAGE_COLS = {
    "peak_load_wan_kw",
    "net_supply_wan_kw",
    "reserve_capacity_wan_kw",
    "reserve_rate_pct",
    "light_code",
    "light_label_zh",
    "太陽能",
    "風力",
    "抽蓄水力",
    "慣常水力",
}

CALENDAR_FEATURE_COLS = [
    "dow_0",
    "dow_1",
    "dow_2",
    "dow_3",
    "dow_4",
    "dow_5",
    "dow_6",
    "is_weekend",
    "is_holiday",
    "month_sin",
    "month_cos",
    "doy_sin",
    "doy_cos",
    "trend_yr",
]

WEATHER_FEATURE_COLS = [
    "temp_max_mean3",
    "temp_mean_mean3",
    "temp_min_mean3",
    "humidity_mean3",
    "precip_sum3",
    "sunshine_mean3",
    "temp_max_466920",
    "temp_max_467490",
    "temp_max_467441",
    "cdd_25",
    "cdd_25_sq",
    "hdd_18",
]


def engineer_features(df: pd.DataFrame, origin_date: str = "2023-01-01") -> pd.DataFrame:
    """Build strictly leak-free calendar and 3-station meteorological features."""
    out = pd.DataFrame(index=df.index)
    dt = pd.to_datetime(df["date"])
    dow = dt.dt.dayofweek.to_numpy()
    for d in range(7):
        out[f"dow_{d}"] = (dow == d).astype(float)
    out["is_weekend"] = (dow >= 5).astype(float)
    out["is_holiday"] = _taiwan_holiday_flag(pd.DatetimeIndex(dt)).astype(float)

    month = dt.dt.month.to_numpy()
    doy = dt.dt.dayofyear.to_numpy()
    out["month_sin"] = np.sin(2 * np.pi * month / 12.0)
    out["month_cos"] = np.cos(2 * np.pi * month / 12.0)
    out["doy_sin"] = np.sin(2 * np.pi * doy / 365.25)
    out["doy_cos"] = np.cos(2 * np.pi * doy / 365.25)
    out["trend_yr"] = (dt - pd.Timestamp(origin_date)).dt.days.to_numpy() / 365.25

    for col in [
        "temp_max_mean3",
        "temp_mean_mean3",
        "temp_min_mean3",
        "humidity_mean3",
        "precip_sum3",
        "sunshine_mean3",
        "temp_max_466920",
        "temp_max_467490",
        "temp_max_467441",
    ]:
        out[col] = pd.to_numeric(df[col], errors="coerce").to_numpy()

    cdd = np.maximum(0.0, out["temp_max_mean3"].to_numpy() - 25.0)
    out["cdd_25"] = cdd
    out["cdd_25_sq"] = cdd ** 2
    out["hdd_18"] = np.maximum(0.0, 18.0 - out["temp_mean_mean3"].to_numpy())

    assert not (set(out.columns) & FORBIDDEN_LEAKAGE_COLS), "Data leakage column detected in features!"
    return out


def pinball_loss(y_true: np.ndarray, y_pred: np.ndarray, q: float) -> float:
    err = y_true - y_pred
    return float(np.mean(np.maximum(q * err, (q - 1.0) * err)))


@dataclass
class ForecastMetrics:
    mae: float
    rmse: float
    mape_pct: float
    pinball_q10: float
    pinball_q50: float
    pinball_q90: float
    pinball_mean: float
    coverage_80_pct: float
    mean_width: float


def evaluate_quantile_predictions(
    y_true: np.ndarray, q10: np.ndarray, q50: np.ndarray, q90: np.ndarray
) -> ForecastMetrics:
    mae = float(np.mean(np.abs(y_true - q50)))
    rmse = float(np.sqrt(np.mean((y_true - q50) ** 2)))
    mape_pct = float(np.mean(np.abs(y_true - q50) / np.maximum(y_true, 1.0)) * 100.0)
    pb10 = pinball_loss(y_true, q10, 0.10)
    pb50 = pinball_loss(y_true, q50, 0.50)
    pb90 = pinball_loss(y_true, q90, 0.90)
    pb_mean = (pb10 + pb50 + pb90) / 3.0
    cov = float(np.mean((y_true >= q10) & (y_true <= q90)) * 100.0)
    width = float(np.mean(q90 - q10))
    return ForecastMetrics(
        mae=round(mae, 2),
        rmse=round(rmse, 2),
        mape_pct=round(mape_pct, 2),
        pinball_q10=round(pb10, 2),
        pinball_q50=round(pb50, 2),
        pinball_q90=round(pb90, 2),
        pinball_mean=round(pb_mean, 2),
        coverage_80_pct=round(cov, 2),
        mean_width=round(width, 2),
    )


class CalendarOnlyRidgeModel:
    """Baseline linear model using only calendar & trend features (no weather)."""

    def __init__(self, alpha: float = 5.0) -> None:
        self.scaler = StandardScaler()
        self.model = Ridge(alpha=alpha)
        self.resid_std = 150.0

    def fit(self, df_train: pd.DataFrame) -> "CalendarOnlyRidgeModel":
        X = engineer_features(df_train)[CALENDAR_FEATURE_COLS].to_numpy()
        y = df_train["peak_load_wan_kw"].to_numpy()
        Xs = self.scaler.fit_transform(X)
        self.model.fit(Xs, y)
        preds = self.model.predict(Xs)
        self.resid_std = float(np.std(y - preds))
        return self

    def predict(self, df: pd.DataFrame) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        X = engineer_features(df)[CALENDAR_FEATURE_COLS].to_numpy()
        q50 = self.model.predict(self.scaler.transform(X))
        z = 1.2816
        return q50 - z * self.resid_std, q50, q50 + z * self.resid_std


class WeatherCalendarRidgeModel:
    """Linear Ridge model with calendar + 3-station meteorological features."""

    def __init__(self, alpha: float = 10.0) -> None:
        self.cols = CALENDAR_FEATURE_COLS + WEATHER_FEATURE_COLS
        self.scaler = StandardScaler()
        self.model = Ridge(alpha=alpha)
        self.conformal_q = 0.0
        self.resid_z = 1.2816
        self.resid_std = 100.0

    def fit(self, df_train: pd.DataFrame, cal_size: int = 180) -> "WeatherCalendarRidgeModel":
        feat = engineer_features(df_train)[self.cols]
        y = df_train["peak_load_wan_kw"].to_numpy()

        if len(df_train) > cal_size + 120:
            X_tr, y_tr = feat.iloc[:-cal_size].to_numpy(), y[:-cal_size]
            X_cal, y_cal = feat.iloc[-cal_size:].to_numpy(), y[-cal_size:]
            Xs_tr = self.scaler.fit_transform(X_tr)
            self.model.fit(Xs_tr, y_tr)
            cal_pred = self.model.predict(self.scaler.transform(X_cal))
            scores = np.abs(y_cal - cal_pred)
            n = len(scores)
            level = min((0.80 * (n + 1)) / n, 1.0)
            self.conformal_q = float(np.quantile(scores, level))
            # Refit on full training window using calibrated conformal radius
            Xs_full = self.scaler.fit_transform(feat.to_numpy())
            self.model.fit(Xs_full, y)
            self.resid_std = self.conformal_q / self.resid_z
        else:
            Xs = self.scaler.fit_transform(feat.to_numpy())
            self.model.fit(Xs, y)
            self.resid_std = float(np.std(y - self.model.predict(Xs)))
            self.conformal_q = self.resid_z * self.resid_std
        return self

    def predict(self, df: pd.DataFrame) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        X = engineer_features(df)[self.cols].to_numpy()
        q50 = self.model.predict(self.scaler.transform(X))
        return q50 - self.conformal_q, q50, q50 + self.conformal_q


class ConformalQuantileLoadModel:
    """Gradient Boosted Quantile Regression (10/50/90%) calibrated with Split Conformal Prediction."""

    def __init__(self, random_state: int = 42) -> None:
        self.cols = CALENDAR_FEATURE_COLS + WEATHER_FEATURE_COLS
        self.random_state = random_state
        self.models: dict[float, GradientBoostingRegressor] = {}
        self.conformal_offset = 0.0
        self.is_fitted = False

    def _make_gbr(self, alpha: float) -> GradientBoostingRegressor:
        return GradientBoostingRegressor(
            loss="quantile",
            alpha=alpha,
            n_estimators=160,
            max_depth=3,
            learning_rate=0.05,
            subsample=0.85,
            min_samples_leaf=8,
            random_state=self.random_state,
        )

    def fit(self, df_train: pd.DataFrame, cal_size: int = 180, apply_conformal: bool = True) -> "ConformalQuantileLoadModel":
        feat = engineer_features(df_train)[self.cols].to_numpy()
        y = df_train["peak_load_wan_kw"].to_numpy()

        if apply_conformal and len(df_train) > cal_size + 150:
            X_tr, y_tr = feat[:-cal_size], y[:-cal_size]
            X_cal, y_cal = feat[-cal_size:], y[-cal_size:]

            cal_preds: dict[float, np.ndarray] = {}
            for q in (0.10, 0.50, 0.90):
                m = self._make_gbr(q)
                m.fit(X_tr, y_tr)
                cal_preds[q] = m.predict(X_cal)

            scores = np.maximum(cal_preds[0.10] - y_cal, y_cal - cal_preds[0.90])
            n = len(scores)
            level = min((0.80 * (n + 1)) / n, 1.0)
            self.conformal_offset = float(np.quantile(scores, level))
        else:
            self.conformal_offset = 0.0

        # Fit final models on all training data up to split boundary
        for q in (0.10, 0.50, 0.90):
            m = self._make_gbr(q)
            m.fit(feat, y)
            self.models[q] = m

        self.is_fitted = True
        return self

    def predict(self, df: pd.DataFrame) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        if not self.is_fitted:
            raise RuntimeError("Model must be fitted before predict().")
        X = engineer_features(df)[self.cols].to_numpy()
        raw_10 = self.models[0.10].predict(X)
        raw_50 = self.models[0.50].predict(X)
        raw_90 = self.models[0.90].predict(X)

        q10 = raw_10 - self.conformal_offset
        q90 = raw_90 + self.conformal_offset
        # Ensure monotonicity across quantiles
        q50 = np.clip(raw_50, q10, q90)
        q10 = np.minimum(q10, q50)
        q90 = np.maximum(q90, q50)
        return q10, q50, q90

    def predict_single(
        self,
        date_str: str,
        df_history: pd.DataFrame,
        temp_delta_c: float = 0.0,
    ) -> dict[str, Any]:
        """Predict load quantiles for a single date using historical weather or seasonal climate analog."""
        target_dt = pd.Timestamp(date_str)
        exact = df_history[df_history["date"] == target_dt]
        weather_source = "CWA 觀測日資料 (466920/467490/467441)"

        if not exact.empty:
            row = exact.iloc[[0]].copy()
        else:
            # Seasonal analog for future showcase dates (2026-11..12) using historical same +/-7 day climate
            doy = target_dt.dayofyear
            doy_diff = np.abs(df_history["date"].dt.dayofyear - doy)
            doy_diff = np.minimum(doy_diff, 365 - doy_diff)
            analog = df_history[doy_diff <= 7]
            row = df_history.iloc[[0]].copy()
            row["date"] = target_dt
            for col in (
                "temp_max_mean3",
                "temp_mean_mean3",
                "temp_min_mean3",
                "humidity_mean3",
                "precip_sum3",
                "sunshine_mean3",
                "temp_max_466920",
                "temp_max_467490",
                "temp_max_467441",
            ):
                row[col] = round(float(analog[col].median()), 2)
            weather_source = "歷年同旬氣候中位數（2023–2025 同期±7日）"

        if temp_delta_c != 0.0:
            for tcol in (
                "temp_max_mean3",
                "temp_mean_mean3",
                "temp_min_mean3",
                "temp_max_466920",
                "temp_max_467490",
                "temp_max_467441",
            ):
                row[tcol] = float(row[tcol].iloc[0]) + float(temp_delta_c)

        q10, q50, q90 = self.predict(row)
        return {
            "date": date_str,
            "q10": round(float(q10[0]), 2),
            "q50": round(float(q50[0]), 2),
            "q90": round(float(q90[0]), 2),
            "conformal_offset": round(float(self.conformal_offset), 2),
            "temp_max_mean3": round(float(row["temp_max_mean3"].iloc[0]), 2),
            "temp_mean_mean3": round(float(row["temp_mean_mean3"].iloc[0]), 2),
            "humidity_mean3": round(float(row["humidity_mean3"].iloc[0]), 1),
            "weather_source": weather_source,
            "actual_load_wan_kw": round(float(exact["peak_load_wan_kw"].iloc[0]), 2) if not exact.empty else None,
        }
