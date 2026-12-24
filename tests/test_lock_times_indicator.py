"""Clock-padlock time-lock status indicator."""

from sigvu.lock_times_indicator import LockTimesIndicator, make_lock_times_icon


def test_icon_nonnull_and_states_visually_differ(qapp):
    locked = make_lock_times_icon(True).pixmap(16, 16)
    unlocked = make_lock_times_icon(False).pixmap(16, 16)
    assert not locked.isNull()
    assert not unlocked.isNull()
    assert locked.toImage() != unlocked.toImage()


def test_click_toggles_app_state(qapp):
    ind = LockTimesIndicator(qapp.app_state)
    assert qapp.app_state.get_lock_times() is True  # default ON (never persisted)
    ind.click()
    assert qapp.app_state.get_lock_times() is False
    ind.click()
    assert qapp.app_state.get_lock_times() is True


def test_tooltip_follows_state(qapp):
    ind = LockTimesIndicator(qapp.app_state)
    assert "On" in ind.toolTip()
    qapp.app_state.set_lock_times(False)  # via signal, e.g. from Ctrl+L menu
    assert "Off" in ind.toolTip()


def test_main_window_has_indicator_in_statusbar(qapp):
    from PyQt6.QtCore import QSettings as _QS

    from sigvu.main import MainWindow
    from sigvu.ui_constants import SETTINGS_APPLICATION, SETTINGS_ORGANIZATION
    from test_lock_times import _make_app_with_state

    _make_app_with_state(qapp)
    settings = _QS(SETTINGS_ORGANIZATION, SETTINGS_APPLICATION)
    settings.clear()
    w = MainWindow()
    try:
        ind = w.findChild(LockTimesIndicator)
        assert ind is not None
        assert w.statusBar().isAncestorOf(ind)
        ind.click()
        assert qapp.app_state.get_lock_times() is False
    finally:
        w.close()
        w.deleteLater()
        # Flush deferred Qt deletion so this test's MainWindow (and its
        # pyqtgraph ViewBox/QMenu native objects) do not accumulate --
        # offscreen Qt segfaults intermittently when yet another MainWindow
        # is built after enough accumulation (observed in
        # test_sigmf_loading_performance's own fixture's SpecanView init).
        qapp.processEvents()
        settings.clear()
