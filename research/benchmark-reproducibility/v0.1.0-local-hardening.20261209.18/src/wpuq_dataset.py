"""Reader and reproducible panel benchmark for the official WPuQ HDF5 files."""
from __future__ import annotations

import re
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from src.wpuq_io import (
    GuardedHdf5Input,
    open_guarded_hdf5_path,
    require_guarded_hdf5_input,
)

EXPECTED_CADENCE_SECONDS = 15 * 60
DAILY_LAG_PERIODS = 24 * 60 * 60 // EXPECTED_CADENCE_SECONDS  # 96 rows on the published 15-minute UTC grid.
CHANNELS = {"HOUSEHOLD": "household", "HEATPUMP": "heat_pump"}
DEFAULT_HOUR_ENCODING = "hour_only"
SUPPORTED_HOUR_ENCODINGS = ("hour_only", "quarter_hour")


def validate_wpuq_panel(panel: pd.DataFrame) -> pd.DataFrame:
    """Validate and normalize a WPuQ panel without filling real grid gaps.

    Every timestamp must be parseable, UTC-aligned to the published 15-minute
    grid, and unique within each household/channel series. Missing grid slots
    remain valid and are handled later by feature construction.
    """
    required = {"timestamp_utc", "household_id", "pv_category", "channel", "active_power_w"}
    missing = required.difference(panel.columns)
    if missing:
        raise ValueError(f"Panel is missing required columns: {sorted(missing)}")
    if panel.empty:
        raise ValueError("WPuQ panel is empty")
    normalized = panel.copy()
    for column in ("household_id", "pv_category", "channel"):
        if normalized[column].isna().any():
            raise ValueError(f"WPuQ {column} values must not be missing")
        if not normalized[column].map(
            lambda value: isinstance(value, str) and bool(value.strip())
        ).all():
            raise ValueError(f"WPuQ {column} values must be non-empty strings")
    unknown_categories = sorted(set(normalized["pv_category"]) - {"no_pv", "with_pv"})
    if unknown_categories:
        raise ValueError(f"WPuQ panel contains unknown PV categories: {unknown_categories}")
    unknown_channels = sorted(set(normalized["channel"]) - {"household", "heat_pump"})
    if unknown_channels:
        raise ValueError(f"WPuQ panel contains unknown channels: {unknown_channels}")
    if normalized.groupby("household_id")["pv_category"].nunique().gt(1).any():
        raise ValueError("Each household_id must map to exactly one PV category")
    try:
        power = pd.to_numeric(normalized["active_power_w"], errors="raise").to_numpy(
            dtype=np.float64, na_value=np.nan
        )
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("WPuQ active_power_w values must be numeric or missing") from exc
    if np.isinf(power).any():
        raise ValueError("WPuQ active_power_w values must not contain positive or negative infinity")
    normalized["active_power_w"] = power
    try:
        parsed_timestamps = [pd.Timestamp(value) for value in normalized["timestamp_utc"]]
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("WPuQ panel timestamps must be valid UTC timestamps") from exc
    if any(pd.isna(timestamp) for timestamp in parsed_timestamps):
        raise ValueError("WPuQ panel contains invalid timestamps")
    if any(
        timestamp.tzinfo is None or timestamp.utcoffset() is None
        for timestamp in parsed_timestamps
    ):
        raise ValueError("WPuQ panel timestamps must include an explicit UTC offset")
    try:
        timestamps = pd.to_datetime(parsed_timestamps, errors="coerce", utc=True)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("WPuQ panel timestamps must be valid UTC timestamps") from exc
    if timestamps.isna().any():
        raise ValueError("WPuQ panel contains invalid timestamps")
    normalized["timestamp_utc"] = timestamps
    seconds = (
        normalized["timestamp_utc"].dt.hour * 3600
        + normalized["timestamp_utc"].dt.minute * 60
        + normalized["timestamp_utc"].dt.second
    )
    off_grid = (
        (seconds % EXPECTED_CADENCE_SECONDS != 0)
        | normalized["timestamp_utc"].dt.microsecond.ne(0)
        | normalized["timestamp_utc"].dt.nanosecond.ne(0)
    )
    if off_grid.any():
        raise ValueError("WPuQ panel timestamps must align to the UTC 15-minute grid")
    duplicate = normalized.duplicated(["household_id", "channel", "timestamp_utc"])
    if duplicate.any():
        raise ValueError("WPuQ panel timestamps must be unique within each household/channel series")
    return normalized


