"""Tests for AppState lock-times state and pure sync decision function."""

import pytest

from sigvu.app_state import AppState, compute_lock_scroll_target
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


@pytest.mark.parametrize(
    "focus, lo, hi, want",
    [
        (5.0, 0.0, 10.0, None),  # already visible -> don't move
        (
            -1.0,
            0.0,
            10.0,
            (-1.2, 8.8),
        ),  # left of window -> shift left by distance + 2% margin
        (11.0, 0.0, 10.0, (1.2, 11.2)),  # right -> shift right
    ],
)
def test_compute_lock_scroll_target(focus, lo, hi, want):
    got = compute_lock_scroll_target(focus, (lo, hi))
    if want is None:
        assert got is None
    else:
        assert got == pytest.approx(want)


def _make_app_with_state(qapp):
    if not hasattr(qapp, "app_state"):
        from PyQt6.QtCore import QThreadPool

        qapp.app_state = AppState(parent=qapp)
    if not hasattr(qapp, "thread_pool"):
        from PyQt6.QtCore import QThreadPool

        qapp.thread_pool = QThreadPool()
        qapp.thread_pool.setMaxThreadCount(4)
    return qapp


def test_time_view_ensure_time_visible_keeps_zoom(qapp):
    _make_app_with_state(qapp)
    from sigvu.time_view import TimeView

    tv = TimeView()
    tv._selected_capture_id = None  # ensure_time_visible must not need data
    tv._time_plot.setXRange(10.0, 12.0, padding=0)

    tv.ensure_time_visible(11.0)  # already visible -> untouched
    xr, _ = tv._time_plot.viewRange()
    assert xr == pytest.approx((10.0, 12.0))

    tv.ensure_time_visible(25.0)  # far right -> same width, shifted
    xr, _ = tv._time_plot.viewRange()
    assert xr[1] - xr[0] == pytest.approx(2.0)
    assert xr[0] < 25.0 < xr[1]


def test_waterfall_ensure_time_visible_keeps_zoom(qapp):
    _make_app_with_state(qapp)
    from sigvu.waterfall_view import WaterfallView

    wf = WaterfallView()
    wf._current_capture_id = None
    wf._waterfall.setYRange(10.0, 12.0, padding=0)

    wf.ensure_time_visible(11.0)
    _, yr = wf._waterfall.viewRange()
    assert yr == pytest.approx((10.0, 12.0))

    wf.ensure_time_visible(-5.0)
    _, yr = wf._waterfall.viewRange()
    assert yr[1] - yr[0] == pytest.approx(2.0)
    assert yr[0] < -5.0 < yr[1]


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


def test_lock_on_adopts_time_view_range(qapp):
    w, settings = _make_locked_main_window(qapp)
    try:
        app_state = qapp.app_state
        app_state.set_lock_times(False)
        w.time_view.set_time_range(3.0, 8.0)
        w.waterfall_view.set_time_range(100.0, 105.0)
        app_state.set_lock_times(True)
        assert w.waterfall_view.get_time_range() == pytest.approx((3.0, 8.0))
        assert w.time_view.get_time_range() == pytest.approx((3.0, 8.0))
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
