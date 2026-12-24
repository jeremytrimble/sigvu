"""Custom columns surface in the annotations table model."""

import pytest
from PyQt6.QtCore import Qt

from conftest import load_capture  # tests/ has no __init__.py (Rev 2.4)
from sigvu.annotations_table import AnnotationsModel, AnnotationsSortFilterProxyModel
from sigvu.custom_columns import ColumnFilter, CustomColumnDef

ANNOTS = [
    {
        "start_index": 0,
        "length": 100_000,
        "core:label": "a",
        "metrics": {"snr_db": 5.0},
        "tx": {"mode": "FM"},
    },
    {
        "start_index": 500_000,
        "length": 100_000,
        "core:label": "b",
        "metrics": {"snr_db": 15.0},
        "tx": {"mode": "AM"},
    },
    {"start_index": 1_000_000, "length": 100_000, "core:label": "c"},  # missing fields
]
DEFS = [
    CustomColumnDef(name="SNR", json_path="metrics.snr_db"),
    CustomColumnDef(name="Mode", json_path="tx.mode"),
]


def _model(qapp, tmpdir, defs=None):
    lf, capture_id = load_capture(qapp, tmpdir, ANNOTS)
    if defs:
        lf.set_custom_columns(defs)
    model = AnnotationsModel()
    qapp.app_state.selected_capture_changed.emit(capture_id)
    if defs:
        model.set_custom_columns(defs)
    return model


def test_custom_columns_extend_header_and_count(qapp, tmpdir):
    model = _model(qapp, tmpdir, DEFS)
    assert model.columnCount(None) == 11  # 9 base + 2 custom
    names = [
        model.headerData(i, Qt.Orientation.Horizontal, Qt.ItemDataRole.DisplayRole)
        for i in range(11)
    ]
    assert names[9:] == ["SNR", "Mode"]


def test_custom_column_display_and_user_roles(qapp, tmpdir):
    model = _model(qapp, tmpdir, DEFS)
    # row 0: SNR=5.0 (float), Mode="FM"
    snr_disp = model.data(model.index(0, 9), Qt.ItemDataRole.DisplayRole)
    assert "5" in snr_disp
    assert model.data(model.index(0, 9), Qt.ItemDataRole.UserRole) == 5.0
    assert model.data(model.index(0, 10), Qt.ItemDataRole.UserRole) == "FM"
    # row 2 has neither field
    assert model.data(model.index(2, 9), Qt.ItemDataRole.DisplayRole) == "--"
    assert model.data(model.index(2, 9), Qt.ItemDataRole.UserRole) is None


def test_filter_range_and_values_on_custom_columns(qapp, tmpdir):
    model = _model(qapp, tmpdir, DEFS)
    proxy = AnnotationsSortFilterProxyModel()
    proxy.setSourceModel(model)
    proxy.setSortRole(Qt.ItemDataRole.UserRole)
    assert proxy.rowCount() == 3
    proxy.set_column_filter(9, ColumnFilter(kind="range", min=10.0))
    assert proxy.rowCount() == 1  # only SNR=15 row survives
    proxy.clear_column_filters()
    proxy.set_column_filter(
        10, ColumnFilter(kind="values", values={"AM"}, exclude=True)
    )
    assert proxy.rowCount() == 2  # hides the AM row, keeps rows with missing mode


def test_recent_column_added_via_loaded_file_update(qapp, tmpdir):
    from sigvu.custom_column_dialogs import save_recent_column, load_recent_columns

    model = _model(qapp, tmpdir, DEFS)
    save_recent_column(CustomColumnDef(name="Extra", json_path="metrics.extra"))
    lf = qapp.app_state._loaded_files.loaded_file_dict[
        list(qapp.app_state._loaded_files.loaded_file_dict)[0]
    ]
    lf.set_custom_columns(model.custom_columns() + load_recent_columns()[:1])
    # sigvu_view_config_changed reflowed the model (connected in AnnotationsTable.__init__
    # is NOT exercised here; assert on the source of truth instead):
    assert lf.custom_columns[-1].name == "Extra"
