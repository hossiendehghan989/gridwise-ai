import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from src.provenance import source_provenance
from src.strict_json import DuplicateJSONKeyError

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "gridwise_package_validator", PACKAGE_ROOT / "scripts" / "validate_package.py"
)
assert SPEC is not None and SPEC.loader is not None
validator = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(validator)
BUILDER_SPEC = importlib.util.spec_from_file_location(
    "gridwise_package_manifest_builder", PACKAGE_ROOT / "scripts" / "build_package_manifest.py"
)
assert BUILDER_SPEC is not None and BUILDER_SPEC.loader is not None
manifest_builder = importlib.util.module_from_spec(BUILDER_SPEC)
BUILDER_SPEC.loader.exec_module(manifest_builder)


def test_exact_allowlist_contains_no_unapproved_files():
    assert validator.unapproved_files(validator.ALLOWED_FILES) == []


def test_manifest_covers_every_allowlisted_content_file():
    content_files = validator.ALLOWED_FILES - validator.META
    assert validator.manifest_coverage_errors(content_files, validator.ALLOWED_FILES) == {
        "missing": [],
        "unexpected": [],
    }


def test_manifest_omission_is_reported():
    content_files = validator.ALLOWED_FILES - validator.META - {"README.md"}
    errors = validator.manifest_coverage_errors(content_files, validator.ALLOWED_FILES)
    assert errors == {"missing": ["README.md"], "unexpected": []}


def _evidence_registry():
    path = PACKAGE_ROOT / "reports" / "external-evidence-registry.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _claim_boundary_ledger():
    path = PACKAGE_ROOT / "reports" / "claim-boundary-ledger.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _claim_reference_root(tmp_path):
    root = tmp_path / "claim-reference-root"
    for target in validator.CLAIM_LEDGER_REFERENCE_TARGETS.values():
        path = root / target["path"]
        path.parent.mkdir(parents=True, exist_ok=True)
        if target["path"] == "reports/external-evidence-registry.json":
            shutil.copyfile(PACKAGE_ROOT / target["path"], path)
        else:
            path.write_text("referenced package artifact\n", encoding="utf-8")
    return root


def test_selected_external_evidence_registry_passes_its_strict_aggregate_schema():
    errors = validator._json_data_errors(
        _evidence_registry(), "reports/external-evidence-registry.json"
    )

    assert errors == []


def test_claim_boundary_ledger_passes_its_reviewed_schema():
    errors = validator._json_data_errors(
        _claim_boundary_ledger(), "reports/claim-boundary-ledger.json", PACKAGE_ROOT
    )

    assert errors == []


def test_ideal_source_claim_pins_member_checks_without_overstating_archive_identity():
    ledger = _claim_boundary_ledger()
    claim = next(item for item in ledger["claims"] if item["claim_id"] == "ideal_source_identity")

    assert claim["status"] == "selected_members_verified_full_archive_identity_unproven"
    assert "2026-12-09 provenance reassessment" in claim["permitted_wording"]
    assert "2016-08-10 to 2018-06-30" in claim["permitted_wording"]
    assert "32316855-78ab-4279-8543-2992b12d322f" in claim["permitted_wording"]
    assert "15,863,138,394 bytes" in claim["permitted_wording"]
    assert "full archive was not locally hash-verified" in claim["permitted_wording"]
    assert "full archive or manifest equality" in claim["permitted_wording"]
    assert "ideal_source_reconciliation" in claim["evidence_refs"]
    assert validator._json_data_errors(ledger, "reports/claim-boundary-ledger.json", PACKAGE_ROOT) == []

    claim["permitted_wording"] = "The complete IDEAL archive and manifest were independently verified byte-for-byte."
    errors = validator._json_data_errors(ledger, "reports/claim-boundary-ledger.json", PACKAGE_ROOT)
    assert any("permitted_wording differs from the approved claim boundary" in error for error in errors)


def test_refit_source_claim_keeps_institutional_checksum_and_date_disagreement_unresolved():
    ledger = _claim_boundary_ledger()
    claim = next(item for item in ledger["claims"] if item["claim_id"] == "refit_source_identity")

    assert claim["status"] == "unresolved"
    assert "institutional record lists October 2013 to June 2015" in claim["permitted_wording"]
    assert "official raw README says 2013–2014" in claim["permitted_wording"]
    assert "secondary mirror only" in claim["permitted_wording"]
    assert "institution publishes no archive checksum" in claim["permitted_wording"]
    assert "refit_source_reconciliation" in claim["evidence_refs"]
    assert validator._json_data_errors(ledger, "reports/claim-boundary-ledger.json", PACKAGE_ROOT) == []


def test_claim_ledger_reference_targets_cover_every_approved_reference():
    expected = {
        reference
        for claim in validator.CLAIM_LEDGER_EXPECTED.values()
        for reference in claim["evidence_refs"]
    }

    assert expected == set(validator.CLAIM_LEDGER_REFERENCE_TARGETS)


def test_claim_ledger_rejects_missing_referenced_package_artifact(tmp_path):
    root = _claim_reference_root(tmp_path)
    target = root / validator.CLAIM_LEDGER_REFERENCE_TARGETS["primary_wpuq_protocol"]["path"]
    target.unlink()

    errors = validator._claim_evidence_reference_errors(root, "reports/claim-boundary-ledger.json")

    assert any(
        "primary_wpuq_protocol" in error and "does not resolve to package file" in error
        for error in errors
    )


def test_claim_ledger_rejects_missing_ideal_source_reconciliation_note(tmp_path):
    root = _claim_reference_root(tmp_path)
    target = root / validator.CLAIM_LEDGER_REFERENCE_TARGETS["ideal_source_reconciliation"]["path"]
    target.unlink()

    errors = validator._claim_evidence_reference_errors(root, "reports/claim-boundary-ledger.json")

    assert any(
        "ideal_source_reconciliation" in error and "does not resolve to package file" in error
        for error in errors
    )


def test_claim_ledger_rejects_missing_external_registry_record(tmp_path):
    root = _claim_reference_root(tmp_path)
    registry_path = root / "reports/external-evidence-registry.json"
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    registry["evidence_items"] = [
        item for item in registry["evidence_items"]
        if item["evidence_id"] != "storenet_source_audit_paused"
    ]
    registry_path.write_text(json.dumps(registry), encoding="utf-8")

    errors = validator._claim_evidence_reference_errors(root, "reports/claim-boundary-ledger.json")

    assert any(
        "storenet_source_audit_paused" in error and "exactly one registry record" in error
        for error in errors
    )


