import importlib.util
from pathlib import Path

import numpy as np
import pytest

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
pytest.importorskip("h5py")
import h5py

SPEC = importlib.util.spec_from_file_location(
    "gridwise_wpuq_structure", PACKAGE_ROOT / "scripts" / "validate_wpuq_structure.py"
)
assert SPEC is not None and SPEC.loader is not None
structure = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(structure)


def _create_valid_hdf5(path: Path) -> None:
    dtype = np.dtype([("index", "<i8"), ("P_TOT", "<f8")])
    rows = np.array([(1_570_000_000, 100.0), (1_570_000_900, 101.0)], dtype=dtype)
    with h5py.File(path, "w") as hdf:
        no_pv = hdf.create_group("NO_PV")
        with_pv = hdf.create_group("WITH_PV")
        misc = hdf.create_group("MISC")
        for index in range(4):
            group = misc.create_group(f"synthetic_aux_{index}")
            group.create_dataset("table", data=rows)
        groups = [no_pv, with_pv]
        for number in range(37):
            category = groups[0] if number < 19 else groups[1]
            home = category.create_group(f"SFH{number:03d}")
            for channel in ("HOUSEHOLD", "HEATPUMP"):
                channel_group = home.create_group(channel)
                channel_group.create_dataset("table", data=rows)


def test_valid_synthetic_hdf5_matches_manifest_without_returning_household_names(tmp_path):
    path = tmp_path / "synthetic.h5"
    _create_valid_hdf5(path)

    result = structure.validate_wpuq_hdf5_structure(path)

    assert result == {
        "status": "passed",
        "household_count": 37,
        "households_by_category": {"NO_PV": 19, "WITH_PV": 18},
        "channel_table_counts": {"HOUSEHOLD": 37, "HEATPUMP": 37},
        "excluded_misc_data_table_count": 4,
        "manifest_counts_matched": True,
    }
    assert "SFH000" not in repr(result)


def test_structure_manifest_rejects_duplicate_count_keys(tmp_path):
    manifest = tmp_path / "dataset-manifest.json"
    manifest.write_text(
        '{"selected_file":{"observed_household_count":37,'
        '"observed_household_count":999}}',
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="duplicate JSON object key 'observed_household_count'"):
        structure._expected_counts(manifest)


def test_structure_validator_consumes_guarded_handle_and_rejects_raw_handle(tmp_path):
    path = tmp_path / "synthetic.h5"
    _create_valid_hdf5(path)

    with structure.open_guarded_hdf5_path(path, package_root=PACKAGE_ROOT) as hdf:
        result = structure.validate_wpuq_hdf5_structure(hdf)
        assert result["status"] == "passed"

    with h5py.File(path, "r") as hdf:
        with pytest.raises(TypeError, match="raw h5py.File handles"):
            structure.validate_wpuq_hdf5_structure(hdf)
        assert hdf.id.valid


def test_hdf5_opener_rejects_arbitrary_stream_without_snapshot_provenance():
    from io import BytesIO

    from src.wpuq_io import open_guarded_hdf5_stream

    with pytest.raises(TypeError, match="must come from snapshot_regular_input"), open_guarded_hdf5_stream(
        BytesIO(b"not an HDF5 snapshot")
    ):
        pass


def test_hdf5_opener_accepts_stream_from_guarded_snapshot(tmp_path):
    from scripts.local_artifact_policy import snapshot_regular_input
    from src.wpuq_io import open_guarded_hdf5_stream

    path = tmp_path / "synthetic.h5"
    _create_valid_hdf5(path)
    with snapshot_regular_input(path, label="test HDF5 input") as snapshot, open_guarded_hdf5_stream(
        snapshot
    ) as hdf:
        assert set(hdf.keys()) == {"NO_PV", "WITH_PV", "MISC"}


def test_hdf5_path_opener_rejects_digest_mismatch_before_parsing(tmp_path, monkeypatch):
    from src import wpuq_io

    path = tmp_path / "synthetic.h5"
    _create_valid_hdf5(path)

    def parser_must_not_run():
        raise AssertionError("a mismatched input must be rejected before HDF5 parsing")

    monkeypatch.setattr(wpuq_io, "_h5py_module", parser_must_not_run)
    with pytest.raises(ValueError, match="SHA-256 mismatch"), wpuq_io.open_guarded_hdf5_path(
        path,
        package_root=PACKAGE_ROOT,
        expected_sha256="0" * 64,
    ):
        pass


