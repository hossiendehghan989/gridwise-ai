import hashlib
import importlib.util
import os
import stat
from pathlib import Path

import pytest

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "gridwise_local_artifact_policy", PACKAGE_ROOT / "scripts" / "local_artifact_policy.py"
)
assert SPEC is not None and SPEC.loader is not None
policy = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(policy)


def test_private_sibling_input_and_output_paths_are_accepted(tmp_path):
    package = tmp_path / "shareable-package"
    package.mkdir()
    private = tmp_path / "gridwise-local-data" / "wpuq.h5"

    resolved = policy.require_outside_package(package, private, label="input")

    assert resolved == private.resolve()
    assert package not in resolved.parents


def test_staged_output_is_private_and_atomically_published(tmp_path):
    output = tmp_path / "fresh-run"

    with policy.staged_output_directory(output, label="test output") as staged:
        assert staged.is_dir()
        assert stat.S_IMODE(staged.stat().st_mode) == 0o700
        (staged / "result.txt").write_text("complete", encoding="utf-8")

    assert output.is_dir()
    assert stat.S_IMODE(output.stat().st_mode) == 0o700
    assert (output / "result.txt").read_text(encoding="utf-8") == "complete"


def test_staging_failure_cleans_private_stage_without_publishing(tmp_path):
    output = tmp_path / "failed-run"
    with pytest.raises(RuntimeError, match="simulated failure"), policy.staged_output_directory(
        output, label="test output"
    ) as staged:
        (staged / "partial.txt").write_text("partial", encoding="utf-8")
        raise RuntimeError("simulated failure")

    assert not output.exists()
    assert not list(tmp_path.glob(".failed-run.stage-*"))


def test_staging_refuses_existing_output_without_overwriting_it(tmp_path):
    output = tmp_path / "existing-run"
    output.mkdir(mode=0o700)
    sentinel = output / "keep.txt"
    sentinel.write_text("preserve", encoding="utf-8")

    with pytest.raises((FileExistsError, ValueError)), policy.staged_output_directory(
        output, label="test output"
    ):
        pytest.fail("existing output must not be yielded for modification")

    assert sentinel.read_text(encoding="utf-8") == "preserve"
    assert sorted(path.name for path in output.iterdir()) == ["keep.txt"]


def test_staging_no_replace_publication_preserves_a_racing_destination(tmp_path, monkeypatch):
    output = tmp_path / "raced-run"
    original_publish = policy._rename_noreplace_at

    def create_destination_then_publish(parent_fd, source_name, target_name):
        output.mkdir(mode=0o700)
        (output / "owner.txt").write_text("concurrent destination", encoding="utf-8")
        original_publish(parent_fd, source_name, target_name)

    monkeypatch.setattr(policy, "_rename_noreplace_at", create_destination_then_publish)
    with pytest.raises(FileExistsError), policy.staged_output_directory(output, label="test output") as staged:
        (staged / "result.txt").write_text("candidate output", encoding="utf-8")

    assert (output / "owner.txt").read_text(encoding="utf-8") == "concurrent destination"
    assert not (output / "result.txt").exists()
    assert not list(tmp_path.glob(".raced-run.stage-*"))


def test_staging_rejects_symlinked_parent_component(tmp_path):
    real_parent = tmp_path / "real-parent"
    real_parent.mkdir()
    linked_parent = tmp_path / "linked-parent"
    linked_parent.symlink_to(real_parent, target_is_directory=True)

    with pytest.raises(ValueError), policy.staged_output_directory(
        linked_parent / "fresh-run", label="test output"
    ):
        pytest.fail("symlinked parent must not be accepted")

    assert list(real_parent.iterdir()) == []


def test_private_input_rejects_a_hardlink_with_an_alias_inside_the_package(tmp_path):
    package = tmp_path / "shareable-package"
    package.mkdir()
    private = tmp_path / "private-metrics.csv"
    private.write_text("sensitive", encoding="utf-8")
    (package / "metrics-copy.csv").hardlink_to(private)

    with pytest.raises(ValueError, match="hardlink alias inside the shareable package"):
        policy.require_outside_package(package, private, label="private input")
    with pytest.raises(ValueError, match="disallowed hardlink"), policy.open_regular_input(
            private,
            label="private input",
            package_root=package,
            allow_external_hardlinks=True,
    ):
        pytest.fail("an inode also named in the package must be rejected")