def test_claim_ledger_rejects_overstatement_and_private_payload_keys():
    ledger = _claim_boundary_ledger()
    claim = ledger["claims"][0]
    claim["permitted_wording"] = "The model proves generalization and deployment readiness."

    errors = validator._json_data_errors(ledger, "reports/claim-boundary-ledger.json")

    assert any("permitted_wording differs from the approved claim boundary" in error for error in errors)

    claim["per_household_scores"] = []
    errors = validator._json_data_errors(ledger, "reports/claim-boundary-ledger.json")

    assert any("unapproved JSON keys" in error for error in errors)
    assert any("prohibited data field 'per_household_scores'" in error for error in errors)


def test_claim_ledger_rejects_candidate_drift_and_missing_boundaries():
    ledger = _claim_boundary_ledger()
    ledger["candidate_version"] = "0.1.0-local-hardening.20261209.12"
    ledger["claims"].pop()

    errors = validator._json_data_errors(ledger, "reports/claim-boundary-ledger.json")

    assert any("candidate_version differs from the reviewed local candidate" in error for error in errors)
    assert any("each approved boundary exactly once" in error for error in errors)


@pytest.mark.parametrize("document", ['{"x":1,"x":2}', '{"outer":{"x":1,"x":2}}'])
def test_strict_json_decoder_rejects_duplicate_keys_at_every_depth(document):
    with pytest.raises(DuplicateJSONKeyError, match="duplicate JSON object key"):
        validator.strict_json_loads(document)


@pytest.mark.parametrize("document", ['{"x":NaN}', '{"x":Infinity}', '{"x":-Infinity}'])
def test_strict_json_decoder_rejects_nonstandard_numeric_constants(document):
    with pytest.raises(json.JSONDecodeError, match="non-standard JSON constant"):
        validator.strict_json_loads(document)


@pytest.mark.parametrize(
    "relative_path",
    ["../module.py", "src/../module.py", "src//module.py", "src\\module.py", "C:/private/module.py"],
)
def test_source_provenance_rejects_unsafe_or_noncanonical_path_keys(tmp_path, relative_path):
    with pytest.raises(ValueError, match="relative POSIX paths|normalized relative path"):
        source_provenance(tmp_path, (relative_path,))


def test_source_provenance_rejects_absolute_path_keys_even_inside_project_root(tmp_path):
    source = tmp_path / "src" / "module.py"
    source.parent.mkdir()
    source.write_text("pass\n", encoding="utf-8")

    with pytest.raises(ValueError, match="normalized relative path"):
        source_provenance(tmp_path, (str(source),))


def test_source_provenance_rejects_in_root_file_symlink_alias(tmp_path):
    source = tmp_path / "src" / "real.py"
    source.parent.mkdir()
    source.write_text("pass\n", encoding="utf-8")
    (source.parent / "alias.py").symlink_to(source.name)

    with pytest.raises(ValueError, match="symbolic link"):
        source_provenance(tmp_path, ("src/alias.py",))


def test_source_provenance_rejects_in_root_parent_directory_symlink(tmp_path):
    real_dir = tmp_path / "real"
    real_dir.mkdir()
    (real_dir / "module.py").write_text("pass\n", encoding="utf-8")
    (tmp_path / "alias").symlink_to(real_dir, target_is_directory=True)

    with pytest.raises(ValueError, match="symbolic link"):
        source_provenance(tmp_path, ("alias/module.py",))


def test_source_provenance_keeps_valid_keys_relative_and_normalized(tmp_path):
    source = tmp_path / "src" / "module.py"
    source.parent.mkdir()
    source.write_text("pass\n", encoding="utf-8")

    result = source_provenance(tmp_path, ("src/module.py",))

    assert set(result["source_files_sha256"]) == {"src/module.py"}
    assert str(tmp_path) not in json.dumps(result)


def test_shareable_json_scan_rejects_duplicate_key_that_hides_sensitive_text(tmp_path):
    rel = "reports/external-evidence-registry.json"
    source = (PACKAGE_ROOT / rel).read_text(encoding="utf-8")
    needle = '      "claim_limitations": '
    duplicated = source.replace(
        needle,
        '      "claim_limitations": "SFH999",\n' + needle,
        1,
    )
    path = tmp_path / rel
    path.parent.mkdir(parents=True)
    path.write_text(duplicated, encoding="utf-8")

    errors = validator.shareable_content_errors(tmp_path, {rel})

    assert any("duplicate JSON object key 'claim_limitations'" in error for error in errors)


def test_markdown_fenced_json_rejects_duplicate_key_that_hides_row_payload(tmp_path):
    path = tmp_path / "README.md"
    path.write_text(
        '```json\n{"data":{"timestamp":"2019-10-20T12:00:00Z","value":42},"data":{}}\n```\n',
        encoding="utf-8",
    )

    errors = validator._markdown_data_errors(tmp_path, "README.md")

    assert any("duplicate JSON object key 'data'" in error for error in errors)


def test_manifest_metadata_parser_rejects_duplicate_keys(tmp_path):
    path = tmp_path / "package-manifest.json"
    path.write_text(
        '{"manifest_version":2,"manifest_version":2,"files":[]}',
        encoding="utf-8",
    )
    failures = []

    validator._manifest_errors(tmp_path, set(), failures)

    assert any("duplicate JSON object key 'manifest_version'" in error for error in failures)


def test_protocol_metadata_parser_rejects_duplicate_keys(tmp_path):
    protocol = tmp_path / "protocols" / "wpuq_2019_household_heldout.json"
    protocol.parent.mkdir()
    protocol.write_text(
        '{"source_revision":{},"source_revision":{},"local_candidate":{}}',
        encoding="utf-8",
    )
    failures = []

    validator._source_hash_errors(tmp_path, failures)

    assert any("duplicate JSON object key 'source_revision'" in error for error in failures)


def test_evidence_registry_rejects_private_paths_and_per_household_payload_keys():
    registry = _evidence_registry()
    registry["evidence_items"][0]["local_path"] = "/home/alice/private/ideal/predictions.csv"
    registry["evidence_items"][0]["per_household_metrics"] = []

    errors = validator._json_data_errors(registry, "reports/external-evidence-registry.json")

    assert any("unapproved JSON keys" in error for error in errors)
    assert any("prohibited data field 'per_household_metrics'" in error for error in errors)


