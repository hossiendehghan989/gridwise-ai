#!/usr/bin/env python3
"""Fail-closed validation for the three-source external-review addendum."""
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

LEDGER_REL = "reports/external-candidate-review-gates-2026-12-09.json"
REPORT_REL = "reports/external-candidate-review-2026-12-09.md"
PRIOR_LEDGER_REL = "reports/independent-dataset-pre-score-gates.json"
EXPECTED_CANDIDATE_VERSION = "0.1.0-local-hardening.20261209.16"
EXPECTED_PARENT_ARCHIVE_SHA256 = "65610aeb6f232336c6c60c7b709c68ae75ad67ac23b5a4e019563b7909e49431"
EXPECTED_REPORT_SHA256 = "1ed299127f6f3d77e48fb1adbe6ab7930d3ba90c4998e205e8331556b65b90a7"
EXPECTED_PRIOR_LEDGER_SHA256 = "cede2c276953f66a0daec2e011cd1c6a06c320965c6b7e69bbc5d017043d6644"
SHA256_RE = re.compile(r"[0-9a-f]{64}\Z")
REPORT_REFERENCE_RE = re.compile(r'^\[(\d+)\]:\s+(https://\S+)\s+"([^"]+)"\s*$')
GATE_IDS = (
    "access_and_license",
    "official_release_identity",
    "selected_artifact_digest_pinned",
    "native_15_minute_cadence",
    "target_semantics_and_unit",
    "timezone_and_dst_semantics",
    "completeness_and_missingness",
    "whole_home_scope_and_selection",
    "pre_score_protocol_frozen",
)
EXPECTED_CITATION_IDS = [str(number) for number in range(1, 11)]

EXPECTED_DATASETS: dict[str, dict[str, Any]] = {
    "ecd_uy_thc_v1": {
        "display_name": "ECD-UY Total Household Consumption (THC), Figshare v1",
        "assessment": "conditional_unresolved_gates",
        "source_refs": ["1", "2", "3", "4"],
        "report_lines": [9, 21],
        "statuses": ["pass", "pass", "unresolved", "pass", "unresolved", "pass", "unresolved", "unresolved", "unresolved"],
        "protocol_line": 21,
    },
    "heapo_v1": {
        "display_name": "Heat Pump Electricity Consumption Dataset (HEAPO), v1",
        "assessment": "conditional_unresolved_gates",
        "source_refs": ["5", "6"],
        "report_lines": [23, 33],
        "statuses": ["pass", "pass", "unresolved", "pass", "unresolved", "pass", "unresolved", "unresolved", "unresolved"],
        "protocol_line": 33,
    },
    "opsd_household_data_2020_04_15": {
        "display_name": "Open Power System Data household_data, 2020-04-15",
        "assessment": "blocked_by_known_mismatch",
        "source_refs": ["7", "8", "9", "10"],
        "report_lines": [35, 43],
        "statuses": ["pass", "pass", "unresolved", "fail", "fail", "pass", "fail", "unresolved", "unresolved"],
        "protocol_line": 43,
    },
}

EXPECTED_ARTIFACTS = [
    {
        "dataset_id": "ecd_uy_thc_v1",
        "release_identity": "Figshare article 14650521, version 1; DOI 10.6084/m9.figshare.14650521.v1",
        "selected_artifact": "THC-preprocessed-files.tar.gz",
        "size_bytes": 297088482,
        "official_digest": {"algorithm": "MD5", "value": "c2388d21d91c1cf268d3e87d289d6f92"},
        "local_rehash": None,
        "selected_file_license": "CC0",
        "collection_listing_license": "CC BY 4.0",
        "license_note": "Record the selected file's CC0 metadata and preserve article/author attribution; do not conflate it with the collection-level CC BY 4.0 listing.",
    },
    {
        "dataset_id": "heapo_v1",
        "release_identity": "Zenodo record 15056919, version 1; DOI 10.5281/zenodo.15056919",
        "selected_artifact": "heapo_data.zip",
        "size_bytes": 458317017,
        "official_digest": {"algorithm": "MD5", "value": "2b92b0d52487e1a733c35ee59860450d"},
        "local_rehash": None,
        "selected_file_license": "CC BY 4.0",
        "collection_listing_license": "CC BY 4.0",
        "license_note": "The official release identifies CC BY 4.0; local artifact rehash has not been performed.",
    },
    {
        "dataset_id": "opsd_household_data_2020_04_15",
        "release_identity": "Open Power System Data household_data release 2020-04-15",
        "selected_artifact": "Published 15-minute household_data output; exact file identity not pinned in reviewed metadata",
        "size_bytes": None,
        "official_digest": None,
        "local_rehash": None,
        "selected_file_license": "CC BY 4.0",
        "collection_listing_license": "CC BY 4.0",
        "license_note": "The reviewed release is public, but no official checksum for the selected 15-minute output was identified.",
    },
]

