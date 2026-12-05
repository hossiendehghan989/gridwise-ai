import numpy as np
import pandas as pd

from src.energy_optimizer import benchmark_models, build_features, optimize_schedule


def sample_frame(n=48, freq="h"):
    dates = pd.date_range("2016-01-01", periods=n, freq=freq)
    data = {"date": dates, "Appliances": np.linspace(50, 250, n), "lights": np.ones(n)}
    for i in range(1, 10):
        data[f"T{i}"] = np.full(n, 20.0)
        data[f"RH_{i}"] = np.full(n, 45.0)
    data["T_out"] = 10.0
    data["Press_mm_hg"] = 750.0
    data["RH_out"] = 70.0
    data["Windspeed"] = 2.0
    data["Visibility"] = 10.0
    data["Tdewpoint"] = 8.0
    return pd.DataFrame(data)


def test_feature_builder_has_cyclical_time_features():
    X, y, features = build_features(sample_frame())
    assert len(X) == len(y) == 24
    assert "hour_sin" in features
    assert "dow_cos" in features
    assert "appliances_lag_24" in features
    assert "appliances_roll_6" in features


def test_same_time_previous_day_baseline_uses_144_rows_at_ten_minute_cadence():
    frame = sample_frame(n=300, freq="10min")
    table, _ = benchmark_models(frame)
    row = table.loc[table["model"] == "Naive · same time previous day"].iloc[0]

    X, y, _ = build_features(frame)
    split = int(len(X) * 0.8)
    holdout_dates = frame.loc[X.index, "date"].iloc[split:]
    actual = y.iloc[split:].to_numpy()
    raw = frame.set_index("date")["Appliances"]
    expected_daily = raw.shift(144).loc[holdout_dates].to_numpy()
    wrong_four_hour = raw.shift(24).loc[holdout_dates].to_numpy()

    expected_mae = np.mean(np.abs(actual - expected_daily))
    wrong_four_hour_mae = np.mean(np.abs(actual - wrong_four_hour))
    assert np.isclose(row["mae_wh"], expected_mae)
    assert not np.isclose(row["mae_wh"], wrong_four_hour_mae)


def test_optimizer_preserves_flexible_energy_and_caps_load():
    plan = optimize_schedule(
        np.array([100, 200, 300, 150], dtype=float),
        flexible_energy_wh=400,
        max_power_wh=200,
        price=np.array([1.0, 0.8, 0.3, 0.5]),
        carbon_intensity=np.array([0.9, 0.8, 0.4, 0.5]),
    )
    assert np.isclose(plan["optimized"].sum(), 400)
    assert plan["optimized"].max() <= 200.0001
    assert plan["energy_shifted_wh"] > 0
    assert plan["optimized_peak_wh"] <= plan["baseline_peak_wh"]


def test_optimizer_rejects_infeasible_energy_budget():
    try:
        optimize_schedule(np.array([100, 100]), flexible_energy_wh=1000, max_power_wh=100)
    except ValueError as exc:
        assert "fit within" in str(exc)
    else:
        raise AssertionError("Expected an infeasible energy budget to fail")