@pytest.mark.parametrize(
    "local_path",
    [
        "/home/alice/private/predictions.csv",
        r"C:\Users\alice\private\predictions.csv",
        r"\\server\share\private\predictions.csv",
        "~/private/predictions.csv",
        "results/core/run_manifest.json",
    ],
)
def test_evidence_registry_rejects_local_paths_inside_approved_text_fields(local_path):
    registry = _evidence_registry()
    registry["evidence_items"][0]["claim_limitations"] += f" Source: {local_path}"

    errors = validator._json_data_errors(registry, "reports/external-evidence-registry.json")

    assert any("registry strings must not contain local filesystem paths" in error for error in errors)


def test_evidence_registry_rejects_changed_repeat_design_and_scored_storenet_status():
    registry = _evidence_registry()
    repeated = next(
        item for item in registry["evidence_items"]
        if item["evidence_id"] == "wpuq_repeated_20x5_two_seed_sensitivity"
    )
    repeated["split_count"] = 99
    storenet = next(
        item for item in registry["evidence_items"]
        if item["evidence_id"] == "storenet_source_audit_paused"
    )
    storenet["status"] = "scored"

    errors = validator._json_data_errors(registry, "reports/external-evidence-registry.json")

    assert any("20x5/100-split design" in error for error in errors)
    assert any("status differs from the approved evidence state" in error for error in errors)
    assert any("StoreNet must remain explicitly unscored" in error for error in errors)


def test_manifest_entry_not_in_package_is_reported():
    content_files = (validator.ALLOWED_FILES - validator.META) | {"unreviewed.txt"}
    errors = validator.manifest_coverage_errors(content_files, validator.ALLOWED_FILES)
    assert errors == {"missing": [], "unexpected": ["unreviewed.txt"]}


@pytest.mark.parametrize(
    "relative_path",
    [
        "local-run.csv",
        "unreviewed.json",
        "outputs/household_scores.txt",
        "predictions/rows.parquet",
    ],
)
def test_any_unlisted_file_is_rejected_independent_of_suffix_or_location(relative_path):
    assert validator.unapproved_files(validator.ALLOWED_FILES | {relative_path}) == [relative_path]


def test_manifest_builder_preflight_rejects_unlisted_files_before_manifest_generation():
    errors = validator.manifest_build_errors(validator.ALLOWED_FILES | {"unreviewed.csv"}, set())
    assert any("Unapproved files present" in error for error in errors)


def test_hardlinked_package_file_is_detected_and_blocks_manifest_build(tmp_path):
    root = tmp_path / "package"
    root.mkdir()
    external = tmp_path / "external-sensitive-file.txt"
    external.write_text("must not be packaged via a hardlink", encoding="utf-8")
    (root / "README.md").hardlink_to(external)

    entries, symlinks, hardlinks = validator.package_inventory(root)

    assert entries == {"README.md"}
    assert symlinks == set()
    assert hardlinks == {"README.md"}
    assert any("Hard-linked files are not allowed" in error
               for error in validator.manifest_build_errors(entries, symlinks, hardlinks))


def test_symlink_is_reported_even_when_its_name_is_allowlisted(tmp_path):
    target = tmp_path.parent / "outside-package-target.txt"
    target.write_text("external target", encoding="utf-8")
    approved_name = tmp_path / "README.md"
    approved_name.symlink_to(target)

    entries, symlinks, hardlinks = validator.package_inventory(tmp_path)
    assert entries == {"README.md"}
    assert symlinks == {"README.md"}
    assert hardlinks == set()
    assert validator.unapproved_files(entries) == []
    assert validator.manifest_build_errors(validator.ALLOWED_FILES, symlinks)


def test_json_content_gate_rejects_household_prediction_records_and_provenance_paths(tmp_path):
    rel = "package-validation.json"
    path = tmp_path / rel
    path.write_text(
        '{"export":{"rows":[{"timestamp_utc":"2020-01-01T00:00:00Z",'
        '"active_power_w":1,"household_id":"private-home"}],'
        '"working_tree_paths":["private/results.csv"]}}',
        encoding="utf-8",
    )

    errors = validator.shareable_content_errors(tmp_path, {rel})

    assert any("prohibited data field 'household_id'" in error for error in errors)
    assert any("timestamp-level measurement" in error for error in errors)
    assert any("working_tree_paths" in error for error in errors)


def test_json_content_gate_rejects_alternate_time_value_keys_and_household_like_ids(tmp_path):
    rel = "package-validation.json"
    (tmp_path / rel).write_text(
        '{"rows":[{"ts":"2020-01-01T00:00:00Z","y_pred":12.5,"unit":"home_04"}]}',
        encoding="utf-8",
    )

    errors = validator.shareable_content_errors(tmp_path, {rel})

    assert any("timestamp-level measurement" in error for error in errors)
    assert any("household-like identifier" in error for error in errors)


def test_json_content_gate_rejects_short_t_v_h_row_aliases(tmp_path):
    rel = "package-validation.json"
    (tmp_path / rel).write_text(
        '{"samples":[{"t":"2020-01-01T00:00:00Z","v":123.4,"h":"private-home"}]}',
        encoding="utf-8",
    )

    errors = validator.shareable_content_errors(tmp_path, {rel})

    assert any("timestamp-level measurement" in error for error in errors)
    assert any("prohibited data field 'samples'" in error for error in errors)
    assert any("household-like identifier" in error for error in errors)


@pytest.mark.parametrize(
    "row",
    [
        ["2020-01-01T00:15:00Z", 314.2],
        [1609459200, 314.2],
        ["1609459200", 314.2],
    ],
)
def test_json_content_gate_rejects_positional_timestamp_value_arrays(tmp_path, row):
    rel = "package-validation.json"
    (tmp_path / rel).write_text(json.dumps({"payload": row}), encoding="utf-8")

    errors = validator.shareable_content_errors(tmp_path, {rel})

    assert any("timestamp/value positional record" in error for error in errors)


def test_json_content_gate_rejects_epoch_with_unknown_numeric_measurement_key(tmp_path):
    rel = "package-validation.json"
    (tmp_path / rel).write_text(
        json.dumps({"observations": [{"recorded_at": 1609459200, "custom_channel": 314.2}]}),
        encoding="utf-8",
    )

    errors = validator.shareable_content_errors(tmp_path, {rel})

    assert any("timestamp-level measurement" in error for error in errors)


