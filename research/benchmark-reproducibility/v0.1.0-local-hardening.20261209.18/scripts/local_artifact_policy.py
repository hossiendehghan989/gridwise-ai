"""Local-only path guards for sensitive benchmark inputs and outputs."""
from __future__ import annotations

import contextlib
import ctypes
import errno
import hashlib
import os
import re
import shutil
import stat
import sys
import tempfile
import uuid
import weakref
from collections.abc import Iterable, Iterator
from pathlib import Path

_SNAPSHOT_INPUT_TOKEN = object()
_SNAPSHOT_STATE: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()


class SnapshotRegularInput:
    """Read-only proxy for an anonymous snapshot with immutable pinned metadata."""

    __slots__ = ("__weakref__",)

    def __init__(
        self,
        stream: object,
        *,
        _token: object,
        sha256: str,
        size: int,
        expected_sha256: str | None,
    ) -> None:
        if _token is not _SNAPSHOT_INPUT_TOKEN:
            raise TypeError("Snapshot inputs can only be created by snapshot_regular_input")
        _SNAPSHOT_STATE[self] = (_token, stream, sha256, size, expected_sha256)

    @property
    def sha256(self) -> str:
        return _snapshot_state(self)[2]

    @property
    def size(self) -> int:
        return _snapshot_state(self)[3]

    @property
    def expected_sha256(self) -> str | None:
        return _snapshot_state(self)[4]

    def __getattr__(self, name: str) -> object:
        if name.startswith("_") or name in {"write", "writelines", "truncate"}:
            raise AttributeError(f"{type(self).__name__} is read-only")
        return getattr(_snapshot_state(self)[1], name)


def _snapshot_state(value: SnapshotRegularInput) -> tuple[object, object, str, int, str | None]:
    try:
        state = _SNAPSHOT_STATE[value]
    except (KeyError, TypeError) as exc:
        raise TypeError("Snapshot input does not carry valid detached-snapshot provenance") from exc
    if state[0] is not _SNAPSHOT_INPUT_TOKEN:
        raise TypeError("Snapshot input does not carry valid detached-snapshot provenance")
    return state


def require_snapshot_regular_input(stream: object, *, label: str) -> object:
    """Return the content-hashed marker only when it carries snapshot provenance."""
    if not isinstance(stream, SnapshotRegularInput):
        raise TypeError(f"{label} must come from snapshot_regular_input")
    try:
        _snapshot_state(stream)
    except TypeError as exc:
        raise TypeError(f"{label} must come from snapshot_regular_input") from exc
    return stream


def verify_snapshot_regular_input(
    stream: object,
    *,
    label: str,
    expected_sha256: str | None = None,
) -> SnapshotRegularInput:
    """Re-hash a detached snapshot and compare bytes with immutable pinned metadata."""
    snapshot = require_snapshot_regular_input(stream, label=label)
    state = _snapshot_state(snapshot)
    source = state[1]
    pinned_sha256 = state[2]
    pinned_size = state[3]
    stored_expected_sha256 = state[4]
    digest = hashlib.sha256()
    total = 0
    source.seek(0)
    try:
        while block := source.read(1 << 20):
            digest.update(block)
            total += len(block)
    finally:
        source.seek(0)
    actual_sha256 = digest.hexdigest()
    if total != pinned_size:
        raise ValueError(f"{label} snapshot size differs from its pinned metadata")
    if actual_sha256 != pinned_sha256:
        raise ValueError(f"{label} snapshot content differs from its pinned SHA-256")
    if stored_expected_sha256 is not None and actual_sha256 != stored_expected_sha256:
        raise ValueError(f"{label} snapshot does not match its stored expected SHA-256")
    if expected_sha256 is not None:
        if not re.fullmatch(r"[0-9a-f]{64}", expected_sha256):
            raise ValueError("expected_sha256 must be a lowercase 64-character SHA-256 digest")
        if actual_sha256 != expected_sha256:
            raise ValueError(f"{label} SHA-256 mismatch: got {actual_sha256}, expected {expected_sha256}")
    return snapshot


