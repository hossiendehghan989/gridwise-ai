#!/usr/bin/env python3
"""Reproduce the four WPuQ held-out household-bootstrap contrasts.

The script consumes the per-household metrics and fold summary produced by
scripts/wpuq_household_heldout.py. It resamples whole households within their
fixed held-out folds and writes aggregate outputs only; household identifiers
are never copied to its outputs.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import platform
import sys
from contextlib import ExitStack
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.local_artifact_policy import (
    ensure_regular_output_paths,
    open_private_output,
    require_approved_package_file,
    require_existing_regular_file,
    require_outside_package,
    snapshot_regular_input,
    staged_output_directory,
)

CHANNELS = ("household", "heat_pump")
BASELINES = ("persistence", "previous_24h")
MODEL = "pooled_lag_calendar"
EXPECTED_MODELS = {MODEL, *BASELINES}
APPROVED_REFERENCE = Path("reference/wpuq_heldout_bootstrap_reference.csv")
FOLD_COUNTS = (8, 8, 7, 6, 5)
N_HOMES = sum(FOLD_COUNTS)
FAMILY_SIZE = len(CHANNELS) * len(BASELINES)
FAMILYWISE_ALPHA = 0.05
MAX_BOOTSTRAP_INPUT_BYTES = 1 << 20
MAX_BOOTSTRAP_CSV_COLUMNS = 64
MAX_BOOTSTRAP_CSV_FIELD_CHARS = 4096
METRICS_CSV_COLUMNS = (
    "fold", "channel", "household_id", "pv_category", "model", "train_cutoff_utc",
    "test_start_utc", "test_end_utc", "test_observations",
    "training_households_in_channel", "training_rows_in_channel", "mae_w", "rmse_w", "bias_w",
)
FOLDS_CSV_COLUMNS = (
    "fold", "channel", "training_households", "heldout_households",
    "scored_heldout_households", "training_rows", "train_cutoff_utc",
)
REFERENCE_COLUMNS = (
    "channel", "model", "baseline", "n_households", "bootstrap_resamples", "seed",
    "mean_baseline_mae_w", "mean_model_mae_w",
    "mean_paired_mae_difference_baseline_minus_model_w",
    "unadjusted_95pct_ci_low_w_validation_only", "unadjusted_95pct_ci_high_w_validation_only",
    "bonferroni_simultaneous_95pct_fwer_ci_low_w",
    "bonferroni_simultaneous_95pct_fwer_ci_high_w",
    "descriptive_relative_mae_improvement_pct_no_ci",
    "household_model_wins", "household_ties", "household_model_losses",
    "family_size", "familywise_alpha", "per_contrast_central_confidence_pct",
    "per_contrast_percentile_quantiles", "resampling", "uncertainty_scope",
)
REFERENCE_NUMERIC_FIELDS = (
    "n_households", "bootstrap_resamples", "seed", "mean_baseline_mae_w",
    "mean_model_mae_w", "mean_paired_mae_difference_baseline_minus_model_w",
    "unadjusted_95pct_ci_low_w_validation_only", "unadjusted_95pct_ci_high_w_validation_only",
    "bonferroni_simultaneous_95pct_fwer_ci_low_w",
    "bonferroni_simultaneous_95pct_fwer_ci_high_w",
    "descriptive_relative_mae_improvement_pct_no_ci",
    "household_model_wins", "household_ties", "household_model_losses",
    "family_size", "familywise_alpha", "per_contrast_central_confidence_pct",
)
REFERENCE_RESULT_FIELDS = {
    "n_households": "n_households",
    "bootstrap_resamples": "bootstrap_resamples",
    "seed": "seed",
    "mean_baseline_mae_w": "mean_baseline_mae_w",
    "mean_model_mae_w": "mean_model_mae_w",
    "mean_paired_mae_difference_baseline_minus_model_w": "mean_paired_mae_difference_baseline_minus_model_w",
    "unadjusted_95pct_ci_low_w_validation_only": "unadjusted_95pct_ci_low_w",
    "unadjusted_95pct_ci_high_w_validation_only": "unadjusted_95pct_ci_high_w",
    "bonferroni_simultaneous_95pct_fwer_ci_low_w": "bonferroni_simultaneous_95pct_fwer_ci_low_w",
    "bonferroni_simultaneous_95pct_fwer_ci_high_w": "bonferroni_simultaneous_95pct_fwer_ci_high_w",
    "descriptive_relative_mae_improvement_pct_no_ci": "descriptive_relative_mae_improvement_pct_no_ci",
    "household_model_wins": "household_model_wins",
    "household_ties": "household_ties",
    "household_model_losses": "household_model_losses",
    "family_size": "family_size",
}
REFERENCE_W_FIELDS = {
    "mean_baseline_mae_w", "mean_model_mae_w",
    "mean_paired_mae_difference_baseline_minus_model_w",
    "unadjusted_95pct_ci_low_w_validation_only", "unadjusted_95pct_ci_high_w_validation_only",
    "bonferroni_simultaneous_95pct_fwer_ci_low_w",
    "bonferroni_simultaneous_95pct_fwer_ci_high_w",
}
REFERENCE_PERCENTAGE_POINT_FIELDS = {
    "descriptive_relative_mae_improvement_pct_no_ci",
}
REFERENCE_W_TOLERANCE = 2e-9
REFERENCE_PERCENTAGE_POINT_TOLERANCE = 2e-9
REFERENCE_METADATA_TOLERANCE = 1e-12


def _validate_bounded_csv(
    stream: Any,
    *,
    label: str,
    expected_columns: tuple[str, ...],
    expected_rows: int,
    ordered_columns: bool = True,
) -> None:
    """Bound CSV shape and field size before pandas can amplify input memory."""
    if len(expected_columns) > MAX_BOOTSTRAP_CSV_COLUMNS:
        raise ValueError("Configured bootstrap CSV schema exceeds the column budget")
    stream.seek(0)
    old_field_limit = csv.field_size_limit()
    text_stream = io.TextIOWrapper(stream, encoding="utf-8-sig", newline="")
    try:
        csv.field_size_limit(MAX_BOOTSTRAP_CSV_FIELD_CHARS)
        reader = csv.reader(text_stream, strict=True)
        try:
            header = next(reader)
        except StopIteration as exc:
            raise ValueError(f"{label} is empty") from exc
        if len(header) > MAX_BOOTSTRAP_CSV_COLUMNS:
            raise ValueError(f"{label} exceeds the {MAX_BOOTSTRAP_CSV_COLUMNS}-column limit")
        if ordered_columns:
            columns_match = tuple(header) == expected_columns
        else:
            columns_match = len(header) == len(set(header)) and set(header) == set(expected_columns)
        if not columns_match:
            raise ValueError(f"{label} header differs from the approved column schema")
        if any(len(field) > MAX_BOOTSTRAP_CSV_FIELD_CHARS for field in header):
            raise ValueError(f"{label} contains a header field exceeding the character limit")
        row_count = 0
        for row in reader:
            if len(row) != len(expected_columns):
                raise ValueError(f"{label} row {row_count + 2} has an unexpected column count")
            if any(len(field) > MAX_BOOTSTRAP_CSV_FIELD_CHARS for field in row):
                raise ValueError(f"{label} row {row_count + 2} contains an oversized field")
            row_count += 1
            if row_count > expected_rows:
                raise ValueError(f"{label} exceeds the expected {expected_rows}-row limit")
        if row_count != expected_rows:
            raise ValueError(f"{label} has {row_count} rows; expected exactly {expected_rows}")
    except (csv.Error, UnicodeError) as exc:
        raise ValueError(f"{label} is not a bounded, well-formed UTF-8 CSV: {exc}") from exc
    finally:
        try:
            text_stream.detach()
        except ValueError:
            pass
        csv.field_size_limit(old_field_limit)
        stream.seek(0)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _stream_provenance(path: Path, stream: Any) -> dict[str, Any]:
    digest = hashlib.sha256()
    size = 0
    stream.seek(0)
    for block in iter(lambda: stream.read(1 << 20), b""):
        size += len(block)
        digest.update(block)
    stream.seek(0)
    return {"filename": path.name, "bytes": size, "sha256": digest.hexdigest()}


def _check(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def _positive_integer_column(values: pd.Series, name: str) -> pd.Series:
    """Parse a count column without silently truncating fractions or accepting infinities."""
    converted = pd.to_numeric(values, errors="raise")
    numeric = converted.to_numpy(dtype=np.float64)
    _check(np.isfinite(numeric).all(), f"{name} must contain finite positive integers")
    _check(
        (numeric >= 1).all() and (numeric == np.floor(numeric)).all(),
        f"{name} must contain finite positive integers",
    )
    return pd.Series(numeric.astype(np.int64), index=values.index, name=values.name)


def _validate_reference_table(
    reference: pd.DataFrame,
    results: list[dict[str, Any]],
    *,
    n_boot: int,
    seed: int,
) -> dict[str, Any]:
    """Validate the complete aggregate reference schema and every recorded contrast value."""
    _check(isinstance(reference, pd.DataFrame), "Reference must be a dataframe")
    _check(reference.columns.is_unique, "Reference column names must be unique")
    actual_columns = set(reference.columns)
    expected_columns = set(REFERENCE_COLUMNS)
    _check(
        actual_columns == expected_columns and len(reference.columns) == len(REFERENCE_COLUMNS),
        "Reference columns must exactly match the approved aggregate schema; "
        f"missing={sorted(expected_columns - actual_columns)}, extra={sorted(actual_columns - expected_columns)}",
    )
    _check(reference.loc[:, list(REFERENCE_COLUMNS)].notna().all().all(), "Reference contains null values")

    normalized = reference.copy()
    normalized["channel"] = normalized["channel"].astype(str)
    normalized["baseline"] = normalized["baseline"].astype(str)
    _check(
        not normalized.duplicated(["channel", "baseline"]).any(),
        "Reference channel/baseline keys must be unique",
    )
    expected_keys = {(channel, baseline) for channel in CHANNELS for baseline in BASELINES}
    actual_keys = set(zip(normalized["channel"], normalized["baseline"], strict=True))
    _check(
        actual_keys == expected_keys and len(normalized) == len(expected_keys),
        "Reference must contain exactly the four expected contrasts; "
        f"missing={sorted(expected_keys - actual_keys)}, extra={sorted(actual_keys - expected_keys)}",
    )

    for column in REFERENCE_NUMERIC_FIELDS:
        normalized[column] = pd.to_numeric(normalized[column], errors="coerce")
        numeric = normalized[column].to_numpy(dtype=np.float64)
        _check(np.isfinite(numeric).all(), f"Reference field '{column}' must contain finite numeric values")

    _check((normalized["model"].astype(str) == MODEL).all(), "Reference model values are invalid")
    _check((normalized["n_households"] == N_HOMES).all(), "Reference household counts are invalid")
    _check((normalized["bootstrap_resamples"] == n_boot).all(), "Reference bootstrap-resample counts are invalid")
    _check((normalized["seed"] == seed).all(), "Reference seed values are invalid")
    _check((normalized["family_size"] == FAMILY_SIZE).all(), "Reference family-size values are invalid")
    _check(np.isclose(normalized["familywise_alpha"], FAMILYWISE_ALPHA, rtol=0, atol=1e-12).all(),
           "Reference familywise-alpha values are invalid")
    central_confidence = 100 * (1 - FAMILYWISE_ALPHA / FAMILY_SIZE)
    _check(np.isclose(normalized["per_contrast_central_confidence_pct"], central_confidence, rtol=0, atol=1e-12).all(),
           "Reference per-contrast confidence levels are invalid")
    quantile_pairs = []
    for raw in normalized["per_contrast_percentile_quantiles"].astype(str):
        try:
            values = tuple(float(value) for value in raw.split(";"))
        except ValueError:
            values = ()
        quantile_pairs.append(values)
    expected_quantiles = (FAMILYWISE_ALPHA / (2 * FAMILY_SIZE) * 100,
                          (1 - FAMILYWISE_ALPHA / (2 * FAMILY_SIZE)) * 100)
    _check(
        all(len(values) == 2 and np.allclose(values, expected_quantiles, rtol=0, atol=1e-10) for values in quantile_pairs),
        "Reference percentile-quantile metadata is invalid",
    )
    _check(
        (normalized["resampling"].astype(str) ==
         "paired household bootstrap, stratified by fixed held-out fold; fixed n per fold").all(),
        "Reference resampling metadata is invalid",
    )
    _check(
        (normalized["uncertainty_scope"].astype(str) ==
         "household-sampling uncertainty conditional on the five already-fit fold models; excludes model-refit and fold-selection uncertainty").all(),
        "Reference uncertainty-scope metadata is invalid",
    )

    ref = normalized.set_index(["channel", "baseline"])
    results_by_key = {(row["channel"], row["baseline"]): row for row in results}
    max_abs_w = 0.0
    for key, result in results_by_key.items():
        for reference_field, result_field in REFERENCE_RESULT_FIELDS.items():
            delta = abs(float(result[result_field]) - float(ref.loc[key, reference_field]))
            if reference_field in REFERENCE_W_FIELDS:
                tolerance = REFERENCE_W_TOLERANCE
            elif reference_field in REFERENCE_PERCENTAGE_POINT_FIELDS:
                tolerance = REFERENCE_PERCENTAGE_POINT_TOLERANCE
            else:
                tolerance = REFERENCE_METADATA_TOLERANCE
            _check(delta <= tolerance, f"{key}: {reference_field} differs from reference by {delta:g}")
            if reference_field in REFERENCE_W_FIELDS:
                max_abs_w = max(max_abs_w, delta)

        _check(
            abs(float(result["family_size"]) - FAMILY_SIZE) <= 1e-12,
            f"{key}: computed family size is invalid",
        )
        for reference_field, expected in (
            ("familywise_alpha", FAMILYWISE_ALPHA),
            ("per_contrast_central_confidence_pct", central_confidence),
        ):
            _check(
                abs(float(ref.loc[key, reference_field]) - expected) <= 1e-12,
                f"{key}: {reference_field} differs from the approved protocol",
            )

    return {"available": True, "matched": True, "max_abs_difference_w": max_abs_w}


def reproduce(
    metrics: pd.DataFrame,
    folds: pd.DataFrame,
    *,
    n_boot: int = 50_000,
    seed: int = 20261203,
    reference: pd.DataFrame | None = None,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Validate paired inputs, calculate adjusted intervals, and return aggregate checks."""
    _check(isinstance(n_boot, int) and not isinstance(n_boot, bool) and n_boot >= 100,
           "n_boot must be an integer of at least 100")
    metric_columns = {
        "fold", "channel", "household_id", "model", "test_observations",
        "training_rows_in_channel", "mae_w",
    }
    fold_columns = {"fold", "channel", "scored_heldout_households", "training_rows"}
    _check(metric_columns <= set(metrics.columns), f"Metrics missing columns: {sorted(metric_columns - set(metrics.columns))}")
    _check(fold_columns <= set(folds.columns), f"Fold table missing columns: {sorted(fold_columns - set(folds.columns))}")

    metrics = metrics.copy()
    folds = folds.copy()
    _check(
        metrics["household_id"].map(
            lambda value: isinstance(value, str) and bool(value) and value == value.strip()
        ).all(),
        "metrics.household_id must contain non-empty canonical strings",
    )
    metrics["fold"] = _positive_integer_column(metrics["fold"], "metrics.fold")
    folds["fold"] = _positive_integer_column(folds["fold"], "folds.fold")
    for column in ("test_observations", "training_rows_in_channel"):
        metrics[column] = _positive_integer_column(metrics[column], f"metrics.{column}")
    metrics["mae_w"] = pd.to_numeric(metrics["mae_w"], errors="raise")
    mae_values = metrics["mae_w"].to_numpy(dtype=np.float64)
    _check(np.isfinite(mae_values).all() and (mae_values >= 0).all(),
           "metrics.mae_w must contain finite and non-negative values")
    for column in ("scored_heldout_households", "training_rows"):
        folds[column] = _positive_integer_column(folds[column], f"folds.{column}")
    _check(metrics[list(metric_columns)].notna().all().all(), "Nulls in required metric columns")
    _check(folds[list(fold_columns)].notna().all().all(), "Nulls in required fold columns")
    _check(set(metrics["channel"].astype(str)) == set(CHANNELS), "Unexpected channel set")
    _check(set(metrics["model"].astype(str)) == EXPECTED_MODELS, "Unexpected model set")
    _check(not metrics.duplicated(["fold", "channel", "household_id", "model"]).any(),
           "Duplicate fold-channel-household-model rows")
    _check(not folds.duplicated(["fold", "channel"]).any(), "Duplicate channel-fold rows")
    _check(set(folds["channel"].astype(str)) == set(CHANNELS), "Fold table channel set differs")

    fold_lookup = folds.set_index(["channel", "fold"])
    _check(len(fold_lookup) == len(CHANNELS) * 5, "Expected exactly five fold records per channel")
    all_pivots: dict[str, pd.DataFrame] = {}
    fold_sizes: dict[str, dict[int, int]] = {}
    household_fold_maps: dict[str, dict[str, int]] = {}
    for channel in CHANNELS:
        cm = metrics.loc[metrics["channel"].astype(str) == channel].copy()
        expected_folds = sorted(int(value) for value in folds.loc[folds["channel"].astype(str) == channel, "fold"])
        _check(expected_folds == [1, 2, 3, 4, 5], f"{channel}: unexpected fold labels")
        _check(sorted(cm["fold"].unique().tolist()) == expected_folds, f"{channel}: metrics fold labels mismatch")
        pivot = cm.pivot(index=["fold", "household_id"], columns="model", values="mae_w").reset_index()
        observations = cm.pivot(index=["fold", "household_id"], columns="model", values="test_observations").reset_index()
        train_rows = cm.pivot(index=["fold", "household_id"], columns="model", values="training_rows_in_channel").reset_index()
        _check(not pivot[list(EXPECTED_MODELS)].isna().any().any(), f"{channel}: incomplete paired scores")
        _check(not observations[list(EXPECTED_MODELS)].isna().any().any(), f"{channel}: missing observation counts")
        _check(not train_rows[list(EXPECTED_MODELS)].isna().any().any(), f"{channel}: missing training-row counts")
        _check(len(pivot) == N_HOMES, f"{channel}: expected {N_HOMES} paired homes, found {len(pivot)}")
        _check((observations[MODEL] == observations["persistence"]).all()
               and (observations[MODEL] == observations["previous_24h"]).all(),
               f"{channel}: methods do not share identical scored timestamps per home")
        _check((train_rows[MODEL] == train_rows["persistence"]).all()
               and (train_rows[MODEL] == train_rows["previous_24h"]).all(),
               f"{channel}: methods report different training-row counts")
        _check(pivot.groupby("household_id")["fold"].nunique().eq(1).all(),
               f"{channel}: a household appears in more than one test fold")

        sizes: dict[int, int] = {}
        for fold in expected_folds:
            rows = pivot.loc[pivot["fold"] == fold]
            recorded = int(fold_lookup.loc[(channel, fold), "scored_heldout_households"])
            recorded_train_rows = int(fold_lookup.loc[(channel, fold), "training_rows"])
            _check(len(rows) == recorded, f"{channel}/{fold}: scored household count mismatch")
            _check((cm.loc[cm["fold"] == fold, "training_rows_in_channel"].astype(int) == recorded_train_rows).all(),
                   f"{channel}/{fold}: training row count mismatch")
            sizes[fold] = len(rows)
        _check(tuple(sizes[fold] for fold in expected_folds) == FOLD_COUNTS,
               f"{channel}: fixed fold score counts differ from {FOLD_COUNTS}")
        fold_sizes[channel] = sizes
        household_fold_maps[channel] = {
            row.household_id: int(row.fold) for row in pivot[["household_id", "fold"]].itertuples(index=False)
        }
        all_pivots[channel] = pivot

    _check(household_fold_maps[CHANNELS[0]] == household_fold_maps[CHANNELS[1]],
           "Household-to-fold assignment differs between channels")

    # The RNG draw order is fixed: channel order, ascending fold; each household
    # draw is shared by the two baselines within a channel.
    rng = np.random.default_rng(seed)
    draws: dict[str, dict[int, np.ndarray]] = {}
    for channel in CHANNELS:
        draws[channel] = {}
        for fold in range(1, 6):
            count = fold_sizes[channel][fold]
            draws[channel][fold] = rng.integers(0, count, size=(n_boot, count), endpoint=False)

    results: list[dict[str, Any]] = []
    for channel in CHANNELS:
        pivot = all_pivots[channel]
        for baseline in BASELINES:
            difference = (pivot[baseline] - pivot[MODEL]).to_numpy(dtype=np.float64)
            baseline_mae = pivot[baseline].to_numpy(dtype=np.float64)
            model_mae = pivot[MODEL].to_numpy(dtype=np.float64)
            mean_baseline_mae = float(baseline_mae.mean())
            _check(mean_baseline_mae > 0, f"{channel}/{baseline}: baseline MAE mean must be positive for descriptive relative improvement")
            boot_sum = np.zeros(n_boot, dtype=np.float64)
            for fold in range(1, 6):
                mask = pivot["fold"].to_numpy(dtype=int) == fold
                fold_differences = difference[mask]
                boot_sum += fold_differences[draws[channel][fold]].sum(axis=1)
            bootstrap_difference = boot_sum / N_HOMES
            low_q = (FAMILYWISE_ALPHA / (2 * FAMILY_SIZE)) * 100
            high_q = (1 - FAMILYWISE_ALPHA / (2 * FAMILY_SIZE)) * 100
            point = float(difference.mean())
            mean_model_mae = float(model_mae.mean())
            relative_improvement = float(point / mean_baseline_mae * 100)
            intervals = np.percentile(bootstrap_difference, [2.5, 97.5, low_q, high_q])
            _check(
                np.isfinite([point, mean_baseline_mae, mean_model_mae, relative_improvement, *intervals]).all(),
                f"{channel}/{baseline}: derived bootstrap summary contains non-finite values",
            )
            results.append({
                "channel": channel,
                "baseline": baseline,
                "n_households": N_HOMES,
                "mean_model_mae_w": mean_model_mae,
                "mean_baseline_mae_w": mean_baseline_mae,
                "mean_paired_mae_difference_baseline_minus_model_w": point,
                "unadjusted_95pct_ci_low_w": float(intervals[0]),
                "unadjusted_95pct_ci_high_w": float(intervals[1]),
                "bonferroni_simultaneous_95pct_fwer_ci_low_w": float(intervals[2]),
                "bonferroni_simultaneous_95pct_fwer_ci_high_w": float(intervals[3]),
                "descriptive_relative_mae_improvement_pct_no_ci": relative_improvement,
                "household_model_wins": int((difference > 0).sum()),
                "household_ties": int((difference == 0).sum()),
                "household_model_losses": int((difference < 0).sum()),
                "bootstrap_resamples": n_boot,
                "seed": seed,
                "family_size": FAMILY_SIZE,
                "resampling_unit": "household, stratified within fixed held-out fold",
                "uncertainty_scope": "conditional on five fitted fold models and fixed fold assignment; excludes refit and fold-selection uncertainty",
            })

    result_frame = pd.DataFrame(results)
    reference_check = {"available": reference is not None, "matched": None, "max_abs_difference_w": None}
    if reference is not None:
        reference_check = _validate_reference_table(reference, results, n_boot=n_boot, seed=seed)

    checks = {
        "status": "passed",
        "channels": list(CHANNELS),
        "models": ["persistence", "previous_24h", MODEL],
        "households_paired_per_channel": N_HOMES,
        "scored_households_by_fold": list(FOLD_COUNTS),
        "fold_assignment_same_for_both_channels": True,
        "all_methods_share_per_household_score_mask": True,
        "no_household_id_is_written_to_aggregate_outputs": True,
        "bootstrap_resamples": n_boot,
        "seed": seed,
        "family_size": FAMILY_SIZE,
        "familywise_alpha": FAMILYWISE_ALPHA,
        "reference_check": reference_check,
        "checks": [
            "Input columns and non-null values verified.",
            "No duplicate fold/channel/household/model score rows.",
            "Every channel has 34 paired households across the three methods.",
            "Each household belongs to exactly one of five fixed folds; both channels share the same fold assignment.",
            "Observed test-row counts and training-row counts align across methods for each home.",
            "Per-fold scored counts equal 8, 8, 7, 6, and 5.",
            "Whole households, not time rows, are resampled within folds.",
            "Bonferroni intervals use central 98.75% percentile bounds for four prespecified contrasts.",
            "Relative MAE changes are descriptive point estimates only; no relative-improvement CI is reported.",
        ],
    }
    return result_frame, checks