EXPECTED_SOURCE_FACTS = {
    "ecd_uy_thc_v1": {
        "unit_scope": "Aggregated household/customer consumption, not appliance-level; collection methods and coverage are heterogeneous.",
        "timestamp_semantics": "Epoch seconds; author code interprets them as seconds and uses America/Montevideo. Start-versus-end interval labeling remains unresolved.",
        "target_semantics": "Active energy in kWh; W = kWh × 4,000 is physically valid only after the 15-minute interval meaning and target semantics are confirmed.",
        "missingness": "The paper reports a daily completeness rule of at least 95%; the no-imputation valid-window and household-selection protocol is not frozen.",
    },
    "heapo_v1": {
        "unit_scope": "The record reports 1,408 heat-pump households; the paper reports 1,407 households with 15-minute smart-meter profiles. Two-meter homes sum HeatPump and Other, but grid import excludes self-consumed PV.",
        "timestamp_semantics": "UTC timestamps; interval start/end labeling is not explicit in reviewed evidence.",
        "target_semantics": "15-minute interval energy in kWh; W = kWh × 4,000 is documented, but exact whole-home versus grid-import target and PV eligibility are unresolved.",
        "missingness": "Missing or invalid periods can span full days or continuous periods; no no-imputation valid-window rule is frozen.",
    },
    "opsd_household_data_2020_04_15": {
        "unit_scope": "The release mixes households, businesses, and public buildings; grid_import and consumption differ for PV homes.",
        "timestamp_semantics": "utc_timestamp is the interval-start instant in UTC; the published CE(S)T calendar is derived from Europe/Berlin.",
        "target_semantics": "Published values are kWh and the selected 15-minute output is resampled from one-minute data; target compatibility is not established.",
        "missingness": "Official processing fills gaps, including linear or prior-day fill; this conflicts with the no-imputation contract.",
    },
}

