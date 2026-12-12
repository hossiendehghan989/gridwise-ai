import hashlib
import importlib
import io
import json
import sys
import types
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
if str(PACKAGE_ROOT) not in sys.path:
    sys.path.insert(0, str(PACKAGE_ROOT))

# The host repository also has a top-level ``src`` package. Load this package's
# sources under the same local imports used by its runner, then restore any
# already-imported host modules so this test cannot contaminate other tests.
_existing_src_modules = {
    name: module
    for name, module in tuple(sys.modules.items())
    if name == "src" or name.startswith("src.")
}
for _module_name in _existing_src_modules:
    sys.modules.pop(_module_name, None)

_package_src = types.ModuleType("src")
_package_src.__path__ = [str(PACKAGE_ROOT / "src")]
sys.modules["src"] = _package_src

try:
    _benchmark = importlib.import_module("scripts.wpuq_household_heldout")
finally:
    for _module_name in tuple(sys.modules):
        if _module_name == "src" or _module_name.startswith("src."):
            sys.modules.pop(_module_name, None)
    sys.modules.update(_existing_src_modules)

_household_folds = _benchmark._household_folds
benchmark_household_heldout_panel = _benchmark.benchmark_household_heldout_panel
run_household_benchmark = _benchmark.run


@pytest.mark.parametrize("mismatched_field", ["size", "md5", "sha256"])
def test_source_integrity_gate_requires_every_published_digest(mismatched_field, monkeypatch):
    content = b"tiny synthetic integrity fixture"
    expected = {
        "EXPECTED_BYTES": len(content),
        "EXPECTED_MD5": hashlib.md5(content).hexdigest(),
        "EXPECTED_SHA256": hashlib.sha256(content).hexdigest(),
    }
    for name, value in expected.items():
        monkeypatch.setattr(_benchmark, name, value)

    verified = _benchmark._verify_source_file(io.BytesIO(content))
    assert verified["bytes"] == len(content)
    assert verified["sha256"] == expected["EXPECTED_SHA256"]

    broken_name = {
        "size": "EXPECTED_BYTES",
        "md5": "EXPECTED_MD5",
        "sha256": "EXPECTED_SHA256",
    }[mismatched_field]
    bad_value = expected[broken_name] + 1 if mismatched_field == "size" else "0" * len(expected[broken_name])
    monkeypatch.setattr(_benchmark, broken_name, bad_value)
    with pytest.raises(ValueError, match="Zenodo integrity check"):
        _benchmark._verify_source_file(io.BytesIO(content))


def _panel(households=("home_a", "home_b", "home_c")):
    times = pd.date_range("2019-10-16", periods=480, freq="15min", tz="UTC")
    rows = []
    steps = np.arange(len(times))
    for home_number, household_id in enumerate(households):
        values = 400 + 35 * home_number + 80 * np.sin(steps * 2 * np.pi / 96)
        values += 12 * np.sin(steps * 2 * np.pi / 4)
        rows.extend({
            "timestamp_utc": timestamp,
            "household_id": household_id,
            "pv_category": "no_pv",
            "channel": "household",
            "active_power_w": float(value),
            "source_field": "P_TOT",
        } for timestamp, value in zip(times, values, strict=True))
    return pd.DataFrame(rows)


def test_household_group_folds_are_deterministic_and_partition_all_homes():
    homes = pd.DataFrame({
        "household_id": ["home_a", "home_b", "home_c", "home_d", "home_e", "home_f"],
        "pv_category": ["no_pv", "with_pv", "no_pv", "with_pv", "no_pv", "with_pv"],
    })
    first, strategy = _household_folds(homes, folds=3, random_state=17)
    second, _ = _household_folds(homes, folds=3, random_state=17)

    assert strategy == "StratifiedKFold by pv_category"
    assert len(first) == 3
    for (train_a, test_a), (train_b, test_b) in zip(first, second, strict=True):
        assert np.array_equal(train_a, train_b)
        assert np.array_equal(test_a, test_b)
        assert set(train_a).isdisjoint(test_a)
        assert set(train_a) | set(test_a) == set(range(len(homes)))
    heldout_positions = np.concatenate([test for _, test in first])
    assert sorted(heldout_positions.tolist()) == list(range(len(homes)))


