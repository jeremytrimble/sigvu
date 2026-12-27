from PyQt6.QtCore import (
    QAbstractTableModel,
    Qt,
    QSortFilterProxyModel,
    QModelIndex,
    pyqtSignal,
)
from PyQt6.QtWidgets import (
    QTableWidget,
    QTableWidgetItem,
    QTableView,
    QWidget,
    QApplication,
    QHBoxLayout,
    QMenu,
    QMessageBox,
)

from .loaded_file_mgmt import (
    LoadedAnnotationDict,
    LoadedDictAction,
    AnnotationID,
    CaptureID,
)
from .json_editor_dialog import JSONEditorDialog
from .custom_columns import CustomColumnDef, ColumnFilter

from .app_state import AppState
import sigmf
import logging
from .util import duration_format, freq_format, parse_time_str, parse_freq_str

log = logging.getLogger(__name__)

# Note: difference between QTableWidget and QTableView is that QTableWidget has
# its own built-in model, whereas QTableView requires a separate model to be developed


class AnnotationsModel(QAbstractTableModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._current_capture_id: CaptureID | None = None
        self._connect_app_signals()

        self._column_names = (
            "Visible",
            "Label",
            "Start Time",
            "End Time",
            "Duration",
            "Low Freq",
            "Center Freq",
            "High Freq",
            "Bandwidth",
            # "More Info",
        )
        # Define which columns are editable
        self._editable_columns = {
            0,  # Visible
            1,  # Label
            2,  # Start Time
            3,  # End Time
            4,  # Duration
            5,  # Low Freq
            6,  # Center Freq
            7,  # High Freq
            8,  # Bandwidth
        }
        self._NUM_COLUMNS = len(self._column_names)
        self._custom_columns: list[CustomColumnDef] = []

        # An ordered list of the current annotations referenced by this model.
        # (Note, this is not used to directly set the row order, as the
        # proxymodel does that.)
        self._annotation_id_list: list[AnnotationID] = []

    def set_custom_columns(self, defs: list[CustomColumnDef]) -> None:
        self.modelAboutToBeReset.emit()
        self._custom_columns = list(defs)
        self.resetInternalData()
        self.modelReset.emit()

    def custom_columns(self) -> list[CustomColumnDef]:
        return list(self._custom_columns)

    @property
    def num_base_columns(self) -> int:
        return len(self._column_names)

    def _get_app_state(self) -> AppState:
        return QApplication.instance().app_state

    def _connect_app_signals(self):
        app_state = self._get_app_state()
        app_state.selected_capture_changed.connect(self._on_selected_capture_changed)
        app_state.annotation_changed.connect(self._on_annotation_changed)

    def _on_selected_capture_changed(self, capture_id: CaptureID):
        self._current_capture_id = capture_id

        app_state = self._get_app_state()
        if capture := app_state._loaded_files.get_capture_from_id(capture_id):
            parent_file = capture.parent_loadedfile
            new_annotations_dict = parent_file.get_annotations_dict()
            self._custom_columns = parent_file.custom_columns

            self.modelAboutToBeReset.emit()
            self._annotation_id_list = list(new_annotations_dict.keys())
            self.resetInternalData()
            self.modelReset.emit()
        else:
            log.info(f"Setting annotations model to empty for capture_id={capture_id}")
            self._annotation_id_list = []

    def _on_annotation_changed(
        self, annotation_id: AnnotationID, action: LoadedDictAction
    ):
        if action == LoadedDictAction.MODIFIED:
            top_left = self.createIndex(0, 0)
            bottom_right = self.createIndex(
                self.rowCount(None) - 1, self.columnCount(None) - 1
            )
            self.dataChanged.emit(top_left, bottom_right)
        elif action in (
            LoadedDictAction.LOADED,
            LoadedDictAction.ADDED,
            LoadedDictAction.DELETED,
            LoadedDictAction.CLOSED,
        ):
            if action == LoadedDictAction.DELETED:
                try:
                    row_idx_to_remove = self._annotation_id_list.index(annotation_id)
                except ValueError:
                    log.warning(
                        f"Attempted to delete annotation ID {annotation_id} not in model"
                    )
                    return

                log.debug(f"Annotation deleted: {annotation_id}")
                self.beginRemoveRows(
                    QModelIndex(), row_idx_to_remove, row_idx_to_remove
                )
                self._annotation_id_list.pop(row_idx_to_remove)
                self.endRemoveRows()
                log.debug(f"did the removerows dance for {annotation_id}")
            else:  # adding creating or loading
                # check to see if this annotation is part of the current capture
                if self._current_capture_id is None:
                    log.debug(
                        f"Skipping annotation {annotation_id=}, because no capture is selected"
                    )
                    return
                app_state = self._get_app_state()
                current_capture = app_state._loaded_files.get_capture_from_id(
                    self._current_capture_id
                )
                parent_loadedfile = current_capture.parent_loadedfile
                if annotation_id not in parent_loadedfile.get_annotations_dict():
                    log.debug(
                        f"Skipping annotation {annotation_id=}, because it is not part of the current file"
                    )
                else:
                    log.debug(f"Annotation added: {annotation_id}")
                    self.beginInsertRows(
                        QModelIndex(),
                        len(self._annotation_id_list),
                        len(self._annotation_id_list),
                    )
                    self._annotation_id_list.append(annotation_id)
                    self.endInsertRows()
                    log.debug(f"did the insertrows dance for {annotation_id}")

    def rowCount(self, index):
        # TODO: what is index for?
        return len(self._annotation_id_list)

    def columnCount(self, index):
        # TODO: what is index for?
        return self._NUM_COLUMNS + len(self._custom_columns)

    def headerData(self, section, orientation, role):
        if role == Qt.ItemDataRole.DisplayRole:
            if orientation == Qt.Orientation.Horizontal:
                if section >= self._NUM_COLUMNS:
                    return self._custom_columns[section - self._NUM_COLUMNS].name
                return self._column_names[section]

    def flags(self, index):
        base_flags = super().flags(index)
        # Handle the visible column (checkbox) specially
        if index.column() == 0:
            return base_flags | Qt.ItemFlag.ItemIsUserCheckable
        # Handle other editable columns
        if index.column() in self._editable_columns:
            return base_flags | Qt.ItemFlag.ItemIsEditable
        return base_flags

    def _get_annotation_id_and_dict_for_row_idx(
        self, index: int
    ) -> tuple[AnnotationID | None, LoadedAnnotationDict | None]:
        if index < 0 or index >= len(self._annotation_id_list):
            return None, None

        annotation_id = self._annotation_id_list[index]
        app_state = self._get_app_state()
        annotation_dict = app_state._loaded_files._annotation_id_to_annotations.get(
            annotation_id
        )

        if annotation_dict is None:
            return None, None
        else:
            return annotation_id, annotation_dict

    def nearest_annotation_row_to_time(self, time_sec: float) -> int | None:
        """Row index of the annotation whose start time is nearest time_sec.
        Returns None if there are no annotations (or no row has a start time)."""
        if self._current_capture_id is None or not self._annotation_id_list:
            return None
        best_row = None
        best_dist = float("inf")
        for row in range(len(self._annotation_id_list)):
            _, ann = self._get_annotation_id_and_dict_for_row_idx(row)
            if ann is None:
                continue
            t = ann.get_start_time_sec(self._current_capture_id)
            if t is None:
                continue
            dist = abs(t - time_sec)
            if dist < best_dist:
                best_dist, best_row = dist, row
        return best_row

    def data(self, index, role=None):
        row = index.row()

        _, annotation = self._get_annotation_id_and_dict_for_row_idx(row)
        if annotation is None:
            return None

        col = index.column()
        if (
            row < 0
            or row >= len(self._annotation_id_list)
            or col < 0
            or col >= self.columnCount(None)
        ):
            return None

        if role == Qt.ItemDataRole.DisplayRole:
            if col == 0:
                # Visible column - don't show text, just checkbox
                return ""
            elif col == 1:
                return annotation.get(sigmf.SigMFFile.LABEL_KEY, "--")
            elif col == 2:
                v = annotation.get_start_time_sec(self._current_capture_id)
                if v is None:
                    return "--"
                else:
                    return duration_format(v)
            elif col == 3:
                v = annotation.get_end_time_sec(self._current_capture_id)
                if v is None:
                    return "--"
                else:
                    return duration_format(v)
            elif col == 4:
                v = annotation.duration_sec
                if v is None:
                    return "--"
                else:
                    return duration_format(v)
            elif col == 5:
                v = annotation.low_frequency_Hz
                if v is None:
                    return "--"
                else:
                    return freq_format(v)
            elif col == 6:
                v = annotation.center_frequency_Hz
                if v is None:
                    return "--"
                else:
                    return freq_format(v)
            elif col == 7:
                v = annotation.high_frequency_Hz
                if v is None:
                    return "--"
                else:
                    return freq_format(v)
            elif col == 8:
                v = annotation.bandwidth_Hz
                if v is None:
                    return "--"
                else:
                    return freq_format(v)
            # elif col == 9:
            #    return "TODO"   # put more here

        elif role == Qt.ItemDataRole.CheckStateRole:
            # Only handle checkbox for the visible column
            if col == 0:
                return (
                    Qt.CheckState.Checked
                    if annotation.visible
                    else Qt.CheckState.Unchecked
                )

        elif role == Qt.ItemDataRole.UserRole:
            # Return raw comparable values for sorting
            if col == 0:
                # Visible - return boolean for sorting
                return annotation.visible
            elif col == 1:
                # Label - return string for lexicographic sorting
                return annotation.get(sigmf.SigMFFile.LABEL_KEY, "")
            elif col == 2:
                # Start Time - return numeric value or inf for None
                v = annotation.get_start_time_sec(self._current_capture_id)
                return v if v is not None else float("inf")
            elif col == 3:
                # End Time - return numeric value or inf for None
                v = annotation.get_end_time_sec(self._current_capture_id)
                return v if v is not None else float("inf")
            elif col == 4:
                # Duration - return numeric value or inf for None
                v = annotation.duration_sec
                return v if v is not None else float("inf")
            elif col == 5:
                # Low Freq - return numeric value or inf for None
                v = annotation.low_frequency_Hz
                return v if v is not None else float("inf")
            elif col == 6:
                # Center Freq - return numeric value or inf for None
                v = annotation.center_frequency_Hz
                return v if v is not None else float("inf")
            elif col == 7:
                # High Freq - return numeric value or inf for None
                v = annotation.high_frequency_Hz
                return v if v is not None else float("inf")
            elif col == 8:
                # Bandwidth - return numeric value or inf for None
                v = annotation.bandwidth_Hz
                return v if v is not None else float("inf")
            # elif col == 9:
            #    # More Info - return string
            #    return "TODO"

        if col >= self._NUM_COLUMNS:
            defn = self._custom_columns[col - self._NUM_COLUMNS]
            v = defn.value_from_annotation(annotation) if annotation else None
            if role == Qt.ItemDataRole.DisplayRole:
                if v is None:
                    return "--"
                if isinstance(v, float):
                    return f"{v:0.6g}"
                if isinstance(v, (list, dict)):
                    import json as _json

                    return _json.dumps(v)
                return str(v)
            elif role == Qt.ItemDataRole.UserRole:
                return v
            return None

    def setData(self, index, value, role=Qt.ItemDataRole.EditRole):
        # Handle checkbox state changes

        row = index.row()

        _, annotation_dict = self._get_annotation_id_and_dict_for_row_idx(row)
        if annotation_dict is None:
            return False

        if role == Qt.ItemDataRole.CheckStateRole:
            if index.column() == 0:  # Visible column
                # Set visibility based on checkbox state
                # In Qt6, value can be int or Qt.CheckState
                if isinstance(value, int):
                    new_visible = value == Qt.CheckState.Checked.value
                else:
                    new_visible = value == Qt.CheckState.Checked
                annotation_dict.visible = new_visible

                # Emit dataChanged signal to update the view, specifying the CheckStateRole
                self.dataChanged.emit(index, index, [Qt.ItemDataRole.CheckStateRole])
                return True
            return False

        if role != Qt.ItemDataRole.EditRole:
            return False

        col = index.column()

        try:
            if col == 0:  # Visible (handled above via CheckStateRole)
                return False
            elif col == 1:  # Label
                annotation_dict[sigmf.SigMFFile.LABEL_KEY] = str(value)
            elif col == 2:  # Start Time
                try:
                    time_sec = parse_time_str(str(value))
                    annotation_dict.set_start_time_sec(
                        self._current_capture_id, time_sec
                    )
                except ValueError:
                    return False
            elif col == 3:  # End Time
                try:
                    time_sec = parse_time_str(str(value))
                    annotation_dict.set_end_time_sec(self._current_capture_id, time_sec)
                except ValueError:
                    return False
            elif col == 4:  # Duration
                try:
                    duration_sec = parse_time_str(str(value))
                    annotation_dict.duration_sec = duration_sec  # This will update end time keeping start time fixed
                except ValueError:
                    return False
            elif col == 5:  # Low Freq
                try:
                    freq = parse_freq_str(str(value))
                    annotation_dict.low_frequency_Hz = freq
                except ValueError:
                    return False
            elif col == 6:  # Center Freq
                try:
                    freq = parse_freq_str(str(value))
                    annotation_dict.center_frequency_Hz = freq
                except ValueError:
                    return False
            elif col == 7:  # High Freq
                try:
                    freq = parse_freq_str(str(value))
                    annotation_dict.high_frequency_Hz = freq
                except ValueError:
                    return False
            elif col == 8:  # Bandwidth
                try:
                    freq = parse_freq_str(str(value))
                    annotation_dict.bandwidth_Hz = (
                        freq  # This will update high/low keeping center fixed
                    )
                except ValueError:
                    return False
            else:
                return False

            # Emit dataChanged signal to update the view
            self.dataChanged.emit(index, index)
            return True
        except Exception as e:
            log.error(f"Error updating annotation: {e}")
            return False


class AnnotationsSortFilterProxyModel(QSortFilterProxyModel):
    """Custom proxy model that prevents sorting on the Visible column."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._column_filters: dict[int, ColumnFilter] = {}

    def parent(self, item: QModelIndex):
        # return an empty QModelIndex since we have no parent model item
        # Note: without this, the app crashes when deleting annotations
        return QModelIndex()

    def set_column_filter(self, col: int, filt: ColumnFilter | None) -> None:
        if filt is None:
            self._column_filters.pop(col, None)
        else:
            self._column_filters[col] = filt
        # Qt >= 6 re-filters silently here (no layoutChanged without
        # persistent indexes), so emit the pair ourselves: the row mapping
        # genuinely changed and consumers (AnnotationsTable's dock-caption
        # counts) listen on layoutChanged.
        self.layoutAboutToBeChanged.emit()
        self.invalidateFilter()
        self.layoutChanged.emit()

    def clear_column_filters(self) -> None:
        self._column_filters.clear()
        self.layoutAboutToBeChanged.emit()
        self.invalidateFilter()
        self.layoutChanged.emit()

    @property
    def has_filters(self) -> bool:
        """True when at least one column filter is active."""
        return bool(self._column_filters)

    def filterAcceptsRow(self, source_row, source_parent):
        src = self.sourceModel()
        if src is None:
            return True
        for col, filt in self._column_filters.items():
            value = src.data(
                src.index(source_row, col, source_parent), Qt.ItemDataRole.UserRole
            )
            if not filt.accepts(value):
                return False
        return True

    @staticmethod
    def _sort_key(value):
        """(type_rank, comparable) so None/mixed types never raise: numbers < strings < None."""
        if value is None:
            return (2, 0.0)
        if isinstance(value, bool):
            return (0, float(value))
        if isinstance(value, (int, float)):
            return (0, float(value))
        return (1, str(value))

    def lessThan(self, left, right):
        """Override to prevent sorting on column 0 (Visible)."""
        # If trying to sort by the Visible column, don't actually sort
        if left.column() == 0:
            return False
        if left.column() >= 9:  # custom columns: type-safe comparison
            src = self.sourceModel()
            lv = self._sort_key(src.data(left, self.sortRole()))
            rv = self._sort_key(src.data(right, self.sortRole()))
            return lv < rv
        # For other columns, use the default sorting behavior
        return super().lessThan(left, right)


class AnnotationsTable(QWidget):
    # (shown, total) emitted whenever filters or model contents change;
    # MainWindow uses it for the dock caption.
    filter_counts_changed = pyqtSignal(int, int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.table = QTableView(self)
        self.model = AnnotationsModel(self)

        # Create and configure custom proxy model for sorting
        self.proxy_model = AnnotationsSortFilterProxyModel(self)
        self.proxy_model.setSourceModel(self.model)
        self.proxy_model.setSortRole(Qt.ItemDataRole.UserRole)
        self.proxy_model.setDynamicSortFilter(True)

        self.table.setModel(self.proxy_model)

        # Enable sorting on the table view
        self.table.setSortingEnabled(True)

        # Enable context menu
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._on_context_menu)

        self.layout = QHBoxLayout()
        self.layout.addWidget(self.table)
        self.setLayout(self.layout)

        # Keep the dock caption's "(X of Y shown)" current: emit counts on
        # filter changes (proxy layoutChanged), capture switches (modelReset),
        # and annotation add/remove (rowsInserted/Removed).
        self.proxy_model.layoutChanged.connect(self._emit_filter_counts)
        self.model.modelReset.connect(self._emit_filter_counts)
        self.model.rowsInserted.connect(lambda *a: self._emit_filter_counts())
        self.model.rowsRemoved.connect(lambda *a: self._emit_filter_counts())

        # Track current sort column and order for toggling
        self._current_sort_column = -1
        self._current_sort_order = Qt.AscendingOrder

        # Track which column was last clicked for seeking behavior
        self._last_clicked_column = -1

        # Flag to prevent recursion when syncing selection
        self._updating_selection = False

        # Connect header click to custom handler
        header = self.table.horizontalHeader()
        header.sectionClicked.connect(self._on_header_clicked)

        header = self.table.horizontalHeader()
        header.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        header.customContextMenuRequested.connect(self._on_header_context_menu)

        self.model.layoutChanged.connect(self.table.resizeColumnsToContents)

        self.table.selectionModel().selectionChanged.connect(self._on_selection_changed)

        # Connect to table clicks to track which column was clicked
        self.table.clicked.connect(self._on_cell_clicked)

        # Connect to AppState signal to sync selection from external changes
        app_state = self._get_app_state()
        app_state.selected_annotation_changed.connect(
            self._on_annotation_selection_changed_externally
        )

        app_state.cursor_time_changed.connect(self._on_cursor_time_changed_follow)

        def _refresh_custom_columns(fileid):
            capture = app_state._loaded_files.get_capture_from_id(
                app_state._selected_capture
            )
            if capture is None:
                self.model.set_custom_columns([])
                return
            self.model.set_custom_columns(capture.parent_loadedfile.custom_columns)

        app_state.sigvu_view_config_changed.connect(_refresh_custom_columns)

    def _get_app_state(self) -> AppState:
        return QApplication.instance().app_state

    def _on_cell_clicked(self, index):
        """Track which column was clicked for seeking behavior."""
        self._last_clicked_column = index.column()

    def _on_selection_changed(self, selected, deselected):
        """Handle selection changes in the table."""
        if self._updating_selection:
            return

        app_state = self._get_app_state()
        indexes = self.table.selectionModel().selectedIndexes()
        if not indexes:
            app_state.set_selected_annotation(None)
            return

        # Get the first selected index
        first_index = indexes[0]

        # Map proxy index to source model index
        source_index = self.proxy_model.mapToSource(first_index)

        annotation_id, annotation_dict = (
            self.model._get_annotation_id_and_dict_for_row_idx(source_index.row())
        )
        app_state.set_selected_annotation(annotation_id)

        # When Lock Times is engaged, jumping to an annotation brings both plots to its start.
        if (
            annotation_dict is not None
            and app_state.get_lock_times()
            and not self._updating_selection
        ):
            start = annotation_dict.get_start_time_sec(app_state._selected_capture)
            if start is not None:
                app_state.time_view_seek_to_time(start)
                app_state.waterfall_view_seek_to_time(start)

    def _on_annotation_selection_changed_externally(
        self, annotation_id: AnnotationID | None
    ):
        """Handle annotation selection changes from external sources (e.g., clicking labels in plots)."""
        if self._updating_selection:
            return

        self._updating_selection = True
        try:
            if annotation_id is None:
                self.table.clearSelection()
                return

            # Find the row for this annotation_id
            for row_idx in range(len(self.model._annotation_id_list)):
                if self.model._annotation_id_list[row_idx] == annotation_id:
                    # Map source row to proxy row
                    source_index = self.model.index(row_idx, 0)
                    proxy_index = self.proxy_model.mapFromSource(source_index)

                    if proxy_index.isValid():
                        # Select the entire row
                        self.table.selectRow(proxy_index.row())
                        # Scroll to make it visible
                        self.table.scrollTo(proxy_index)
                    break
        finally:
            self._updating_selection = False

    def _on_cursor_time_changed_follow(self, t_sec: float):
        """When Lock Times is on, keep the annotation nearest the focused time at the top."""
        app_state = self._get_app_state()
        if not app_state.get_lock_times():
            return
        self.scroll_to_annotation_time(t_sec)

    def scroll_to_annotation_time(self, time_sec: float) -> None:
        from PyQt6.QtWidgets import QAbstractItemView

        source_row = self.model.nearest_annotation_row_to_time(time_sec)
        if source_row is None:
            return
        source_index = self.model.index(source_row, 0)
        proxy_index = self.proxy_model.mapFromSource(source_index)
        if proxy_index.isValid():
            self.table.scrollTo(proxy_index, QAbstractItemView.ScrollHint.PositionAtTop)

    # ----- header (column) context menu -----------------------------------
    def _current_loaded_file(self):
        app_state = self._get_app_state()
        capture = app_state._loaded_files.get_capture_from_id(
            app_state._selected_capture
        )
        return capture.parent_loadedfile if capture else None

    def prompt_add_custom_column(self) -> None:
        """Open the Add Custom Column dialog and append the result to the
        current file. Shared by the header context menu and the Annotations
        menu so both paths stay identical (recents are saved by the dialog)."""
        from .custom_column_dialogs import AddCustomColumnDialog

        loaded_file = self._current_loaded_file()
        if loaded_file is None:
            return
        dlg = AddCustomColumnDialog(self)
        if dlg.exec() and dlg.result_def is not None:
            loaded_file.set_custom_columns(
                self.model.custom_columns() + [dlg.result_def]
            )

    def _build_header_menu(self, logical_col: int, loaded_file):
        """Build the header context menu (pure construction, no exec).

        Returns (menu, actions). ``display_action`` is checkable: checked ==
        this column is the current annotation display-text source; clicking
        the checked one toggles back to the annotation label. The PRE-CLICK
        checked state rides in the action data so the handler can invert it
        (QMenu mutates isChecked on click, so never re-read it after exec_).
        """
        from PyQt6.QtWidgets import QMenu

        from .custom_column_dialogs import load_recent_columns

        base_count = self.model.num_base_columns
        menu = QMenu(self)
        actions: dict[str, object] = {}
        actions["add"] = menu.addAction("Add Custom Column…")
        if logical_col >= base_count:
            idx = logical_col - base_count
            custom = self.model.custom_columns()
            actions["remove"] = menu.addAction(f"Remove Column “{custom[idx].name}”")
            display_action = menu.addAction("Use as Annotation Display Text")
            display_action.setCheckable(True)
            json_path = custom[idx].json_path
            was_checked = loaded_file.annotation_display_field == json_path
            display_action.setChecked(was_checked)
            display_action.setData(("display", json_path, was_checked))
            actions["display"] = display_action
            actions["filter"] = menu.addAction("Filter…")
        elif logical_col > 0:
            actions["filter"] = menu.addAction("Filter…")
        actions["clear_all"] = menu.addAction("Clear All Filters")
        actions["clear_all"].setEnabled(self.proxy_model.has_filters)
        menu.addSeparator()
        recents = load_recent_columns()
        if recents:
            recent_menu = menu.addMenu("Recent Custom Columns")
            for defn in recents:
                a = recent_menu.addAction(f"{defn.name}  ({defn.json_path})")
                a.setData(("recent", defn))
            actions["recent_menu"] = recent_menu
        return menu, actions

    def _on_header_context_menu(self, position):
        header = self.table.horizontalHeader()
        logical_col = header.logicalIndexAt(position)
        loaded_file = self._current_loaded_file()
        if loaded_file is None:
            # No file loaded: nothing this menu could act on; show nothing
            # (previously the menu appeared but every action was inert).
            return
        menu, actions = self._build_header_menu(logical_col, loaded_file)
        action = menu.exec_(header.mapToGlobal(position))
        if action is None:
            return
        if action == actions["add"]:
            self.prompt_add_custom_column()
        elif (
            getattr(action.data(), "__class__", None) is tuple
            and action.data()[0] == "recent"
        ):
            loaded_file.set_custom_columns(
                self.model.custom_columns() + [action.data()[1]]
            )
        elif action is actions.get("remove"):
            defs = self.model.custom_columns()
            del defs[logical_col - self.model.num_base_columns]
            loaded_file.set_custom_columns(defs)
        elif action is actions.get("display"):
            _, json_path, was_checked = action.data()
            loaded_file.set_annotation_display_field(None if was_checked else json_path)
        elif action is actions.get("filter"):
            self._open_filter_dialog(logical_col)
        elif action is actions.get("clear_all"):
            self.clear_all_filters()

    def clear_all_filters(self) -> None:
        """Remove every column filter (Annotations menu + header menu)."""
        self.proxy_model.clear_column_filters()

    def _emit_filter_counts(self):
        self.filter_counts_changed.emit(
            self.proxy_model.rowCount(), self.model.rowCount(None)
        )

    def _open_filter_dialog(self, col: int):
        from .custom_column_dialogs import ColumnFilterDialog

        src = self.model
        samples = [
            src.data(src.index(r, col), Qt.ItemDataRole.UserRole)
            for r in range(src.rowCount(None))
        ]
        dlg = ColumnFilterDialog(
            src.headerData(col, Qt.Orientation.Horizontal, Qt.ItemDataRole.DisplayRole)
            or "",
            samples,
            self,
        )
        if dlg.exec():
            # result_filter is None after "Clear Filter" (Rev 2.5) -> pops the filter;
            # otherwise a range/values filter is applied to this column.
            self.proxy_model.set_column_filter(col, dlg.result_filter)

    def _on_header_clicked(self, logical_index):
        """Handle header clicks to toggle sort order or visibility."""
        # Special handling for the Visible column (column 0)
        if logical_index == 0:
            self._toggle_all_annotations_visibility()
            return

        # Normal sorting behavior for other columns
        if logical_index == self._current_sort_column:
            # Toggle sort order for the same column
            if self._current_sort_order == Qt.AscendingOrder:
                self._current_sort_order = Qt.DescendingOrder
            else:
                self._current_sort_order = Qt.AscendingOrder
        else:
            # New column clicked, default to ascending
            self._current_sort_column = logical_index
            self._current_sort_order = Qt.AscendingOrder

        # Apply the sort
        self.proxy_model.sort(self._current_sort_column, self._current_sort_order)

        # Update header sort indicator
        self.table.horizontalHeader().setSortIndicator(
            self._current_sort_column, self._current_sort_order
        )

    def _toggle_all_annotations_visibility(self):
        """Toggle visibility for all annotations in the current capture."""
        # Note: This code is somewhat duplicative of the annotation toggling
        # code in the menu and could be consolidated in the future.

        app_state = self._get_app_state()
        annotations_dict: dict[str, LoadedAnnotationDict] = {}
        for annotation_id in self.model._annotation_id_list:
            if annotation := app_state._loaded_files._annotation_id_to_annotations.get(
                annotation_id
            ):
                annotations_dict[annotation_id] = annotation

        if not annotations_dict:
            return

        # Determine if we should show all or hide all
        # If any annotation is hidden, show all. Otherwise, hide all.
        any_hidden = any(not ann.visible for ann in annotations_dict.values())

        # Toggle all annotations
        for annotation in annotations_dict.values():
            annotation.visible = any_hidden

        # The visibility changes will trigger annotation_changed signals,
        # which will update the views automatically

    def _on_context_menu(self, position):
        """Show context menu for table rows."""
        index = self.table.indexAt(position)
        if not index.isValid():
            return

        # Map proxy index to source model index
        source_index = self.proxy_model.mapToSource(index)

        menu = QMenu(self)
        goto_start_time_action = menu.addAction("Go to Start Time")
        goto_end_time_action = menu.addAction("Go to End Time")
        annotation_to_selection_action = menu.addAction("Annotation to Selection")
        view_json_action = menu.addAction("View/Edit Annotation JSON")
        delete_action = menu.addAction("Delete Annotation")

        action = menu.exec_(self.table.viewport().mapToGlobal(position))

        if action == view_json_action:
            self._view_edit_annotation_json(source_index.row())
        elif action == delete_action:
            self._delete_annotation(source_index.row())
        elif action == goto_start_time_action:
            self._goto_annotation_time(source_index.row(), to_start=True)
        elif action == goto_end_time_action:
            self._goto_annotation_time(source_index.row(), to_start=False)
        elif action == annotation_to_selection_action:
            self.annotation_to_selection(source_index.row())

    def _goto_annotation_time(self, row, to_start: bool):
        """Seek to the annotation's start or end time."""
        _, annotation = self.model._get_annotation_id_and_dict_for_row_idx(row)
        if annotation is None:
            return

        app_state = self._get_app_state()
        capture_id = app_state._selected_capture
        if capture_id is None:
            return

        if to_start:
            time_sec = annotation.get_start_time_sec(capture_id)
        else:
            time_sec = annotation.get_end_time_sec(capture_id)

        if time_sec is not None:
            app_state.time_view_seek_to_time(time_sec)
            app_state.waterfall_view_seek_to_time(time_sec)

    def annotation_to_selection(self, row: int | None = None) -> bool:
        """Set the ROI (time/frequency intervals) to an annotation's extents.

        The inverse of 'Annotation from Selection' (Ctrl+T): the AppState
        intervals drive the ROI in the time view, waterfall and specan.

        Row resolution: right-clicked row when given; otherwise the first
        selected table row, then the current index. Returns True on success.
        """
        if row is None:
            selection_model = self.table.selectionModel()
            selected = selection_model.selectedRows() if selection_model else []
            if selected:
                row = self.proxy_model.mapToSource(selected[0]).row()
            else:
                current = self.table.currentIndex()
                if not current.isValid():
                    log.warning("Annotation to Selection: no row selected.")
                    return False
                row = self.proxy_model.mapToSource(current).row()

        _, annotation = self.model._get_annotation_id_and_dict_for_row_idx(row)
        if annotation is None:
            log.warning(f"Annotation to Selection: no annotation at row {row}.")
            return False

        app_state = self._get_app_state()
        capture_id = app_state._selected_capture
        if capture_id is None:
            log.warning("Annotation to Selection: no capture selected.")
            return False

        t0 = annotation.get_start_time_sec(capture_id)
        t1 = annotation.get_end_time_sec(capture_id)
        if t0 is None or t1 is None or t1 <= t0:
            log.warning("Annotation to Selection: invalid time extents.")
            return False
        app_state.set_time_interval((t0, t1))

        low = annotation.low_frequency_Hz
        high = annotation.high_frequency_Hz
        if low is not None and high is not None and high > low:
            app_state.set_frequency_interval((low, high))
        else:
            # ROI must depict exactly this annotation: clear a stale band.
            app_state.set_frequency_interval(None)
        return True

    def _view_edit_annotation_json(self, row):
        """Open a dialog to view and edit the annotation's raw JSON."""

        _, annotation = self.model._get_annotation_id_and_dict_for_row_idx(row)
        if annotation is None:
            return

        # Convert annotation to dict for editing
        annotation_data = dict(annotation)

        # Get label for dialog title
        label = annotation.get(sigmf.SigMFFile.LABEL_KEY, f"Annotation {row}")

        dialog = JSONEditorDialog(
            parent=self,
            json_data=annotation_data,
            read_only=False,  # Allow editing
            title=f"Annotation JSON - {label}",
        )

        if dialog.exec():
            # User clicked OK, update the annotation with the edited data
            edited_data = dialog.get_json()
            if edited_data is not None:
                try:
                    # Update the annotation with the edited data
                    annotation.clear()
                    annotation.update(edited_data)
                except Exception as e:
                    log.error(f"Error updating annotation from JSON: {e}")

    def _delete_annotation(self, row):
        """Delete the annotation at the specified row."""
        annotation_id, annotation = self.model._get_annotation_id_and_dict_for_row_idx(
            row
        )
        if annotation is not None:
            annotation.delete_annotation()
        else:
            log.warning(
                f"Attempted to delete non-existent annotation ID {annotation_id}"
            )

    def get_application(self):
        return self.parent().application
