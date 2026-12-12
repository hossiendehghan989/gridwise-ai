#!/usr/bin/env python3
"""Fail-closed validation for the independent-dataset pre-score gate ledger."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.strict_json import strict_json_loads

LEDGER_REL = "reports/independent-dataset-pre-score-gates.json"
REPORT_REL = "reports/independent-dataset-screening-2026-12-09.md"
EXPECTED_CANDIDATE_VERSION = "0.1.0-local-hardening.20261209.15"
EXPECTED_BASELINE_SHA256 = "df112b0d9ba31672298046e815ac32777378d1010fa544cf1c2654557e669e23"
EXPECTED_REPORT_SHA256 = "f8094408cbb7ba1aa97ed3a93daca294beae1bb1309fb2a20491634f33748e48"
REPORT_REFERENCE_RE = re.compile(r'^\[(\d+)\]:\s+(https://\S+)\s+"([^\"]+)"\s*$')
SHA256_RE = re.compile(r"[0-9a-f]{64}\Z")

GATE_DEFINITIONS = [
    {
        "gate_id": "access_and_license",
        "meaning": "Public access and license are sufficiently clear for the current repeatable, open candidate scope.",
    },
    {
        "gate_id": "official_release_identity",
        "meaning": "An authoritative, versioned or otherwise stable release identity is documented.",
    },
    {
        "gate_id": "selected_artifact_digest_pinned",
        "meaning": "The exact selected source file has its authoritative published digest and a local rehash recorded together.",
    },
    {
        "gate_id": "native_15_minute_cadence",
        "meaning": "The chosen series is natively sampled at the required 15-minute cadence; resampling cannot satisfy this gate.",
    },
    {
        "gate_id": "target_semantics_and_unit",
        "meaning": "The chosen target is compatible with interval-average active power in W under a documented, direct conversion.",
    },
    {
        "gate_id": "timezone_and_dst_semantics",
        "meaning": "Source timestamp basis, timezone, DST gaps/folds, and deterministic Europe/Berlin feature construction are resolved.",
    },
    {
        "gate_id": "completeness_and_missingness",
        "meaning": "Missing values, incomplete days, outages, and valid-window rules are documented and compatible with the frozen features.",
    },
    {
        "gate_id": "whole_home_scope_and_selection",
        "meaning": "Whole-home or otherwise eligible independent unit identity and deterministic selection rules are defined.",
    },
    {
        "gate_id": "pre_score_protocol_frozen",
        "meaning": "A source-specific target, selection, window, missingness, and transformation protocol is preregistered and hash-pinned before any score.",
    },
]
MODEL_CONTRACT = {
    "required_native_cadence_minutes": 15,
    "target_semantics": "average active power per interval, expressed in W after an explicit direct unit conversion if needed",
    "required_lags_samples": [1, 4, 96],
    "rolling_mean_samples": 4,
    "calendar_timezone": "Europe/Berlin",
    "timezone_or_dst_guessing_allowed": False,
    "resampling_allowed": False,
    "gap_filling_or_interpolation_allowed": False,
    "target_substitution_allowed": False,
}
EVIDENCE_NOTICE = (
    "Citation pointers below resolve to the exact SHA-256-pinned screening report; source-page response bytes were not captured in this package. "
    "Citation presence and in-package hashes are not independent proof of source authenticity or data semantics."
)
DECISION_REASON = (
    "Every candidate has at least one failed or unresolved gate, and no source-specific protocol is frozen. "
    "No independent dataset is approved for scoring."
)
EXPECTED_DECISION = {
    "scoring_allowed": False,
    "eligible_dataset_count": 0,
    "scored_dataset_count": 0,
    "no_raw_data_bundled": True,
    "reason": DECISION_REASON,
}

# The status matrix is pinned to the reviewed screening report. A JSON edit alone
# cannot turn a missing or unresolved fact into a pass.
EXPECTED_DATASETS: dict[str, dict[str, Any]] = {
    "slovakia_1000_households_v2": {
        "display_name": "Slovak 1,000-household dataset, version 2",
        "assessment": "conditional_unresolved_gates",
        "source_refs": ["1", "2", "3"],
        "report_lines": [9, 11],
        "statuses": ["pass", "pass", "unresolved", "pass", "pass", "unresolved", "unresolved", "pass", "unresolved"],
    },
    "switzerland_residential_v1": {
        "display_name": "Swiss residential electricity load profiles, version 1",
        "assessment": "conditional_unresolved_gates",
        "source_refs": ["4", "5"],
        "report_lines": [13, 15],
        "statuses": ["pass", "pass", "unresolved", "pass", "unresolved", "pass", "unresolved", "unresolved", "unresolved"],
    },
    "low_carbon_london": {
        "display_name": "Low Carbon London",
        "assessment": "blocked_by_known_mismatch",
        "source_refs": ["6", "7", "8"],
        "report_lines": [19],
        "statuses": ["unresolved", "unresolved", "unresolved", "fail", "fail", "unresolved", "unresolved", "pass", "unresolved"],
    },
    "ausgrid_solar_home": {
        "display_name": "Ausgrid Solar Home Electricity Data",
        "assessment": "blocked_by_known_mismatch",
        "source_refs": ["9"],
        "report_lines": [20],
        "statuses": ["pass", "unresolved", "unresolved", "fail", "unresolved", "unresolved", "unresolved", "unresolved", "unresolved"],
    },
    "cer_irish_smart_meter_trial": {
        "display_name": "CER Smart Metering Trial (Ireland)",
        "assessment": "blocked_by_known_mismatch",
        "source_refs": ["10", "11"],
        "report_lines": [21],
        "statuses": ["fail", "pass", "unresolved", "fail", "fail", "unresolved", "unresolved", "pass", "unresolved"],
    },
    "pecan_street_dataport": {
        "display_name": "Pecan Street Dataport",
        "assessment": "blocked_by_known_mismatch",
        "source_refs": ["12", "13"],
        "report_lines": [22],
        "statuses": ["fail", "unresolved", "unresolved", "pass", "unresolved", "unresolved", "unresolved", "unresolved", "unresolved"],
    },
    "uk_dale": {
        "display_name": "UK-DALE",
        "assessment": "blocked_by_known_mismatch",
        "source_refs": ["14", "15"],
        "report_lines": [23],
        "statuses": ["pass", "unresolved", "unresolved", "fail", "pass", "unresolved", "unresolved", "pass", "unresolved"],
    },
    "ampds2_v3_1": {
        "display_name": "AMPds2, version 3.1",
        "assessment": "blocked_by_known_mismatch",
        "source_refs": ["16", "17"],
        "report_lines": [24],
        "statuses": ["pass", "pass", "unresolved", "fail", "fail", "unresolved", "unresolved", "unresolved", "unresolved"],
    },
    "umass_smartstar": {
        "display_name": "UMass Smart* dataset",
        "assessment": "blocked_by_known_mismatch",
        "source_refs": ["18"],
        "report_lines": [25],
        "statuses": ["unresolved", "unresolved", "unresolved", "fail", "unresolved", "unresolved", "unresolved", "unresolved", "unresolved"],
    },
    "redd": {
        "display_name": "REDD",
        "assessment": "blocked_by_known_mismatch",
        "source_refs": ["19"],
        "report_lines": [26],
        "statuses": ["unresolved", "unresolved", "unresolved", "fail", "fail", "unresolved", "unresolved", "pass", "unresolved"],
    },
}

TOP_KEYS = {
    "schema", "candidate_version", "baseline_archive_sha256", "screening_report_sha256",
    "screened_dataset_count", "evidence_notice", "model_contract", "gate_definitions",
    "source_citations", "datasets", "decision",
}
DATASET_KEYS = {
    "dataset_id", "display_name", "assessment", "score_permission", "source_refs",
    "report_lines", "protocol", "gates",
}
PROTOCOL_KEYS = {"frozen", "protocol_id", "sha256"}
GATE_KEYS = {"gate_id", "status", "evidence_refs", "report_lines", "rationale"}
CITATION_KEYS = {"citation_id", "title", "url"}


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _is_regular_file(path: Path) -> bool:
    return path.is_file() and not path.is_symlink()


def _report_citations(report_text: str, errors: list[str]) -> dict[str, dict[str, str]]:
    citations: dict[str, dict[str, str]] = {}
    for line_number, line in enumerate(report_text.splitlines(), start=1):
        match = REPORT_REFERENCE_RE.fullmatch(line)
        if not match:
            continue
        citation_id, url, title = match.groups()
        if citation_id in citations:
            errors.append(f"{REPORT_REL}:{line_number}: duplicate citation id {citation_id}")
        citations[citation_id] = {"title": title, "url": url}
    if list(citations) != [str(number) for number in range(1, 20)]:
        errors.append(f"{REPORT_REL}: expected citation references 1 through 19 exactly once and in order")
    return citations


def _exact_keys(value: Any, expected: set[str], location: str, errors: list[str]) -> bool:
    if not isinstance(value, dict):
        errors.append(f"{location}: expected an object")
        return False
    missing = expected - set(value)
    extra = set(value) - expected
    if missing:
        errors.append(f"{location}: missing keys {sorted(missing)}")
    if extra:
        errors.append(f"{location}: unapproved keys {sorted(extra)}")
    return not missing and not extra


def validate(root: Path = ROOT) -> list[str]:
    """Return all integrity, schema, evidence, and fail-closed decision errors."""
    root = Path(root).absolute()
    errors: list[str] = []
    report_path = root / REPORT_REL
    ledger_path = root / LEDGER_REL
    if not _is_regular_file(report_path):
        return [f"{REPORT_REL}: missing, non-regular, or symlinked report"]
    try:
        report_bytes = report_path.read_bytes()
        report_text = report_bytes.decode("utf-8")
    except (OSError, UnicodeError) as exc:
        return [f"{REPORT_REL}: cannot read UTF-8 report: {exc}"]
    actual_report_hash = _sha256_bytes(report_bytes)
    if actual_report_hash != EXPECTED_REPORT_SHA256:
        errors.append(f"{REPORT_REL}: report bytes differ from the reviewed SHA-256 pin")
    citations = _report_citations(report_text, errors)
    if not _is_regular_file(ledger_path):
        return [*errors, f"{LEDGER_REL}: missing, non-regular, or symlinked ledger"]
    try:
        ledger = strict_json_loads(ledger_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        return [*errors, f"{LEDGER_REL}: strict JSON parse failed: {exc}"]
    if not _exact_keys(ledger, TOP_KEYS, "$", errors):
        return errors

    expected_top = {
        "schema": "gridwise-independent-dataset-pre-score-gates/v1",
        "candidate_version": EXPECTED_CANDIDATE_VERSION,
        "baseline_archive_sha256": EXPECTED_BASELINE_SHA256,
        "screening_report_sha256": EXPECTED_REPORT_SHA256,
        "screened_dataset_count": len(EXPECTED_DATASETS),
        "evidence_notice": EVIDENCE_NOTICE,
        "model_contract": MODEL_CONTRACT,
        "gate_definitions": GATE_DEFINITIONS,
    }
    for field, expected in expected_top.items():
        if ledger.get(field) != expected:
            errors.append(f"{LEDGER_REL}: {field} differs from the reviewed fail-closed contract")
    if ledger.get("screening_report_sha256") != actual_report_hash:
        errors.append(f"{LEDGER_REL}: screening_report_sha256 does not match the captured report bytes")

    citation_rows = ledger.get("source_citations")
    if not isinstance(citation_rows, list):
        errors.append(f"{LEDGER_REL}: source_citations must be a list")
        citation_rows = []
    observed_citations: dict[str, dict[str, str]] = {}
    for index, row in enumerate(citation_rows):
        location = f"$.source_citations[{index}]"
        if not _exact_keys(row, CITATION_KEYS, location, errors):
            continue
        citation_id = row.get("citation_id")
        if not isinstance(citation_id, str) or citation_id in observed_citations:
            errors.append(f"{LEDGER_REL}: {location}.citation_id must be unique text")
            continue
        if not isinstance(row.get("title"), str) or not isinstance(row.get("url"), str):
            errors.append(f"{LEDGER_REL}: {location} title and url must be strings")
            continue
        observed_citations[citation_id] = {"title": row["title"], "url": row["url"]}
    if observed_citations != citations:
        errors.append(f"{LEDGER_REL}: source citations differ from exact numbered citations in the pinned screening report")

    report_lines = report_text.splitlines()
    datasets = ledger.get("datasets")
    if not isinstance(datasets, list):
        errors.append(f"{LEDGER_REL}: datasets must be a list")
        datasets = []
    observed_ids: list[str] = []
    computed_eligible = 0
    for index, dataset in enumerate(datasets):
        location = f"$.datasets[{index}]"
        if not _exact_keys(dataset, DATASET_KEYS, location, errors):
            continue
        dataset_id = dataset.get("dataset_id")
        if not isinstance(dataset_id, str) or dataset_id not in EXPECTED_DATASETS:
            errors.append(f"{LEDGER_REL}: {location}.dataset_id is not an approved screened source")
            continue
        observed_ids.append(dataset_id)
        expected = EXPECTED_DATASETS[dataset_id]
        for field in ("display_name", "assessment", "source_refs", "report_lines"):
            if dataset.get(field) != expected[field]:
                errors.append(f"{LEDGER_REL}: {location}.{field} differs from the pinned screening assessment")
        if dataset.get("score_permission") is not False:
            errors.append(f"{LEDGER_REL}: {location}.score_permission must remain false")

        protocol = dataset.get("protocol")
        if _exact_keys(protocol, PROTOCOL_KEYS, f"{location}.protocol", errors):
            frozen = protocol.get("frozen")
            protocol_id = protocol.get("protocol_id")
            protocol_hash = protocol.get("sha256")
            if not isinstance(frozen, bool):
                errors.append(f"{LEDGER_REL}: {location}.protocol.frozen must be boolean")
            if frozen is False and (protocol_id is not None or protocol_hash is not None):
                errors.append(f"{LEDGER_REL}: unfrozen protocol must not claim a protocol id or hash")
            if frozen is not False or protocol_id is not None or protocol_hash is not None:
                errors.append(f"{LEDGER_REL}: reviewed screening has no source-specific frozen protocol")
            if frozen is True and (
                not isinstance(protocol_id, str) or not protocol_id.strip()
                or not isinstance(protocol_hash, str) or not SHA256_RE.fullmatch(protocol_hash)
            ):
                errors.append(f"{LEDGER_REL}: frozen protocol requires a non-empty id and lowercase SHA-256")

        gates = dataset.get("gates")
        if not isinstance(gates, list) or len(gates) != len(GATE_DEFINITIONS):
            errors.append(f"{LEDGER_REL}: {location}.gates must contain all {len(GATE_DEFINITIONS)} required gates exactly once")
            gates = gates if isinstance(gates, list) else []
        observed_gate_ids: list[str] = []
        status_by_id: dict[str, str] = {}
        for gate_index, gate in enumerate(gates):
            gate_location = f"{location}.gates[{gate_index}]"
            if not _exact_keys(gate, GATE_KEYS, gate_location, errors):
                continue
            gate_id = gate.get("gate_id")
            if not isinstance(gate_id, str) or gate_id not in {item["gate_id"] for item in GATE_DEFINITIONS}:
                errors.append(f"{LEDGER_REL}: {gate_location}.gate_id is unknown")
                continue
            observed_gate_ids.append(gate_id)
            state = gate.get("status")
            if state not in {"pass", "fail", "unresolved"}:
                errors.append(f"{LEDGER_REL}: {gate_location}.status must be pass, fail, or unresolved")
            else:
                status_by_id[gate_id] = state
            if not isinstance(gate.get("rationale"), str) or not gate["rationale"].strip():
                errors.append(f"{LEDGER_REL}: {gate_location}.rationale must be non-empty")
            gate_refs = gate.get("evidence_refs")
            if not isinstance(gate_refs, list) or any(not isinstance(ref, str) for ref in gate_refs):
                errors.append(f"{LEDGER_REL}: {gate_location}.evidence_refs must be a list of citation ids")
                gate_refs = []
            elif len(gate_refs) != len(set(gate_refs)):
                errors.append(f"{LEDGER_REL}: {gate_location}.evidence_refs contains duplicates")
            if gate_id == "pre_score_protocol_frozen":
                if gate_refs:
                    errors.append(f"{LEDGER_REL}: {gate_location} cannot cite an absent frozen protocol")
            elif any(ref not in expected["source_refs"] or ref not in citations for ref in gate_refs):
                errors.append(f"{LEDGER_REL}: {gate_location} contains a dangling or cross-dataset evidence reference")
            gate_report_lines = gate.get("report_lines")
            if (
                not isinstance(gate_report_lines, list)
                or not gate_report_lines
                or any(isinstance(line, bool) or not isinstance(line, int) or line < 1 or line > len(report_lines) for line in gate_report_lines)
            ):
                errors.append(f"{LEDGER_REL}: {gate_location}.report_lines must point to existing report lines")
            elif gate_id == "pre_score_protocol_frozen":
                if 30 not in gate_report_lines:
                    errors.append(f"{LEDGER_REL}: {gate_location} must point to the report's explicit no-scoring decision")
            else:
                cited_on_lines = set(re.findall(r"\[(\d+)\]", "\n".join(report_lines[line - 1] for line in gate_report_lines)))
                if not set(gate_refs).issubset(cited_on_lines):
                    errors.append(f"{LEDGER_REL}: {gate_location} evidence refs do not occur on its cited report lines")

        gate_ids = [item["gate_id"] for item in GATE_DEFINITIONS]
        if observed_gate_ids != gate_ids:
            errors.append(f"{LEDGER_REL}: {location}.gates must list each required gate once in canonical order")
        expected_statuses = dict(zip(gate_ids, expected["statuses"], strict=True))
        for gate_id, expected_status in expected_statuses.items():
            if status_by_id.get(gate_id) != expected_status:
                errors.append(f"{LEDGER_REL}: {location}.{gate_id} differs from the reviewed status; unresolved or failed evidence cannot be marked passed")

        all_pass = len(status_by_id) == len(gate_ids) and all(status_by_id.get(gate_id) == "pass" for gate_id in gate_ids)
        protocol_ready = (
            isinstance(protocol, dict)
            and protocol.get("frozen") is True
            and isinstance(protocol.get("protocol_id"), str)
            and isinstance(protocol.get("sha256"), str)
            and bool(SHA256_RE.fullmatch(protocol["sha256"]))
        )
        dataset_allowed = bool(all_pass and protocol_ready and dataset.get("source_refs") and all(ref in citations for ref in dataset["source_refs"]))
        if dataset_allowed:
            computed_eligible += 1
        if dataset.get("score_permission") is not dataset_allowed:
            errors.append(f"{LEDGER_REL}: {location}.score_permission disagrees with recomputed fail-closed eligibility")
        derived_assessment = "blocked_by_known_mismatch" if "fail" in status_by_id.values() else "conditional_unresolved_gates"
        if dataset.get("assessment") != derived_assessment:
            errors.append(f"{LEDGER_REL}: {location}.assessment disagrees with its gate states")

    if observed_ids != list(EXPECTED_DATASETS):
        errors.append(f"{LEDGER_REL}: datasets must contain the ten screened sources exactly once in canonical order")
    if len(observed_ids) != len(set(observed_ids)):
        errors.append(f"{LEDGER_REL}: duplicate dataset_id entries are not allowed")

    decision = ledger.get("decision")
    if decision != EXPECTED_DECISION:
        errors.append(f"{LEDGER_REL}: stored decision differs from the reviewed no-scoring decision")
    if computed_eligible != EXPECTED_DECISION["eligible_dataset_count"]:
        errors.append(f"{LEDGER_REL}: recomputed eligible count differs from the stored decision")
    if computed_eligible > 0 and decision == EXPECTED_DECISION:
        errors.append(f"{LEDGER_REL}: internal decision inconsistency: eligible sources exist but stored decision blocks all scoring")
    return errors


def main(root: Path = ROOT) -> dict[str, Any]:
    errors = validate(root)
    result = {
        "status": "failed" if errors else "passed",
        "screened_dataset_count": len(EXPECTED_DATASETS),
        "eligible_dataset_count": 0 if errors else EXPECTED_DECISION["eligible_dataset_count"],
        "scoring_allowed": False if errors else EXPECTED_DECISION["scoring_allowed"],
        "errors": errors,
    }
    print(json.dumps(result, indent=2))
    if errors:
        raise SystemExit(1)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT, help="candidate package root")
    args = parser.parse_args()
    main(args.root)
