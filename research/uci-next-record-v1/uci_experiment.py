"""Mission 03 UCI next-record study. Research-only; does not modify GridWise application code."""
from __future__ import annotations

import hashlib
import itertools
import json
import platform
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import sklearn
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import ExtraTreesRegressor, HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

EXPECTED_CSV_SHA256 = "2820bf712ad0275cb18b85a05250926100d8e65ebb9f4d2d016ca91ea152a25d"
EXPECTED_CSV_BYTES = 11979363
CADENCE_SECONDS = 600
ROWS_PER_DAY = 144
ALPHA = 0.10
SEED = 20261213

COVARIATES = [
    "lights", "T1", "RH_1", "T2", "RH_2", "T3", "RH_3", "T4", "RH_4",
    "T5", "RH_5", "T6", "RH_6", "T7", "RH_7", "T8", "RH_8", "T9", "RH_9",
    "T_out", "Press_mm_hg", "RH_out", "Windspeed", "Visibility", "Tdewpoint",
]
CALENDAR_NUMERIC = [
    "target_is_weekend", "target_hour_sin", "target_hour_cos",
    "target_dow_sin", "target_dow_cos",
]
CALENDAR_CATEGORICAL = ["target_hour", "target_dow", "target_month"]
CALENDAR_FEATURES = CALENDAR_CATEGORICAL + CALENDAR_NUMERIC
LAG_FEATURES = ["target_lag_1_wh", "target_lag_24_from_origin_wh", "target_roll_6_from_origin_wh"]
FULL_FEATURES = COVARIATES + CALENDAR_FEATURES + LAG_FEATURES


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate_source_frame(df: pd.DataFrame) -> dict[str, Any]:
    required = {"date", "Appliances", *COVARIATES}
    missing = sorted(required - set(df.columns))
    if missing:
        raise ValueError(f"UCI CSV lacks required columns: {missing}")
    dates = pd.to_datetime(df["date"], errors="raise")
    if dates.dt.tz is not None:
        raise ValueError("Source `date` unexpectedly has an explicit timezone; protocol expects recorded naive strings")
    if not dates.is_monotonic_increasing:
        raise ValueError("Source timestamps are not sorted")
    if dates.duplicated().any():
        raise ValueError("Source timestamps are duplicated")
    seconds = dates.diff().dropna().dt.total_seconds().to_numpy()
    if not np.all(seconds == CADENCE_SECONDS):
        raise ValueError("Source timestamps do not form an exact 600-second sequence")
    if len(df) != 19735:
        raise ValueError(f"Unexpected UCI row count: {len(df)}")
    numeric = df[["Appliances", *COVARIATES]].apply(pd.to_numeric, errors="coerce")
    return {
        "rows": int(len(df)),
        "start_naive": dates.iloc[0].isoformat(sep=" "),
        "end_naive": dates.iloc[-1].isoformat(sep=" "),
        "unique_timestamps": int(dates.nunique()),
        "adjacent_gaps_seconds": {"min": float(seconds.min()), "max": float(seconds.max()), "unique_count": int(np.unique(seconds).size)},
        "naive_timezone": True,
        "nonfinite_or_missing_target_or_required_covariate_cells": int((~np.isfinite(numeric.to_numpy(dtype=float))).sum()),
    }


def target_calendar(target_time: pd.Series) -> pd.DataFrame:
    dt = pd.to_datetime(target_time)
    hour = dt.dt.hour.astype(int)
    dow = dt.dt.dayofweek.astype(int)
    month = dt.dt.month.astype(int)
    return pd.DataFrame({
        "target_hour": hour,
        "target_dow": dow,
        "target_month": month,
        "target_is_weekend": (dow >= 5).astype(int),
        "target_hour_sin": np.sin(2 * np.pi * hour / 24),
        "target_hour_cos": np.cos(2 * np.pi * hour / 24),
        "target_dow_sin": np.sin(2 * np.pi * dow / 7),
        "target_dow_cos": np.cos(2 * np.pi * dow / 7),
    }, index=target_time.index)


def build_next_record_frame(df: pd.DataFrame) -> pd.DataFrame:
    """Predict Appliances at row t+1 using only values observed through row t.

    The target's scheduled timestamp is known and used only for calendar features.
    All measured covariates come from row t; no weather/light field from row t+1
    enters the feature vector. The 24-row model lag is measured from origin t.
    """
    dates = pd.to_datetime(df["date"]).reset_index(drop=True)
    raw_y = pd.to_numeric(df["Appliances"], errors="coerce").reset_index(drop=True)
    data = df.reset_index(drop=True)
    out = data[COVARIATES].apply(pd.to_numeric, errors="coerce").copy()
    out["origin_row"] = np.arange(len(data), dtype=int)
    out["origin_time"] = dates
    out["target_time"] = dates.shift(-1)
    out["target_wh"] = raw_y.shift(-1)
    calendar = target_calendar(out["target_time"].fillna(out["origin_time"]))
    for col in calendar:
        out[col] = calendar[col]
    out["target_lag_1_wh"] = raw_y
    out["target_lag_24_from_origin_wh"] = raw_y.shift(24)
    out["target_roll_6_from_origin_wh"] = raw_y.rolling(6, min_periods=6).mean()
    out["persistence_wh"] = raw_y
    # Target row t+1's preceding daily observation is row t+1-144 = t-143.
    out["previous_24h_wh"] = raw_y.shift(143)
    out["rolling_6_wh"] = raw_y.rolling(6, min_periods=6).mean()
    out = out.replace([np.inf, -np.inf], np.nan)
    required = [*FULL_FEATURES, "target_wh", "target_time", "origin_time"]
    return out.dropna(subset=required).reset_index(drop=True)