def test_private_input_allows_hardlinks_that_are_only_outside_the_package(tmp_path):
    package = tmp_path / "shareable-package"
    package.mkdir()
    private = tmp_path / "source-data.hdf5"
    private.write_text("local source", encoding="utf-8")
    private_alias = tmp_path / "another-private-name.hdf5"
    private_alias.hardlink_to(private)

    assert policy.require_outside_package(package, private, label="private input") == private
    with policy.open_regular_input(
        private,
        label="private input",
        package_root=package,
        allow_external_hardlinks=True,
    ) as stream:
        assert stream.read() == b"local source"


def test_open_regular_input_remains_pinned_when_path_is_replaced(tmp_path):
    package = tmp_path / "shareable-package"
    package.mkdir()
    private = tmp_path / "private-metrics.csv"
    private.write_bytes(b"original-private-input")
    replacement = tmp_path / "replacement.csv"
    replacement.write_bytes(b"replacement-input")
    resolved = policy.require_outside_package(package, private, label="private input")

    with policy.open_regular_input(
        resolved,
        label="private input",
        package_root=package,
        allow_external_hardlinks=True,
    ) as stream:
        replacement.replace(private)
        assert stream.read() == b"original-private-input"

    assert private.read_bytes() == b"replacement-input"


def test_snapshot_isolated_from_later_path_replacement_and_inode_writes(tmp_path):
    package = tmp_path / "shareable-package"
    package.mkdir()
    private = tmp_path / "private-metrics.csv"
    private.write_bytes(b"original-private-input")
    replacement = tmp_path / "replacement.csv"
    replacement.write_bytes(b"replacement-input")

    with policy.snapshot_regular_input(
        private,
        label="private input",
        package_root=package,
        allow_external_hardlinks=True,
    ) as snapshot:
        replacement.replace(private)
        assert snapshot.sha256 == hashlib.sha256(b"original-private-input").hexdigest()
        assert snapshot.size == len(b"original-private-input")
        snapshot.seek(0)
        assert snapshot.read() == b"original-private-input"
        assert not hasattr(snapshot, "write")


def test_snapshot_proxy_hides_writable_internals_and_metadata(tmp_path):
    private = tmp_path / "private-input.bin"
    private.write_bytes(b"read-only snapshot")

    with policy.snapshot_regular_input(private, label="private input") as snapshot:
        assert not hasattr(snapshot, "_stream")
        assert not hasattr(snapshot, "_sha256")
        assert not hasattr(snapshot, "write")
        with pytest.raises(AttributeError):
            snapshot.sha256 = "0" * 64
        with pytest.raises(AttributeError):
            snapshot.size = 0
        with pytest.raises(OSError):
            os.write(snapshot.fileno(), b"altered snapshot!")
        snapshot.seek(0)
        assert snapshot.read() == b"read-only snapshot"


def test_snapshot_verifier_rejects_content_metadata_that_no_longer_matches(tmp_path, monkeypatch):
    private = tmp_path / "private-input.bin"
    private.write_bytes(b"actual snapshot bytes")

    with policy.snapshot_regular_input(private, label="private input") as snapshot:
        state = policy._SNAPSHOT_STATE[snapshot]
        monkeypatch.setitem(policy._SNAPSHOT_STATE, snapshot, (state[0], state[1], "0" * 64, state[3], state[4]))

        with pytest.raises(ValueError, match="content differs from its pinned SHA-256"):
            policy.verify_snapshot_regular_input(snapshot, label="private input")


def test_snapshot_rejects_content_that_does_not_match_expected_sha256(tmp_path):
    private = tmp_path / "private-input.bin"
    private.write_bytes(b"actual bytes")

    with pytest.raises(ValueError, match="SHA-256 mismatch"), policy.snapshot_regular_input(
        private,
        label="private input",
        expected_sha256="0" * 64,
    ):
        pytest.fail("a snapshot with the wrong expected digest must not be yielded")


def test_snapshot_rejects_an_inode_modified_during_copy(tmp_path, monkeypatch):
    package = tmp_path / "shareable-package"
    package.mkdir()
    private = tmp_path / "private-metrics.csv"
    private.write_bytes(b"original-private-input")
    copyfileobj = policy.shutil.copyfileobj

    def copy_then_modify_source(source, destination, length=0):
        copyfileobj(source, destination, length=length)
        with private.open("r+b") as writer:
            writer.seek(0)
            writer.write(b"concurrent-write!!")
            writer.flush()

    monkeypatch.setattr(policy.shutil, "copyfileobj", copy_then_modify_source)
    with (
        pytest.raises(RuntimeError, match="changed while its private snapshot"),
        policy.snapshot_regular_input(
            private,
            label="private input",
            package_root=package,
            allow_external_hardlinks=True,
        ),
    ):
        pytest.fail("a concurrently modified input must not be yielded")


