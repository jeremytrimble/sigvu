"""Plot widget with scroll-on-wheel (zoom on Ctrl+wheel) and PageUp/PageDown paging."""

import pyqtgraph as pg
from PyQt6.QtCore import Qt


class ScrollablePlotWidget(pg.PlotWidget):
    """pg.PlotWidget where:

    - mouse wheel pans along ``scroll_axis`` ("x" or "y"),
    - Ctrl + mouse wheel keeps stock pyqtgraph zoom (including per-axis zoom
      when hovering an axis),
    - PageUp / PageDown pan one page (90% of the visible span),
    - ``scroll_axis=None`` disables both (falls back to stock behavior).

    Intercepted at the QGraphicsView (widget) level -- not the ViewBox -- so
    wheel-over-axis hover reaches our pan logic too, and so the shared
    IntervalSelectViewBox (also used by Specan) is untouched.
    """

    def __init__(self, *args, scroll_axis: str | None = None, **kwargs):
        assert scroll_axis in (None, "x", "y")
        super().__init__(*args, **kwargs)
        self._scroll_axis = scroll_axis
        if scroll_axis is not None:
            self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    # -- panning ---------------------------------------------------------
    def _scroll_by_fraction(self, fraction: float) -> None:
        """Pan the view along scroll_axis by fraction * current visible span."""
        vb = self.getViewBox()
        view_range = vb.state["viewRange"]
        idx = 0 if self._scroll_axis == "x" else 1
        lo, hi = view_range[idx]
        delta = fraction * (hi - lo)
        if idx == 0:
            self.setXRange(lo + delta, hi + delta, padding=0)
        else:
            self.setYRange(lo + delta, hi + delta, padding=0)

    # -- PageUp / PageDown ------------------------------------------------
    def keyPressEvent(self, ev):
        if self._scroll_axis is not None and ev.key() in (
            Qt.Key.Key_PageUp,
            Qt.Key.Key_PageDown,
        ):
            direction = -1.0 if ev.key() == Qt.Key.Key_PageUp else 1.0
            self._scroll_by_fraction(direction * 0.9)
            ev.accept()
            return
        super().keyPressEvent(ev)

    # -- wheel ------------------------------------------------------------
    def wheelEvent(self, ev):
        ctrl_down = bool(ev.modifiers() & Qt.KeyboardModifier.ControlModifier)
        if self._scroll_axis is None or ctrl_down:
            # stock pyqtgraph: zoom; per-axis when cursor hovers an axis
            super().wheelEvent(ev)
            return
        steps = ev.angleDelta().y() / 120.0
        # wheel-down (steps < 0) advances forward in time (view range increases)
        self._scroll_by_fraction(-steps * 0.25)
        ev.accept()
