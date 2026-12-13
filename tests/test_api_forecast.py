import pandas as pd
import pytest
from fastapi import HTTPException

import api
from tests.test_energy_optimizer import sample_frame


def ten_minute_frame(n=4):
    frame = sample_frame(n)
    frame["date"] = pd.date_range("2016-01-01", periods=n, freq="10min")
    return frame


def test_api_passes_requested_issue_time_to_forecast(monkeypatch, tmp_path):
    data_path = tmp_path / "energy.csv"
    data_path.touch()
    frame = ten_minute_frame()
    requested_time = frame.loc[2, "date"]
    observed = {}
    result = pd.DataFrame({"timestamp": [requested_time + pd.Timedelta(hours=1)], "horizon": [1]})

    monkeypatch.setattr(api, "DATA_PATH", data_path)
    monkeypatch.setattr(api, "load_dataset", lambda _: frame)

    def stub_forecast(data, horizon, *, issue_time):
        observed.update(data=data, horizon=horizon, issue_time=issue_time)
        return result.copy()

    monkeypatch.setattr(api, "multi_horizon_forecast", stub_forecast)
    response = api.forecast(api.ForecastRequest(horizon=1, issue_time=requested_time))

    assert observed["data"] is frame
    assert observed["horizon"] == 1
    assert observed["issue_time"] == requested_time
    assert response[0]["timestamp"] == str(requested_time + pd.Timedelta(hours=1))


def test_api_defaults_issue_time_to_latest_loaded_timestamp(monkeypatch, tmp_path):
    data_path = tmp_path / "energy.csv"
    data_path.touch()
    frame = ten_minute_frame()
    observed = {}

    monkeypatch.setattr(api, "DATA_PATH", data_path)
    monkeypatch.setattr(api, "load_dataset", lambda _: frame)

    def stub_forecast(data, horizon, *, issue_time):
        observed["issue_time"] = issue_time
        return pd.DataFrame({"timestamp": [issue_time], "horizon": [horizon]})

    monkeypatch.setattr(api, "multi_horizon_forecast", stub_forecast)

    api.forecast(api.ForecastRequest(horizon=1))
    assert observed["issue_time"] == frame["date"].max()


@pytest.mark.parametrize(
    "issue_time, expected_detail",
    [
        (pd.Timestamp("2016-01-05"), "later than the latest available observation"),
        (pd.Timestamp("2016-01-04", tz="UTC"), "compatible time zones"),
    ],
)
def test_api_rejects_unavailable_or_timezone_incompatible_issue_time(
    monkeypatch, tmp_path, issue_time, expected_detail
):
    data_path = tmp_path / "energy.csv"
    data_path.touch()
    frame = ten_minute_frame()
    monkeypatch.setattr(api, "DATA_PATH", data_path)
    monkeypatch.setattr(api, "load_dataset", lambda _: frame)

    with pytest.raises(HTTPException) as exc_info:
        api.forecast(api.ForecastRequest(horizon=1, issue_time=issue_time))

    assert exc_info.value.status_code == 422
    assert expected_detail in exc_info.value.detail


def test_health_is_liveness_while_readiness_requires_valid_data(monkeypatch, tmp_path):
    missing_path = tmp_path / "missing.csv"
    monkeypatch.setattr(api, "DATA_PATH", missing_path)
    assert api.health()["service_alive"] is True
    assert api.health()["dataset_available"] is False
    with pytest.raises(HTTPException) as exc_info:
        api.readiness()
    assert exc_info.value.status_code == 503


def test_readiness_reports_valid_dataset_and_rejects_bad_cadence(monkeypatch, tmp_path):
    data_path = tmp_path / "energy.csv"
    data_path.touch()
    frame = ten_minute_frame()
    monkeypatch.setattr(api, "DATA_PATH", data_path)
    monkeypatch.setattr(api, "load_dataset", lambda _: frame)
    ready = api.readiness()
    assert ready["status"] == "ready"
    assert ready["rows"] == len(frame)
    assert ready["cadence_minutes"] == 10

    irregular = frame.copy()
    irregular.loc[2, "date"] += pd.Timedelta(minutes=10)
    monkeypatch.setattr(api, "load_dataset", lambda _: irregular)
    with pytest.raises(HTTPException) as exc_info:
        api.readiness()
    assert exc_info.value.status_code == 503


def test_forecast_returns_service_unavailable_for_quality_failure(monkeypatch, tmp_path):
    data_path = tmp_path / "energy.csv"
    data_path.touch()
    frame = ten_minute_frame()
    frame.loc[2, "Appliances"] = -1
    monkeypatch.setattr(api, "DATA_PATH", data_path)
    monkeypatch.setattr(api, "load_dataset", lambda _: frame)
    with pytest.raises(HTTPException) as exc_info:
        api.forecast(api.ForecastRequest(horizon=1))
    assert exc_info.value.status_code == 503
    assert "readiness quality checks" in exc_info.value.detail