_READ_DIR_FLAGS = (
    os.O_RDONLY
    | getattr(os, "O_DIRECTORY", 0)
    | getattr(os, "O_CLOEXEC", 0)
    | getattr(os, "O_NOFOLLOW", 0)
)


def _require_linux_dirfd_support() -> None:
    if (
        not sys.platform.startswith("linux")
        or not hasattr(os, "O_DIRECTORY")
        or not hasattr(os, "O_NOFOLLOW")
    ):
        raise RuntimeError(
            "This local artifact policy requires Linux with O_DIRECTORY, O_NOFOLLOW, and dir_fd support"
        )


def _absolute(path: str | Path) -> Path:
    candidate = Path(path)
    return Path(os.path.abspath(candidate if candidate.is_absolute() else Path.cwd() / candidate))


def _reject_symlink_components(path: Path, *, label: str, include_final: bool = True) -> None:
    """Reject symlinks in every existing component of an absolute path."""
    absolute = _absolute(path)
    current = Path(absolute.anchor)
    components = absolute.parts[1:]
    for index, component in enumerate(components):
        current /= component
        try:
            mode = current.lstat().st_mode
        except FileNotFoundError:
            break
        if stat.S_ISLNK(mode) and (include_final or index < len(components) - 1):
            raise ValueError(f"{label} contains a symbolic-link path component: {current}")


def _open_directory_fd(
    path: str | Path,
    *,
    label: str,
    create: bool = False,
    mode: int = 0o700,
) -> int:
    """Open an absolute directory by walking each component with dirfd + NOFOLLOW."""
    _require_linux_dirfd_support()
    absolute = _absolute(path)
    nofollow = getattr(os, "O_NOFOLLOW", None)
    if nofollow is None:
        raise RuntimeError("This platform lacks O_NOFOLLOW; refusing an unsafe directory open")
    fd = os.open(absolute.anchor or "/", _READ_DIR_FLAGS)
    try:
        for component in absolute.parts[1:]:
            try:
                child_fd = os.open(component, _READ_DIR_FLAGS, dir_fd=fd)
            except FileNotFoundError:
                if not create:
                    raise FileNotFoundError(f"{label} does not exist: {absolute}")
                os.mkdir(component, mode, dir_fd=fd)
                child_fd = os.open(component, _READ_DIR_FLAGS, dir_fd=fd)
            os.close(fd)
            fd = child_fd
        return fd
    except Exception:
        os.close(fd)
        raise


def _check_private_directory_fd(fd: int, *, label: str, mode: int = 0o700) -> None:
    info = os.fstat(fd)
    if not stat.S_ISDIR(info.st_mode):
        raise NotADirectoryError(f"{label} is not a directory")
    if info.st_uid != os.getuid():
        raise PermissionError(f"{label} is not owned by the current user")
    if stat.S_IMODE(info.st_mode) != mode:
        raise PermissionError(f"{label} must have mode {mode:04o}")
    os.fchmod(fd, mode)


def _ensure_private_directory(path: Path, *, label: str, create: bool = False) -> Path:
    path = _absolute(path)
    _reject_symlink_components(path, label=label)
    fd = _open_directory_fd(path, label=label, create=create, mode=0o700)
    try:
        _check_private_directory_fd(fd, label=label)
    finally:
        os.close(fd)
    return path


def _ensure_output_parent(path: Path, *, label: str) -> Path:
    """Ensure the staging parent is an owned, non-symlink directory."""
    path = _absolute(path)
    _reject_symlink_components(path, label=label)
    fd = _open_directory_fd(path, label=label, create=True, mode=0o755)
    try:
        info = os.fstat(fd)
        if not stat.S_ISDIR(info.st_mode):
            raise NotADirectoryError(f"{label} is not a directory: {path}")
        if info.st_uid != os.getuid():
            raise PermissionError(f"{label} is not owned by the current user: {path}")
    finally:
        os.close(fd)
    return path