def _write_outputs(
    result: pd.DataFrame,
    checks: dict[str, Any],
    *,
    input_provenance: list[dict[str, Any]],
    output_dir: Path,
    n_boot: int,
    seed: int,
) -> None:
    with staged_output_directory(output_dir, label="bootstrap run output") as stage_dir:
        result_path = stage_dir / "wpuq_heldout_bootstrap_contrasts.csv"
        report_path = stage_dir / "wpuq_heldout_bootstrap_report.md"
        validation_path = stage_dir / "validation.json"
        manifest_path = stage_dir / "run_manifest.json"
        ensure_regular_output_paths(
            (result_path, report_path, validation_path, manifest_path),
            label="bootstrap output file",
        )

        with open_private_output(result_path, label="aggregate bootstrap output", exclusive=True) as stream:
            result.to_csv(stream, index=False, float_format="%.10f")
        rows = [
            "# WPuQ 2019 household-held-out bootstrap",
            "",
            "Positive values (baseline MAE minus pooled-model MAE) favor the pooled model. Scores are macro-averaged equally across 34 paired homes.",
            "",
            "| Channel | Baseline | Mean difference (W) | Bonferroni simultaneous 95% CI (W) | Descriptive relative reduction (no CI) | Wins / ties / losses |",
            "|---|---|---:|---:|---:|---:|",
        ]
        for row in result.to_dict(orient="records"):
            rows.append(
                f"| {row['channel']} | {row['baseline']} | {row['mean_paired_mae_difference_baseline_minus_model_w']:.2f} | "
                f"[{row['bonferroni_simultaneous_95pct_fwer_ci_low_w']:.2f}, "
                f"{row['bonferroni_simultaneous_95pct_fwer_ci_high_w']:.2f}] | "
                f"{row['descriptive_relative_mae_improvement_pct_no_ci']:.2f}% | "
                f"{row['household_model_wins']} / {row['household_ties']} / {row['household_model_losses']} |"
            )
        rows.extend([
            "",
            "The family consists of four two-sided contrasts: two baselines (`persistence`, `previous_24h`) by two channels (`household`, `heat_pump`). Bonferroni adjustment targets 5% familywise error with central 98.75% bootstrap percentile intervals (0.625th and 99.375th percentiles). Percentile-bootstrap coverage remains approximate.",
            "",
            "The bootstrap quantifies household-sampling uncertainty conditional on five already-fitted fold models and the fixed fold assignment. It does not include model-refit, fold-selection, site, or year uncertainty. This is not a zero-history cold-start test or independent-dataset validation.",
            "",
            "Only aggregate rows are written. Source score files remain local to the reproduction run; this package does not include per-home scores, fold rosters, prediction rows, or raw sensor readings.",
            "",
        ])
        with open_private_output(report_path, label="bootstrap report output", exclusive=True) as stream:
            stream.write("\n".join(rows))
        with open_private_output(validation_path, label="bootstrap validation output", exclusive=True) as stream:
            stream.write(json.dumps(checks, indent=2, sort_keys=True) + "\n")

        numpy_version = np.__version__
        pandas_version = pd.__version__
        output_files = [result_path, report_path, validation_path]
        manifest = {
            "run_id": "wpuq-2019-household-heldout-bootstrap-20261203",
            "analysis": "Paired, fold-stratified household bootstrap of the WPuQ 2019 five-fold held-out-home benchmark",
            "created_utc": pd.Timestamp.now(tz="UTC").isoformat(),
            "settings": {
                "bootstrap_resamples": n_boot,
                "seed": seed,
                "fold_scored_household_counts": list(FOLD_COUNTS),
                "family_size": FAMILY_SIZE,
                "familywise_alpha": FAMILYWISE_ALPHA,
                "per_contrast_interval": "central 98.75% percentile interval",
                "percentiles": [0.625, 99.375],
                "resampling_unit": "whole household, stratified within fixed fold",
            },
            "software": {"python": platform.python_version(), "numpy": numpy_version, "pandas": pandas_version},
            "inputs": input_provenance,
            "script": {"filename": Path(__file__).name, "sha256": sha256(Path(__file__))},
            "outputs": [
                {"filename": path.name, "bytes": path.stat().st_size, "sha256": sha256(path)}
                for path in output_files
            ],
            "scope_limit": "Conditional on five fitted fold models and fixed fold assignments; no model refit or fold selection uncertainty.",
        }
        with open_private_output(manifest_path, label="bootstrap run manifest output", exclusive=True) as stream:
            stream.write(json.dumps(manifest, indent=2, sort_keys=True) + "\n")


