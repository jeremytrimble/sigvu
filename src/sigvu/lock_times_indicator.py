"""Status-bar time-lock indicator: a clock with a padlock hasp.

Closed hasp = time lock ON (Time & Waterfall views show the same time range); open/detached
hasp = OFF. Clicking toggles AppState.set_lock_times — the same state driven
by the View > Lock Times menu action; both stay in sync through the existing
AppState.lock_times_changed signal. No state lives in this widget.
"""

from PyQt6.QtCore import QPointF, QRectF, QSize, Qt
from PyQt6.QtGui import QColor, QIcon, QPalette, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import QApplication, QToolButton

INDICATOR_SIZE = 16


def _default_color() -> QColor:
    app = QApplication.instance()
    if app is not None:
        c = app.palette().color(QPalette.ColorRole.WindowText)
        if c.isValid():
            return c
    return QColor("#666666")


def make_lock_times_icon(
    locked: bool, size: int = INDICATOR_SIZE, color: QColor | None = None
) -> QIcon:
    """Paint the clock+hasp glyph at ``size`` px. Pure function (no widget).

    Clock face fills the lower ~60% of the cell; a padlock hasp arc sits on
    top. ``locked`` closes the hasp (legs meet the clock top); ``not locked``
    pops it off (raised, right leg detached) = "unlocked".

    NOTE: deliberately NO devicePixelRatio trickery -- QIcon has been
    observed (PyQt6 6.10) ignoring the pixmap DPR and treating a 2x-drawn
    pixmap as a size*2 LOGICAL icon, which clipped the glyph to its top-left
    region in the status bar. One plain 1:1 pixmap renders correctly.
    """
    s = float(size)
    pixmap = QPixmap(int(s), int(s))
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(color if color is not None else _default_color())
    pen.setWidthF(max(1.1, 0.075 * s))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(pen)

    # Clock face + hands (10:10 style), kept inside the cell with pen margin.
    face = QRectF(0.14 * s, 0.34 * s, 0.72 * s, 0.56 * s)
    painter.drawEllipse(face)
    cx, cy = face.center().x(), face.center().y()
    painter.drawLine(QPointF(cx, cy), QPointF(cx, cy - 0.24 * s))
    painter.drawLine(QPointF(cx, cy), QPointF(cx + 0.15 * s, cy - 0.11 * s))

    # Padlock hasp (shackle): upper half of an ellipse above the clock.
    if locked:
        # Closed: full 180-degree arc; legs end exactly on the clock rim.
        hasp = QRectF(0.30 * s, 0.10 * s, 0.40 * s, 0.52 * s)
        painter.drawArc(hasp, 0 * 16, 180 * 16)
    else:
        # Open: right leg detached -- arc starts past 3 o'clock and the whole
        # shackle sits raised, leaving a visible gap on the right.
        hasp = QRectF(0.30 * s, 0.03 * s, 0.40 * s, 0.42 * s)
        painter.drawArc(hasp, 22 * 16, 158 * 16)
    painter.end()

    icon = QIcon()
    icon.addPixmap(pixmap)
    return icon


class LockTimesIndicator(QToolButton):
    """Clickable clock icon for the status bar; toggles the time lock."""

    def __init__(self, app_state, parent=None):
        super().__init__(parent)
        self._app_state = app_state
        self.setAutoRaise(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setIconSize(QSize(INDICATOR_SIZE, INDICATOR_SIZE))
        self.setAccessibleName("Time lock toggle")
        self.clicked.connect(self._on_clicked)
        app_state.lock_times_changed.connect(self._sync)
        self._sync(app_state.get_lock_times())

    def _on_clicked(self):
        self._app_state.set_lock_times(not self._app_state.get_lock_times())

    def _sync(self, enabled: bool):
        self.setIcon(make_lock_times_icon(locked=enabled))
        state = (
            "On — Time & Waterfall show the same time range"
            if enabled
            else "Off — plots scroll and zoom independently"
        )
        self.setToolTip(f"Time Lock: {state} (click to toggle, Ctrl+L)")