def test_json_content_gate_rejects_generic_site_alias_paired_with_score(tmp_path):
    rel = "package-validation.json"
    (tmp_path / rel).write_text(
        json.dumps({"site": "A17", "score": 12.5}),
        encoding="utf-8",
    )

    errors = validator.shareable_content_errors(tmp_path, {rel})

    assert any("household-like identifier paired with numeric record data" in error for error in errors)


def test_bootstrap_json_artifacts_reject_unknown_row_payload_keys(tmp_path):
    rel = "outputs/bootstrap/validation.json"
    target = tmp_path / rel
    target.parent.mkdir(parents=True)
    shutil.copyfile(PACKAGE_ROOT / rel, target)
    payload = json.loads(target.read_text(encoding="utf-8"))
    payload["samples"] = [{"t": "2020/01/01 00:15", "v": 314.2, "h": "A17"}]
    target.write_text(json.dumps(payload), encoding="utf-8")

    errors = validator.shareable_content_errors(tmp_path, {rel})

    assert any("unapproved JSON keys" in error for error in errors)
    assert any("timestamp-level measurement" in error for error in errors)


def test_json_dictionary_keys_reject_household_identifiers(tmp_path):
    rel = "package-validation.json"
    path = tmp_path / rel
    path.write_text(json.dumps({"SFH123": {}, "household_04": {}}), encoding="utf-8")
    errors = validator.shareable_content_errors(tmp_path, {rel})
    assert sum("JSON dictionary key" in error for error in errors) == 2


def test_wp_uq_shaped_household_id_is_rejected_in_markdown(tmp_path):
    rel = "reports/evidence-scope.md"
    path = tmp_path / rel
    path.parent.mkdir(parents=True)
    path.write_text("| home | note |\n|---|---|\n| SFH123 | example |\n", encoding="utf-8")

    errors = validator.shareable_content_errors(tmp_path, {rel})

    assert any("household-like identifier" in error for error in errors)


def test_markdown_prose_about_predictions_is_not_mistaken_for_row_level_table_fields(tmp_path):
    rel = "README.md"
    (tmp_path / rel).write_text(
        "Prediction-only evidence is summarized below.\n"
        "| Evidence | Meaning |\n|---|---|\n| Transfer | Prediction rows are not bundled |\n",
        encoding="utf-8",
    )

    assert validator.shareable_content_errors(tmp_path, {rel}) == []


def test_markdown_prose_date_and_number_are_not_mistaken_for_a_data_row(tmp_path):
    rel = "README.md"
    (tmp_path / rel).write_text(
        "Calibration date 2020-01-01, 1.0 describes the illustrative baseline.\n",
        encoding="utf-8",
    )

    assert validator.shareable_content_errors(tmp_path, {rel}) == []


def test_fenced_markdown_json_is_checked_with_the_json_privacy_walker(tmp_path):
    rel = "reports/evidence-scope.md"
    target = tmp_path / rel
    target.parent.mkdir(parents=True)
    target.write_text(
        '```json\n{"records":[{"timestamp":"2020-01-01T00:15:00Z",'
        '"custom_measure":314.2}]}\n```\n',
        encoding="utf-8",
    )

    errors = validator.shareable_content_errors(tmp_path, {rel})

    assert any("timestamp-level measurement" in error for error in errors)


def test_markdown_row_level_table_header_is_rejected(tmp_path):
    rel = "reports/evidence-scope.md"
    (tmp_path / rel).parent.mkdir(parents=True)
    (tmp_path / rel).write_text(
        "| timestamp | prediction |\n|---|---|\n| 2020-01-01 | 1.0 |\n",
        encoding="utf-8",
    )

    errors = validator.shareable_content_errors(tmp_path, {rel})

    assert any("row-level field in a Markdown table header" in error for error in errors)


def test_markdown_timestamp_rows_are_rejected_even_with_generic_headers(tmp_path):
    rel = "reports/evidence-scope.md"
    (tmp_path / rel).parent.mkdir(parents=True)
    (tmp_path / rel).write_text(
        "| Time | Value |\n|---|---:|\n| 2020-01-01T00:15:00Z | 314.2 |\n",
        encoding="utf-8",
    )

    errors = validator.shareable_content_errors(tmp_path, {rel})

    assert any("timestamp-like Markdown table row" in error for error in errors)


def test_fenced_markdown_csv_with_slash_timestamp_and_generic_aliases_is_rejected(tmp_path):
    rel = "reports/evidence-scope.md"
    target = tmp_path / rel
    target.parent.mkdir(parents=True)
    target.write_text(
        "```csv\nt,v,h\n2020/01/01 00:15,314.2,A17\n```\n",
        encoding="utf-8",
    )

    errors = validator.shareable_content_errors(tmp_path, {rel})

    assert any("row-level field in a Markdown table header" in error for error in errors)
    assert any("timestamp-like Markdown table row" in error for error in errors)


def test_csv_gate_accepts_only_the_exact_aggregate_schema_and_row_count(tmp_path):
    rel = "outputs/wpuq_2019_household_heldout_summary.csv"
    source = PACKAGE_ROOT / rel
    target = tmp_path / rel
    target.parent.mkdir(parents=True)
    shutil.copyfile(source, target)

    assert validator.shareable_content_errors(tmp_path, {rel}) == []

    text = target.read_text(encoding="utf-8").replace("channel,model,", "channel,household_id,model,")
    target.write_text(text, encoding="utf-8")
    assert any("header differs" in error for error in validator.shareable_content_errors(tmp_path, {rel}))


def test_reference_csv_passes_its_distinct_approved_aggregate_schema(tmp_path):
    rel = "reference/wpuq_heldout_bootstrap_reference.csv"
    _copy_csv(tmp_path, rel)

    assert validator.shareable_content_errors(tmp_path, {rel}) == []


def test_csv_gate_rejects_household_payload_in_previously_free_form_aggregate_text(tmp_path):
    rel = "outputs/bootstrap/wpuq_heldout_bootstrap_contrasts.csv"
    target = _copy_csv(tmp_path, rel)
    target.write_text(
        target.read_text(encoding="utf-8").replace(
            "conditional on five fitted fold models and fixed fold assignment; excludes refit and fold-selection uncertainty",
            "SFH987 private score row",
        ),
        encoding="utf-8",
    )

    errors = validator.shareable_content_errors(tmp_path, {rel})

    assert any("unapproved text value" in error for error in errors)
    assert any("household-like identifier in CSV text" in error for error in errors)


def _copy_csv(tmp_path, rel):
    source = PACKAGE_ROOT / rel
    target = tmp_path / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)
    return target


