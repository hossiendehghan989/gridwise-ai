"""Download the pinned 2019 15-minute WPuQ HDF5 release from Zenodo."""
from __future__ import annotations

import argparse
import hashlib
import os
import stat
import sys
from collections.abc import Callable
from pathlib import Path
from urllib.request import urlopen

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.local_artifact_policy import (
    _ensure_private_directory,
    _open_directory_fd,
    ensure_regular_output_paths,
    open_private_output_at,
    require_outside_package,
)

RECORD_DOI = "10.5281/zenodo.5642902"
FILENAME = "2019_data_15min.hdf5"
URL = f"https://zenodo.org/api/records/5642902/files/{FILENAME}/content"
EXPECTED_BYTES = 459_112_136
EXPECTED_MD5 = "f8971419fa5138c9e69be58a79e2e5a8"
EXPECTED_SHA256 = "6d3a9f5ab6b829b2fe2692d9fc26c6c03b6480d9f5bbae4bc7eec30069f61271"
CHUNK_BYTES = 8 * 1024 * 1024


def _digests(path: Path, *, directory_fd: int) -> tuple[int, str, str]:
    md5 = hashlib.md5()
    sha256 = hashlib.sha256()
    size = 0
    descriptor = os.open(
        path.name,
        os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0),
        dir_fd=directory_fd,
    )
    try:
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            raise ValueError(f"WPuQ download target must be a regular file: {path.name}")
        stream_context = os.fdopen(descriptor, "rb")
        descriptor = -1
        with stream_context as stream:
            for chunk in iter(lambda: stream.read(CHUNK_BYTES), b""):
                size += len(chunk)
                md5.update(chunk)
                sha256.update(chunk)
    finally:
        if descriptor >= 0:
            os.close(descriptor)
    return size, md5.hexdigest(), sha256.hexdigest()


def _verify(size: int, md5: str, sha256: str) -> None:
    if size != EXPECTED_BYTES:
        raise ValueError(f"WPuQ file size mismatch: expected {EXPECTED_BYTES}, received {size}")
    if md5 != EXPECTED_MD5:
        raise ValueError(
            "WPuQ file MD5 mismatch; refusing to store data. "
            f"Expected {EXPECTED_MD5}, received {md5}."
        )
    if sha256 != EXPECTED_SHA256:
        raise ValueError(
            "WPuQ file SHA-256 mismatch; refusing to store data. "
            f"Expected {EXPECTED_SHA256}, received {sha256}."
        )


def _verify_declared_content_length(response: object) -> None:
    """Reject a declared response size that cannot match the pinned dataset."""
    headers = getattr(response, "headers", None)
    declared = headers.get("Content-Length") if headers is not None else None
    if declared is None:
        getheader = getattr(response, "getheader", None)
        if callable(getheader):
            declared = getheader("Content-Length")
    if declared is None:
        return
    try:
        declared_bytes = int(str(declared).strip())
    except (TypeError, ValueError) as exc:
        raise ValueError("WPuQ response Content-Length is not a valid integer") from exc
    if declared_bytes != EXPECTED_BYTES:
        raise ValueError(
            "WPuQ response Content-Length mismatch: "
            f"expected {EXPECTED_BYTES}, received {declared_bytes}"
        )


def download_wpuq(
    data_dir: str | Path | None = None,
    opener: Callable | None = None,
) -> Path:
    """Download and verify the official 2019 15-minute file before publishing it locally."""
    root = PROJECT_ROOT
    destination_dir = (
        Path(data_dir)
        if data_dir is not None
        else root.parent / "gridwise-local-data" / "wpuq"
    )
    destination_dir = require_outside_package(root, destination_dir, label="WPuQ data directory")
    destination = destination_dir / FILENAME
    _ensure_private_directory(destination_dir, label="WPuQ data directory", create=True)
    temporary = destination.with_suffix(destination.suffix + ".part")
    ensure_regular_output_paths((destination, temporary), label="WPuQ download target")

    directory_fd = _open_directory_fd(destination_dir, label="WPuQ data directory")
    try:
        try:
            os.stat(destination.name, dir_fd=directory_fd, follow_symlinks=False)
        except FileNotFoundError:
            destination_exists = False
        else:
            destination_exists = True
    except Exception:
        os.close(directory_fd)
        raise

    if destination_exists:
        size, md5, sha256 = _digests(destination, directory_fd=directory_fd)
        if size == EXPECTED_BYTES and md5 == EXPECTED_MD5 and sha256 == EXPECTED_SHA256:
            os.close(directory_fd)
            print(f"Verified WPuQ file already exists at {destination}")
            return destination
        os.close(directory_fd)
        raise FileExistsError(
            f"Refusing to replace an existing file that does not match Zenodo's published size, MD5, and SHA-256: {destination}"
        )

    try:
        try:
            os.stat(temporary.name, dir_fd=directory_fd, follow_symlinks=False)
        except FileNotFoundError:
            temporary_exists = False
        else:
            temporary_exists = True
    except Exception:
        os.close(directory_fd)
        raise
    if temporary_exists:
        os.close(directory_fd)
        raise FileExistsError(f"Refusing to reuse an existing partial download: {temporary}")
    request = opener or urlopen
    md5 = hashlib.md5()
    sha256 = hashlib.sha256()
    size = 0
    try:
        try:
            with request(URL, timeout=120) as response:
                _verify_declared_content_length(response)
                with open_private_output_at(
                    directory_fd,
                    temporary.name,
                    label="WPuQ temporary download file",
                    mode="wb",
                    exclusive=True,
                ) as stream:
                    while True:
                        chunk = response.read(CHUNK_BYTES)
                        if not chunk:
                            break
                        if size + len(chunk) > EXPECTED_BYTES:
                            raise ValueError(
                                "WPuQ response exceeds the pinned file-size limit; "
                                f"expected at most {EXPECTED_BYTES} bytes"
                            )
                        stream.write(chunk)
                        size += len(chunk)
                        md5.update(chunk)
                        sha256.update(chunk)
            os.fsync(directory_fd)

            _verify(size, md5.hexdigest(), sha256.hexdigest())
            # Hard-link installation is atomic and will not replace an existing path.
            os.link(temporary.name, destination.name, src_dir_fd=directory_fd, dst_dir_fd=directory_fd, follow_symlinks=False)
            os.unlink(temporary.name, dir_fd=directory_fd)
            os.fsync(directory_fd)
        finally:
            try:
                os.unlink(temporary.name, dir_fd=directory_fd)
            except FileNotFoundError:
                pass
            os.fsync(directory_fd)
    finally:
        os.close(directory_fd)

    print(f"Verified {destination.name}: {size:,} bytes, MD5 {md5.hexdigest()}, SHA-256 {sha256.hexdigest()}")
    return destination


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--data-dir",
        type=Path,
        help="Private directory outside this package (default: ../gridwise-local-data/wpuq)",
    )
    arguments = parser.parse_args()
    download_wpuq(data_dir=arguments.data_dir)
