from PyQt6.QtCore import (
    QSize,
    Qt,
    QThread,
    pyqtSignal,
    QObject,
    QTimer,
    QThreadPool,
    QSettings,
)
from PyQt6.QtWidgets import (
    QApplication,
    QMainWindow,
    QGridLayout,
    QWidget,
    QSlider,
    QLabel,
    QHBoxLayout,
    QVBoxLayout,
    QPushButton,
    QComboBox,
    QDockWidget,
)
import pyqtgraph as pg  # tested with pyqtgraph==0.13.7
import numpy as np
import signal  # TODO: let control-C actually close the app


import sigmf
import logging

from pathlib import Path
import argparse
import sys

from sigvu.version import get_version_info
from sigvu.util import measure_runtime

from .time_view import TimeView
from .specan_view import SpecanView
from .waterfall_view import WaterfallView
from .app_state import AppState
from .monotonic_axis import MonotonicAxis
from .annotations_table import AnnotationsTable
from .captures_panel import CapturesPanel
from .ui_constants import SETTINGS_ORGANIZATION, SETTINGS_APPLICATION
from .loaded_file_mgmt import (
    LoadedFile,
    LoadedFileAction,
    FileID,
    CaptureID,
    LoadedDictAction,
)
from .app_state import AppState

log = logging.getLogger("sigvu")


from .menu import populate_menubar

if 0:
    import warnings

    # Treat RuntimeWarnings as errors
    warnings.simplefilter("error", RuntimeWarning)


