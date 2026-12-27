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


def _table_with_defs(qapp, tmpdir, defs=None):
    """Load a capture, select it, build an AnnotationsTable; optionally add
    custom columns through the LoadedFile (the real user path — reflows the
    table model via sigvu_view_config_changed)."""
    from sigvu.annotations_table import AnnotationsTable

    lf, capture_id = load_capture(qapp, tmpdir, ANNOTS)
    # conftest.load_capture swaps in a fresh LoadedFilesCollection without
    # re-wiring the view-config callback (AppState.__init__ does this in the
    # real app, app_state.py:216); without it the reflow never reaches the
    # table model.
    lf._parent_loaded_files.set_sigvu_view_config_changed_callback(
        qapp.app_state._on_sigvu_view_config_changed
    )
    qapp.app_state.set_selected_capture(capture_id)
    table = AnnotationsTable()
    # set_selected_capture above fired before the table's model subscribed
    # (re-calling it with the same id early-returns), so re-emit now that the
    # model exists to populate rows — same pattern as
    # test_annotations_table_sorting.py ("create model before emitting").
    qapp.app_state.selected_capture_changed.emit(capture_id)
    if defs:
        lf.set_custom_columns(list(defs))
        assert [c.name for c in table.model.custom_columns()] == [c.name for c in defs]
    return table, lf


def test_display_text_action_checkable_and_checked_state(qapp, tmpdir):
    table, lf = _table_with_defs(qapp, tmpdir, DEFS)
    lf.set_annotation_display_field("metrics.snr_db")
    # Column 9 == "SNR" custom column == the active display field.
    _, actions = table._build_header_menu(9, lf)
    disp = actions["display"]
    assert disp.isCheckable()
    assert disp.isChecked() is True
    assert disp.data() == ("display", "metrics.snr_db", True)
    # Column 10 == "Mode": not the display field.
    _, actions2 = table._build_header_menu(10, lf)
    assert actions2["display"].isChecked() is False
    assert actions2["display"].data() == ("display", "tx.mode", False)


def test_display_text_toggle_data_drives_reset(qapp, tmpdir):
    # The click handler inverts the PRE-CLICK checked state carried in the
    # action data: checked -> None (back to label), unchecked -> the path.
    table, lf = _table_with_defs(qapp, tmpdir, DEFS)
    lf.set_annotation_display_field("metrics.snr_db")
    _, actions = table._build_header_menu(9, lf)
    _, path, was = actions["display"].data()
    lf.set_annotation_display_field(None if was else path)
    assert lf.annotation_display_field is None
    # Re-opening the menu now shows it unchecked; clicking sets it again.
    _, actions = table._build_header_menu(9, lf)
    _, path, was = actions["display"].data()
    assert was is False
    lf.set_annotation_display_field(None if was else path)
    assert lf.annotation_display_field == "metrics.snr_db"


def test_recent_menu_on_base_column_and_renamed(qapp, tmpdir):
    from PyQt6.QtCore import QSettings

    from sigvu.custom_column_dialogs import save_recent_column
    from sigvu.ui_constants import SETTINGS_ORGANIZATION, SETTINGS_APPLICATION

    settings = QSettings(SETTINGS_ORGANIZATION, SETTINGS_APPLICATION)
    settings.remove("recentCustomColumns")
    try:
        save_recent_column(CustomColumnDef(name="SNR", json_path="metrics.snr_db"))
        table, lf = _table_with_defs(qapp, tmpdir)  # NO custom columns yet
        # Column 3 is the base "Label" column.
        menu, actions = table._build_header_menu(3, lf)
        texts = [a.text() for a in menu.actions()]
        assert "Add Custom Column…" in texts
        assert "Filter…" in texts
        assert "Recent Custom Columns" in texts  # visible BEFORE any custom column
        assert "Recent Columns" not in texts  # old title gone
        recent = next(a for a in menu.actions() if a.text() == "Recent Custom Columns")
        titles = [x.text() for x in recent.menu().actions()]
        assert any("SNR" in t and "metrics.snr_db" in t for t in titles)
    finally:
        settings.remove("recentCustomColumns")


def test_no_recent_submenu_when_empty(qapp, tmpdir):
    from PyQt6.QtCore import QSettings

    from sigvu.ui_constants import SETTINGS_ORGANIZATION, SETTINGS_APPLICATION

    settings = QSettings(SETTINGS_ORGANIZATION, SETTINGS_APPLICATION)
    settings.remove("recentCustomColumns")
    try:
        table, lf = _table_with_defs(qapp, tmpdir, DEFS)  # custom cols exist
        _, actions = table._build_header_menu(9, lf)
        assert "recent_menu" not in actions  # empty recents -> no submenu at all
    finally:
        settings.remove("recentCustomColumns")


def test_filter_substring_via_proxy_and_has_filters(qapp, tmpdir):
    model = _model(qapp, tmpdir, DEFS)
    proxy = AnnotationsSortFilterProxyModel()
    proxy.setSourceModel(model)
    assert proxy.rowCount() == 3
    assert not proxy.has_filters  # RED now: property missing
    # "m" (case-insensitive) is in "FM" (row 0) and "AM" (row 1);
    # the missing-mode row (None) never matches.
    proxy.set_column_filter(10, ColumnFilter(kind="substring", substring="m"))
    assert proxy.rowCount() == 2
    assert proxy.has_filters
    proxy.set_column_filter(9, ColumnFilter(kind="range", min=10.0))
    assert proxy.rowCount() == 1  # only SNR=15 row (AM) survives both
    proxy.clear_column_filters()
    assert not proxy.has_filters
    assert proxy.rowCount() == 3


def test_clear_all_filters_and_header_menu_entry(qapp, tmpdir):
    table, lf = _table_with_defs(qapp, tmpdir, DEFS)
    table.proxy_model.set_column_filter(9, ColumnFilter(kind="range", min=10.0))
    table.proxy_model.set_column_filter(10, ColumnFilter(kind="values", values={"FM"}))
    assert table.proxy_model.rowCount() == 0  # SNR>=10 AND Mode==FM unsatisfiable
    _, actions = table._build_header_menu(9, lf)
    assert "clear_all" in actions  # RED now
    assert actions["clear_all"].isEnabled()  # filters active
    table.clear_all_filters()
    assert table.proxy_model.rowCount() == 3
    _, actions = table._build_header_menu(9, lf)
    assert not actions["clear_all"].isEnabled()  # nothing to clear


def test_filter_counts_changed_signal(qapp, tmpdir):
    table, lf = _table_with_defs(qapp, tmpdir, DEFS)
    emissions = []
    table.filter_counts_changed.connect(  # RED now: AttributeError
        lambda s, t: emissions.append((s, t))
    )
    table.proxy_model.set_column_filter(9, ColumnFilter(kind="range", min=10.0))
    assert (1, 3) in emissions
    table.clear_all_filters()
    assert emissions[-1] == (3, 3)
