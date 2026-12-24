"""Table follows the focused time when Lock Times is engaged."""

import pytest
from PyQt6.QtCore import Qt

from conftest import load_capture
from sigvu.annotations_table import AnnotationsModel

ANNOTS = [
    {"start_index": 100_000, "length": 50_000, "core:label": "early"},
    {"start_index": 1_000_000, "length": 50_000, "core:label": "mid"},
    {"start_index": 2_000_000, "length": 50_000, "core:label": "late"},
]


def _model_for(qapp, tmpdir):
    _, capture_id = load_capture(qapp, tmpdir, ANNOTS)
    model = AnnotationsModel()
    qapp.app_state.selected_capture_changed.emit(capture_id)
    return model, capture_id


def test_nearest_annotation_row(qapp, tmpdir):
    model, capture_id = _model_for(qapp, tmpdir)
    # starts at 0.1s, 1.0s, 2.0s (1 MHz sample rate)
    assert model.nearest_annotation_row_to_time(1.05) == 1
    assert model.nearest_annotation_row_to_time(-5.0) == 0
    assert model.nearest_annotation_row_to_time(99.0) == 2


def test_nearest_annotation_row_empty_model(qapp, tmpdir):
    model, _ = _model_for(qapp, tmpdir)
    model._annotation_id_list = []
    assert model.nearest_annotation_row_to_time(1.0) is None


def test_scroll_to_annotation_time_uses_scroll_to(qapp, tmpdir, monkeypatch):
    from sigvu.annotations_table import AnnotationsTable

    calls = []
    _, capture_id = load_capture(qapp, tmpdir, ANNOTS)
    table = AnnotationsTable()
    qapp.app_state.selected_capture_changed.emit(capture_id)
    monkeypatch.setattr(
        table.table, "scrollTo", lambda idx, hint: calls.append((idx.row(), hint))
    )
    table.scroll_to_annotation_time(1.0)  # matches "mid"
    assert calls, "scrollTo must be invoked"
    from PyQt6.QtWidgets import QAbstractItemView

    assert calls[0][1] == QAbstractItemView.ScrollHint.PositionAtTop


def test_row_click_seeks_when_locked(qapp, tmpdir, qtbot):
    from sigvu.annotations_table import AnnotationsTable

    _, capture_id = load_capture(qapp, tmpdir, ANNOTS)
    table = AnnotationsTable()
    qapp.app_state.selected_capture_changed.emit(capture_id)
    app_state = qapp.app_state
    # The real app selects the capture on file load (MainWindow/CapturesPanel);
    # the manual emit above only refreshes the model, so set it for real here --
    # _on_selection_changed reads app_state._selected_capture.
    app_state.set_selected_capture(capture_id)
    app_state.set_lock_times(True)
    try:
        with qtbot.waitSignal(
            app_state.time_view_seek_to_time_requested, timeout=1000
        ) as blocker:
            source_index = table.model.index(1, 0)  # "mid" at 1.0 s
            proxy_index = table.proxy_model.mapFromSource(source_index)
            from PyQt6.QtCore import QItemSelection, QItemSelectionModel

            selection = QItemSelection(proxy_index, proxy_index)
            table.table.selectionModel().select(selection, QItemSelectionModel.Select)
        assert blocker.args[0] == pytest.approx(1.0)
    finally:
        app_state.set_lock_times(False)