def test_household_group_folds_use_deterministic_kfold_for_imbalanced_pv_categories():
    homes = pd.DataFrame({
        "household_id": [f"synthetic_home_{index:02d}" for index in range(37)],
        "pv_category": ["no_pv"] * 33 + ["with_pv"] * 4,
    })

    pairs, strategy = _household_folds(homes, folds=5, random_state=42)

    assert strategy == "KFold (PV stratification unavailable at requested fold count)"
    assert [len(test) for _, test in pairs] == [8, 8, 7, 7, 7]
    heldout_positions = np.concatenate([test for _, test in pairs])
    assert sorted(heldout_positions.tolist()) == list(range(len(homes)))


def test_heldout_benchmark_never_trains_on_heldout_households():
    panel = _panel()
    metrics, summary, fold_table, details = benchmark_household_heldout_panel(
        panel, test_fraction=0.2, folds=3, random_state=42, cutoff_utc="2019-10-18T00:00:00Z"
    )

    assert details["household_count"] == 3
    assert details["train_cutoff_utc"] == "2019-10-18T00:00:00+00:00"
    assert set(metrics["household_id"]) == {"home_a", "home_b", "home_c"}
    assert set(metrics["model"]) == {"persistence", "previous_24h", "pooled_lag_calendar"}
    assert metrics.groupby("household_id")["fold"].nunique().eq(1).all()
    assert metrics["mae_w"].notna().all()
    assert set(summary["households_scored"]) == {3}
    assert len(fold_table) == 3

    for fold in details["folds"]:
        assert set(fold["train_household_ids"]).isdisjoint(fold["heldout_household_ids"])
        assert set(fold["train_household_ids"]) | set(fold["heldout_household_ids"]) == set(details["households"])
        heldout_scored = set(metrics.loc[metrics["fold"] == fold["fold"], "household_id"])
        assert heldout_scored.issubset(set(fold["heldout_household_ids"]))
        assert set(fold["channel_training_households"]["household"]["ids"]).isdisjoint(heldout_scored)


def test_hour_encoding_sensitivity_keeps_identical_scored_household_rows():
    panel = _panel()
    primary = benchmark_household_heldout_panel(
        panel, folds=3, random_state=42, cutoff_utc="2019-10-18T00:00:00Z", hour_encoding="hour_only"
    )
    sensitivity = benchmark_household_heldout_panel(
        panel, folds=3, random_state=42, cutoff_utc="2019-10-18T00:00:00Z", hour_encoding="quarter_hour"
    )
    key_columns = [
        "fold", "channel", "household_id", "model", "train_cutoff_utc",
        "test_start_utc", "test_end_utc", "test_observations",
    ]

    pd.testing.assert_frame_equal(
        primary[0][key_columns].reset_index(drop=True),
        sensitivity[0][key_columns].reset_index(drop=True),
    )
    assert primary[3]["hour_encoding"] == "hour_only"
    assert sensitivity[3]["hour_encoding"] == "quarter_hour"
    assert "quarter-hour slots" in primary[3]["hour_feature_semantics"]
    assert "15-minute slot distinctions" in sensitivity[3]["hour_feature_semantics"]


def test_heldout_benchmark_rejects_unknown_hour_encoding():
    with pytest.raises(ValueError, match="hour_encoding must be one of"):
        benchmark_household_heldout_panel(_panel(), folds=3, hour_encoding="unknown")


def test_default_cutoff_is_fixed_and_future_rows_do_not_change_it():
    panel = _panel()
    future = panel.loc[panel["household_id"] == "home_c"].copy()
    future["timestamp_utc"] += pd.Timedelta(days=365)
    extended = pd.concat([panel, future], ignore_index=True)

    _, _, _, original_details = benchmark_household_heldout_panel(
        panel, test_fraction=0.2, folds=3, random_state=42
    )
    _, _, _, extended_details = benchmark_household_heldout_panel(
        extended, test_fraction=0.2, folds=3, random_state=42
    )
    assert original_details["train_cutoff_utc"] == extended_details["train_cutoff_utc"]
    assert original_details["train_cutoff_utc"] == "2019-10-20T00:00:00+00:00"