def _has_inode_in_tree(root: Path, info: os.stat_result) -> bool:
    """Return whether a regular-file inode is also named inside a package tree."""
    for directory, dirnames, filenames in os.walk(root, followlinks=False):
        current = Path(directory)
        dirnames[:] = [name for name in dirnames if not (current / name).is_symlink()]
        for name in filenames:
            candidate = current / name
            try:
                entry = candidate.lstat()
            except OSError:
                continue
            if (
                stat.S_ISREG(entry.st_mode)
                and entry.st_dev == info.st_dev
                and entry.st_ino == info.st_ino
            ):
                return True
    return False


def require_outside_package(package_root: str | Path, path: str | Path, *, label: str) -> Path:
    """Resolve a path outside the package and reject symlinks and package-internal hardlink aliases."""
    root = Path(package_root).resolve()
    candidate = _absolute(path)
    if candidate == root or root in candidate.parents:
        raise ValueError(
            f"{label} must be outside the shareable package directory ({root}); "
            "use a private sibling directory instead."
        )
    _reject_symlink_components(candidate, label=label)
    try:
        info = candidate.lstat()
    except FileNotFoundError:
        pass
    else:
        if stat.S_ISREG(info.st_mode) and info.st_nlink > 1 and _has_inode_in_tree(root, info):
            raise ValueError(f"{label} has a hardlink alias inside the shareable package: {candidate.name}")
    resolved = candidate.resolve(strict=False)
    if resolved == root or root in resolved.parents:
        raise ValueError(
            f"{label} must be outside the shareable package directory ({root}); "
            "use a private sibling directory instead."
        )
    return resolved


def ensure_regular_output_paths(paths: Iterable[str | Path], *, label: str) -> list[Path]:
    """Reject symlinks and non-regular existing targets before writing an output set."""
    checked: list[Path] = []
    for value in paths:
        path = _absolute(value)
        try:
            mode = path.lstat().st_mode
        except FileNotFoundError:
            checked.append(path)
            continue
        if stat.S_ISLNK(mode):
            raise ValueError(f"{label} must not be a symbolic link: {path.name}")
        if not stat.S_ISREG(mode):
            raise ValueError(f"{label} must be a regular file when it already exists: {path.name}")
        _reject_symlink_components(path, label=label, include_final=False)
        checked.append(path)
    return checked


def _open_parent(path: Path) -> tuple[int, str]:
    return _open_directory_fd(path.parent, label="output parent"), path.name


def _rename_noreplace_at(parent_fd: int, source_name: str, target_name: str) -> None:
    """Atomically rename one directory entry without replacing an existing target."""
    _require_linux_dirfd_support()
    libc = ctypes.CDLL(None, use_errno=True)
    renameat2 = getattr(libc, "renameat2", None)
    if renameat2 is None:
        raise RuntimeError("This Linux libc does not expose renameat2; refusing unsafe output publication")
    renameat2.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    renameat2.restype = ctypes.c_int
    result = renameat2(
        parent_fd,
        os.fsencode(source_name),
        parent_fd,
        os.fsencode(target_name),
        1,  # RENAME_NOREPLACE
    )
    if result != 0:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error), target_name)


@contextlib.contextmanager
def open_regular_input(
    path: str | Path,
    *,
    label: str,
    package_root: str | Path | None = None,
    allow_external_hardlinks: bool = False,
) -> Iterator:
    """Open a pinned regular input once, with no-follow checks on every path component."""
    target = _absolute(path)
    _reject_symlink_components(target, label=label)
    root = Path(package_root).resolve() if package_root is not None else None
    if root is not None and (target == root or root in target.parents):
        raise ValueError(f"{label} must be outside the shareable package directory ({root})")
    parent_fd, name = _open_parent(target)
    fd = -1
    stream = None
    try:
        nofollow = getattr(os, "O_NOFOLLOW", None)
        if nofollow is None:
            raise RuntimeError("This platform lacks O_NOFOLLOW; refusing an unsafe input open")
        flags = os.O_RDONLY | nofollow | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NONBLOCK", 0)
        try:
            fd = os.open(name, flags, dir_fd=parent_fd)
        except OSError as exc:
            if exc.errno in {errno.ELOOP, errno.EMLINK}:
                raise ValueError(f"{label} must not be a symbolic link: {target.name}") from exc
            raise
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise ValueError(f"{label} must be a regular file: {target.name}")
        if info.st_nlink != 1 and (
            not allow_external_hardlinks
            or root is None
            or _has_inode_in_tree(root, info)
        ):
            raise ValueError(f"{label} has a disallowed hardlink: {target.name}")
        stream = os.fdopen(fd, "rb")
        fd = -1
        yield stream
    finally:
        if stream is not None:
            stream.close()
        if fd >= 0:
            os.close(fd)
        os.close(parent_fd)