def test_csv_gate_rejects_wpuq_shaped_household_identifiers(tmp_path):
    rel = "outputs/wpuq_2019_household_heldout_summary.csv"
    target = _copy_csv(tmp_path, rel)
    target.write_text(
        target.read_text(encoding="utf-8").replace("798.53652690", "SFH123"),
        encoding="utf-8",
    )

    errors = validator.shareable_content_errors(tmp_path, {rel})

    assert any("WPuQ-shaped household identifier in CSV" in error for error in errors)


def test_csv_gate_rejects_negative_mae_or_rmse_aggregates(tmp_path):
    rel = "outputs/wpuq_2019_household_heldout_summary.csv"
    target = _copy_csv(tmp_path, rel)
    target.write_text(
        target.read_text(encoding="utf-8").replace("798.53652690", "-1.0"),
        encoding="utf-8",
    )

    errors = validator.shareable_content_errors(tmp_path, {rel})

    assert any("negative MAE/RMSE aggregate" in error for error in errors)


@pytest.mark.parametrize(
    ("column", "bad_value"),
    [
        ("households_better_than_persistence", "-1"),
        ("households_better_than_persistence", "1.5"),
        ("households_better_than_persistence", "NaN"),
        ("households_better_than_persistence", "not-a-number"),
        ("households_better_than_previous_24h", "-1"),
        ("households_better_than_previous_24h", "1.5"),
        ("households_better_than_previous_24h", "NaN"),
        ("households_better_than_previous_24h", "not-a-number"),
    ],
)
def test_summary_household_outcome_count_columns_reject_invalid_values(tmp_path, column, bad_value):
    rel = "outputs/wpuq_2019_household_heldout_summary.csv"
    target = _copy_csv(tmp_path, rel)
    lines = target.read_text(encoding="utf-8").splitlines()
    header = lines[0].split(",")
    first_row = lines[1].split(",")
    first_row[header.index(column)] = bad_value
    lines[1] = ",".join(first_row)
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")

    errors = validator.shareable_content_errors(tmp_path, {rel})

    assert any(f"invalid household count '{column}'" in error for error in errors)


def test_bootstrap_csv_gate_checks_outcome_totals_and_ci_order(tmp_path):
    rel = "outputs/bootstrap/wpuq_heldout_bootstrap_contrasts.csv"
    target = _copy_csv(tmp_path, rel)
    text = target.read_text(encoding="utf-8")
    text = text.replace("19,0,15,50000", "19,0,14,50000")
    text = text.replace("-2.6170558897,5.1420807501", "6.0,5.1420807501")
    target.write_text(text, encoding="utf-8")

    errors = validator.shareable_content_errors(tmp_path, {rel})

    assert any("outcome counts do not sum" in error for error in errors)
    assert any("confidence interval lower bound exceeds upper bound" in error for error in errors)


def test_bootstrap_csv_gate_rejects_negative_household_outcome_counts(tmp_path):
    rel = "outputs/bootstrap/wpuq_heldout_bootstrap_contrasts.csv"
    target = _copy_csv(tmp_path, rel)
    text = target.read_text(encoding="utf-8").replace("19,0,15,50000", "-1,0,35,50000", 1)
    target.write_text(text, encoding="utf-8")

    errors = validator.shareable_content_errors(tmp_path, {rel})

    assert any("outcome counts must be non-negative" in error for error in errors)


def test_text_documents_are_scanned_for_wpuq_household_identifiers(tmp_path):
    rel = "requirements-wpuq.txt"
    target = tmp_path / rel
    target.write_text("# generated from SFH123\n", encoding="utf-8")

    errors = validator.shareable_content_errors(tmp_path, {rel})

    assert any("WPuQ-shaped household identifier in text file" in error for error in errors)


def test_bootstrap_candidate_source_hash_is_verified_separately(tmp_path):
    script = tmp_path / "scripts" / "reproduce_household_bootstrap.py"
    script.parent.mkdir(parents=True)
    script.write_text("# pinned candidate\n", encoding="utf-8")
    protocol = tmp_path / "protocols" / "wpuq_heldout_cluster_bootstrap.json"
    protocol.parent.mkdir()
    protocol.write_text(
        json.dumps({
            "local_candidate": {
                "source_files_sha256": {
                    "scripts/reproduce_household_bootstrap.py": validator.sha256(script),
                    "scripts/local_artifact_policy.py": validator.sha256(script),
                }
            }
        }),
        encoding="utf-8",
    )

    failures = []
    (tmp_path / "scripts" / "local_artifact_policy.py").write_text("# policy\n", encoding="utf-8")
    protocol_data = json.loads(protocol.read_text(encoding="utf-8"))
    protocol_data["local_candidate"]["source_files_sha256"]["scripts/local_artifact_policy.py"] = validator.sha256(tmp_path / "scripts" / "local_artifact_policy.py")
    protocol.write_text(json.dumps(protocol_data), encoding="utf-8")

    assert validator._bootstrap_source_hash_errors(tmp_path, failures) == 2
    assert failures == []

    script.write_text("# modified candidate\n", encoding="utf-8")
    failures = []
    (tmp_path / "scripts" / "local_artifact_policy.py").write_text("# policy\n", encoding="utf-8")
    protocol_data = json.loads(protocol.read_text(encoding="utf-8"))
    protocol_data["local_candidate"]["source_files_sha256"]["scripts/local_artifact_policy.py"] = validator.sha256(tmp_path / "scripts" / "local_artifact_policy.py")
    protocol.write_text(json.dumps(protocol_data), encoding="utf-8")

    assert validator._bootstrap_source_hash_errors(tmp_path, failures) == 2
    assert any("Bootstrap candidate source hash differs" in error for error in failures)


def _checksum_root(tmp_path):
    (tmp_path / "a.txt").write_text("alpha", encoding="utf-8")
    (tmp_path / "b.txt").write_text("beta", encoding="utf-8")
    lines = [
        f"{validator.sha256(tmp_path / name)}  {name}"
        for name in ("a.txt", "b.txt")
    ]
    (tmp_path / "SHA256SUMS").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return lines


def _checksum_errors(root):
    failures = []
    inventory, _, _ = validator.package_inventory(root)
    inventory.discard("SHA256SUMS")
    validator.verify_checksum_file(failures, root, inventory)
    return failures


def test_checksum_coverage_rejects_missing_entry(tmp_path):
    lines = _checksum_root(tmp_path)
    (tmp_path / "SHA256SUMS").write_text(lines[0] + "\n", encoding="utf-8")
    assert any("missing entries" in error for error in _checksum_errors(tmp_path))


