"""Pure tests for custom-column data model: json-path resolver, (de)serialization, filters."""

import pytest

from sigvu.custom_columns import (
    ColumnFilter,
    CustomColumnDef,
    decode_columns,
    encode_columns,
    resolve_json_path,
)


@pytest.mark.parametrize(
    "obj, path, want",
    [
        ({"a": 1}, "a", 1),
        ({"a": {"b": 2}}, "a.b", 2),
        ({"a": [10, 20, 30]}, "a[1]", 20),
        ({"a": [{"b": 7}]}, "a[0].b", 7),
        ({"a": {"b": None}}, "a.b", None),
        ({"a": 1}, "a.b", None),  # descend into non-dict -> None
        ({"a": 1}, "missing", None),
        ({}, "a[0]", None),  # index into missing -> None
        ({"a": "x"}, "a[0]", None),  # index into non-list -> None
    ],
)
def test_resolve_json_path(obj, path, want):
    assert resolve_json_path(obj, path) == want


def test_encode_decode_roundtrip():
    defs = [
        CustomColumnDef(name="SNR", json_path="metrics.snr_db"),
        CustomColumnDef(name="Mode", json_path="tx.mode"),
    ]
    assert decode_columns(encode_columns(defs)) == defs
    assert decode_columns("garbage") == []
    assert decode_columns("") == []


def test_filter_matches_range():
    f = ColumnFilter(kind="range", min=1.0, max=3.0)
    assert f.accepts(2.0)
    assert not f.accepts(0.5)
    assert not f.accepts(None)
    assert not f.accepts("x")
    open_lo = ColumnFilter(kind="range", max=3.0)
    assert open_lo.accepts(-100.0)


def test_filter_matches_values():
    keep = ColumnFilter(kind="values", values={"a", "b"}, exclude=False)
    assert keep.accepts("a") and not keep.accepts("c") and not keep.accepts(None)
    omit = ColumnFilter(kind="values", values={"a"}, exclude=True)
    assert not omit.accepts("a") and omit.accepts("c") and omit.accepts(None)


class TestFilePersistence:
    """sigvu:-namespaced global fields round-trip through save/load."""

    def _load(self, qapp, tmpdir, extra_annots=None):
        from conftest import load_capture  # tests/ has no __init__.py (Rev 2.4)

        return load_capture(
            qapp,
            tmpdir,
            extra_annots
            or [
                {
                    "start_index": 0,
                    "length": 100_000,
                    "core:label": "a",
                    "metrics": {"snr_db": 12.5},
                }
            ],
        )

    def test_defaults_empty(self, qapp, tmpdir):
        lf, _ = self._load(qapp, tmpdir)
        assert lf.custom_columns == []
        assert lf.annotation_display_field is None

    def test_set_custom_columns_marks_unsaved_and_persists(self, qapp, tmpdir):
        from sigvu.custom_columns import CustomColumnDef

        lf, _ = self._load(qapp, tmpdir)
        defs = [CustomColumnDef(name="SNR", json_path="metrics.snr_db")]
        lf.set_custom_columns(defs)
        assert lf.has_unsaved_changes
        assert lf.annotation_display_field is None
        lf.save()
        # reload raw json to confirm namespaced field written
        import json

        meta = json.loads((lf.sigmf_meta_file_path).read_text())
        assert json.loads(meta["global"]["sigvu:custom_columns"]) == [
            {"name": "SNR", "json_path": "metrics.snr_db"}
        ]
        assert {"name": "sigvu", "version": "1.0", "optional": True} in meta["global"][
            "core:extensions"
        ]
        # and a fresh load recovers it
        from sigvu.loaded_file_mgmt import LoadedFilesCollection
        from sigvu.chunkwise_compute import CacheManager
        from pathlib import Path

        lf2 = LoadedFilesCollection(
            cache_manager=CacheManager(base_path=Path(tmpdir) / "cache2")
        ).load_file(lf.sigmf_meta_file_path)
        assert lf2.custom_columns == defs

    def test_set_display_field_persists(self, qapp, tmpdir):
        lf, _ = self._load(qapp, tmpdir)
        lf.set_annotation_display_field("metrics.snr_db")
        lf.save()
        from sigvu.loaded_file_mgmt import LoadedFilesCollection
        from sigvu.chunkwise_compute import CacheManager
        from pathlib import Path

        lf2 = LoadedFilesCollection(
            cache_manager=CacheManager(base_path=Path(tmpdir) / "cache3")
        ).load_file(lf.sigmf_meta_file_path)
        assert lf2.annotation_display_field == "metrics.snr_db"

    def test_bad_json_in_file_degrades_to_empty(self, qapp, tmpdir):
        import json

        lf, _ = self._load(qapp, tmpdir)
        lf._sigmf_file.set_global_field("sigvu:custom_columns", "{{ not json")
        # re-parse via the same accessor used at load time
        lf._custom_columns = lf._parse_custom_columns_from_meta()
        assert lf._custom_columns == []

    def test_get_display_text_falls_back_to_label(self, qapp, tmpdir):
        lf, _ = self._load(qapp, tmpdir)
        ann = list(lf.get_annotations_dict().values())[0]
        assert ann.get_display_text(None) == "a"
        assert ann.get_display_text("metrics.snr_db") == "12.5"
        assert ann.get_display_text("nope.missing") == "a"


