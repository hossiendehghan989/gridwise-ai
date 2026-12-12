import hashlib
import importlib.util
import io
import stat
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "gridwise_household_bootstrap", PACKAGE_ROOT / "scripts" / "reproduce_household_bootstrap.py"
)
assert SPEC is not None and SPEC.loader is not None
bootstrap = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bootstrap)


def _valid_inputs():
    fold_sizes = (8, 8, 7, 6, 5)
    homes = []
    for fold, count in enumerate(fold_sizes, start=1):
        homes.extend((f"synthetic_home_{fold}_{index}", fold) for index in range(count))
    metric_rows = []
    for channel_number, channel in enumerate(("household", "heat_pump")):
        for home_number, (home, fold) in enumerate(homes):
            for model_number, model in enumerate(("persistence", "previous_24h", "pooled_lag_calendar")):
                metric_rows.append({
                    "fold": fold,
                    "channel": channel,
                    "household_id": home,
                    "model": model,
                    "test_observations": 120,
                    "training_rows_in_channel": 1000 + fold,
                    "mae_w": 50.0 + channel_number + home_number * 0.1 + model_number,
                })
    fold_rows = [
        {
            "fold": fold,
            "channel": channel,
            "scored_heldout_households": count,
            "training_rows": 1000 + fold,
        }
        for channel in ("household", "heat_pump")
        for fold, count in enumerate(fold_sizes, start=1)
    ]
    return pd.DataFrame(metric_rows), pd.DataFrame(fold_rows)


def _csv_stream(columns, rows):
    lines = [",".join(columns), *(",".join(row) for row in rows)]
    return io.BytesIO(("\n".join(lines) + "\n").encode("utf-8"))


def test_bounded_csv_accepts_exact_schema_and_row_count():
    row = ["1"] * len(bootstrap.FOLDS_CSV_COLUMNS)
    stream = _csv_stream(bootstrap.FOLDS_CSV_COLUMNS, [row])

    bootstrap._validate_bounded_csv(
        stream,
        label="test folds",
        expected_columns=bootstrap.FOLDS_CSV_COLUMNS,
        expected_rows=1,
    )

    assert stream.tell() == 0


def test_bounded_csv_rejects_excess_rows_and_wrong_row_width():
    row = ["1"] * len(bootstrap.FOLDS_CSV_COLUMNS)
    with pytest.raises(ValueError, match="exceeds the expected 1-row limit"):
        bootstrap._validate_bounded_csv(
            _csv_stream(bootstrap.FOLDS_CSV_COLUMNS, [row, row]),
            label="test folds",
            expected_columns=bootstrap.FOLDS_CSV_COLUMNS,
            expected_rows=1,
        )

    with pytest.raises(ValueError, match="unexpected column count"):
        bootstrap._validate_bounded_csv(
            _csv_stream(bootstrap.FOLDS_CSV_COLUMNS, [["1"]]),
            label="test folds",
            expected_columns=bootstrap.FOLDS_CSV_COLUMNS,
            expected_rows=1,
        )


def test_bounded_csv_rejects_oversized_fields_before_dataframe_parsing(monkeypatch):
    monkeypatch.setattr(bootstrap, "MAX_BOOTSTRAP_CSV_FIELD_CHARS", 128)
    row = ["1"] * len(bootstrap.FOLDS_CSV_COLUMNS)
    row[0] = "x" * 129

    with pytest.raises(ValueError, match="well-formed UTF-8 CSV"):
        bootstrap._validate_bounded_csv(
            _csv_stream(bootstrap.FOLDS_CSV_COLUMNS, [row]),
            label="test folds",
            expected_columns=bootstrap.FOLDS_CSV_COLUMNS,
            expected_rows=1,
        )


def test_bounded_reference_accepts_reordered_complete_schema():
    columns = tuple(reversed(bootstrap.REFERENCE_COLUMNS))
    rows = [["0"] * len(columns) for _ in range(bootstrap.FAMILY_SIZE)]

    bootstrap._validate_bounded_csv(
        _csv_stream(columns, rows),
        label="test reference",
        expected_columns=bootstrap.REFERENCE_COLUMNS,
        expected_rows=bootstrap.FAMILY_SIZE,
        ordered_columns=False,
    )