def require_existing_regular_file(path: str | Path, *, label: str) -> Path:
    """Require an existing single-link regular file without following path symlinks."""
    target = _absolute(path)
    with open_regular_input(target, label=label):
        pass
    return target


@contextlib.contextmanager
def snapshot_regular_input(
    path: str | Path,
    *,
    label: str,
    package_root: str | Path | None = None,
    allow_external_hardlinks: bool = False,
    max_bytes: int | None = None,
    expected_sha256: str | None = None,
) -> Iterator:
    """Yield an anonymous, SHA-256-pinned copy isolated from later inode writes.

    The digest is computed from the exact bytes copied into the snapshot. When
    an independently trusted digest is available, ``expected_sha256`` requires
    that identity to match before the snapshot is yielded. Source metadata is
    also checked around the copy to catch ordinary concurrent in-place writes.
    """
    if expected_sha256 is not None and not re.fullmatch(r"[0-9a-f]{64}", expected_sha256):
        raise ValueError("expected_sha256 must be a lowercase 64-character SHA-256 digest")
    with open_regular_input(
        path,
        label=label,
        package_root=package_root,
        allow_external_hardlinks=allow_external_hardlinks,
    ) as source:
        before = os.fstat(source.fileno())
        digest = hashlib.sha256()
        copied = 0
        with tempfile.TemporaryFile(mode="w+b") as writable_snapshot:
            if max_bytes is not None:
                if isinstance(max_bytes, bool) or not isinstance(max_bytes, int) or max_bytes < 0:
                    raise ValueError("max_bytes must be a non-negative integer or None")
                if before.st_size > max_bytes:
                    raise ValueError(f"{label} exceeds the configured {max_bytes}-byte snapshot limit")
                while block := source.read(min(1024 * 1024, max_bytes - copied + 1)):
                    copied += len(block)
                    if copied > max_bytes:
                        raise ValueError(f"{label} exceeds the configured {max_bytes}-byte snapshot limit")
                    writable_snapshot.write(block)
                    digest.update(block)
            else:
                class _DigestingReader:
                    def read(self, size: int = -1) -> bytes:
                        block = source.read(size)
                        digest.update(block)
                        return block

                shutil.copyfileobj(_DigestingReader(), writable_snapshot, length=1024 * 1024)
                copied = writable_snapshot.tell()
            after = os.fstat(source.fileno())
            stable_fields = ("st_dev", "st_ino", "st_size", "st_mtime_ns", "st_ctime_ns")
            if any(getattr(before, field) != getattr(after, field) for field in stable_fields):
                raise RuntimeError(f"{label} changed while its private snapshot was being created")
            if copied != before.st_size:
                raise RuntimeError(f"{label} size changed while its private snapshot was being created")
            actual_sha256 = digest.hexdigest()
            if expected_sha256 is not None and actual_sha256 != expected_sha256:
                raise ValueError(
                    f"{label} SHA-256 mismatch: got {actual_sha256}, expected {expected_sha256}"
                )
            writable_snapshot.flush()
            writable_snapshot.seek(0)
            writer_info = os.fstat(writable_snapshot.fileno())
            proc_fd_path = f"/proc/self/fd/{writable_snapshot.fileno()}"
            try:
                readonly_fd = os.open(
                    proc_fd_path,
                    os.O_RDONLY | getattr(os, "O_CLOEXEC", 0),
                )
            except OSError as exc:
                raise RuntimeError(
                    f"{label} requires /proc/self/fd to reopen its anonymous snapshot read-only"
                ) from exc
            try:
                reader_info = os.fstat(readonly_fd)
                if (
                    not stat.S_ISREG(reader_info.st_mode)
                    or (reader_info.st_dev, reader_info.st_ino, reader_info.st_size)
                    != (writer_info.st_dev, writer_info.st_ino, copied)
                ):
                    raise RuntimeError(f"{label} read-only snapshot does not match its copied inode")
                readonly_snapshot = os.fdopen(readonly_fd, "rb", buffering=0)
                readonly_fd = -1
            finally:
                if readonly_fd >= 0:
                    os.close(readonly_fd)
            writable_snapshot.close()
            wrapped_snapshot = SnapshotRegularInput(
                readonly_snapshot,
                _token=_SNAPSHOT_INPUT_TOKEN,
                sha256=actual_sha256,
                size=copied,
                expected_sha256=expected_sha256,
            )
            try:
                yield wrapped_snapshot
            finally:
                readonly_snapshot.close()


