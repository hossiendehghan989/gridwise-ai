#!/usr/bin/env python3
"""Validate the WPuQ HDF5 hierarchy against the bundled aggregate manifest."""
from __future__ import annotations

import argparse
import json
import re
import sys
from contextlib import ExitStack
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.local_artifact_policy import open_regular_input
from src.strict_json import strict_json_loads
from src.wpuq_io import (
    GuardedHdf5Input,
    open_guarded_hdf5_path,
    open_guarded_hdf5_stream,
    require_guarded_hdf5_input,
)

EXPECTED_CATEGORIES = ("NO_PV", "WITH_PV")
EXPECTED_CHANNELS = ("HOUSEHOLD", "HEATPUMP")
EXPECTED_AUXILIARY_GROUP = "MISC"


def _h5py_module():
    try:
        import h5py
    except ImportError as exc:  # pragma: no cover - depends on optional installation
        raise RuntimeError(
            "WPuQ structure validation requires h5py. Install it with "
            "`python -m pip install -r requirements-wpuq.txt`."
        ) from exc
    return h5py


def _expected_counts(manifest_path: Path) -> tuple[int, dict[str, int], int]:
    try:
        with open_regular_input(manifest_path, label="WPuQ dataset manifest") as stream:
            manifest = strict_json_loads(stream.read().decode("utf-8"))
        selected = manifest["selected_file"]
        households = selected["observed_household_count"]
        channels = {
            "HOUSEHOLD": selected["observed_household_channel_tables"],
            "HEATPUMP": selected["observed_heat_pump_channel_tables"],
        }
        misc_tables = selected["observed_misc_data_table_count"]
    except (OSError, UnicodeError, json.JSONDecodeError, KeyError, TypeError) as exc:
        raise ValueError(f"Dataset manifest has no valid HDF5 structure counts: {exc}") from exc
    counts = [households, *channels.values(), misc_tables]
    if any(isinstance(value, bool) or not isinstance(value, int) or value <= 0 for value in counts):
        raise ValueError("Dataset manifest structure counts must be positive integers")
    return households, channels, misc_tables


def _contains_channel_table(h5py: Any, household_group: Any, feed_name: str) -> bool:
    if feed_name not in household_group:
        return False
    feed = household_group[feed_name]
    if isinstance(feed, h5py.Dataset):
        return True
    return isinstance(feed, h5py.Group) and "table" in feed and isinstance(feed["table"], h5py.Dataset)


def _dataset_count(h5py: Any, node: Any, visited: set[int] | None = None) -> int:
    if isinstance(node, h5py.Dataset):
        return 1
    if isinstance(node, h5py.Group):
        if visited is None:
            visited = set()
        address = int(h5py.h5o.get_info(node.id).addr)
        if address in visited:
            return 0
        visited.add(address)
        return sum(_dataset_count(h5py, child, visited) for child in node.values())
    return 0


def open_wpuq_hdf5_handle(stream: Any, *, expected_sha256: str | None = None):
    """Create a guarded HDF5 wrapper over an already-guarded binary snapshot.

    The caller retains ownership of the stream. Do not pass a raw user path or
    a live mutable source inode; use ``snapshot_regular_input`` first.
    """
    return open_guarded_hdf5_stream(stream, expected_sha256=expected_sha256)


