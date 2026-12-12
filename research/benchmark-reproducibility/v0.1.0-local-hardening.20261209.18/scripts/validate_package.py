#!/usr/bin/env python3
"""Validate package scope, shareable content, source hashes, and exact checksums."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import re
import stat
import sys
import tomllib
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any

# Normal validation must not dirty a clean checkout with import bytecode.
sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from scripts.local_artifact_policy import (
    open_private_output,
    package_snapshot_errors,
    snapshot_package_tree,
)
from scripts.validate_external_candidate_review import (
    validate as external_candidate_review_gate_errors,
)
from scripts.validate_independent_dataset_gates import (
    validate as independent_dataset_gate_errors,
)
from src.strict_json import strict_json_loads

META = {"package-manifest.json", "package-validation.json", "SHA256SUMS"}
REQUIRED = {
    "README.md",
    "README.fa.md",
    "LICENSE",
    "pyproject.toml",
    "WPuQ_DATASET_MANIFEST.json",
    "download_wpuq.py",
    "requirements.lock",
    "requirements-wpuq.txt",
    "scripts/wpuq_household_heldout.py",
    "scripts/reproduce_household_bootstrap.py",
    "scripts/compare_wpuq_hour_encodings.py",
    "scripts/build_package_manifest.py",
    "scripts/validate_package.py",
    "scripts/validate_independent_dataset_gates.py",
    "scripts/validate_external_candidate_review.py",
    "scripts/validate_wpuq_structure.py",
    "scripts/local_artifact_policy.py",
    "src/provenance.py",
    "src/strict_json.py",
    "src/wpuq_dataset.py",
    "src/wpuq_io.py",
    "tests/test_wpuq_household_heldout.py",
    "tests/test_validate_package.py",
    "tests/test_wpuq_structure.py",
    "tests/test_wpuq_dataset.py",
    "tests/test_reproduce_household_bootstrap.py",
    "tests/test_local_artifact_boundaries.py",
    "tests/test_compare_wpuq_hour_encodings.py",
    "tests/test_independent_dataset_gates.py",
    "tests/test_external_candidate_review.py",
    "protocols/wpuq_2019_household_heldout.json",
    "protocols/wpuq_heldout_cluster_bootstrap.json",
    "outputs/wpuq_2019_household_heldout_summary.csv",
    "outputs/bootstrap/wpuq_heldout_bootstrap_contrasts.csv",
    "outputs/bootstrap/wpuq_heldout_bootstrap_report.md",
    "outputs/bootstrap/validation.json",
    "outputs/bootstrap/run_manifest.json",
    "reference/wpuq_heldout_bootstrap_reference.csv",
    "reports/evidence-scope.md",
    "reports/evidence-scope.fa.md",
    "reports/external-evidence-registry.json",
    "reports/refit-source-reconciliation.md",
    "reports/ideal-source-reconciliation.md",
    "reports/claim-boundary-ledger.json",
    "reports/independent-dataset-screening-2026-12-09.md",
    "reports/independent-dataset-pre-score-gates.json",
    "reports/external-candidate-review-2026-12-09.md",
    "reports/external-candidate-review-gates-2026-12-09.json",
    "reports/verification-record.md",
    "reports/verification-record.fa.md",
}
ALLOWED_FILES = REQUIRED | META

CSV_SCHEMAS: dict[str, tuple[str, ...]] = {
    "outputs/wpuq_2019_household_heldout_summary.csv": (
        "channel", "model", "households_scored", "macro_mean_household_mae_w",
        "macro_median_household_mae_w", "macro_mean_household_rmse_w",
        "macro_median_household_rmse_w", "households_better_than_persistence",
        "households_better_than_previous_24h", "mae_improvement_vs_persistence_pct",
    ),
    "outputs/bootstrap/wpuq_heldout_bootstrap_contrasts.csv": (
        "channel", "baseline", "n_households", "mean_model_mae_w", "mean_baseline_mae_w",
        "mean_paired_mae_difference_baseline_minus_model_w", "unadjusted_95pct_ci_low_w",
        "unadjusted_95pct_ci_high_w", "bonferroni_simultaneous_95pct_fwer_ci_low_w",
        "bonferroni_simultaneous_95pct_fwer_ci_high_w",
        "descriptive_relative_mae_improvement_pct_no_ci", "household_model_wins",
        "household_ties", "household_model_losses", "bootstrap_resamples", "seed",
        "family_size", "resampling_unit", "uncertainty_scope",
    ),
    "reference/wpuq_heldout_bootstrap_reference.csv": (
        "channel", "model", "baseline", "n_households", "bootstrap_resamples", "seed",
        "mean_baseline_mae_w", "mean_model_mae_w",
        "mean_paired_mae_difference_baseline_minus_model_w",
        "unadjusted_95pct_ci_low_w_validation_only", "unadjusted_95pct_ci_high_w_validation_only",
        "bonferroni_simultaneous_95pct_fwer_ci_low_w", "bonferroni_simultaneous_95pct_fwer_ci_high_w",
        "descriptive_relative_mae_improvement_pct_no_ci", "household_model_wins", "household_ties",
        "household_model_losses", "family_size", "familywise_alpha",
        "per_contrast_central_confidence_pct", "per_contrast_percentile_quantiles", "resampling",
        "uncertainty_scope",
    ),
}
CSV_ROW_COUNTS = {
    "outputs/wpuq_2019_household_heldout_summary.csv": 6,
    "outputs/bootstrap/wpuq_heldout_bootstrap_contrasts.csv": 4,
    "reference/wpuq_heldout_bootstrap_reference.csv": 4,
}
SUMMARY_MODELS = {"persistence", "previous_24h", "pooled_lag_calendar"}
SUMMARY_CHANNELS = {"household", "heat_pump"}
BOOTSTRAP_BASELINES = {"persistence", "previous_24h"}
NONNEGATIVE_METRIC_COLUMNS = {
    "macro_mean_household_mae_w", "macro_median_household_mae_w",
    "macro_mean_household_rmse_w", "macro_median_household_rmse_w",
    "mean_model_mae_w", "mean_baseline_mae_w",
}
NONNUMERIC_CSV_COLUMNS = {
    "channel", "model", "baseline", "resampling", "resampling_unit",
    "uncertainty_scope", "per_contrast_percentile_quantiles",
}
CSV_TEXT_VALUES = {
    "channel": {"household", "heat_pump"},
    "model": {"persistence", "previous_24h", "pooled_lag_calendar"},
    "baseline": {"persistence", "previous_24h"},
    "resampling": {
        "paired household bootstrap, stratified by fixed held-out fold; fixed n per fold",
    },
    "resampling_unit": {"household, stratified within fixed held-out fold"},
    "uncertainty_scope": {
        "conditional on five fitted fold models and fixed fold assignment; excludes refit and fold-selection uncertainty",
        "household-sampling uncertainty conditional on the five already-fit fold models; excludes model-refit and fold-selection uncertainty",
    },
    "per_contrast_percentile_quantiles": {"0.6250;99.3750"},
}
CI_COLUMN_PAIRS = {
    "outputs/bootstrap/wpuq_heldout_bootstrap_contrasts.csv": (
        ("unadjusted_95pct_ci_low_w", "unadjusted_95pct_ci_high_w"),
        ("bonferroni_simultaneous_95pct_fwer_ci_low_w", "bonferroni_simultaneous_95pct_fwer_ci_high_w"),
    ),
    "reference/wpuq_heldout_bootstrap_reference.csv": (
        ("unadjusted_95pct_ci_low_w_validation_only", "unadjusted_95pct_ci_high_w_validation_only"),
        ("bonferroni_simultaneous_95pct_fwer_ci_low_w", "bonferroni_simultaneous_95pct_fwer_ci_high_w"),
    ),
}
FORBIDDEN_JSON_KEYS = {
    "household_id", "household_ids", "home_id", "home_ids", "train_household_ids",
    "heldout_household_ids", "fold_roster", "fold_rosters", "household_scores",
    "per_household_scores", "per_household_metrics", "prediction", "predictions",
    "prediction_rows", "predicted_values", "actual", "actuals", "actual_values",
    "result_rows", "records", "timestamp_records", "measurement_rows", "raw_data",
    "raw_observations", "raw_values", "raw_path", "source_path", "source_file_path",
    "working_tree_paths", "sample", "samples", "sample_rows", "data_points",
    "time_series", "timeseries", "readings", "measurement_records", "measurements",
    "measurement_series", "observation_rows", "observations", "values", "series", "rows",
}
WPuQ_ID_PATTERN = re.compile(r"\bSFH\d+\b", re.IGNORECASE)
HOME_ID_PATTERN = re.compile(r"(?:SFH\d+|(?:home|house|household)[_-]\d+)\b", re.IGNORECASE)
LOCAL_FILESYSTEM_PATH_PATTERN = re.compile(
    r"""(?:^|[\s("'`=])(?:/(?!/)\S+|[A-Za-z]:[\\/]\S+|\\\\\S+|~[\\/]\S+|\.\.?[\\/]\S+|(?:data|results?|outputs?|runs?|private|artifacts?)[\\/]\S+)""",
    re.IGNORECASE,
)


def _contains_local_filesystem_path(value: Any) -> bool:
    """Recursively reject local absolute, home-relative, and common relative paths."""
    if isinstance(value, str):
        return bool(LOCAL_FILESYSTEM_PATH_PATTERN.search(value))
    if isinstance(value, dict):
        return any(_contains_local_filesystem_path(item) for item in value.values())
    if isinstance(value, list):
        return any(_contains_local_filesystem_path(item) for item in value)
    return False


ROW_TIME_KEYS = {
    "timestamp", "timestamp_utc", "datetime", "date_time", "ts", "time_utc",
    "t", "time", "date", "time_index", "date_utc", "epoch", "epoch_seconds",
    "unix_time", "unix_timestamp", "timestamp_seconds", "timestamp_ms", "observed_at",
    "captured_at", "recorded_at", "measured_at", "collected_at",
}
ROW_VALUE_KEYS = {
    "active_power_w", "p_tot", "target_w", "prediction", "predictions", "predicted",
    "y_pred", "actual", "actuals", "y_true", "value", "meter_reading", "load_w", "power_w",
    "v", "reading", "measurement", "sample_value", "target", "pred", "observed",
}
ROW_ID_KEYS = {
    "h", "id", "home", "house", "household", "home_id", "household_id", "meter",
    "meter_id", "site", "site_id", "building", "building_id", "premise", "premise_id",
    "property", "property_id",
}
ISO_TIMESTAMP_PATTERN = re.compile(r"\b\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2})?(?:Z|[+-]\d{2}:?\d{2})?\b")
ROW_TIMESTAMP_PATTERN = re.compile(
    r"\b(?:\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{4})"
    r"(?:[ T]\d{1,2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?)?\b"
    r"|\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{1,2},?\s+\d{4}"
    r"(?:\s+\d{1,2}:\d{2}(?::\d{2})?)?\b",
    re.IGNORECASE,
)
NUMERIC_FIELD_PATTERN = re.compile(r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?\Z")
GENERIC_ID_VALUE_PATTERN = re.compile(r"\b[A-Za-z]{1,8}[-_]?\d{1,8}\b")
EPOCH_SECONDS_RANGE = (946684800, 4102444800)
EPOCH_MILLISECONDS_RANGE = (946684800000, 4102444800000)
RUN_MANIFEST_KEYS = frozenset({
    "analysis", "created_utc", "inputs", "outputs", "run_id", "scope_limit",
    "script", "settings", "software",
})
RUN_MANIFEST_ITEM_KEYS = frozenset({"bytes", "filename", "sha256"})
RUN_MANIFEST_SCRIPT_KEYS = frozenset({"filename", "sha256"})
RUN_MANIFEST_SETTINGS_KEYS = frozenset({
    "bootstrap_resamples", "family_size", "familywise_alpha", "fold_scored_household_counts",
    "per_contrast_interval", "percentiles", "resampling_unit", "seed",
})
RUN_MANIFEST_SOFTWARE_KEYS = frozenset({"numpy", "pandas", "python"})
VALIDATION_JSON_KEYS = frozenset({
    "all_methods_share_per_household_score_mask", "bootstrap_resamples", "channels", "checks",
    "family_size", "familywise_alpha", "fold_assignment_same_for_both_channels",
    "households_paired_per_channel", "models", "no_household_id_is_written_to_aggregate_outputs",
    "reference_check", "scored_households_by_fold", "seed", "status",
})
VALIDATION_REFERENCE_CHECK_KEYS = frozenset({"available", "matched", "max_abs_difference_w"})
PRIMARY_CANDIDATE_SOURCE_FILES = frozenset({
    "WPuQ_DATASET_MANIFEST.json", "download_wpuq.py",
    "scripts/wpuq_household_heldout.py", "scripts/compare_wpuq_hour_encodings.py",
    "scripts/validate_wpuq_structure.py",
    "scripts/local_artifact_policy.py", "scripts/validate_package.py",
    "scripts/validate_independent_dataset_gates.py",
    "scripts/validate_external_candidate_review.py",
    "scripts/build_package_manifest.py", "src/provenance.py", "src/strict_json.py",
    "src/wpuq_dataset.py", "src/wpuq_io.py",
})
BOOTSTRAP_CANDIDATE_SOURCE_FILES = frozenset({
    "scripts/reproduce_household_bootstrap.py", "scripts/local_artifact_policy.py",
})
EVIDENCE_REGISTRY_KEYS = frozenset({"schema", "scope", "evidence_items"})
EVIDENCE_ITEM_KEYS = frozenset({
    "evidence_id", "dataset", "doi", "source_url", "status", "run_manifest_sha256",
    "protocol_sha256", "analysis_script_sha256", "source_bundle_sha256", "dataset_sha256",
    "source_manifest_sha256", "git_revision", "unit_label", "unit_count", "row_count",
    "count_basis", "repeats", "folds_per_repeat", "split_count", "bootstrap_replicates",
    "bootstrap_seed", "aggregate_artifacts", "claim_limitations",
})
EVIDENCE_GIT_KEYS = frozenset({"commit", "tree", "working_tree_dirty"})
EVIDENCE_ARTIFACT_KEYS = frozenset({"role", "sha256"})
EVIDENCE_ITEM_STATUS = {
    "ideal_frozen_wpuq_transfer": "completed_prediction_only_external_transfer",
    "uci_appliances_single_building": "captured_run_manifest_dirty_worktree",
    "wpuq_repeated_20x5_two_seed_sensitivity": "completed_two_seed_refit_sensitivity",
    "storenet_source_audit_paused": "paused_before_scoring_semantics_unresolved",
}
EVIDENCE_HASH_FIELDS = (
    "run_manifest_sha256", "protocol_sha256", "analysis_script_sha256",
    "source_bundle_sha256", "dataset_sha256",
)
CLAIM_LEDGER_ROOT_KEYS = frozenset({"schema", "candidate_version", "scope", "claims"})
CLAIM_LEDGER_ITEM_KEYS = frozenset({"claim_id", "status", "permitted_wording", "limits", "evidence_refs"})
CLAIM_LEDGER_CANDIDATE_VERSION = "0.1.0-local-hardening.20261209.18"
CLAIM_LEDGER_SCOPE = (
    "Candidate .18 carries forward the thirteen-source fail-closed screening and adds runtime timestamp-unit handling plus a pre-publication code-stability check. It does not change scoring or claim new independent-dataset evidence; approval and publication status are external to the archive."
)
CLAIM_LEDGER_REFERENCE_TARGETS = {
    "primary_wpuq_protocol": {"kind": "package_file", "path": "protocols/wpuq_2019_household_heldout.json"},
    "prior_verification_record": {"kind": "package_file", "path": "reports/verification-record.md"},
    "cluster_bootstrap_validation": {"kind": "package_file", "path": "outputs/bootstrap/validation.json"},
    "external_evidence_registry": {"kind": "package_file", "path": "reports/external-evidence-registry.json"},
    "refit_source_reconciliation": {"kind": "package_file", "path": "reports/refit-source-reconciliation.md"},
    "ideal_source_reconciliation": {"kind": "package_file", "path": "reports/ideal-source-reconciliation.md"},
    "independent_dataset_pre_score_gates": {
        "kind": "package_file",
        "path": "reports/independent-dataset-pre-score-gates.json",
    },
    "external_candidate_review_gates": {
        "kind": "package_file",
        "path": "reports/external-candidate-review-gates-2026-12-09.json",
    },
    "storenet_source_audit_paused": {
        "kind": "registry_record",
        "path": "reports/external-evidence-registry.json",
        "record_id": "storenet_source_audit_paused",
    },
}
CLAIM_LEDGER_EXPECTED = {
    "wpuq_benchmark": {
        "status": "verified_prior_candidate_only",
        "permitted_wording": "The five-fold WPuQ benchmark remains tied to its declared protocol and reference outputs; candidate .18 adds timestamp-unit decoding and runtime source-stability guards without changing scoring or the protected aggregate results.",
        "limits": [
            "The split holds out households from fitting but uses each test home's observed history for rolling one-step forecasts.",
            "Results are specific to WPuQ and do not establish independent-dataset generalization.",
        ],
        "evidence_refs": ["primary_wpuq_protocol", "prior_verification_record"],
    },
    "wpuq_bootstrap": {
        "status": "conditional_inference_only",
        "permitted_wording": "Four paired comparisons were estimated using 50,000 household-clustered resamples stratified within the fixed five folds.",
        "limits": [
            "Intervals condition on fixed fitted fold models and fold assignment; they do not cover refit or fold-selection uncertainty.",
            "The household-channel persistence contrast includes zero; no directional advantage is supported for that comparison.",
        ],
        "evidence_refs": ["cluster_bootstrap_validation", "prior_verification_record"],
    },
    "external_dataset_generalization": {
        "status": "not_established",
        "permitted_wording": "Historical one-way transfer summaries exist for REFIT, IDEAL, and ENERTALK; candidate .18 carries thirteen independent-source screenings and none cleared all pre-score provenance/protocol gates; no new independent-dataset evaluation was run.",
        "limits": [
            "Do not describe the historical transfer summaries as prospective or population-wide validation.",
            "Do not describe the historical summaries as a fresh reproduction run.",
            "No screened source is approved for scoring; do not infer performance from source availability or a conditional lead.",
        ],
        "evidence_refs": ["external_evidence_registry", "prior_verification_record", "independent_dataset_pre_score_gates", "external_candidate_review_gates"],
    },
    "refit_source_identity": {
        "status": "unresolved",
        "permitted_wording": "The REFIT institutional record lists October 2013 to June 2015, the official raw README says 2013–2014, and local Part2 timestamps span 2014-06-27 to 2015-07-10. The local archive digest matches a secondary mirror only; the institution publishes no archive checksum, so official byte identity is unproven.",
        "limits": [
            "Do not resolve the date mismatch by selecting one source as definitive.",
            "Do not describe the mirror-published digest as an institutional checksum or claim official archive byte identity.",
        ],
        "evidence_refs": ["refit_source_reconciliation", "prior_verification_record"],
    },
    "ideal_source_identity": {
        "status": "selected_members_verified_full_archive_identity_unproven",
        "permitted_wording": "The IDEAL DataShare metadata snapshot reviewed in the 2026-12-09 provenance reassessment lists coverage from 2016-08-10 to 2018-06-30 and identifies household_sensors.zip as bitstream 32316855-78ab-4279-8543-2992b12d322f (15,863,138,394 bytes; repository MD5 11e484d8eca21697c163721cf625c53e). The full archive was not locally hash-verified. All 32 pre-score-locked member files match their recorded sizes and SHA-256 values, supporting selected-payload identity but not full archive or manifest equality.",
        "limits": [
            "Do not describe the official repository MD5 as recomputed over the full local archive.",
            "Do not claim full archive or full manifest byte identity from the 32 selected-member checks.",
        ],
        "evidence_refs": ["ideal_source_reconciliation", "prior_verification_record"],
    },
    "deployment_readiness": {
        "status": "not_established",
        "permitted_wording": "The benchmark does not demonstrate deployment readiness.",
        "limits": [
            "No prospective operational evaluation is documented.",
            "WPuQ alone does not establish broad external generalization.",
        ],
        "evidence_refs": ["external_evidence_registry", "prior_verification_record"],
    },
    "storenet_scoring": {
        "status": "unscored",
        "permitted_wording": "StoreNet performance is unscored; no model, prediction, or metric is reported.",
        "limits": ["Do not infer performance from dataset availability."],
        "evidence_refs": ["storenet_source_audit_paused"],
    },
}


def _json_exact_keys(
    value: Any,
    expected: frozenset[str],
    *,
    rel: str,
    location: str,
    errors: list[str],
) -> bool:
    if not isinstance(value, dict):
        errors.append(f"{rel}: expected a JSON object at {location}")
        return False
    extra = set(value) - expected
    missing = expected - set(value)
    if extra:
        errors.append(f"{rel}: unapproved JSON keys at {location}: {sorted(extra)}")
    if missing:
        errors.append(f"{rel}: required JSON keys missing at {location}: {sorted(missing)}")
    return not extra and not missing


def _bootstrap_json_schema_errors(value: Any, rel: str) -> list[str]:
    """Validate exact shapes for the two bundled JSON artifacts that describe a run."""
    errors: list[str] = []
    if rel == "outputs/bootstrap/run_manifest.json":
        if not _json_exact_keys(value, RUN_MANIFEST_KEYS, rel=rel, location="$", errors=errors):
            return errors
        expected_names = {
            "inputs": {
                "wpuq_2019_household_heldout_metrics.csv",
                "wpuq_2019_household_heldout_folds.csv",
                "wpuq_heldout_bootstrap_reference.csv",
            },
            "outputs": {
                "wpuq_heldout_bootstrap_contrasts.csv",
                "wpuq_heldout_bootstrap_report.md",
                "validation.json",
            },
        }
        for collection, filenames in expected_names.items():
            items = value[collection]
            if not isinstance(items, list) or len(items) != len(filenames):
                errors.append(f"{rel}: {collection} must contain exactly {len(filenames)} approved file records")
                continue
            observed_names = []
            for index, item in enumerate(items):
                location = f"$.{collection}[{index}]"
                _json_exact_keys(
                    item,
                    RUN_MANIFEST_ITEM_KEYS,
                    rel=rel,
                    location=location,
                    errors=errors,
                )
                if not isinstance(item, dict):
                    continue
                filename = item.get("filename")
                if isinstance(filename, str):
                    observed_names.append(filename)
                else:
                    errors.append(f"{rel}: {location}.filename must be a string")
                size = item.get("bytes")
                if isinstance(size, bool) or not isinstance(size, int) or size <= 0:
                    errors.append(f"{rel}: {location}.bytes must be a positive integer")
                if not isinstance(item.get("sha256"), str) or not re.fullmatch(
                    r"[0-9a-f]{64}", item["sha256"]
                ):
                    errors.append(f"{rel}: {location}.sha256 must be a lowercase SHA-256 digest")
            if set(observed_names) != filenames or len(observed_names) != len(filenames):
                errors.append(f"{rel}: {collection} contains an unapproved filename set")

        if _json_exact_keys(
            value["script"], RUN_MANIFEST_SCRIPT_KEYS, rel=rel, location="$.script", errors=errors
        ) and value["script"].get("filename") != "reproduce_household_bootstrap.py":
            errors.append(f"{rel}: script filename is not the approved bootstrap runner")
        if isinstance(value["script"], dict) and not re.fullmatch(
            r"[0-9a-f]{64}", str(value["script"].get("sha256", ""))
        ):
            errors.append(f"{rel}: script.sha256 must be a lowercase SHA-256 digest")
        if _json_exact_keys(
            value["settings"], RUN_MANIFEST_SETTINGS_KEYS, rel=rel, location="$.settings", errors=errors
        ):
            expected_settings = {
                "bootstrap_resamples": 50000,
                "family_size": 4,
                "familywise_alpha": 0.05,
                "fold_scored_household_counts": [8, 8, 7, 6, 5],
                "per_contrast_interval": "central 98.75% percentile interval",
                "percentiles": [0.625, 99.375],
                "resampling_unit": "whole household, stratified within fixed fold",
                "seed": 20261203,
            }
            if value["settings"] != expected_settings:
                errors.append(f"{rel}: settings differ from the approved aggregate-only run")
        if _json_exact_keys(
            value["software"], RUN_MANIFEST_SOFTWARE_KEYS, rel=rel, location="$.software", errors=errors
        ) and not all(isinstance(item, str) for item in value["software"].values()):
            errors.append(f"{rel}: software values must be strings")
        for field in ("analysis", "created_utc", "run_id", "scope_limit"):
            if not isinstance(value[field], str):
                errors.append(f"{rel}: {field} must be a string")
        return errors

    if rel == "outputs/bootstrap/validation.json":
        if not _json_exact_keys(value, VALIDATION_JSON_KEYS, rel=rel, location="$", errors=errors):
            return errors
        if _json_exact_keys(
            value["reference_check"],
            VALIDATION_REFERENCE_CHECK_KEYS,
            rel=rel,
            location="$.reference_check",
            errors=errors,
        ):
            reference_check = value["reference_check"]
            difference = reference_check.get("max_abs_difference_w")
            if (
                reference_check.get("available") is not True
                or reference_check.get("matched") is not True
                or isinstance(difference, bool)
                or not isinstance(difference, (int, float))
                or not math.isfinite(difference)
                or difference < 0
                or difference > 2e-9
            ):
                errors.append(f"{rel}: reference_check does not show a valid matched aggregate reference")
        expected_values = {
            "all_methods_share_per_household_score_mask": True,
            "bootstrap_resamples": 50000,
            "channels": ["household", "heat_pump"],
            "family_size": 4,
            "familywise_alpha": 0.05,
            "fold_assignment_same_for_both_channels": True,
            "households_paired_per_channel": 34,
            "models": ["persistence", "previous_24h", "pooled_lag_calendar"],
            "no_household_id_is_written_to_aggregate_outputs": True,
            "scored_households_by_fold": [8, 8, 7, 6, 5],
            "seed": 20261203,
            "status": "passed",
        }
        for field, expected in expected_values.items():
            if value[field] != expected:
                errors.append(f"{rel}: {field} differs from the approved aggregate-only validation")
        if not isinstance(value["checks"], list) or not all(
            isinstance(item, str) for item in value["checks"]
        ):
            errors.append(f"{rel}: checks must be a list of explanatory strings")
        return errors

    return errors


def _claim_boundary_ledger_errors(value: Any, rel: str, root: Path | None = None) -> list[str]:
    """Pin the claim wording and limits to the reviewed local candidate scope."""
    errors: list[str] = []
    if not _json_exact_keys(value, CLAIM_LEDGER_ROOT_KEYS, rel=rel, location="$", errors=errors):
        return errors
    if value["schema"] != "gridwise-claim-boundary-ledger/v1":
        errors.append(f"{rel}: unsupported claim-boundary ledger schema")
    if value["candidate_version"] != CLAIM_LEDGER_CANDIDATE_VERSION:
        errors.append(f"{rel}: candidate_version differs from the reviewed local candidate")
    if value["scope"] != CLAIM_LEDGER_SCOPE:
        errors.append(f"{rel}: scope differs from the approved claim boundary")
    if _contains_local_filesystem_path(value):
        errors.append(f"{rel}: ledger strings must not contain local filesystem paths")

    claims = value["claims"]
    if not isinstance(claims, list):
        errors.append(f"{rel}: claims must be a list")
        return errors
    observed_ids: list[str] = []
    for index, claim in enumerate(claims):
        location = f"$.claims[{index}]"
        if not _json_exact_keys(claim, CLAIM_LEDGER_ITEM_KEYS, rel=rel, location=location, errors=errors):
            continue
        claim_id = claim["claim_id"]
        if not isinstance(claim_id, str) or claim_id not in CLAIM_LEDGER_EXPECTED:
            errors.append(f"{rel}: {location}.claim_id is not an approved claim")
            continue
        observed_ids.append(claim_id)
        expected = CLAIM_LEDGER_EXPECTED[claim_id]
        for field, expected_value in expected.items():
            if claim[field] != expected_value:
                errors.append(f"{rel}: {location}.{field} differs from the approved claim boundary")
    if set(observed_ids) != set(CLAIM_LEDGER_EXPECTED) or len(observed_ids) != len(CLAIM_LEDGER_EXPECTED):
        errors.append(f"{rel}: claims must contain each approved boundary exactly once")
    expected_references = {
        reference
        for claim in CLAIM_LEDGER_EXPECTED.values()
        for reference in claim["evidence_refs"]
    }
    if expected_references != set(CLAIM_LEDGER_REFERENCE_TARGETS):
        errors.append(f"{rel}: evidence-reference target map does not cover the approved references")
    if root is not None:
        errors.extend(_claim_evidence_reference_errors(root, rel))
    return errors


def _claim_evidence_reference_errors(root: Path, rel: str) -> list[str]:
    """Resolve ledger reference IDs to allowlisted files or exact registry rows."""
    errors: list[str] = []
    registry_cache: dict[str, Any] = {}
    for reference, target in CLAIM_LEDGER_REFERENCE_TARGETS.items():
        path = target["path"]
        relative_path = Path(path)
        if (
            path not in ALLOWED_FILES
            or relative_path.is_absolute()
            or ".." in relative_path.parts
            or relative_path.as_posix() != path
        ):
            errors.append(f"{rel}: evidence reference '{reference}' maps to an unallowlisted artifact")
            continue
        target_path = root / path
        current = root
        linked_parent = False
        for part in relative_path.parts:
            current = current / part
            if current.is_symlink():
                linked_parent = True
                break
        if linked_parent or not _is_regular_file(target_path):
            errors.append(f"{rel}: evidence reference '{reference}' does not resolve to package file '{path}'")
            continue
        if target["kind"] == "package_file":
            continue
        if target["kind"] != "registry_record":
            errors.append(f"{rel}: evidence reference '{reference}' has an unsupported target kind")
            continue
        if path not in registry_cache:
            try:
                registry_cache[path] = strict_json_loads(target_path.read_text(encoding="utf-8"))
            except (OSError, UnicodeError, json.JSONDecodeError):
                registry_cache[path] = None
        registry = registry_cache[path]
        items = registry.get("evidence_items") if isinstance(registry, dict) else None
        matches = [
            item for item in items
            if isinstance(item, dict) and item.get("evidence_id") == target["record_id"]
        ] if isinstance(items, list) else []
        if len(matches) != 1:
            errors.append(
                f"{rel}: evidence reference '{reference}' does not resolve to exactly one registry record"
            )
    return errors


def _external_evidence_registry_errors(value: Any, rel: str) -> list[str]:
    """Validate the selected provenance registry without accepting run-level payloads."""
    errors: list[str] = []
    if not _json_exact_keys(value, EVIDENCE_REGISTRY_KEYS, rel=rel, location="$", errors=errors):
        return errors
    if value["schema"] != "gridwise-selected-evidence-provenance/v1":
        errors.append(f"{rel}: unsupported evidence-registry schema")
    if not isinstance(value["scope"], str) or not value["scope"].strip():
        errors.append(f"{rel}: scope must be a non-empty string")
    if _contains_local_filesystem_path(value):
        errors.append(f"{rel}: registry strings must not contain local filesystem paths")
    items = value["evidence_items"]
    if not isinstance(items, list):
        errors.append(f"{rel}: evidence_items must be a list")
        return errors
    observed_ids: list[str] = []
    for index, item in enumerate(items):
        location = f"$.evidence_items[{index}]"
        if not _json_exact_keys(item, EVIDENCE_ITEM_KEYS, rel=rel, location=location, errors=errors):
            continue
        evidence_id = item["evidence_id"]
        if not isinstance(evidence_id, str) or evidence_id not in EVIDENCE_ITEM_STATUS:
            errors.append(f"{rel}: {location}.evidence_id is not an approved record")
            continue
        observed_ids.append(evidence_id)
        if item["status"] != EVIDENCE_ITEM_STATUS[evidence_id]:
            errors.append(f"{rel}: {location}.status differs from the approved evidence state")
        for field in ("dataset", "doi", "source_url", "unit_label", "count_basis", "claim_limitations"):
            if not isinstance(item[field], str) or not item[field].strip():
                errors.append(f"{rel}: {location}.{field} must be a non-empty string")
        if isinstance(item["source_url"], str) and not item["source_url"].startswith("https://"):
            errors.append(f"{rel}: {location}.source_url must use HTTPS")
        for field in EVIDENCE_HASH_FIELDS:
            digest = item[field]
            if digest is not None and (not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest)):
                errors.append(f"{rel}: {location}.{field} must be null or a lowercase SHA-256 digest")
        source_hashes = item["source_manifest_sha256"]
        if not isinstance(source_hashes, list) or len(source_hashes) > 2:
            errors.append(f"{rel}: {location}.source_manifest_sha256 must be a list of at most two hashes")
        elif any(not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest) for digest in source_hashes):
            errors.append(f"{rel}: {location}.source_manifest_sha256 contains a malformed hash")
        if _json_exact_keys(item["git_revision"], EVIDENCE_GIT_KEYS, rel=rel, location=f"{location}.git_revision", errors=errors):
            revision = item["git_revision"]
            for field in ("commit", "tree"):
                digest = revision[field]
                if digest is not None and (not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{40,64}", digest)):
                    errors.append(f"{rel}: {location}.git_revision.{field} must be null or a Git object ID")
            if revision["working_tree_dirty"] is not None and not isinstance(revision["working_tree_dirty"], bool):
                errors.append(f"{rel}: {location}.git_revision.working_tree_dirty must be boolean or null")
        if isinstance(item["unit_count"], bool) or not isinstance(item["unit_count"], int) or item["unit_count"] <= 0:
            errors.append(f"{rel}: {location}.unit_count must be a positive integer")
        for field in ("row_count", "repeats", "folds_per_repeat", "split_count", "bootstrap_replicates", "bootstrap_seed"):
            count = item[field]
            if count is not None and (isinstance(count, bool) or not isinstance(count, int) or count <= 0):
                errors.append(f"{rel}: {location}.{field} must be null or a positive integer")
        artifacts = item["aggregate_artifacts"]
        if not isinstance(artifacts, list):
            errors.append(f"{rel}: {location}.aggregate_artifacts must be a list")
            artifacts = []
        roles: list[str] = []
        for artifact_index, artifact in enumerate(artifacts):
            artifact_location = f"{location}.aggregate_artifacts[{artifact_index}]"
            if not _json_exact_keys(artifact, EVIDENCE_ARTIFACT_KEYS, rel=rel, location=artifact_location, errors=errors):
                continue
            role = artifact["role"]
            if not isinstance(role, str) or not re.fullmatch(r"[a-z][a-z0-9_]*", role):
                errors.append(f"{rel}: {artifact_location}.role is not a safe logical artifact name")
            else:
                roles.append(role)
            if not isinstance(artifact["sha256"], str) or not re.fullmatch(r"[0-9a-f]{64}", artifact["sha256"]):
                errors.append(f"{rel}: {artifact_location}.sha256 must be a lowercase SHA-256 digest")
        if len(roles) != len(set(roles)):
            errors.append(f"{rel}: {location} contains duplicate aggregate artifact roles")

    if set(observed_ids) != set(EVIDENCE_ITEM_STATUS) or len(observed_ids) != len(EVIDENCE_ITEM_STATUS):
        errors.append(f"{rel}: evidence_items must contain each approved evaluation exactly once")
    if len(observed_ids) == len(EVIDENCE_ITEM_STATUS):
        by_id = {item["evidence_id"]: item for item in items if isinstance(item, dict)}
        uci = by_id.get("uci_appliances_single_building", {})
        repeated = by_id.get("wpuq_repeated_20x5_two_seed_sensitivity", {})
        storenet = by_id.get("storenet_source_audit_paused", {})
        expected = {
            "ideal_frozen_wpuq_transfer": (32, 254132, {"aggregate_report", "equal_household_summary"}),
            "uci_appliances_single_building": (1, 19735, set()),
            "wpuq_repeated_20x5_two_seed_sensitivity": (34, None, {"aggregate_model_summary", "aggregate_paired_mae_contrasts"}),
            "storenet_source_audit_paused": (20, 10511880, {"source_audit_pause_report"}),
        }
        for evidence_id, (units, rows, artifact_roles) in expected.items():
            item = by_id.get(evidence_id, {})
            if item.get("unit_count") != units or (rows is not None and item.get("row_count") != rows):
                errors.append(f"{rel}: {evidence_id} has unexpected aggregate count metadata")
            roles = {artifact.get("role") for artifact in item.get("aggregate_artifacts", []) if isinstance(artifact, dict)}
            if roles != artifact_roles:
                errors.append(f"{rel}: {evidence_id} has an unapproved aggregate artifact role set")
        if (repeated.get("repeats"), repeated.get("folds_per_repeat"), repeated.get("split_count")) != (20, 5, 100):
            errors.append(f"{rel}: repeated WPuQ evidence must retain its declared 20x5/100-split design")
        if uci.get("git_revision", {}).get("working_tree_dirty") is not True:
            errors.append(f"{rel}: UCI evidence must preserve the dirty-worktree caveat")
        if storenet.get("status") != EVIDENCE_ITEM_STATUS["storenet_source_audit_paused"]:
            errors.append(f"{rel}: StoreNet must remain explicitly unscored")
    return errors


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _is_numeric_json_value(value: Any) -> bool:
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return True
    if isinstance(value, float):
        return math.isfinite(value)
    return isinstance(value, str) and bool(NUMERIC_FIELD_PATTERN.fullmatch(value.strip()))


def _looks_like_epoch_timestamp(value: Any) -> bool:
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        number = value
    elif isinstance(value, float) and math.isfinite(value) and value.is_integer():
        number = int(value)
    elif isinstance(value, str) and NUMERIC_FIELD_PATTERN.fullmatch(value.strip()):
        raw = value.strip()
        try:
            if re.fullmatch(r"[+-]?\d+", raw):
                number = int(raw)
            else:
                parsed = float(raw)
                if not math.isfinite(parsed) or not parsed.is_integer():
                    return False
                number = int(parsed)
        except (OverflowError, ValueError):
            return False
    else:
        return False
    return (
        EPOCH_SECONDS_RANGE[0] <= number <= EPOCH_SECONDS_RANGE[1]
        or EPOCH_MILLISECONDS_RANGE[0] <= number <= EPOCH_MILLISECONDS_RANGE[1]
    )


def _is_json_timestamp_value(key: str, value: Any) -> bool:
    if key.strip().lower() not in ROW_TIME_KEYS:
        return False
    if isinstance(value, str) and ROW_TIMESTAMP_PATTERN.fullmatch(value.strip()):
        return True
    return _looks_like_epoch_timestamp(value)


def _positional_timestamp_value_row(value: list[Any]) -> bool:
    timestamp_positions = {
        index
        for index, item in enumerate(value)
        if (isinstance(item, str) and ROW_TIMESTAMP_PATTERN.fullmatch(item.strip()))
        or _looks_like_epoch_timestamp(item)
    }
    return bool(timestamp_positions) and any(
        _is_numeric_json_value(item)
        for index, item in enumerate(value)
        if index not in timestamp_positions
    )


def _delimited_timestamp_value_row(value: str) -> bool:
    fields = [field.strip().strip("` ") for field in re.split(r"[,;\t|]", value.strip().strip("| "))]
    if len(fields) < 2:
        return False
    has_timestamp = any(ROW_TIMESTAMP_PATTERN.fullmatch(field) for field in fields)
    has_numeric_value = any(NUMERIC_FIELD_PATTERN.fullmatch(field) for field in fields)
    return has_timestamp and has_numeric_value


def check(condition: bool, message: str, failures: list[str]) -> None:
    if not condition:
        failures.append(message)


def _is_regular_file(path: Path) -> bool:
    try:
        return stat.S_ISREG(path.lstat().st_mode)
    except OSError:
        return False


def package_inventory(root: Path) -> tuple[set[str], set[str], set[str]]:
    """Return non-directory entries, symlinks, and regular files with multiple links."""
    entries: set[str] = set()
    symlinks: set[str] = set()
    hardlinks: set[str] = set()
    for path in root.rglob("*"):
        rel = path.relative_to(root).as_posix()
        if path.is_symlink():
            entries.add(rel)
            symlinks.add(rel)
        elif not path.is_dir():
            entries.add(rel)
            try:
                info = path.lstat()
            except OSError:
                continue
            if stat.S_ISREG(info.st_mode) and info.st_nlink != 1:
                hardlinks.add(rel)
    return entries, symlinks, hardlinks


def unapproved_files(existing: set[str]) -> list[str]:
    """Return every path outside the package's explicit file allowlist."""
    return sorted(existing - ALLOWED_FILES)


def manifest_coverage_errors(manifest_paths: set[str], existing: set[str]) -> dict[str, list[str]]:
    """Compare manifest entries with every non-metadata file in the package."""
    expected = existing - META
    return {
        "missing": sorted(expected - manifest_paths),
        "unexpected": sorted(manifest_paths - expected),
    }


def manifest_build_errors(
    existing: set[str], symlinks: set[str], hardlinks: set[str] | None = None
) -> list[str]:
    """Preflight the exact inventory before a publishable manifest is written."""
    errors: list[str] = []
    missing = sorted(ALLOWED_FILES - existing)
    unexpected = unapproved_files(existing)
    if missing:
        errors.append(f"Required package files missing: {missing}")
    if unexpected:
        errors.append(f"Unapproved files present: {unexpected}")
    if symlinks:
        errors.append(f"Symlinks are not allowed in the package: {sorted(symlinks)}")
    if hardlinks:
        errors.append(f"Hard-linked files are not allowed in the package: {sorted(hardlinks)}")
    return errors


def _json_data_errors(value: Any, rel: str, root: Path | None = None) -> list[str]:
    errors: list[str] = []
    if rel in {"outputs/bootstrap/run_manifest.json", "outputs/bootstrap/validation.json"}:
        errors.extend(_bootstrap_json_schema_errors(value, rel))
    if rel == "reports/external-evidence-registry.json":
        errors.extend(_external_evidence_registry_errors(value, rel))
    if rel == "reports/claim-boundary-ledger.json":
        errors.extend(_claim_boundary_ledger_errors(value, rel, root))

    def walk(node: Any, location: str) -> None:
        if isinstance(node, dict):
            normalized_items = {
                str(key).strip().lower(): (key, child)
                for key, child in node.items()
            }
            keys = set(normalized_items)
            timestamp_keys = {
                key for key, (_, child) in normalized_items.items()
                if _is_json_timestamp_value(key, child)
            }
            numeric_payload = any(
                _is_numeric_json_value(child)
                for key, (_, child) in normalized_items.items()
                if key not in timestamp_keys
            )
            row_shaped = bool(keys & ROW_TIME_KEYS and keys & ROW_VALUE_KEYS) or bool(
                timestamp_keys and numeric_payload
            )
            if row_shaped:
                errors.append(f"{rel}: timestamp-level measurement/prediction record at {location}")
                if keys & ROW_ID_KEYS:
                    errors.append(f"{rel}: household-like identifier alias in row-shaped JSON record at {location}")
            for key, child in node.items():
                normalized = str(key).strip().lower()
                is_identifier_key = normalized in ROW_ID_KEYS or (
                    normalized.endswith("_id")
                    and normalized not in {
                        "run_id", "protocol_id", "dataset_id", "benchmark_id",
                        "artifact_id", "model_id", "analysis_id", "study_id",
                    }
                )
                if (
                    is_identifier_key
                    and isinstance(child, str)
                    and GENERIC_ID_VALUE_PATTERN.search(child)
                    and any(
                        _is_numeric_json_value(other)
                        for other_key, other in node.items()
                        if str(other_key).strip().lower() != normalized
                    )
                ):
                    errors.append(f"{rel}: household-like identifier paired with numeric record data at {location}")
                if HOME_ID_PATTERN.search(str(key)):
                    errors.append(f"{rel}: household-like identifier in JSON dictionary key at {location}")
                if normalized in FORBIDDEN_JSON_KEYS:
                    errors.append(f"{rel}: prohibited data field '{key}' at {location}")
                if normalized in {"households", "homes"} and isinstance(child, (list, dict)):
                    errors.append(f"{rel}: household roster-like collection at {location}.{key}")
                if normalized == "folds" and isinstance(child, list) and any(isinstance(item, dict) for item in child):
                    errors.append(f"{rel}: fold-detail collection at {location}.{key}")
                walk(child, f"{location}.{key}")
        elif isinstance(node, list):
            if _positional_timestamp_value_row(node):
                errors.append(f"{rel}: timestamp/value positional record at {location}")
            for index, child in enumerate(node):
                walk(child, f"{location}[{index}]")
        elif isinstance(node, str):
            if HOME_ID_PATTERN.search(node):
                errors.append(f"{rel}: household-like identifier in text at {location}")
            if _delimited_timestamp_value_row(node):
                errors.append(f"{rel}: timestamp/value row-like text at {location}")

    walk(value, "$" )
    return errors


def _csv_data_errors(root: Path, rel: str) -> list[str]:
    errors: list[str] = []
    path = root / rel
    expected_header = CSV_SCHEMAS.get(rel)
    if expected_header is None:
        return [f"{rel}: CSV is not an explicitly approved aggregate artifact"]
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            header = tuple(reader.fieldnames or ())
            rows = list(reader)
    except (OSError, UnicodeError, csv.Error) as exc:
        return [f"{rel}: CSV could not be parsed ({exc})"]
    if header != expected_header:
        errors.append(f"{rel}: CSV header differs from the approved aggregate schema")
        return errors
    if len(rows) != CSV_ROW_COUNTS[rel]:
        errors.append(f"{rel}: expected {CSV_ROW_COUNTS[rel]} aggregate rows, found {len(rows)}")
    expected_pairs = (
        {(channel, model) for channel in SUMMARY_CHANNELS for model in SUMMARY_MODELS}
        if rel == "outputs/wpuq_2019_household_heldout_summary.csv"
        else {(channel, baseline) for channel in SUMMARY_CHANNELS for baseline in BOOTSTRAP_BASELINES}
    )
    pair_fields = ("channel", "model") if rel == "outputs/wpuq_2019_household_heldout_summary.csv" else ("channel", "baseline")
    pairs = {(row.get(pair_fields[0]), row.get(pair_fields[1])) for row in rows}
    if pairs != expected_pairs or len(pairs) != len(rows):
        errors.append(f"{rel}: rows are not the approved aggregate channel/model contrasts")
    for row_number, row in enumerate(rows, start=2):
        if rel != "outputs/wpuq_2019_household_heldout_summary.csv" and row.get("n_households") != "34":
            errors.append(f"{rel}:{row_number}: expected aggregate sample count of 34")
        if rel == "outputs/wpuq_2019_household_heldout_summary.csv" and row.get("households_scored") != "34":
            errors.append(f"{rel}:{row_number}: expected aggregate sample count of 34")
        for column, raw in row.items():
            if column in NONNUMERIC_CSV_COLUMNS:
                if raw not in CSV_TEXT_VALUES.get(column, set()):
                    errors.append(f"{rel}:{row_number}: unapproved text value in aggregate field '{column}'")
                if HOME_ID_PATTERN.search(str(raw)):
                    errors.append(f"{rel}:{row_number}: household-like identifier in CSV text")
                continue
            if WPuQ_ID_PATTERN.search(str(raw)):
                errors.append(f"{rel}:{row_number}: WPuQ-shaped household identifier in CSV")
            try:
                numeric = float(raw)
            except (TypeError, ValueError):
                errors.append(f"{rel}:{row_number}: nonnumeric aggregate field '{column}'")
                continue
            if not math.isfinite(numeric):
                errors.append(f"{rel}:{row_number}: non-finite aggregate field '{column}'")
            elif column in NONNEGATIVE_METRIC_COLUMNS and numeric < 0:
                errors.append(f"{rel}:{row_number}: negative MAE/RMSE aggregate '{column}'")
        if rel == "outputs/wpuq_2019_household_heldout_summary.csv":
            for column in ("households_better_than_persistence", "households_better_than_previous_24h"):
                try:
                    count = float(row[column])
                except (TypeError, ValueError):
                    errors.append(f"{rel}:{row_number}: invalid household count '{column}'")
                    continue
                if not math.isfinite(count) or not count.is_integer() or not 0 <= count <= 34:
                    errors.append(f"{rel}:{row_number}: invalid household count '{column}'")
        else:
            try:
                wins, ties, losses = (float(row[name]) for name in (
                    "household_model_wins", "household_ties", "household_model_losses"
                ))
                n_households = float(row["n_households"])
            except (TypeError, ValueError):
                continue
            if not all(value.is_integer() for value in (wins, ties, losses, n_households)):
                errors.append(f"{rel}:{row_number}: household outcome counts must be integers")
                continue
            if any(value < 0 for value in (wins, ties, losses, n_households)):
                errors.append(f"{rel}:{row_number}: household outcome counts must be non-negative")
            if wins + ties + losses != n_households:
                errors.append(f"{rel}:{row_number}: household outcome counts do not sum to n_households")
            for low, high in CI_COLUMN_PAIRS[rel]:
                try:
                    ordered = float(row[low]) <= float(row[high])
                except (TypeError, ValueError):
                    continue
                if not ordered:
                    errors.append(f"{rel}:{row_number}: confidence interval lower bound exceeds upper bound")
    return errors


def _markdown_data_errors(root: Path, rel: str) -> list[str]:
    try:
        text = (root / rel).read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        return [f"{rel}: Markdown could not be read ({exc})"]
    errors = []
    if HOME_ID_PATTERN.search(text):
        errors.append(f"{rel}: household-like identifier in Markdown")
    lines = text.splitlines()
    in_fence = False
    fence_language = ""
    fence_start = 0
    fence_char = ""
    fence_lines: list[str] = []
    for index, line in enumerate(lines):
        fence_marker = re.match(r"^\s*(```+|~~~+)\s*([A-Za-z0-9_-]*)\s*$", line)
        if fence_marker:
            marker, language = fence_marker.groups()
            if not in_fence:
                in_fence = True
                fence_language = language.lower()
                fence_start = index + 1
                fence_char = marker[0]
                fence_lines = []
                continue
            if marker[0] == fence_char:
                if fence_language == "json":
                    try:
                        value = strict_json_loads("\n".join(fence_lines))
                    except json.JSONDecodeError as exc:
                        errors.append(f"{rel}:{fence_start}: fenced JSON could not be parsed ({exc})")
                    else:
                        errors.extend(_json_data_errors(value, rel, root))
                in_fence = False
                fence_language = ""
                fence_char = ""
                fence_lines = []
                continue
        if in_fence and fence_language == "json":
            fence_lines.append(line)
            continue
        if _delimited_timestamp_value_row(line):
            errors.append(f"{rel}:{index + 1}: timestamp-like Markdown table row")
        fields = {
            re.sub(r"[^a-z0-9_]+", "", field.strip().strip("` ").lower())
            for field in re.split(r"[,;\t|]", line.strip().strip("| "))
        }
        if fields & ROW_TIME_KEYS and fields & ROW_VALUE_KEYS:
            errors.append(f"{rel}:{index + 1}: row-level field in a Markdown table header")
    if in_fence and fence_language == "json":
        errors.append(f"{rel}:{fence_start}: fenced JSON block is not closed")
    return errors


def shareable_content_errors(root: Path, paths: set[str], symlinks: set[str] | None = None) -> list[str]:
    """Fail closed on structured row-level content and unreviewed aggregate schemas."""
    links = symlinks or set()
    errors: list[str] = []
    for rel in sorted(paths):
        if rel in links:
            continue
        path = root / rel
        if not _is_regular_file(path):
            continue
        if path.suffix.lower() == ".csv":
            errors.extend(_csv_data_errors(root, rel))
        elif path.suffix.lower() == ".json":
            try:
                value = strict_json_loads(path.read_text(encoding="utf-8"))
            except (OSError, UnicodeError, json.JSONDecodeError) as exc:
                errors.append(f"{rel}: JSON could not be parsed ({exc})")
            else:
                errors.extend(_json_data_errors(value, rel, root))
        elif path.suffix.lower() == ".md":
            errors.extend(_markdown_data_errors(root, rel))
        elif path.suffix.lower() == ".txt" or path.name == "LICENSE":
            try:
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeError) as exc:
                errors.append(f"{rel}: text file could not be read ({exc})")
            else:
                if WPuQ_ID_PATTERN.search(text):
                    errors.append(f"{rel}: WPuQ-shaped household identifier in text file")
    return errors


def supported_python(version_info: Any) -> bool:
    """Return whether a Python version is within the package's declared 3.12 line."""
    return tuple(version_info[:2]) == (3, 12)


def runtime_policy_errors(root: Path, version_info: Any = sys.version_info) -> list[str]:
    path = root / "pyproject.toml"
    if not _is_regular_file(path):
        return ["pyproject.toml: runtime metadata must be a regular file"]
    try:
        metadata = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, tomllib.TOMLDecodeError) as exc:
        return [f"pyproject.toml: runtime metadata could not be parsed ({exc})"]
    project = metadata.get("project")
    if not isinstance(project, dict):
        return ["pyproject.toml: project metadata must be a table"]
    requires_python = project.get("requires-python")
    errors = []
    if project.get("version") != "0.1.0":
        errors.append("pyproject.toml project version must remain the base version 0.1.0")
    if requires_python != ">=3.12,<3.13":
        errors.append("pyproject.toml must constrain Python to >=3.12,<3.13")
    if not supported_python(version_info):
        errors.append(f"Python {version_info.major}.{version_info.minor} is outside the supported 3.12.x line")
    return errors


