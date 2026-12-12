import copy
import hashlib
import json
import stat

import pandas as pd
import pytest

import scripts.compare_wpuq_hour_encodings as comparator
from scripts.compare_wpuq_hour_encodings import (
    CHANNELS,
    EXPECTED_BASELINES,
    EXPECTED_BYTES,
    EXPECTED_CUTOFF,
    EXPECTED_EVALUATION,
    EXPECTED_MD5,
    EXPECTED_MODEL_SPEC,
    EXPECTED_RUN_SOURCE_FILES,
    EXPECTED_SHA256,
    FOLD_COUNTS,
    METRICS_COLUMNS,
    MODEL_NAME,
    OUTPUT_FILES,
    _declared_output_hashes,
    _read_csv,
    _validate_manifest_protocol,
    _validate_run_tables,
    _validate_scored_timestamp_metadata,
    _write_outputs,
    compare_metric_tables,
)


def _paired_metrics():
    rows_hour = []
    rows_quarter = []
    for channel_number, channel in enumerate(CHANNELS):
        home_number = 0
        for fold, count in enumerate(FOLD_COUNTS, start=1):
            for within_fold in range(count):
                household_id = f"synthetic_home_{fold}_{within_fold}"
                hour_mae = 100.0 + channel_number * 500 + home_number
                quarter_mae = hour_mae - 0.1 if channel == "household" else hour_mae + 0.2
                for model in ("persistence", "previous_24h", MODEL_NAME):
                    common = {
                        "fold": fold,
                        "channel": channel,
                        "household_id": household_id,
                        "pv_category": "no_pv",
                        "model": model,
                        "train_cutoff_utc": "2019-10-20T00:00:00+00:00",
                        "test_start_utc": "2019-10-20T00:15:00+00:00",
                        "test_end_utc": "2019-10-21T00:00:00+00:00",
                        "test_observations": 96,
                        "training_households_in_channel": 29,
                        "training_rows_in_channel": 1234 + fold,
                        "rmse_w": 150.0 + home_number,
                        "bias_w": 0.0,
                    }
                    hour_row = {**common, "mae_w": hour_mae if model == MODEL_NAME else hour_mae + 5}
                    quarter_row = {**common, "mae_w": quarter_mae if model == MODEL_NAME else hour_mae + 5}
                    rows_hour.append(hour_row)
                    rows_quarter.append(quarter_row)
                home_number += 1
    return (
        pd.DataFrame.from_records(rows_hour, columns=METRICS_COLUMNS),
        pd.DataFrame.from_records(rows_quarter, columns=METRICS_COLUMNS),
    )


def test_compare_modes_uses_paired_households_and_returns_aggregate_only_results():
    hour, quarter = _paired_metrics()

    result = compare_metric_tables(hour, quarter, n_boot=500, seed=17)

    assert list(result["channel"]) == ["household", "heat_pump"]
    assert result.loc[result["channel"] == "household", "paired_difference_hour_only_minus_quarter_hour_w"].iloc[0] == pytest.approx(0.1)
    assert result.loc[result["channel"] == "heat_pump", "paired_difference_hour_only_minus_quarter_hour_w"].iloc[0] == pytest.approx(-0.2)
    assert "household_id" not in result.columns
    assert not any("timestamp" in column for column in result.columns)
    assert result["n_households"].tolist() == [34, 34]


def test_compare_modes_is_deterministic_for_fixed_seed():
    hour, quarter = _paired_metrics()

    first = compare_metric_tables(hour, quarter, n_boot=500, seed=19)
    second = compare_metric_tables(hour, quarter, n_boot=500, seed=19)

    pd.testing.assert_frame_equal(first, second, check_exact=True)


def test_compare_modes_rejects_mismatched_test_timestamps():
    hour, quarter = _paired_metrics()
    quarter.loc[0, "test_start_utc"] = "2019-10-20T00:30:00+00:00"

    with pytest.raises(ValueError, match="metadata is not exactly paired"):
        compare_metric_tables(hour, quarter, n_boot=100, seed=19)


def test_compare_modes_rejects_noncanonical_household_ids():
    hour, quarter = _paired_metrics()
    hour["household_id"] = hour["household_id"].astype(object)
    hour.loc[0, "household_id"] = 1

    with pytest.raises(ValueError, match="canonical strings"):
        compare_metric_tables(hour, quarter, n_boot=100, seed=19)