def test_path_inside_package_is_rejected_before_it_is_created(tmp_path):
    package = tmp_path / "shareable-package"
    package.mkdir()
    sensitive = package / "results" / "metrics.csv"

    with pytest.raises(ValueError, match="must be outside the shareable package"):
        policy.require_outside_package(package, sensitive, label="output")
    assert not sensitive.parent.exists()


def test_symlink_path_inside_package_is_rejected_even_if_target_is_external(tmp_path):
    package = tmp_path / "shareable-package"
    package.mkdir()
    private = tmp_path / "private-output"
    private.mkdir()
    link = package / "results-link"
    link.symlink_to(private, target_is_directory=True)

    with pytest.raises(ValueError, match="must be outside the shareable package"):
        policy.require_outside_package(package, link / "metrics.csv", label="output")


def test_downloader_rejects_an_explicit_data_directory_inside_the_package():
    spec = importlib.util.spec_from_file_location("gridwise_download_wpuq", PACKAGE_ROOT / "download_wpuq.py")
    assert spec is not None and spec.loader is not None
    downloader = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(downloader)

    with pytest.raises(ValueError, match="must be outside the shareable package"):
        downloader.download_wpuq(data_dir=PACKAGE_ROOT / "data" / "wpuq")


def test_private_writer_refuses_a_symlink_child_without_changing_its_target(tmp_path):
    target = tmp_path / "private-target.txt"
    target.write_text("protected", encoding="utf-8")
    link = tmp_path / "metrics.csv"
    link.symlink_to(target)

    with pytest.raises(ValueError, match="must not be a symbolic link"), policy.open_private_output(
        link, label="metrics output"
    ):
        pass

    assert target.read_text(encoding="utf-8") == "protected"


def test_private_writer_refuses_hardlinked_child_without_truncating_its_target(tmp_path):
    target = tmp_path / "protected.txt"
    target.write_text("protected", encoding="utf-8")
    alias = tmp_path / "package-validation.json"
    alias.hardlink_to(target)

    with pytest.raises(ValueError, match="must not be hard-linked"), policy.open_private_output(
        alias, label="validation metadata"
    ):
        pass

    assert target.read_text(encoding="utf-8") == "protected"


def test_private_writer_rejects_hardlink_created_after_exclusive_open(tmp_path):
    target = tmp_path / "fresh-output.txt"
    alias = tmp_path / "late-alias.txt"

    with pytest.raises(ValueError, match="became hard-linked while being written"), policy.open_private_output(
        target, label="fresh output", exclusive=True
    ) as stream:
        stream.write("private result")
        alias.hardlink_to(target)

    assert alias.read_text(encoding="utf-8") == "private result"


def test_staged_publisher_rejects_hardlink_added_after_writer_close(tmp_path):
    output = tmp_path / "staged-private-output"

    with pytest.raises(ValueError, match="contains a hard-linked file"), policy.staged_output_directory(
        output, label="test output"
    ) as staged:
        result = staged / "result.txt"
        with policy.open_private_output(result, label="result", exclusive=True) as stream:
            stream.write("aggregate")
        (staged / "alias.txt").hardlink_to(result)

    assert not output.exists()
    assert not list(tmp_path.glob(".staged-private-output.stage-*"))


def test_failed_staging_cleanup_unlinks_symlink_swap_without_touching_target(tmp_path):
    target = tmp_path / "protected.txt"
    target.write_text("protected", encoding="utf-8")
    output = tmp_path / "failed-symlink-swap"

    with pytest.raises(RuntimeError, match="simulated failure"), policy.staged_output_directory(
        output, label="test output"
    ) as staged:
        staged.rmdir()
        staged.symlink_to(target)
        raise RuntimeError("simulated failure")

    assert not output.exists()
    assert not output.is_symlink()
    assert target.read_text(encoding="utf-8") == "protected"


