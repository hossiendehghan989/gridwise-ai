#!/usr/bin/env python3
"""Build manifest and checksums only after the local release preflight passes."""
from __future__ import annotations

import json
import sys

# CLI imports must not create __pycache__ in a clean package copy.
sys.dont_write_bytecode = True
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.local_artifact_policy import (
    open_private_output,
    package_snapshot_errors,
    snapshot_package_tree,
)
from scripts.validate_package import (
    META,
    _bootstrap_source_hash_errors,
    _candidate_metadata_errors,
    _evidence_scope_errors,
    _manifest_errors,
    _package_tree_fingerprint,
    _source_hash_errors,
    _verification_record_errors,
    external_candidate_review_gate_errors,
    independent_dataset_gate_errors,
    manifest_build_errors,
    package_inventory,
    runtime_policy_errors,
    sha256,
    shareable_content_errors,
    strict_json_loads,
    verify_checksum_file,
    write_checksum_file,
)


def preflight_errors(root: Path = ROOT) -> list[str]:
    """Return all path/content errors that must block manifest generation."""
    existing, symlinks, hardlinks = package_inventory(root)
    errors = manifest_build_errors(existing, symlinks, hardlinks)
    nonregular = sorted(rel for rel in existing if not (root / rel).is_symlink() and not (root / rel).is_file())
    if nonregular:
        errors.append(f"Nonregular filesystem entries are not allowed: {nonregular}")
    errors.extend(shareable_content_errors(root, existing, symlinks))
    errors.extend(independent_dataset_gate_errors(root))
    errors.extend(external_candidate_review_gate_errors(root))
    errors.extend(_candidate_metadata_errors(root))
    errors.extend(_verification_record_errors(root))
    errors.extend(_evidence_scope_errors(root))
    errors.extend(runtime_policy_errors(root))
    source_hash_errors: list[str] = []
    _source_hash_errors(root, source_hash_errors)
    _bootstrap_source_hash_errors(root, source_hash_errors)
    errors.extend(source_hash_errors)
    return errors


def main(root: Path = ROOT) -> None:
    root = Path(root).absolute()
    with snapshot_package_tree(root) as (snapshot_root, source_issues):
        errors = preflight_errors(snapshot_root)
        errors.extend(package_snapshot_errors(source_issues))
        if errors:
            raise SystemExit("Package manifest preflight failed:\n- " + "\n- ".join(errors))

        protocol = strict_json_loads(
            (snapshot_root / "protocols/wpuq_2019_household_heldout.json").read_text(encoding="utf-8")
        )
        candidate = protocol.get("local_candidate", {})
        version = candidate.get("version") if isinstance(candidate, dict) else None
        status = protocol.get("status")
        if not isinstance(version, str) or not isinstance(status, str):
            raise SystemExit("Primary protocol must declare local_candidate.version and status strings")

        existing, _, _ = package_inventory(snapshot_root)
        content_fingerprint = _package_tree_fingerprint(snapshot_root, exclude=META)
        files = []
        for rel in sorted(existing - META):
            path = snapshot_root / rel
            files.append({"path": rel, "bytes": path.stat().st_size, "sha256": sha256(path)})

        manifest = {
            "manifest_version": 2,
            "package": "GridWise Benchmark Reproducibility Package",
            "version": version,
            "created_utc": datetime.now(UTC).isoformat(),
            "status": status,
            "runnable_scope": [
                "WPuQ 2019 five-fold household-held-out benchmark",
                "four paired household-bootstrap contrasts from local benchmark outputs",
                "optional paired hour-encoding sensitivity with aggregate-only outputs",
                "fail-closed pre-score screening audit for thirteen cumulative independent dataset sources; no scoring",
            ],
            "explicitly_not_bundled": [
                "raw WPuQ, IDEAL, UCI, or StoreNet observations",
                "raw data from the thirteen screened independent sources",
                "new independent-dataset models, predictions, metrics, or bootstrap artifacts",
                "per-household benchmark metrics or prediction rows",
                "held-out household rosters or timestamp-level manifests",
                "frozen IDEAL model checkpoints",
            ],
            "files_count": len(files),
            "files": files,
            "metadata_files_excluded_from_this_manifest": sorted(META),
            "checksum_file": "SHA256SUMS (covers every regular package file except itself)",
        }
    manifest_path = root / "package-manifest.json"
    with open_private_output(manifest_path, label="package manifest metadata") as stream:
        stream.write(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    count = write_checksum_file(root)
    with snapshot_package_tree(root) as (final_root, final_issues):
        final_errors = preflight_errors(final_root)
        final_errors.extend(package_snapshot_errors(final_issues))
        final_existing, _, _ = package_inventory(final_root)
        _manifest_errors(final_root, final_existing, final_errors)
        verify_checksum_file(final_errors, final_root, final_existing - {"SHA256SUMS"})
        if _package_tree_fingerprint(final_root, exclude=META) != content_fingerprint:
            final_errors.append("Package content changed while the manifest was being built")
        if final_errors:
            raise SystemExit("Package manifest postflight failed:\n- " + "\n- ".join(final_errors))
    print(f"Wrote {manifest_path.name} ({len(files)} content files) and SHA256SUMS ({count} files)")


if __name__ == "__main__":
    main()
