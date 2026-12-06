#!/usr/bin/env python3
"""Reproduce the four WPuQ held-out household-bootstrap contrasts.

The script consumes the per-household metrics and fold summary produced by
scripts/wpuq_household_heldout.py. It resamples whole households within their
fixed held-out folds and writes aggregate outputs only; household identifiers
are never copied to its outputs.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
CHANNELS = ("household", "heat_pump")
BASELINES = ("persistence", "previous_24h")
MODEL = "pooled_lag_calendar"
EXPECTED_MODELS = {MODEL, *BASELINES}
FOLD_COUNTS = (8, 8, 7, 6, 5)
N_HOMES = sum(FOLD_COUNTS)
FAMILY_SIZE = len(CHANNELS) * len(BASELINES)
FAMILYWISE_ALPHA = 0.05


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _check(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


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
    metrics["fold"] = pd.to_numeric(metrics["fold"], errors="raise").astype(int)
    folds["fold"] = pd.to_numeric(folds["fold"], errors="raise").astype(int)
    numeric_metrics = ["test_observations", "training_rows_in_channel", "mae_w"]
    for column in numeric_metrics:
        metrics[column] = pd.to_numeric(metrics[column], errors="raise")
    for column in ("scored_heldout_households", "training_rows"):
        folds[column] = pd.to_numeric(folds[column], errors="raise").astype(int)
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
            str(row.household_id): int(row.fold) for row in pivot[["household_id", "fold"]].itertuples(index=False)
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
            boot_sum = np.zeros(n_boot, dtype=np.float64)
            for fold in range(1, 6):
                mask = pivot["fold"].to_numpy(dtype=int) == fold
                fold_differences = difference[mask]
                boot_sum += fold_differences[draws[channel][fold]].sum(axis=1)
            bootstrap_difference = boot_sum / N_HOMES
            low_q = (FAMILYWISE_ALPHA / (2 * FAMILY_SIZE)) * 100
            high_q = (1 - FAMILYWISE_ALPHA / (2 * FAMILY_SIZE)) * 100
            point = float(difference.mean())
            results.append({
                "channel": channel,
                "baseline": baseline,
                "n_households": N_HOMES,
                "mean_model_mae_w": float(model_mae.mean()),
                "mean_baseline_mae_w": float(baseline_mae.mean()),
                "mean_paired_mae_difference_baseline_minus_model_w": point,
                "unadjusted_95pct_ci_low_w": float(np.percentile(bootstrap_difference, 2.5)),
                "unadjusted_95pct_ci_high_w": float(np.percentile(bootstrap_difference, 97.5)),
                "bonferroni_simultaneous_95pct_fwer_ci_low_w": float(np.percentile(bootstrap_difference, low_q)),
                "bonferroni_simultaneous_95pct_fwer_ci_high_w": float(np.percentile(bootstrap_difference, high_q)),
                "descriptive_relative_mae_improvement_pct_no_ci": float(point / baseline_mae.mean() * 100),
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
        needed = {
            "channel", "baseline", "mean_paired_mae_difference_baseline_minus_model_w",
            "bonferroni_simultaneous_95pct_fwer_ci_low_w",
            "bonferroni_simultaneous_95pct_fwer_ci_high_w",
        }
        _check(needed <= set(reference.columns), f"Reference missing columns: {sorted(needed - set(reference.columns))}")
        ref = reference.set_index(["channel", "baseline"])
        max_abs = 0.0
        for result in results:
            key = (result["channel"], result["baseline"])
            _check(key in ref.index, f"Reference missing contrast {key}")
            for field in (
                "mean_paired_mae_difference_baseline_minus_model_w",
                "bonferroni_simultaneous_95pct_fwer_ci_low_w",
                "bonferroni_simultaneous_95pct_fwer_ci_high_w",
            ):
                delta = abs(float(result[field]) - float(ref.loc[key, field]))
                max_abs = max(max_abs, delta)
                _check(delta <= 2e-9, f"{key}: {field} differs from reference by {delta:g} W")
        reference_check = {"available": True, "matched": True, "max_abs_difference_w": max_abs}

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
    metrics_path: Path,
    folds_path: Path,
    reference_path: Path | None,
    output_dir: Path,
    n_boot: int,
    seed: int,
) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    result_path = output_dir / "wpuq_heldout_bootstrap_contrasts.csv"
    report_path = output_dir / "wpuq_heldout_bootstrap_report.md"
    validation_path = output_dir / "validation.json"
    manifest_path = output_dir / "run_manifest.json"

    result.to_csv(result_path, index=False, float_format="%.10f")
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
    report_path.write_text("\n".join(rows), encoding="utf-8")
    validation_path.write_text(json.dumps(checks, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    input_files = [metrics_path, folds_path]
    if reference_path is not None:
        input_files.append(reference_path)
    try:
        import numpy as np
        numpy_version = np.__version__
    except Exception:  # pragma: no cover
        numpy_version = "unknown"
    try:
        pandas_version = pd.__version__
    except Exception:  # pragma: no cover
        pandas_version = "unknown"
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
        "inputs": [
            {"filename": path.name, "bytes": path.stat().st_size, "sha256": sha256(path)}
            for path in input_files
        ],
        "script": {"filename": Path(__file__).name, "sha256": sha256(Path(__file__))},
        "outputs": [
            {"filename": path.name, "bytes": path.stat().st_size, "sha256": sha256(path)}
            for path in output_files
        ],
        "scope_limit": "Conditional on five fitted fold models and fixed fold assignments; no model refit or fold selection uncertainty.",
    }
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--metrics", type=Path, required=True, help="per-household metrics CSV from the core benchmark")
    parser.add_argument("--folds", type=Path, required=True, help="fold summary CSV from the core benchmark")
    parser.add_argument("--reference", type=Path, default=ROOT / "reference" / "wpuq_heldout_bootstrap_reference.csv")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--bootstrap-resamples", type=int, default=50_000)
    parser.add_argument("--seed", type=int, default=20261203)
    args = parser.parse_args()
    for path in (args.metrics, args.folds, args.reference):
        if not path.is_file():
            raise FileNotFoundError(f"Required input file not found: {path}")
    result, checks = reproduce(
        pd.read_csv(args.metrics),
        pd.read_csv(args.folds),
        n_boot=args.bootstrap_resamples,
        seed=args.seed,
        reference=pd.read_csv(args.reference),
    )
    _write_outputs(
        result,
        checks,
        metrics_path=args.metrics,
        folds_path=args.folds,
        reference_path=args.reference,
        output_dir=args.output_dir,
        n_boot=args.bootstrap_resamples,
        seed=args.seed,
    )
    print(json.dumps({"status": checks["status"], "contrasts": len(result), "reference_check": checks["reference_check"]}, indent=2))


if __name__ == "__main__":
    main()