def test_output_writer_preflights_all_artifacts_before_writing(tmp_path):
    output_dir = tmp_path / "bootstrap-output"
    output_dir.mkdir(mode=0o700)
    protected = output_dir / "protected.txt"
    protected.write_text("protected", encoding="utf-8")

    with pytest.raises((FileExistsError, ValueError)):
        bootstrap._write_outputs(
            pd.DataFrame(),
            {},
            input_provenance=[],
            output_dir=output_dir,
            n_boot=100,
            seed=42,
        )

    assert protected.read_text(encoding="utf-8") == "protected"
    assert sorted(path.name for path in output_dir.iterdir()) == ["protected.txt"]
    assert not (output_dir / "wpuq_heldout_bootstrap_contrasts.csv").exists()


def test_successful_output_writer_publishes_private_directory(tmp_path):
    metrics_path = tmp_path / "metrics.csv"
    folds_path = tmp_path / "folds.csv"
    metrics_path.write_text("private metrics", encoding="utf-8")
    folds_path.write_text("private folds", encoding="utf-8")
    metrics, folds = _valid_inputs()
    result, checks = bootstrap.reproduce(metrics, folds, n_boot=100, seed=17, reference=None)
    output_dir = tmp_path / "fresh-bootstrap"

    bootstrap._write_outputs(
        result,
        checks,
        input_provenance=[
            {"filename": metrics_path.name, "bytes": metrics_path.stat().st_size, "sha256": "a" * 64},
            {"filename": folds_path.name, "bytes": folds_path.stat().st_size, "sha256": "b" * 64},
        ],
        output_dir=output_dir,
        n_boot=100,
        seed=17,
    )

    assert stat.S_IMODE(output_dir.stat().st_mode) == 0o700
    assert {path.name for path in output_dir.iterdir()} == {
        "wpuq_heldout_bootstrap_contrasts.csv",
        "wpuq_heldout_bootstrap_report.md",
        "validation.json",
        "run_manifest.json",
    }


def test_bootstrap_input_hash_and_csv_read_share_the_open_descriptor(tmp_path):
    path = tmp_path / "metrics.csv"
    path.write_text("value\noriginal\n", encoding="utf-8")
    replacement = tmp_path / "replacement.csv"
    replacement.write_text("value\nreplacement\n", encoding="utf-8")

    with bootstrap.snapshot_regular_input(path, label="test input") as stream:
        provenance = bootstrap._stream_provenance(path, stream)
        replacement.replace(path)
        parsed = pd.read_csv(stream)

    assert provenance["sha256"] == hashlib.sha256(b"value\noriginal\n").hexdigest()
    assert provenance["bytes"] == len(b"value\noriginal\n")
    assert parsed["value"].tolist() == ["original"]
    assert path.read_text(encoding="utf-8") == "value\nreplacement\n"


def test_default_aggregate_reference_is_accepted_only_at_the_approved_path(tmp_path):
    package = tmp_path / "package"
    approved = package / "reference" / "wpuq_heldout_bootstrap_reference.csv"
    approved.parent.mkdir(parents=True)
    approved.write_text("aggregate-only", encoding="utf-8")

    assert bootstrap.validate_reference_path(approved, package_root=package) == approved
    with pytest.raises(ValueError, match="approved package file"):
        bootstrap.validate_reference_path(package / "README.md", package_root=package)


def test_reference_path_rejects_symlink_and_hardlink_inputs(tmp_path):
    package = tmp_path / "package"
    approved = package / "reference" / "wpuq_heldout_bootstrap_reference.csv"
    approved.parent.mkdir(parents=True)
    target = tmp_path / "external-reference.csv"
    target.write_text("aggregate-only", encoding="utf-8")
    approved.symlink_to(target)
    with pytest.raises(ValueError, match="symbolic-link"):
        bootstrap.validate_reference_path(approved, package_root=package)

    approved.unlink()
    approved.hardlink_to(target)
    with pytest.raises(ValueError, match="disallowed hardlink"):
        bootstrap.validate_reference_path(approved, package_root=package)


def test_external_reference_is_private_regular_file_only(tmp_path):
    package = tmp_path / "package"
    package.mkdir()
    reference = tmp_path / "private-reference.csv"
    reference.write_text("aggregate-only", encoding="utf-8")
    assert bootstrap.validate_reference_path(reference, package_root=package) == reference

    linked = tmp_path / "linked-reference.csv"
    linked.symlink_to(reference)
    with pytest.raises(ValueError, match="symbolic-link"):
        bootstrap.validate_reference_path(linked, package_root=package)


