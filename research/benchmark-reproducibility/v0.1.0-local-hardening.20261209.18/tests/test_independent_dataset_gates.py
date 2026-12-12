import importlib.util
import json
import shutil
from pathlib import Path

import pytest

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "gridwise_independent_dataset_gate_validator",
    PACKAGE_ROOT / "scripts" / "validate_independent_dataset_gates.py",
)
assert SPEC is not None and SPEC.loader is not None
validator = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(validator)
LEDGER_REL = validator.LEDGER_REL
REPORT_REL = validator.REPORT_REL


def _copy_fixture(tmp_path):
    root = tmp_path / "candidate"
    for rel in (LEDGER_REL, REPORT_REL):
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(PACKAGE_ROOT / rel, target)
    return root


def _ledger(root):
    return json.loads((root / LEDGER_REL).read_text(encoding="utf-8"))


def _write(root, ledger):
    (root / LEDGER_REL).write_text(json.dumps(ledger, indent=2) + "\n", encoding="utf-8")


def test_reviewed_ten_source_ledger_passes_and_authorizes_no_scoring(tmp_path):
    root = _copy_fixture(tmp_path)

    assert validator.validate(root) == []
    result = validator.main(root)
    assert result["status"] == "passed"
    assert result["screened_dataset_count"] == 10
    assert result["eligible_dataset_count"] == 0
    assert result["scoring_allowed"] is False


@pytest.mark.parametrize(
    ("dataset_id", "gate_id"),
    [
        ("slovakia_1000_households_v2", "timezone_and_dst_semantics"),
        ("slovakia_1000_households_v2", "completeness_and_missingness"),
        ("switzerland_residential_v1", "target_semantics_and_unit"),
        ("switzerland_residential_v1", "whole_home_scope_and_selection"),
    ],
)
def test_unresolved_semantic_gate_cannot_be_marked_pass(tmp_path, dataset_id, gate_id):
    root = _copy_fixture(tmp_path)
    ledger = _ledger(root)
    dataset = next(item for item in ledger["datasets"] if item["dataset_id"] == dataset_id)
    gate = next(item for item in dataset["gates"] if item["gate_id"] == gate_id)
    gate["status"] = "pass"
    _write(root, ledger)

    errors = validator.validate(root)

    assert any("unresolved or failed evidence cannot be marked passed" in error for error in errors)
    assert any("score_permission disagrees" in error or "stored decision differs" in error for error in errors) is False


def test_unknown_gate_state_is_rejected_even_when_it_sounds_positive(tmp_path):
    root = _copy_fixture(tmp_path)
    ledger = _ledger(root)
    gate = ledger["datasets"][0]["gates"][5]
    gate["status"] = "verified-ish"
    _write(root, ledger)

    errors = validator.validate(root)

    assert any("must be pass, fail, or unresolved" in error for error in errors)
    assert any("differs from the reviewed status" in error for error in errors)


def test_missing_gate_and_duplicate_gate_id_are_rejected(tmp_path):
    root = _copy_fixture(tmp_path)
    ledger = _ledger(root)
    gates = ledger["datasets"][0]["gates"]
    gates.pop(2)
    gates[-1]["gate_id"] = gates[0]["gate_id"]
    _write(root, ledger)

    errors = validator.validate(root)

    assert any("must contain all 9 required gates exactly once" in error for error in errors)
    assert any("must list each required gate once" in error for error in errors)


def test_protocol_cannot_be_declared_frozen_without_a_valid_hash(tmp_path):
    root = _copy_fixture(tmp_path)
    ledger = _ledger(root)
    dataset = ledger["datasets"][0]
    dataset["protocol"] = {"frozen": True, "protocol_id": "candidate-protocol", "sha256": None}
    dataset["score_permission"] = True
    _write(root, ledger)

    errors = validator.validate(root)

    assert any("frozen protocol requires a non-empty id and lowercase SHA-256" in error for error in errors)
    assert any("score_permission must remain false" in error for error in errors)
    assert any("score_permission disagrees with recomputed fail-closed eligibility" in error for error in errors)


def test_all_pass_claim_does_not_override_pinned_unresolved_evidence_or_unfrozen_protocol(tmp_path):
    root = _copy_fixture(tmp_path)
    ledger = _ledger(root)
    dataset = ledger["datasets"][0]
    for gate in dataset["gates"]:
        gate["status"] = "pass"
    dataset["assessment"] = "conditional_unresolved_gates"
    dataset["score_permission"] = True
    _write(root, ledger)

    errors = validator.validate(root)

    assert any("differs from the reviewed status" in error for error in errors)
    assert any("score_permission must remain false" in error for error in errors)
    assert any("score_permission disagrees with recomputed fail-closed eligibility" in error for error in errors)