def _safe_checksum_relpath(rel: str) -> bool:
    if not rel or "\\" in rel:
        return False
    path = PurePosixPath(rel)
    return not path.is_absolute() and all(part not in {"", ".", ".."} for part in path.parts) and path.as_posix() == rel


def verify_checksum_file(
    failures: list[str],
    root: Path = ROOT,
    expected_paths: set[str] | None = None,
) -> int:
    """Verify checksums, safe relative paths, unique entries, and exact inventory coverage."""
    checksum_path = root / "SHA256SUMS"
    if not checksum_path.is_file():
        failures.append("SHA256SUMS is missing")
        return 0
    if expected_paths is None:
        inventory, _, _ = package_inventory(root)
        expected_paths = inventory - {"SHA256SUMS"}

    listed: dict[str, str] = {}
    for line in checksum_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            failures.append("Blank lines are not allowed in SHA256SUMS")
            continue
        try:
            expected, rel = line.split("  ", 1)
        except ValueError:
            failures.append(f"Malformed checksum line: {line[:100]}")
            continue
        if not re.fullmatch(r"[0-9a-fA-F]{64}", expected):
            failures.append(f"Malformed SHA-256 digest for path: {rel[:100]}")
            continue
        if not _safe_checksum_relpath(rel):
            failures.append(f"Unsafe checksum path: {rel[:100]}")
            continue
        if rel in listed:
            failures.append(f"Duplicate checksum path: {rel}")
            continue
        listed[rel] = expected.lower()

    missing = sorted(expected_paths - set(listed))
    unexpected = sorted(set(listed) - expected_paths)
    if missing:
        failures.append(f"SHA256SUMS is missing entries: {missing}")
    if unexpected:
        failures.append(f"SHA256SUMS has unexpected entries: {unexpected}")

    verified = 0
    for rel, expected in listed.items():
        if rel not in expected_paths:
            continue
        target = root / rel
        if target.is_symlink():
            failures.append(f"Checksum target is a symlink: {rel}")
        elif not target.is_file():
            failures.append(f"Checksum target missing: {rel}")
        elif sha256(target) != expected:
            failures.append(f"Checksum mismatch: {rel}")
        else:
            verified += 1
    return verified