@contextlib.contextmanager
def snapshot_package_tree(
    root: str | Path,
    *,
    max_entries: int = 256,
    max_depth: int = 16,
    max_file_bytes: int = 16 << 20,
    max_total_bytes: int = 64 << 20,
) -> Iterator[tuple[Path, dict[str, list[str]]]]:
    """Copy a small package tree through pinned descriptors for stable validation.

    Symlinks, hardlinks, and special files are represented by empty regular-file
    placeholders in the snapshot and reported separately; their targets are never
    followed or read. Regular files are copied only after no-follow open and
    before/after inode metadata checks.
    """
    root_path = _absolute(root)
    source_fd = _open_directory_fd(root_path, label="package root")
    issues = {"symlinks": [], "hardlinks": [], "nonregular": []}
    counts = {"entries": 0, "bytes": 0}

    def directory_names(directory_fd: int) -> list[str]:
        names = []
        with os.scandir(directory_fd) as entries:
            for entry in entries:
                names.append(entry.name)
                if len(names) > max_entries:
                    raise ValueError(f"Package tree exceeds the {max_entries}-entry snapshot limit")
        return sorted(names)

    def stat_key(info: os.stat_result) -> tuple[int, ...]:
        return (
            info.st_dev, info.st_ino, stat.S_IFMT(info.st_mode), info.st_size,
            info.st_nlink, info.st_mtime_ns, info.st_ctime_ns,
        )

    def placeholder(destination_fd: int, name: str) -> None:
        fd = os.open(
            name,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0),
            0o600,
            dir_fd=destination_fd,
        )
        os.close(fd)

    def copy_directory(source_directory_fd: int, destination_directory_fd: int, prefix: str, depth: int) -> None:
        if depth > max_depth:
            raise ValueError(f"Package tree exceeds the {max_depth}-level snapshot limit")
        before_directory = os.fstat(source_directory_fd)
        names = directory_names(source_directory_fd)
        for name in names:
            counts["entries"] += 1
            if counts["entries"] > max_entries:
                raise ValueError(f"Package tree exceeds the {max_entries}-entry snapshot limit")
            relative = f"{prefix}/{name}" if prefix else name
            info = os.stat(name, dir_fd=source_directory_fd, follow_symlinks=False)
            if stat.S_ISDIR(info.st_mode):
                os.mkdir(name, 0o700, dir_fd=destination_directory_fd)
                source_child_fd = os.open(name, _READ_DIR_FLAGS, dir_fd=source_directory_fd)
                destination_child_fd = os.open(name, _READ_DIR_FLAGS, dir_fd=destination_directory_fd)
                try:
                    if stat_key(os.fstat(source_child_fd)) != stat_key(info):
                        raise RuntimeError(f"Package directory changed during snapshot: {relative}")
                    copy_directory(source_child_fd, destination_child_fd, relative, depth + 1)
                finally:
                    os.close(destination_child_fd)
                    os.close(source_child_fd)
                continue

            if stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
                if info.st_size > max_file_bytes:
                    raise ValueError(
                        f"Package file exceeds the {max_file_bytes}-byte snapshot limit: {relative}"
                    )
                counts["bytes"] += info.st_size
                if counts["bytes"] > max_total_bytes:
                    raise ValueError(
                        f"Package tree exceeds the {max_total_bytes}-byte snapshot limit"
                    )
                source_file_fd = os.open(
                    name,
                    os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NONBLOCK", 0),
                    dir_fd=source_directory_fd,
                )
                destination_file_fd = os.open(
                    name,
                    os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0),
                    0o600,
                    dir_fd=destination_directory_fd,
                )
                try:
                    before_file = os.fstat(source_file_fd)
                    if stat_key(before_file) != stat_key(info) or not stat.S_ISREG(before_file.st_mode):
                        raise RuntimeError(f"Package file changed before snapshot copy: {relative}")
                    copied = 0
                    while block := os.read(source_file_fd, min(1 << 20, max_file_bytes - copied + 1)):
                        copied += len(block)
                        if copied > max_file_bytes:
                            raise ValueError(
                                f"Package file grew beyond the {max_file_bytes}-byte snapshot limit: {relative}"
                            )
                        view = memoryview(block)
                        while view:
                            written = os.write(destination_file_fd, view)
                            if written <= 0:
                                raise OSError("Short write while creating package validation snapshot")
                            view = view[written:]
                    after_file = os.fstat(source_file_fd)
                    path_after = os.stat(name, dir_fd=source_directory_fd, follow_symlinks=False)
                    if (
                        copied != before_file.st_size
                        or stat_key(after_file) != stat_key(before_file)
                        or stat_key(path_after) != stat_key(before_file)
                    ):
                        raise RuntimeError(f"Package file changed while snapshot was being created: {relative}")
                finally:
                    os.close(destination_file_fd)
                    os.close(source_file_fd)
                continue

            if stat.S_ISLNK(info.st_mode):
                issues["symlinks"].append(relative)
            elif stat.S_ISREG(info.st_mode):
                issues["hardlinks"].append(relative)
            else:
                issues["nonregular"].append(relative)
            placeholder(destination_directory_fd, name)
            path_after = os.stat(name, dir_fd=source_directory_fd, follow_symlinks=False)
            if stat_key(path_after) != stat_key(info):
                raise RuntimeError(f"Package entry changed while snapshot was being created: {relative}")

        after_directory = os.fstat(source_directory_fd)
        if stat_key(after_directory) != stat_key(before_directory):
            raise RuntimeError(f"Package directory changed while snapshot was being created: {prefix or '.'}")
        if directory_names(source_directory_fd) != names:
            raise RuntimeError(f"Package directory entries changed while snapshot was being created: {prefix or '.'}")

    try:
        with tempfile.TemporaryDirectory(prefix="gridwise-package-snapshot-") as temporary_root:
            snapshot_root = Path(temporary_root) / "package"
            snapshot_root.mkdir(mode=0o700)
            destination_fd = _open_directory_fd(snapshot_root, label="package validation snapshot")
            try:
                copy_directory(source_fd, destination_fd, "", 0)
            finally:
                os.close(destination_fd)
            yield snapshot_root, issues
    finally:
        os.close(source_fd)


