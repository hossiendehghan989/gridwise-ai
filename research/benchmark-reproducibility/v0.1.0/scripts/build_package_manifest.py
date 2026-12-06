#!/usr/bin/env python3
"""Build the content manifest and SHA256SUMS for this review package."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
META = {"package-manifest.json", "package-validation.json", "SHA256SUMS"}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> None:
    files = []
    for path in sorted(item for item in ROOT.rglob("*") if item.is_file()):
        rel = path.relative_to(ROOT).as_posix()
        if rel in META:
            continue
        files.append({"path": rel, "bytes": path.stat().st_size, "sha256": sha256(path)})

    manifest = {
        "manifest_version": 1,
        "package": "GridWise Benchmark Reproducibility Package",
        "version": "0.1.0-review",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "status": "local review only; not approved, committed, uploaded, merged, or published",
        "runnable_scope": [
            "WPuQ 2019 five-fold household-held-out benchmark",
            "four paired household-bootstrap contrasts from the local benchmark outputs",
        ],
        "explicitly_not_bundled": [
            "raw WPuQ, IDEAL, UCI, or StoreNet observations",
            "per-household benchmark metrics or prediction rows",
            "held-out household rosters or timestamp-level manifests",
            "frozen IDEAL model checkpoints",
        ],
        "files_count": len(files),
        "files": files,
        "metadata_files_excluded_from_this_manifest": sorted(META),
        "checksum_file": "SHA256SUMS (covers all files except itself)",
    }
    manifest_path = ROOT / "package-manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    checksum_path = ROOT / "SHA256SUMS"
    checksum_lines = []
    for path in sorted(item for item in ROOT.rglob("*") if item.is_file() and item != checksum_path):
        checksum_lines.append(f"{sha256(path)}  {path.relative_to(ROOT).as_posix()}")
    checksum_path.write_text("\n".join(checksum_lines) + "\n", encoding="utf-8")
    print(f"Wrote {manifest_path.name} ({len(files)} content files) and {checksum_path.name} ({len(checksum_lines)} files)")


if __name__ == "__main__":
    main()
