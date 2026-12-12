import importlib.util
from contextlib import contextmanager
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "gridwise_wpuq_dataset", PACKAGE_ROOT / "src" / "wpuq_dataset.py"
)
assert SPEC is not None and SPEC.loader is not None
wpuq = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(wpuq)


def _panel(values):
    timestamps = pd.date_range("2019-01-01", periods=len(values), freq="15min", tz="UTC")
    return pd.DataFrame({
        "timestamp_utc": timestamps,
        "household_id": ["home_a"] * len(values),
        "pv_category": ["no_pv"] * len(values),
        "channel": ["household"] * len(values),
        "active_power_w": values,
    })


@pytest.mark.parametrize(
    ("unit", "nanoseconds_per_unit"),
    [("s", 1_000_000_000), ("ms", 1_000_000), ("us", 1_000), ("ns", 1)],
)
def test_numeric_unix_timestamp_units_decode_to_the_same_utc_instants(unit, nanoseconds_per_unit):
    expected = pd.date_range("2019-01-01T00:00:00Z", periods=2, freq="15min")
    values = np.asarray([timestamp.value // nanoseconds_per_unit for timestamp in expected], dtype=np.int64)

    decoded = wpuq._timestamp_series(values)

    assert decoded.equals(expected)


def test_panel_validation_rejects_timezone_naive_timestamps():
    panel = _panel([12.0, 13.0])
    panel["timestamp_utc"] = ["2019-01-01 00:00:00", "2019-01-01 00:15:00"]

    with pytest.raises(ValueError, match="must include an explicit UTC offset"):
        wpuq.validate_wpuq_panel(panel)


def test_panel_validation_normalizes_explicit_timestamp_offsets_to_utc():
    panel = _panel([12.0, 13.0])
    panel["timestamp_utc"] = [
        "2019-01-01T01:00:00+01:00",
        "2019-01-01T01:15:00+01:00",
    ]

    result = wpuq.validate_wpuq_panel(panel)

    assert result["timestamp_utc"].tolist() == list(
        pd.date_range("2019-01-01T00:00:00Z", periods=2, freq="15min")
    )


def test_panel_validation_preserves_missing_power_as_nan():
    result = wpuq.validate_wpuq_panel(_panel([12.0, np.nan, 14.0]))

    assert result["active_power_w"].iloc[0] == 12.0
    assert np.isnan(result["active_power_w"].iloc[1])
    assert result["active_power_w"].iloc[2] == 14.0


@pytest.mark.parametrize("column", ["household_id", "pv_category", "channel"])
def test_panel_validation_rejects_missing_identity_or_group_fields(column):
    panel = _panel([12.0, 13.0])
    panel.loc[0, column] = None

    with pytest.raises(ValueError, match=f"{column} values must not be missing"):
        wpuq.validate_wpuq_panel(panel)


@pytest.mark.parametrize(
    ("column", "value", "message"),
    [
        ("household_id", " ", "household_id values must be non-empty strings"),
        ("pv_category", "unknown", "unknown PV categories"),
        ("channel", "UNKNOWN", "unknown channels"),
    ],
)
def test_panel_validation_rejects_empty_or_unknown_identity_labels(column, value, message):
    panel = _panel([12.0, 13.0])
    panel.loc[0, column] = value

    with pytest.raises(ValueError, match=message):
        wpuq.validate_wpuq_panel(panel)


def test_panel_validation_rejects_one_home_mapped_to_multiple_pv_categories():
    panel = _panel([12.0, 13.0])
    panel.loc[1, "pv_category"] = "with_pv"

    with pytest.raises(ValueError, match="map to exactly one PV category"):
        wpuq.validate_wpuq_panel(panel)


@pytest.mark.parametrize("offset_nanoseconds", [1, 999])
def test_panel_validation_rejects_submicrosecond_timestamp_offsets(offset_nanoseconds):
    panel = _panel([12.0, 13.0])
    panel["timestamp_utc"] = [
        f"2019-01-01T00:00:00.{offset_nanoseconds:09d}Z",
        "2019-01-01T00:15:00.000000000Z",
    ]

    with pytest.raises(ValueError, match="must align to the UTC 15-minute grid"):
        wpuq.validate_wpuq_panel(panel)


@pytest.mark.parametrize("value", [np.inf, -np.inf])
def test_panel_validation_rejects_infinite_power(value):
    with pytest.raises(ValueError, match="must not contain positive or negative infinity"):
        wpuq.validate_wpuq_panel(_panel([12.0, value, 14.0]))


def test_panel_quality_rejects_infinite_power_instead_of_counting_it_as_valid():
    with pytest.raises(ValueError, match="must not contain positive or negative infinity"):
        wpuq.panel_quality(_panel([12.0, np.inf, 14.0]))


def test_numeric_strings_are_normalized_but_non_numeric_power_fails():
    normalized = wpuq.validate_wpuq_panel(_panel(["12.5", "13.0"]))
    assert normalized["active_power_w"].tolist() == [12.5, 13.0]

    with pytest.raises(ValueError, match="must be numeric or missing"):
        wpuq.validate_wpuq_panel(_panel(["12.5", "not-a-number"]))


def test_daily_lag_uses_the_exact_grid_slot_and_does_not_skip_a_missing_observation():
    global_index = pd.date_range("2019-01-01", periods=200, freq="15min", tz="UTC")
    observed_index = global_index.delete(90)
    group = pd.DataFrame({
        "timestamp_utc": observed_index,
        "active_power_w": np.arange(200, dtype=float)[np.arange(200) != 90],
    })

    features = wpuq._features_for_group(group, global_index)

    assert np.isnan(features.loc[global_index[94], "rolling_4_w"])
    assert np.isnan(features.loc[global_index[186], "lag_96_w"])
    assert features.loc[global_index[187], "lag_96_w"] == 91.0


def test_quarter_hour_encoding_distinguishes_four_slots_without_changing_default():
    global_index = pd.date_range("2019-01-01 08:00", periods=4, freq="15min", tz="UTC")
    group = pd.DataFrame({
        "timestamp_utc": global_index,
        "active_power_w": [100.0, 110.0, 120.0, 130.0],
    })

    primary = wpuq._features_for_group(group, global_index)
    hour_only = wpuq._features_for_group(group, global_index, "hour_only")
    quarter_hour = wpuq._features_for_group(group, global_index, "quarter_hour")
    quarter_pairs = set(zip(
        quarter_hour["hour_sin"].round(12),
        quarter_hour["hour_cos"].round(12),
        strict=True,
    ))

    assert primary["hour_sin"].equals(hour_only["hour_sin"])
    assert primary["hour_cos"].equals(hour_only["hour_cos"])
    assert hour_only["hour_sin"].nunique() == 1
    assert hour_only["hour_cos"].nunique() == 1
    assert len(quarter_pairs) == 4


def test_quarter_hour_encoding_handles_repeated_berlin_dst_hour_consistently():
    global_index = pd.date_range("2021-10-31 00:00", periods=8, freq="15min", tz="UTC")
    group = pd.DataFrame({"timestamp_utc": global_index, "active_power_w": np.arange(8, dtype=float)})

    features = wpuq._features_for_group(group, global_index, "quarter_hour")

    assert features["hour_sin"].iloc[0:4].round(12).tolist() == features["hour_sin"].iloc[4:8].round(12).tolist()
    assert features["hour_cos"].iloc[0:4].round(12).tolist() == features["hour_cos"].iloc[4:8].round(12).tolist()


def test_feature_builder_rejects_unknown_hour_encoding():
    global_index = pd.date_range("2019-01-01", periods=2, freq="15min", tz="UTC")
    group = pd.DataFrame({"timestamp_utc": global_index, "active_power_w": [1.0, 2.0]})

    with pytest.raises(ValueError, match="Unsupported hour encoding"):
        wpuq._features_for_group(group, global_index, "minute-of-year")


def test_loader_rejects_malformed_household_key_instead_of_silently_skipping(tmp_path):
    h5py = pytest.importorskip("h5py")
    path = tmp_path / "malformed-key.h5"
    with h5py.File(path, "w") as hdf:
        no_pv = hdf.create_group("NO_PV")
        hdf.create_group("WITH_PV")
        home = no_pv.create_group("renamed_home")
        home.create_group("HOUSEHOLD")
        home.create_group("HEATPUMP")

    with pytest.raises(ValueError, match="expected SFH-number pattern"):
        wpuq.load_wpuq_panel(path)

    with h5py.File(path, "r") as hdf:
        with pytest.raises(TypeError, match="raw h5py.File handles"):
            wpuq.load_wpuq_panel(hdf)
        assert hdf.id.valid


def _write_loader_fixture(path, power_values):
    h5py = pytest.importorskip("h5py")
    dtype = np.dtype([("index", "<i8"), ("P_TOT", "<f8")])
    rows = np.array([(0, power_values[0]), (900, power_values[1])], dtype=dtype)
    with h5py.File(path, "w") as hdf:
        for category, household_id in (("NO_PV", "SFH001"), ("WITH_PV", "SFH002")):
            household = hdf.create_group(category).create_group(household_id)
            for channel in ("HOUSEHOLD", "HEATPUMP"):
                household.create_group(channel).create_dataset("table", data=rows)


def test_path_loader_reads_original_hdf5_after_the_name_is_replaced(tmp_path, monkeypatch):
    path = tmp_path / "input.h5"
    replacement = tmp_path / "replacement.h5"
    _write_loader_fixture(path, (10.0, 20.0))
    _write_loader_fixture(replacement, (900.0, 910.0))
    secure_open = wpuq.open_guarded_hdf5_path

    @contextmanager
    def replace_path_after_open(target, *, package_root, label):
        with secure_open(target, package_root=package_root, label=label) as handle:
            replacement.replace(target)
            yield handle

    monkeypatch.setattr(wpuq, "open_guarded_hdf5_path", replace_path_after_open)

    panel = wpuq.load_wpuq_panel(path)

    assert panel["active_power_w"].max() == 20.0
    assert path.exists()