def test_compare_modes_rejects_fractional_fold_counts():
    hour, quarter = _paired_metrics()
    hour["test_observations"] = hour["test_observations"].astype(float)
    hour.loc[0, "test_observations"] = 95.5

    with pytest.raises(ValueError, match="fractional fold or count fields"):
        compare_metric_tables(hour, quarter, n_boot=100, seed=19)


def test_compare_modes_rejects_different_model_home_masks():
    hour, quarter = _paired_metrics()
    selected = (
        (hour["channel"] == "household")
        & (hour["model"] == "persistence")
        & (hour["household_id"] == "synthetic_home_1_0")
    )
    hour.loc[selected, "household_id"] = "changed_home"

    with pytest.raises(ValueError, match="model score masks differ"):
        compare_metric_tables(hour, quarter, n_boot=100, seed=19)


@pytest.mark.parametrize("bad_value", [float("inf"), -1.0])
def test_compare_modes_rejects_nonfinite_or_negative_scores(bad_value):
    hour, quarter = _paired_metrics()
    hour.loc[0, "mae_w"] = bad_value

    with pytest.raises(ValueError, match="non-finite|negative MAE"):
        compare_metric_tables(hour, quarter, n_boot=100, seed=19)


def test_output_writer_publishes_only_private_aggregate_artifacts(tmp_path):
    hour, quarter = _paired_metrics()
    results = compare_metric_tables(hour, quarter, n_boot=500, seed=19)
    output_dir = tmp_path / "aggregate-sensitivity"
    validation = {
        "status": "passed",
        "household_ids_written": False,
        "per_household_scores_written": False,
        "prediction_rows_written": False,
    }
    provenance = {"input_filenames": ["hour.csv", "quarter.csv"]}

    _write_outputs(
        results,
        validation,
        provenance,
        output_dir=output_dir,
        n_boot=500,
        seed=19,
    )

    assert {path.name for path in output_dir.iterdir()} == {
        "wpuq_hour_encoding_sensitivity.csv",
        "validation.json",
        "run_manifest.json",
    }
    assert stat.S_IMODE(output_dir.stat().st_mode) == 0o700
    assert all(stat.S_IMODE(path.stat().st_mode) == 0o600 for path in output_dir.iterdir())
    csv_text = (output_dir / "wpuq_hour_encoding_sensitivity.csv").read_text(encoding="utf-8")
    validation_text = (output_dir / "validation.json").read_text(encoding="utf-8")
    manifest_text = (output_dir / "run_manifest.json").read_text(encoding="utf-8")
    assert len(csv_text.splitlines()) == 3
    assert "synthetic_home" not in csv_text + validation_text + manifest_text
    assert "household_id" not in csv_text
    assert json.loads(validation_text)["status"] == "passed"
    assert json.loads(validation_text)["household_ids_written"] is False
    assert json.loads(manifest_text)["output_scope"].startswith("aggregate only")


