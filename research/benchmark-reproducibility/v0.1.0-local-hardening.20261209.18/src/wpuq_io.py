"""Guarded HDF5 input helpers for the local WPuQ reproduction package."""
from __future__ import annotations

import math
import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from scripts.local_artifact_policy import (
    snapshot_regular_input,
    verify_snapshot_regular_input,
)

MAX_INPUT_BYTES = 1 << 30
MAX_HDF5_OBJECTS = 100_000
MAX_HDF5_DEPTH = 64
MAX_DATASET_BYTES = 128 << 20
MAX_TOTAL_DATASET_BYTES = 2 << 30
MAX_HDF5_ATTRIBUTES_PER_OBJECT = 128
MAX_TOTAL_HDF5_ATTRIBUTES = 50_000
MAX_HDF5_ATTRIBUTE_NAME_BYTES = 1 << 10
MAX_HDF5_ATTRIBUTE_BYTES = 1 << 20
MAX_TOTAL_HDF5_ATTRIBUTE_BYTES = 64 << 20
MAX_HDF5_LINK_NAME_BYTES = 1 << 10
MAX_TOTAL_HDF5_LINK_NAME_BYTES = 16 << 20
_WPuQ_VLEN_BYTE_ATTRIBUTE_NAMES = frozenset({"measure_device", "measure_range", "unit"})
_GUARDED_TOKEN = object()


class _Hdf5PolicyValueError(ValueError):
    """A deliberate rejection from the HDF5 safety policy."""


class _Hdf5PolicyTypeError(TypeError):
    """A deliberate type rejection from the HDF5 safety policy."""


class GuardedHdf5Input:
    """Marker wrapper for an HDF5 handle opened from a guarded input stream."""

    __slots__ = ("_handle", "_token")

    def __init__(self, handle: Any, *, _token: object) -> None:
        if _token is not _GUARDED_TOKEN:
            raise TypeError("Guarded HDF5 inputs can only be created by the guarded opener")
        self._handle = handle
        self._token = _token

    def __getattr__(self, name: str) -> Any:
        return getattr(self._handle, name)

    def __getitem__(self, key: Any) -> Any:
        return self._handle[key]


def _h5py_module():
    try:
        import h5py
    except ImportError as exc:  # pragma: no cover - depends on optional installation
        raise RuntimeError(
            "WPuQ HDF5 support requires the optional dependency. Install it with "
            "`python -m pip install -r requirements-wpuq.txt`."
        ) from exc
    return h5py


def _stream_size(stream: Any) -> int:
    try:
        position = stream.tell()
        stream.seek(0, os.SEEK_END)
        size = int(stream.tell())
        stream.seek(position)
    except (AttributeError, OSError, TypeError, ValueError) as exc:
        raise TypeError("Guarded HDF5 input must be a seekable binary stream") from exc
    if size < 0:
        raise ValueError("Guarded HDF5 input has an invalid size")
    if size > MAX_INPUT_BYTES:
        raise ValueError(f"WPuQ HDF5 input exceeds the {MAX_INPUT_BYTES}-byte file-size limit")
    return size