def test_bootstrap_cli_accepts_private_sibling_paths(tmp_path):
    metrics = tmp_path / "private" / "metrics.csv"
    folds = tmp_path / "private" / "folds.csv"
    output = tmp_path / "private" / "bootstrap"

    resolved = bootstrap.validate_run_paths(metrics, folds, output)

    assert resolved == (metrics.resolve(), folds.resolve(), output.resolve())


def test_bootstrap_cli_rejects_household_inputs_or_outputs_inside_package(tmp_path):
    outside_metrics = tmp_path / "metrics.csv"
    outside_folds = tmp_path / "folds.csv"
    outside_output = tmp_path / "bootstrap"

    with pytest.raises(ValueError, match="must be outside the shareable package"):
        bootstrap.validate_run_paths(PACKAGE_ROOT / "metrics.csv", outside_folds, outside_output)
    with pytest.raises(ValueError, match="must be outside the shareable package"):
        bootstrap.validate_run_paths(outside_metrics, PACKAGE_ROOT / "folds.csv", outside_output)
    with pytest.raises(ValueError, match="must be outside the shareable package"):
        bootstrap.validate_run_paths(outside_metrics, outside_folds, PACKAGE_ROOT / "bootstrap-output")


def test_valid_aggregate_bootstrap_inputs_return_four_contrasts_without_reference():
    metrics, folds = _valid_inputs()

    result, checks = bootstrap.reproduce(metrics, folds, n_boot=100, seed=17, reference=None)

    assert len(result) == 4
    assert checks["status"] == "passed"
    assert checks["reference_check"]["available"] is False
    assert "household_id" not in result.columns


def test_bootstrap_rejects_cross_channel_ids_that_collide_after_stringification():
    metrics, folds = _valid_inputs()
    metrics["household_id"] = metrics["household_id"].astype(object)
    selected = metrics["household_id"] == "synthetic_home_1_0"
    metrics.loc[selected & (metrics["channel"] == "household"), "household_id"] = 1
    metrics.loc[selected & (metrics["channel"] == "heat_pump"), "household_id"] = "1"

    with pytest.raises(ValueError, match="non-empty canonical strings"):
        bootstrap.reproduce(metrics, folds, n_boot=100, seed=17, reference=None)


def _golden_bootstrap_inputs():
    metrics, folds = _valid_inputs()
    home_ordinals = {}
    ordinal = 0
    for fold, count in enumerate(bootstrap.FOLD_COUNTS, start=1):
        for index in range(count):
            home_ordinals[f"synthetic_home_{fold}_{index}"] = ordinal
            ordinal += 1

    for row_index, row in metrics.iterrows():
        channel_number = int(row["channel"] == "heat_pump")
        home_number = home_ordinals[row["household_id"]]
        baseline_mae = 40.0 + 10 * channel_number + 0.2 * home_number
        paired_difference = ((home_number * 7 + channel_number * 3) % 17) - 8
        if row["model"] == "persistence":
            value = baseline_mae
        elif row["model"] == "previous_24h":
            value = baseline_mae + 3.0
        else:
            value = baseline_mae - paired_difference
        metrics.loc[row_index, "mae_w"] = value
    return metrics, folds


def test_fixed_seed_bootstrap_matches_independent_resampling_golden_values():
    metrics, folds = _golden_bootstrap_inputs()

    result, _ = bootstrap.reproduce(metrics, folds, n_boot=10_000, seed=271828, reference=None)

    expected_keys = [
        ("household", "persistence"),
        ("household", "previous_24h"),
        ("heat_pump", "persistence"),
        ("heat_pump", "previous_24h"),
    ]
    assert list(zip(result["channel"], result["baseline"], strict=True)) == expected_keys
    expected_numeric = np.asarray([
        [0.0, -1.6176470588235294, 1.6176470588235294, -2.0294117647058822, 2.0294117647058822, 16, 2, 16],
        [3.0, 1.3823529411764706, 4.617647058823529, 0.9705882352941176, 5.029411764705882, 22, 2, 10],
        [0.0, -1.6176470588235294, 1.6176470588235294, -2.0588235294117645, 2.0, 16, 2, 16],
        [3.0, 1.3823529411764706, 4.617647058823529, 0.9411764705882353, 5.0, 22, 2, 10],
    ])
    observed_numeric = result[[
        "mean_paired_mae_difference_baseline_minus_model_w",
        "unadjusted_95pct_ci_low_w",
        "unadjusted_95pct_ci_high_w",
        "bonferroni_simultaneous_95pct_fwer_ci_low_w",
        "bonferroni_simultaneous_95pct_fwer_ci_high_w",
        "household_model_wins",
        "household_ties",
        "household_model_losses",
    ]].to_numpy(dtype=float)
    np.testing.assert_allclose(observed_numeric, expected_numeric, rtol=0, atol=1e-12)