def _h5py_module():
    try:
        import h5py
    except ImportError as exc:  # pragma: no cover - depends on optional installation
        raise RuntimeError(
            "WPuQ HDF5 support requires the optional dependency. Install it with "
            "`python -m pip install -r requirements-wpuq.txt`."
        ) from exc
    return h5py


def _field_name(names: tuple[str, ...], candidates: tuple[str, ...]) -> str | None:
    by_lower = {name.lower(): name for name in names}
    for candidate in candidates:
        if candidate.lower() in by_lower:
            return by_lower[candidate.lower()]
    return None


def _timestamp_series(values: np.ndarray) -> pd.DatetimeIndex:
    """Decode finite numeric Unix timestamps in seconds, ms, us, or ns."""
    numeric = np.asarray(values)
    if numeric.ndim != 1 or numeric.size == 0:
        raise ValueError("WPuQ timestamps must be a non-empty one-dimensional array")
    if not np.issubdtype(numeric.dtype, np.number) or np.any(~np.isfinite(numeric)):
        raise ValueError("WPuQ timestamps must be finite numeric Unix values")
    magnitude = float(np.nanmedian(np.abs(numeric.astype(np.float64))))
    if magnitude < 1e11:
        unit = "s"
    elif magnitude < 1e14:
        unit = "ms"
    elif magnitude < 1e17:
        unit = "us"
    else:
        unit = "ns"
    return pd.DatetimeIndex(pd.to_datetime(numeric, unit=unit, utc=True, errors="raise"))


def _extract_table(dataset: Any, source_path: str) -> tuple[pd.DatetimeIndex, np.ndarray, str]:
    """Extract Unix time and the author-defined P_TOT column from one table."""
    raw = dataset[()]
    names = getattr(raw.dtype, "names", None)
    if not names:
        raise ValueError(f"Expected a named HDF5/PyTables table at {source_path}; got {raw.dtype}")

    timestamp_key = _field_name(tuple(names), ("index", "timestamp", "time", "unix_time"))
    if timestamp_key is None:
        raise ValueError(f"No timestamp/index field found at {source_path}: {names}")
    power_key = _field_name(tuple(names), ("P_TOT",))
    if power_key is None:
        raise ValueError(f"No author-provided P_TOT active-power field at {source_path}: {names}")

    timestamps = _timestamp_series(raw[timestamp_key])
    power = np.asarray(raw[power_key], dtype=float).reshape(-1)
    if len(timestamps) != len(power):
        raise ValueError(f"Timestamp and P_TOT lengths differ at {source_path}")
    if timestamps.has_duplicates:
        raise ValueError(f"Duplicate timestamps in WPuQ table {source_path}")
    order = np.argsort(timestamps.asi8)
    return timestamps.take(order), power[order], power_key


@contextmanager
def _open_hdf5_input(path: str | Path | Any, h5py: Any) -> Iterator[Any]:
    """Open a guarded path or borrow a handle created by the guarded HDF5 helper."""
    if isinstance(path, (GuardedHdf5Input, h5py.File)):
        yield require_guarded_hdf5_input(path, h5py, label="WPuQ HDF5 input")
        return
    package_root = Path(__file__).resolve().parents[1]
    with open_guarded_hdf5_path(
        path,
        package_root=package_root,
        label="WPuQ HDF5 input",
    ) as hdf:
        yield hdf