def _valid_protocol_manifest(mode):
    households = [f"home_{index:02d}" for index in range(37)]
    heldout_counts = (8, 8, 7, 7, 7)
    folds = []
    cursor = 0
    for fold, heldout_count in enumerate(heldout_counts, start=1):
        heldout = households[cursor:cursor + heldout_count]
        cursor += heldout_count
        heldout_set = set(heldout)
        train = [household for household in households if household not in heldout_set]
        folds.append({
            "fold": fold,
            "train_household_ids": train,
            "heldout_household_ids": heldout,
            "channel_training_households": {
                channel: {
                    "count": len(train),
                    "ids": train.copy(),
                    "rows_before_cutoff": 10_000 + fold,
                }
                for channel in CHANNELS
            },
            "channel_scored_households": {
                channel: FOLD_COUNTS[fold - 1] for channel in CHANNELS
            },
        })
    encoding = "hour_only" if mode == "hour_only" else "quarter_hour"
    semantics = (
        "integer local hour; all quarter-hour slots within an hour share calendar features"
        if encoding == "hour_only"
        else "fractional local hour (hour + minute/60), preserving 15-minute slot distinctions"
    )
    return {
        "benchmark": "WPuQ 2019 household-grouped holdout with chronological future test block",
        "source_file": "WPuQ 2019 official 15-minute HDF5 release",
        "source_doi": "10.5281/zenodo.5642902",
        "source_license": "CC BY 4.0",
        "source_file_integrity": {
            "bytes": EXPECTED_BYTES, "md5": EXPECTED_MD5, "sha256": EXPECTED_SHA256,
        },
        "target_unit": "W average active power per 15-minute interval",
        "lag_semantics": {
            "daily_lag_periods": 96, "cadence_minutes": 15, "elapsed_minutes": 1440,
            "feature": "lag_96_w", "timestamp_basis": "UTC regular grid; 96 rows equal 24 elapsed hours",
        },
        "pv_policy": "Use author-defined P_TOT for household loads; keep heat-pump channel separate.",
        "missing_data_policy": "No interpolation or upsampling; rows with unavailable target/features are excluded from fitting/scoring.",
        "model": copy.deepcopy(EXPECTED_MODEL_SPEC),
        "baselines": copy.deepcopy(EXPECTED_BASELINES),
        "evaluation": copy.deepcopy(EXPECTED_EVALUATION),
        "split": {
            "household_count": 37,
            "households": households,
            "channels": list(CHANNELS),
            "fold_strategy": "KFold (PV stratification unavailable at requested fold count)",
            "fold_count": 5,
            "random_state": 42,
            "test_fraction": 0.2,
            "hour_encoding": encoding,
            "hour_feature_semantics": semantics,
            "cutoff_policy": "predeclared fixed UTC timestamp, independent of household timestamp extents",
            "train_cutoff_utc": EXPECTED_CUTOFF,
            "test_start_utc": EXPECTED_CUTOFF,
            "folds": folds,
        },
        "software_versions": {
            "python": "3.12.3", "numpy": "2.4.6", "pandas": "3.0.6",
            "scikit_learn": "1.9.1", "h5py": "3.16.0",
        },
        "source_revision": {
            "git_available": False, "git_commit": None,
            "git_commit_tree": None, "working_tree_dirty": None,
        },
        "code_sha256": {name: "a" * 64 for name in EXPECTED_RUN_SOURCE_FILES},
        "source_bundle_sha256": "b" * 64,
        "input_structure_gate": {
            "script": "scripts/validate_wpuq_structure.py", "script_sha256": "c" * 64,
            "result": {
                "status": "passed", "household_count": 37,
                "households_by_category": {"NO_PV": 33, "WITH_PV": 4},
                "channel_table_counts": {"HOUSEHOLD": 37, "HEATPUMP": 37},
                "excluded_misc_data_table_count": 4, "manifest_counts_matched": True,
            },
        },
        "local_artifact_path_policy": {
            "script": "scripts/local_artifact_policy.py", "script_sha256": "d" * 64,
        },
        "panel_rows": 2_592_960,
        "valid_source_rows": 2_427_070,
        "missing_or_nan_source_rows": 165_890,
        "off_15min_grid_timestamps": 0,
    }


def _synthetic_run_tables():
    metrics, _ = _paired_metrics()
    metrics = metrics.copy()
    scored_by_fold = {
        fold: metrics.loc[metrics["fold"] == fold, "household_id"].drop_duplicates().tolist()
        for fold in range(1, 6)
    }
    unscored = ["synthetic_unscored_a", "synthetic_unscored_b", "synthetic_unscored_c"]
    heldout_by_fold = {fold: ids.copy() for fold, ids in scored_by_fold.items()}
    heldout_by_fold[4].append(unscored[0])
    heldout_by_fold[5].extend(unscored[1:])
    households = sorted(set(metrics["household_id"]) | set(unscored))
    pv_households = {unscored[0], unscored[1], unscored[2], scored_by_fold[1][0]}
    category_by_household = {
        household_id: "with_pv" if household_id in pv_households else "no_pv"
        for household_id in households
    }
    metrics["pv_category"] = metrics["household_id"].map(category_by_household)
    training_households_by_fold = {
        fold: 37 - len(heldout_by_fold[fold]) for fold in range(1, 6)
    }
    training_rows_by_fold = {fold: 20_000 + fold for fold in range(1, 6)}
    metrics["training_households_in_channel"] = metrics["fold"].map(training_households_by_fold)
    metrics["training_rows_in_channel"] = metrics["fold"].map(training_rows_by_fold)

    quality_rows = []
    for household_id in households:
        for channel in CHANNELS:
            quality_rows.append({
                "household_id": household_id,
                "channel": channel,
                "pv_category": category_by_household[household_id],
                "source_rows": 100,
                "valid_source_rows": 100,
                "grid_slots_between_first_and_last": 100,
                "missing_15min_slots": 0,
                "coverage_pct": 100.0,
                "start_utc": "2019-01-01T00:00:00+00:00",
                "end_utc": "2019-01-02T00:00:00+00:00",
                "median_observed_gap_seconds": 900.0,
                "max_observed_gap_seconds": 900.0,
                "off_15min_grid_timestamps": 0,
            })
    quality = pd.DataFrame.from_records(quality_rows)

    fold_rows = []
    manifest_folds = []
    for fold in range(1, 6):
        heldout = heldout_by_fold[fold]
        train = [household_id for household_id in households if household_id not in set(heldout)]
        manifest_folds.append({
            "fold": fold,
            "train_household_ids": train,
            "heldout_household_ids": heldout,
            "channel_training_households": {
                channel: {
                    "count": len(train),
                    "ids": train.copy(),
                    "rows_before_cutoff": training_rows_by_fold[fold],
                }
                for channel in CHANNELS
            },
            "channel_scored_households": {
                channel: FOLD_COUNTS[fold - 1] for channel in CHANNELS
            },
        })
        for channel in CHANNELS:
            fold_rows.append({
                "fold": fold,
                "channel": channel,
                "training_households": len(train),
                "heldout_households": len(heldout),
                "scored_heldout_households": FOLD_COUNTS[fold - 1],
                "training_rows": training_rows_by_fold[fold],
                "train_cutoff_utc": EXPECTED_CUTOFF,
            })
    folds = pd.DataFrame.from_records(fold_rows)
    manifest = _valid_protocol_manifest("hour_only")
    manifest["split"]["households"] = households
    manifest["split"]["folds"] = manifest_folds

    summary_rows = []
    for channel in CHANNELS:
        for model in {"persistence", "previous_24h", MODEL_NAME}:
            group = metrics.loc[(metrics["channel"] == channel) & (metrics["model"] == model)]
            summary_rows.append({
                "channel": channel,
                "model": model,
                "households_scored": group["household_id"].nunique(),
                "macro_mean_household_mae_w": group["mae_w"].mean(),
            })
    return {
        "metrics": metrics,
        "quality": quality,
        "folds": folds,
        "summary": pd.DataFrame.from_records(summary_rows),
        "manifest": manifest,
    }