@pytest.mark.parametrize("linked_name", ["2019_data_15min.hdf5", "2019_data_15min.hdf5.part"])
def test_downloader_rejects_symlinked_final_and_temporary_files(tmp_path, linked_name):
    spec = importlib.util.spec_from_file_location(
        "gridwise_download_wpuq_symlink", PACKAGE_ROOT / "download_wpuq.py"
    )
    assert spec is not None and spec.loader is not None
    downloader = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(downloader)
    data_dir = tmp_path / "external-data"
    data_dir.mkdir()
    data_dir.chmod(0o700)
    target = tmp_path / "protected.bin"
    target.write_bytes(b"protected")
    (data_dir / linked_name).symlink_to(target)

    def should_not_download(*_args, **_kwargs):
        raise AssertionError("network opener must not be called for a symlinked target")

    with pytest.raises(ValueError, match="must not be a symbolic link"):
        downloader.download_wpuq(data_dir=data_dir, opener=should_not_download)
    assert target.read_bytes() == b"protected"


def test_snapshot_rejects_input_over_limit_before_copying(tmp_path, monkeypatch):
    package = tmp_path / "shareable-package"
    package.mkdir()
    private = tmp_path / "private-input.bin"
    private.write_bytes(b"larger-than-limit")

    def copy_must_not_start(*_args, **_kwargs):
        raise AssertionError("oversized file contents must not be copied")

    monkeypatch.setattr(policy.shutil, "copyfileobj", copy_must_not_start)
    with (
        pytest.raises(ValueError, match="configured 4-byte snapshot limit"),
        policy.snapshot_regular_input(
            private,
            label="private input",
            package_root=package,
            allow_external_hardlinks=True,
            max_bytes=4,
        ),
    ):
        pytest.fail("oversized input must not be yielded")


class _StubDownloadResponse:
    def __init__(self, payload=b"", headers=None):
        self.payload = payload
        self.headers = headers or {}
        self.read_calls = 0

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, _size):
        self.read_calls += 1
        if self.read_calls == 1:
            return self.payload
        return b""


def _load_downloader(module_name):
    spec = importlib.util.spec_from_file_location(module_name, PACKAGE_ROOT / "download_wpuq.py")
    assert spec is not None and spec.loader is not None
    downloader = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(downloader)
    return downloader


def test_downloader_rejects_oversized_content_length_before_reading(tmp_path, monkeypatch):
    downloader = _load_downloader("gridwise_download_wpuq_oversized_header")
    monkeypatch.setattr(downloader, "EXPECTED_BYTES", 3)
    response = _StubDownloadResponse(headers={"Content-Length": "4"})
    data_dir = tmp_path / "private-data"

    with pytest.raises(ValueError, match="Content-Length mismatch"):
        downloader.download_wpuq(
            data_dir=data_dir,
            opener=lambda *_args, **_kwargs: response,
        )

    assert response.read_calls == 0
    assert list(data_dir.iterdir()) == []


@pytest.mark.parametrize("content_length", ["not-a-number", "", "  not-an-integer  "])
def test_downloader_rejects_malformed_content_length_before_reading(tmp_path, monkeypatch, content_length):
    downloader = _load_downloader("gridwise_download_wpuq_malformed_header")
    monkeypatch.setattr(downloader, "EXPECTED_BYTES", 4)
    response = _StubDownloadResponse(
        payload=b"data",
        headers={"Content-Length": content_length},
    )
    data_dir = tmp_path / "private-data"

    with pytest.raises(ValueError, match="not a valid integer"):
        downloader.download_wpuq(
            data_dir=data_dir,
            opener=lambda *_args, **_kwargs: response,
        )

    assert response.read_calls == 0
    assert list(data_dir.iterdir()) == []


def test_downloader_accepts_exact_content_length_and_publishes_verified_file(tmp_path, monkeypatch):
    downloader = _load_downloader("gridwise_download_wpuq_exact_length")
    content = b"verified synthetic payload"
    monkeypatch.setattr(downloader, "EXPECTED_BYTES", len(content))
    monkeypatch.setattr(downloader, "EXPECTED_MD5", hashlib.md5(content).hexdigest())
    monkeypatch.setattr(downloader, "EXPECTED_SHA256", hashlib.sha256(content).hexdigest())
    response = _StubDownloadResponse(
        payload=content,
        headers={"Content-Length": str(len(content))},
    )
    data_dir = tmp_path / "private-data"

    published = downloader.download_wpuq(
        data_dir=data_dir,
        opener=lambda *_args, **_kwargs: response,
    )

    assert published.read_bytes() == content
    assert published.parent == data_dir
    assert response.read_calls == 2
    assert sorted(path.name for path in data_dir.iterdir()) == [downloader.FILENAME]