def _check_attribute_budget(node: Any, h5py: Any, totals: list[int]) -> None:
    """Bound attribute metadata without dereferencing opaque vlen payloads."""
    attributes = node.attrs
    count = len(attributes)
    if count > MAX_HDF5_ATTRIBUTES_PER_OBJECT:
        raise _Hdf5PolicyValueError(
            "WPuQ HDF5 object exceeds the "
            f"{MAX_HDF5_ATTRIBUTES_PER_OBJECT}-attribute per-object limit"
        )
    totals[0] += count
    if totals[0] > MAX_TOTAL_HDF5_ATTRIBUTES:
        raise _Hdf5PolicyValueError(
            f"WPuQ HDF5 hierarchy exceeds the {MAX_TOTAL_HDF5_ATTRIBUTES}-attribute total limit"
        )
    for name in attributes:
        name_bytes = len(name.encode("utf-8", errors="surrogateescape"))
        if name_bytes > MAX_HDF5_ATTRIBUTE_NAME_BYTES:
            raise _Hdf5PolicyValueError(
                "WPuQ HDF5 attribute name exceeds the "
                f"{MAX_HDF5_ATTRIBUTE_NAME_BYTES}-byte limit"
            )
        attribute = attributes.get_id(name)
        dtype = attribute.dtype
        vlen_type = h5py.check_vlen_dtype(dtype)
        if dtype.hasobject or vlen_type is not None:
            if (
                not isinstance(node, h5py.Group)
                or name not in _WPuQ_VLEN_BYTE_ATTRIBUTE_NAMES
                or vlen_type is not bytes
                or attribute.shape not in (None, ())
            ):
                raise _Hdf5PolicyValueError("WPuQ HDF5 variable-length attributes are not allowed")
            # These three official WPuQ metadata attributes are never needed by
            # the benchmark. Count only their fixed-size HDF5 descriptors; do
            # not dereference an attacker-controlled vlen heap payload.
            attribute_bytes = int(attribute.get_storage_size())
        else:
            attribute_bytes = math.prod(attribute.shape or ()) * int(dtype.itemsize)
        if attribute_bytes > MAX_HDF5_ATTRIBUTE_BYTES:
            raise _Hdf5PolicyValueError(
                "WPuQ HDF5 attribute exceeds the "
                f"{MAX_HDF5_ATTRIBUTE_BYTES}-byte decoded-size limit"
            )
        totals[1] += attribute_bytes
        if totals[1] > MAX_TOTAL_HDF5_ATTRIBUTE_BYTES:
            raise _Hdf5PolicyValueError(
                "WPuQ HDF5 attributes exceed the "
                f"{MAX_TOTAL_HDF5_ATTRIBUTE_BYTES}-byte total decoded-size limit"
            )


def _validate_hdf5_tree(handle: Any, h5py: Any) -> None:
    """Fail closed on indirect files and bound metadata/decompressed data exposure."""
    pending: list[tuple[Any, int]] = [(handle, 0)]
    visited_groups: set[int] = set()
    visited_datasets: set[int] = set()
    object_count = 0
    total_dataset_bytes = 0
    total_link_name_bytes = 0
    attribute_totals = [0, 0]

    def bounded_link_names(group: Any) -> list[str]:
        nonlocal object_count, total_link_name_bytes
        names: list[str] = []
        policy_error: _Hdf5PolicyValueError | _Hdf5PolicyTypeError | None = None

        def collect(name: bytes) -> bool | None:
            nonlocal object_count, total_link_name_bytes, policy_error
            if policy_error is not None:
                return True
            if not isinstance(name, bytes):
                policy_error = _Hdf5PolicyTypeError("WPuQ HDF5 link names must be byte strings")
                return True
            name_size = len(name)
            if name_size > MAX_HDF5_LINK_NAME_BYTES:
                policy_error = _Hdf5PolicyValueError(
                    f"WPuQ HDF5 link name exceeds the {MAX_HDF5_LINK_NAME_BYTES}-byte limit"
                )
                return True
            total_link_name_bytes += name_size
            if total_link_name_bytes > MAX_TOTAL_HDF5_LINK_NAME_BYTES:
                policy_error = _Hdf5PolicyValueError(
                    "WPuQ HDF5 hierarchy exceeds the "
                    f"{MAX_TOTAL_HDF5_LINK_NAME_BYTES}-byte total link-name limit"
                )
                return True
            object_count += 1
            if object_count > MAX_HDF5_OBJECTS:
                policy_error = _Hdf5PolicyValueError(
                    f"WPuQ HDF5 hierarchy exceeds the {MAX_HDF5_OBJECTS}-object limit"
                )
                return True
            try:
                names.append(name.decode("utf-8"))
            except UnicodeDecodeError as exc:
                policy_error = _Hdf5PolicyValueError("WPuQ HDF5 contains a non-UTF-8 link name")
                policy_error.__cause__ = exc
                return True

        group.id.links.iterate(collect)
        if policy_error is not None:
            raise policy_error
        return names

    while pending:
        group, depth = pending.pop()
        address = int(h5py.h5o.get_info(group.id).addr)
        if address in visited_groups:
            raise _Hdf5PolicyValueError(
                "WPuQ HDF5 group is reachable through multiple in-file hard links"
            )
        visited_groups.add(address)
        if depth > MAX_HDF5_DEPTH:
            raise _Hdf5PolicyValueError(
                f"WPuQ HDF5 hierarchy exceeds the {MAX_HDF5_DEPTH}-level depth limit"
            )
        _check_attribute_budget(group, h5py, attribute_totals)

        for name in bounded_link_names(group):
            link = group.get(name, getlink=True)
            if not isinstance(link, h5py.HardLink):
                raise _Hdf5PolicyTypeError(
                    "WPuQ HDF5 contains a soft or external link; only in-file hard links are allowed"
                )

            node = group[name]
            if isinstance(node, h5py.Group):
                pending.append((node, depth + 1))
                continue
            if not isinstance(node, h5py.Dataset):
                raise _Hdf5PolicyTypeError("WPuQ HDF5 contains an unsupported named object")
            address = int(h5py.h5o.get_info(node.id).addr)
            if address in visited_datasets:
                raise _Hdf5PolicyValueError(
                    "WPuQ HDF5 dataset is reachable through multiple in-file hard links"
                )
            visited_datasets.add(address)
            if node.is_virtual or node.external:
                raise _Hdf5PolicyValueError("WPuQ HDF5 dataset references external or virtual storage")
            _check_attribute_budget(node, h5py, attribute_totals)
            if node.dtype.hasobject:
                raise _Hdf5PolicyValueError(
                    "WPuQ HDF5 variable-length or reference datasets are not allowed"
                )
            dataset_bytes = math.prod(node.shape) * int(node.dtype.itemsize)
            if dataset_bytes > MAX_DATASET_BYTES:
                raise _Hdf5PolicyValueError(
                    f"WPuQ HDF5 dataset exceeds the {MAX_DATASET_BYTES}-byte decoded-size limit"
                )
            total_dataset_bytes += dataset_bytes
            if total_dataset_bytes > MAX_TOTAL_DATASET_BYTES:
                raise _Hdf5PolicyValueError(
                    "WPuQ HDF5 datasets exceed the "
                    f"{MAX_TOTAL_DATASET_BYTES}-byte total decoded-size limit"
                )