@pytest.mark.parametrize("mode", ["hour_only", "quarter_hour"])
def test_manifest_protocol_accepts_only_the_complete_expected_model_and_split(mode):
    _validate_manifest_protocol(_valid_protocol_manifest(mode), mode=mode)


@pytest.mark.parametrize(
    ("mutation", "message"),
    [
        (lambda manifest: manifest["model"].update(random_state=9), "model specification"),
        (lambda manifest: manifest["baselines"].update(persistence="future leakage"), "baseline definitions"),
        (lambda manifest: manifest["evaluation"].update(prediction_protocol="multi-step"), "evaluation protocol"),
        (lambda manifest: manifest["split"].update(train_cutoff_utc="2019-10-21T00:00:00+00:00"), "cutoff"),
    ],
)
def test_manifest_protocol_rejects_model_baseline_evaluation_and_cutoff_mismatch(mutation, message):
    manifest = _valid_protocol_manifest("hour_only")
    mutation(manifest)

    with pytest.raises(ValueError, match=message):
        _validate_manifest_protocol(manifest, mode="hour_only")


def test_run_table_validation_reconciles_pv_categories_folds_and_summary():
    _validate_run_tables(_synthetic_run_tables(), label="synthetic")


def test_run_table_validation_rejects_pv_category_disagreement():
    run = _synthetic_run_tables()
    mask = (run["quality"]["channel"] == "heat_pump") & (
        run["quality"]["household_id"] == "synthetic_home_1_1"
    )
    run["quality"].loc[mask, "pv_category"] = "with_pv"

    with pytest.raises(ValueError, match="quality table PV categories|PV categories disagree|metric PV category"):
        _validate_run_tables(run, label="synthetic")


def test_run_table_validation_rejects_fold_training_row_disagreement():
    run = _synthetic_run_tables()
    run["folds"].loc[(run["folds"]["fold"] == 3) & (
        run["folds"]["channel"] == "household"
    ), "training_rows"] += 1

    with pytest.raises(ValueError, match="training metadata disagrees"):
        _validate_run_tables(run, label="synthetic")


def test_manifest_requires_every_named_output_and_a_valid_hash():
    manifest = {
        "outputs": OUTPUT_FILES.copy(),
        "output_sha256": {key: "a" * 64 for key in OUTPUT_FILES},
    }
    assert _declared_output_hashes(manifest, label="synthetic") == manifest["output_sha256"]
    manifest["output_sha256"].pop("summary_csv")

    with pytest.raises(ValueError, match="incomplete or malformed"):
        _declared_output_hashes(manifest, label="synthetic")


