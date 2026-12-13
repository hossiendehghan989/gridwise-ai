import numpy as np
import pandas as pd
import pytest

from src.advanced import conformal_interval, explain_model, multi_horizon_forecast, validate_dataset
from src.energy_optimizer import benchmark_models, load_dataset, optimize_schedule, train_forecaster
from tests.test_energy_optimizer import sample_frame


def test_validation_rejects_missing_columns_and_reports_bad_rows():
    with pytest.raises(ValueError, match="Missing required"):
        validate_dataset(pd.DataFrame({"date": pd.date_range("2024-01-01", periods=2, freq="h")}))
    frame = sample_frame(4)
    frame.loc[1, "Appliances"] = -1
    frame.loc[2, "T1"] = np.nan
    report = validate_dataset(frame)
    assert not report.passed
    assert report.negative_target_rows == 1
    assert report.missing_cells == 1


def test_forecast_and_conformal_interval_have_expected_shapes():
    frame = sample_frame(96)
    forecast = multi_horizon_forecast(frame, horizon=4, issue_time=frame["date"].max())
    assert list(forecast.columns) == ["timestamp", "horizon", "forecast_wh", "lower_heuristic_wh", "upper_heuristic_wh"]
    interval = conformal_interval(frame)
    assert len(interval) > 0
    assert interval.attrs["coverage_target"] == 0.9
    assert (interval["lower"] <= interval["upper"]).all()


def test_feature_explanation_returns_ranked_features():
    result = explain_model(sample_frame(96), top_n=5)
    assert len(result) == 5
    assert result["importance_mean"].notna().all()


def test_forecasting_benchmarks_and_loader(tmp_path):
    frame = sample_frame(96)
    frame["date"] = pd.date_range("2016-01-01", periods=len(frame), freq="10min")
    path = tmp_path / "energy.csv"
    frame.to_csv(path, index=False)
    loaded = load_dataset(path)
    assert len(loaded) == len(frame)
    forecast = train_forecaster(frame)
    table, _ = benchmark_models(frame)
    assert forecast.test_size > 0
    assert {"model", "mae_wh", "rmse_wh"}.issubset(table.columns)
    assert "Naive · same hour yesterday" not in set(table["model"])


def test_loader_rejects_duplicate_and_irregular_timestamps(tmp_path):
    frame = sample_frame(4)
    frame["date"] = pd.date_range("2016-01-01", periods=len(frame), freq="10min")
    path = tmp_path / "energy.csv"
    frame.assign(date=[frame.date.iloc[0], frame.date.iloc[1], frame.date.iloc[1], frame.date.iloc[3]]).to_csv(path, index=False)
    with pytest.raises(ValueError, match="strictly increasing and unique"):
        load_dataset(path)

    frame.loc[2, "date"] = frame.loc[2, "date"] + pd.Timedelta(minutes=10)
    frame.to_csv(path, index=False)
    with pytest.raises(ValueError, match=r"strictly increasing and unique|regular interval grid"):
        load_dataset(path)


def test_quality_report_requires_regular_ten_minute_cadence():
    frame = sample_frame(4)
    hourly = frame.copy()
    hourly["date"] = pd.date_range("2016-01-01", periods=len(hourly), freq="h")
    hourly_report = validate_dataset(hourly)
    assert not hourly_report.passed
    assert hourly_report.irregular_intervals == len(hourly) - 1

    frame["date"] = pd.date_range("2016-01-01", periods=len(frame), freq="10min")
    assert validate_dataset(frame).passed
    frame.loc[2, "date"] += pd.Timedelta(minutes=10)
    report = validate_dataset(frame)
    assert not report.passed
    assert report.irregular_intervals > 0


def test_optimizer_rejects_bad_inputs():
    with pytest.raises(ValueError, match="one-dimensional"):
        optimize_schedule(np.array([[1, 2], [3, 4]]))
    with pytest.raises(ValueError, match="match"):
        optimize_schedule(np.array([1, 2]), price=np.array([1]))
    with pytest.raises(ValueError, match="finite"):
        optimize_schedule(np.array([1, np.nan]))
    with pytest.raises(ValueError, match="negative"):
        optimize_schedule(np.array([1, -1]))
    with pytest.raises(ValueError, match="finite"):
        optimize_schedule(np.array([1, 2]), price_weight=np.inf)
    with pytest.raises(ValueError, match="one-dimensional"):
        optimize_schedule(np.array([1, 2]), carbon_intensity=np.array([[1, 2]]))
