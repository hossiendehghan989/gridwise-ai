"""Helpers for recording exact code and Git working-tree provenance."""
from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any

UCI_SOURCE_FILES = (
    "DATASET_MANIFEST.json",
    "download_data.py",
    "requirements.lock",
    "scripts/export_static_benchmark.py",
    "scripts/reproduce_uci.py",
    "src/energy_optimizer.py",
    "src/provenance.py",
)
WPUQ_MULTI_SOURCE_FILES = (
    "WPuQ_DATASET_MANIFEST.json",
    "download_wpuq.py",
    "requirements-wpuq.txt",
    "requirements.lock",
    "scripts/reproduce_wpuq.py",
    "scripts/wpuq_multihousehold.py",
    "src/provenance.py",
    "src/wpuq_dataset.py",
)
WPUQ_HELDOUT_SOURCE_FILES = (
    "WPuQ_DATASET_MANIFEST.json",
    "download_wpuq.py",
    "requirements-wpuq.txt",
    "requirements.lock",
    "scripts/wpuq_household_heldout.py",
    "src/provenance.py",
    "src/wpuq_dataset.py",
)
def sha256_file(path: str | Path) -> str:
    """Return a streaming SHA-256 digest for one file."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
def git_provenance(project_root: str | Path) -> dict[str, Any]:
    """Describe HEAD and whether the checkout had uncommitted paths at capture time.

    A dirty checkout is not presented as the commit itself: callers also record hashes
    of the exact source files used to create their outputs.
    """
    root = Path(project_root).resolve()
    try:
        commit = subprocess.run(
            ["git", "rev-parse", "--verify", "HEAD"],
            cwd=root,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
        tree = subprocess.run(
            ["git", "rev-parse", "--verify", "HEAD^{tree}"],
            cwd=root,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
        status = subprocess.run(
            ["git", "status", "--porcelain=v1", "--untracked-files=all"],
            cwd=root,
            check=True,
            capture_output=True,
            text=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        return {
            "git_available": False,
            "git_commit": None,
            "git_commit_tree": None,
            "working_tree_dirty": None,
            "working_tree_paths": [],
        }
    paths = sorted(line[3:] for line in status.splitlines() if line)
    return {
        "git_available": True,
        "git_commit": commit,
        "git_commit_tree": tree,
        "working_tree_dirty": bool(paths),
        "working_tree_paths": paths,
    }
def source_provenance(project_root: str | Path, source_files: tuple[str, ...]) -> dict[str, Any]:
    """Hash every declared input file and identify the exact Git/work-tree context."""
    root = Path(project_root).resolve()
    if len(source_files) != len(set(source_files)):
        raise ValueError("source_files must not contain duplicate paths")
    hashes: dict[str, str] = {}
    for relative_path in sorted(source_files):
        candidate = (root / relative_path).resolve()
        if root not in candidate.parents:
            raise ValueError(f"Source path escapes the project root: {relative_path}")
        if not candidate.is_file():
            raise FileNotFoundError(f"Required provenance source file is missing: {relative_path}")
        hashes[relative_path] = sha256_file(candidate)
    canonical_hashes = json.dumps(hashes, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return {
        "source_revision": git_provenance(root),
        "source_files_sha256": hashes,
        "source_bundle_sha256": hashlib.sha256(canonical_hashes).hexdigest(),
    }
