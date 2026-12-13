"""Independent, prediction-artifact-only checks for Mission 03 UCI next-record v1."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main(output_dir: Path, source_csv: Path) -> dict:
    output_dir = output_dir.resolve()
    source_csv = source_csv.resolve()
    manifest = json.loads((output_dir / "run_manifest.json").read_text())
    summary = json.loads((output_dir / "experiment_summary.json").read_text())
    for name, spec in manifest["output_files"].items():
        path = output_dir / name
        assert path.is_file(), f"missing artifact {name}"
        assert path.stat().st_size == spec["bytes"], f"size mismatch {name}"
        assert sha256_file(path) == spec["sha256"], f"hash mismatch {name}"
    assert sha256_file(source_csv) == manifest["input_sha256"] == "2820bf712ad0275cb18b85a05250926100d8e65ebb9f4d2d016ca91ea152a25d"
    source = pd.read_csv(source_csv, usecols=["date", "Appliances"])
    source["date"] = pd.to_datetime(source["date"])
    pred = pd.read_csv(output_dir / "point_predictions.csv", parse_dates=["origin_time", "target_time"])
    assert pred["origin_time"].is_monotonic_increasing
    assert pred["target_time"].is_monotonic_increasing
    assert not pred["origin_time"].duplicated().any()
    assert (pred["target_time"] - pred["origin_time"]).eq(pd.Timedelta(minutes=10)).all()
    origins = pred["origin_row"].astype(int).to_numpy()
    assert np.array_equal(pred["actual_wh"].to_numpy(), source["Appliances"].to_numpy()[origins + 1])
    assert np.array_equal(pd.to_datetime(pred["origin_time"]).to_numpy(), source["date"].to_numpy()[origins])
    assert np.array_equal(pd.to_datetime(pred["target_time"]).to_numpy(), source["date"].to_numpy()[origins + 1])
    expected_model_cols = [c for c in pred.columns if c.startswith("pred_")]
    assert expected_model_cols and all(np.isfinite(pred[c].to_numpy(float)).all() for c in expected_model_cols)
    y = pred["actual_wh"].to_numpy(float)
    p_hgb = pred["pred_hist_gradient_boosting_wh"].to_numpy(float)
    p_persist = pred["pred_persistence_wh"].to_numpy(float)
    independent = {
        "rows": len(pred),
        "hist_gradient_boosting_mae_wh": float(np.mean(np.abs(p_hgb-y))),
        "hist_gradient_boosting_rmse_wh": float(np.sqrt(np.mean((p_hgb-y)**2))),
        "hist_gradient_boosting_bias_wh": float(np.mean(p_hgb-y)),
        "persistence_mae_wh": float(np.mean(np.abs(p_persist-y))),
        "primary_gain_persistence_minus_model_mae_wh": float(np.mean(np.abs(p_persist-y))-np.mean(np.abs(p_hgb-y))),
        "chronological": bool(pred["origin_time"].min() > pd.Timestamp(summary["split"]["train_origin_end"])),
    }
    assert independent["rows"] == summary["split"]["n_test"]
    assert np.isclose(independent["hist_gradient_boosting_mae_wh"], next(r["mae_wh"] for r in summary["model_results"] if r["model"] == "hist_gradient_boosting"), atol=1e-10)
    assert np.isclose(independent["persistence_mae_wh"], next(r["mae_wh"] for r in summary["model_results"] if r["model"] == "persistence"), atol=1e-10)
    schedules = pd.read_csv(output_dir / "scheduling_windows.csv")
    assert np.allclose(schedules["flex_wh_total"], 120.0)
    assert (schedules["max_flex_wh_per_interval"] <= 30.0 + 1e-9).all()
    assert schedules["constraint_violation"].eq(False).all()
    independent["schedule_rows"] = int(len(schedules))
    independent["schedule_constraints_passed"] = True
    return independent


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--source-csv", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True, help="Fresh JSON report path")
    args = parser.parse_args()
    if args.report.exists():
        raise FileExistsError(f"Refusing to overwrite audit report: {args.report}")
    result = main(args.output_dir, args.source_csv)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))