def test_default_cutoff_is_predeclared_utc_timestamp():
    panel = _panel()
    future_panel = panel.copy()
    future_panel["timestamp_utc"] += pd.Timedelta(days=365)
    _, _, _, details = benchmark_household_heldout_panel(
        pd.concat([panel, future_panel], ignore_index=True), test_fraction=0.2, folds=3, random_state=42,
    )
    assert details["cutoff_policy"].startswith("predeclared fixed UTC")
    assert details["train_cutoff_utc"] == "2019-10-20T00:00:00+00:00"


@pytest.mark.parametrize("fraction", [0.1, 0.5, 0.9])
def test_fixed_cutoff_benchmark_rejects_noncontract_test_fraction(fraction):
    with pytest.raises(ValueError, match=r"fixed UTC cutoff.*only at 0\.2"):
        benchmark_household_heldout_panel(
            _panel(), test_fraction=fraction, folds=3, random_state=42
        )


def test_public_git_revision_keeps_only_allowlisted_path_free_fields():
    sanitized = _benchmark._public_git_revision({
        "git_available": True,
        "git_commit": "a" * 40,
        "git_commit_tree": "b" * 40,
        "working_tree_dirty": True,
        "repository_root": "/home/alice/private/project",
        "untracked_files": ["/tmp/secret.csv"],
    })
    assert sanitized == {
        "git_available": True,
        "git_commit": "a" * 40,
        "git_commit_tree": "b" * 40,
        "working_tree_dirty": True,
    }
    with pytest.raises(TypeError, match="Git provenance must be a mapping"):
        _benchmark._public_git_revision(["/home/alice/private/project"])


def test_runner_rejects_raw_input_inside_package_before_reading_it():
    with pytest.raises(ValueError, match="WPuQ input file must be outside the shareable package"):
        run_household_benchmark(
            PACKAGE_ROOT / "data" / "wpuq" / "synthetic-not-a-dataset.hdf5",
            PACKAGE_ROOT.parent / "private-results",
        )


def test_runner_rejects_sensitive_output_inside_package_before_writing_it(tmp_path):
    with pytest.raises(ValueError, match="household-level run output must be outside the shareable package"):
        run_household_benchmark(
            tmp_path / "private-input.hdf5",
            PACKAGE_ROOT / "sensitive-results",
        )
    assert not (PACKAGE_ROOT / "sensitive-results").exists()