def package_snapshot_errors(issues: dict[str, list[str]]) -> list[str]:
    """Format source-tree link/type findings collected without following them."""
    errors = []
    for key, label in (
        ("symlinks", "Symlinks are not allowed in the package"),
        ("hardlinks", "Hard-linked files are not allowed in the package"),
        ("nonregular", "Nonregular filesystem entries are not allowed in the package"),
    ):
        paths = sorted(issues.get(key, []))
        if paths:
            errors.append(f"{label}: {paths}")
    return errors


def require_approved_package_file(
    package_root: str | Path,
    path: str | Path,
    *,
    relative_path: str,
    label: str,
) -> Path:
    """Allow exactly one named, regular, single-link package file as a read-only input."""
    root = Path(package_root).resolve(strict=True)
    relative = Path(relative_path)
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError("Approved package input must use a safe relative path")
    target = _absolute(path)
    expected = root / relative
    if target != expected:
        raise ValueError(f"{label} must be the approved package file: {relative.as_posix()}")
    return require_existing_regular_file(target, label=label)


@contextlib.contextmanager
def open_private_output_at(
    parent_fd: int,
    name: str,
    *,
    label: str,
    mode: str = "w",
    exclusive: bool = False,
) -> Iterator:
    """Open one file relative to an already pinned directory descriptor."""
    if mode not in {"w", "wb"}:
        raise ValueError("Private outputs support only write-only text or binary mode")
    if not name or name in {".", ".."} or "/" in name or "\\" in name:
        raise ValueError(f"{label} must be a single safe filename")
    nofollow = getattr(os, "O_NOFOLLOW", None)
    if nofollow is None:
        raise RuntimeError("This platform lacks O_NOFOLLOW; refusing an unsafe output open")
    flags = os.O_WRONLY | os.O_CREAT | nofollow | getattr(os, "O_CLOEXEC", 0)
    if exclusive:
        flags |= os.O_EXCL
    fd = -1
    try:
        try:
            fd = os.open(name, flags, 0o600, dir_fd=parent_fd)
        except OSError as exc:
            if exc.errno in {errno.ELOOP, errno.EMLINK}:
                raise ValueError(f"{label} must not be a symbolic link: {name}") from exc
            raise
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise ValueError(f"{label} must be a regular file: {name}")
        if info.st_nlink != 1:
            raise ValueError(f"{label} must not be hard-linked: {name}")
        if not exclusive:
            os.ftruncate(fd, 0)
        os.fchmod(fd, 0o600)
        stream = os.fdopen(fd, mode) if mode == "wb" else os.fdopen(fd, mode, encoding="utf-8", newline="")
        fd = -1
        try:
            yield stream
            stream.flush()
            os.fsync(stream.fileno())
            if os.fstat(stream.fileno()).st_nlink != 1:
                raise ValueError(f"{label} became hard-linked while being written: {name}")
        finally:
            stream.close()
    finally:
        if fd >= 0:
            os.close(fd)