EXPECTED_GATE_DETAILS = {
    "ecd_uy_thc_v1": {
        "access_and_license": (["2", "4"], [13], "The selected Figshare file is labeled CC0; record the file-level license and retain attribution despite the collection-level CC BY 4.0 listing."),
        "official_release_identity": (["2"], [13], "The selected THC archive is identified in versioned Figshare article 14650521 v1."),
        "selected_artifact_digest_pinned": (["2"], [13, 21], "Official size and MD5 are recorded, but no local rehash of the selected archive has been performed."),
        "native_15_minute_cadence": (["1"], [11, 15], "The reviewed THC subset is described as 15-minute sampled; the source is not being resampled here."),
        "target_semantics_and_unit": (["1", "2"], [13, 15], "The field is active energy in kWh, and interval start/end semantics are not established; do not apply ×4,000 for scoring until both are resolved."),
        "timezone_and_dst_semantics": (["1", "3"], [17], "Epoch seconds and the authors' America/Montevideo parser resolve the instant basis; deterministic conversion to Europe/Berlin is possible. Interval labeling remains a separate unresolved target issue."),
        "completeness_and_missingness": (["1"], [19, 21], "Published daily coverage statistics do not define the benchmark's no-imputation windows or deterministic household inclusion rule."),
        "whole_home_scope_and_selection": (["1", "2"], [11, 13], "The profile is aggregate consumption, but eligible unit identity and a deterministic household selection protocol are not frozen."),
        "pre_score_protocol_frozen": ([], [21], "No source-specific target, interval-label, window, missingness, and household-selection protocol is frozen and hash-pinned."),
    },
    "heapo_v1": {
        "access_and_license": (["5"], [25], "The official Zenodo v1 record identifies open access and CC BY 4.0."),
        "official_release_identity": (["5"], [25], "Zenodo record 15056919 identifies the v1 release and selected archive."),
        "selected_artifact_digest_pinned": (["5"], [25, 33], "The official archive size and MD5 are recorded, but local rehash has not been performed."),
        "native_15_minute_cadence": (["5", "6"], [27], "The smart-meter profiles are natively 15-minute interval-energy observations."),
        "target_semantics_and_unit": (["6"], [27, 29, 30], "The documented conversion is valid for interval energy, but grid-import/PV coverage and the exact whole-home target are not resolved."),
        "timezone_and_dst_semantics": (["6"], [27, 31], "UTC timestamps provide a deterministic basis for Europe/Berlin calendar features; DST gaps/folds must remain those implied by the actual instants."),
        "completeness_and_missingness": (["6"], [31, 33], "The paper documents full-day and continuous missing periods, but the valid-window and no-imputation rules are not frozen."),
        "whole_home_scope_and_selection": (["6"], [29, 33], "Two-meter summation and PV self-consumption mean household eligibility and target selection must be defined before scoring."),
        "pre_score_protocol_frozen": ([], [33], "No source-specific meter, PV, target, selection, window, and transformation protocol is frozen and hash-pinned."),
    },
    "opsd_household_data_2020_04_15": {
        "access_and_license": (["7"], [37], "The versioned public 2020-04-15 release is identified as CC BY 4.0."),
        "official_release_identity": (["7", "8", "9"], [37, 41], "The official dated release and its README, metadata, and processing materials are identified."),
        "selected_artifact_digest_pinned": (["7", "8"], [39], "No official checksum for the selected published 15-minute output was found; no local rehash exists."),
        "native_15_minute_cadence": (["7", "9", "10"], [37, 38], "The official 15-minute output is generated from one-minute measurements with resample('15min').last(), so it is not native 15-minute cadence."),
        "target_semantics_and_unit": (["7", "10"], [39], "Published energy values and their cumulative/processing semantics do not establish the required native interval-average active power target in W."),
        "timezone_and_dst_semantics": (["8", "9", "10"], [41], "The UTC interval-start timestamp and Europe/Berlin-derived CE(S)T field make the time basis explicit."),
        "completeness_and_missingness": (["7", "8", "10"], [39], "The official processing fills gaps, conflicting with the frozen prohibition on gap filling or interpolation."),
        "whole_home_scope_and_selection": (["8", "9", "10"], [41], "Mixed building types and the grid-import/consumption distinction prevent a frozen eligible whole-home selection rule."),
        "pre_score_protocol_frozen": ([], [43], "The current contract cannot be satisfied without changing cadence and gap-fill rules; no pre-score protocol is frozen."),
    },
}

TOP_KEYS = {
    "schema", "candidate_version", "parent_candidate_archive_sha256", "prior_ledger_path",
    "prior_ledger_sha256", "audit_report_path", "audit_report_sha256",
    "cumulative_screened_source_count", "new_source_count", "scoring_policy",
    "gate_definitions", "artifacts", "datasets", "decision",
}
DATASET_KEYS = {
    "dataset_id", "display_name", "assessment", "score_permission", "source_refs",
    "report_lines", "protocol", "source_facts", "gates",
}
GATE_KEYS = {"gate_id", "status", "evidence_refs", "report_lines", "rationale"}
PROTOCOL_KEYS = {"frozen", "protocol_id", "sha256"}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _regular_file(path: Path) -> bool:
    return path.is_file() and not path.is_symlink()


def _json_equal(left: Any, right: Any) -> bool:
    return json.dumps(left, sort_keys=True, separators=(",", ":"), ensure_ascii=False) == json.dumps(
        right, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )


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


def _report_citations(report_text: str, errors: list[str]) -> dict[str, dict[str, str]]:
    citations: dict[str, dict[str, str]] = {}
    for line_number, line in enumerate(report_text.splitlines(), start=1):
        match = REPORT_REFERENCE_RE.fullmatch(line)
        if not match:
            continue
        citation_id, url, title = match.groups()
        if citation_id in citations:
            errors.append(f"{REPORT_REL}:{line_number}: duplicate citation id {citation_id}")
        citations[citation_id] = {"url": url, "title": title}
    if list(citations) != EXPECTED_CITATION_IDS:
        errors.append(f"{REPORT_REL}: expected citation references 1 through 10 exactly once and in order")
    return citations


