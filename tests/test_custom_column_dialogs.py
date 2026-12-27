"""Dialog + recents-profile behavior for custom columns (no file-menu driving)."""

import pytest
from sigvu.custom_column_dialogs import AddCustomColumnDialog, ColumnFilterDialog
from sigvu.custom_columns import CustomColumnDef


def test_add_dialog_reads_fields(qtbot):
    d = AddCustomColumnDialog(name="SNR", json_path="metrics.snr_db")
    d.name_edit.setText("SNR")
    d.path_edit.setText("metrics.snr_db")
    d._on_accept()
    assert d.result_def == CustomColumnDef(name="SNR", json_path="metrics.snr_db")


def test_add_dialog_rejects_blank(qtbot):
    d = AddCustomColumnDialog()
    d.name_edit.setText("")
    d.path_edit.setText("x")
    d._on_accept()
    assert d.result_def is None


def test_recents_roundtrip(qapp):
    from sigvu.custom_column_dialogs import load_recent_columns, save_recent_column
    from PyQt6.QtCore import QSettings
    from sigvu.ui_constants import SETTINGS_ORGANIZATION, SETTINGS_APPLICATION

    settings = QSettings(SETTINGS_ORGANIZATION, SETTINGS_APPLICATION)
    settings.remove("recentCustomColumns")
    try:
        save_recent_column(CustomColumnDef(name="A", json_path="a"))
        save_recent_column(CustomColumnDef(name="B", json_path="b"))
        recents = load_recent_columns()
        assert recents[0].name == "B"  # most-recent first
        assert {c.name for c in recents} == {"A", "B"}
    finally:
        settings.remove("recentCustomColumns")


def test_filter_dialog_number_detection(qtbot):
    d = ColumnFilterDialog("SNR", value_samples=[1.0, 2.0, 3.5])
    assert d.is_numeric
    d.min_edit.setText("2")
    d.max_edit.setText("3")
    d._on_accept()
    assert d.result_filter is not None
    assert d.result_filter.kind == "range"
    assert (d.result_filter.min, d.result_filter.max) == (2.0, 3.0)


def test_filter_dialog_nominal_values(qtbot):
    d = ColumnFilterDialog("Mode", value_samples=["FM", "AM", "AM", None])
    assert not d.is_numeric
    d._on_accept()  # nothing checked -> values kept == all values pre-checked
    assert d.result_filter.kind == "values"
    assert d.result_filter.values == {"FM", "AM"}


def test_annotations_menu_add_custom_column(qapp, tmpdir, monkeypatch):
    from PyQt6.QtCore import QSettings as _QS

    from conftest import load_capture
    from sigvu.main import MainWindow
    from sigvu.ui_constants import SETTINGS_APPLICATION, SETTINGS_ORGANIZATION
    from test_lock_times import _make_app_with_state

    _make_app_with_state(qapp)
    lf, capture_id = load_capture(
        qapp, tmpdir, [{"start_index": 0, "length": 100_000, "core:label": "a"}]
    )
    qapp.app_state.set_selected_capture(capture_id)

    class FakeDialog:
        def __init__(self, parent=None, name="", json_path=""):
            self.result_def = CustomColumnDef(name="SNR", json_path="metrics.snr_db")

        def exec(self):
            return 1

    # prompt_add_custom_column imports the dialog lazily at call time, so
    # patching the module attribute is picked up.
    monkeypatch.setattr("sigvu.custom_column_dialogs.AddCustomColumnDialog", FakeDialog)
    settings = _QS(SETTINGS_ORGANIZATION, SETTINGS_APPLICATION)
    settings.clear()
    w = MainWindow()
    try:
        ann_menu = next(
            m.menu() for m in w.menuBar().actions() if m.text() == "&Annotations"
        )
        act = next(a for a in ann_menu.actions() if a.text() == "Add Custom Column…")
        act.trigger()
        assert [c.name for c in lf.custom_columns] == ["SNR"]
        # (Rev 2) act.trigger() marks the file unsaved; w.close() would then
        # open the MODAL unsaved-changes QMessageBox (main.py closeEvent ->
        # AppState.check_unsaved_changes_and_prompt), which blocks forever in
        # a headless process. Save first -- this also proves the column
        # survives a save.
        lf.save()
    finally:
        w.close()
        w.deleteLater()
        # Flush deferred Qt deletion: each leaked MainWindow keeps its
        # pyqtgraph ViewBox/QMenu native objects alive, and offscreen Qt
        # segfaults intermittently when yet another MainWindow is built
        # after enough accumulation (observed in
        # test_sigmf_loading_performance's own fixture's SpecanView init).
        qapp.processEvents()
        settings.clear()


def test_dialog_numeric_type_options(qtbot):
    d = ColumnFilterDialog("SNR", [5.0, 15.0, None])
    kinds = [d.type_combo.itemText(i) for i in range(d.type_combo.count())]
    assert kinds == ["Numeric Range", "Substring Match"]
    assert d.stack.currentWidget() is d._pages["range"]  # default


def test_dialog_categorical_type_options(qtbot):
    d = ColumnFilterDialog("Mode", ["FM", "AM"])
    kinds = [d.type_combo.itemText(i) for i in range(d.type_combo.count())]
    assert kinds == ["Checkboxes", "Substring Match"]
    assert d.stack.currentWidget() is d._pages["values"]  # default


