"""'Annotation to Selection': set the ROI from an annotation's extents.

Inverse of 'Annotation from Selection' (Ctrl+T): here the annotation is the
source and the ROI (AppState time/frequency intervals) is the target.
"""

import pytest


def test_annotation_to_selection_sets_intervals(qapp, tmpdir):
    from test_annotations_table_custom_columns import _table_with_defs

    table, lf = _table_with_defs(qapp, tmpdir)
    app_state = qapp.app_state
    # Stale frequency band from an earlier interaction must be CLEARED for an
    # annotation without frequency bounds (ROI depicts that annotation only).
    app_state.set_frequency_interval((9_000_000.0, 10_000_000.0))
    assert table.annotation_to_selection(1) is True  # RED: AttributeError
    # Row 1: start_index 500_000, length 100_000 @ 1 MHz, capture starts at 0.
    assert app_state._time_interval == pytest.approx((0.5, 0.6))
    assert app_state._frequency_interval is None
    # Invalid row: no-op, leaves the intervals untouched.
    assert table.annotation_to_selection(99) is False
    assert app_state._time_interval == pytest.approx((0.5, 0.6))


def test_annotation_to_selection_uses_frequency_bounds(qapp, tmpdir):
    from conftest import load_capture
    from sigvu.annotations_table import AnnotationsTable

    lf, capture_id = load_capture(
        qapp,
        tmpdir,
        [
            {
                "start_index": 0,
                "length": 100_000,
                "core:label": "f",
                "core:freq_lower_edge": 1_000_000.0,
                "core:freq_upper_edge": 2_000_000.0,
            }
        ],
    )
    qapp.app_state.set_selected_capture(capture_id)
    table = AnnotationsTable()
    # Harness lesson (filter plan Rev 1.1): set_selected_capture early-returns
    # on the same id, so re-emit AFTER the model subscribes.
    qapp.app_state.selected_capture_changed.emit(capture_id)
    assert table.annotation_to_selection(0) is True
    assert qapp.app_state._time_interval == pytest.approx((0.0, 0.1))
    assert qapp.app_state._frequency_interval == pytest.approx(
        (1_000_000.0, 2_000_000.0)
    )