def write_checksum_file(root: Path) -> int:
    """Write deterministic checksums for every regular file except SHA256SUMS itself."""
    root = Path(root).absolute()
    with snapshot_package_tree(root) as (snapshot_root, issues):
        errors = package_snapshot_errors(issues)
        if errors:
            raise ValueError("Cannot checksum a package with unsafe filesystem entries:\n- " + "\n- ".join(errors))
        paths = sorted(
            path for path in snapshot_root.rglob("*")
            if path.is_file() and not path.is_symlink() and path.relative_to(snapshot_root).as_posix() != "SHA256SUMS"
        )
        checksum_text = "".join(
            f"{sha256(path)}  {path.relative_to(snapshot_root).as_posix()}\n" for path in paths
        )
    with open_private_output(root / "SHA256SUMS", label="package checksum metadata") as stream:
        stream.write(checksum_text)
    return len(paths)


def _package_tree_fingerprint(root: Path, *, exclude: set[str] | None = None) -> tuple[tuple[str, str], ...]:
    """Hash a snapshot inventory so source-tree changes during validation are detectable."""
    excluded = exclude or set()
    existing, _, _ = package_inventory(root)
    return tuple(
        (rel, sha256(root / rel))
        for rel in sorted(existing - excluded)
    )


def _manifest_errors(root: Path, existing: set[str], failures: list[str]) -> dict[str, list[str]]:
    coverage = {"missing": [], "unexpected": []}
    manifest_path = root / "package-manifest.json"
    if not manifest_path.is_file():
        failures.append("package-manifest.json is missing")
        return coverage
    try:
        manifest = strict_json_loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        failures.append(f"package-manifest.json could not be parsed: {exc}")
        return coverage
    items = manifest.get("files", [])
    if not isinstance(items, list):
        failures.append("package-manifest.json files must be a list")
        return coverage
    if manifest.get("manifest_version") != 2:
        failures.append("package-manifest.json manifest_version must be 2")
    if manifest.get("package") != "GridWise Benchmark Reproducibility Package":
        failures.append("package-manifest.json has an unexpected package name")
    if manifest.get("files_count") != len(items):
        failures.append("package-manifest.json files_count differs from the number of manifest items")
    try:
        protocol = strict_json_loads((root / "protocols/wpuq_2019_household_heldout.json").read_text(encoding="utf-8"))
        candidate = protocol.get("local_candidate", {})
        expected_version = candidate.get("version") if isinstance(candidate, dict) else None
        expected_status = protocol.get("status")
        if manifest.get("version") != expected_version:
            failures.append("package-manifest.json version differs from the primary protocol candidate version")
        if manifest.get("status") != expected_status:
            failures.append("package-manifest.json status differs from the primary protocol status")
    except (OSError, UnicodeError, json.JSONDecodeError):
        pass
    manifest_paths: set[str] = set()
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("path"), str):
            failures.append("package-manifest.json contains a malformed file record")
            continue
        rel = item["path"]
        if not _safe_checksum_relpath(rel):
            failures.append(f"Unsafe package manifest path: {rel}")
            continue
        if rel in manifest_paths:
            failures.append(f"Duplicate package manifest path: {rel}")
            continue
        manifest_paths.add(rel)
    coverage = manifest_coverage_errors(manifest_paths, existing)
    if coverage["missing"] or coverage["unexpected"]:
        failures.append(f"Package manifest file set mismatch: {coverage}")
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("path"), str):
            continue
        rel = item["path"]
        if not _safe_checksum_relpath(rel):
            continue
        target = root / rel
        if not target.is_file():
            failures.append(f"Manifest file missing: {rel}")
            continue
        declared_bytes = item.get("bytes")
        if (
            isinstance(declared_bytes, bool)
            or not isinstance(declared_bytes, int)
            or declared_bytes != target.stat().st_size
        ):
            failures.append(f"Manifest size mismatch: {rel}")
        if not isinstance(item.get("sha256"), str) or sha256(target) != item["sha256"]:
            failures.append(f"Manifest hash mismatch: {rel}")
    return coverage


