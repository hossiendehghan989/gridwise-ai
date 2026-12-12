import importlib.util
import json
import shutil
from pathlib import Path

import pytest

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "gridwise_external_candidate_review_validator",
    PACKAGE_ROOT / "scripts" / "validate_external_candidate_review.py",
)
assert SPEC is not None and SPEC.loader is not None
validator = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(validator)
LEDGER_REL = validator.LEDGER_REL
REPORT_REL = validator.REPORT_REL
PRIOR_LEDGER_REL = validator.PRIOR_LEDGER_REL


def _copy_fixture(tmp_path):
    root = tmp_path / "candidate"
    for relative in (LEDGER_REL, REPORT_REL, PRIOR_LEDGER_REL):
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(PACKAGE_ROOT / relative, target)
    return root


def _ledger(root):
    return json.loads((root / LEDGER_REL).read_text(encoding="utf-8"))


def _write(root, ledger):
    (root / LEDGER_REL).write_text(json.dumps(ledger, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _dataset(ledger, dataset_id):
    return next(item for item in ledger["datasets"] if item["dataset_id"] == dataset_id)


def _gate(dataset, gate_id):
    return next(item for item in dataset["gates"] if item["gate_id"] == gate_id)


def test_reviewed_three_source_addendum_passes_and_authorizes_no_scoring(tmp_path):
    root = _copy_fixture(tmp_path)

    assert validator.validate(root) == []
    result = validator.main(root)

    assert result["status"] == "passed"
    assert result["new_source_count"] == 3
    assert result["cumulative_screened_source_count"] == 13
    assert result["eligible_dataset_count"] == 0
    assert result["scoring_allowed"] is False


@pytest.mark.parametrize(
    ("dataset_id", "gate_id"),
    [
        ("ecd_uy_thc_v1", "target_semantics_and_unit"),
        ("ecd_uy_thc_v1", "completeness_and_missingness"),
        ("heapo_v1", "target_semantics_and_unit"),
        ("heapo_v1", "whole_home_scope_and_selection"),
        ("opsd_household_data_2020_04_15", "native_15_minute_cadence"),
        ("opsd_household_data_2020_04_15", "target_semantics_and_unit"),
        ("opsd_household_data_2020_04_15", "completeness_and_missingness"),
    ],
)
def test_unresolved_or_failed_source_specific_gate_cannot_be_promoted(tmp_path, dataset_id, gate_id):
    root = _copy_fixture(tmp_path)
    ledger = _ledger(root)
    _gate(_dataset(ledger, dataset_id), gate_id)["status"] = "pass"
    _write(root, ledger)

    errors = validator.validate(root)

    assert any("differs from the reviewed status" in error for error in errors)


def test_marking_every_gate_pass_and_freezing_a_fabricated_protocol_does_not_authorize_scoring(tmp_path):
    root = _copy_fixture(tmp_path)
    ledger = _ledger(root)
    dataset = _dataset(ledger, "ecd_uy_thc_v1")
    for gate in dataset["gates"]:
        gate["status"] = "pass"
    dataset["protocol"] = {"frozen": True, "protocol_id": "invented", "sha256": "a" * 64}
    dataset["score_permission"] = True
    ledger["decision"].update({"scoring_allowed": True, "eligible_dataset_count": 1, "scored_dataset_count": 1})
    artifact = next(item for item in ledger["artifacts"] if item["dataset_id"] == "ecd_uy_thc_v1")
    artifact["local_rehash"] = {"algorithm": "MD5", "value": artifact["official_digest"]["value"]}
    _write(root, ledger)

    errors = validator.validate(root)

    assert any("status; unresolved or failed evidence cannot be marked passed" in error for error in errors)
    assert any("protocol must remain explicitly unfrozen" in error for error in errors)
    assert any("score_permission must remain false" in error for error in errors)
    assert any("artifact identity, official digest, license, or local-rehash status" in error for error in errors)
    assert any("global decision differs" in error for error in errors)


def test_turning_on_source_or_global_permission_is_rejected(tmp_path):
    root = _copy_fixture(tmp_path)
    ledger = _ledger(root)
    _dataset(ledger, "heapo_v1")["score_permission"] = True
    ledger["decision"]["scoring_allowed"] = True
    ledger["decision"]["eligible_dataset_count"] = 1
    _write(root, ledger)

    errors = validator.validate(root)

    assert any("score_permission must remain false" in error for error in errors)
    assert any("global decision differs" in error for error in errors)


def test_local_rehash_cannot_be_claimed_without_changing_the_pinned_artifact_record(tmp_path):
    root = _copy_fixture(tmp_path)
    ledger = _ledger(root)
    artifact = next(item for item in ledger["artifacts"] if item["dataset_id"] == "heapo_v1")
    artifact["local_rehash"] = {"algorithm": "MD5", "value": artifact["official_digest"]["value"]}
    _write(root, ledger)

    errors = validator.validate(root)

    assert any("artifact identity, official digest, license, or local-rehash status" in error for error in errors)
    assert any("selected_artifact_digest_pinned" in error for error in errors) is False


def test_opsd_resampling_and_gap_fill_are_fixed_failures_not_textual_passes(tmp_path):
    root = _copy_fixture(tmp_path)
    ledger = _ledger(root)
    opsd = _dataset(ledger, "opsd_household_data_2020_04_15")
    assert _gate(opsd, "native_15_minute_cadence")["status"] == "fail"
    assert _gate(opsd, "completeness_and_missingness")["status"] == "fail"
    assert opsd["score_permission"] is False

    _gate(opsd, "native_15_minute_cadence")["rationale"] = "A 15-minute output exists, therefore it is native."
    _write(root, ledger)

    errors = validator.validate(root)

    assert any("pinned evidence mapping and rationale" in error for error in errors)


def test_cross_source_citation_borrowing_and_uncited_report_lines_are_rejected(tmp_path):
    root = _copy_fixture(tmp_path)
    ledger = _ledger(root)
    gate = _gate(_dataset(ledger, "ecd_uy_thc_v1"), "timezone_and_dst_semantics")
    gate["evidence_refs"] = ["6"]
    _write(root, ledger)

    errors = validator.validate(root)

    assert any("cross-source evidence reference" in error for error in errors)

    ledger = _ledger(root)
    gate = _gate(_dataset(ledger, "ecd_uy_thc_v1"), "target_semantics_and_unit")
    gate["report_lines"] = [15]
    _write(root, ledger)
    errors = validator.validate(root)

    assert any("evidence refs do not occur on its cited report lines" in error for error in errors)


def test_source_artifact_digest_and_license_metadata_are_pinned(tmp_path):
    root = _copy_fixture(tmp_path)
    ledger = _ledger(root)
    ledger["artifacts"][0]["official_digest"]["value"] = "0" * 32
    ledger["artifacts"][0]["selected_file_license"] = "CC BY 4.0"
    _write(root, ledger)

    errors = validator.validate(root)

    assert any("artifact identity, official digest, license, or local-rehash status" in error for error in errors)


def test_source_facts_cannot_be_rewritten_to_hide_interval_or_pv_uncertainty(tmp_path):
    root = _copy_fixture(tmp_path)
    ledger = _ledger(root)
    _dataset(ledger, "ecd_uy_thc_v1")["source_facts"]["timestamp"] = "Interval start is confirmed."
    _write(root, ledger)

    errors = validator.validate(root)

    assert any("source_facts differ from the reviewed report" in error for error in errors)


def test_review_report_bytes_remain_hash_pinned(tmp_path):
    root = _copy_fixture(tmp_path)
    report = root / REPORT_REL
    report.write_text(report.read_text(encoding="utf-8") + "\nEdited.\n", encoding="utf-8")

    errors = validator.validate(root)

    assert any("bytes differ from the reviewed SHA-256 pin" in error for error in errors)


def test_prior_ten_source_ledger_is_hash_pinned(tmp_path):
    root = _copy_fixture(tmp_path)
    prior = root / PRIOR_LEDGER_REL
    prior.write_text(prior.read_text(encoding="utf-8") + "\n", encoding="utf-8")

    errors = validator.validate(root)

    assert any("bytes differ from the exact .15 ledger pin" in error for error in errors)


def test_missing_duplicate_unknown_sources_and_duplicate_gates_are_rejected(tmp_path):
    root = _copy_fixture(tmp_path)
    ledger = _ledger(root)
    ledger["datasets"].pop()
    ledger["datasets"][1]["dataset_id"] = ledger["datasets"][0]["dataset_id"]
    gates = _dataset(ledger, "ecd_uy_thc_v1")["gates"]
    gates[-1]["gate_id"] = gates[0]["gate_id"]
    _write(root, ledger)

    errors = validator.validate(root)

    assert any("three reviewed sources exactly once" in error for error in errors)
    assert any("each required gate once in canonical order" in error for error in errors)


def test_malformed_gate_state_types_fail_closed_without_raising(tmp_path):
    root = _copy_fixture(tmp_path)
    ledger = _ledger(root)
    _gate(_dataset(ledger, "ecd_uy_thc_v1"), "target_semantics_and_unit")["status"] = ["pass"]
    _write(root, ledger)

    errors = validator.validate(root)

    assert any("status must be pass, fail, or unresolved" in error for error in errors)
    assert any("differs from the reviewed status" in error for error in errors)


def test_strict_json_rejects_duplicate_score_permission_keys(tmp_path):
    root = _copy_fixture(tmp_path)
    path = root / LEDGER_REL
    text = path.read_text(encoding="utf-8")
    text = text.replace('"score_permission": false,', '"score_permission": true,\n      "score_permission": false,', 1)
    path.write_text(text, encoding="utf-8")

    errors = validator.validate(root)

    assert any("duplicate JSON object key 'score_permission'" in error for error in errors)


def test_unlinked_or_missing_report_is_rejected(tmp_path):
    root = _copy_fixture(tmp_path)
    (root / REPORT_REL).unlink()

    errors = validator.validate(root)

    assert any("missing, non-regular, or symlinked file" in error for error in errors)