def test_zero_mean_baseline_is_rejected_for_descriptive_relative_improvement():
    metrics, folds = _valid_inputs()
    metrics.loc[metrics["model"] == "persistence", "mae_w"] = 0.0

    with pytest.raises(ValueError, match="baseline MAE mean must be positive"):
        bootstrap.reproduce(metrics, folds, n_boot=100, seed=17, reference=None)


def _matching_reference(metrics, folds):
    result, _ = bootstrap.reproduce(metrics, folds, n_boot=100, seed=17, reference=None)
    records = []
    for row in result.to_dict(orient="records"):
        records.append({
            "channel": row["channel"],
            "model": bootstrap.MODEL,
            "baseline": row["baseline"],
            "n_households": row["n_households"],
            "bootstrap_resamples": row["bootstrap_resamples"],
            "seed": row["seed"],
            "mean_baseline_mae_w": row["mean_baseline_mae_w"],
            "mean_model_mae_w": row["mean_model_mae_w"],
            "mean_paired_mae_difference_baseline_minus_model_w": row[
                "mean_paired_mae_difference_baseline_minus_model_w"
            ],
            "unadjusted_95pct_ci_low_w_validation_only": row["unadjusted_95pct_ci_low_w"],
            "unadjusted_95pct_ci_high_w_validation_only": row["unadjusted_95pct_ci_high_w"],
            "bonferroni_simultaneous_95pct_fwer_ci_low_w": row[
                "bonferroni_simultaneous_95pct_fwer_ci_low_w"
            ],
            "bonferroni_simultaneous_95pct_fwer_ci_high_w": row[
                "bonferroni_simultaneous_95pct_fwer_ci_high_w"
            ],
            "descriptive_relative_mae_improvement_pct_no_ci": row[
                "descriptive_relative_mae_improvement_pct_no_ci"
            ],
            "household_model_wins": row["household_model_wins"],
            "household_ties": row["household_ties"],
            "household_model_losses": row["household_model_losses"],
            "family_size": row["family_size"],
            "familywise_alpha": bootstrap.FAMILYWISE_ALPHA,
            "per_contrast_central_confidence_pct": 100 * (1 - bootstrap.FAMILYWISE_ALPHA / bootstrap.FAMILY_SIZE),
            "per_contrast_percentile_quantiles": "0.6250;99.3750",
            "resampling": "paired household bootstrap, stratified by fixed held-out fold; fixed n per fold",
            "uncertainty_scope": (
                "household-sampling uncertainty conditional on the five already-fit fold models; "
                "excludes model-refit and fold-selection uncertainty"
            ),
        })
    return pd.DataFrame.from_records(records, columns=bootstrap.REFERENCE_COLUMNS)


def test_complete_unique_reference_table_is_accepted():
    metrics, folds = _valid_inputs()
    reference = _matching_reference(metrics, folds)

    result, checks = bootstrap.reproduce(metrics, folds, n_boot=100, seed=17, reference=reference)

    assert len(result) == 4
    assert checks["reference_check"]["matched"] is True


@pytest.mark.parametrize(
    ("delta", "should_match"),
    [(2.9216e-11, True), (2.1e-9, False)],
)
def test_relative_improvement_reference_uses_percentage_point_tolerance(delta, should_match):
    metrics, folds = _valid_inputs()
    reference = _matching_reference(metrics, folds)
    column = "descriptive_relative_mae_improvement_pct_no_ci"
    reference.loc[0, column] += delta

    if should_match:
        _, checks = bootstrap.reproduce(metrics, folds, n_boot=100, seed=17, reference=reference)
        assert checks["reference_check"]["matched"] is True
    else:
        with pytest.raises(ValueError, match="descriptive_relative_mae_improvement_pct_no_ci differs"):
            bootstrap.reproduce(metrics, folds, n_boot=100, seed=17, reference=reference)


