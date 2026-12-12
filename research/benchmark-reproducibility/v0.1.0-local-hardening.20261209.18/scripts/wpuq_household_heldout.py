"""Run a reproducible WPuQ household-held-out generalization benchmark.

Every household is assigned to exactly one deterministic group fold. For each
fold and channel, the pooled model is fit only on the pre-cutoff rows of homes
outside that fold, then evaluated on the post-cutoff rows of held-out homes.
Forecast rows use observed target-home lag features (one-step rolling); this is
not a zero-observation cold-start experiment.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from importlib.metadata import version
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error
from sklearn.model_selection import KFold, StratifiedKFold

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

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
from src.provenance import WPUQ_HELDOUT_SOURCE_FILES, source_provenance
from src.wpuq_dataset import (
    DAILY_LAG_PERIODS,
    DEFAULT_HOUR_ENCODING,
    EXPECTED_CADENCE_SECONDS,
    SUPPORTED_HOUR_ENCODINGS,
    _features_for_group,
    load_wpuq_panel,
    panel_quality,
    validate_wpuq_panel,
)

FEATURE_COLUMNS = [
    "lag_1_w", "lag_4_w", "lag_96_w", "rolling_4_w",
    "hour_sin", "hour_cos", "weekday_sin", "weekday_cos", "month",
]
MODEL_NAME = "pooled_lag_calendar"
BASELINES = ("persistence", "previous_24h")
EXPECTED_SCORED_HOUSEHOLDS = {"household": 34, "heat_pump": 34}
DEFAULT_CUTOFF_UTC = pd.Timestamp("2019-10-20T00:00:00Z")


def _verify_source_file(stream: Any) -> dict[str, Any]:
    md5 = hashlib.md5()
    sha256 = hashlib.sha256()
    size = 0
    stream.seek(0)
    for block in iter(lambda: stream.read(8 * 1024 * 1024), b""):
        size += len(block)
        md5.update(block)
        sha256.update(block)
    stream.seek(0)
    if (
        size != EXPECTED_BYTES
        or md5.hexdigest() != EXPECTED_MD5
        or sha256.hexdigest() != EXPECTED_SHA256
    ):
        raise ValueError(
            "WPuQ source file failed the Zenodo integrity check: "
            f"bytes={size}, md5={md5.hexdigest()}, sha256={sha256.hexdigest()}; "
            f"expected bytes={EXPECTED_BYTES}, md5={EXPECTED_MD5}, "
            f"sha256={EXPECTED_SHA256}. Run `python download_wpuq.py` again."
        )
    return {"bytes": size, "md5": md5.hexdigest(), "sha256": sha256.hexdigest()}


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(8 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _public_git_revision(value: Any) -> dict[str, Any]:
    """Return only path-free Git identity fields for a run manifest."""
    if not isinstance(value, dict):
        raise TypeError("Git provenance must be a mapping")
    available = value.get("git_available")
    dirty = value.get("working_tree_dirty")
    commit = value.get("git_commit")
    tree = value.get("git_commit_tree")
    return {
        "git_available": available if isinstance(available, bool) else None,
        "git_commit": commit if isinstance(commit, str) and re.fullmatch(r"[0-9a-f]{40,64}", commit) else None,
        "git_commit_tree": tree if isinstance(tree, str) and re.fullmatch(r"[0-9a-f]{40,64}", tree) else None,
        "working_tree_dirty": dirty if isinstance(dirty, bool) else None,
    }


def _validate_panel(
    panel: pd.DataFrame,
    test_fraction: float,
    folds: int,
    cutoff_utc: str | pd.Timestamp = DEFAULT_CUTOFF_UTC,
) -> tuple[pd.DataFrame, pd.DatetimeIndex, pd.Timestamp]:
    panel = validate_wpuq_panel(panel)
    try:
        fraction = float(test_fraction)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("test_fraction must be between zero and one") from exc
    if not np.isfinite(fraction) or not 0 < fraction < 1:
        raise ValueError("test_fraction must be between zero and one")
    if fraction != 0.2:
        raise ValueError("This benchmark uses a fixed UTC cutoff; test_fraction is retained only at 0.2")
    if isinstance(folds, bool) or int(folds) != folds or folds < 2:
        raise ValueError("folds must be an integer of at least two")
    try:
        cutoff = pd.Timestamp(cutoff_utc)
    except (TypeError, ValueError) as exc:
        raise ValueError("cutoff_utc must be a valid UTC timestamp") from exc
    if cutoff.tzinfo is None:
        cutoff = cutoff.tz_localize("UTC")
    else:
        cutoff = cutoff.tz_convert("UTC")
    if cutoff.minute % 15 or cutoff.second or cutoff.microsecond:
        raise ValueError("cutoff_utc must align to the UTC 15-minute grid")

    household_table = panel[["household_id", "pv_category"]].drop_duplicates()
    if household_table["household_id"].duplicated().any():
        raise ValueError("Each household_id must map to exactly one PV category")
    household_table = household_table.sort_values("household_id").reset_index(drop=True)
    if folds > len(household_table):
        raise ValueError(f"folds ({folds}) cannot exceed the household count ({len(household_table)})")

    grid_start = panel["timestamp_utc"].min().floor("15min")
    grid_end = panel["timestamp_utc"].max().floor("15min")
    global_index = pd.date_range(grid_start, grid_end, freq="15min", tz="UTC")
    if len(global_index) < 2 * 96:
        raise ValueError("Not enough 15-minute observations for a daily-lag evaluation")
    if cutoff <= global_index[0] or cutoff > global_index[-1]:
        raise ValueError("cutoff_utc must leave both training and test observations in the panel")
    return household_table, global_index, cutoff


def _household_folds(
    household_table: pd.DataFrame, folds: int, random_state: int
) -> tuple[list[tuple[np.ndarray, np.ndarray]], str]:
    ids = household_table["household_id"].to_numpy()
    categories = household_table["pv_category"].astype(str).to_numpy()
    counts = pd.Series(categories).value_counts()
    if len(counts) > 1 and int(counts.min()) >= folds:
        splitter = StratifiedKFold(n_splits=folds, shuffle=True, random_state=random_state)
        pairs = list(splitter.split(ids, categories))
        strategy = "StratifiedKFold by pv_category"
    else:
        splitter = KFold(n_splits=folds, shuffle=True, random_state=random_state)
        pairs = list(splitter.split(ids))
        strategy = "KFold (PV stratification unavailable at requested fold count)"
    return pairs, strategy


def benchmark_household_heldout_panel(
    panel: pd.DataFrame,
    test_fraction: float = 0.2,
    folds: int = 5,
    random_state: int = 42,
    cutoff_utc: str | pd.Timestamp = DEFAULT_CUTOFF_UTC,
    hour_encoding: str = DEFAULT_HOUR_ENCODING,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    """Score unseen-in-training households with a chronological future block.

    The model is not trained on any row from a held-out household. For test
    predictions, lag features use the held-out household's observed history,
    including newly observed values within the test block (rolling one-step
    evaluation). Metrics are macro-averaged over scored households.
    """
    if hour_encoding not in SUPPORTED_HOUR_ENCODINGS:
        raise ValueError(f"hour_encoding must be one of {SUPPORTED_HOUR_ENCODINGS}")
    household_table, global_index, cutoff = _validate_panel(panel, test_fraction, folds, cutoff_utc)
    fold_pairs, fold_strategy = _household_folds(household_table, folds, random_state)

    feature_frames: dict[str, dict[str, tuple[str, pd.DataFrame]]] = {}
    for (household_id, channel), group in panel.groupby(["household_id", "channel"], sort=True):
        channel = str(channel)
        feature_frames.setdefault(channel, {})[str(household_id)] = (
            str(group["pv_category"].iloc[0]), _features_for_group(group, global_index, hour_encoding)
        )
    channels = sorted(feature_frames)
    if not channels:
        raise ValueError("No channels are available in the WPuQ panel")

    result_rows: list[dict[str, Any]] = []
    fold_rows: list[dict[str, Any]] = []
    fold_details: list[dict[str, Any]] = []
    all_household_ids = household_table["household_id"].astype(str).tolist()
    for fold_number, (train_positions, heldout_positions) in enumerate(fold_pairs, start=1):
        train_ids = sorted(household_table.iloc[train_positions]["household_id"].astype(str).tolist())
        heldout_ids = sorted(household_table.iloc[heldout_positions]["household_id"].astype(str).tolist())
        if set(train_ids).intersection(heldout_ids):
            raise AssertionError("Household leakage: train and held-out household IDs overlap")
        if sorted(train_ids + heldout_ids) != all_household_ids:
            raise AssertionError("Fold does not partition the full household set")

        fold_detail: dict[str, Any] = {
            "fold": fold_number,
            "train_household_ids": train_ids,
            "heldout_household_ids": heldout_ids,
            "channel_training_households": {},
            "channel_scored_households": {},
        }
        for channel in channels:
            groups = feature_frames[channel]
            train_frames = []
            contributing_train_ids = []
            for household_id in train_ids:
                if household_id not in groups:
                    continue
                _, frame = groups[household_id]
                train = frame.loc[frame.index < cutoff].dropna(subset=["target_w", *FEATURE_COLUMNS])
                if not train.empty:
                    train_frames.append(train)
                    contributing_train_ids.append(household_id)
            if not train_frames:
                raise ValueError(f"No training data remain for channel {channel}, fold {fold_number}")
            training = pd.concat(train_frames, axis=0)
            model = HistGradientBoostingRegressor(
                max_iter=100,
                learning_rate=0.08,
                max_leaf_nodes=15,
                l2_regularization=1.0,
                early_stopping=False,
                random_state=42,
            )
            model.fit(training[FEATURE_COLUMNS], training["target_w"])

            scored_households = 0
            for household_id in heldout_ids:
                if household_id not in groups:
                    continue
                pv_category, frame = groups[household_id]
                test = frame.loc[frame.index >= cutoff].dropna(
                    subset=["target_w", "lag_1_w", "lag_96_w", *FEATURE_COLUMNS]
                )
                if test.empty:
                    continue
                actual = test["target_w"].to_numpy(dtype=float)
                predictions = {
                    "persistence": test["lag_1_w"].to_numpy(dtype=float),
                    "previous_24h": test["lag_96_w"].to_numpy(dtype=float),
                    MODEL_NAME: model.predict(test[FEATURE_COLUMNS]).astype(float),
                }
                scored_households += 1
                for model_name, predicted in predictions.items():
                    result_rows.append({
                        "fold": fold_number,
                        "channel": channel,
                        "household_id": household_id,
                        "pv_category": pv_category,
                        "model": model_name,
                        "train_cutoff_utc": cutoff.isoformat(),
                        "test_start_utc": test.index.min().isoformat(),
                        "test_end_utc": test.index.max().isoformat(),
                        "test_observations": len(actual),
                        "training_households_in_channel": len(contributing_train_ids),
                        "training_rows_in_channel": len(training),
                        "mae_w": float(mean_absolute_error(actual, predicted)),
                        "rmse_w": float(mean_squared_error(actual, predicted) ** 0.5),
                        "bias_w": float(np.mean(predicted - actual)),
                    })
            fold_detail["channel_training_households"][channel] = {
                "count": len(contributing_train_ids),
                "ids": contributing_train_ids,
                "rows_before_cutoff": len(training),
            }
            fold_detail["channel_scored_households"][channel] = scored_households
            fold_rows.append({
                "fold": fold_number,
                "channel": channel,
                "training_households": len(contributing_train_ids),
                "heldout_households": len(heldout_ids),
                "scored_heldout_households": scored_households,
                "training_rows": len(training),
                "train_cutoff_utc": cutoff.isoformat(),
            })
        fold_details.append(fold_detail)

    metrics = pd.DataFrame(result_rows)
    if metrics.empty:
        raise ValueError("No held-out household/channel had enough valid test rows to score")
    summary_rows: list[dict[str, Any]] = []
    for channel, channel_rows in metrics.groupby("channel", sort=True):
        household_scores = channel_rows.pivot(index="household_id", columns="model", values="mae_w")
        for model_name, model_rows in channel_rows.groupby("model", sort=False):
            mae_values = model_rows["mae_w"]
            rmse_values = model_rows["rmse_w"]
            better_vs_persistence = int((household_scores[model_name] < household_scores["persistence"]).sum())
            better_vs_previous_24h = int((household_scores[model_name] < household_scores["previous_24h"]).sum())
            baseline_mean = float(household_scores["persistence"].mean())
            model_mean = float(mae_values.mean())
            summary_rows.append({
                "channel": channel,
                "model": model_name,
                "households_scored": int(model_rows["household_id"].nunique()),
                "macro_mean_household_mae_w": model_mean,
                "macro_median_household_mae_w": float(mae_values.median()),
                "macro_mean_household_rmse_w": float(rmse_values.mean()),
                "macro_median_household_rmse_w": float(rmse_values.median()),
                "households_better_than_persistence": better_vs_persistence,
                "households_better_than_previous_24h": better_vs_previous_24h,
                "mae_improvement_vs_persistence_pct": (
                    100 * (baseline_mean - model_mean) / baseline_mean if baseline_mean else np.nan
                ),
            })
    summary = pd.DataFrame(summary_rows)
    fold_table = pd.DataFrame(fold_rows)
    details = {
        "household_count": len(household_table),
        "households": all_household_ids,
        "channels": channels,
        "fold_strategy": fold_strategy,
        "fold_count": int(folds),
        "random_state": int(random_state),
        "test_fraction": float(test_fraction),
        "hour_encoding": hour_encoding,
        "hour_feature_semantics": (
            "integer local hour; all quarter-hour slots within an hour share calendar features"
            if hour_encoding == "hour_only"
            else "fractional local hour (hour + minute/60), preserving 15-minute slot distinctions"
        ),
        "cutoff_policy": "predeclared fixed UTC timestamp, independent of household timestamp extents",
        "grid_start_utc": global_index[0].isoformat(),
        "grid_end_utc": global_index[-1].isoformat(),
        "train_cutoff_utc": cutoff.isoformat(),
        "test_start_utc": cutoff.isoformat(),
        "folds": fold_details,
        "unseen_household_claim_scope": (
            "No held-out household rows are used to fit the model. Test predictions use observed lag features "
            "from that held-out household, including prior observations within the test block. This measures "
            "generalization to an unseen-in-training home given recent meter history, not zero-history cold start."
        ),
    }
    return metrics, summary, fold_table, details


def run(
    input_path: Path,
    output_dir: Path,
    test_fraction: float = 0.2,
    folds: int = 5,
    random_state: int = 42,
    cutoff_utc: str | pd.Timestamp = DEFAULT_CUTOFF_UTC,
    hour_encoding: str = DEFAULT_HOUR_ENCODING,
) -> dict[str, Any]:
    code_provenance = source_provenance(PROJECT_ROOT, WPUQ_HELDOUT_SOURCE_FILES)
    code_hashes = code_provenance["source_files_sha256"]
    input_path = require_outside_package(PROJECT_ROOT, input_path, label="WPuQ input file")
    output_dir = require_outside_package(PROJECT_ROOT, output_dir, label="household-level run output")
    with snapshot_regular_input(
        input_path,
        label="WPuQ input file",
        package_root=PROJECT_ROOT,
        allow_external_hardlinks=True,
        max_bytes=EXPECTED_BYTES,
        expected_sha256=EXPECTED_SHA256,
    ) as source_stream:
        source_hashes = _verify_source_file(source_stream)
        with open_wpuq_hdf5_handle(
            source_stream,
            expected_sha256=EXPECTED_SHA256,
        ) as hdf:
            structure_check = validate_wpuq_hdf5_structure(hdf)
            panel = load_wpuq_panel(hdf)
    quality = panel_quality(panel)
    if quality["off_15min_grid_timestamps"].sum() > 0:
        raise ValueError("The WPuQ file contains timestamps off the published 15-minute grid")
    metrics, summary, fold_table, details = benchmark_household_heldout_panel(
        panel,
        test_fraction=test_fraction,
        folds=folds,
        random_state=random_state,
        cutoff_utc=cutoff_utc,
        hour_encoding=hour_encoding,
    )
    scored_counts = {
        str(row.channel): int(row.households_scored)
        for row in summary[["channel", "households_scored"]].drop_duplicates().itertuples(index=False)
    }
    if scored_counts != EXPECTED_SCORED_HOUSEHOLDS:
        raise ValueError(
            "The fixed WPuQ protocol requires exactly 34 scored households per channel; "
            f"observed aggregate counts were {scored_counts}. Refusing to change the estimand silently."
        )

    published_output_dir = output_dir
    with staged_output_directory(output_dir, label="household-level run output") as output_dir:
        quality_path = output_dir / "wpuq_2019_household_heldout_quality.csv"
        metrics_path = output_dir / "wpuq_2019_household_heldout_metrics.csv"
        summary_path = output_dir / "wpuq_2019_household_heldout_summary.csv"
        folds_path = output_dir / "wpuq_2019_household_heldout_folds.csv"
        manifest_path = output_dir / "wpuq_2019_household_heldout_manifest.json"
        ensure_regular_output_paths(
            (quality_path, metrics_path, summary_path, folds_path, manifest_path),
            label="household-level output file",
        )
        with open_private_output(quality_path, label="quality output", exclusive=True) as stream:
            quality.to_csv(stream, index=False)
        with open_private_output(metrics_path, label="per-household metrics output", exclusive=True) as stream:
            metrics.to_csv(stream, index=False, float_format="%.8f")
        with open_private_output(summary_path, label="aggregate summary output", exclusive=True) as stream:
            summary.to_csv(stream, index=False, float_format="%.8f")
        with open_private_output(folds_path, label="fold summary output", exclusive=True) as stream:
            fold_table.to_csv(stream, index=False, float_format="%.8f")

        manifest = {
            "benchmark": "WPuQ 2019 household-grouped holdout with chronological future test block",
            "source_file": "WPuQ 2019 official 15-minute HDF5 release",
            "source_doi": "10.5281/zenodo.5642902",
            "source_license": "CC BY 4.0",
            "source_file_integrity": source_hashes,
            "software_versions": {
                "python": sys.version.split()[0],
                "numpy": version("numpy"),
                "pandas": version("pandas"),
                "scikit_learn": version("scikit-learn"),
                "h5py": version("h5py"),
            },
            "source_revision": _public_git_revision(code_provenance["source_revision"]),
            "code_sha256": code_provenance["source_files_sha256"],
            "source_bundle_sha256": code_provenance["source_bundle_sha256"],
            "input_structure_gate": {
                "script": "scripts/validate_wpuq_structure.py",
                "script_sha256": code_hashes["scripts/validate_wpuq_structure.py"],
                "result": structure_check,
            },
            "local_artifact_path_policy": {
                "script": "scripts/local_artifact_policy.py",
                "script_sha256": code_hashes["scripts/local_artifact_policy.py"],
            },
            "panel_rows": len(panel),
            "valid_source_rows": int(quality["valid_source_rows"].sum()),
            "missing_or_nan_source_rows": int(quality["source_rows"].sum() - quality["valid_source_rows"].sum()),
            "off_15min_grid_timestamps": int(quality["off_15min_grid_timestamps"].sum()),
            "target_unit": "W average active power per 15-minute interval",
            "lag_semantics": {
                "daily_lag_periods": DAILY_LAG_PERIODS,
                "cadence_minutes": EXPECTED_CADENCE_SECONDS // 60,
                "elapsed_minutes": DAILY_LAG_PERIODS * EXPECTED_CADENCE_SECONDS // 60,
                "feature": "lag_96_w",
                "timestamp_basis": "UTC regular grid; 96 rows equal 24 elapsed hours",
            },
            "pv_policy": "Use author-defined P_TOT for household loads; keep heat-pump channel separate.",
            "missing_data_policy": "No interpolation or upsampling; rows with unavailable target/features are excluded from fitting/scoring.",
            "split": details,
            "model": {
                "name": "HistGradientBoostingRegressor",
                "features": FEATURE_COLUMNS,
                "max_iter": 100,
                "learning_rate": 0.08,
                "max_leaf_nodes": 15,
                "l2_regularization": 1.0,
                "random_state": 42,
                "early_stopping": False,
                "fit_scope": "For each fold/channel, train only on non-held-out homes and timestamps before the shared cutoff.",
            },
            "baselines": {
                "persistence": "previous 15-minute observation (lag_1_w)",
                "previous_24h": f"same 15-minute interval on the previous day ({DAILY_LAG_PERIODS} rows; 1440 elapsed minutes)",
            },
            "evaluation": {
                "prediction_protocol": "Rolling one-step-ahead; held-out household lag features use observed history, including earlier test-block observations.",
                "metric_aggregation": "Compute MAE/RMSE per held-out household, then macro-average equally across scored households.",
                "not_claimed": "This is not a zero-history household cold start, multi-year robustness study, or industrial-readiness validation.",
                "scored_households_by_channel": {
                    channel: int(group["household_id"].nunique()) for channel, group in metrics.groupby("channel")
                },
            },
            "outputs": {
                "quality_csv": quality_path.name,
                "per_household_metrics_csv": metrics_path.name,
                "summary_csv": summary_path.name,
                "folds_csv": folds_path.name,
            },
            "output_sha256": {
                "quality_csv": _sha256_file(quality_path),
                "per_household_metrics_csv": _sha256_file(metrics_path),
                "summary_csv": _sha256_file(summary_path),
                "folds_csv": _sha256_file(folds_path),
            },
        }
        with open_private_output(manifest_path, label="run manifest output", exclusive=True) as stream:
            stream.write(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")
        current_provenance = source_provenance(PROJECT_ROOT, WPUQ_HELDOUT_SOURCE_FILES)
        current_hashes = current_provenance["source_files_sha256"]
        if current_hashes != code_hashes:
            changed = sorted(
                path for path in set(code_hashes) | set(current_hashes)
                if code_hashes.get(path) != current_hashes.get(path)
            )
            raise RuntimeError(
                "WPuQ benchmark source files changed during the run; refusing to publish staged outputs: "
                + ", ".join(changed)
            )
    quality_path = published_output_dir / quality_path.name
    metrics_path = published_output_dir / metrics_path.name
    summary_path = published_output_dir / summary_path.name
    folds_path = published_output_dir / folds_path.name
    manifest_path = published_output_dir / manifest_path.name
    return {"metrics": metrics, "summary": summary, "fold_table": fold_table, "manifest": manifest,
            "paths": {"quality": quality_path, "metrics": metrics_path, "summary": summary_path,
                      "folds": folds_path, "manifest": manifest_path}}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input", type=Path,
        default=PROJECT_ROOT.parent / "gridwise-local-data" / "wpuq" / "2019_data_15min.hdf5",
    )
    parser.add_argument(
        "--output-dir", type=Path,
        default=PROJECT_ROOT.parent / "gridwise-local-results" / "wpuq_2019_household_heldout",
    )
    parser.add_argument("--test-fraction", type=float, default=0.2)
    parser.add_argument("--folds", type=int, default=5)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--cutoff-utc", default=DEFAULT_CUTOFF_UTC.isoformat())
    parser.add_argument(
        "--hour-encoding",
        choices=SUPPORTED_HOUR_ENCODINGS,
        default=DEFAULT_HOUR_ENCODING,
        help="hour_only preserves the primary protocol; quarter_hour is a separate feature-resolution sensitivity",
    )
    args = parser.parse_args()
    result = run(
        args.input,
        args.output_dir,
        args.test_fraction,
        args.folds,
        args.seed,
        args.cutoff_utc,
        args.hour_encoding,
    )
    print(f"Loaded {result['manifest']['split']['household_count']} homes; {args.folds} household folds")
    print(f"Fold strategy: {result['manifest']['split']['fold_strategy']}")
    print("Macro household-level held-out summary (power units: W):")
    print(result["summary"].to_string(index=False, float_format=lambda x: f"{x:.2f}"))
    for label, path in result["paths"].items():
        print(f"{label}: {path}")


if __name__ == "__main__":
    main()
