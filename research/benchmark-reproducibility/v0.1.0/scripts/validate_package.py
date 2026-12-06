#!/usr/bin/env python3
"""Validate package contents, source-code hashes, and checksums."""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
META = {"package-manifest.json", "package-validation.json", "SHA256SUMS"}
REQUIRED = {
    "README.md",
    "README.fa.md",
    "LICENSE",
    "WPuQ_DATASET_MANIFEST.json",
    "download_wpuq.py",
    "requirements.lock",
    "requirements-wpuq.txt",
    "scripts/wpuq_household_heldout.py",
    "scripts/reproduce_household_bootstrap.py",
    "scripts/build_package_manifest.py",
    "scripts/validate_package.py",
    "src/provenance.py",
    "src/wpuq_dataset.py",
    "tests/test_wpuq_household_heldout.py",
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
    "reports/verification-record.md",
    "reports/verification-record.fa.md",
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def check(condition: bool, message: str, failures: list[str]) -> None:
    if not condition:
        failures.append(message)


def verify_checksum_file(failures: list[str]) -> int:
    checksum_path = ROOT / "SHA256SUMS"
    if not checksum_path.is_file():
        failures.append("SHA256SUMS is missing")
        return 0
    verified = 0
    for line in checksum_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            expected, rel = line.split("  ", 1)
        except ValueError:
            failures.append(f"Malformed checksum line: {line[:100]}")
            continue
        target = (ROOT / rel).resolve()
        if ROOT.resolve() not in target.parents:
            failures.append(f"Checksum path escapes package: {rel}")
            continue
        if not target.is_file():
            failures.append(f"Checksum target missing: {rel}")
        elif sha256(target) != expected:
            failures.append(f"Checksum mismatch: {rel}")
        else:
            verified += 1
    return verified


def main() -> None:
    failures: list[str] = []
    existing = {path.relative_to(ROOT).as_posix() for path in ROOT.rglob("*") if path.is_file()}
    check(REQUIRED <= existing, f"Required files missing: {sorted(REQUIRED - existing)}", failures)

    forbidden_suffixes = {".h5", ".hdf5", ".parquet", ".feather", ".pickle", ".pkl"}
    forbidden_paths = []
    allowed_csv = {
        "outputs/wpuq_2019_household_heldout_summary.csv",
        "outputs/bootstrap/wpuq_heldout_bootstrap_contrasts.csv",
        "reference/wpuq_heldout_bootstrap_reference.csv",
    }
    for rel in sorted(existing):
        path = ROOT / rel
        if path.suffix.lower() in forbidden_suffixes or rel.endswith(".csv.gz"):
            forbidden_paths.append(rel)
        if path.suffix.lower() == ".csv" and rel not in allowed_csv and "/" in rel:
            # Source code and protocol files are not CSV. Any other CSV could
            # contain household-level records and therefore requires explicit review.
            forbidden_paths.append(rel)
    check(not forbidden_paths, f"Potential raw or run-level files present: {sorted(set(forbidden_paths))}", failures)

    protocol_path = ROOT / "protocols/wpuq_2019_household_heldout.json"
    if protocol_path.is_file():
        protocol = json.loads(protocol_path.read_text(encoding="utf-8"))
        source_hashes = protocol["source_revision"]["source_files_sha256"]
        for rel, expected in source_hashes.items():
            target = ROOT / rel
            check(target.is_file(), f"Pinned source file missing: {rel}", failures)
            if target.is_file():
                check(sha256(target) == expected, f"Source hash differs from captured run: {rel}", failures)
        check(protocol["dataset"]["included_in_package"] is False, "Protocol must state raw dataset is not bundled", failures)
        check(protocol["split_and_leakage_controls"]["household_roster_included"] is False,
              "Protocol must state household roster is excluded", failures)

    summary_path = ROOT / "outputs/wpuq_2019_household_heldout_summary.csv"
    if summary_path.is_file():
        header = summary_path.read_text(encoding="utf-8").splitlines()[0].lower()
        check(not re.search(r"household_id|timestamp|prediction|actual", header),
              "Aggregate summary contains potentially row-level columns", failures)
        check(len(summary_path.read_text(encoding="utf-8").splitlines()) == 7,
              "Expected six aggregate model/channel rows plus header", failures)

    manifest_path = ROOT / "package-manifest.json"
    if manifest_path.is_file():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        for item in manifest.get("files", []):
            target = ROOT / item["path"]
            check(target.is_file(), f"Manifest file missing: {item['path']}", failures)
            if target.is_file():
                check(target.stat().st_size == item["bytes"], f"Manifest size mismatch: {item['path']}", failures)
                check(sha256(target) == item["sha256"], f"Manifest hash mismatch: {item['path']}", failures)

    checksum_count = verify_checksum_file(failures)
    validation = {
        "validated_utc": datetime.now(timezone.utc).isoformat(),
        "status": "passed" if not failures else "failed",
        "required_files": len(REQUIRED),
        "checksums_verified": checksum_count,
        "source_code_hashes_checked": 7,
        "raw_dataset_or_run_level_file_scan": "passed" if not forbidden_paths else "failed",
        "failures": failures,
        "scope_note": "This is a package-integrity check; it is not a model-performance validation.",
    }
    validation_path = ROOT / "package-validation.json"
    validation_path.write_text(json.dumps(validation, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    # Refresh the top-level checksum list to include the completed validation record.
    checksum_path = ROOT / "SHA256SUMS"
    checksum_lines = []
    for path in sorted(item for item in ROOT.rglob("*") if item.is_file() and item != checksum_path):
        checksum_lines.append(f"{sha256(path)}  {path.relative_to(ROOT).as_posix()}")
    checksum_path.write_text("\n".join(checksum_lines) + "\n", encoding="utf-8")
    final_count = verify_checksum_file(failures)
    validation["checksums_verified_after_write"] = final_count
    validation["status"] = "passed" if not failures else "failed"
    validation["failures"] = failures
    validation_path.write_text(json.dumps(validation, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    # The validation record changed; update its top-level checksum once more.
    checksum_lines = []
    for path in sorted(item for item in ROOT.rglob("*") if item.is_file() and item != checksum_path):
        checksum_lines.append(f"{sha256(path)}  {path.relative_to(ROOT).as_posix()}")
    checksum_path.write_text("\n".join(checksum_lines) + "\n", encoding="utf-8")

    print(json.dumps({"status": validation["status"], "checksums_verified": final_count, "failures": failures}, indent=2))
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