def test_checksum_coverage_rejects_unexpected_entry(tmp_path):
    lines = _checksum_root(tmp_path)
    extra = "0" * 64 + "  not-in-package.txt"
    (tmp_path / "SHA256SUMS").write_text("\n".join([*lines, extra]) + "\n", encoding="utf-8")
    assert any("unexpected entries" in error for error in _checksum_errors(tmp_path))


def test_checksum_coverage_rejects_duplicate_entry(tmp_path):
    lines = _checksum_root(tmp_path)
    (tmp_path / "SHA256SUMS").write_text("\n".join([*lines, lines[0]]) + "\n", encoding="utf-8")
    assert any("Duplicate checksum path" in error for error in _checksum_errors(tmp_path))


@pytest.mark.parametrize("unsafe_path", ["/tmp/outside.txt", "../outside.txt", "a/../../outside.txt", r"a\\outside.txt"])
def test_checksum_coverage_rejects_absolute_traversal_and_nonportable_paths(tmp_path, unsafe_path):
    _checksum_root(tmp_path)
    line = "0" * 64 + "  " + unsafe_path
    (tmp_path / "SHA256SUMS").write_text(line + "\n", encoding="utf-8")
    assert any("Unsafe checksum path" in error for error in _checksum_errors(tmp_path))


def test_checksum_coverage_accepts_exact_inventory(tmp_path):
    _checksum_root(tmp_path)
    assert _checksum_errors(tmp_path) == []


def _clean_copy(source, target):
    shutil.copytree(source, target, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))


def _refresh_temporary_package(package):
    for rel in ("protocols/wpuq_2019_household_heldout.json", "protocols/wpuq_heldout_cluster_bootstrap.json"):
        path = package / rel
        data = json.loads(path.read_text(encoding="utf-8"))
        hashes = data["local_candidate"]["source_files_sha256"]
        for rel_path in list(hashes):
            hashes[rel_path] = validator.sha256(package / rel_path)
        path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    subprocess.run([sys.executable, "scripts/build_package_manifest.py"], cwd=package, check=True, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    subprocess.run([sys.executable, "scripts/validate_package.py", "--refresh-metadata"], cwd=package, check=True, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}, stdout=subprocess.DEVNULL)


def test_manifest_builder_uses_primary_protocol_version_and_status(tmp_path, monkeypatch):
    package = tmp_path / "candidate-copy"
    _clean_copy(PACKAGE_ROOT, package)
    protocol_path = package / "protocols/wpuq_2019_household_heldout.json"
    protocol = json.loads(protocol_path.read_text(encoding="utf-8"))
    test_version = "0.1.0-local-hardening.test-manifest-version"
    protocol["package_version"] = test_version
    protocol["local_candidate"]["version"] = test_version
    protocol_path.write_text(json.dumps(protocol, indent=2) + "\n", encoding="utf-8")

    monkeypatch.setattr(manifest_builder, "preflight_errors", lambda root: [])
    manifest_builder.main(package)

    manifest = json.loads((package / "package-manifest.json").read_text(encoding="utf-8"))
    assert manifest["version"] == test_version
    assert manifest["status"] == protocol["status"]
    assert "fail-closed pre-score screening audit for thirteen cumulative independent dataset sources; no scoring" in manifest["runnable_scope"]
    assert "raw data from the thirteen screened independent sources" in manifest["explicitly_not_bundled"]
    assert "new independent-dataset models, predictions, metrics, or bootstrap artifacts" in manifest["explicitly_not_bundled"]


def test_default_package_validation_is_read_only(tmp_path, capsys):
    package = tmp_path / "candidate-copy"
    _clean_copy(PACKAGE_ROOT, package)
    _refresh_temporary_package(package)
    metadata = ("package-validation.json", "SHA256SUMS")
    before = {name: (package.joinpath(name).read_bytes(), package.joinpath(name).stat().st_mtime_ns) for name in metadata}

    result = validator.main(package)
    capsys.readouterr()

    after = {name: (package.joinpath(name).read_bytes(), package.joinpath(name).stat().st_mtime_ns) for name in metadata}
    assert result["status"] == "passed"
    assert after == before


def test_verification_records_require_current_version_and_historical_boundary(tmp_path):
    protocol = tmp_path / "protocols" / "wpuq_2019_household_heldout.json"
    protocol.parent.mkdir()
    protocol.write_text(json.dumps({"local_candidate": {"version": "0.1.0-local-hardening.20261209.5"}}), encoding="utf-8")
    reports = tmp_path / "reports"
    reports.mkdir()
    (reports / "verification-record.md").write_text(
        "**Package:** candidate 0.1.0-local-hardening.20261209.5\n"
        "**Record scope:** The `.4` section is historical evidence for `.4` and do not certify `.5`.\n"
        "## Fresh verification of local hardening candidate .5\n",
        encoding="utf-8",
    )
    (reports / "verification-record.fa.md").write_text(
        "**بسته:** candidate 0.1.0-local-hardening.20261209.5\n"
        "**دامنهٔ ثبت:** بخش `.4` شواهد تاریخی است و `.4` را پوشش می‌دهد؛ `.5` را تأیید نمی‌کند.\n"
        "## راستی‌آزمایی تازهٔ کاندید سخت‌سازی محلی .5\n",
        encoding="utf-8",
    )

    assert validator._verification_record_errors(tmp_path) == []
    (reports / "verification-record.md").write_text(
        (reports / "verification-record.md").read_text(encoding="utf-8").replace(
            "0.1.0-local-hardening.20261209.5", "0.1.0-local-hardening.20261209.4"
        ).replace("candidate .5", "candidate .4"),
        encoding="utf-8",
    )
    errors = validator._verification_record_errors(tmp_path)
    assert any("does not identify candidate version" in error for error in errors)
    assert any("no version-specific verification section" in error for error in errors)


