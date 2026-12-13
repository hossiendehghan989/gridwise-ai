import os
from datetime import datetime
from pathlib import Path

import pandas as pd
from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from src.advanced import multi_horizon_forecast, validate_dataset
from src.energy_optimizer import load_dataset

app = FastAPI(title="GridWise AI API", version="2.0.0", description="Energy forecasting and decision-support service")
DATA_PATH = Path("data/energydata_complete.csv")
API_KEY = os.getenv("GRIDWISE_API_KEY")


def require_api_key(x_api_key: str | None = Header(default=None)):
    """Require a shared key when GRIDWISE_API_KEY is configured."""
    if API_KEY and x_api_key != API_KEY:
        raise HTTPException(status_code=401, detail="Invalid or missing API key")


def _load_dataset_or_503():
    if not DATA_PATH.is_file():
        raise HTTPException(status_code=503, detail="Dataset unavailable; run download_data.py")
    try:
        return load_dataset(DATA_PATH)
    except (OSError, ValueError, TypeError, UnicodeError, pd.errors.ParserError, pd.errors.EmptyDataError) as exc:
        raise HTTPException(status_code=503, detail="Dataset is unreadable or fails the expected schema and cadence") from exc


class ForecastRequest(BaseModel):
    horizon: int = Field(default=24, ge=1, le=168)
    issue_time: datetime | None = None


@app.get("/health")
def health():
    """Liveness only: a missing dataset should not make the process look dead."""
    return {"status": "ok", "service_alive": True, "dataset_available": DATA_PATH.is_file()}


@app.get("/ready")
def readiness():
    """Readiness: data must load and pass the UCI quality/cadence contract."""
    data = _load_dataset_or_503()
    report = validate_dataset(data)
    if not report.passed:
        raise HTTPException(status_code=503, detail="Dataset failed readiness quality checks")
    timezone = data["date"].dt.tz
    return {
        "status": "ready",
        "rows": report.rows,
        "cadence_minutes": report.cadence_minutes,
        "latest_observation": str(data["date"].max()),
        "timestamp_timezone": str(timezone) if timezone is not None else "naive (unresolved)",
    }


@app.get("/quality", dependencies=[Depends(require_api_key)])
def quality():
    return validate_dataset(_load_dataset_or_503()).__dict__


@app.post("/forecast", dependencies=[Depends(require_api_key)])
def forecast(request: ForecastRequest):
    data = _load_dataset_or_503()
    if not validate_dataset(data).passed:
        raise HTTPException(status_code=503, detail="Dataset failed readiness quality checks")
    issue_time = request.issue_time or data["date"].max()
    try:
        if issue_time > data["date"].max():
            raise HTTPException(status_code=422, detail="issue_time cannot be later than the latest available observation")
    except TypeError as exc:
        raise HTTPException(
            status_code=422,
            detail="issue_time and dataset timestamps must use compatible time zones",
        ) from exc
    try:
        output = multi_horizon_forecast(data, request.horizon, issue_time=issue_time)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    output["timestamp"] = output["timestamp"].astype(str)
    return output.to_dict(orient="records")
