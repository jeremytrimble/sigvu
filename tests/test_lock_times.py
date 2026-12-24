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