def _source_hash_errors(root: Path, failures: list[str]) -> int:
    protocol_path = root / "protocols/wpuq_2019_household_heldout.json"
    if not protocol_path.is_file():
        failures.append("WPuQ household-heldout protocol is missing")
        return 0
    try:
        protocol = strict_json_loads(protocol_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        failures.append(f"WPuQ household-heldout protocol could not be parsed: {exc}")
        return 0
    revision = protocol.get("source_revision", {})
    historical = revision.get("source_files_sha256", {})
    candidate = protocol.get("local_candidate", {}).get("source_files_sha256", {})
    if not isinstance(historical, dict) or not isinstance(candidate, dict):
        failures.append("Protocol source hash maps must be objects")
        return 0
    checked = 0
    if set(candidate) != PRIMARY_CANDIDATE_SOURCE_FILES:
        failures.append("Primary local-candidate source hash map must exactly match the approved candidate pin set")
    overrides = set(candidate)
    for mapping_name, mapping in (("captured run", historical), ("local candidate", candidate)):
        for rel, expected in mapping.items():
            if not isinstance(rel, str) or not _safe_checksum_relpath(rel):
                failures.append(f"Unsafe {mapping_name} source-hash path: {rel}")
                continue
            if not isinstance(expected, str) or not re.fullmatch(r"[0-9a-f]{64}", expected):
                failures.append(f"Malformed {mapping_name} source hash for {rel}")
                continue
            target = root / rel
            if not target.is_file():
                failures.append(f"Pinned source file missing: {rel}")
                continue
            checked += 1
            if mapping_name == "captured run" and rel in overrides:
                # Preserve historical run hashes; the candidate map below pins its guarded code.
                continue
            if sha256(target) != expected:
                failures.append(f"{mapping_name.title()} source hash differs: {rel}")

    check(protocol.get("dataset", {}).get("included_in_package") is False,
          "Protocol must state raw dataset is not bundled", failures)
    check(protocol.get("split_and_leakage_controls", {}).get("household_roster_included") is False,
          "Protocol must state household roster is excluded", failures)
    check(protocol.get("local_candidate", {}).get("sensitive_outputs_outside_package") is True,
          "Local candidate protocol must require sensitive outputs outside the package", failures)
    return checked


def _bootstrap_source_hash_errors(root: Path, failures: list[str]) -> int:
    """Verify the candidate bootstrap code pin separately from historical run metadata."""
    protocol_path = root / "protocols/wpuq_heldout_cluster_bootstrap.json"
    if not protocol_path.is_file():
        failures.append("WPuQ bootstrap protocol is missing")
        return 0
    try:
        protocol = strict_json_loads(protocol_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        failures.append(f"WPuQ bootstrap protocol could not be parsed: {exc}")
        return 0
    if not isinstance(protocol, dict):
        failures.append("WPuQ bootstrap protocol must be a JSON object")
        return 0
    candidate = protocol.get("local_candidate", {})
    source_hashes = candidate.get("source_files_sha256") if isinstance(candidate, dict) else None
    if not isinstance(source_hashes, dict):
        failures.append("Bootstrap local-candidate source hash map must be an object")
        return 0
    if set(source_hashes) != BOOTSTRAP_CANDIDATE_SOURCE_FILES:
        failures.append("Bootstrap local-candidate source hash map must exactly match the approved candidate pin set")
    checked = 0
    for rel, expected in source_hashes.items():
        if not isinstance(rel, str) or not _safe_checksum_relpath(rel):
            failures.append(f"Unsafe bootstrap candidate source-hash path: {rel}")
            continue
        if not isinstance(expected, str) or not re.fullmatch(r"[0-9a-f]{64}", expected):
            failures.append(f"Malformed bootstrap candidate source hash for {rel}")
            continue
        target = root / rel
        if not target.is_file():
            failures.append(f"Bootstrap candidate source file missing: {rel}")
            continue
        checked += 1
        if sha256(target) != expected:
            failures.append(f"Bootstrap candidate source hash differs: {rel}")
    return checked


def _evidence_scope_errors(root: Path) -> list[str]:
    errors: list[str] = []
    readme_path = root / "README.md"
    if not _is_regular_file(readme_path):
        return ["README.md must be a regular file for evidence-scope checks"]
    try:
        text = readme_path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        return [f"README.md could not be read for evidence-scope checks: {exc}"]
    required_statements = (
        ("20×5 WPuQ two-seed sensitivity", "Summary evidence only"),
        ("WPuQ→IDEAL frozen-model transfer", "Summary evidence only"),
        ("StoreNet", "Not scored"),
    )
    for subject, status in required_statements:
        matching_lines = [line for line in text.splitlines() if subject in line]
        if not matching_lines or not any(status in line for line in matching_lines):
            errors.append(f"README.md must keep {subject} explicitly marked '{status}'")
    return errors


def _candidate_metadata_errors(root: Path) -> list[str]:
    """Check both README locales against the primary protocol metadata."""
    protocol_path = root / "protocols/wpuq_2019_household_heldout.json"
    if not _is_regular_file(protocol_path):
        return ["Primary protocol must be a regular file for candidate metadata checks"]
    try:
        protocol = strict_json_loads(protocol_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        return [f"Primary protocol could not be read for candidate metadata checks: {exc}"]
    candidate = protocol.get("local_candidate", {})
    version = candidate.get("version") if isinstance(candidate, dict) else None
    status = protocol.get("status")
    if not isinstance(version, str) or not isinstance(status, str):
        return ["Primary protocol must declare local_candidate.version and status strings"]
    errors = []
    for rel in ("README.md", "README.fa.md"):
        if not _is_regular_file(root / rel):
            errors.append(f"{rel} must be a regular file for candidate metadata checks")
            continue
        try:
            text = (root / rel).read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            errors.append(f"{rel} could not be read for candidate metadata checks: {exc}")
            continue
        if version not in text:
            errors.append(f"{rel} does not contain the primary protocol candidate version")
        if rel == "README.md":
            if status not in text:
                errors.append(f"{rel} does not contain the primary protocol status")
        elif "وضعیت تأیید و انتشار خارج از این آرشیو نگهداری می‌شود" not in text:
            errors.append(f"{rel} does not contain the localized primary protocol status")
    return errors


def _verification_record_errors(root: Path) -> list[str]:
    """Require version-specific verification headings and an explicit evidence boundary."""
    protocol_path = root / "protocols/wpuq_2019_household_heldout.json"
    try:
        protocol = strict_json_loads(protocol_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        return [f"Primary protocol could not be read for verification-record checks: {exc}"]
    candidate = protocol.get("local_candidate", {})
    version = candidate.get("version") if isinstance(candidate, dict) else None
    if not isinstance(version, str) or not version:
        return ["Primary protocol must declare a candidate version for verification-record checks"]
    suffix = version.rsplit(".", 1)[-1]
    expected_headings = {
        "reports/verification-record.md": f"## Fresh verification of local hardening candidate .{suffix}",
        "reports/verification-record.fa.md": f"## راستی‌آزمایی تازهٔ کاندید سخت‌سازی محلی .{suffix}",
    }
    errors = []
    for rel, heading in expected_headings.items():
        path = root / rel
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            errors.append(f"{rel} could not be read: {exc}")
            continue
        if version not in "\n".join(text.splitlines()[:4]):
            errors.append(f"{rel} header does not identify candidate version {version}")
        if heading not in text.splitlines():
            errors.append(f"{rel} has no version-specific verification section for candidate {version}")
        is_current_candidate_five = version.endswith(".5")
        if rel.endswith(".md") and not rel.endswith(".fa.md"):
            scope_lines = [line for line in text.splitlines() if line.startswith("**Record scope:**")]
            required_scope_tokens = ["historical evidence", "do not certify"]
            if is_current_candidate_five:
                required_scope_tokens.extend((".4", ".5"))
            if not scope_lines or not all(token in scope_lines[0] for token in required_scope_tokens):
                errors.append(f"{rel} must explicitly separate historical evidence from current candidate verification")
        else:
            scope_lines = [line for line in text.splitlines() if line.startswith("**دامنهٔ ثبت:")]
            required_scope_tokens = ["شواهد تاریخی", "تأیید نمی"]
            if is_current_candidate_five:
                required_scope_tokens.extend((".4", ".5"))
            if not scope_lines or not all(token in scope_lines[0] for token in required_scope_tokens):
                errors.append(f"{rel} must explicitly separate historical evidence from current candidate verification")
    return errors


def _validate_once(root: Path) -> tuple[dict[str, Any], list[str]]:
    failures: list[str] = []
    existing, symlinks, hardlinks = package_inventory(root)
    missing_required = sorted(ALLOWED_FILES - existing)
    unexpected = unapproved_files(existing)
    check(not missing_required, f"Required package files missing: {missing_required}", failures)
    check(not unexpected, f"Unapproved files present: {unexpected}", failures)
    check(not symlinks, f"Symlinks are not allowed in the package: {sorted(symlinks)}", failures)
    check(not hardlinks, f"Hard-linked files are not allowed in the package: {sorted(hardlinks)}", failures)
    nonregular = sorted(rel for rel in existing if not (root / rel).is_symlink() and not (root / rel).is_file())
    check(not nonregular, f"Nonregular filesystem entries are not allowed: {nonregular}", failures)

    forbidden_suffixes = {".h5", ".hdf5", ".parquet", ".feather", ".pickle", ".pkl"}
    forbidden_paths = [
        rel for rel in sorted(existing)
        if Path(rel).suffix.lower() in forbidden_suffixes or rel.endswith(".csv.gz")
    ]
    check(not forbidden_paths, f"Potential raw or run-level files present: {forbidden_paths}", failures)

    content_errors = shareable_content_errors(root, existing, symlinks)
    failures.extend(content_errors)
    independent_gate_errors = independent_dataset_gate_errors(root)
    external_gate_errors = external_candidate_review_gate_errors(root)
    failures.extend(independent_gate_errors)
    failures.extend(external_gate_errors)
    failures.extend(_candidate_metadata_errors(root))
    failures.extend(_verification_record_errors(root))
    failures.extend(_evidence_scope_errors(root))
    failures.extend(runtime_policy_errors(root))
    manifest_coverage = _manifest_errors(root, existing, failures)
    checked_source_hashes = _source_hash_errors(root, failures)
    checked_source_hashes += _bootstrap_source_hash_errors(root, failures)

    validation = {
        "validated_utc": datetime.now(UTC).isoformat(),
        "status": "passed" if not failures else "failed",
        "required_files": len(REQUIRED),
        "allowlisted_files": len(ALLOWED_FILES),
        "manifest_file_set_scan": "passed" if not manifest_coverage["missing"] and not manifest_coverage["unexpected"] else "failed",
        "manifest_missing_files": manifest_coverage["missing"],
        "manifest_unexpected_files": manifest_coverage["unexpected"],
        "source_hash_entries_checked": checked_source_hashes,
        "shareable_content_scan": "passed" if not content_errors else "failed",
        "independent_dataset_gate_scan": "passed" if not independent_gate_errors else "failed",
        "external_candidate_review_gate_scan": "passed" if not external_gate_errors else "failed",
        "evidence_scope_scan": "passed" if not _evidence_scope_errors(root) else "failed",
        "runtime_policy_scan": "passed" if not runtime_policy_errors(root) else "failed",
        "raw_dataset_or_run_level_file_scan": "passed" if not forbidden_paths else "failed",
        "strict_file_allowlist_scan": "passed" if not unexpected and not symlinks and not hardlinks else "failed",
        "unapproved_files": unexpected,
        "symlinks": sorted(symlinks),
        "hardlinks": sorted(hardlinks),
        "nonregular_entries": nonregular,
        "failures": failures,
        "scope_note": (
            "Package-integrity and release-boundary checks do not validate model performance. "
            "In-package hashes detect inconsistency but do not establish authenticity; compare an "
            "independently trusted digest or signature before relying on a release."
        ),
    }
    return validation, failures


def _stored_validation_errors(
    root: Path,
    expected_count: int,
    expected_validation: dict[str, Any] | None = None,
) -> list[str]:
    path = root / "package-validation.json"
    try:
        stored = strict_json_loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        return [f"package-validation.json could not be parsed: {exc}"]
    if not isinstance(stored, dict):
        return ["package-validation.json must contain a JSON object"]
    errors = []
    if stored.get("status") != "passed":
        errors.append("package-validation.json does not record a passed validation")
    if stored.get("checksums_verified") != expected_count:
        errors.append("package-validation.json checksum count differs from the current package inventory")
    if stored.get("checksum_entries_expected") != expected_count:
        errors.append("package-validation.json expected checksum count differs from the current inventory")
    if expected_validation is not None:
        stable_fields = (
            "status",
            "required_files",
            "allowlisted_files",
            "manifest_file_set_scan",
            "manifest_missing_files",
            "manifest_unexpected_files",
            "source_hash_entries_checked",
            "shareable_content_scan",
            "independent_dataset_gate_scan",
            "external_candidate_review_gate_scan",
            "evidence_scope_scan",
            "runtime_policy_scan",
            "raw_dataset_or_run_level_file_scan",
            "strict_file_allowlist_scan",
            "unapproved_files",
            "symlinks",
            "hardlinks",
            "nonregular_entries",
            "failures",
            "scope_note",
        )
        for field in stable_fields:
            if stored.get(field) != expected_validation.get(field):
                errors.append(f"package-validation.json field '{field}' differs from current validation")
    return errors


def main(root: Path = ROOT, *, refresh_metadata: bool = False) -> dict[str, Any]:
    root = Path(root).absolute()
    metadata_exclusions = {"package-validation.json", "SHA256SUMS"}
    with snapshot_package_tree(root) as (snapshot_root, source_issues):
        validation, failures = _validate_once(snapshot_root)
        failures.extend(package_snapshot_errors(source_issues))
        inventory, _, _ = package_inventory(snapshot_root)
        inventory.discard("SHA256SUMS")
        expected_count = len(inventory)
        source_fingerprint = _package_tree_fingerprint(
            snapshot_root, exclude=metadata_exclusions
        )

        if refresh_metadata:
            if failures:
                validation["status"] = "failed"
                validation["failures"] = failures
                print(json.dumps({"status": "failed", "failures": failures}, indent=2))
                raise SystemExit(1)
            validation["checksums_verified"] = expected_count
            validation["checksum_entries_expected"] = expected_count
            validation["status"] = "passed"
            validation["failures"] = []
            with open_private_output(root / "package-validation.json", label="package validation metadata") as stream:
                stream.write(json.dumps(validation, indent=2, sort_keys=True) + "\n")

            with snapshot_package_tree(root) as (post_metadata_root, post_metadata_issues):
                _, pre_checksum_failures = _validate_once(post_metadata_root)
                pre_checksum_failures.extend(package_snapshot_errors(post_metadata_issues))
                if _package_tree_fingerprint(
                    post_metadata_root, exclude=metadata_exclusions
                ) != source_fingerprint:
                    pre_checksum_failures.append("Package content changed during metadata refresh")
                if pre_checksum_failures:
                    print(json.dumps({"status": "failed", "failures": pre_checksum_failures}, indent=2))
                    raise SystemExit(1)

            write_checksum_file(root)

        with snapshot_package_tree(root) as (verified_root, verified_issues):
            validation, failures = _validate_once(verified_root)
            failures.extend(package_snapshot_errors(verified_issues))
            verified_inventory, _, _ = package_inventory(verified_root)
            verified_inventory.discard("SHA256SUMS")
            verified_expected_count = len(verified_inventory)
            if verified_expected_count != expected_count:
                failures.append("Package inventory changed during validation")
            if _package_tree_fingerprint(
                verified_root, exclude=metadata_exclusions
            ) != source_fingerprint:
                failures.append("Package content changed during validation")
            if verified_issues != source_issues:
                failures.append("Package filesystem-link findings changed during validation")
            validation["status"] = "failed" if failures else "passed"
            validation["failures"] = failures
            failures.extend(
                _stored_validation_errors(
                    verified_root,
                    verified_expected_count,
                    expected_validation=validation,
                )
            )
            checksum_failures: list[str] = []
            verified = verify_checksum_file(checksum_failures, verified_root, verified_inventory)
            failures.extend(checksum_failures)

            with snapshot_package_tree(root) as (final_root, final_issues):
                if _package_tree_fingerprint(final_root) != _package_tree_fingerprint(verified_root):
                    failures.append("Package changed after the validation snapshot was taken")
                if final_issues != verified_issues:
                    failures.append("Package filesystem-link findings changed after validation")

    validation["checksums_verified"] = verified
    validation["checksum_entries_expected"] = verified_expected_count
    validation["status"] = "passed" if not failures else "failed"
    validation["failures"] = failures
    print(json.dumps({
        "status": validation["status"],
        "checksums_verified": verified,
        "checksum_entries_expected": verified_expected_count,
        "read_only": not refresh_metadata,
        "failures": failures,
    }, indent=2))
    if validation["status"] != "passed":
        raise SystemExit(1)
    return validation


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--refresh-metadata",
        action="store_true",
        help="explicitly regenerate package-validation.json and SHA256SUMS after all preflights pass",
    )
    arguments = parser.parse_args()
    main(refresh_metadata=arguments.refresh_metadata)
