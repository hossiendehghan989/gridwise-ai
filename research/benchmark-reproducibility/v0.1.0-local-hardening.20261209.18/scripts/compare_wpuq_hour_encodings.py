#!/usr/bin/env python3
"""Compare the WPuQ hour-resolution sensitivity without publishing household rows.

The tool consumes two private five-fold benchmark runs, checks their complete
protocol and test-time alignment, verifies the official WPuQ timestamp masks,
then writes aggregate-only paired household-bootstrap outputs outside the
shareable package.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import re
import sys
from importlib.metadata import version
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from download_wpuq import EXPECTED_BYTES, EXPECTED_MD5, EXPECTED_SHA256
from scripts.local_artifact_policy import (
    ensure_regular_output_paths,
    open_private_output,
    require_outside_package,
    snapshot_regular_input,
    staged_output_directory,
)
from scripts.validate_wpuq_structure import (
    open_wpuq_hdf5_handle,
    validate_wpuq_hdf5_structure,
)
from scripts.wpuq_household_heldout import (
    DEFAULT_CUTOFF_UTC,
    FEATURE_COLUMNS,
    MODEL_NAME,
    _features_for_group,
    _validate_panel,
    _verify_source_file,
)
from src.strict_json import strict_json_loads
from src.wpuq_dataset import load_wpuq_panel

CHANNELS = ("household", "heat_pump")
BASELINES = ("persistence", "previous_24h")
EXPECTED_MODELS = {MODEL_NAME, *BASELINES}
FOLD_COUNTS = (8, 8, 7, 6, 5)
N_HOUSEHOLDS = sum(FOLD_COUNTS)
FAMILY_SIZE = len(CHANNELS)
FAMILYWISE_ALPHA = 0.05
MAX_RUN_INPUT_BYTES = 1 << 20
METRICS_COLUMNS = (
    "fold", "channel", "household_id", "pv_category", "model", "train_cutoff_utc",
    "test_start_utc", "test_end_utc", "test_observations",
    "training_households_in_channel", "training_rows_in_channel", "mae_w", "rmse_w", "bias_w",
)
FOLDS_COLUMNS = (
    "fold", "channel", "training_households", "heldout_households",
    "scored_heldout_households", "training_rows", "train_cutoff_utc",
)
METADATA_COLUMNS = (
    "fold", "channel", "household_id", "pv_category", "model", "train_cutoff_utc",
    "test_start_utc", "test_end_utc", "test_observations",
    "training_households_in_channel", "training_rows_in_channel",
)
SUMMARY_COLUMNS = (
    "channel", "n_households", "hour_only_macro_mean_mae_w", "quarter_hour_macro_mean_mae_w",
    "paired_difference_hour_only_minus_quarter_hour_w", "unadjusted_95pct_ci_low_w",
    "unadjusted_95pct_ci_high_w", "bonferroni_simultaneous_95pct_fwer_ci_low_w",
    "bonferroni_simultaneous_95pct_fwer_ci_high_w", "quarter_hour_household_wins",
    "ties", "quarter_hour_household_losses", "bootstrap_resamples", "seed", "family_size",
    "resampling_unit", "uncertainty_scope",
)
OUTPUT_FILES = {
    "quality_csv": "wpuq_2019_household_heldout_quality.csv",
    "per_household_metrics_csv": "wpuq_2019_household_heldout_metrics.csv",
    "summary_csv": "wpuq_2019_household_heldout_summary.csv",
    "folds_csv": "wpuq_2019_household_heldout_folds.csv",
}
RUN_SUMMARY_COLUMNS = (
    "channel", "model", "households_scored", "macro_mean_household_mae_w",
    "macro_median_household_mae_w", "macro_mean_household_rmse_w",
    "macro_median_household_rmse_w", "households_better_than_persistence",
    "households_better_than_previous_24h", "mae_improvement_vs_persistence_pct",
)
EXPECTED_CUTOFF = DEFAULT_CUTOFF_UTC.isoformat()
EXPECTED_MODEL_SPEC = {
    "name": "HistGradientBoostingRegressor",
    "features": list(FEATURE_COLUMNS),
    "max_iter": 100,
    "learning_rate": 0.08,
    "max_leaf_nodes": 15,
    "l2_regularization": 1.0,
    "random_state": 42,
    "early_stopping": False,
    "fit_scope": "For each fold/channel, train only on non-held-out homes and timestamps before the shared cutoff.",
}
EXPECTED_BASELINES = {
    "persistence": "previous 15-minute observation (lag_1_w)",
    "previous_24h": "same 15-minute interval on the previous day (96 rows; 1440 elapsed minutes)",
}
EXPECTED_EVALUATION = {
    "prediction_protocol": (
        "Rolling one-step-ahead; held-out household lag features use observed history, "
        "including earlier test-block observations."
    ),
    "metric_aggregation": "Compute MAE/RMSE per held-out household, then macro-average equally across scored households.",
    "not_claimed": "This is not a zero-history household cold start, multi-year robustness study, or industrial-readiness validation.",
    "scored_households_by_channel": {"heat_pump": N_HOUSEHOLDS, "household": N_HOUSEHOLDS},
}
EXPECTED_RUN_SOURCE_FILES = {
    "WPuQ_DATASET_MANIFEST.json",
    "download_wpuq.py",
    "requirements-wpuq.txt",
    "requirements.lock",
    "scripts/wpuq_household_heldout.py",
    "src/provenance.py",
    "src/wpuq_dataset.py",
    "src/wpuq_io.py",
}


def _check(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def _read_csv(
    path: Path,
    *,
    label: str,
    expected_columns: tuple[str, ...],
    expected_sha256: str,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    resolved = require_outside_package(ROOT, path, label=label)
    with snapshot_regular_input(
        resolved, label=label, package_root=ROOT, max_bytes=MAX_RUN_INPUT_BYTES,
        expected_sha256=expected_sha256,
    ) as snapshot:
        frame = pd.read_csv(snapshot)
        provenance = {"filename": resolved.name, "bytes": snapshot.size, "sha256": snapshot.sha256}
    _check(tuple(frame.columns) == expected_columns, f"{label} schema differs from the approved schema")
    return frame, provenance


def _read_manifest(path: Path, *, label: str) -> tuple[dict[str, Any], dict[str, Any]]:
    resolved = require_outside_package(ROOT, path, label=label)
    with snapshot_regular_input(
        resolved, label=label, package_root=ROOT, max_bytes=MAX_RUN_INPUT_BYTES
    ) as snapshot:
        raw = snapshot.read()
        provenance = {"filename": resolved.name, "bytes": snapshot.size, "sha256": snapshot.sha256}
    try:
        manifest = strict_json_loads(raw.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"{label} is not strict UTF-8 JSON") from exc
    _check(isinstance(manifest, dict), f"{label} must contain a JSON object")
    return manifest, provenance


def _validate_manifest_protocol(manifest: dict[str, Any], *, mode: str) -> None:
    _check(manifest.get("benchmark") == "WPuQ 2019 household-grouped holdout with chronological future test block",
           f"{mode} manifest identifies a different benchmark")
    _check(manifest.get("source_file") == "WPuQ 2019 official 15-minute HDF5 release"
           and manifest.get("source_doi") == "10.5281/zenodo.5642902"
           and manifest.get("source_license") == "CC BY 4.0",
           f"{mode} manifest source identity differs")
    _check(manifest.get("source_file_integrity") == {
        "bytes": EXPECTED_BYTES, "md5": EXPECTED_MD5, "sha256": EXPECTED_SHA256,
    }, f"{mode} manifest does not pin the official WPuQ input")
    _check(manifest.get("target_unit") == "W average active power per 15-minute interval"
           and manifest.get("lag_semantics") == {
               "daily_lag_periods": 96, "cadence_minutes": 15, "elapsed_minutes": 1440,
               "feature": "lag_96_w", "timestamp_basis": "UTC regular grid; 96 rows equal 24 elapsed hours",
           }, f"{mode} manifest target or lag semantics differ")
    _check(manifest.get("pv_policy") == "Use author-defined P_TOT for household loads; keep heat-pump channel separate."
           and manifest.get("missing_data_policy") == (
               "No interpolation or upsampling; rows with unavailable target/features are excluded from fitting/scoring."
           ), f"{mode} manifest target or missing-data policy differs")
    _check(manifest.get("model") == EXPECTED_MODEL_SPEC,
           f"{mode} manifest model specification differs")
    _check(manifest.get("baselines") == EXPECTED_BASELINES,
           f"{mode} manifest baseline definitions differ")
    _check(manifest.get("evaluation") == EXPECTED_EVALUATION,
           f"{mode} manifest evaluation protocol differs")

    split = manifest.get("split")
    _check(isinstance(split, dict), f"{mode} manifest split protocol is missing")
    encoding = "hour_only" if mode == "hour_only" else "quarter_hour"
    semantics = (
        "integer local hour; all quarter-hour slots within an hour share calendar features"
        if encoding == "hour_only"
        else "fractional local hour (hour + minute/60), preserving 15-minute slot distinctions"
    )
    _check(split.get("hour_encoding") == encoding
           and split.get("hour_feature_semantics") == semantics,
           f"{mode} manifest hour-feature encoding differs")
    _check(split.get("household_count") == 37
           and set(split.get("channels", [])) == set(CHANNELS)
           and split.get("fold_strategy") == "KFold (PV stratification unavailable at requested fold count)"
           and split.get("fold_count") == 5
           and split.get("random_state") == 42
           and split.get("test_fraction") == 0.2
           and split.get("cutoff_policy") == "predeclared fixed UTC timestamp, independent of household timestamp extents"
           and split.get("train_cutoff_utc") == EXPECTED_CUTOFF
           and split.get("test_start_utc") == EXPECTED_CUTOFF,
           f"{mode} manifest split, cutoff, or fold settings differ")

    households, folds = split.get("households"), split.get("folds")
    _check(isinstance(households, list) and len(households) == 37
           and all(isinstance(value, str) and value for value in households)
           and len(set(households)) == 37,
           f"{mode} manifest household roster is malformed")
    _check(isinstance(folds, list) and len(folds) == 5,
           f"{mode} manifest fold roster is malformed")
    for number, fold_info in enumerate(folds, start=1):
        _check(isinstance(fold_info, dict) and fold_info.get("fold") == number,
               f"{mode} manifest fold labels differ")
        train_ids = fold_info.get("train_household_ids")
        heldout_ids = fold_info.get("heldout_household_ids")
        _check(isinstance(train_ids, list) and isinstance(heldout_ids, list)
               and len(train_ids) + len(heldout_ids) == 37
               and set(train_ids).isdisjoint(heldout_ids)
               and set(train_ids) | set(heldout_ids) == set(households),
               f"{mode} manifest fold does not partition the household roster")
        _check(len(heldout_ids) in {7, 8},
               f"{mode} manifest held-out household count differs")
        channel_training = fold_info.get("channel_training_households")
        channel_scored = fold_info.get("channel_scored_households")
        _check(isinstance(channel_training, dict) and isinstance(channel_scored, dict),
               f"{mode} manifest channel fold details are missing")
        for channel in CHANNELS:
            details = channel_training.get(channel)
            _check(isinstance(details, dict)
                   and details.get("ids") == train_ids
                   and details.get("count") == len(train_ids)
                   and isinstance(details.get("rows_before_cutoff"), int)
                   and details["rows_before_cutoff"] > 0
                   and channel_scored.get(channel) == FOLD_COUNTS[number - 1],
                   f"{mode} manifest channel fold details differ")
    heldout_rosters = [set(fold_info["heldout_household_ids"]) for fold_info in folds]
    _check(set.union(*heldout_rosters) == set(households)
           and sum(len(roster) for roster in heldout_rosters) == len(households),
           f"{mode} manifest held-out folds do not cover every household exactly once")

    software = manifest.get("software_versions")
    _check(isinstance(software, dict)
           and set(software) == {"python", "numpy", "pandas", "scikit_learn", "h5py"}
           and all(isinstance(value, str) and value for value in software.values()),
           f"{mode} manifest software provenance is incomplete")
    code_hashes = manifest.get("code_sha256")
    _check(isinstance(code_hashes, dict) and set(code_hashes) == EXPECTED_RUN_SOURCE_FILES
           and all(isinstance(name, str) and isinstance(digest, str)
                   and re.fullmatch(r"[0-9a-f]{64}", digest)
                   for name, digest in code_hashes.items())
           and isinstance(manifest.get("source_bundle_sha256"), str)
           and re.fullmatch(r"[0-9a-f]{64}", manifest["source_bundle_sha256"]),
           f"{mode} manifest source-code provenance is malformed")
    revision = manifest.get("source_revision")
    _check(isinstance(revision, dict)
           and set(revision) == {"git_available", "git_commit", "git_commit_tree", "working_tree_dirty"}
           and isinstance(revision.get("git_available"), bool),
           f"{mode} manifest source revision is incomplete")
    if revision["git_available"]:
        _check(isinstance(revision.get("git_commit"), str)
               and re.fullmatch(r"[0-9a-f]{40}", revision["git_commit"])
               and isinstance(revision.get("git_commit_tree"), str)
               and re.fullmatch(r"[0-9a-f]{40}", revision["git_commit_tree"])
               and isinstance(revision.get("working_tree_dirty"), bool),
               f"{mode} manifest git revision is malformed")
    else:
        _check(revision.get("git_commit") is None
               and revision.get("git_commit_tree") is None
               and revision.get("working_tree_dirty") is None,
               f"{mode} manifest has inconsistent unavailable git provenance")
    structure_gate = manifest.get("input_structure_gate")
    policy = manifest.get("local_artifact_path_policy")
    _check(isinstance(structure_gate, dict)
           and structure_gate.get("script") == "scripts/validate_wpuq_structure.py"
           and isinstance(structure_gate.get("script_sha256"), str)
           and re.fullmatch(r"[0-9a-f]{64}", structure_gate["script_sha256"])
           and isinstance(policy, dict)
           and policy.get("script") == "scripts/local_artifact_policy.py"
           and isinstance(policy.get("script_sha256"), str)
           and re.fullmatch(r"[0-9a-f]{64}", policy["script_sha256"]),
           f"{mode} manifest gate-source provenance is malformed")
    gate = structure_gate.get("result", {})
    _check(gate.get("status") == "passed"
           and gate.get("household_count") == 37
           and gate.get("households_by_category") == {"NO_PV": 33, "WITH_PV": 4}
           and gate.get("channel_table_counts") == {"HOUSEHOLD": 37, "HEATPUMP": 37}
           and gate.get("excluded_misc_data_table_count") == 4
           and gate.get("manifest_counts_matched") is True,
           f"{mode} manifest source-structure gate differs")
    _check(manifest.get("panel_rows") == 2_592_960
           and manifest.get("valid_source_rows") == 2_427_070
           and manifest.get("missing_or_nan_source_rows") == 165_890
           and manifest.get("off_15min_grid_timestamps") == 0,
           f"{mode} manifest source-panel counts differ")


def _declared_output_hashes(manifest: dict[str, Any], *, label: str) -> dict[str, str]:
    outputs, hashes = manifest.get("outputs"), manifest.get("output_sha256")
    _check(outputs == OUTPUT_FILES, f"{label} declared output filenames differ")
    _check(isinstance(hashes, dict) and set(hashes) == set(OUTPUT_FILES)
           and all(isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value)
                   for value in hashes.values()),
           f"{label} declared output hashes are incomplete or malformed")
    return hashes


def _load_run(directory: Path, *, mode: str) -> dict[str, Any]:
    directory = require_outside_package(ROOT, directory, label=f"{mode} run directory")
    manifest, j_prov = _read_manifest(
        directory / "wpuq_2019_household_heldout_manifest.json", label=f"{mode} manifest"
    )
    _validate_manifest_protocol(manifest, mode=mode)
    declared_hashes = _declared_output_hashes(manifest, label=f"{mode} manifest")
    metrics, m_prov = _read_csv(
        directory / OUTPUT_FILES["per_household_metrics_csv"],
        label=f"{mode} metrics", expected_columns=METRICS_COLUMNS,
        expected_sha256=declared_hashes["per_household_metrics_csv"],
    )
    quality, q_prov = _read_csv(
        directory / OUTPUT_FILES["quality_csv"],
        label=f"{mode} quality", expected_columns=(
            "household_id", "channel", "pv_category", "source_rows", "valid_source_rows",
            "grid_slots_between_first_and_last", "missing_15min_slots", "coverage_pct",
            "start_utc", "end_utc", "median_observed_gap_seconds",
            "max_observed_gap_seconds", "off_15min_grid_timestamps",
        ), expected_sha256=declared_hashes["quality_csv"],
    )
    folds, f_prov = _read_csv(
        directory / OUTPUT_FILES["folds_csv"],
        label=f"{mode} folds", expected_columns=FOLDS_COLUMNS,
        expected_sha256=declared_hashes["folds_csv"],
    )
    summary, s_prov = _read_csv(
        directory / OUTPUT_FILES["summary_csv"],
        label=f"{mode} summary", expected_columns=RUN_SUMMARY_COLUMNS,
        expected_sha256=declared_hashes["summary_csv"],
    )
    return {
        "metrics": metrics,
        "quality": quality,
        "folds": folds,
        "summary": summary,
        "manifest": manifest,
        "provenance": {
            "metrics": m_prov, "quality": q_prov, "folds": f_prov,
            "summary": s_prov, "manifest": j_prov,
        },
    }


def _validate_metrics(metrics: pd.DataFrame, *, label: str) -> None:
    _check(len(metrics) == N_HOUSEHOLDS * len(CHANNELS) * len(EXPECTED_MODELS),
           f"{label} has an unexpected metric row count")
    ids_ok = metrics["household_id"].map(
        lambda value: isinstance(value, str) and bool(value) and value == value.strip()
    ).all()
    _check(ids_ok, f"{label} household IDs must be non-empty canonical strings")
    _check(metrics[list(METADATA_COLUMNS)].notna().all().all(), f"{label} has null protocol metadata")
    _check(not metrics.duplicated(["fold", "channel", "household_id", "model"]).any(),
           f"{label} has duplicate household metric keys")
    _check(set(metrics["channel"]) == set(CHANNELS), f"{label} channel set differs")
    _check(set(metrics["model"]) == EXPECTED_MODELS, f"{label} model set differs")
    numeric = metrics[["fold", "test_observations", "training_households_in_channel",
                       "training_rows_in_channel", "mae_w", "rmse_w", "bias_w"]].apply(
        pd.to_numeric, errors="raise"
    ).to_numpy(dtype=np.float64)
    _check(np.isfinite(numeric).all(), f"{label} contains non-finite numeric values")
    _check(np.equal(numeric[:, :4], np.floor(numeric[:, :4])).all(),
           f"{label} contains fractional fold or count fields")
    _check((numeric[:, :4] > 0).all(), f"{label} contains non-positive fold or count fields")
    _check(set(metrics["fold"].astype(int)) == {1, 2, 3, 4, 5}, f"{label} fold labels differ")
    _check((metrics["mae_w"].to_numpy(dtype=float) >= 0).all(), f"{label} contains negative MAE")
    _check((metrics["rmse_w"].to_numpy(dtype=float) >= 0).all(), f"{label} contains negative RMSE")
    for channel in CHANNELS:
        cm = metrics.loc[metrics["channel"] == channel]
        model_home_sets = [
            set(cm.loc[cm["model"] == model, "household_id"]) for model in sorted(EXPECTED_MODELS)
        ]
        _check(all(home_set == model_home_sets[0] for home_set in model_home_sets[1:]),
               f"{label} model score masks differ across methods")
        fold_sizes = tuple(
            int(((cm["model"] == MODEL_NAME) & (cm["fold"] == fold)).sum()) for fold in range(1, 6)
        )
        _check(fold_sizes == FOLD_COUNTS, f"{label} household counts by fold differ")
        _check(cm.groupby("household_id")["fold"].nunique().eq(1).all(),
               f"{label} assigns a household to more than one fold")
        observations = cm.pivot(index=["fold", "household_id"], columns="model", values="test_observations")
        training_rows = cm.pivot(index=["fold", "household_id"], columns="model", values="training_rows_in_channel")
        _check(not observations[list(EXPECTED_MODELS)].isna().any().any(),
               f"{label} has incomplete paired test scores")
        _check(not training_rows[list(EXPECTED_MODELS)].isna().any().any(),
               f"{label} has incomplete paired training metadata")
        _check((observations[MODEL_NAME] == observations["persistence"]).all()
               and (observations[MODEL_NAME] == observations["previous_24h"]).all(),
               f"{label} model methods do not share exact per-household test counts")
        _check((training_rows[MODEL_NAME] == training_rows["persistence"]).all()
               and (training_rows[MODEL_NAME] == training_rows["previous_24h"]).all(),
               f"{label} model methods do not share per-household training counts")
        for model in EXPECTED_MODELS:
            _check(cm.loc[cm["model"] == model, "household_id"].nunique() == N_HOUSEHOLDS,
                   f"{label} does not contain the expected paired household set")


def _validate_run_tables(run: dict[str, Any], *, label: str) -> None:
    metrics, quality, folds, summary = (
        run["metrics"], run["quality"], run["folds"], run["summary"]
    )
    _check(len(quality) == 74 and not quality.isna().any().any(),
           f"{label} quality table has missing or unexpected rows")
    _check(set(quality["channel"]) == set(CHANNELS)
           and set(quality["pv_category"]) == {"no_pv", "with_pv"}
           and not quality.duplicated(["household_id", "channel"]).any(),
           f"{label} quality table has invalid channel, PV category, or duplicate keys")
    for channel in CHANNELS:
        cq = quality.loc[quality["channel"] == channel]
        _check(cq["household_id"].nunique() == 37
               and cq["pv_category"].value_counts().to_dict() == {"no_pv": 33, "with_pv": 4},
               f"{label} quality table PV categories or household count differ")
    category_pivot = quality.pivot(index="household_id", columns="channel", values="pv_category")
    _check(not category_pivot.isna().any().any()
           and (category_pivot[CHANNELS[0]] == category_pivot[CHANNELS[1]]).all(),
           f"{label} household PV categories disagree across channels")
    quality_categories = quality.set_index(["household_id", "channel"])["pv_category"]
    for row in metrics[["household_id", "channel", "pv_category"]].drop_duplicates().itertuples(index=False):
        _check(quality_categories.get((row.household_id, row.channel)) == row.pv_category,
               f"{label} metric PV category disagrees with the quality table")

    _check(len(folds) == 10 and set(folds["channel"]) == set(CHANNELS)
           and not folds.duplicated(["fold", "channel"]).any(),
           f"{label} fold table has missing or duplicate rows")
    fold_numeric = folds[[
        "fold", "training_households", "heldout_households",
        "scored_heldout_households", "training_rows",
    ]].apply(pd.to_numeric, errors="raise").to_numpy(dtype=np.float64)
    _check(np.isfinite(fold_numeric).all()
           and np.equal(fold_numeric, np.floor(fold_numeric)).all()
           and (fold_numeric > 0).all(),
           f"{label} fold table contains invalid counts")
    _check(set(folds["fold"].astype(int)) == {1, 2, 3, 4, 5}
           and folds["train_cutoff_utc"].eq(EXPECTED_CUTOFF).all(),
           f"{label} fold labels or cutoff differ")

    manifest_folds = run["manifest"]["split"]["folds"]
    fold_index = folds.set_index(["fold", "channel"])
    for channel in CHANNELS:
        for fold, scored_count_expected in enumerate(FOLD_COUNTS, start=1):
            fold_row = fold_index.loc[(fold, channel)]
            metric_group = metrics.loc[(metrics["fold"] == fold) & (metrics["channel"] == channel)]
            scored_count = metric_group.loc[metric_group["model"] == MODEL_NAME, "household_id"].nunique()
            split_fold = manifest_folds[fold - 1]
            heldout_count = len(split_fold["heldout_household_ids"])
            _check(int(fold_row["heldout_households"]) == heldout_count
                   and int(fold_row["training_households"]) == 37 - heldout_count
                   and scored_count == scored_count_expected
                   and int(fold_row["scored_heldout_households"]) == scored_count,
                   f"{label} fold table household counts disagree with metrics")
            _check(metric_group["training_households_in_channel"].eq(
                       int(fold_row["training_households"])
                   ).all()
                   and metric_group["training_rows_in_channel"].eq(
                       int(fold_row["training_rows"])
                   ).all(), f"{label} metric training metadata disagrees with fold table")
            channel_train = split_fold["channel_training_households"][channel]
            _check(int(fold_row["training_households"]) == channel_train["count"]
                   and int(fold_row["training_rows"]) == channel_train["rows_before_cutoff"]
                   and int(fold_row["scored_heldout_households"])
                   == split_fold["channel_scored_households"][channel],
                   f"{label} fold table disagrees with manifest fold provenance")
            heldout = set(split_fold["heldout_household_ids"])
            scored_ids = set(metric_group.loc[metric_group["model"] == MODEL_NAME, "household_id"])
            _check(scored_ids <= heldout,
                   f"{label} scored household is not held out in its declared fold")

    _check(len(summary) == len(CHANNELS) * len(EXPECTED_MODELS)
           and set(summary["channel"]) == set(CHANNELS)
           and set(summary["model"]) == EXPECTED_MODELS
           and not summary.duplicated(["channel", "model"]).any(),
           f"{label} summary table has missing or duplicate model/channel rows")
    summary_index = summary.set_index(["channel", "model"])
    for channel in CHANNELS:
        for model in EXPECTED_MODELS:
            score_rows = metrics.loc[(metrics["channel"] == channel) & (metrics["model"] == model)]
            summary_row = summary_index.loc[(channel, model)]
            _check(int(summary_row["households_scored"]) == score_rows["household_id"].nunique()
                   and np.isclose(
                       float(summary_row["macro_mean_household_mae_w"]),
                       float(score_rows["mae_w"].mean()), rtol=0, atol=5.1e-9,
                   ), f"{label} aggregate summary does not reconcile with household metrics")


def _check_run_pair(hour: dict[str, Any], quarter: dict[str, Any]) -> None:
    _check(hour["manifest"].get("split", {}).get("hour_encoding") == "hour_only",
           "First run manifest is not hour_only")
    _check(quarter["manifest"].get("split", {}).get("hour_encoding") == "quarter_hour",
           "Second run manifest is not quarter_hour")
    ma, mb = hour["manifest"], quarter["manifest"]
    for key in ("source_file_integrity", "software_versions", "source_revision", "code_sha256", "source_bundle_sha256"):
        _check(ma.get(key) == mb.get(key), f"Run manifests differ in common provenance field '{key}'")
    split_a, split_b = dict(ma["split"]), dict(mb["split"])
    for key in ("hour_encoding", "hour_feature_semantics"):
        split_a.pop(key, None)
        split_b.pop(key, None)
    _check(split_a == split_b, "Run manifests differ in a non-feature split setting")
    _check(ma["source_file_integrity"].get("sha256") == EXPECTED_SHA256,
           "Run manifests do not identify the official WPuQ input digest")


def compare_metric_tables(
    hour_metrics: pd.DataFrame,
    quarter_metrics: pd.DataFrame,
    *,
    n_boot: int = 50_000,
    seed: int = 20261209,
) -> pd.DataFrame:
    """Validate paired household scores and return aggregate-only sensitivity results."""
    _check(isinstance(n_boot, int) and not isinstance(n_boot, bool) and n_boot >= 100,
           "bootstrap resamples must be an integer of at least 100")
    _check(isinstance(seed, int) and not isinstance(seed, bool) and 0 <= seed < 2**64,
           "seed must be an integer in [0, 2**64)")
    _validate_metrics(hour_metrics, label="hour_only metrics")
    _validate_metrics(quarter_metrics, label="quarter_hour metrics")
    a = hour_metrics[list(METADATA_COLUMNS)].sort_values(
        ["fold", "channel", "household_id", "model"]
    ).reset_index(drop=True)
    b = quarter_metrics[list(METADATA_COLUMNS)].sort_values(
        ["fold", "channel", "household_id", "model"]
    ).reset_index(drop=True)
    try:
        pd.testing.assert_frame_equal(a, b, check_exact=True)
    except AssertionError as exc:
        raise ValueError("Per-household protocol metadata is not exactly paired") from exc

    rng = np.random.default_rng(seed)
    results: list[dict[str, Any]] = []
    for channel in CHANNELS:
        ha = hour_metrics.loc[(hour_metrics["channel"] == channel) & (hour_metrics["model"] == MODEL_NAME)]
        qb = quarter_metrics.loc[(quarter_metrics["channel"] == channel) & (quarter_metrics["model"] == MODEL_NAME)]
        pairs = ha[["fold", "household_id", "mae_w"]].merge(
            qb[["fold", "household_id", "mae_w"]],
            on=["fold", "household_id"], suffixes=("_hour_only", "_quarter_hour"),
            validate="one_to_one",
        )
        _check(len(pairs) == N_HOUSEHOLDS, f"{channel} paired score count differs")
        differences = (pairs["mae_w_hour_only"] - pairs["mae_w_quarter_hour"]).to_numpy(dtype=np.float64)
        fold_values = pairs["fold"].to_numpy(dtype=int)
        _check(tuple(int((fold_values == fold).sum()) for fold in range(1, 6)) == FOLD_COUNTS,
               f"{channel} scored household counts by fold differ")
        bootstrap = np.zeros(n_boot, dtype=np.float64)
        for fold in range(1, 6):
            indices = np.flatnonzero(fold_values == fold)
            draws = rng.integers(0, len(indices), size=(n_boot, len(indices)), endpoint=False)
            bootstrap += differences[indices][draws].sum(axis=1)
        bootstrap /= N_HOUSEHOLDS
        unadjusted = np.percentile(bootstrap, [2.5, 97.5])
        tail = FAMILYWISE_ALPHA / (2 * FAMILY_SIZE) * 100
        adjusted = np.percentile(bootstrap, [tail, 100 - tail])
        results.append({
            "channel": channel,
            "n_households": N_HOUSEHOLDS,
            "hour_only_macro_mean_mae_w": float(pairs["mae_w_hour_only"].mean()),
            "quarter_hour_macro_mean_mae_w": float(pairs["mae_w_quarter_hour"].mean()),
            "paired_difference_hour_only_minus_quarter_hour_w": float(differences.mean()),
            "unadjusted_95pct_ci_low_w": float(unadjusted[0]),
            "unadjusted_95pct_ci_high_w": float(unadjusted[1]),
            "bonferroni_simultaneous_95pct_fwer_ci_low_w": float(adjusted[0]),
            "bonferroni_simultaneous_95pct_fwer_ci_high_w": float(adjusted[1]),
            "quarter_hour_household_wins": int((differences > 0).sum()),
            "ties": int((differences == 0).sum()),
            "quarter_hour_household_losses": int((differences < 0).sum()),
            "bootstrap_resamples": n_boot,
            "seed": seed,
            "family_size": FAMILY_SIZE,
            "resampling_unit": "household, stratified within fixed held-out fold",
            "uncertainty_scope": (
                "conditional on the five fitted fold models and fixed fold assignment; "
                "excludes model-refit and fold-selection uncertainty"
            ),
        })
    return pd.DataFrame.from_records(results, columns=SUMMARY_COLUMNS)


def _validate_scored_timestamp_metadata(
    scored_metrics: pd.DataFrame,
    expected_masks: dict[tuple[str, str], tuple[str, str, int]],
) -> None:
    _check(len(scored_metrics) == N_HOUSEHOLDS * len(CHANNELS),
           "Unexpected scored household/channel count")
    for row in scored_metrics.itertuples(index=False):
        key = (str(row.household_id), str(row.channel))
        expected = expected_masks.get(key)
        _check(expected is not None, "Scored household/channel is absent from the verified timestamp masks")
        expected_start, expected_end, expected_count = expected
        _check(str(row.train_cutoff_utc) == EXPECTED_CUTOFF,
               "Scored train cutoff differs from the predeclared UTC cutoff")
        _check(str(row.test_start_utc) == expected_start,
               "Scored test start differs from the first rebuilt valid timestamp")
        _check(str(row.test_end_utc) == expected_end,
               "Scored test end differs from the last rebuilt valid timestamp")
        _check(int(row.test_observations) == expected_count,
               "Scored row count does not match the verified timestamp mask")


def _verify_identical_test_timestamps(input_path: Path, scored_metrics: pd.DataFrame) -> dict[str, Any]:
    data_path = require_outside_package(ROOT, input_path, label="WPuQ input file")
    with snapshot_regular_input(
        data_path, label="WPuQ input file", package_root=ROOT,
        allow_external_hardlinks=True, max_bytes=EXPECTED_BYTES,
        expected_sha256=EXPECTED_SHA256,
    ) as source:
        source_integrity = _verify_source_file(source)
        with open_wpuq_hdf5_handle(source, expected_sha256=EXPECTED_SHA256) as hdf:
            validate_wpuq_hdf5_structure(hdf)
            panel = load_wpuq_panel(hdf)
    _, global_index, cutoff = _validate_panel(panel, 0.2, 5, DEFAULT_CUTOFF_UTC)
    timestamp_rows: dict[tuple[str, str], tuple[str, str, int]] = {}
    for (household_id, channel), group in panel.groupby(["household_id", "channel"], sort=True):
        hour = _features_for_group(group, global_index, "hour_only")
        quarter = _features_for_group(group, global_index, "quarter_hour")
        required = ["target_w", "lag_1_w", "lag_96_w", *FEATURE_COLUMNS]
        hour_test = hour.loc[hour.index >= cutoff].dropna(subset=required)
        quarter_test = quarter.loc[quarter.index >= cutoff].dropna(subset=required)
        try:
            pd.testing.assert_index_equal(hour_test.index, quarter_test.index, exact=True)
        except AssertionError as exc:
            raise ValueError("Feature modes do not use identical exact test timestamp sets") from exc
        if not hour_test.empty:
            timestamp_rows[(str(household_id), str(channel))] = (
                hour_test.index[0].isoformat(), hour_test.index[-1].isoformat(), len(hour_test)
            )
    scored = scored_metrics.loc[scored_metrics["model"] == MODEL_NAME]
    _validate_scored_timestamp_metadata(scored, timestamp_rows)
    _check(len(timestamp_rows) == N_HOUSEHOLDS * len(CHANNELS),
           "Verified test masks differ from the scored household/channel roster")
    return {
        "official_input_sha256": source_integrity["sha256"],
        "structure_validation": "passed",
        "scored_household_channel_groups": len(timestamp_rows),
        "test_timestamps_across_groups": int(sum(value[2] for value in timestamp_rows.values())),
        "same_exact_timestamp_sets": True,
        "method": "rebuild both feature frames from the official validated input and compare every scored test DatetimeIndex exactly",
    }


def _write_outputs(
    results: pd.DataFrame,
    validation: dict[str, Any],
    provenance: dict[str, Any],
    *,
    output_dir: Path,
    n_boot: int,
    seed: int,
) -> None:
    with staged_output_directory(output_dir, label="feature sensitivity output") as stage:
        csv_path = stage / "wpuq_hour_encoding_sensitivity.csv"
        validation_path = stage / "validation.json"
        manifest_path = stage / "run_manifest.json"
        ensure_regular_output_paths((csv_path, validation_path, manifest_path), label="sensitivity output")
        with open_private_output(csv_path, label="aggregate sensitivity CSV", exclusive=True) as stream:
            stream.write(results.to_csv(index=False, float_format="%.10f", lineterminator="\n"))
        with open_private_output(validation_path, label="sensitivity validation", exclusive=True) as stream:
            stream.write(json.dumps(validation, indent=2, sort_keys=True, allow_nan=False) + "\n")
        manifest = {
            "manifest_version": 1,
            "comparison": "WPuQ hour_only versus quarter_hour feature encoding",
            "bootstrap_resamples": n_boot,
            "seed": seed,
            "family_size": FAMILY_SIZE,
            "familywise_alpha": FAMILYWISE_ALPHA,
            "per_contrast_bonferroni_percentile_quantiles": [
                FAMILYWISE_ALPHA / (2 * FAMILY_SIZE) * 100,
                (1 - FAMILYWISE_ALPHA / (2 * FAMILY_SIZE)) * 100,
            ],
            "input_provenance": provenance,
            "validation_sha256": hashlib.sha256(validation_path.read_bytes()).hexdigest(),
            "results_sha256": hashlib.sha256(csv_path.read_bytes()).hexdigest(),
            "comparator_script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "software_versions": {
                "python": platform.python_version(),
                "numpy": version("numpy"),
                "pandas": version("pandas"),
            },
            "output_scope": "aggregate only; no household identifiers, per-household scores, timestamps, or predictions",
        }
        with open_private_output(manifest_path, label="sensitivity run manifest", exclusive=True) as stream:
            stream.write(json.dumps(manifest, indent=2, sort_keys=True, allow_nan=False) + "\n")


def run(
    hour_only_dir: Path,
    quarter_hour_dir: Path,
    input_path: Path,
    output_dir: Path,
    *,
    n_boot: int = 50_000,
    seed: int = 20261209,
) -> tuple[pd.DataFrame, dict[str, Any], dict[str, Any]]:
    output_dir = require_outside_package(ROOT, output_dir, label="sensitivity output directory")
    _check(n_boot == 50_000, "Production sensitivity runs require exactly 50,000 bootstrap resamples")
    _check(seed == 20261209, "Production sensitivity runs require the protocol seed 20261209")
    hour = _load_run(hour_only_dir, mode="hour_only")
    quarter = _load_run(quarter_hour_dir, mode="quarter_hour")
    for loaded, label in ((hour, "hour_only"), (quarter, "quarter_hour")):
        _validate_metrics(loaded["metrics"], label=f"{label} metrics")
        _validate_run_tables(loaded, label=label)
    _check_run_pair(hour, quarter)
    for key in ("quality", "folds"):
        try:
            pd.testing.assert_frame_equal(hour[key], quarter[key], check_exact=True)
        except AssertionError as exc:
            raise ValueError(f"The two runs do not have identical {key} tables") from exc
    results = compare_metric_tables(hour["metrics"], quarter["metrics"], n_boot=n_boot, seed=seed)
    timestamp_check = _verify_identical_test_timestamps(
        input_path, hour["metrics"].loc[hour["metrics"]["model"] == MODEL_NAME]
    )
    validation = {
        "status": "passed",
        "hour_encoding": "hour_only",
        "sensitivity_encoding": "quarter_hour",
        "quality_table_identical": True,
        "folds_table_identical": True,
        "per_household_test_metadata_identical": True,
        "timestamp_mask": timestamp_check,
        "household_ids_written": False,
        "per_household_scores_written": False,
        "prediction_rows_written": False,
        "uncertainty_scope": (
            "whole-household bootstrap stratified within fixed folds; conditional on the five fitted models "
            "and fixed fold assignment; excludes model-refit and fold-selection uncertainty"
        ),
    }
    provenance = {
        "hour_only": hour["provenance"],
        "quarter_hour": quarter["provenance"],
        "official_input": {"bytes": EXPECTED_BYTES, "md5": EXPECTED_MD5, "sha256": EXPECTED_SHA256},
    }
    _write_outputs(results, validation, provenance, output_dir=output_dir, n_boot=n_boot, seed=seed)
    return results, validation, provenance


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hour-only-dir", type=Path, required=True)
    parser.add_argument("--quarter-hour-dir", type=Path, required=True)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--bootstrap-resamples", type=int, default=50_000)
    parser.add_argument("--seed", type=int, default=20261209)
    args = parser.parse_args()
    results, validation, _ = run(
        args.hour_only_dir, args.quarter_hour_dir, args.input, args.output_dir,
        n_boot=args.bootstrap_resamples, seed=args.seed,
    )
    print(f"Paired household sensitivity checks passed: {validation['timestamp_mask']['scored_household_channel_groups']} household-channel groups; exact masks verified.")
    print(results.to_string(index=False, float_format=lambda value: f"{value:.6f}"))
    print("Private aggregate outputs were written; the output path is intentionally not echoed.")


if __name__ == "__main__":
    main()