@contextlib.contextmanager
def open_private_output(
    path: str | Path,
    *,
    label: str,
    mode: str = "w",
    exclusive: bool = False,
) -> Iterator:
    """Open a regular private file with no-follow parent/final-component handling."""
    target = _absolute(path)
    try:
        if stat.S_ISLNK(target.lstat().st_mode):
            raise ValueError(f"{label} must not be a symbolic link: {target.name}")
    except FileNotFoundError:
        pass
    _reject_symlink_components(target, label=label)
    parent_fd, name = _open_parent(target)
    try:
        with open_private_output_at(
            parent_fd, name, label=label, mode=mode, exclusive=exclusive
        ) as stream:
            yield stream
    finally:
        os.close(parent_fd)


def unlink_private(path: str | Path, *, missing_ok: bool = False) -> None:
    target = _absolute(path)
    _reject_symlink_components(target, label="private file")
    parent_fd, name = _open_parent(target)
    try:
        try:
            os.unlink(name, dir_fd=parent_fd)
        except FileNotFoundError:
            if not missing_ok:
                raise
        else:
            os.fsync(parent_fd)
    finally:
        os.close(parent_fd)


def _remove_tree_at(parent_fd: int, name: str) -> None:
    """Remove a directory tree without resolving any pathname component."""
    try:
        info = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
    except FileNotFoundError:
        return
    if not stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode):
        os.unlink(name, dir_fd=parent_fd)
        os.fsync(parent_fd)
        return
    try:
        child_fd = os.open(name, _READ_DIR_FLAGS, dir_fd=parent_fd)
    except FileNotFoundError:
        return
    except OSError as exc:
        if exc.errno not in {errno.ELOOP, errno.ENOTDIR}:
            raise
        replacement = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
        if not stat.S_ISDIR(replacement.st_mode) or stat.S_ISLNK(replacement.st_mode):
            os.unlink(name, dir_fd=parent_fd)
            os.fsync(parent_fd)
            return
        raise
    try:
        for entry in os.scandir(child_fd):
            if entry.is_dir(follow_symlinks=False):
                _remove_tree_at(child_fd, entry.name)
            else:
                os.unlink(entry.name, dir_fd=child_fd)
        os.fsync(child_fd)
    finally:
        os.close(child_fd)
    os.rmdir(name, dir_fd=parent_fd)
    os.fsync(parent_fd)