@pytest.mark.parametrize("replacement", ["regular-file", "symlink"])
def test_validator_detects_package_replacement_after_snapshot(tmp_path, capsys, monkeypatch, replacement):
    package = tmp_path / "candidate-copy"
    _clean_copy(PACKAGE_ROOT, package)
    _refresh_temporary_package(package)
    outside = tmp_path / "outside-readme.txt"
    outside.write_text("external content must never become package input", encoding="utf-8")
    original_stored_errors = validator._stored_validation_errors
    mutated = False

    def mutate_original_after_validation_snapshot(
        snapshot_root, expected_count, expected_validation=None
    ):
        nonlocal mutated
        errors = original_stored_errors(snapshot_root, expected_count, expected_validation)
        if not mutated:
            readme = package / "README.md"
            if replacement == "symlink":
                readme.unlink()
                readme.symlink_to(outside)
            else:
                readme.write_text(readme.read_text(encoding="utf-8") + "\n# replaced during validation\n", encoding="utf-8")
            mutated = True
        return errors

    monkeypatch.setattr(validator, "_stored_validation_errors", mutate_original_after_validation_snapshot)
    with pytest.raises(SystemExit):
        validator.main(package)

    output = capsys.readouterr().out
    assert mutated
    assert "changed" in output or "Symlinks are not allowed" in output


def test_manifest_builder_rejects_content_change_during_manifest_creation(tmp_path, monkeypatch):
    package = tmp_path / "candidate-copy"
    _clean_copy(PACKAGE_ROOT, package)
    _refresh_temporary_package(package)
    original_open_private_output = manifest_builder.open_private_output
    mutated = False

    def mutate_before_manifest_write(path, **kwargs):
        nonlocal mutated
        if Path(path).name == "package-manifest.json" and not mutated:
            readme = package / "README.md"
            readme.write_text(readme.read_text(encoding="utf-8") + "\n# concurrent replacement\n", encoding="utf-8")
            mutated = True
        return original_open_private_output(path, **kwargs)

    monkeypatch.setattr(manifest_builder, "open_private_output", mutate_before_manifest_write)
    with pytest.raises(SystemExit, match="postflight failed"):
        manifest_builder.main(package)

    assert mutated


def test_manifest_builder_rejects_tampered_checksum_after_generation(tmp_path, monkeypatch):
    package = tmp_path / "candidate-copy"
    _clean_copy(PACKAGE_ROOT, package)
    _refresh_temporary_package(package)
    original_write_checksum_file = manifest_builder.write_checksum_file

    def write_then_tamper(root):
        count = original_write_checksum_file(root)
        checksum_path = Path(root) / "SHA256SUMS"
        lines = checksum_path.read_text(encoding="utf-8").splitlines()
        _, _, relative_path = lines[0].partition("  ")
        lines[0] = "0" * 64 + "  " + relative_path
        checksum_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return count

    monkeypatch.setattr(manifest_builder, "write_checksum_file", write_then_tamper)
    with pytest.raises(SystemExit, match="postflight failed") as exc_info:
        manifest_builder.main(package)

    assert "Checksum mismatch" in str(exc_info.value)


def test_validator_rejects_tampered_checksum_after_metadata_refresh(tmp_path, monkeypatch, capsys):
    package = tmp_path / "candidate-copy"
    _clean_copy(PACKAGE_ROOT, package)
    _refresh_temporary_package(package)
    original_write_checksum_file = validator.write_checksum_file

    def write_then_tamper(root):
        count = original_write_checksum_file(root)
        checksum_path = Path(root) / "SHA256SUMS"
        lines = checksum_path.read_text(encoding="utf-8").splitlines()
        _, _, relative_path = lines[0].partition("  ")
        lines[0] = "0" * 64 + "  " + relative_path
        checksum_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return count

    monkeypatch.setattr(validator, "write_checksum_file", write_then_tamper)
    with pytest.raises(SystemExit):
        validator.main(package, refresh_metadata=True)

    assert "Checksum mismatch" in capsys.readouterr().out


def test_normal_cli_and_manifest_builder_do_not_create_pycache_in_clean_copy(tmp_path):
    package = tmp_path / "candidate-copy"
    _clean_copy(PACKAGE_ROOT, package)
    _refresh_temporary_package(package)
    for path in package.rglob("__pycache__"):
        shutil.rmtree(path)
    env = {key: value for key, value in os.environ.items() if key != "PYTHONDONTWRITEBYTECODE"}
    subprocess.run([sys.executable, "scripts/validate_package.py"], cwd=package, check=True, env=env, stdout=subprocess.PIPE, text=True)
    subprocess.run([sys.executable, "scripts/build_package_manifest.py"], cwd=package, check=True, env=env, stdout=subprocess.PIPE, text=True)
    assert not list(package.rglob("__pycache__"))


def test_data_and_run_cli_help_do_not_create_pycache_in_clean_copy(tmp_path):
    package = tmp_path / "candidate-copy"
    _clean_copy(PACKAGE_ROOT, package)
    for path in package.rglob("__pycache__"):
        shutil.rmtree(path)
    env = {key: value for key, value in os.environ.items() if key != "PYTHONDONTWRITEBYTECODE"}

    for cli in (
        "download_wpuq.py",
        "scripts/validate_wpuq_structure.py",
        "scripts/wpuq_household_heldout.py",
        "scripts/reproduce_household_bootstrap.py",
    ):
        subprocess.run(
            [sys.executable, "-B", cli, "--help"],
            cwd=package,
            check=True,
            env=env,
            capture_output=True,
            text=True,
        )

    assert not list(package.rglob("__pycache__"))


def test_inventory_rejects_fifo(tmp_path):
    os.mkfifo(tmp_path / "unapproved.fifo")
    entries, _, _ = validator.package_inventory(tmp_path)
    assert "unapproved.fifo" in entries
    assert validator.unapproved_files(entries) == ["unapproved.fifo"]


def test_shareable_content_and_evidence_scans_do_not_open_fifo_files(tmp_path):
    os.mkfifo(tmp_path / "README.md")

    assert validator.shareable_content_errors(tmp_path, {"README.md"}) == []
    assert any("README.md must be a regular file" in error for error in validator._evidence_scope_errors(tmp_path))


def test_primary_candidate_metadata_gate_is_active_in_validator_and_builder(tmp_path):
    protocol = tmp_path / "protocols" / "wpuq_2019_household_heldout.json"
    protocol.parent.mkdir()
    protocol.write_text(json.dumps({
        "status": "hardening package derived from merged v0.1.0; approval and publication status are external to this archive",
        "local_candidate": {"version": "candidate-test-version", "source_files_sha256": {}},
    }), encoding="utf-8")
    (tmp_path / "README.md").write_text(
        "candidate-test-version\n"
        "20×5 WPuQ two-seed sensitivity: Summary evidence only\n"
        "WPuQ→IDEAL frozen-model transfer: Summary evidence only\n"
        "StoreNet: Not scored\n",
        encoding="utf-8",
    )
    (tmp_path / "README.fa.md").write_text(
        "شناسهٔ کاندید: wrong-version\nوضعیت تأیید و انتشار خارج از این آرشیو نگهداری می‌شود\n",
        encoding="utf-8",
    )

    _, validator_failures = validator._validate_once(tmp_path)
    builder_errors = manifest_builder.preflight_errors(tmp_path)

    assert any("README.fa.md does not contain the primary protocol candidate version" in error for error in validator_failures)
    assert any("README.fa.md does not contain the primary protocol candidate version" in error for error in builder_errors)