# Subclass QMainWindow to customize your application's main window
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()

        self._lock_sync_in_progress = False
        # Which view's time axis moved most recently ("time"/"waterfall").
        # Re-locking adopts THAT view's range; both views move together while
        # locked, and capture selection resets this to "time" (there both
        # views receive their initial ranges simultaneously).
        self._last_moved_time_axis = "time"

        # Get version info and set window title
        version_info = get_version_info()
        self.setWindowTitle(f"SigVU v{version_info.version}")

        layout = QGridLayout()  # overall layout

        self.time_view = TimeView(parent=self)
        self.specan_view = SpecanView(parent=self)
        self.waterfall_view = WaterfallView(parent=self)
        self.annotation_table = AnnotationsTable(parent=self)
        self.captures_panel = CapturesPanel(parent=self)

        # Create dock widgets for each view
        self.time_dock = self._create_dock_widget("Time View", self.time_view)
        self.specan_dock = self._create_dock_widget(
            "Spectrum Analyzer", self.specan_view
        )
        self.waterfall_dock = self._create_dock_widget("Waterfall", self.waterfall_view)
        self.annotation_dock = self._create_dock_widget(
            "Annotations", self.annotation_table
        )
        self.captures_dock = self._create_dock_widget(
            "Files/Captures", self.captures_panel
        )

        self.time_dock.sizePolicy().setVerticalStretch(1)
        self.specan_dock.sizePolicy().setVerticalStretch(1)
        self.waterfall_dock.sizePolicy().setVerticalStretch(2)

        # Set up default dock layout
        self._setup_default_layout()

        # Create a dummy central widget (required by QMainWindow)
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        central_widget.hide()  # Hide it since we're using docks

        # Populate menu bar after dock widgets are created
        self._menubar = self.menuBar()
        populate_menubar(self._menubar, self)

        self._statusbar = self.statusBar()
        self._statusbar.showMessage("Ready")  # Initial message in the status bar

        # Time-lock status indicator: clickable clock+hasp glyph (right end
        # of the status bar). Single source of truth is AppState; the View
        # menu checkable action and this button sync via lock_times_changed.
        from .lock_times_indicator import LockTimesIndicator

        self.lock_times_indicator = LockTimesIndicator(
            QApplication.instance().app_state, self
        )
        self._statusbar.addPermanentWidget(self.lock_times_indicator)

        self._connect_app_signals()

        self.time_view.time_view_decimation_changed.connect(
            self._time_view_decimation_updated
        )

        # Load saved geometry and state, or use defaults
        self._load_window_state()

    def _time_view_decimation_updated(self, M: int):
        """Handle updates to the time view decimation."""
        if M > 1:
            title = f"Time View (decimated: {M=})"
        else:
            title = "Time View"
        self.time_dock.setWindowTitle(title)

    def _create_dock_widget(self, title: str, widget: QWidget) -> QDockWidget:
        """Create a dock widget with the given title and widget."""
        dock = QDockWidget(title, self)
        dock.setObjectName(title.replace(" ", ""))  # Set object name for state saving
        dock.setWidget(widget)
        dock.setAllowedAreas(Qt.DockWidgetArea.AllDockWidgetAreas)
        dock.setFeatures(
            QDockWidget.DockWidgetFeature.DockWidgetMovable
            | QDockWidget.DockWidgetFeature.DockWidgetFloatable
            | QDockWidget.DockWidgetFeature.DockWidgetClosable
        )
        return dock

    def _setup_default_layout(self):
        """Set up the default dock widget layout."""
        # Add docks to main window in default positions
        self.addDockWidget(
            Qt.DockWidgetArea.TopDockWidgetArea, self.time_dock, Qt.Orientation.Vertical
        )
        self.addDockWidget(
            Qt.DockWidgetArea.TopDockWidgetArea,
            self.specan_dock,
            Qt.Orientation.Vertical,
        )
        self.addDockWidget(
            Qt.DockWidgetArea.TopDockWidgetArea,
            self.waterfall_dock,
            Qt.Orientation.Vertical,
        )

        self.addDockWidget(
            Qt.DockWidgetArea.TopDockWidgetArea,
            self.captures_dock,
            Qt.Orientation.Vertical,
        )
        self.addDockWidget(
            Qt.DockWidgetArea.TopDockWidgetArea,
            self.annotation_dock,
            Qt.Orientation.Vertical,
        )
        self.tabifyDockWidget(self.captures_dock, self.annotation_dock)

        self.resizeDocks(
            [
                self.time_dock,
                self.specan_dock,
                self.waterfall_dock,
                self.captures_dock,
                self.annotation_dock,
            ],
            [1, 1, 2, 1, 1],
            Qt.Orientation.Vertical,
        )

    def _load_window_state(self):
        """Load window geometry and dock widget state from settings."""
        settings = QSettings(SETTINGS_ORGANIZATION, SETTINGS_APPLICATION)

        # Restore window geometry
        geometry = settings.value("geometry")
        if geometry is not None:
            self.restoreGeometry(geometry)
        else:
            self.resize(QSize(2000, 1500))

        # Restore dock widget state
        state = settings.value("windowState")
        if state is not None:
            self.restoreState(state)

    def _save_window_state(self):
        """Save window geometry and dock widget state to settings."""
        settings = QSettings(SETTINGS_ORGANIZATION, SETTINGS_APPLICATION)
        settings.setValue("geometry", self.saveGeometry())
        settings.setValue("windowState", self.saveState())

    def reset_layout(self):
        """Reset dock widgets to default layout."""
        # Clear settings
        settings = QSettings(SETTINGS_ORGANIZATION, SETTINGS_APPLICATION)
        settings.remove("geometry")
        settings.remove("windowState")

        # Remove all docks
        self.removeDockWidget(self.time_dock)
        self.removeDockWidget(self.specan_dock)
        self.removeDockWidget(self.waterfall_dock)
        self.removeDockWidget(self.annotation_dock)
        self.removeDockWidget(self.captures_dock)

        # Make all docks non-floating (must be after adding them)
        self.time_dock.setFloating(False)
        self.specan_dock.setFloating(False)
        self.waterfall_dock.setFloating(False)
        self.annotation_dock.setFloating(False)
        self.captures_dock.setFloating(False)

        # Show all docks
        self.time_dock.show()
        self.specan_dock.show()
        self.waterfall_dock.show()
        self.annotation_dock.show()
        self.captures_dock.show()

        # Re-add them in default configuration
        self._setup_default_layout()

        # Reset window size
        self.resize(QSize(2000, 1500))

    def closeEvent(self, event):
        """Save state before closing and check for unsaved changes."""
        # Check for unsaved changes in any loaded files
        app_state = QApplication.instance().app_state
        if not app_state.check_unsaved_changes_and_prompt():
            # User cancelled, don't close
            event.ignore()
            return

        # Save window state and close
        self._save_window_state()
        event.accept()
        super().closeEvent(event)

    def _connect_app_signals(self):
        app_state: AppState = QApplication.instance().app_state
        app_state.cursor_frequency_changed.connect(self._update_status_bar)
        app_state.cursor_time_changed.connect(self._update_status_bar)
        app_state.frequency_interval_changed.connect(self._update_status_bar)
        app_state.time_interval_changed.connect(self._update_status_bar)

        app_state.loaded_files_changed.connect(self._update_captures_dock_title)
        app_state.annotation_changed.connect(self._update_annotations_dock_title)
        self.annotation_table.filter_counts_changed.connect(
            lambda *a: self._update_annotations_dock_title()
        )
        app_state.selected_capture_changed.connect(
            self._update_captures_and_annotation_dock_titles
        )

        self.time_view.time_window_changed.connect(self._on_time_view_window_changed)
        self.waterfall_view.time_window_changed.connect(
            self._on_waterfall_window_changed
        )
        app_state.lock_times_changed.connect(self._on_lock_times_changed)
        app_state.selected_capture_changed.connect(self._on_capture_selected_for_lock)

    def _on_time_view_window_changed(self, t_lo: float, t_hi: float):
        if not self._lock_sync_in_progress:
            self._last_moved_time_axis = "time"
        self._apply_equal_time_ranges(t_lo, t_hi)

    def _on_waterfall_window_changed(self, t_lo: float, t_hi: float):
        if not self._lock_sync_in_progress:
            self._last_moved_time_axis = "waterfall"
        self._apply_equal_time_ranges(t_lo, t_hi)

    def _apply_equal_time_ranges(self, t_lo: float, t_hi: float) -> None:
        """Lock Times: both plots always show the identical time range."""
        app_state = QApplication.instance().app_state
        if self._lock_sync_in_progress or not app_state.get_lock_times():
            return
        self._lock_sync_in_progress = True
        try:
            self.time_view.set_time_range(t_lo, t_hi)
            self.waterfall_view.set_time_range(t_lo, t_hi)
            # ViewBox limits (e.g. waterfall maxYRange=5.0) can clamp a
            # setYRange request below the requested width; copy the
            # waterfall's actually-shown range back so the identical-ranges
            # invariant holds no matter what the limits are.
            self.time_view.set_time_range(*self.waterfall_view.get_time_range())
        finally:
            self._lock_sync_in_progress = False

    def _on_lock_times_changed(self, enabled: bool) -> None:
        if enabled:
            # Re-locking: adopt whichever view's time axis moved most recently.
            view = (
                self.waterfall_view
                if self._last_moved_time_axis == "waterfall"
                else self.time_view
            )
            self._apply_equal_time_ranges(*view.get_time_range())

    def _on_capture_selected_for_lock(self, capture_id) -> None:
        app_state = QApplication.instance().app_state
        # Both views just set their own initial ranges simultaneously (their
        # slots ran before this one; while locked, each range change mirrors,
        # so without this the LAST-set view would silently "win"). The Time
        # view is the adopted reference at capture selection, and it becomes
        # the "most recently moved" baseline.
        self._last_moved_time_axis = "time"
        if app_state.get_lock_times():
            initial = self.time_view.set_initial_range()
            if initial is None:
                initial = self.time_view.get_time_range()
            self._apply_equal_time_ranges(*initial)

    def _update_annotations_dock_title(self, *args, **kwargs):
        app_state: AppState = QApplication.instance().app_state
        current_capture_id = app_state._selected_capture
        shown = self.annotation_table.proxy_model.rowCount()
        total = self.annotation_table.model.rowCount(None)
        if current_capture_id is not None and total and shown < total:
            # A column filter is hiding rows (owner-requested visibility).
            title = f"Annotations ({shown} of {total} shown)"
        elif current_capture_id is not None:
            current_file = app_state._loaded_files._capture_id_to_capture[
                current_capture_id
            ].parent_loadedfile
            num_annotations_in_current_file = len(
                current_file._annotation_id_to_annotation
            )
            title = f"Annotations ({num_annotations_in_current_file})"
        else:
            title = "Annotations"

        self.annotation_dock.setWindowTitle(title)

    def _update_captures_and_annotation_dock_titles(self):
        self._update_captures_dock_title()
        self._update_annotations_dock_title()

    def _update_captures_dock_title(self, *args, **kwargs):
        app_state: AppState = QApplication.instance().app_state
        num_loaded_files = len(app_state._loaded_files._fileid_to_loadedfile)

        num_captures_in_current_file = 0

        current_capture_id = app_state._selected_capture
        if current_capture_id is not None:
            current_file = app_state._loaded_files._capture_id_to_capture[
                current_capture_id
            ].parent_loadedfile
            num_captures_in_current_file = current_file.num_captures

        title = f"Files ({num_loaded_files}) / Captures"
        if num_captures_in_current_file > 0:
            title = f"{title} ({num_captures_in_current_file})"

        self.captures_dock.setWindowTitle(title)

    def _update_status_bar(self):
        app_state = QApplication.instance().app_state

        msg = ""
        if app_state._frequency_interval is not None:
            msg += f"Freq: [ {app_state._frequency_interval[0] / 1e6:.2f} : {app_state._frequency_interval[1] / 1e6:.2f} MHz ]"
        elif app_state._cursor_frequency is not None:
            msg += f"Freq: {app_state._cursor_frequency / 1e6:.2f} MHz"
        else:
            msg += f"Freq: --"

        msg += " | "

        if app_state._time_interval is not None:
            msg += f"Time: [ {app_state._time_interval[0]:.2f} : {app_state._time_interval[1]:.2f} ] sec"
        elif app_state._cursor_time is not None:
            msg += f"Time: {app_state._cursor_time:.2f} sec"
        else:
            msg += f"Time: --"

        self._statusbar.showMessage(msg)