def validate_run_paths(metrics_path: Path, folds_path: Path, output_dir: Path) -> tuple[Path, Path, Path]:
    """Keep per-household inputs and run outputs outside the shareable package."""
    return (
        require_outside_package(ROOT, metrics_path, label="household-level metrics input"),
        require_outside_package(ROOT, folds_path, label="household fold-summary input"),
        require_outside_package(ROOT, output_dir, label="bootstrap run output"),
    )


def validate_reference_path(path: Path, *, package_root: Path = ROOT) -> Path:
    """Accept only the allowlisted bundled aggregate reference or a private external file."""
    root = Path(package_root).resolve(strict=True)
    candidate = Path(os.path.abspath(path if path.is_absolute() else Path.cwd() / path))
    approved = root / APPROVED_REFERENCE
    if candidate == approved:
        return require_approved_package_file(
            root, candidate, relative_path=APPROVED_REFERENCE.as_posix(), label="bootstrap aggregate reference"
        )
    if candidate == root or root in candidate.parents:
        raise ValueError(
            "bootstrap aggregate reference inside the package must be the approved package file "
            f"({APPROVED_REFERENCE.as_posix()})"
        )
    outside = require_outside_package(root, candidate, label="bootstrap aggregate reference")
    return require_existing_regular_file(outside, label="bootstrap aggregate reference")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--metrics", type=Path, required=True, help="per-household metrics CSV from the core benchmark")
    parser.add_argument("--folds", type=Path, required=True, help="fold summary CSV from the core benchmark")
    parser.add_argument("--reference", type=Path, default=ROOT / "reference" / "wpuq_heldout_bootstrap_reference.csv")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--bootstrap-resamples", type=int, default=50_000)
    parser.add_argument("--seed", type=int, default=20261203)
    args = parser.parse_args()
    metrics_path, folds_path, output_dir = validate_run_paths(args.metrics, args.folds, args.output_dir)
    reference_path = validate_reference_path(args.reference)
    with ExitStack() as stack:
        metrics_stream = stack.enter_context(snapshot_regular_input(
            metrics_path,
            label="household-level metrics input",
            package_root=ROOT,
            allow_external_hardlinks=True,
            max_bytes=MAX_BOOTSTRAP_INPUT_BYTES,
        ))
        folds_stream = stack.enter_context(snapshot_regular_input(
            folds_path,
            label="household fold-summary input",
            package_root=ROOT,
            allow_external_hardlinks=True,
            max_bytes=MAX_BOOTSTRAP_INPUT_BYTES,
        ))
        reference_kwargs: dict[str, Any] = {
            "label": "bootstrap aggregate reference",
            "max_bytes": MAX_BOOTSTRAP_INPUT_BYTES,
        }
        if reference_path != ROOT / APPROVED_REFERENCE:
            reference_kwargs.update(package_root=ROOT, allow_external_hardlinks=True)
        reference_stream = stack.enter_context(snapshot_regular_input(reference_path, **reference_kwargs))
        input_provenance = [
            _stream_provenance(metrics_path, metrics_stream),
            _stream_provenance(folds_path, folds_stream),
            _stream_provenance(reference_path, reference_stream),
        ]
        _validate_bounded_csv(
            metrics_stream,
            label="household-level metrics input",
            expected_columns=METRICS_CSV_COLUMNS,
            expected_rows=N_HOMES * len(CHANNELS) * len(EXPECTED_MODELS),
        )
        _validate_bounded_csv(
            folds_stream,
            label="household fold-summary input",
            expected_columns=FOLDS_CSV_COLUMNS,
            expected_rows=len(CHANNELS) * 5,
        )
        _validate_bounded_csv(
            reference_stream,
            label="bootstrap aggregate reference",
            expected_columns=REFERENCE_COLUMNS,
            expected_rows=FAMILY_SIZE,
            ordered_columns=False,
        )
        metrics = pd.read_csv(metrics_stream)
        folds = pd.read_csv(folds_stream)
        reference = pd.read_csv(reference_stream)
    result, checks = reproduce(
        metrics,
        folds,
        n_boot=args.bootstrap_resamples,
        seed=args.seed,
        reference=reference,
    )
    _write_outputs(
        result,
        checks,
        input_provenance=input_provenance,
        output_dir=output_dir,
        n_boot=args.bootstrap_resamples,
        seed=args.seed,
    )
    print(json.dumps({"status": checks["status"], "contrasts": len(result), "reference_check": checks["reference_check"]}, indent=2))


if __name__ == "__main__":
    main()