def test_dataset_and_global_score_permission_cannot_be_turned_on(tmp_path):
    root = _copy_fixture(tmp_path)
    ledger = _ledger(root)
    ledger["datasets"][0]["score_permission"] = True
    ledger["decision"]["scoring_allowed"] = True
    ledger["decision"]["eligible_dataset_count"] = 1
    _write(root, ledger)

    errors = validator.validate(root)

    assert any("score_permission must remain false" in error for error in errors)
    assert any("stored decision differs from the reviewed no-scoring decision" in error for error in errors)


def test_conditional_candidates_cannot_borrow_each_others_evidence(tmp_path):
    root = _copy_fixture(tmp_path)
    ledger = _ledger(root)
    slovakia = ledger["datasets"][0]
    timezone_gate = next(item for item in slovakia["gates"] if item["gate_id"] == "timezone_and_dst_semantics")
    timezone_gate["evidence_refs"] = ["5"]
    _write(root, ledger)

    errors = validator.validate(root)

    assert any("dangling or cross-dataset evidence reference" in error for error in errors)


def test_citation_urls_must_match_the_hash_pinned_screening_report(tmp_path):
    root = _copy_fixture(tmp_path)
    ledger = _ledger(root)
    ledger["source_citations"][0]["url"] = "https://example.invalid/not-the-source"
    _write(root, ledger)

    errors = validator.validate(root)

    assert any("source citations differ from exact numbered citations" in error for error in errors)


def test_report_content_is_pinned_even_if_ledger_hash_is_rewritten(tmp_path):
    root = _copy_fixture(tmp_path)
    report = root / REPORT_REL
    report.write_text(report.read_text(encoding="utf-8") + "\nEdited after screening.\n", encoding="utf-8")
    ledger = _ledger(root)
    ledger["screening_report_sha256"] = validator._sha256_bytes(report.read_bytes())
    _write(root, ledger)

    errors = validator.validate(root)

    assert any("report bytes differ from the reviewed SHA-256 pin" in error for error in errors)
    assert any("screening_report_sha256 differs from the reviewed fail-closed contract" in error for error in errors)


def test_ledger_rejects_baseline_hash_drift(tmp_path):
    root = _copy_fixture(tmp_path)
    ledger = _ledger(root)
    ledger["baseline_archive_sha256"] = "0" * 64
    _write(root, ledger)

    errors = validator.validate(root)

    assert any("baseline_archive_sha256 differs from the reviewed fail-closed contract" in error for error in errors)


def test_gate_citations_must_exist_on_the_referenced_report_lines(tmp_path):
    root = _copy_fixture(tmp_path)
    ledger = _ledger(root)
    gate = next(item for item in ledger["datasets"][0]["gates"] if item["gate_id"] == "target_semantics_and_unit")
    gate["report_lines"] = [11]
    _write(root, ledger)

    errors = validator.validate(root)

    assert any("evidence refs do not occur on its cited report lines" in error for error in errors)


def test_strict_json_rejects_duplicate_score_permission_key(tmp_path):
    root = _copy_fixture(tmp_path)
    path = root / LEDGER_REL
    text = path.read_text(encoding="utf-8")
    text = text.replace('"score_permission": false,', '"score_permission": true,\n      "score_permission": false,', 1)
    path.write_text(text, encoding="utf-8")

    errors = validator.validate(root)

    assert any("strict JSON parse failed" in error and "duplicate JSON object key 'score_permission'" in error for error in errors)


def test_unknown_or_duplicate_dataset_records_are_rejected(tmp_path):
    root = _copy_fixture(tmp_path)
    ledger = _ledger(root)
    ledger["datasets"][1]["dataset_id"] = ledger["datasets"][0]["dataset_id"]
    _write(root, ledger)

    errors = validator.validate(root)

    assert any("datasets must contain the ten screened sources exactly once" in error for error in errors)
    assert any("duplicate dataset_id entries" in error for error in errors)


def test_model_contract_cannot_relax_no_resampling_or_no_gap_filling(tmp_path):
    root = _copy_fixture(tmp_path)
    ledger = _ledger(root)
    ledger["model_contract"]["resampling_allowed"] = True
    ledger["model_contract"]["gap_filling_or_interpolation_allowed"] = True
    _write(root, ledger)

    errors = validator.validate(root)

    assert any("model_contract differs from the reviewed fail-closed contract" in error for error in errors)