def validate_wpuq_hdf5_structure(
    input_path: str | Path | Any,
    manifest_path: str | Path = ROOT / "WPuQ_DATASET_MANIFEST.json",
) -> dict[str, Any]:
    """Fail on missing/unknown categories, homes, channels, or table containers.

    This is a structural integrity gate. Path inputs are securely snapshotted
    here; raw h5py.File handles are rejected because their originating path and
    mutability guarantees cannot be reconstructed. This gate does not expose
    household names and does not replace timestamp/field validation or file hashes.
    """
    expected_households, expected_channels, expected_misc_tables = _expected_counts(Path(manifest_path))
    h5py = _h5py_module()
    households_seen: set[str] = set()
    category_counts: dict[str, int] = {}
    channel_counts = {feed: 0 for feed in EXPECTED_CHANNELS}

    try:
        with ExitStack() as stack:
            if isinstance(input_path, (GuardedHdf5Input, h5py.File)):
                hdf = require_guarded_hdf5_input(input_path, h5py, label="WPuQ HDF5 file")
            else:
                hdf = stack.enter_context(
                    open_guarded_hdf5_path(
                        input_path,
                        label="WPuQ HDF5 file",
                        package_root=ROOT,
                    )
                )
            root_names = set(hdf.keys())
            missing_categories = sorted(set(EXPECTED_CATEGORIES) - root_names)
            unknown_categories = sorted(root_names - set(EXPECTED_CATEGORIES) - {EXPECTED_AUXILIARY_GROUP})
            if missing_categories or unknown_categories:
                raise ValueError(
                    "WPuQ HDF5 category mismatch: "
                    f"missing={missing_categories}, unknown={unknown_categories}"
                )
            auxiliary = hdf.get(EXPECTED_AUXILIARY_GROUP)
            if not isinstance(auxiliary, h5py.Group):
                raise TypeError("WPuQ auxiliary MISC group is missing or malformed")
            misc_table_count = _dataset_count(h5py, auxiliary)
            if misc_table_count != expected_misc_tables:
                raise ValueError(
                    "WPuQ MISC auxiliary table count differs from manifest: "
                    f"expected {expected_misc_tables}, found {misc_table_count}"
                )

            for category in EXPECTED_CATEGORIES:
                category_group = hdf[category]
                if not isinstance(category_group, h5py.Group):
                    raise TypeError(f"WPuQ category {category} is not an HDF5 group")
                category_counts[category] = 0
                if len(category_group) == 0:
                    raise ValueError(f"WPuQ category {category} contains no household groups")
                for household_name in category_group:
                    if not re.fullmatch(r"SFH\d+", household_name):
                        raise ValueError(
                            "WPuQ household key does not match the expected SFH-number pattern"
                        )
                    household_group = category_group[household_name]
                    if not isinstance(household_group, h5py.Group):
                        raise TypeError(f"Non-household entry found under WPuQ category {category}")
                    if household_name in households_seen:
                        raise ValueError("Duplicate household key across WPuQ categories")
                    households_seen.add(household_name)
                    category_counts[category] += 1

                    child_names = set(household_group.keys())
                    unknown_channels = sorted(child_names - set(EXPECTED_CHANNELS))
                    missing_channels = sorted(set(EXPECTED_CHANNELS) - child_names)
                    if unknown_channels or missing_channels:
                        raise ValueError(
                            f"WPuQ channel mismatch under category {category}: "
                            f"missing={missing_channels}, unknown={unknown_channels}"
                        )
                    for feed_name in EXPECTED_CHANNELS:
                        if not _contains_channel_table(h5py, household_group, feed_name):
                            raise ValueError(
                                f"WPuQ {feed_name} table is missing or malformed "
                                f"under category {category}"
                            )
                        channel_counts[feed_name] += 1
    except OSError as exc:
        raise ValueError(f"WPuQ HDF5 file could not be read: {exc}") from exc

    if len(households_seen) != expected_households:
        raise ValueError(
            f"WPuQ household count differs from manifest: expected {expected_households}, "
            f"found {len(households_seen)}"
        )
    for feed_name, expected_count in expected_channels.items():
        if channel_counts[feed_name] != expected_count:
            raise ValueError(
                f"WPuQ {feed_name} table count differs from manifest: "
                f"expected {expected_count}, found {channel_counts[feed_name]}"
            )
    return {
        "status": "passed",
        "household_count": len(households_seen),
        "households_by_category": category_counts,
        "channel_table_counts": channel_counts,
        "excluded_misc_data_table_count": misc_table_count,
        "manifest_counts_matched": True,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, default=ROOT / "WPuQ_DATASET_MANIFEST.json")
    args = parser.parse_args()
    result = validate_wpuq_hdf5_structure(args.input, args.manifest)
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
