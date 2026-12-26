"""Tests for AppState lock-times state and pure sync decision function."""

import pytest

from sigvu.app_state import AppState
from sigvu.ui_constants import (
    SETTINGS_ORGANIZATION,
    SETTINGS_APPLICATION,
)  # used by Task 2.3's QSettings cleanup


@pytest.fixture
def qapp():
    from PyQt6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    yield app


@pytest.fixture
def app_state(qapp):
    yield AppState(parent=qapp)


def test_lock_times_defaults_on_and_never_persisted(qapp):
    # A fresh AppState == a fresh app launch: Lock Times must be ON.
    # Toggling off must NOT survive to the next "launch" (no persistence by design).
    st1 = AppState(parent=qapp)
    assert st1.get_lock_times() is True
    st1.set_lock_times(False)
    assert st1.get_lock_times() is False
    st2 = AppState(parent=qapp)
    assert st2.get_lock_times() is True


def test_set_lock_times_emits_only_on_change(app_state, qtbot):
    fired = []
    app_state.lock_times_changed.connect(lambda en: fired.append(en))
    app_state.set_lock_times(True)  # already True (default) -> no emit
    assert fired == []
    with qtbot.waitSignal(app_state.lock_times_changed, timeout=1000) as blocker:
        app_state.set_lock_times(False)
    assert blocker.args == [False]
    with qtbot.waitSignal(app_state.lock_times_changed, timeout=1000) as blocker:
        app_state.set_lock_times(True)
    assert blocker.args == [True]


def _make_app_with_state(qapp):
    if not hasattr(qapp, "app_state"):
        from PyQt6.QtCore import QThreadPool

        qapp.app_state = AppState(parent=qapp)
    if not hasattr(qapp, "thread_pool"):
        from PyQt6.QtCore import QThreadPool

        qapp.thread_pool = QThreadPool()
        qapp.thread_pool.setMaxThreadCount(4)
    return qapp


def test_time_view_get_set_time_range_roundtrip(qapp):
    _make_app_with_state(qapp)
    from sigvu.time_view import TimeView

    tv = TimeView()
    tv.set_time_range(48.0, 52.0)
    assert tv.get_time_range() == pytest.approx((48.0, 52.0))


def test_waterfall_get_set_time_range_roundtrip(qapp):
    _make_app_with_state(qapp)
    from sigvu.waterfall_view import WaterfallView

    wf = WaterfallView()
    wf.set_time_range(10.0, 14.0)
    assert wf.get_time_range() == pytest.approx((10.0, 14.0))


def _make_locked_main_window(qapp):
    _make_app_with_state(qapp)
    from PyQt6.QtCore import QSettings as _QS
    from sigvu.main import MainWindow

    settings = _QS(SETTINGS_ORGANIZATION, SETTINGS_APPLICATION)
    settings.clear()
    w = MainWindow()
    qapp.app_state.set_lock_times(True)
    return w, settings


def test_lock_mirrors_time_view_range_onto_waterfall(qapp):
    w, settings = _make_locked_main_window(qapp)
    try:
        w.time_view.set_time_range(48.0, 52.0)
        assert w.waterfall_view.get_time_range() == pytest.approx((48.0, 52.0))
    finally:
        w.close()
        settings.clear()


def test_lock_mirrors_waterfall_range_onto_time_view(qapp):
    w, settings = _make_locked_main_window(qapp)
    try:
        w.waterfall_view.set_time_range(10.0, 14.0)
        assert w.time_view.get_time_range() == pytest.approx((10.0, 14.0))
    finally:
        w.close()
        settings.clear()


def test_relock_adopts_last_moved_time_view_range(qapp):
    w, settings = _make_locked_main_window(qapp)
    try:
        app_state = qapp.app_state
        app_state.set_lock_times(False)
        w.waterfall_view.set_time_range(100.0, 105.0)  # moved first
        w.time_view.set_time_range(3.0, 8.0)  # moved most recently
        app_state.set_lock_times(True)
        assert w.time_view.get_time_range() == pytest.approx((3.0, 8.0))
        assert w.waterfall_view.get_time_range() == pytest.approx((3.0, 8.0))
    finally:
        w.close()
        settings.clear()


def test_relock_adopts_last_moved_waterfall_range(qapp):
    w, settings = _make_locked_main_window(qapp)
    try:
        app_state = qapp.app_state
        app_state.set_lock_times(False)
        w.time_view.set_time_range(3.0, 8.0)  # moved first
        w.waterfall_view.set_time_range(100.0, 105.0)  # moved most recently
        app_state.set_lock_times(True)
        assert w.time_view.get_time_range() == pytest.approx((100.0, 105.0))
        assert w.waterfall_view.get_time_range() == pytest.approx((100.0, 105.0))
    finally:
        w.close()
        settings.clear()


def test_capture_selection_sets_equal_time_ranges(qapp, tmpdir):
    from PyQt6.QtCore import QSettings as _QS

    from conftest import load_capture
    from sigvu.main import MainWindow

    _make_app_with_state(qapp)
    settings = _QS(SETTINGS_ORGANIZATION, SETTINGS_APPLICATION)
    settings.clear()
    lf, capture_id = load_capture(
        qapp, tmpdir, [{"start_index": 0, "length": 100_000, "core:label": "a"}]
    )
    w = MainWindow()
    try:
        qapp.app_state.set_lock_times(True)
        qapp.app_state.set_selected_capture(capture_id)
        tv = w.time_view.get_time_range()
        wf = w.waterfall_view.get_time_range()
        assert tv == pytest.approx(wf)  # lock ON: identical ranges
        # The adopted range must be the Time view's initial one: 100_000
        # samples at 1 MHz = (0.0, 0.1) s -- NOT the waterfall's own
        # 1000-frame initial span.
        assert tv == pytest.approx((0.0, 0.1))
    finally:
        w.close()
        settings.clear()


def test_lock_mirror_respects_waterfall_zoom_limit(qapp):
    w, settings = _make_locked_main_window(qapp)
    try:
        w.waterfall_view._waterfall.setLimits(maxYRange=1.0)
        w.time_view.set_time_range(10.0, 20.0)
        wf = w.waterfall_view.get_time_range()
        tv = w.time_view.get_time_range()
        assert wf[1] - wf[0] == pytest.approx(1.0)
        assert tv == pytest.approx(wf)  # lock invariant: identical ranges
    finally:
        w.close()
        settings.clear()


def test_main_window_no_sync_when_unlocked(qapp):
    _make_app_with_state(qapp)
    from PyQt6.QtCore import QSettings as _QS
    from sigvu.main import MainWindow

    app_state = qapp.app_state
    settings = _QS(SETTINGS_ORGANIZATION, SETTINGS_APPLICATION)
    settings.clear()
    w = MainWindow()
    try:
        app_state.set_lock_times(False)
        app_state.set_cursor_time(50.0)
        _, yr_before = w.waterfall_view._waterfall.viewRange()
        w.time_view._time_plot.setXRange(48.0, 52.0, padding=0)
        _, yr_after = w.waterfall_view._waterfall.viewRange()
        assert yr_after == pytest.approx(yr_before)
    finally:
        w.close()
        settings.clear()