def make_estimators(seed: int = 42) -> dict[str, Any]:
    from lightgbm import LGBMRegressor
    from xgboost import XGBRegressor

    calendar_transform = ColumnTransformer(
        [("calendar", OneHotEncoder(handle_unknown="ignore"), CALENDAR_CATEGORICAL),
         ("numeric", StandardScaler(), CALENDAR_NUMERIC)],
        remainder="drop",
    )
    return {
        "calendar_ridge": make_pipeline(calendar_transform, Ridge(alpha=10.0)),
        "ridge_full": make_pipeline(StandardScaler(), Ridge(alpha=10.0)),
        "random_forest": RandomForestRegressor(n_estimators=180, min_samples_leaf=2, random_state=seed, n_jobs=4),
        "extra_trees": ExtraTreesRegressor(n_estimators=250, min_samples_leaf=2, random_state=seed, n_jobs=4),
        "hist_gradient_boosting": HistGradientBoostingRegressor(
            max_iter=350, learning_rate=0.055, max_leaf_nodes=31,
            l2_regularization=0.4, random_state=seed,
        ),
        "xgboost": XGBRegressor(
            objective="reg:absoluteerror", n_estimators=300, learning_rate=0.05,
            max_depth=6, min_child_weight=10, subsample=0.85, colsample_bytree=0.85,
            reg_lambda=1.0, tree_method="hist", n_jobs=4, verbosity=0, random_state=seed,
        ),
        "lightgbm": LGBMRegressor(
            objective="regression_l1", n_estimators=300, learning_rate=0.05,
            num_leaves=31, min_child_samples=50, reg_lambda=1.0,
            colsample_bytree=0.85, subsample=0.85, subsample_freq=1,
            n_jobs=4, deterministic=True, force_col_wise=True,
            verbosity=-1, random_state=seed,
        ),
    }


def metrics(y: np.ndarray, pred: np.ndarray) -> dict[str, float]:
    y = np.asarray(y, dtype=float)
    pred = np.asarray(pred, dtype=float)
    if y.shape != pred.shape or len(y) == 0 or not np.isfinite(y).all() or not np.isfinite(pred).all():
        raise ValueError("Metric inputs must be equal-length, non-empty, finite vectors")
    err = pred - y
    return {
        "n": int(len(y)),
        "mae_wh": float(np.mean(np.abs(err))),
        "rmse_wh": float(np.sqrt(np.mean(err ** 2))),
        "bias_prediction_minus_actual_wh": float(np.mean(err)),
        "r2": float(1 - np.sum(err ** 2) / np.sum((y - y.mean()) ** 2)),
    }


def moving_block_ci(values: np.ndarray, block_length: int = ROWS_PER_DAY, replicates: int = 10000, seed: int = SEED) -> dict[str, float]:
    """Moving-block percentile interval for a mean; row-IID uncertainty is avoided."""
    x = np.asarray(values, dtype=float)
    if x.ndim != 1 or len(x) < block_length or not np.isfinite(x).all():
        raise ValueError("Need a finite one-dimensional series at least one block long")
    rng = np.random.default_rng(seed)
    n_blocks = int(np.ceil(len(x) / block_length))
    max_start = len(x) - block_length
    starts = rng.integers(0, max_start + 1, size=(replicates, n_blocks))
    offsets = np.arange(block_length)
    draws = x[starts[:, :, None] + offsets[None, None, :]].reshape(replicates, -1)[:, :len(x)]
    means = draws.mean(axis=1)
    return {
        "block_length_rows": int(block_length),
        "block_length_minutes": int(block_length * 10),
        "resamples": int(replicates),
        "mean": float(x.mean()),
        "ci95_low": float(np.quantile(means, 0.025)),
        "ci95_high": float(np.quantile(means, 0.975)),
    }


def pinball(y: np.ndarray, pred: np.ndarray, q: float) -> float:
    residual = np.asarray(y, dtype=float) - np.asarray(pred, dtype=float)
    return float(np.mean(np.maximum(q * residual, (q - 1) * residual)))