def test_dialog_select_all_none_buttons(qtbot):
    from PyQt6.QtCore import Qt
    from PyQt6.QtWidgets import QPushButton

    d = ColumnFilterDialog("Mode", ["FM", "AM", "PM"])
    buttons = {b.text(): b for b in d.findChildren(QPushButton)}
    assert {"Select All", "Select None"} <= set(buttons)
    buttons["Select None"].click()
    assert all(
        d.value_list.item(i).checkState() != Qt.CheckState.Checked
        for i in range(d.value_list.count())
    )
    buttons["Select All"].click()
    assert all(
        d.value_list.item(i).checkState() == Qt.CheckState.Checked
        for i in range(d.value_list.count())
    )


def test_dialog_accept_substring(qtbot):
    from sigvu.custom_columns import ColumnFilter

    d = ColumnFilterDialog("Mode", ["FM", "AM"])
    d.type_combo.setCurrentText("Substring Match")
    d.substring_edit.setText("am")
    d._on_accept()
    assert d.result_filter == ColumnFilter(kind="substring", substring="am")


def test_dialog_empty_substring_clears_filter(qtbot):
    d = ColumnFilterDialog("Mode", ["FM", "AM"])
    d.type_combo.setCurrentText("Substring Match")
    d.substring_edit.setText("")
    d._on_accept()
    assert d.result_filter is None
    assert d.result() == 1  # accepted so the caller pops the filter


def test_dialog_range_regression(qtbot):
    from sigvu.custom_columns import ColumnFilter

    d = ColumnFilterDialog("SNR", [5.0, 15.0])
    d.min_edit.setText("10")
    d._on_accept()
    assert d.result_filter == ColumnFilter(kind="range", min=10.0, max=None)


def test_annotations_menu_clear_all_filters(qapp, tmpdir):
    from PyQt6.QtCore import QSettings as _QS

    from conftest import load_capture
    from sigvu.custom_columns import ColumnFilter
    from sigvu.main import MainWindow
    from sigvu.ui_constants import SETTINGS_APPLICATION, SETTINGS_ORGANIZATION
    from test_lock_times import _make_app_with_state

    _make_app_with_state(qapp)
    lf, capture_id = load_capture(
        qapp,
        tmpdir,
        [
            {"start_index": 0, "length": 100_000, "core:label": "a"},
            {"start_index": 500_000, "length": 100_000, "core:label": "b"},
            {"start_index": 1_000_000, "length": 100_000, "core:label": "c"},
        ],
    )
    qapp.app_state.set_selected_capture(capture_id)
    settings = _QS(SETTINGS_ORGANIZATION, SETTINGS_APPLICATION)
    settings.clear()
    w = MainWindow()
    try:
        # set_selected_capture fired before the table's model subscribed
        # (same id re-call early-returns); re-emit so rows exist, per the
        # "create model before emitting" pattern in test_lock_times et al.
        qapp.app_state.selected_capture_changed.emit(capture_id)
        proxy = w.annotation_table.proxy_model
        # Base "Label" column is 1 (Visible=0, Label=1; col 3 is End Time).
        proxy.set_column_filter(1, ColumnFilter(kind="values", values={"a"}))
        assert proxy.rowCount() == 1
        ann_menu = next(
            m.menu() for m in w.menuBar().actions() if m.text() == "&Annotations"
        )
        act = next(
            a for a in ann_menu.actions() if a.text() == "Clear All Filters"
        )  # RED now: StopIteration
        act.trigger()
        assert proxy.rowCount() == 3
        assert not proxy.has_filters
        lf.save()  # see Rev-2 note in add_custom_column test: save before close
    finally:
        w.close()
        w.deleteLater()
        qapp.processEvents()
        settings.clear()


def test_annotations_dock_title_shows_filtered_counts(qapp, tmpdir):
    from PyQt6.QtCore import QSettings as _QS

    from conftest import load_capture
    from sigvu.custom_columns import ColumnFilter
    from sigvu.main import MainWindow
    from sigvu.ui_constants import SETTINGS_APPLICATION, SETTINGS_ORGANIZATION
    from test_lock_times import _make_app_with_state

    _make_app_with_state(qapp)
    lf, capture_id = load_capture(
        qapp,
        tmpdir,
        [
            {"start_index": 0, "length": 100_000, "core:label": "a"},
            {"start_index": 500_000, "length": 100_000, "core:label": "b"},
            {"start_index": 1_000_000, "length": 100_000, "core:label": "c"},
        ],
    )
    qapp.app_state.set_selected_capture(capture_id)
    settings = _QS(SETTINGS_ORGANIZATION, SETTINGS_APPLICATION)
    settings.clear()
    w = MainWindow()
    try:
        # Re-emit so the table's model (subscribed after set_selected_capture)
        # has rows — same pattern as test_annotations_menu_clear_all_filters.
        qapp.app_state.selected_capture_changed.emit(capture_id)
        assert w.annotation_dock.windowTitle() == "Annotations (3)"  # existing
        proxy = w.annotation_table.proxy_model
        # Base "Label" column is 1 (Visible=0, Label=1; col 3 is End Time).
        proxy.set_column_filter(1, ColumnFilter(kind="values", values={"a"}))
        assert (
            w.annotation_dock.windowTitle() == "Annotations (1 of 3 shown)"
        )  # RED now: stays "Annotations (3)"
        proxy.clear_column_filters()
        assert w.annotation_dock.windowTitle() == "Annotations (3)"
        lf.save()
    finally:
        w.close()
        w.deleteLater()
        qapp.processEvents()
        settings.clear()