def test_csv_reader_rejects_modified_bytes_against_declared_sha256(tmp_path):
    path = tmp_path / "summary.csv"
    path.write_text("value\n1\n", encoding="utf-8")
    correct_hash = hashlib.sha256(path.read_bytes()).hexdigest()
    path.write_text("value\n2\n", encoding="utf-8")

    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        _read_csv(
            path, label="synthetic output", expected_columns=("value",),
            expected_sha256=correct_hash,
        )


@pytest.mark.parametrize(
    ("column", "bad_value", "message"),
    [
        ("train_cutoff_utc", "2019-10-21T00:00:00+00:00", "cutoff"),
        ("test_start_utc", "2019-10-20T00:30:00+00:00", "test start"),
        ("test_end_utc", "2019-12-31T23:30:00+00:00", "test end"),
    ],
)
def test_scored_timestamp_validation_rejects_wrong_cutoff_start_or_end(column, bad_value, message):
    hour, _ = _paired_metrics()
    scored = hour.loc[hour["model"] == MODEL_NAME].copy()
    expected = {
        (row.household_id, row.channel): (
            row.test_start_utc, row.test_end_utc, int(row.test_observations)
        )
        for row in scored.itertuples(index=False)
    }
    scored.loc[scored.index[0], column] = bad_value

    with pytest.raises(ValueError, match=message):
        _validate_scored_timestamp_metadata(scored, expected)


def test_bootstrap_nonconstant_hand_checkable_within_fold_distribution():
    hour, quarter = _paired_metrics()
    household_model = (
        (hour["channel"] == "household")
        & (hour["fold"] == 1)
        & (hour["model"] == MODEL_NAME)
    )
    target_ids = hour.loc[household_model, "household_id"].iloc[:4]
    all_household_model = (
        (hour["channel"] == "household")
        & (hour["model"] == MODEL_NAME)
    )
    for household_id in hour.loc[all_household_model, "household_id"]:
        hour_score = hour.loc[
            (hour["channel"] == "household")
            & (hour["household_id"] == household_id)
            & (hour["model"] == MODEL_NAME), "mae_w"
        ].iloc[0]
        qmask = (
            (quarter["channel"] == "household")
            & (quarter["household_id"] == household_id)
            & (quarter["model"] == MODEL_NAME)
        )
        quarter.loc[qmask, "mae_w"] = hour_score - (1.0 if household_id in set(target_ids) else 0.0)

    result = compare_metric_tables(hour, quarter, n_boot=50_000, seed=20261209)
    household = result.loc[result["channel"] == "household"].iloc[0]

    # Only fold 1 varies: four of eight homes have difference 1 and four have 0.
    # Its bootstrap count is Binomial(8, 1/2); all other fold contributions are zero.
    assert household["paired_difference_hour_only_minus_quarter_hour_w"] == pytest.approx(4 / 34)
    assert household["quarter_hour_household_wins"] == 4
    assert household["ties"] == 30
    assert household["unadjusted_95pct_ci_low_w"] == pytest.approx(1 / 34)
    assert household["unadjusted_95pct_ci_high_w"] == pytest.approx(7 / 34)
    assert household["bonferroni_simultaneous_95pct_fwer_ci_low_w"] == pytest.approx(1 / 34)
    assert household["bonferroni_simultaneous_95pct_fwer_ci_high_w"] == pytest.approx(7 / 34)


def test_production_run_rejects_test_only_bootstrap_resample_count(tmp_path):
    with pytest.raises(ValueError, match="exactly 50,000"):
        comparator.run(
            tmp_path / "hour", tmp_path / "quarter", tmp_path / "data.h5",
            tmp_path / "aggregate", n_boot=500, seed=20261209,
        )


def test_cli_does_not_echo_private_output_path(monkeypatch, capsys, tmp_path):
    private_path = tmp_path / "do-not-print-this-path"
    validation = {"timestamp_mask": {"scored_household_channel_groups": 68}}
    monkeypatch.setattr(
        comparator, "run",
        lambda *args, **kwargs: (pd.DataFrame({"aggregate": [1]}), validation, {}),
    )
    monkeypatch.setattr(comparator.sys, "argv", [
        "compare_wpuq_hour_encodings.py",
        "--hour-only-dir", str(tmp_path / "hour"),
        "--quarter-hour-dir", str(tmp_path / "quarter"),
        "--input", str(tmp_path / "data.h5"),
        "--output-dir", str(private_path),
    ])

    comparator.main()

    assert str(private_path) not in capsys.readouterr().out
