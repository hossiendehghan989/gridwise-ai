"""Production-oriented extensions for GridWise AI."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import numpy as np
import pandas as pd
from scipy.optimize import linprog
from sklearn.inspection import permutation_importance

from .energy_optimizer import build_features, train_forecaster


@dataclass
class DataQualityReport:
    rows: int
    columns: int
    duplicate_timestamps: int
    irregular_intervals: int
    missing_cells: int
    negative_target_rows: int
    cadence_minutes: float | None
    passed: bool


def validate_dataset(df: pd.DataFrame) -> DataQualityReport:
    required = {"date", "Appliances"}
    missing_columns = required.difference(df.columns)
    if missing_columns:
        raise ValueError(f"Missing required columns: {sorted(missing_columns)}")
    timestamps = pd.DatetimeIndex(pd.to_datetime(df["date"], errors="raise"))
    diffs = timestamps[1:] - timestamps[:-1]
    cadence = float(np.median(diffs.total_seconds() / 60)) if len(diffs) else None
    irregular = int((diffs != pd.Timedelta(minutes=10)).sum())
    missing = int(df.isna().sum().sum())
    negative = int((df["Appliances"] < 0).sum())
    duplicates = int(timestamps.duplicated().sum())
    report = DataQualityReport(
        rows=len(df), columns=len(df.columns),
        duplicate_timestamps=duplicates, irregular_intervals=irregular,
        missing_cells=missing, negative_target_rows=negative,
        cadence_minutes=cadence,
        passed=(
            not missing_columns and missing == 0 and negative == 0 and duplicates == 0
            and len(timestamps) >= 2 and timestamps.is_monotonic_increasing and irregular == 0
        ),
    )
    return report


def multi_horizon_forecast(
    df: pd.DataFrame,
    horizon: int = 24,
    *,
    issue_time: pd.Timestamp | datetime | str | None,
) -> pd.DataFrame:
    """Forecast after an explicit issue time using only observations available by then.

    This is a transparent level-reversion heuristic, not a fitted multi-step model.
    Historical one-step deviations set a descriptive spread band; the band is not
    a calibrated prediction interval and makes no coverage claim. Rows with
    malformed or cutoff-incompatible timestamps are excluded from usable history.
    """
    try:
        horizon_value = float(horizon)
    except (OverflowError, TypeError, ValueError):
        horizon_value = float("nan")
    if (
        isinstance(horizon, (bool, np.bool_))
        or not np.isfinite(horizon_value)
        or not horizon_value.is_integer()
        or not 1 <= horizon_value <= 168
    ):
        raise ValueError("horizon must be an integer between 1 and 168 periods")
    if not {"date", "Appliances"}.issubset(df.columns):
        raise ValueError("df must contain date and Appliances columns")
    if issue_time is None:
        raise ValueError("issue_time is required; pass the last timestamp available at forecast issuance")
    try:
        cutoff = pd.Timestamp(issue_time)
    except (OverflowError, TypeError, ValueError) as exc:
        raise ValueError("issue_time must be a valid timestamp") from exc
    if pd.isna(cutoff):
        raise ValueError("issue_time must be a valid timestamp")

    available_dates = []
    available_values = []
    incompatible_timezones = False
    for raw_timestamp, appliance_value in zip(df["date"], df["Appliances"], strict=True):
        try:
            timestamp = pd.Timestamp(raw_timestamp)
        except (OverflowError, TypeError, ValueError):
            continue
        if pd.isna(timestamp):
            continue
        try:
            available_at_issue = timestamp <= cutoff
        except (TypeError, ValueError):
            incompatible_timezones = True
            continue
        if available_at_issue:
            available_dates.append(timestamp)
            available_values.append(appliance_value)

    if not available_dates:
        if incompatible_timezones:
            raise ValueError("date and issue_time must use compatible time zones")
        raise ValueError("No observations are available at or before issue_time")
    observed = pd.DataFrame({"date": available_dates, "Appliances": available_values}).sort_values("date")
    if observed.empty:
        raise ValueError("No observations are available at or before issue_time")
    if observed["date"].duplicated().any():
        raise ValueError("Observed timestamps at or before issue_time must be unique")
    if len(observed) < 2:
        raise ValueError("At least two observations at or before issue_time are required")

    values = pd.to_numeric(observed["Appliances"], errors="coerce").to_numpy(dtype=float)
    if not np.isfinite(values).all():
        raise ValueError("Appliances observations at or before issue_time must be finite numeric values")
    cadence = observed["date"].diff().dropna().median()
    if pd.isna(cadence) or cadence <= pd.Timedelta(0):
        raise ValueError("Could not infer a positive observation cadence before issue_time")

    steps = np.arange(1, int(horizon_value) + 1)
    recent = values[-min(24, len(values)):]
    last_observed = float(values[-1])
    recent_level = float(recent.mean())
    reversion = 1.0 - np.exp(-steps / 8.0)
    point = np.maximum(0.0, last_observed + (recent_level - last_observed) * reversion)

    history = pd.Series(values, dtype=float)
    prior_level = history.shift(1).rolling(window=24, min_periods=1).mean()
    historical_errors = np.abs(history.iloc[1:].to_numpy() - prior_level.iloc[1:].to_numpy())
    one_step_spread = max(float(np.quantile(historical_errors, 0.9, method="higher")), 1.0)
    radius = one_step_spread * np.sqrt(steps)
    lower = np.maximum(0.0, point - radius)
    upper = point + radius
    future = pd.DatetimeIndex(cutoff + cadence * steps, name="timestamp")
    forecast = pd.DataFrame(
        {
            "timestamp": future,
            "horizon": steps,
            "forecast_wh": point,
            "lower_heuristic_wh": lower,
            "upper_heuristic_wh": upper,
        }
    )
    forecast.attrs["issue_time"] = cutoff.isoformat()
    forecast.attrs["band_semantics"] = "uncalibrated heuristic spread; no coverage guarantee"
    return forecast


def explain_model(df: pd.DataFrame, top_n: int = 12) -> pd.DataFrame:
    """Return permutation importance on the chronological holdout."""
    X, y, features = build_features(df)
    split = int(len(X) * 0.8)
    result = train_forecaster(df)
    importance = permutation_importance(
        result.model, X.iloc[split:], y.iloc[split:], n_repeats=3, random_state=42,
        scoring="neg_mean_absolute_error", n_jobs=-1,
    )
    return pd.DataFrame({"feature": features, "importance_mean": importance.importances_mean, "importance_std": importance.importances_std}).sort_values("importance_mean", ascending=False).head(top_n).reset_index(drop=True)


def robust_schedule(
    demand_scenarios: np.ndarray,
    flexible_energy_wh: float = 1200,
    max_power_wh: float = 300,
    shortage_penalty: float = 10.0,
) -> dict[str, np.ndarray | float]:
    """Schedule flexible load against multiple demand scenarios.

    A shared schedule x is chosen before the scenario is known. Each scenario
    has an auxiliary peak variable z_s, and the objective minimizes the worst
    scenario peak plus a small expected-peak term.
    """
    scenarios = np.asarray(demand_scenarios, dtype=float)
    if scenarios.ndim != 2 or scenarios.shape[0] < 2 or scenarios.shape[1] < 2:
        raise ValueError("demand_scenarios must be a 2D array with at least 2 scenarios and periods")
    scenario_count, n = scenarios.shape
    if flexible_energy_wh > n * max_power_wh:
        raise ValueError("flexible energy exceeds total power capacity")
    # Variables: x[0:n], z[0:scenario_count], worst_peak.
    worst_idx = n + scenario_count
    objective = np.zeros(worst_idx + 1)
    objective[n:n + scenario_count] = 0.08
    objective[worst_idx] = 1.0
    a_ub, b_ub = [], []
    for s in range(scenario_count):
        for t in range(n):
            row = np.zeros(worst_idx + 1)
            row[t] = 1
            row[n + s] = -1
            a_ub.append(row)
            b_ub.append(-scenarios[s, t])
        row = np.zeros(worst_idx + 1)
        row[n + s] = 1
        row[worst_idx] = -1
        a_ub.append(row)
        b_ub.append(0)
    equality = np.zeros((1, worst_idx + 1))
    equality[0, :n] = 1
    result = linprog(
        objective, A_ub=np.array(a_ub), b_ub=np.array(b_ub),
        A_eq=equality, b_eq=[flexible_energy_wh],
        bounds=[(0, max_power_wh)] * n + [(0, None)] * (scenario_count + 1), method="highs",
    )
    if not result.success:
        raise ValueError(f"Robust schedule failed: {result.message}")
    schedule = result.x[:n]
    scenario_peaks = np.max(scenarios + schedule, axis=1)
    return {"schedule": schedule, "scenario_peaks": scenario_peaks, "worst_case_peak_wh": float(scenario_peaks.max()), "mean_peak_wh": float(scenario_peaks.mean()), "energy_budget_wh": float(schedule.sum())}


def economic_summary(baseline_load: np.ndarray, optimized_load: np.ndarray, price_per_kwh: np.ndarray, peak_rate_per_kw: float = 8.0) -> dict[str, float]:
    """Estimate energy and peak-charge savings for a scenario."""
    baseline = np.asarray(baseline_load, dtype=float)
    optimized = np.asarray(optimized_load, dtype=float)
    price = np.asarray(price_per_kwh, dtype=float)
    if not (len(baseline) == len(optimized) == len(price)):
        raise ValueError("load and price arrays must have the same length")
    baseline_energy_cost = float(np.sum(baseline / 1000 * price))
    optimized_energy_cost = float(np.sum(optimized / 1000 * price))
    baseline_peak_cost = float(baseline.max() / 1000 * peak_rate_per_kw)
    optimized_peak_cost = float(optimized.max() / 1000 * peak_rate_per_kw)
    return {
        "baseline_energy_cost": baseline_energy_cost,
        "optimized_energy_cost": optimized_energy_cost,
        "energy_cost_saving": baseline_energy_cost - optimized_energy_cost,
        "baseline_peak_charge": baseline_peak_cost,
        "optimized_peak_charge": optimized_peak_cost,
        "total_estimated_saving": (baseline_energy_cost + baseline_peak_cost) - (optimized_energy_cost + optimized_peak_cost),
    }


def annualized_roi(annual_saving: float, implementation_cost: float, annual_operating_cost: float = 0.0) -> dict[str, float]:
    """Return transparent first-year ROI and payback period."""
    if implementation_cost <= 0:
        raise ValueError("implementation_cost must be positive")
    net_annual = float(annual_saving - annual_operating_cost)
    return {
        "net_annual_saving": net_annual,
        "first_year_roi_pct": float((net_annual - implementation_cost) / implementation_cost * 100),
        "simple_payback_years": float(implementation_cost / net_annual) if net_annual > 0 else float("inf"),
    }


def conformal_interval(df: pd.DataFrame, coverage: float = 0.9) -> pd.DataFrame:
    """Construct a split-conformal interval from a chronological calibration set."""
    if not 0 < coverage < 1:
        raise ValueError("coverage must be between 0 and 1")
    X, y, _ = build_features(df)
    n = len(X)
    train_end = int(n * 0.6)
    calibration_end = int(n * 0.8)
    from sklearn.ensemble import HistGradientBoostingRegressor
    model = HistGradientBoostingRegressor(max_iter=300, learning_rate=0.055, max_leaf_nodes=31, random_state=42)
    model.fit(X.iloc[:train_end], y.iloc[:train_end])
    calibration_pred = model.predict(X.iloc[train_end:calibration_end])
    scores = np.abs(y.iloc[train_end:calibration_end].to_numpy() - calibration_pred)
    quantile = float(np.quantile(scores, np.ceil((len(scores) + 1) * coverage) / len(scores), method="higher"))
    test_pred = model.predict(X.iloc[calibration_end:])
    dates = df.loc[X.index, "date"].iloc[calibration_end:]
    frame = pd.DataFrame({"timestamp": dates, "actual": y.iloc[calibration_end:].to_numpy(), "forecast": test_pred})
    frame["lower"] = np.maximum(0, frame["forecast"] - quantile)
    frame["upper"] = frame["forecast"] + quantile
    frame["covered"] = frame["actual"].between(frame["lower"], frame["upper"])
    frame.attrs["coverage_target"] = coverage
    frame.attrs["radius_wh"] = quantile
    return frame


def retraining_decision(current_mae: float, baseline_mae: float, drift_score: float, mae_threshold: float = 1.25, drift_threshold: float = 0.2) -> dict[str, bool | str]:
    """Deterministic policy for triggering model review or retraining."""
    error_trigger = current_mae > baseline_mae * mae_threshold
    drift_trigger = drift_score >= drift_threshold
    retrain = error_trigger or drift_trigger
    reason = "; ".join(filter(None, ["forecast error degraded" if error_trigger else "", "feature drift exceeded threshold" if drift_trigger else ""]))
    return {"retrain": retrain, "error_trigger": error_trigger, "drift_trigger": drift_trigger, "reason": reason or "no trigger"}