def test_missing_household_fails_instead_of_returning_partial_structure(tmp_path):
    path = tmp_path / "synthetic.h5"
    _create_valid_hdf5(path)
    with h5py.File(path, "a") as hdf:
        del hdf["NO_PV/SFH000"]

    with pytest.raises(ValueError, match="household count differs from manifest"):
        structure.validate_wpuq_hdf5_structure(path)


def test_missing_channel_fails_explicitly(tmp_path):
    path = tmp_path / "synthetic.h5"
    _create_valid_hdf5(path)
    with h5py.File(path, "a") as hdf:
        del hdf["NO_PV/SFH000/HEATPUMP"]

    with pytest.raises(ValueError, match="channel mismatch"):
        structure.validate_wpuq_hdf5_structure(path)


def test_unknown_category_fails_explicitly(tmp_path):
    path = tmp_path / "synthetic.h5"
    _create_valid_hdf5(path)
    with h5py.File(path, "a") as hdf:
        hdf.create_group("UNKNOWN_CATEGORY")

    with pytest.raises(ValueError, match="category mismatch"):
        structure.validate_wpuq_hdf5_structure(path)


def test_malformed_channel_table_fails_explicitly(tmp_path):
    path = tmp_path / "synthetic.h5"
    _create_valid_hdf5(path)
    with h5py.File(path, "a") as hdf:
        del hdf["NO_PV/SFH000/HOUSEHOLD/table"]

    with pytest.raises(ValueError, match="table is missing or malformed"):
        structure.validate_wpuq_hdf5_structure(path)


def test_unknown_channel_fails_explicitly(tmp_path):
    path = tmp_path / "synthetic.h5"
    _create_valid_hdf5(path)
    with h5py.File(path, "a") as hdf:
        hdf["NO_PV/SFH000"].create_group("UNEXPECTED_CHANNEL")

    with pytest.raises(ValueError, match="channel mismatch"):
        structure.validate_wpuq_hdf5_structure(path)


def test_malformed_household_key_fails_even_when_roster_count_is_unchanged(tmp_path):
    path = tmp_path / "synthetic.h5"
    _create_valid_hdf5(path)
    with h5py.File(path, "a") as hdf:
        hdf["NO_PV"].move("SFH000", "renamed_home")

    with pytest.raises(ValueError, match="expected SFH-number pattern"):
        structure.validate_wpuq_hdf5_structure(path)


@pytest.mark.parametrize("link_kind", ["external", "soft"])
def test_hdf5_input_rejects_links_before_following_them(tmp_path, link_kind):
    path = tmp_path / "synthetic.h5"
    external_target = tmp_path / "outside.h5"
    _create_valid_hdf5(path)
    with h5py.File(external_target, "w") as target:
        target.create_dataset("table", data=np.array([1, 2], dtype="i8"))
    with h5py.File(path, "a") as hdf:
        del hdf["NO_PV/SFH000/HOUSEHOLD/table"]
        if link_kind == "external":
            hdf["NO_PV/SFH000/HOUSEHOLD/table"] = h5py.ExternalLink(str(external_target), "/table")
        else:
            hdf["NO_PV/SFH000/HOUSEHOLD/table"] = h5py.SoftLink("/MISC/synthetic_aux_0/table")

    with pytest.raises(TypeError, match="soft or external link"):
        structure.validate_wpuq_hdf5_structure(path)


