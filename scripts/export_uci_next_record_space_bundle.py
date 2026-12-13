#!/usr/bin/env python3
"""Verify the captured UCI next-record artifacts and export a static Space bundle."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

EXPECTED_LOCAL_CSV_SHA256 = "2820bf712ad0275cb18b85a05250926100d8e65ebb9f4d2d016ca91ea152a25d"
EXPECTED_LOCAL_CSV_BYTES = 11_979_363
MODEL_ORDER = [
    "hist_gradient_boosting",
    "persistence",
    "ridge_full",
    "calendar_ridge",
    "random_forest",
    "extra_trees",
    "xgboost",
    "lightgbm",
    "previous_24h",
    "rolling_mean",
]
MODEL_LABELS = {
    "hist_gradient_boosting": "GridWise HistGradientBoosting",
    "persistence": "Persistence (y[t])",
    "ridge_full": "Full-feature Ridge",
    "calendar_ridge": "Calendar-only Ridge",
    "random_forest": "Random Forest",
    "extra_trees": "Extra Trees",
    "xgboost": "XGBoost",
    "lightgbm": "LightGBM",
    "previous_24h": "Previous-day baseline",
    "rolling_mean": "Rolling-mean baseline",
}
MODEL_ROLES = {
    "hist_gradient_boosting": "GridWise fixed estimator",
    "persistence": "Reference baseline",
}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def hash_code_files(study_dir: Path, names: list[str]) -> str:
    digest = hashlib.sha256()
    for name in sorted(names):
        path = study_dir / name
        if not path.is_file():
            raise ValueError(f"Manifest code file is missing: {name}")
        digest.update(name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(bytes.fromhex(sha256_file(path)))
        digest.update(b"\0")
    return digest.hexdigest()


def assert_close(actual: float, expected: float, label: str) -> None:
    if not math.isclose(float(actual), float(expected), rel_tol=1e-10, abs_tol=1e-8):
        raise ValueError(f"Metric mismatch for {label}: {actual} != {expected}")


def build_payload(study_dir: Path, source_csv: Path, legacy_snapshot: Path) -> dict[str, Any]:
    study_dir = study_dir.resolve()
    source_csv = source_csv.resolve()
    legacy_snapshot = legacy_snapshot.resolve()
    output_dir = study_dir / "outputs" / "v1"
    manifest_path = output_dir / "run_manifest.json"
    summary_path = output_dir / "experiment_summary.json"
    metrics_path = output_dir / "model_metrics.csv"
    predictions_path = output_dir / "point_predictions.csv"

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    for name, spec in manifest["output_files"].items():
        artifact = output_dir / name
        if not artifact.is_file() or artifact.stat().st_size != spec["bytes"]:
            raise ValueError(f"Output artifact missing or size mismatch: {name}")
        if sha256_file(artifact) != spec["sha256"]:
            raise ValueError(f"Output artifact SHA-256 mismatch: {name}")

    source_sha = sha256_file(source_csv)
    if source_sha != EXPECTED_LOCAL_CSV_SHA256 or source_sha != manifest["input_sha256"]:
        raise ValueError("Local source CSV does not match the captured study fingerprint")
    if source_csv.stat().st_size != EXPECTED_LOCAL_CSV_BYTES or source_csv.stat().st_size != manifest["input_bytes"]:
        raise ValueError("Local source CSV byte size does not match the captured study")
    if not legacy_snapshot.is_file():
        raise ValueError("The historical same-row snapshot must be preserved beside the new bundle")

    source = pd.read_csv(source_csv, usecols=["date", "Appliances"])
    source["date"] = pd.to_datetime(source["date"], errors="raise")
    gaps = source["date"].diff().dropna()
    if source["date"].duplicated().any() or not source["date"].is_monotonic_increasing:
        raise ValueError("Source timestamps must be unique and chronological")
    if not gaps.eq(pd.Timedelta(minutes=10)).all():
        raise ValueError("Source timestamps do not form an exact ten-minute grid")

    predictions = pd.read_csv(predictions_path, parse_dates=["origin_time", "target_time"])
    origins = predictions["origin_row"].astype(int).to_numpy()
    if len(predictions) != summary["split"]["n_test"] or len(np.unique(origins)) != len(origins):
        raise ValueError("Prediction row count or origin uniqueness disagrees with the run summary")
    if not (origins >= 0).all() or not (origins + 1 < len(source)).all():
        raise ValueError("Prediction origin rows exceed the source data bounds")
    if not predictions["origin_time"].is_monotonic_increasing or not predictions["target_time"].is_monotonic_increasing:
        raise ValueError("Prediction rows must be chronological")
    if not (predictions["target_time"] - predictions["origin_time"]).eq(pd.Timedelta(minutes=10)).all():
        raise ValueError("Prediction target must be exactly one ten-minute record after origin")
    if not np.array_equal(predictions["origin_time"].to_numpy(), source["date"].to_numpy()[origins]):
        raise ValueError("Prediction origin timestamps do not align to the source CSV")
    if not np.array_equal(predictions["target_time"].to_numpy(), source["date"].to_numpy()[origins + 1]):
        raise ValueError("Prediction target timestamps do not align to the next source row")
    if not np.array_equal(predictions["actual_wh"].to_numpy(), source["Appliances"].to_numpy()[origins + 1]):
        raise ValueError("Actual targets do not equal Appliances[t+1]")

    metric_frame = pd.read_csv(metrics_path).set_index("model")
    summary_metrics = {row["model"]: row for row in summary["model_results"]}
    actual = predictions["actual_wh"].to_numpy(dtype=float)
    model_rows: list[dict[str, Any]] = []
    computed: dict[str, dict[str, float]] = {}
    if set(metric_frame.index) != set(MODEL_ORDER) or set(summary_metrics) != set(MODEL_ORDER):
        raise ValueError("Expected model family set does not match metrics and summary")
    for model_id in MODEL_ORDER:
        column = f"pred_{model_id}_wh"
        if column not in predictions:
            raise ValueError(f"Prediction artifact lacks {column}")
        predicted = predictions[column].to_numpy(dtype=float)
        if not np.isfinite(predicted).all():
            raise ValueError(f"Non-finite prediction values in {column}")
        error = predicted - actual
        metrics = {
            "mae_wh": float(np.mean(np.abs(error))),
            "rmse_wh": float(np.sqrt(np.mean(error**2))),
            "bias_wh": float(np.mean(error)),
            "r2": float(1 - np.sum(error**2) / np.sum((actual - actual.mean()) ** 2)),
        }
        computed[model_id] = metrics
        recorded = metric_frame.loc[model_id]
        summary_record = summary_metrics[model_id]
        for key, output_key in (
            ("mae_wh", "mae_wh"),
            ("rmse_wh", "rmse_wh"),
            ("bias_wh", "bias_prediction_minus_actual_wh"),
            ("r2", "r2"),
        ):
            assert_close(metrics[key], recorded[output_key], f"{model_id} {key} CSV")
            assert_close(metrics[key], summary_record[output_key], f"{model_id} {key} summary")
        role = MODEL_ROLES.get(model_id, "Descriptive fixed configuration")
        model_rows.append({"model": MODEL_LABELS[model_id], "model_id": model_id, "role": role, **metrics})

    primary = summary["primary_paired_comparison"]
    primary_ci = primary["one_day_block_ci95"]
    primary_gain = computed["persistence"]["mae_wh"] - computed["hist_gradient_boosting"]["mae_wh"]
    assert_close(primary_gain, primary["mean_gain_wh"], "primary paired gain")
    if primary_ci["block_length_rows"] != 144 or primary["n_test_rows"] != len(predictions):
        raise ValueError("Primary paired interval metadata is inconsistent")

    chart_rows = predictions.tail(240)
    chart = [
        {
            "origin_time": row.origin_time.isoformat(),
            "time": row.target_time.isoformat(),
            "actual": float(row.actual_wh),
            "predicted": float(row.pred_hist_gradient_boosting_wh),
        }
        for row in chart_rows.itertuples(index=False)
    ]
    model_metrics = computed["hist_gradient_boosting"]
    primary_comparison = {
        "model": "GridWise HistGradientBoosting",
        "baseline": "Persistence (y[t])",
        "contrast": "persistence MAE minus model MAE; negative favors persistence",
        "mean_gain_wh": primary_gain,
        "ci95_low_wh": float(primary_ci["ci95_low"]),
        "ci95_high_wh": float(primary_ci["ci95_high"]),
        "block_length_rows": int(primary_ci["block_length_rows"]),
        "block_length_minutes": int(primary_ci["block_length_minutes"]),
        "resamples": int(primary_ci["resamples"]),
        "n_test_rows": int(primary["n_test_rows"]),
        "inference_scope": "One home; moving temporal blocks only. Not household-clustered uncertainty or a prediction interval.",
    }
    manifest_code_hash = hash_code_files(study_dir, manifest["code_files"])
    return {
        "schema_version": 3,
        "study_id": manifest["study_id"],
        "rows": len(source),
        "effective_rows": int(summary["split"]["effective_rows"]),
        "train_size": int(summary["split"]["n_train"]),
        "test_size": int(summary["split"]["n_test"]),
        "sampling_interval_minutes": 10,
        "forecast_horizon_records": 1,
        "target_alignment": "next_record_y_t_plus_1",
        "feature_availability": "origin_row_assumed_available_but_real_sensor_latency_unverified",
        "target_unit": "Wh per 10-minute dataset record",
        "test_target_start": summary["split"]["test_target_start"],
        "test_target_end": summary["split"]["test_target_end"],
        "dataset_sha256": source_sha,
        "dataset_bytes": int(source_csv.stat().st_size),
        "dataset_fingerprint_claim": "Local byte identity only; not an institutionally published or authenticated checksum.",
        "research_code_sha256": manifest_code_hash,
        "study_manifest_sha256": sha256_file(manifest_path),
        "point_predictions_sha256": sha256_file(predictions_path),
        "legacy_snapshot_path": "./assets/legacy-same-row-v2.json",
        "legacy_snapshot_sha256": sha256_file(legacy_snapshot),
        "models": model_rows,
        "metrics": model_metrics,
        "primary_comparison": primary_comparison,
        "chart": chart,
        "latest_predictions_wh": predictions["pred_hist_gradient_boosting_wh"].tail(24).astype(float).tolist(),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--study-dir", type=Path, required=True)
    parser.add_argument("--source-csv", type=Path, required=True)
    parser.add_argument("--legacy-snapshot", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True, help="New JSON path; existing files are not overwritten")
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(f"Refusing to overwrite existing output: {args.output}")
    payload = build_payload(args.study_dir, args.source_csv, args.legacy_snapshot)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(f"Wrote verified next-record static bundle: {args.output}")
    print(json.dumps({"models": len(payload["models"]), "chart_rows": len(payload["chart"]), "primary": payload["primary_comparison"]}, indent=2))


if __name__ == "__main__":
    main()