def _read_json(path: Path, relative: str, errors: list[str]) -> Any | None:
    try:
        return strict_json_loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        errors.append(f"{relative}: strict JSON parse failed: {exc}")
        return None


def validate(root: Path = ROOT) -> list[str]:
    """Return report, prior-ledger, schema, evidence, and fail-closed errors."""
    root = Path(root).absolute()
    errors: list[str] = []
    report_path = root / REPORT_REL
    prior_path = root / PRIOR_LEDGER_REL
    ledger_path = root / LEDGER_REL
    for relative, path in ((REPORT_REL, report_path), (PRIOR_LEDGER_REL, prior_path), (LEDGER_REL, ledger_path)):
        if not _regular_file(path):
            errors.append(f"{relative}: missing, non-regular, or symlinked file")
    if errors:
        return errors

    try:
        report_bytes = report_path.read_bytes()
        report_text = report_bytes.decode("utf-8")
    except (OSError, UnicodeError) as exc:
        return [f"{REPORT_REL}: cannot read UTF-8 report: {exc}"]
    if hashlib.sha256(report_bytes).hexdigest() != EXPECTED_REPORT_SHA256:
        errors.append(f"{REPORT_REL}: bytes differ from the reviewed SHA-256 pin")
    citations = _report_citations(report_text, errors)

    if _sha256(prior_path) != EXPECTED_PRIOR_LEDGER_SHA256:
        errors.append(f"{PRIOR_LEDGER_REL}: bytes differ from the exact .15 ledger pin")
    prior = _read_json(prior_path, PRIOR_LEDGER_REL, errors)
    if isinstance(prior, dict):
        if prior.get("screened_dataset_count") != 10:
            errors.append(f"{PRIOR_LEDGER_REL}: expected the ten-source .15 ledger")
        prior_decision = prior.get("decision")
        if not isinstance(prior_decision, dict) or prior_decision.get("eligible_dataset_count") != 0 or prior_decision.get("scoring_allowed") is not False or prior_decision.get("scored_dataset_count") != 0:
            errors.append(f"{PRIOR_LEDGER_REL}: prior decision must remain zero eligible and zero scored")

    ledger = _read_json(ledger_path, LEDGER_REL, errors)
    if not _exact_keys(ledger, TOP_KEYS, "$", errors):
        return errors

    expected_top = {
        "schema": "gridwise-independent-dataset-external-review-gates/v1",
        "candidate_version": EXPECTED_CANDIDATE_VERSION,
        "parent_candidate_archive_sha256": EXPECTED_PARENT_ARCHIVE_SHA256,
        "prior_ledger_path": PRIOR_LEDGER_REL,
        "prior_ledger_sha256": EXPECTED_PRIOR_LEDGER_SHA256,
        "audit_report_path": REPORT_REL,
        "audit_report_sha256": EXPECTED_REPORT_SHA256,
        "cumulative_screened_source_count": 13,
        "new_source_count": 3,
        "scoring_policy": {
            "all_required_gates_must_pass": True,
            "source_specific_protocol_must_be_frozen_and_hash_pinned": True,
            "selected_artifact_must_have_official_digest_and_local_rehash": True,
            "scoring_before_all_pre_score_gates_pass": False,
            "raw_external_data_bundled": False,
        },
        "gate_definitions": [
            {"gate_id": "access_and_license", "meaning": "Public access and selected-artifact license are sufficiently clear for the current open candidate scope."},
            {"gate_id": "official_release_identity", "meaning": "An authoritative, versioned or stable release identity is documented."},
            {"gate_id": "selected_artifact_digest_pinned", "meaning": "The selected artifact's official digest and a local rehash are both recorded."},
            {"gate_id": "native_15_minute_cadence", "meaning": "The chosen series is natively sampled at 15 minutes; resampling cannot pass this gate."},
            {"gate_id": "target_semantics_and_unit", "meaning": "The chosen target is interval-average active power in W under a documented direct conversion."},
            {"gate_id": "timezone_and_dst_semantics", "meaning": "Timestamp basis and deterministic Europe/Berlin calendar construction are resolved."},
            {"gate_id": "completeness_and_missingness", "meaning": "Missingness and valid-window rules are compatible with the frozen features and no-imputation contract."},
            {"gate_id": "whole_home_scope_and_selection", "meaning": "Eligible whole-home measurement scope and deterministic unit selection are defined."},
            {"gate_id": "pre_score_protocol_frozen", "meaning": "A source-specific target, selection, window, missingness, and transformation protocol is frozen and hash-pinned before scoring."},
        ],
        "decision": {
            "scoring_allowed": False,
            "eligible_dataset_count": 0,
            "scored_dataset_count": 0,
            "no_raw_data_bundled": True,
            "reason": "The three added reviews contain unresolved gates or known contract mismatches; together with the prior ten-source ledger, zero independent sources are eligible and none was scored.",
        },
    }
    for field, expected in expected_top.items():
        if not _json_equal(ledger.get(field), expected):
            errors.append(f"{LEDGER_REL}: {field} differs from the reviewed fail-closed contract")

    artifacts = ledger.get("artifacts")
    if not _json_equal(artifacts, EXPECTED_ARTIFACTS):
        errors.append(f"{LEDGER_REL}: artifact identity, official digest, license, or local-rehash status differs from the reviewed assessment")

    datasets = ledger.get("datasets")
    if not isinstance(datasets, list):
        errors.append(f"{LEDGER_REL}: datasets must be a list")
        datasets = []
    observed_ids: list[str] = []
    computed_eligible = 0
    report_lines = report_text.splitlines()
    for index, dataset in enumerate(datasets):
        location = f"$.datasets[{index}]"
        if not _exact_keys(dataset, DATASET_KEYS, location, errors):
            continue
        dataset_id = dataset.get("dataset_id")
        if not isinstance(dataset_id, str) or dataset_id not in EXPECTED_DATASETS:
            errors.append(f"{LEDGER_REL}: {location}.dataset_id is not one of the three reviewed sources")
            continue
        observed_ids.append(dataset_id)
        expected = EXPECTED_DATASETS[dataset_id]
        for field in ("display_name", "assessment", "source_refs", "report_lines"):
            if not _json_equal(dataset.get(field), expected[field]):
                errors.append(f"{LEDGER_REL}: {location}.{field} differs from the reviewed assessment")
        if dataset.get("score_permission") is not False:
            errors.append(f"{LEDGER_REL}: {location}.score_permission must remain false")
        if not _json_equal(dataset.get("source_facts"), EXPECTED_SOURCE_FACTS[dataset_id]):
            errors.append(f"{LEDGER_REL}: {location}.source_facts differ from the reviewed report")

        protocol = dataset.get("protocol")
        protocol_ready = False
        if _exact_keys(protocol, PROTOCOL_KEYS, f"{location}.protocol", errors):
            frozen = protocol.get("frozen")
            protocol_id = protocol.get("protocol_id")
            protocol_hash = protocol.get("sha256")
            if frozen is not False or protocol_id is not None or protocol_hash is not None:
                errors.append(f"{LEDGER_REL}: {location}.protocol must remain explicitly unfrozen with null id and hash")
            protocol_ready = (
                frozen is True
                and isinstance(protocol_id, str)
                and bool(protocol_id.strip())
                and isinstance(protocol_hash, str)
                and bool(SHA256_RE.fullmatch(protocol_hash))
            )

        gates = dataset.get("gates")
        if not isinstance(gates, list) or len(gates) != len(GATE_IDS):
            errors.append(f"{LEDGER_REL}: {location}.gates must contain all nine required gates exactly once")
            gates = gates if isinstance(gates, list) else []
        observed_gate_ids: list[str] = []
        status_by_id: dict[str, str] = {}
        for gate_index, gate in enumerate(gates):
            gate_location = f"{location}.gates[{gate_index}]"
            if not _exact_keys(gate, GATE_KEYS, gate_location, errors):
                continue
            gate_id = gate.get("gate_id")
            if not isinstance(gate_id, str) or gate_id not in GATE_IDS:
                errors.append(f"{LEDGER_REL}: {gate_location}.gate_id is unknown")
                continue
            observed_gate_ids.append(gate_id)
            state = gate.get("status")
            if not isinstance(state, str) or state not in {"pass", "fail", "unresolved"}:
                errors.append(f"{LEDGER_REL}: {gate_location}.status must be pass, fail, or unresolved")
            elif isinstance(state, str):
                status_by_id[gate_id] = state
            if not isinstance(gate.get("rationale"), str) or not gate["rationale"].strip():
                errors.append(f"{LEDGER_REL}: {gate_location}.rationale must be non-empty")
            expected_refs, expected_lines, expected_rationale = EXPECTED_GATE_DETAILS[dataset_id][gate_id]
            if (
                not _json_equal(gate.get("evidence_refs"), expected_refs)
                or not _json_equal(gate.get("report_lines"), expected_lines)
                or gate.get("rationale") != expected_rationale
            ):
                errors.append(f"{LEDGER_REL}: {gate_location} differs from the pinned evidence mapping and rationale")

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
                errors.append(f"{LEDGER_REL}: {gate_location} contains a dangling or cross-source evidence reference")

            gate_lines = gate.get("report_lines")
            if (
                not isinstance(gate_lines, list)
                or not gate_lines
                or any(isinstance(line, bool) or not isinstance(line, int) or line < 1 or line > len(report_lines) for line in gate_lines)
            ):
                errors.append(f"{LEDGER_REL}: {gate_location}.report_lines must point to existing report lines")
            elif gate_id == "pre_score_protocol_frozen":
                if expected["protocol_line"] not in gate_lines or gate_refs:
                    errors.append(f"{LEDGER_REL}: {gate_location} must point to the report's no-scoring requirement without claiming protocol evidence")
            else:
                cited_on_lines = set(re.findall(r"\[(\d+)\]", "\n".join(report_lines[line - 1] for line in gate_lines)))
                if not set(gate_refs).issubset(cited_on_lines):
                    errors.append(f"{LEDGER_REL}: {gate_location} evidence refs do not occur on its cited report lines")

        if observed_gate_ids != list(GATE_IDS):
            errors.append(f"{LEDGER_REL}: {location}.gates must list each required gate once in canonical order")
        for gate_id, expected_status in zip(GATE_IDS, expected["statuses"], strict=True):
            if status_by_id.get(gate_id) != expected_status:
                errors.append(f"{LEDGER_REL}: {location}.{gate_id} differs from the reviewed status; unresolved or failed evidence cannot be marked passed")

        all_pass = len(status_by_id) == len(GATE_IDS) and all(status_by_id.get(gate_id) == "pass" for gate_id in GATE_IDS)
        artifact = next((item for item in artifacts if isinstance(item, dict) and item.get("dataset_id") == dataset_id), None) if isinstance(artifacts, list) else None
        artifact_ready = (
            isinstance(artifact, dict)
            and isinstance(artifact.get("official_digest"), dict)
            and isinstance(artifact.get("local_rehash"), dict)
            and set(artifact["official_digest"]) == {"algorithm", "value"}
            and set(artifact["local_rehash"]) == {"algorithm", "value"}
        )
        dataset_allowed = bool(all_pass and protocol_ready and artifact_ready)
        computed_eligible += int(dataset_allowed)
        if dataset.get("score_permission") is not dataset_allowed:
            errors.append(f"{LEDGER_REL}: {location}.score_permission disagrees with recomputed fail-closed eligibility")
        derived_assessment = "blocked_by_known_mismatch" if "fail" in status_by_id.values() else "conditional_unresolved_gates"
        if dataset.get("assessment") != derived_assessment:
            errors.append(f"{LEDGER_REL}: {location}.assessment disagrees with its gate states")

    if observed_ids != list(EXPECTED_DATASETS):
        errors.append(f"{LEDGER_REL}: datasets must contain the three reviewed sources exactly once in canonical order")
    if len(observed_ids) != len(set(observed_ids)):
        errors.append(f"{LEDGER_REL}: duplicate dataset_id entries are not allowed")
    if computed_eligible != 0:
        errors.append(f"{LEDGER_REL}: recomputed eligible count must remain zero")
    decision = ledger.get("decision")
    if not _json_equal(decision, expected_top["decision"]):
        errors.append(f"{LEDGER_REL}: global decision differs from the reviewed no-scoring decision")
    return errors


def main(root: Path = ROOT) -> dict[str, Any]:
    errors = validate(root)
    result = {
        "status": "failed" if errors else "passed",
        "new_source_count": len(EXPECTED_DATASETS),
        "cumulative_screened_source_count": 13,
        "eligible_dataset_count": 0,
        "scoring_allowed": False,
        "errors": errors,
    }
    print(json.dumps(result, indent=2))
    if errors:
        raise SystemExit(1)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT, help="candidate package root")
    main(parser.parse_args().root)