class TestROIManagerDisplayField:
    def test_manager_uses_display_field(self, qapp, tmpdir):
        from sigvu.annotation_roi_manager import (
            AnnotationROIManager,
            ROIDimensions,
        )
        import pyqtgraph as pg
        from conftest import load_capture  # tests/ has no __init__.py (Rev 2.4)

        lf, capture_id = load_capture(
            qapp,
            tmpdir,
            [
                {
                    "start_index": 0,
                    "length": 100_000,
                    "core:label": "human",
                    "modulation": {"type": "QPSK"},
                }
            ],
        )
        qapp.app_state.selected_capture_changed.emit(capture_id)
        mgr = AnnotationROIManager(
            plot_widget=pg.PlotWidget(), roi_dimensions=ROIDimensions.TIME_AND_FREQUENCY
        )
        mgr.set_current_capture(capture_id)
        ann = list(lf.get_annotations_dict().values())[0]
        roi = mgr._annotation_rois[ann.annotation_id].roi
        assert roi.label_text == "human"
        lf.set_annotation_display_field("modulation.type")
        mgr.refresh_labels()
        assert roi.label_text == "QPSK"


class TestDisplayFieldReset:
    def test_reset_removes_persisted_field(self, qapp, tmpdir):
        import json

        from pathlib import Path

        from conftest import load_capture
        from sigvu.chunkwise_compute import CacheManager
        from sigvu.loaded_file_mgmt import LoadedFilesCollection

        lf, _ = load_capture(
            qapp,
            tmpdir,
            [
                {
                    "start_index": 0,
                    "length": 100_000,
                    "core:label": "a",
                    "metrics": {"snr_db": 12.5},
                }
            ],
        )
        lf.set_annotation_display_field("metrics.snr_db")
        lf.save()
        meta_path = lf.sigmf_meta_file_path
        with open(meta_path) as f:
            assert json.load(f)["global"]["sigvu:display_field"] == "metrics.snr_db"

        # Reset to label: in-memory clears AND the persisted key must go away,
        # otherwise a save + reload resurrects the old display field.
        lf.set_annotation_display_field(None)
        lf.save()
        with open(meta_path) as f:
            assert "sigvu:display_field" not in json.load(f)["global"]

        lf2 = LoadedFilesCollection(
            cache_manager=CacheManager(base_path=Path(tmpdir) / "cache_reset")
        ).load_file(meta_path)
        assert lf2.annotation_display_field is None


def test_column_filter_substring_kind():
    from sigvu.custom_columns import ColumnFilter

    f = ColumnFilter(kind="substring", substring="abel")
    assert f.accepts("Label A")
    assert not f.accepts("Other")  # RED now: unknown kind fails open (True)
    ci = ColumnFilter(kind="substring", substring="LABEL")
    assert ci.accepts("my label")  # case-insensitive both sides
    assert not ci.accepts(None)  # missing values never match
    num = ColumnFilter(kind="substring", substring="15.0")
    assert num.accepts(15.0)  # matches str(raw value)
    assert not num.accepts(5.0)
    empty = ColumnFilter(kind="substring", substring="")
    assert empty.accepts("anything")  # empty substring == no filtering
