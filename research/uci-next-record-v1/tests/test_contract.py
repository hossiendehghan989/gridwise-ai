import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import uci_experiment as exp  # noqa: E402


def fixture_frame(n=180):
    dates = pd.date_range("2016-01-01 00:00:00", periods=n, freq="10min")
    df = pd.DataFrame({"date": dates, "Appliances": np.arange(n, dtype=float) + 100.0})
    for j, name in enumerate(exp.COVARIATES):
        df[name] = np.arange(n, dtype=float) + j
    return df


def test_target_is_exactly_next_record_and_origin_features_are_causal():
    df = fixture_frame()
    base = exp.build_next_record_frame(df)
    row = base.loc[base["origin_row"] == 50].iloc[0]
    assert row["target_wh"] == df.loc[51, "Appliances"]
    assert row["origin_time"] == df.loc[50, "date"]
    assert row["target_time"] == df.loc[51, "date"]
    assert row["lights"] == df.loc[50, "lights"]
    assert row["lights"] != df.loc[51, "lights"]

    changed = df.copy()
    changed.loc[51, "lights"] = -9999.0
    after = exp.build_next_record_frame(changed).loc[lambda x: x["origin_row"] == 50].iloc[0]
    assert after["lights"] == row["lights"]
    assert after["target_wh"] == row["target_wh"]


def test_model_lag_24_and_daily_baseline_are_distinct():
    df = fixture_frame()
    out = exp.build_next_record_frame(df)
    row = out.loc[out["origin_row"] == 150].iloc[0]
    assert row["target_lag_1_wh"] == df.loc[150, "Appliances"]
    assert row["target_lag_24_from_origin_wh"] == df.loc[126, "Appliances"]
    assert row["target_roll_6_from_origin_wh"] == pytest.approx(df.loc[145:150, "Appliances"].mean())
    # Target is source row 151; the previous-day baseline is source row 7 (151 - 144).
    assert row["previous_24h_wh"] == df.loc[7, "Appliances"]


def test_schedule_obeys_budget_and_cap_and_rejects_infeasible_energy(monkeypatch):
    forecast = np.full(exp.SCHEDULE_HORIZON, 100.0)
    schedule = exp.choose_flexible_schedule(forecast, (1.0, 0.0, 0.0), 100.0)
    exp.check_schedule(schedule)
    assert schedule.sum() == pytest.approx(120.0)
    assert schedule.max() <= 30.0
    monkeypatch.setattr(exp, "FLEX_BUDGET_WH", 361.0)
    with pytest.raises(ValueError, match="infeasible"):
        exp.choose_flexible_schedule(forecast, (1.0, 0.0, 0.0), 100.0)


def test_moving_block_interval_is_reproducible_and_contains_point_mean():
    x = np.sin(np.arange(1000) / 20.0)
    a = exp.moving_block_ci(x, block_length=100, replicates=500, seed=123)
    b = exp.moving_block_ci(x, block_length=100, replicates=500, seed=123)
    assert a == b
    assert a["ci95_low"] <= a["mean"] <= a["ci95_high"]
