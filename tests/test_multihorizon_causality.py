import numpy as np
import pandas as pd
import pytest

from src.advanced import multi_horizon_forecast
from tests.test_energy_optimizer import sample_frame


def test_mutating_every_post_issue_target_cannot_change_forecast_or_band():
    frame = sample_frame(96)
    cutoff_index = 71
    issue_time = frame.loc[cutoff_index, "date"]
    baseline = multi_horizon_forecast(frame, horizon=8, issue_time=issue_time)

    attacked = frame.copy()
    future = attacked["date"] > issue_time
    attacked["Appliances"] = attacked["Appliances"].astype(object)
    poison = np.resize(np.array([1e15, -1e15, np.nan, np.inf, "future-label-poison"], dtype=object), int(future.sum()))
    attacked.loc[future, "Appliances"] = poison
    for column in attacked.columns.difference(["date", "Appliances"]):
        attacked.loc[future, column] = 1e12

    mutated = multi_horizon_forecast(attacked, horizon=8, issue_time=issue_time)
    pd.testing.assert_frame_equal(baseline, mutated)
    assert baseline.attrs["issue_time"] == pd.Timestamp(issue_time).isoformat()
    assert baseline["timestamp"].iloc[0] == issue_time + pd.Timedelta(hours=1)
    assert (baseline["forecast_wh"] >= 0).all()
    assert (baseline["lower_heuristic_wh"] <= baseline["forecast_wh"]).all()
    assert (baseline["forecast_wh"] <= baseline["upper_heuristic_wh"]).all()


def test_deleting_post_issue_rows_cannot_change_forecast_or_band():
    frame = sample_frame(96)
    issue_time = frame.loc[71, "date"]
    full = multi_horizon_forecast(frame, horizon=6, issue_time=issue_time)
    truncated = multi_horizon_forecast(frame.loc[frame["date"] <= issue_time], horizon=6, issue_time=issue_time)
    pd.testing.assert_frame_equal(full, truncated)


@pytest.mark.parametrize(
    "invalid_timestamp",
    [pd.NaT, "not-a-timestamp", pd.Timestamp("2016-01-04", tz="UTC")],
)
def test_invalid_or_incompatible_post_issue_timestamps_cannot_change_forecast(invalid_timestamp):
    frame = sample_frame(96)
    issue_time = frame.loc[71, "date"]
    baseline = multi_horizon_forecast(frame, horizon=6, issue_time=issue_time)

    attacked = frame.copy()
    attacked["date"] = attacked["date"].astype(object)
    future = attacked["date"] > issue_time
    attacked.loc[future, "date"] = invalid_timestamp
    mutated = multi_horizon_forecast(attacked, horizon=6, issue_time=issue_time)

    pd.testing.assert_frame_equal(baseline, mutated)


def test_forecast_is_sensitive_to_the_last_observation_available_at_issue_time():
    frame = sample_frame(96)
    cutoff_index = 71
    issue_time = frame.loc[cutoff_index, "date"]
    baseline = multi_horizon_forecast(frame, horizon=4, issue_time=issue_time)

    changed_history = frame.copy()
    changed_history.loc[cutoff_index, "Appliances"] += 500
    changed = multi_horizon_forecast(changed_history, horizon=4, issue_time=issue_time)
    assert not np.allclose(baseline["forecast_wh"], changed["forecast_wh"])


def test_issue_time_is_required_and_must_have_sufficient_history():
    frame = sample_frame(4)
    with pytest.raises(TypeError, match="issue_time"):
        multi_horizon_forecast(frame, horizon=2)
    with pytest.raises(ValueError, match="At least two observations"):
        multi_horizon_forecast(frame, horizon=2, issue_time=frame.loc[0, "date"])
