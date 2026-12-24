"""Tests for ScrollablePlotWidget wheel-pan / page-key behavior."""

import pytest
from PyQt6.QtCore import Qt
import pyqtgraph as pg

from sigvu.scrollable_plot import ScrollablePlotWidget


@pytest.fixture
def qapp():
    from PyQt6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    yield app


def _make(scroll_axis):
    vb = pg.ViewBox()
    w = ScrollablePlotWidget(
        labels={"left": "y", "bottom": "x"}, viewBox=vb, scroll_axis=scroll_axis
    )
    w.setXRange(1.0, 2.0, padding=0)
    w.setYRange(10.0, 20.0, padding=0)
    return w


def test_pan_x_moves_both_edges(qapp):
    w = _make("x")
    w._scroll_by_fraction(0.5)  # 50% of the 1.0-wide window
    xr, _ = w.viewRange()
    assert xr[0] == pytest.approx(1.5)
    assert xr[1] == pytest.approx(2.5)


def test_pan_y_preserves_y_zoom_and_touches_only_y(qapp):
    w = _make("y")
    w._scroll_by_fraction(-0.25)
    xr, yr = w.viewRange()
    assert yr[0] == pytest.approx(7.5)
    assert yr[1] == pytest.approx(17.5)
    assert xr == pytest.approx((1.0, 2.0))


def test_page_down_pans_forward_page_up_pans_back(qapp):
    w = _make("x")
    w.setFocus()
    from PyQt6.QtTest import QTest

    QTest.keyClick(w, Qt.Key.Key_PageDown)
    xr, _ = w.viewRange()
    assert xr[0] > 1.0
    QTest.keyClick(w, Qt.Key.Key_PageUp)
    xr, _ = w.viewRange()
    assert xr[0] == pytest.approx(1.0, abs=1e-9)


def test_no_scroll_axis_ignores_keys(qapp):
    w = _make(None)
    w.setFocus()
    from PyQt6.QtTest import QTest

    QTest.keyClick(w, Qt.Key.Key_PageDown)
    xr, _ = w.viewRange()
    assert xr == pytest.approx((1.0, 2.0))
