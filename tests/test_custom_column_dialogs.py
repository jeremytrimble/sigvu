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