def test_hdf5_input_rejects_excessive_decoded_dataset_size(tmp_path):
    from src.wpuq_io import MAX_DATASET_BYTES

    path = tmp_path / "oversized.h5"
    with h5py.File(path, "w") as hdf:
        hdf.create_dataset("oversized", shape=(MAX_DATASET_BYTES // 8 + 1,), dtype="f8", chunks=(1,))

    with pytest.raises(ValueError, match="decoded-size limit"):
        structure.validate_wpuq_hdf5_structure(path)


def test_hdf5_hard_link_cycle_is_rejected(tmp_path):
    path = tmp_path / "synthetic-cycle.h5"
    _create_valid_hdf5(path)
    with h5py.File(path, "a") as hdf:
        hdf["MISC"]["cycle"] = hdf["MISC"]

    with pytest.raises(ValueError, match="group is reachable through multiple in-file hard links"):
        structure.validate_wpuq_hdf5_structure(path)


@pytest.mark.parametrize("storage_kind", ["virtual", "external"])
def test_hdf5_input_rejects_virtual_or_external_dataset_storage(tmp_path, storage_kind):
    path = tmp_path / "external-storage.h5"
    if storage_kind == "virtual":
        layout = h5py.VirtualLayout(shape=(4,), dtype="i4")
        source = h5py.VirtualSource(str(tmp_path / "not-present.h5"), "/source", shape=(4,))
        layout[:] = source[:]
        with h5py.File(path, "w", libver="latest") as hdf:
            hdf.create_virtual_dataset("dataset", layout)
    else:
        external_raw = tmp_path / "external-raw.bin"
        external_raw.write_bytes(b"\0" * 16)
        with h5py.File(path, "w") as hdf:
            hdf.create_dataset(
                "dataset", shape=(4,), dtype="i4", external=[(str(external_raw), 0, 16)]
            )

    with pytest.raises(ValueError, match="external or virtual storage"):
        structure.validate_wpuq_hdf5_structure(path)


@pytest.mark.parametrize(
    "dataset_kind",
    ["vlen_string", "vlen_numeric", "object_reference", "region_reference", "compound_reference"],
)
def test_hdf5_input_rejects_vlen_and_reference_dataset_dtypes(tmp_path, dataset_kind):
    from src import wpuq_io

    path = tmp_path / f"unsafe-{dataset_kind}.h5"
    with h5py.File(path, "w") as hdf:
        target = hdf.create_dataset("target", data=np.arange(4, dtype=np.int32))
        if dataset_kind == "vlen_string":
            hdf.create_dataset(
                "bad",
                data=np.array([b"value"], dtype=object),
                dtype=h5py.special_dtype(vlen=bytes),
            )
        elif dataset_kind == "vlen_numeric":
            values = np.empty(1, dtype=object)
            values[0] = np.array([1, 2], dtype=np.int32)
            hdf.create_dataset("bad", data=values, dtype=h5py.vlen_dtype(np.dtype("int32")))
        elif dataset_kind == "object_reference":
            dataset = hdf.create_dataset("bad", shape=(1,), dtype=h5py.ref_dtype)
            dataset[0] = target.ref
        elif dataset_kind == "region_reference":
            dataset = hdf.create_dataset("bad", shape=(1,), dtype=h5py.regionref_dtype)
            dataset[0] = target.regionref[0:2]
        else:
            dtype = np.dtype([("reference", h5py.ref_dtype)])
            values = np.zeros(1, dtype=dtype)
            values["reference"][0] = target.ref
            hdf.create_dataset("bad", data=values, dtype=dtype)

    with h5py.File(path, "r") as hdf, pytest.raises(
        ValueError, match="variable-length or reference datasets"
    ):
        wpuq_io._validate_hdf5_tree(hdf, h5py)


def test_hdf5_input_rejects_truncated_file_with_bounded_error(tmp_path):
    path = tmp_path / "truncated.h5"
    path.write_bytes(b"\x89HDF\r\n\x1a\n\x00\x00")

    with pytest.raises(ValueError, match="WPuQ HDF5 file could not be read"):
        structure.validate_wpuq_hdf5_structure(path)


def test_hdf5_guard_normalizes_unexpected_tree_parser_errors(tmp_path, monkeypatch):
    from src import wpuq_io

    path = tmp_path / "synthetic.h5"
    _create_valid_hdf5(path)

    def broken_tree_walk(handle, h5py_module):
        raise RuntimeError("corrupt object metadata")

    monkeypatch.setattr(wpuq_io, "_validate_hdf5_tree", broken_tree_walk)
    with pytest.raises(ValueError, match="WPuQ HDF5 file could not be read"):
        structure.validate_wpuq_hdf5_structure(path)


def test_hdf5_input_enforces_total_decoded_dataset_budget(tmp_path, monkeypatch):
    from src import wpuq_io

    monkeypatch.setattr(wpuq_io, "MAX_DATASET_BYTES", 1024)
    monkeypatch.setattr(wpuq_io, "MAX_TOTAL_DATASET_BYTES", 1500)
    path = tmp_path / "over-total-budget.h5"
    with h5py.File(path, "w") as hdf:
        hdf.create_dataset("first", shape=(1000,), dtype="u1")
        hdf.create_dataset("second", shape=(1000,), dtype="u1")

    with pytest.raises(ValueError, match="total decoded-size limit"):
        structure.validate_wpuq_hdf5_structure(path)


def test_hdf5_input_enforces_per_object_attribute_count_budget(tmp_path, monkeypatch):
    from src import wpuq_io

    monkeypatch.setattr(wpuq_io, "MAX_HDF5_ATTRIBUTES_PER_OBJECT", 1)
    path = tmp_path / "over-attribute-count.h5"
    _create_valid_hdf5(path)
    with h5py.File(path, "a") as hdf:
        hdf.attrs["first"] = 1
        hdf.attrs["second"] = 2

    with pytest.raises(ValueError, match="attribute per-object limit"):
        structure.validate_wpuq_hdf5_structure(path)


def test_hdf5_input_enforces_single_attribute_decoded_size_budget(tmp_path, monkeypatch):
    from src import wpuq_io

    monkeypatch.setattr(wpuq_io, "MAX_HDF5_ATTRIBUTE_BYTES", 8)
    path = tmp_path / "oversized-attribute.h5"
    _create_valid_hdf5(path)
    with h5py.File(path, "a") as hdf:
        hdf.attrs["large"] = np.array([1, 2], dtype=np.int64)

    with pytest.raises(ValueError, match="attribute exceeds the .*decoded-size limit"):
        structure.validate_wpuq_hdf5_structure(path)


def test_hdf5_input_enforces_total_attribute_decoded_size_budget(tmp_path, monkeypatch):
    from src import wpuq_io

    monkeypatch.setattr(wpuq_io, "MAX_TOTAL_HDF5_ATTRIBUTE_BYTES", 7)
    path = tmp_path / "over-total-attribute-budget.h5"
    _create_valid_hdf5(path)
    with h5py.File(path, "a") as hdf:
        hdf.attrs["small"] = np.array([1, 2], dtype=np.int32)

    with pytest.raises(ValueError, match="attributes exceed the .*total decoded-size limit"):
        structure.validate_wpuq_hdf5_structure(path)


def test_hdf5_dataset_hardlink_aliases_are_rejected(tmp_path):
    from src import wpuq_io

    path = tmp_path / "dataset-hardlink-alias.h5"
    with h5py.File(path, "w") as hdf:
        dataset = hdf.create_dataset("primary", data=np.array([1], dtype=np.int32))
        dataset.attrs["metadata"] = np.int32(1)
        hdf["alias"] = dataset

    with h5py.File(path, "r") as hdf, pytest.raises(ValueError, match="multiple in-file hard links"):
        wpuq_io._validate_hdf5_tree(hdf, h5py)


def test_hdf5_dataset_alias_between_semantic_channel_paths_is_rejected(tmp_path):
    path = tmp_path / "channel-alias.h5"
    _create_valid_hdf5(path)
    with h5py.File(path, "a") as hdf:
        del hdf["NO_PV/SFH001/HEATPUMP/table"]
        hdf["NO_PV/SFH001/HEATPUMP/table"] = hdf["NO_PV/SFH000/HOUSEHOLD/table"]

    with pytest.raises(ValueError, match="multiple in-file hard links"):
        structure.validate_wpuq_hdf5_structure(path)


def test_hdf5_group_alias_cannot_substitute_for_a_distinct_household(tmp_path):
    path = tmp_path / "household-group-alias.h5"
    _create_valid_hdf5(path)
    with h5py.File(path, "a") as hdf:
        del hdf["NO_PV/SFH000"]
        hdf["NO_PV/SFH000"] = hdf["NO_PV/SFH001"]

    with pytest.raises(ValueError, match="group is reachable through multiple in-file hard links"):
        structure.validate_wpuq_hdf5_structure(path)


@pytest.mark.parametrize(
    ("limit_name", "limit_value", "links"),
    [
        ("MAX_HDF5_LINK_NAME_BYTES", 8, ("x" * 9,)),
        ("MAX_TOTAL_HDF5_LINK_NAME_BYTES", 5, ("abc", "def")),
    ],
)
def test_hdf5_input_bounds_individual_and_total_link_name_bytes(
    tmp_path, monkeypatch, limit_name, limit_value, links
):
    from src import wpuq_io

    path = tmp_path / "oversized-link-names.h5"
    with h5py.File(path, "w") as hdf:
        for name in links:
            hdf.create_dataset(name, data=np.array([1], dtype=np.int8))
    monkeypatch.setattr(wpuq_io, limit_name, limit_value)

    with h5py.File(path, "r") as hdf, pytest.raises(ValueError, match="link.*limit"):
        wpuq_io._validate_hdf5_tree(hdf, h5py)


def test_hdf5_input_rejects_variable_length_attributes(tmp_path):
    path = tmp_path / "variable-length-attribute.h5"
    _create_valid_hdf5(path)
    with h5py.File(path, "a") as hdf:
        hdf.attrs.create("dynamic", np.array(["a", "b"], dtype=h5py.string_dtype()))

    with pytest.raises(ValueError, match="variable-length attributes"):
        structure.validate_wpuq_hdf5_structure(path)


def test_hdf5_does_not_materialize_large_allowlisted_vlen_byte_metadata(tmp_path, monkeypatch):
    from src import wpuq_io

    path = tmp_path / "opaque-vlen-metadata.h5"
    with h5py.File(path, "w") as hdf:
        group = hdf.create_group("metadata")
        group.attrs.create("unit", b"x" * (2 << 20), dtype=h5py.special_dtype(vlen=bytes))

    monkeypatch.setattr(wpuq_io, "MAX_HDF5_ATTRIBUTE_BYTES", 32)
    original_getitem = h5py._hl.attrs.AttributeManager.__getitem__

    def reject_payload_read(self, name):
        if name == "unit":
            raise AssertionError("opaque vlen metadata payload must not be materialized")
        return original_getitem(self, name)

    monkeypatch.setattr(h5py._hl.attrs.AttributeManager, "__getitem__", reject_payload_read)

    with h5py.File(path, "r") as hdf:
        wpuq_io._validate_hdf5_tree(hdf, h5py)


def test_hdf5_rejects_vlen_byte_attribute_array(tmp_path):
    from src import wpuq_io

    path = tmp_path / "vlen-metadata-array.h5"
    with h5py.File(path, "w") as hdf:
        group = hdf.create_group("metadata")
        group.attrs.create(
            "unit",
            np.array([b"Wh", b"kWh"], dtype=object),
            dtype=h5py.special_dtype(vlen=bytes),
        )

    with h5py.File(path, "r") as hdf, pytest.raises(ValueError, match="variable-length attributes"):
        wpuq_io._validate_hdf5_tree(hdf, h5py)


def test_hdf5_rejects_unapproved_vlen_byte_attribute_name(tmp_path):
    from src import wpuq_io

    path = tmp_path / "unapproved-vlen-name.h5"
    with h5py.File(path, "w") as hdf:
        group = hdf.create_group("metadata")
        group.attrs.create("unexpected", b"value", dtype=h5py.special_dtype(vlen=bytes))

    with h5py.File(path, "r") as hdf, pytest.raises(ValueError, match="variable-length attributes"):
        wpuq_io._validate_hdf5_tree(hdf, h5py)


def test_hdf5_input_enforces_object_and_depth_budgets(tmp_path, monkeypatch):
    from src import wpuq_io

    object_path = tmp_path / "over-object-budget.h5"
    monkeypatch.setattr(wpuq_io, "MAX_HDF5_OBJECTS", 3)
    with h5py.File(object_path, "w") as hdf:
        for index in range(4):
            hdf.create_dataset(f"node_{index}", data=np.array([index], dtype="i1"))
    with pytest.raises(ValueError, match="object limit"):
        structure.validate_wpuq_hdf5_structure(object_path)

    depth_path = tmp_path / "over-depth-budget.h5"
    monkeypatch.setattr(wpuq_io, "MAX_HDF5_OBJECTS", 100)
    monkeypatch.setattr(wpuq_io, "MAX_HDF5_DEPTH", 2)
    with h5py.File(depth_path, "w") as hdf:
        group = hdf
        for index in range(4):
            group = group.create_group(f"level_{index}")
    with pytest.raises(ValueError, match="depth limit"):
        structure.validate_wpuq_hdf5_structure(depth_path)


def test_guarded_hdf5_marker_cannot_be_constructed_without_opener_token():
    from src.wpuq_io import GuardedHdf5Input

    with pytest.raises(TypeError, match="only be created by the guarded opener"):
        GuardedHdf5Input(object(), _token=None)