@pytest.mark.parametrize("source_changes", [False, True])
def test_runner_publishes_outputs_from_synthetic_guarded_hdf5(tmp_path, monkeypatch, source_changes):
    h5py = pytest.importorskip("h5py")
    input_path = tmp_path / "synthetic-wpuq.hdf5"
    timestamps = pd.date_range("2019-10-16", periods=480, freq="15min", tz="UTC")
    unix_seconds = np.asarray([int(timestamp.timestamp()) for timestamp in timestamps], dtype=np.int64)
    dtype = np.dtype([("index", "<i8"), ("P_TOT", "<f8")])
    with h5py.File(input_path, "w") as hdf:
        for home_index in range(4):
            category = "NO_PV" if home_index < 3 else "WITH_PV"
            household = hdf.require_group(f"{category}/SFH{home_index + 1}")
            step = np.arange(len(timestamps))
            for channel_index, channel in enumerate(("HOUSEHOLD", "HEATPUMP")):
                values = 350 + 25 * home_index + 40 * channel_index
                values = values + 60 * np.sin(step * 2 * np.pi / 96) + 8 * np.sin(step * 2 * np.pi / 4)
                records = np.empty(len(timestamps), dtype=dtype)
                records["index"] = unix_seconds
                records["P_TOT"] = values
                household.create_dataset(channel, data=records)
        hdf.require_group("MISC").create_dataset("metadata", data=np.asarray([b"synthetic"]))

    content = input_path.read_bytes()
    monkeypatch.setattr(_benchmark, "EXPECTED_BYTES", len(content))
    monkeypatch.setattr(_benchmark, "EXPECTED_MD5", hashlib.md5(content).hexdigest())
    monkeypatch.setattr(_benchmark, "EXPECTED_SHA256", hashlib.sha256(content).hexdigest())
    monkeypatch.setattr(_benchmark, "EXPECTED_SCORED_HOUSEHOLDS", {"household": 4, "heat_pump": 4})
    provenance_calls = 0

    def fake_source_provenance(*_):
        nonlocal provenance_calls
        provenance_calls += 1
        source_hash = "d" * 64 if source_changes and provenance_calls > 1 else "c" * 64
        return {
            "source_revision": {
                "git_available": True,
                "git_commit": "a" * 40,
                "git_commit_tree": "b" * 40,
                "working_tree_dirty": True,
                "working_tree_paths": ["/home/alice/private/untracked-secret.csv"],
            },
            "source_files_sha256": {
                "scripts/local_artifact_policy.py": "c" * 64,
                "scripts/validate_wpuq_structure.py": "c" * 64,
                "src/wpuq_dataset.py": source_hash,
            },
            "source_bundle_sha256": "e" * 64,
        }

    monkeypatch.setattr(_benchmark, "source_provenance", fake_source_provenance)

    manifest_path = tmp_path / "synthetic-dataset-manifest.json"
    manifest_path.write_text(json.dumps({
        "selected_file": {
            "observed_household_count": 4,
            "observed_household_channel_tables": 4,
            "observed_heat_pump_channel_tables": 4,
            "observed_misc_data_table_count": 1,
        }
    }), encoding="utf-8")
    validate_structure = _benchmark.validate_wpuq_hdf5_structure
    monkeypatch.setattr(
        _benchmark,
        "validate_wpuq_hdf5_structure",
        lambda hdf: validate_structure(hdf, manifest_path=manifest_path),
    )

    output_dir = tmp_path / "published-run"
    if source_changes:
        with pytest.raises(RuntimeError, match="source files changed during the run"):
            run_household_benchmark(
                input_path,
                output_dir,
                folds=2,
                random_state=23,
                cutoff_utc="2019-10-18T00:00:00Z",
            )
        assert provenance_calls == 2
        assert not output_dir.exists()
        return

    result = run_household_benchmark(
        input_path,
        output_dir,
        folds=2,
        random_state=23,
        cutoff_utc="2019-10-18T00:00:00Z",
    )

    assert result["manifest"]["input_structure_gate"]["result"]["status"] == "passed"
    assert result["manifest"]["split"]["household_count"] == 4
    assert result["summary"]["households_scored"].eq(4).all()
    manifest_text = result["paths"]["manifest"].read_text(encoding="utf-8")
    assert str(tmp_path) not in manifest_text
    assert "/home/alice/private/untracked-secret.csv" not in manifest_text
    assert result["manifest"]["source_file"] == "WPuQ 2019 official 15-minute HDF5 release"
    assert result["manifest"]["source_revision"] == {
        "git_available": True,
        "git_commit": "a" * 40,
        "git_commit_tree": "b" * 40,
        "working_tree_dirty": True,
    }
    assert all(Path(filename).name == filename for filename in result["manifest"]["outputs"].values())
    assert all(str(output_dir) not in filename for filename in result["manifest"]["outputs"].values())
    assert {path.name for path in output_dir.iterdir()} == {
        "wpuq_2019_household_heldout_quality.csv",
        "wpuq_2019_household_heldout_metrics.csv",
        "wpuq_2019_household_heldout_summary.csv",
        "wpuq_2019_household_heldout_folds.csv",
        "wpuq_2019_household_heldout_manifest.json",
    }
    assert result["paths"]["summary"].is_file()
    assert result["paths"]["manifest"].is_file()
    assert provenance_calls == 2