def parse_args():
    parser = argparse.ArgumentParser(
        prog="sigvu", description="Display and annotate SigMF files"
    )
    parser.add_argument(
        "--log-level",
        choices=["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"],
        default="WARNING",
        help="Set the logging level (default: INFO)",
    )
    parser.add_argument("--version", action="version", version=str(get_version_info()))
    parser.add_argument(
        "files", nargs="*", default=[], help="Path to SigMF file(s) to open."
    )

    return parser.parse_args()


def main():
    args = parse_args()

    # Set up logging with the specified level
    log_level = getattr(logging, args.log_level)
    logging.basicConfig(level=log_level)

    log.debug(f"Command line arguments: {args}")

    app = QApplication([])
    app_state = app.app_state = AppState(parent=app)
    app.thread_pool = QThreadPool()
    app.thread_pool.setMaxThreadCount(4)  # TODO: make configurable?

    window = MainWindow()
    window.show()  # Windows are hidden by default
    signal.signal(
        signal.SIGINT, signal.SIG_DFL
    )  # this lets control-C actually close the app

    for filepath in args.files:
        filepath = Path(filepath)
        with measure_runtime(f"loading {filepath}"):
            app_state.load_sigmf_file(filepath)

    app.exec()  # Start the event loop


if __name__ == "__main__":
    main()