def load_wpuq_panel(path: str | Path | Any) -> pd.DataFrame:
    """Read the 15-minute WPuQ HDF5 file into a tidy multi-household panel.

    A path is opened through the local artifact policy, copied to an anonymous
    snapshot, and that snapshot is given to h5py. Caller-owned raw h5py.File
    handles are rejected; reuse a handle yielded by the guarded helper instead.

    Uses each household's corrected P_TOT active-power profile. For PV homes,
    the WPuQ authors define P_TOT as an estimated load with PV feed-in added
    back; P_TOT_WITH_PV is the PV-netted meter value and is deliberately not
    selected. Heat-pump measurements use their own P_TOT series.
    """
    h5py = _h5py_module()

    records: list[pd.DataFrame] = []
    with _open_hdf5_input(path, h5py) as hdf:
        required_categories = {"NO_PV", "WITH_PV"}
        missing_categories = sorted(required_categories - set(hdf.keys()))
        unknown_categories = sorted(set(hdf.keys()) - required_categories - {"MISC"})
        if missing_categories or unknown_categories:
            raise ValueError(
                "WPuQ category mismatch: "
                f"missing={missing_categories}, unknown={unknown_categories}"
            )
        for category in ("NO_PV", "WITH_PV"):
            category_group = hdf[category]
            if not isinstance(category_group, h5py.Group):
                raise TypeError(f"WPuQ category {category} is not an HDF5 group")
            for household_id in sorted(category_group.keys()):
                if not re.fullmatch(r"SFH\d+", household_id):
                    raise ValueError("WPuQ household key does not match the expected SFH-number pattern")
                household_group = category_group[household_id]
                if not isinstance(household_group, h5py.Group):
                    raise TypeError("WPuQ household entry is not an HDF5 group")
                if set(household_group.keys()) != set(CHANNELS):
                    raise ValueError("WPuQ household channel set is incomplete or contains unknown channels")
                for feed_name, channel in CHANNELS.items():
                    if feed_name not in household_group:
                        raise ValueError("WPuQ household channel is missing")
                    feed_group = household_group[feed_name]
                    if isinstance(feed_group, h5py.Dataset):
                        table = feed_group
                        key_path = f"{category}/{household_id}/{feed_name}"
                    elif isinstance(feed_group, h5py.Group) and "table" in feed_group:
                        table = feed_group["table"]
                        key_path = f"{category}/{household_id}/{feed_name}/table"
                    else:
                        raise ValueError(
                            f"Could not locate the HDF5 table for {category}/{household_id}/{feed_name}"
                        )
                    if not isinstance(table, h5py.Dataset):
                        raise TypeError(f"Expected an HDF5 dataset at {key_path}")
                    timestamps, power, selected_field = _extract_table(table, key_path)
                    records.append(pd.DataFrame({
                        "timestamp_utc": timestamps,
                        "household_id": household_id,
                        "pv_category": category.lower(),
                        "channel": channel,
                        "active_power_w": power,
                        "source_field": selected_field,
                    }))

    if not records:
        raise ValueError("No household or heat-pump WPuQ tables were found")
    panel = pd.concat(records, ignore_index=True)
    panel = panel.sort_values(["channel", "household_id", "timestamp_utc"]).reset_index(drop=True)
    if panel["timestamp_utc"].isna().any():
        raise ValueError("WPuQ panel contains invalid timestamps")
    return validate_wpuq_panel(panel)