@pytest.mark.parametrize("mutation, message", [
    ("duplicate", "unique"),
    ("missing", "exactly the four expected contrasts"),
    ("extra", "exactly the four expected contrasts"),
    ("nonnumeric", "finite numeric"),
    ("nonfinite", "finite numeric"),
    ("extra-column", "columns must exactly match"),
])
def test_malformed_reference_table_is_rejected(mutation, message):
    metrics, folds = _valid_inputs()
    reference = _matching_reference(metrics, folds)
    if mutation == "duplicate":
        reference = pd.concat([reference, reference.iloc[[0]]], ignore_index=True)
    elif mutation == "missing":
        reference = reference.iloc[:-1].copy()
    elif mutation == "extra":
        extra = reference.iloc[[0]].copy()
        extra.loc[:, "channel"] = "unexpected"
        reference = pd.concat([reference, extra], ignore_index=True)
    elif mutation == "nonnumeric":
        reference["mean_paired_mae_difference_baseline_minus_model_w"] = reference[
            "mean_paired_mae_difference_baseline_minus_model_w"
        ].astype(object)
        reference.loc[0, "mean_paired_mae_difference_baseline_minus_model_w"] = "not-a-number"
    elif mutation == "nonfinite":
        reference.loc[0, "mean_paired_mae_difference_baseline_minus_model_w"] = np.inf
    else:
        reference["unreviewed_field"] = "extra"

    with pytest.raises(ValueError, match=message):
        bootstrap.reproduce(metrics, folds, n_boot=100, seed=17, reference=reference)


def test_output_writer_removes_partial_stage_if_writing_fails(tmp_path, monkeypatch):
    metrics_path = tmp_path / "metrics.csv"
    folds_path = tmp_path / "folds.csv"
    metrics_path.write_text("private metrics", encoding="utf-8")
    folds_path.write_text("private folds", encoding="utf-8")
    metrics, folds = _valid_inputs()
    result, checks = bootstrap.reproduce(metrics, folds, n_boot=100, seed=17, reference=None)
    output_dir = tmp_path / "fresh-bootstrap"
    open_private_output = bootstrap.open_private_output

    def fail_during_stage(path, *, label, exclusive=False):
        if label == "bootstrap validation output":
            raise RuntimeError("simulated write failure")
        return open_private_output(path, label=label, exclusive=exclusive)

    monkeypatch.setattr(bootstrap, "open_private_output", fail_during_stage)
    with pytest.raises(RuntimeError, match="simulated write failure"):
        bootstrap._write_outputs(
            result,
            checks,
            input_provenance=[],
            output_dir=output_dir,
            n_boot=100,
            seed=17,
        )

    assert not output_dir.exists()
    assert not list(tmp_path.glob(".fresh-bootstrap.stage-*"))


@pytest.mark.parametrize("bad_value", [np.inf, -np.inf, np.nan])
def test_nonfinite_household_mae_is_rejected(bad_value):
    metrics, folds = _valid_inputs()
    metrics.loc[0, "mae_w"] = bad_value

    with pytest.raises(ValueError, match="finite and non-negative"):
        bootstrap.reproduce(metrics, folds, n_boot=100, reference=None)


def test_negative_household_mae_is_rejected():
    metrics, folds = _valid_inputs()
    metrics.loc[0, "mae_w"] = -1

    with pytest.raises(ValueError, match="finite and non-negative"):
        bootstrap.reproduce(metrics, folds, n_boot=100, reference=None)


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("test_observations", -1, "positive integers"),
        ("test_observations", 1.5, "positive integers"),
        ("training_rows_in_channel", 1.5, "positive integers"),
        ("training_rows_in_channel", -2, "positive integers"),
    ],
)
def test_invalid_household_counts_are_rejected(field, value, message):
    metrics, folds = _valid_inputs()
    metrics[field] = metrics[field].astype(float)
    metrics.loc[0, field] = value

    with pytest.raises(ValueError, match=message):
        bootstrap.reproduce(metrics, folds, n_boot=100, reference=None)


def test_nonfinite_fold_counts_are_rejected():
    metrics, folds = _valid_inputs()
    folds["training_rows"] = folds["training_rows"].astype(float)
    folds.loc[0, "training_rows"] = np.inf

    with pytest.raises(ValueError, match="finite positive integers"):
        bootstrap.reproduce(metrics, folds, n_boot=100, reference=None)
