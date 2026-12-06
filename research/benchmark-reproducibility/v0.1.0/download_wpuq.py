"""Download the pinned 2019 15-minute WPuQ HDF5 release from Zenodo."""
from __future__ import annotations

import hashlib
from collections.abc import Callable
from pathlib import Path
from urllib.request import urlopen

RECORD_DOI = "10.5281/zenodo.5642902"
FILENAME = "2019_data_15min.hdf5"
URL = f"https://zenodo.org/api/records/5642902/files/{FILENAME}/content"
EXPECTED_BYTES = 459_112_136
EXPECTED_MD5 = "f8971419fa5138c9e69be58a79e2e5a8"
EXPECTED_SHA256 = "6d3a9f5ab6b829b2fe2692d9fc26c6c03b6480d9f5bbae4bc7eec30069f61271"
CHUNK_BYTES = 8 * 1024 * 1024


def _digests(path: Path) -> tuple[int, str, str]:
    md5 = hashlib.md5()
    sha256 = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(CHUNK_BYTES), b""):
            size += len(chunk)
            md5.update(chunk)
            sha256.update(chunk)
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


def download_wpuq(
    data_dir: str | Path | None = None,
    opener: Callable | None = None,
) -> Path:
    """Download and verify the official 2019 15-minute file before publishing it locally."""
    root = Path(__file__).parent
    destination_dir = Path(data_dir) if data_dir is not None else root / "data" / "wpuq"
    destination = destination_dir / FILENAME
    destination_dir.mkdir(parents=True, exist_ok=True)

    if destination.exists():
        size, md5, sha256 = _digests(destination)
        if size == EXPECTED_BYTES and md5 == EXPECTED_MD5 and sha256 == EXPECTED_SHA256:
            print(f"Verified WPuQ file already exists at {destination}")
            return destination
        raise FileExistsError(
            f"Refusing to replace an existing file that does not match Zenodo's published size, MD5, and SHA-256: {destination}"
        )

    temporary = destination.with_suffix(destination.suffix + ".part")
    request = opener or urlopen
    md5 = hashlib.md5()
    sha256 = hashlib.sha256()
    size = 0
    try:
        with request(URL, timeout=120) as response, temporary.open("wb") as stream:
            while True:
                chunk = response.read(CHUNK_BYTES)
                if not chunk:
                    break
                stream.write(chunk)
                size += len(chunk)
                md5.update(chunk)
                sha256.update(chunk)
            stream.flush()

        _verify(size, md5.hexdigest(), sha256.hexdigest())
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)

    print(f"Verified {destination.name}: {size:,} bytes, MD5 {md5.hexdigest()}, SHA-256 {sha256.hexdigest()}")
    return destination


if __name__ == "__main__":
    download_wpuq()