@contextmanager
def open_guarded_hdf5_stream(
    stream: Any,
    *,
    expected_sha256: str | None = None,
) -> Iterator[GuardedHdf5Input]:
    """Open a content-hashed detached snapshot after validating identity and bounds.

    Callers must obtain ``stream`` from ``snapshot_regular_input``; arbitrary
    seekable objects are rejected before h5py can inspect them. When a trusted
    digest is known, provide it as ``expected_sha256`` and it must match the
    exact bytes copied into the snapshot.
    """
    snapshot = verify_snapshot_regular_input(
        stream,
        label="WPuQ HDF5 input",
        expected_sha256=expected_sha256,
    )
    snapshot_size = snapshot.size
    actual_size = _stream_size(snapshot)
    if actual_size != snapshot_size:
        raise ValueError("WPuQ HDF5 snapshot size does not match its pinned metadata")
    stream = snapshot
    stream.seek(0)
    h5py = _h5py_module()
    try:
        handle = h5py.File(stream, "r")
    except Exception as exc:
        raise ValueError("WPuQ HDF5 file could not be read") from exc
    with handle:
        try:
            _validate_hdf5_tree(handle, h5py)
        except (_Hdf5PolicyValueError, _Hdf5PolicyTypeError):
            raise
        except Exception as exc:
            raise ValueError("WPuQ HDF5 file could not be read") from exc
        yield GuardedHdf5Input(handle, _token=_GUARDED_TOKEN)


@contextmanager
def open_guarded_hdf5_path(
    path: str | Path,
    *,
    package_root: str | Path,
    label: str = "WPuQ HDF5 input",
    expected_sha256: str | None = None,
) -> Iterator[GuardedHdf5Input]:
    """Open a path only after path policy checks and parse an isolated snapshot."""
    with snapshot_regular_input(
        path,
        label=label,
        package_root=package_root,
        allow_external_hardlinks=True,
        max_bytes=MAX_INPUT_BYTES,
        expected_sha256=expected_sha256,
    ) as snapshot, open_guarded_hdf5_stream(
        snapshot,
        expected_sha256=expected_sha256,
    ) as handle:
        yield handle


def require_guarded_hdf5_input(value: Any, h5py: Any, *, label: str) -> GuardedHdf5Input:
    """Reject raw or caller-forged h5py handles without policy and snapshot guarantees."""
    if isinstance(value, GuardedHdf5Input) and value._token is _GUARDED_TOKEN:
        return value
    if isinstance(value, h5py.File):
        raise TypeError(
            f"{label} must be opened through the guarded WPuQ HDF5 input helper; "
            "raw h5py.File handles do not carry path-policy or snapshot guarantees"
        )
    raise TypeError(f"{label} must be a path or guarded WPuQ HDF5 handle")