def panel_quality(panel: pd.DataFrame) -> pd.DataFrame:
    """Summarize actual valid coverage per home/channel without imputing gaps."""
    required = {"timestamp_utc", "household_id", "channel", "active_power_w"}
    missing = required.difference(panel.columns)
    if missing:
        raise ValueError(f"Panel is missing required columns: {sorted(missing)}")
    try:
        power = pd.to_numeric(panel["active_power_w"], errors="raise").to_numpy(
            dtype=np.float64, na_value=np.nan
        )
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("WPuQ active_power_w values must be numeric or missing") from exc
    if np.isinf(power).any():
        raise ValueError("WPuQ active_power_w values must not contain positive or negative infinity")

    rows: list[dict[str, Any]] = []
    for (household_id, channel), group in panel.groupby(["household_id", "channel"], sort=True):
        series = group.set_index("timestamp_utc")["active_power_w"].sort_index()
        if series.index.has_duplicates:
            raise ValueError(f"Duplicate timestamps for {household_id}/{channel}")
        start = series.index.min().floor("15min")
        end = series.index.max().ceil("15min")
        expected_index = pd.date_range(start, end, freq="15min", tz="UTC")
        aligned = series.reindex(expected_index)
        missing_slots = int(aligned.isna().sum())
        valid_slots = int(aligned.notna().sum())
        diffs = series.index.to_series().diff().dropna().dt.total_seconds().to_numpy()
        rows.append({
            "household_id": household_id,
            "channel": channel,
            "pv_category": str(group["pv_category"].iloc[0]),
            "source_rows": len(series),
            "valid_source_rows": int(series.notna().sum()),
            "grid_slots_between_first_and_last": len(expected_index),
            "missing_15min_slots": missing_slots,
            "coverage_pct": 100 * valid_slots / len(expected_index) if len(expected_index) else np.nan,
            "start_utc": start.isoformat(),
            "end_utc": end.isoformat(),
            "median_observed_gap_seconds": float(np.median(diffs)) if len(diffs) else np.nan,
            "max_observed_gap_seconds": float(np.max(diffs)) if len(diffs) else np.nan,
            "off_15min_grid_timestamps": int(np.sum(
                ((series.index.minute * 60 + series.index.second) % EXPECTED_CADENCE_SECONDS != 0)
                | (series.index.microsecond != 0)
                | (series.index.nanosecond != 0)
            )),
        })
    return pd.DataFrame(rows)


def _features_for_group(
    group: pd.DataFrame,
    global_index: pd.DatetimeIndex,
    hour_encoding: str = DEFAULT_HOUR_ENCODING,
) -> pd.DataFrame:
    series = group.set_index("timestamp_utc")["active_power_w"].sort_index()
    if series.index.has_duplicates:
        raise ValueError("Duplicate timestamps found while building WPuQ features")
    series = series.reindex(global_index)
    local_time = global_index.tz_convert("Europe/Berlin")
    if hour_encoding == "hour_only":
        local_hour = local_time.hour.to_numpy(dtype=float)
    elif hour_encoding == "quarter_hour":
        local_hour = local_time.hour.to_numpy(dtype=float) + local_time.minute.to_numpy(dtype=float) / 60.0
    else:
        raise ValueError(f"Unsupported hour encoding: {hour_encoding}")
    frame = pd.DataFrame(index=global_index)
    frame["target_w"] = series.to_numpy(dtype=float)
    frame["lag_1_w"] = series.shift(1).to_numpy(dtype=float)
    frame["lag_4_w"] = series.shift(4).to_numpy(dtype=float)
    frame["lag_96_w"] = series.shift(DAILY_LAG_PERIODS).to_numpy(dtype=float)
    frame["rolling_4_w"] = series.shift(1).rolling(4, min_periods=4).mean().to_numpy(dtype=float)
    frame["hour_sin"] = np.sin(2 * np.pi * local_hour / 24)
    frame["hour_cos"] = np.cos(2 * np.pi * local_hour / 24)
    frame["weekday_sin"] = np.sin(2 * np.pi * local_time.day_of_week / 7)
    frame["weekday_cos"] = np.cos(2 * np.pi * local_time.day_of_week / 7)
    frame["month"] = local_time.month.to_numpy(dtype=float)
    return frame