def test_downloader_rejects_truncated_body_and_removes_partial_file(tmp_path, monkeypatch):
    downloader = _load_downloader("gridwise_download_wpuq_truncated_body")
    expected = b"complete payload"
    monkeypatch.setattr(downloader, "EXPECTED_BYTES", len(expected))
    monkeypatch.setattr(downloader, "EXPECTED_MD5", hashlib.md5(expected).hexdigest())
    monkeypatch.setattr(downloader, "EXPECTED_SHA256", hashlib.sha256(expected).hexdigest())
    response = _StubDownloadResponse(
        payload=expected[:-1],
        headers={"Content-Length": str(len(expected))},
    )
    data_dir = tmp_path / "private-data"

    with pytest.raises(ValueError, match="file size mismatch"):
        downloader.download_wpuq(
            data_dir=data_dir,
            opener=lambda *_args, **_kwargs: response,
        )

    assert response.read_calls == 2
    assert list(data_dir.iterdir()) == []


class _ReadErrorDownloadResponse(_StubDownloadResponse):
    def __init__(self, payload, headers):
        super().__init__(payload=payload, headers=headers)
        self.context_exited = False

    def __exit__(self, *_args):
        self.context_exited = True
        return False

    def read(self, _size):
        self.read_calls += 1
        if self.read_calls == 1:
            return self.payload
        raise OSError("simulated network read failure")


def test_downloader_cleans_partial_file_after_stream_read_error(tmp_path, monkeypatch):
    downloader = _load_downloader("gridwise_download_wpuq_read_error")
    expected = b"complete transfer"
    partial = expected[:5]
    monkeypatch.setattr(downloader, "EXPECTED_BYTES", len(expected))
    response = _ReadErrorDownloadResponse(
        payload=partial,
        headers={"Content-Length": str(len(expected))},
    )
    data_dir = tmp_path / "private-data"

    with pytest.raises(OSError, match="simulated network read failure"):
        downloader.download_wpuq(
            data_dir=data_dir,
            opener=lambda *_args, **_kwargs: response,
        )

    assert response.read_calls == 2
    assert response.context_exited
    assert list(data_dir.iterdir()) == []


def test_downloader_does_not_replace_racing_destination_and_cleans_temporary_file(
    tmp_path, monkeypatch
):
    downloader = _load_downloader("gridwise_download_wpuq_publish_race")
    content = b"verified transfer"
    monkeypatch.setattr(downloader, "EXPECTED_BYTES", len(content))
    monkeypatch.setattr(downloader, "EXPECTED_MD5", hashlib.md5(content).hexdigest())
    monkeypatch.setattr(downloader, "EXPECTED_SHA256", hashlib.sha256(content).hexdigest())
    response = _StubDownloadResponse(
        payload=content,
        headers={"Content-Length": str(len(content))},
    )
    data_dir = tmp_path / "private-data"
    competing_content = b"concurrent destination"
    original_link = downloader.os.link

    def create_competitor_then_link(
        source, target, *, src_dir_fd=None, dst_dir_fd=None, follow_symlinks=True
    ):
        (data_dir / target).write_bytes(competing_content)
        return original_link(
            source,
            target,
            src_dir_fd=src_dir_fd,
            dst_dir_fd=dst_dir_fd,
            follow_symlinks=follow_symlinks,
        )

    monkeypatch.setattr(downloader.os, "link", create_competitor_then_link)
    destination = data_dir / downloader.FILENAME

    with pytest.raises(FileExistsError):
        downloader.download_wpuq(
            data_dir=data_dir,
            opener=lambda *_args, **_kwargs: response,
        )

    assert destination.read_bytes() == competing_content
    assert sorted(path.name for path in data_dir.iterdir()) == [downloader.FILENAME]


def test_downloader_aborts_oversized_chunk_and_removes_partial_file(tmp_path, monkeypatch):
    downloader = _load_downloader("gridwise_download_wpuq_oversized_stream")
    monkeypatch.setattr(downloader, "EXPECTED_BYTES", 3)
    response = _StubDownloadResponse(payload=b"four")
    data_dir = tmp_path / "private-data"

    with pytest.raises(ValueError, match="exceeds the pinned file-size limit"):
        downloader.download_wpuq(
            data_dir=data_dir,
            opener=lambda *_args, **_kwargs: response,
        )

    assert response.read_calls == 1
    assert list(data_dir.iterdir()) == []