def run_interval_analysis(frame: pd.DataFrame, out_dir: Path) -> dict[str, Any]:
    n = len(frame)
    train_end = int(n * 0.60)
    calibration_end = int(n * 0.80)
    X = frame[FULL_FEATURES]
    y = frame["target_wh"].to_numpy(float)
    qs = [0.05, 0.50, 0.95]
    preds: dict[float, np.ndarray] = {}
    records = []
    for q in qs:
        model = HistGradientBoostingRegressor(
            loss="quantile", quantile=q, max_iter=350, learning_rate=0.055,
            max_leaf_nodes=31, l2_regularization=0.4, random_state=42,
        )
        model.fit(X.iloc[:train_end], y[:train_end])
        cal_pred = model.predict(X.iloc[train_end:calibration_end])
        test_pred = model.predict(X.iloc[calibration_end:])
        preds[q] = test_pred
        records.append({"quantile": q, "calibration_pinball_wh": pinball(y[train_end:calibration_end], cal_pred, q), "test_pinball_wh": pinball(y[calibration_end:], test_pred, q)})
    cal_lo = HistGradientBoostingRegressor(loss="quantile", quantile=0.05, max_iter=350, learning_rate=0.055, max_leaf_nodes=31, l2_regularization=0.4, random_state=42)
    cal_hi = HistGradientBoostingRegressor(loss="quantile", quantile=0.95, max_iter=350, learning_rate=0.055, max_leaf_nodes=31, l2_regularization=0.4, random_state=42)
    # Refit the two interval endpoints once more so their calibration predictions are explicit.
    cal_lo.fit(X.iloc[:train_end], y[:train_end]); cal_hi.fit(X.iloc[:train_end], y[:train_end])
    lo_cal = cal_lo.predict(X.iloc[train_end:calibration_end])
    hi_cal = cal_hi.predict(X.iloc[train_end:calibration_end])
    score = np.maximum.reduce([lo_cal - y[train_end:calibration_end], y[train_end:calibration_end] - hi_cal, np.zeros(len(lo_cal))])
    rank = min(len(score), int(np.ceil((len(score) + 1) * (1 - ALPHA))))
    delta = float(np.sort(score)[rank - 1])
    lo = preds[0.05]
    hi = preds[0.95]
    y_test = y[calibration_end:]
    lo_calibrated = lo - delta
    hi_calibrated = hi + delta
    med = preds[0.50]
    coverage_raw = ((y_test >= lo) & (y_test <= hi)).astype(float)
    coverage_cal = ((y_test >= lo_calibrated) & (y_test <= hi_calibrated)).astype(float)
    test_frame = frame.iloc[calibration_end:].reset_index(drop=True)
    pd.DataFrame({
        "origin_time": test_frame["origin_time"], "target_time": test_frame["target_time"],
        "actual_wh": y_test, "q05_raw_wh": lo, "q50_wh": med, "q95_raw_wh": hi,
        "q05_calibrated_wh": lo_calibrated, "q95_calibrated_wh": hi_calibrated,
        "covered_raw": coverage_raw.astype(int), "covered_calibrated": coverage_cal.astype(int),
    }).to_csv(out_dir / "interval_predictions.csv", index=False)
    week = (np.arange(len(test_frame)) // (7 * ROWS_PER_DAY)) + 1
    by_week = []
    for key in np.unique(week):
        m = week == key
        by_week.append({"test_block_7d": int(key), "n": int(m.sum()), "coverage_raw": float(coverage_raw[m].mean()), "coverage_calibrated": float(coverage_cal[m].mean()), "mean_width_raw_wh": float(np.mean(hi[m] - lo[m])), "mean_width_calibrated_wh": float(np.mean(hi_calibrated[m] - lo_calibrated[m]))})
    summary = {
        "nominal_marginal_coverage": 0.90,
        "split": {"fit_fraction": 0.60, "calibration_fraction": 0.20, "test_fraction": 0.20, "n_fit": train_end, "n_calibration": calibration_end - train_end, "n_test": len(y_test)},
        "calibration": {"method": "chronological split conformal expansion of 5th–95th HistGradientBoosting quantile interval using nonconformity max(q05-y, y-q95, 0)", "finite_sample_order_statistic_rank": rank, "calibration_score_count": len(score), "symmetric_expansion_delta_wh": delta, "exchangeability_warning": "Contiguous time series violates the usual split-conformal exchangeability premise; this is an empirical time-aware calibration experiment, not a future-coverage guarantee."},
        "point_metrics_for_q50": metrics(y_test, med),
        "raw_interval": {"coverage": float(coverage_raw.mean()), "mean_width_wh": float(np.mean(hi - lo)), "median_width_wh": float(np.median(hi - lo)), "coverage_ci95_1d_block": moving_block_ci(coverage_raw, ROWS_PER_DAY, 10000, SEED + 1), "coverage_ci95_7d_block": moving_block_ci(coverage_raw, 7 * ROWS_PER_DAY, 5000, SEED + 2)},
        "calibrated_interval": {"coverage": float(coverage_cal.mean()), "mean_width_wh": float(np.mean(hi_calibrated - lo_calibrated)), "median_width_wh": float(np.median(hi_calibrated - lo_calibrated)), "coverage_ci95_1d_block": moving_block_ci(coverage_cal, ROWS_PER_DAY, 10000, SEED + 3), "coverage_ci95_7d_block": moving_block_ci(coverage_cal, 7 * ROWS_PER_DAY, 5000, SEED + 4)},
        "pinball_losses": records,
        "coverage_by_7d_test_block": by_week,
        "household_conditional_coverage": "not estimable: one household",
        "hour_conditional_coverage": "exploratory only; not a calibrated guarantee",
    }
    (out_dir / "uncertainty_summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    return summary


def future_calendar_row(target_time: pd.Timestamp) -> dict[str, float]:
    t = pd.Series([target_time])
    return target_calendar(t).iloc[0].to_dict()


def recursive_forecast(model: Any, df: pd.DataFrame, origin_idx: int, horizon: int) -> np.ndarray:
    """Open-loop recursion; hold measured exogenous covariates at the last known origin."""
    y = pd.to_numeric(df["Appliances"], errors="coerce").to_numpy(float)
    history = list(y[:origin_idx + 1])
    if len(history) < 25:
        raise ValueError("Insufficient history for the declared 24-row feature lag")
    held_covariates = df.iloc[origin_idx][COVARIATES].astype(float).to_dict()
    dates = pd.to_datetime(df["date"])
    output = []
    for step in range(1, horizon + 1):
        target_idx = origin_idx + step
        if target_idx >= len(df):
            raise ValueError("Forecast horizon exceeds source data")
        c = future_calendar_row(dates.iloc[target_idx])
        row = {**held_covariates, **c,
               "target_lag_1_wh": history[-1],
               "target_lag_24_from_origin_wh": history[-25],
               "target_roll_6_from_origin_wh": float(np.mean(history[-6:]))}
        pred = float(model.predict(pd.DataFrame([row], columns=FULL_FEATURES))[0])
        output.append(pred)
        history.append(pred)
    return np.asarray(output)


PRICE_PROFILE = np.array([0.55, 0.55, 0.65, 0.80, 1.00, 1.20, 1.45, 1.50, 1.35, 1.10, 0.80, 0.60])
CARBON_PROFILE = np.array([0.90, 0.88, 0.84, 0.80, 0.76, 0.70, 0.66, 0.62, 0.60, 0.65, 0.75, 0.86])
FLEX_BUDGET_WH = 120.0
FLEX_CAP_WH_PER_INTERVAL = 30.0
SCHEDULE_HORIZON = 12


def choose_flexible_schedule(base_forecast: np.ndarray, weights: tuple[float, float, float], scale_wh: float) -> np.ndarray:
    forecast = np.asarray(base_forecast, dtype=float)
    if forecast.shape != (SCHEDULE_HORIZON,) or not np.isfinite(forecast).all():
        raise ValueError("Forecast horizon must be 12 finite intervals")
    if FLEX_BUDGET_WH <= 0 or FLEX_BUDGET_WH > SCHEDULE_HORIZON * FLEX_CAP_WH_PER_INTERVAL:
        raise ValueError("Flexible energy budget is infeasible under per-interval caps")
    w = np.asarray(weights, dtype=float)
    if not np.isclose(w.sum(), 1.0) or (w < 0).any():
        raise ValueError("Objective weights must be nonnegative and sum to one")
    scale = max(float(scale_wh), 1.0)
    best_score = float("inf")
    best = None
    for slots in itertools.combinations(range(SCHEDULE_HORIZON), 4):
        flex = np.zeros(SCHEDULE_HORIZON, dtype=float)
        flex[list(slots)] = FLEX_CAP_WH_PER_INTERVAL
        peak_norm = float(np.max(forecast + flex)) / scale
        cost_norm = float(np.dot(flex, PRICE_PROFILE) / (FLEX_BUDGET_WH * PRICE_PROFILE.mean()))
        carbon_norm = float(np.dot(flex, CARBON_PROFILE) / (FLEX_BUDGET_WH * CARBON_PROFILE.mean()))
        score = float(np.dot(w, [peak_norm, cost_norm, carbon_norm]))
        if score < best_score:
            best_score, best = score, flex
    if best is None:
        raise RuntimeError("No feasible schedule found")
    return best


def check_schedule(flex: np.ndarray) -> None:
    flex = np.asarray(flex, dtype=float)
    if flex.shape != (SCHEDULE_HORIZON,) or not np.isfinite(flex).all():
        raise AssertionError("invalid schedule shape or nonfinite values")
    if np.any(flex < -1e-9) or np.any(flex > FLEX_CAP_WH_PER_INTERVAL + 1e-9):
        raise AssertionError("per-interval flexible-load cap violated")
    if not np.isclose(flex.sum(), FLEX_BUDGET_WH, atol=1e-8):
        raise AssertionError("flexible energy budget not satisfied")


def run_scheduling(frame: pd.DataFrame, original_df: pd.DataFrame, fitted_models: dict[str, Any], train_median_wh: float, out_dir: Path) -> dict[str, Any]:
    test_start = int(len(frame) * 0.80)
    starts = list(range(test_start, len(frame) - SCHEDULE_HORIZON + 1, SCHEDULE_HORIZON))
    weights_by_objective = {"peak_only": (1.0, 0.0, 0.0), "balanced": (0.70, 0.20, 0.10), "tariff_only": (0.0, 1.0, 0.0)}
    prediction_models = ["persistence", "rolling_mean", "previous_24h", "calendar_ridge", "hist_gradient_boosting", "extra_trees"]
    records = []
    for window_no, frame_start in enumerate(starts):
        origin_idx = int(frame.loc[frame_start, "origin_row"])
        actual = frame.loc[frame_start:frame_start + SCHEDULE_HORIZON - 1, "target_wh"].to_numpy(float)
        if len(actual) != SCHEDULE_HORIZON or not np.isfinite(actual).all():
            continue
        hist = pd.to_numeric(original_df["Appliances"], errors="coerce").to_numpy(float)
        preds: dict[str, np.ndarray] = {
            "oracle": actual.copy(),
            "persistence": np.full(SCHEDULE_HORIZON, hist[origin_idx]),
            "rolling_mean": np.full(SCHEDULE_HORIZON, np.mean(hist[origin_idx - 5:origin_idx + 1])),
            "previous_24h": np.array([hist[origin_idx + j - 143] for j in range(1, SCHEDULE_HORIZON + 1)]),
        }
        target_times = pd.to_datetime(frame.loc[frame_start:frame_start + SCHEDULE_HORIZON - 1, "target_time"])
        cal_x = pd.DataFrame([future_calendar_row(t) for t in target_times], columns=CALENDAR_FEATURES)
        preds["calendar_ridge"] = fitted_models["calendar_ridge"].predict(cal_x)
        preds["hist_gradient_boosting"] = recursive_forecast(fitted_models["hist_gradient_boosting"], original_df, origin_idx, SCHEDULE_HORIZON)
        preds["extra_trees"] = recursive_forecast(fitted_models["extra_trees"], original_df, origin_idx, SCHEDULE_HORIZON)
        for objective, weights in weights_by_objective.items():
            for model_name in ["oracle", *prediction_models]:
                base = preds[model_name]
                flex = choose_flexible_schedule(base, weights, train_median_wh)
                check_schedule(flex)
                actual_total = actual + flex
                uniform = np.full(SCHEDULE_HORIZON, FLEX_BUDGET_WH / SCHEDULE_HORIZON)
                uniform_total = actual + uniform
                records.append({
                    "window_id": window_no,
                    "start_target_time": pd.Timestamp(target_times.iloc[0]).isoformat(),
                    "objective": objective,
                    "forecast_strategy": model_name,
                    "flex_wh_total": float(flex.sum()),
                    "max_flex_wh_per_interval": float(flex.max()),
                    "constraint_violation": False,
                    "unserved_flex_wh": float(max(FLEX_BUDGET_WH - flex.sum(), 0.0)),
                    "actual_peak_after_schedule_wh_per_10min": float(actual_total.max()),
                    "uniform_peak_wh_per_10min": float(uniform_total.max()),
                    "peak_reduction_vs_uniform_wh": float(uniform_total.max() - actual_total.max()),
                    "simulated_total_cost_index": float(np.dot(actual_total, PRICE_PROFILE)),
                    "simulated_flex_cost_index": float(np.dot(flex, PRICE_PROFILE)),
                    "simulated_total_carbon_index": float(np.dot(actual_total, CARBON_PROFILE)),
                    "simulated_flex_carbon_index": float(np.dot(flex, CARBON_PROFILE)),
                    "objective_score_using_forecast": float(np.dot(weights, [np.max(base + flex) / max(train_median_wh, 1.0), np.dot(flex, PRICE_PROFILE) / (FLEX_BUDGET_WH * PRICE_PROFILE.mean()), np.dot(flex, CARBON_PROFILE) / (FLEX_BUDGET_WH * CARBON_PROFILE.mean())])),
                })
    if not records:
        raise RuntimeError("No complete scheduling windows")
    raw = pd.DataFrame(records)
    raw.to_csv(out_dir / "scheduling_windows.csv", index=False)
    group_cols = ["objective", "forecast_strategy"]
    agg = raw.groupby(group_cols).agg(
        windows=("window_id", "count"),
        mean_actual_peak_wh_per_10min=("actual_peak_after_schedule_wh_per_10min", "mean"),
        mean_peak_reduction_vs_uniform_wh=("peak_reduction_vs_uniform_wh", "mean"),
        mean_simulated_total_cost_index=("simulated_total_cost_index", "mean"),
        mean_simulated_flex_cost_index=("simulated_flex_cost_index", "mean"),
        mean_simulated_total_carbon_index=("simulated_total_carbon_index", "mean"),
        mean_simulated_flex_carbon_index=("simulated_flex_carbon_index", "mean"),
        constraint_violations=("constraint_violation", "sum"),
        mean_unserved_flex_wh=("unserved_flex_wh", "mean"),
    ).reset_index()
    agg.to_csv(out_dir / "scheduling_summary.csv", index=False)
    return {
        "horizon_intervals": SCHEDULE_HORIZON,
        "cadence_minutes": 10,
        "complete_windows": int(raw["window_id"].nunique()),
        "window_schedule_rows": int(len(raw)),
        "flexible_energy_budget_wh": FLEX_BUDGET_WH,
        "per_interval_cap_wh": FLEX_CAP_WH_PER_INTERVAL,
        "same_simulated_price_vector_for_all_methods": PRICE_PROFILE.tolist(),
        "same_simulated_carbon_index_vector_for_all_methods": CARBON_PROFILE.tolist(),
        "objective_weights": {k: list(v) for k, v in weights_by_objective.items()},
        "objective_definition": "0.70 * peak/(training median target) + 0.20 * flexible-load price-index cost/(budget*mean price index) + 0.10 * flexible-load carbon-index cost/(budget*mean carbon index); alternate peak-only and tariff-only weights are sensitivity arms.",
        "simulation_only": True,
        "outcomes": "Simulated peak and dimensionless tariff/carbon-index outcomes on one home's UCI Appliances Wh/10-minute series; not whole-home bills, measured tariffs, currency savings, grid emissions, or avoided carbon.",
        "uncertainty": "One-home time-block resampling only; no household-cluster inference.",
        "summary_records": agg.to_dict(orient="records"),
    }


def main(input_path: Path, output_dir: Path) -> None:
    input_path = input_path.resolve()
    output_dir = output_dir.resolve()
    if output_dir.exists():
        raise FileExistsError(f"Refusing to overwrite existing output directory: {output_dir}")
    digest = sha256_file(input_path)
    size = input_path.stat().st_size
    if digest != EXPECTED_CSV_SHA256 or size != EXPECTED_CSV_BYTES:
        raise ValueError(f"UCI input hash/size mismatch: sha256={digest}, bytes={size}")
    df = pd.read_csv(input_path)
    date_info = validate_source_frame(df)
    df["date"] = pd.to_datetime(df["date"], errors="raise")
    frame = build_next_record_frame(df)
    n = len(frame)
    train_end = int(n * 0.80)
    train = frame.iloc[:train_end]
    test = frame.iloc[train_end:]
    if train["target_time"].max() >= test["target_time"].min():
        raise AssertionError("Chronological train/test target times overlap")
    output_dir.mkdir(parents=True)
    X_train = train[FULL_FEATURES]
    X_test = test[FULL_FEATURES]
    y_train = train["target_wh"].to_numpy(float)
    y_test = test["target_wh"].to_numpy(float)
    estimators = make_estimators(42)
    fitted: dict[str, Any] = {}
    prediction_map: dict[str, np.ndarray] = {}
    metric_rows: list[dict[str, Any]] = []
    for name, model in estimators.items():
        feature_names = CALENDAR_FEATURES if name == "calendar_ridge" else FULL_FEATURES
        x_train = train[feature_names]
        x_test = test[feature_names]
        started = time.perf_counter(); model.fit(x_train, y_train); fit_seconds = time.perf_counter() - started
        started = time.perf_counter(); pred = np.asarray(model.predict(x_test), dtype=float); predict_seconds = time.perf_counter() - started
        fitted[name] = model
        prediction_map[name] = pred
        metric_rows.append({"model": name, **metrics(y_test, pred), "fit_seconds": fit_seconds, "predict_seconds": predict_seconds, "feature_count": len(feature_names), "seed": 42})
    baselines = {
        "persistence": test["persistence_wh"].to_numpy(float),
        "previous_24h": test["previous_24h_wh"].to_numpy(float),
        "rolling_mean": test["rolling_6_wh"].to_numpy(float),
    }
    for name, pred in baselines.items():
        prediction_map[name] = pred
        metric_rows.append({"model": name, **metrics(y_test, pred), "fit_seconds": 0.0, "predict_seconds": 0.0, "feature_count": 0, "seed": None})
    predictions = test[["origin_time", "target_time", "origin_row", "target_wh"]].rename(columns={"target_wh": "actual_wh"}).copy()
    for name, pred in prediction_map.items():
        predictions[f"pred_{name}_wh"] = pred
    predictions.to_csv(output_dir / "point_predictions.csv", index=False)
    pd.DataFrame(metric_rows).sort_values("mae_wh").to_csv(output_dir / "model_metrics.csv", index=False)

    # Predeclared primary paired contrast: historical app model family vs persistence.
    gain = np.abs(y_test - baselines["persistence"]) - np.abs(y_test - prediction_map["hist_gradient_boosting"])
    paired = {"contrast": "persistence MAE minus HistGradientBoosting MAE; positive favors model", "n_test_rows": len(y_test), "mean_gain_wh": float(gain.mean()), "one_day_block_ci95": moving_block_ci(gain, 144, 20000, SEED), "two_day_block_ci95": moving_block_ci(gain, 288, 10000, SEED + 1), "seven_day_block_ci95": moving_block_ci(gain, 1008, 5000, SEED + 2), "inference_scope": "One household; moving temporal blocks only. The 7-day interval has fewer than four effective blocks and is a stress sensitivity, not a stable inferential estimate."}

    # Model-family seed sensitivity; metrics remain descriptive, test is not used to choose seeds.
    seed_rows = []
    for name in ["random_forest", "extra_trees", "hist_gradient_boosting", "xgboost", "lightgbm"]:
        for seed in [42, 20261213, 20261214]:
            model = make_estimators(seed)[name]
            start = time.perf_counter(); model.fit(X_train, y_train); fit_s = time.perf_counter() - start
            pred = model.predict(X_test)
            seed_rows.append({"model": name, "seed": seed, **metrics(y_test, pred), "fit_seconds": fit_s})
    pd.DataFrame(seed_rows).to_csv(output_dir / "seed_sensitivity.csv", index=False)

    # Fixed, non-selected hyperparameter variants; final test is descriptive only.
    hp_variants = {
        "hgb_base": {"max_iter": 350, "learning_rate": 0.055, "max_leaf_nodes": 31, "l2_regularization": 0.4},
        "hgb_iter_175": {"max_iter": 175, "learning_rate": 0.055, "max_leaf_nodes": 31, "l2_regularization": 0.4},
        "hgb_iter_700": {"max_iter": 700, "learning_rate": 0.055, "max_leaf_nodes": 31, "l2_regularization": 0.4},
        "hgb_lr_003": {"max_iter": 350, "learning_rate": 0.03, "max_leaf_nodes": 31, "l2_regularization": 0.4},
        "hgb_lr_010": {"max_iter": 350, "learning_rate": 0.10, "max_leaf_nodes": 31, "l2_regularization": 0.4},
        "hgb_leaves_15": {"max_iter": 350, "learning_rate": 0.055, "max_leaf_nodes": 15, "l2_regularization": 0.4},
    }
    hp_rows = []
    for name, kwargs in hp_variants.items():
        model = HistGradientBoostingRegressor(**kwargs, random_state=42)
        start = time.perf_counter(); model.fit(X_train, y_train); fit_s = time.perf_counter() - start
        pred = model.predict(X_test)
        hp_rows.append({"variant": name, **kwargs, **metrics(y_test, pred), "fit_seconds": fit_s, "selection": "none; test-only sensitivity"})
    pd.DataFrame(hp_rows).to_csv(output_dir / "hyperparameter_sensitivity.csv", index=False)

    # Training-window and feature ablations on identical test timestamps.
    sensitivity_rows = []
    train_end_time = pd.Timestamp(train["origin_time"].iloc[-1])
    for days in [30, 60, None]:
        sub = train if days is None else train.loc[train["origin_time"] >= train_end_time - pd.Timedelta(days=days)]
        model = HistGradientBoostingRegressor(max_iter=350, learning_rate=0.055, max_leaf_nodes=31, l2_regularization=0.4, random_state=42)
        start = time.perf_counter(); model.fit(sub[FULL_FEATURES], sub["target_wh"]); fit_s = time.perf_counter() - start
        pred = model.predict(X_test)
        sensitivity_rows.append({"sensitivity": "training_window", "condition": "full_first_80pct" if days is None else f"last_{days}_days", "n_train": len(sub), **metrics(y_test, pred), "fit_seconds": fit_s})
    ablations = {
        "full": FULL_FEATURES,
        "calendar_only": CALENDAR_FEATURES,
        "no_target_lags": COVARIATES + CALENDAR_FEATURES,
        "no_calendar": COVARIATES + LAG_FEATURES,
        "lags_calendar_no_weather_or_lights": CALENDAR_FEATURES + LAG_FEATURES,
    }
    for condition, features in ablations.items():
        model = HistGradientBoostingRegressor(max_iter=350, learning_rate=0.055, max_leaf_nodes=31, l2_regularization=0.4, random_state=42)
        start = time.perf_counter(); model.fit(train[features], y_train); fit_s = time.perf_counter() - start
        pred = model.predict(test[features])
        sensitivity_rows.append({"sensitivity": "feature_ablation", "condition": condition, "n_train": len(train), **metrics(y_test, pred), "fit_seconds": fit_s})
    # Controlled training-row thinning is a sample-size stress, not a missingness simulation.
    rng = np.random.default_rng(SEED)
    for frac in [0.90, 0.70]:
        chosen = np.sort(rng.choice(len(train), size=int(len(train) * frac), replace=False))
        model = HistGradientBoostingRegressor(max_iter=350, learning_rate=0.055, max_leaf_nodes=31, l2_regularization=0.4, random_state=42)
        start = time.perf_counter(); model.fit(train.iloc[chosen][FULL_FEATURES], train.iloc[chosen]["target_wh"]); fit_s = time.perf_counter() - start
        pred = model.predict(X_test)
        sensitivity_rows.append({"sensitivity": "training_row_thinning", "condition": f"retain_{int(frac*100)}pct_seed_{SEED}", "n_train": len(chosen), **metrics(y_test, pred), "fit_seconds": fit_s})
    # Tail sensitivity: clip only training labels at the training-only 99th percentile; do not clip test truth.
    q99 = float(np.quantile(y_train, 0.99))
    clipped_y = np.minimum(y_train, q99)
    model = HistGradientBoostingRegressor(max_iter=350, learning_rate=0.055, max_leaf_nodes=31, l2_regularization=0.4, random_state=42)
    start = time.perf_counter(); model.fit(X_train, clipped_y); fit_s = time.perf_counter() - start
    pred = model.predict(X_test)
    sensitivity_rows.append({"sensitivity": "training_label_tail_clipping", "condition": "clip_above_training_q99", "n_train": len(train), "clip_threshold_wh": q99, **metrics(y_test, pred), "fit_seconds": fit_s})
    pd.DataFrame(sensitivity_rows).to_csv(output_dir / "sensitivity_metrics.csv", index=False)

    # Demand-level and calendar error strata, with demand cut points fixed on training only.
    q1, q2 = np.quantile(y_train, [1/3, 2/3])
    stratified = []
    for model_name, pred in prediction_map.items():
        err = pred - y_test
        for group_name, labels in [
            ("demand_tercile", pd.cut(y_test, [-np.inf, q1, q2, np.inf], labels=["low", "mid", "high"])),
            ("target_hour", pd.to_datetime(test["target_time"]).dt.hour.astype(str)),
            ("weekday", pd.to_datetime(test["target_time"]).dt.dayofweek.astype(str)),
        ]:
            for key in sorted(pd.Series(labels).dropna().unique().tolist()):
                mask = np.asarray(labels == key)
                if mask.any():
                    stratified.append({"model": model_name, "stratum": group_name, "level": str(key), **metrics(y_test[mask], pred[mask])})
    pd.DataFrame(stratified).to_csv(output_dir / "stratified_metrics.csv", index=False)

    interval_summary = run_interval_analysis(frame, output_dir)
    schedule_summary = run_scheduling(frame, df, fitted, float(np.median(y_train)), output_dir)
    metrics_summary = {
        "estimand": "next-record one-step prediction of Appliances Wh on the 10-minute timestamp grid; issue after the origin row's measured covariates and target history are available; not a real-time deployment audit because source interval boundary and clock remain undocumented.",
        "data_semantics": {**date_info, "official_csv_sha256": digest, "official_csv_bytes": size, "target_unit": "Wh per 10-minute dataset record", "timezone_status": "naive; unresolved", "interval_start_end_status": "not documented", "source_missingness": "No required target/covariate nonfinite cells in the loaded local CSV."},
        "split": {"effective_rows": n, "warmup_and_missing_rows_dropped": int(len(df) - n), "train_fraction": 0.80, "test_fraction": 0.20, "n_train": len(train), "n_test": len(test), "train_origin_end": pd.Timestamp(train["origin_time"].max()).isoformat(), "test_origin_start": pd.Timestamp(test["origin_time"].min()).isoformat(), "test_target_start": pd.Timestamp(test["target_time"].min()).isoformat(), "test_target_end": pd.Timestamp(test["target_time"].max()).isoformat(), "strictly_chronological": True},
        "model_results": metric_rows,
        "primary_paired_comparison": paired,
        "uncertainty": "Moving-block time bootstrap only; one household prevents household-clustered inference. 1-day blocks are primary; 2-day sensitivity; 7-day block CI is highly unstable with fewer than four effective test blocks.",
        "methods": {"features": FULL_FEATURES, "covariates_from": "origin row t only", "calendar_from": "known scheduled target timestamp t+1", "target": "Appliances[t+1]", "lag1": "Appliances[t]", "lag24": "Appliances[t-24] from origin", "rolling6": "mean Appliances[t-5:t] at origin", "previous_day_baseline": "Appliances[target_row-144]", "hyperparameter_selection": "none on test; fixed configs and predeclared sensitivity variants"},
        "interval_analysis": interval_summary,
        "scheduling_analysis": schedule_summary,
        "limits": ["Single household; no generalization inference.", "2016 UCI data already informed prior project work; this is retrospective.", "Timestamp timezone and interval boundary remain unresolved; the target is the next recorded row, not a fully authenticated operational lead time.", "No source missingness exists in the loaded required fields; source-missingness robustness cannot be inferred from row thinning.", "No real tariffs or carbon series were supplied; scheduling results are controlled simulations only.", "Conformal intervals are time-dependent and cannot promise future coverage."]
    }
    (output_dir / "experiment_summary.json").write_text(json.dumps(metrics_summary, indent=2, default=str) + "\n")
    manifest = {
        "study_id": "mission03-uci-next-record-v1",
        "created_utc": pd.Timestamp.now(tz="UTC").isoformat(),
        "input_name": "energydata_complete.csv",
        "input_sha256": digest,
        "input_bytes": size,
        "source_page": "https://archive.ics.uci.edu/dataset/374/appliances+energy+prediction",
        "code_files": ["uci_experiment.py", "run_experiment.py", "audit_artifacts.py", "tests/test_contract.py"],
        "runtime": {"python": sys.version, "platform": platform.platform(), "numpy": np.__version__, "pandas": pd.__version__, "scikit_learn": sklearn.__version__},
        "protocol": "Chronological next-record target y[t+1] from origin-row measured covariates/history and known target calendar; first 80% effective rows fit, last 20% test; separate 60/20/20 calibration experiment.",
        "output_files": {},
    }
    for p in sorted(output_dir.iterdir()):
        if p.is_file() and p.name != "run_manifest.json":
            manifest["output_files"][p.name] = {"bytes": p.stat().st_size, "sha256": sha256_file(p)}
    (output_dir / "run_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path, help="Official UCI CSV; exact pinned SHA-256 required")
    parser.add_argument("--output", required=True, type=Path, help="Fresh output directory; existing directories are refused")
    args = parser.parse_args()
    main(args.input, args.output)