def test_unresolved_pre_score_gate_blocks_package_validation_and_manifest_preflight(tmp_path):
    package = tmp_path / "candidate"
    shutil.copytree(PACKAGE_ROOT, package, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
    ledger_path = package / "reports" / "independent-dataset-pre-score-gates.json"
    ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
    dataset = next(item for item in ledger["datasets"] if item["dataset_id"] == "slovakia_1000_households_v2")
    gate = next(item for item in dataset["gates"] if item["gate_id"] == "timezone_and_dst_semantics")
    gate["status"] = "pass"
    ledger_path.write_text(json.dumps(ledger, indent=2) + "\n", encoding="utf-8")

    _, validator_failures = validator._validate_once(package)
    builder_errors = manifest_builder.preflight_errors(package)

    assert any("unresolved or failed evidence cannot be marked passed" in error for error in validator_failures)
    assert any("unresolved or failed evidence cannot be marked passed" in error for error in builder_errors)


def test_python_runtime_is_constrained_to_312_series():
    assert validator.supported_python((3, 12, 3))
    assert validator.supported_python((3, 12, 99))
    assert not validator.supported_python((3, 11, 9))
    assert not validator.supported_python((3, 13, 0))


def test_runtime_policy_fails_closed_on_parseable_non_table_project_metadata(tmp_path):
    (tmp_path / "pyproject.toml").write_text("project = []\n", encoding="utf-8")

    errors = validator.runtime_policy_errors(tmp_path)

    assert errors == ["pyproject.toml: project metadata must be a table"]


def test_manifest_rejects_boolean_byte_count_even_when_file_size_is_one(tmp_path):
    target = tmp_path / "README.md"
    target.write_bytes(b"x")
    manifest = tmp_path / "package-manifest.json"
    manifest.write_text(json.dumps({
        "manifest_version": 2,
        "package": "GridWise Benchmark Reproducibility Package",
        "files_count": 1,
        "files": [{"path": "README.md", "bytes": True, "sha256": validator.sha256(target)}],
    }), encoding="utf-8")
    failures = []

    validator._manifest_errors(tmp_path, {"README.md", "package-manifest.json"}, failures)

    assert "Manifest size mismatch: README.md" in failures


def test_stored_validation_metadata_rejects_stale_semantic_scan_fields(tmp_path):
    expected = {
        "status": "passed",
        "required_files": 37,
        "allowlisted_files": 40,
        "manifest_file_set_scan": "passed",
        "manifest_missing_files": [],
        "manifest_unexpected_files": [],
        "source_hash_entries_checked": 20,
        "shareable_content_scan": "passed",
        "independent_dataset_gate_scan": "passed",
        "external_candidate_review_gate_scan": "passed",
        "evidence_scope_scan": "passed",
        "runtime_policy_scan": "passed",
        "raw_dataset_or_run_level_file_scan": "passed",
        "strict_file_allowlist_scan": "passed",
        "unapproved_files": [],
        "symlinks": [],
        "hardlinks": [],
        "nonregular_entries": [],
        "failures": [],
        "scope_note": "current scope",
    }
    stored = dict(expected)
    stored.update({"checksums_verified": 4, "checksum_entries_expected": 4})
    stored["shareable_content_scan"] = "failed"
    (tmp_path / "package-validation.json").write_text(json.dumps(stored), encoding="utf-8")

    errors = validator._stored_validation_errors(tmp_path, 4, expected)

    assert any("field 'shareable_content_scan' differs" in error for error in errors)


def test_primary_candidate_source_pin_omission_is_rejected(tmp_path):
    protocol = tmp_path / "protocols" / "wpuq_2019_household_heldout.json"
    protocol.parent.mkdir()
    protocol.write_text(json.dumps({"source_revision": {"source_files_sha256": {}}, "local_candidate": {"source_files_sha256": {}}}), encoding="utf-8")
    failures = []
    validator._source_hash_errors(tmp_path, failures)
    assert any("Primary local-candidate source hash map must exactly match" in error for error in failures)


def test_bootstrap_candidate_source_pin_omission_is_rejected(tmp_path):
    protocol = tmp_path / "protocols" / "wpuq_heldout_cluster_bootstrap.json"
    protocol.parent.mkdir()
    protocol.write_text(json.dumps({"local_candidate": {"source_files_sha256": {"scripts/reproduce_household_bootstrap.py": "0" * 64}}}), encoding="utf-8")
    failures = []
    validator._bootstrap_source_hash_errors(tmp_path, failures)
    assert any("Bootstrap local-candidate source hash map must exactly match" in error for error in failures)


def test_localized_readme_version_and_status_mismatch_is_rejected(tmp_path):
    protocol = tmp_path / "protocols" / "wpuq_2019_household_heldout.json"
    protocol.parent.mkdir()
    protocol.write_text(json.dumps({"status": "status-en", "local_candidate": {"version": "candidate-v", "source_files_sha256": {}}}), encoding="utf-8")
    (tmp_path / "README.md").write_text("candidate-v status-en", encoding="utf-8")
    (tmp_path / "README.fa.md").write_text("شناسهٔ کاندید: wrong-v\nوضعیت: وضعیت نادرست", encoding="utf-8")
    errors = validator._candidate_metadata_errors(tmp_path)
    assert any("README.fa.md does not contain the primary protocol candidate version" in error for error in errors)
    assert any("README.fa.md does not contain the localized primary protocol status" in error for error in errors)


def test_manifest_version_and_count_mismatch_are_rejected(tmp_path):
    (tmp_path / "package-manifest.json").write_text(json.dumps({
        "manifest_version": 1,
        "package": "wrong",
        "files_count": 99,
        "files": [],
    }), encoding="utf-8")
    failures = []
    validator._manifest_errors(tmp_path, set(), failures)
    assert any("manifest_version must be 2" in error for error in failures)
    assert any("unexpected package name" in error for error in failures)
    assert any("files_count differs" in error for error in failures)