def benchmark_wpuq_panel(panel: pd.DataFrame, test_fraction: float = 0.2) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Evaluate persistence, daily-seasonal, and pooled lag/calendar forecasts.

    A single global chronological split is shared by every home. The pooled
    model trains on the first portion of every household and tests on the
    final portion of those same households. This is not a cold-start test on
    unseen households.
    """
    panel = validate_wpuq_panel(panel)
    try:
        fraction = float(test_fraction)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("test_fraction must be between zero and one") from exc
    if not np.isfinite(fraction) or not 0 < fraction < 1:
        raise ValueError("test_fraction must be between zero and one")

    from sklearn.ensemble import HistGradientBoostingRegressor
    from sklearn.metrics import mean_absolute_error, mean_squared_error

    channels = sorted(panel["channel"].dropna().unique())
    if not channels:
        raise ValueError("No channels are available in the WPuQ panel")
    grid_start = panel["timestamp_utc"].min().floor("15min")
    grid_end = panel["timestamp_utc"].max().floor("15min")
    global_index = pd.date_range(grid_start, grid_end, freq="15min", tz="UTC")
    if len(global_index) < 2 * 96:
        raise ValueError("Not enough 15-minute observations for a daily-lag evaluation")
    split_index = int(len(global_index) * (1 - fraction))
    cutoff = global_index[split_index]
    feature_frames: dict[str, list[tuple[str, str, pd.DataFrame]]] = {channel: [] for channel in channels}
    for (household_id, channel), group in panel.groupby(["household_id", "channel"], sort=True):
        feature_frames[channel].append((household_id, str(group["pv_category"].iloc[0]), _features_for_group(group, global_index)))

    result_rows: list[dict[str, Any]] = []
    summary_rows: list[dict[str, Any]] = []
    feature_columns = [
        "lag_1_w", "lag_4_w", "lag_96_w", "rolling_4_w",
        "hour_sin", "hour_cos", "weekday_sin", "weekday_cos", "month",
    ]
    for channel in channels:
        groups = feature_frames[channel]
        train_frames = []
        for _household_id, _pv_category, frame in groups:
            train = frame.loc[frame.index < cutoff]
            train = train.dropna(subset=["target_w", *feature_columns])
            if not train.empty:
                train_frames.append(train)
        if not train_frames:
            raise ValueError(f"No training data remain for channel {channel}")
        training = pd.concat(train_frames, axis=0)
        model = HistGradientBoostingRegressor(
            max_iter=100,
            learning_rate=0.08,
            max_leaf_nodes=15,
            l2_regularization=1.0,
            early_stopping=False,
            random_state=42,
        )
        model.fit(training[feature_columns], training["target_w"])

        all_house_mae: dict[str, list[float]] = {"persistence": [], "previous_24h": [], "pooled_lag_calendar": []}
        all_house_rmse: dict[str, list[float]] = {"persistence": [], "previous_24h": [], "pooled_lag_calendar": []}
        households_scored = 0
        for household_id, pv_category, frame in groups:
            test = frame.loc[frame.index >= cutoff]
            test = test.dropna(subset=["target_w", "lag_1_w", "lag_96_w", *feature_columns])
            if len(test) == 0:
                continue
            model_predictions = model.predict(test[feature_columns])
            predictions = {
                "persistence": test["lag_1_w"].to_numpy(dtype=float),
                "previous_24h": test["lag_96_w"].to_numpy(dtype=float),
                "pooled_lag_calendar": np.asarray(model_predictions, dtype=float),
            }
            actual = test["target_w"].to_numpy(dtype=float)
            households_scored += 1
            for model_name, predicted in predictions.items():
                mae = float(mean_absolute_error(actual, predicted))
                rmse = float(mean_squared_error(actual, predicted) ** 0.5)
                bias = float(np.mean(predicted - actual))
                result_rows.append({
                    "channel": channel,
                    "household_id": household_id,
                    "pv_category": pv_category,
                    "model": model_name,
                    "train_cutoff_utc": cutoff.isoformat(),
                    "test_observations": len(actual),
                    "mae_w": mae,
                    "rmse_w": rmse,
                    "bias_w": bias,
                })
                all_house_mae[model_name].append(mae)
                all_house_rmse[model_name].append(rmse)
        for model_name, values in all_house_mae.items():
            rmses = all_house_rmse[model_name]
            summary_rows.append({
                "channel": channel,
                "model": model_name,
                "households_scored": households_scored,
                "macro_mean_household_mae_w": float(np.mean(values)) if values else np.nan,
                "macro_median_household_mae_w": float(np.median(values)) if values else np.nan,
                "macro_mean_household_rmse_w": float(np.mean(rmses)) if rmses else np.nan,
                "macro_median_household_rmse_w": float(np.median(rmses)) if rmses else np.nan,
            })
    return pd.DataFrame(result_rows), pd.DataFrame(summary_rows)