def _verify_private_tree_single_links(directory_fd: int, *, label: str) -> None:
    """Reject symlinks, special files, and aliased regular files before publication."""
    with os.scandir(directory_fd) as entries:
        for entry in entries:
            info = entry.stat(follow_symlinks=False)
            if stat.S_ISDIR(info.st_mode):
                child_fd = os.open(entry.name, _READ_DIR_FLAGS, dir_fd=directory_fd)
                try:
                    child_info = os.fstat(child_fd)
                    if (child_info.st_dev, child_info.st_ino) != (info.st_dev, info.st_ino):
                        raise RuntimeError(f"{label} changed during staged-tree validation")
                    _verify_private_tree_single_links(child_fd, label=label)
                finally:
                    os.close(child_fd)
            elif stat.S_ISREG(info.st_mode):
                child_fd = os.open(
                    entry.name,
                    os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0),
                    dir_fd=directory_fd,
                )
                try:
                    child_info = os.fstat(child_fd)
                    if (child_info.st_dev, child_info.st_ino) != (info.st_dev, info.st_ino):
                        raise RuntimeError(f"{label} changed during staged-tree validation")
                    if child_info.st_nlink != 1:
                        raise ValueError(f"{label} contains a hard-linked file: {entry.name}")
                finally:
                    os.close(child_fd)
            else:
                raise ValueError(f"{label} contains a symlink or non-regular entry: {entry.name}")


@contextlib.contextmanager
def staged_output_directory(final_dir: str | Path, *, label: str) -> Iterator[Path]:
    """Build a complete private output directory, then atomically install it without overwrite."""
    final = _absolute(final_dir)
    _reject_symlink_components(final, label=label, include_final=False)
    _ensure_output_parent(final.parent, label=f"{label} parent")
    parent_fd, final_name = _open_parent(final)
    stage_name = f".{final_name}.stage-{os.getpid()}-{uuid.uuid4().hex}"
    stage = final.parent / stage_name
    stage_fd: int | None = None
    committed = False
    try:
        try:
            os.stat(final_name, dir_fd=parent_fd, follow_symlinks=False)
        except FileNotFoundError:
            pass
        else:
            raise FileExistsError(f"Refusing to overwrite existing {label}: {final}")
        os.mkdir(stage_name, 0o700, dir_fd=parent_fd)
        stage_fd = _open_directory_fd(stage, label=f"{label} staging directory")
        _check_private_directory_fd(stage_fd, label=f"{label} staging directory")
        yield stage
        os.fsync(stage_fd)
        try:
            os.stat(final_name, dir_fd=parent_fd, follow_symlinks=False)
        except FileNotFoundError:
            pass
        else:
            raise FileExistsError(f"Refusing to overwrite existing {label}: {final}")
        _verify_private_tree_single_links(stage_fd, label=label)
        _rename_noreplace_at(parent_fd, stage_name, final_name)
        os.fsync(parent_fd)
        committed = True
    finally:
        if stage_fd is not None:
            os.close(stage_fd)
        if not committed:
            _remove_tree_at(parent_fd, stage_name)
        os.close(parent_fd)
