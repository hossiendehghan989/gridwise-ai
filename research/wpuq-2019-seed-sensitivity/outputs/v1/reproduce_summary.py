#!/usr/bin/env python3
"""Recompute released household summaries and bootstrap intervals (not model fits)."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

MODELS = ["xgboost_pooled_temporal", "lightgbm_pooled_temporal", "persistence"]
METRICS = ["mae_w", "rmse_w", "bias_w"]
COMPARISONS = [
    ("persistence", "xgboost_pooled_temporal"),
    ("persistence", "lightgbm_pooled_temporal"),
    ("lightgbm_pooled_temporal", "xgboost_pooled_temporal"),
]
BOOTSTRAP_REPLICATES = 50_000
BOOTSTRAP_SEED = 20261205
TOLERANCE = 1e-5


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def require_close(label: str, actual: float, expected: float) -> None:
    if not np.isclose(actual, expected, rtol=0.0, atol=TOLERANCE):
        raise AssertionError(f"{label}: expected {expected:.10f}, got {actual:.10f}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--artifacts-dir",
        type=Path,
        default=Path(__file__).resolve().parent,
        help="directory containing manifest.json and the released CSV files",
    )
    args = parser.parse_args()
    root = args.artifacts_dir.resolve()

    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    per_home_path = root / "per_home_all_seed_summary.csv"
    expected_bootstrap_path = root / "household_cluster_bootstrap.csv"
    expected_contrasts_path = root / "paired_mae_contrasts.csv"
    for path in (per_home_path, expected_bootstrap_path, expected_contrasts_path):
        relative = f"outputs/v1/{path.name}"
        expected_hash = manifest["released_files"][relative]["sha256"]
        actual_hash = sha256(path)
        if actual_hash != expected_hash:
            raise AssertionError(f"SHA-256 mismatch for {path.name}: {actual_hash}")

    homes = pd.read_csv(per_home_path)
    if set(homes["model"].astype(str)) != set(MODELS):
        raise AssertionError("Unexpected model set in per_home_all_seed_summary.csv")
    household_ids = sorted(homes["household_id"].astype(str).unique())
    if len(household_ids) != 34 or homes.duplicated(["household_id", "model"]).any():
        raise AssertionError("Expected one complete row per model for each of 34 households")
    if not (homes["repeats_scored"].astype(int) == 20).all():
        raise AssertionError("Expected every released household score to average 20 partitions")
    if not (homes["fit_seeds_scored"].astype(int) == 2).all():
        raise AssertionError("Expected every released household score to average two fit seeds")

    summary = pd.read_csv(root / "summary_metrics.csv").set_index("model")
    for metric in METRICS:
        means = homes.groupby("model")[metric].mean()
        column = {"mae_w": "macro_mean_mae_w", "rmse_w": "macro_mean_rmse_w", "bias_w": "macro_mean_bias_w"}[metric]
        for model in MODELS:
            require_close(f"{model} {metric} mean", float(means[model]), float(summary.loc[model, column]))

    expected_bootstrap = pd.read_csv(expected_bootstrap_path).set_index(["metric", "model"])
    expected_contrasts = pd.read_csv(expected_contrasts_path).set_index(["reference_model", "candidate_model"])
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    n = len(household_ids)
    draws = rng.integers(0, n, size=(BOOTSTRAP_REPLICATES, n), endpoint=False)
    positions = {model: index for index, model in enumerate(MODELS)}
    checked_intervals = 0
    checked_contrasts = 0

    for metric in METRICS:
        pivot = homes.pivot(index="household_id", columns="model", values=metric).reindex(
            index=household_ids, columns=MODELS
        )
        matrix = pivot.to_numpy(dtype=float)
        if not np.isfinite(matrix).all():
            raise AssertionError(f"Non-finite values in household {metric} matrix")
        sampled = matrix[draws].mean(axis=1)
        for index, model in enumerate(MODELS):
            row = expected_bootstrap.loc[(metric, model)]
            require_close(f"{model} {metric} estimate", float(matrix[:, index].mean()), float(row["point_estimate"]))
            require_close(f"{model} {metric} CI low", float(np.quantile(sampled[:, index], 0.025)), float(row["ci95_low"]))
            require_close(f"{model} {metric} CI high", float(np.quantile(sampled[:, index], 0.975)), float(row["ci95_high"]))
            checked_intervals += 1

        if metric == "mae_w":
            tail = 0.05 / (2 * len(COMPARISONS))
            for reference, candidate in COMPARISONS:
                row = expected_contrasts.loc[(reference, candidate)]
                gain = matrix[:, positions[reference]] - matrix[:, positions[candidate]]
                sampled_gain = gain[draws].mean(axis=1)
                require_close(f"{reference}->{candidate} mean gain", float(gain.mean()), float(row["mean_gain_w"]))
                require_close(f"{reference}->{candidate} paired CI low", float(np.quantile(sampled_gain, 0.025)), float(row["ci95_gain_low_w"]))
                require_close(f"{reference}->{candidate} paired CI high", float(np.quantile(sampled_gain, 0.975)), float(row["ci95_gain_high_w"]))
                require_close(
                    f"{reference}->{candidate} Bonferroni low",
                    float(np.quantile(sampled_gain, tail)),
                    float(row["bonferroni_95_simultaneous_low_w"]),
                )
                require_close(
                    f"{reference}->{candidate} Bonferroni high",
                    float(np.quantile(sampled_gain, 1 - tail)),
                    float(row["bonferroni_95_simultaneous_high_w"]),
                )
                checked_contrasts += 1

    print(
        "PASS: verified release-file hashes; recomputed equal-household means, "
        f"{checked_intervals} household-bootstrap intervals and {checked_contrasts} paired MAE contrasts "
        f"from {len(household_ids)} homes ({BOOTSTRAP_REPLICATES:,} draws, seed {BOOTSTRAP_SEED})."
    )
    print("Scope: summary/statistical reproduction only; forecasting models were not refit.")


if __name__ == "__main__":
    main()
