"""Dialogs for adding custom columns and per-column filtering (annotations table)."""

from PyQt6.QtCore import QSettings, Qt
from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .custom_columns import (
    ColumnFilter,
    CustomColumnDef,
    decode_columns,
    encode_columns,
)
from .ui_constants import SETTINGS_ORGANIZATION, SETTINGS_APPLICATION

RECENT_KEY = "recentCustomColumns"
MAX_RECENT = 10


def load_recent_columns() -> list[CustomColumnDef]:
    settings = QSettings(SETTINGS_ORGANIZATION, SETTINGS_APPLICATION)
    return decode_columns(settings.value(RECENT_KEY, "", type=str))


def save_recent_column(defn: CustomColumnDef) -> None:
    recents = [c for c in load_recent_columns() if c != defn]
    recents.insert(0, defn)
    settings = QSettings(SETTINGS_ORGANIZATION, SETTINGS_APPLICATION)
    settings.setValue(RECENT_KEY, encode_columns(recents[:MAX_RECENT]))


class AddCustomColumnDialog(QDialog):
    """Prompt for a column header name and a json path; offer recent presets."""

    def __init__(self, parent=None, name: str = "", json_path: str = ""):
        super().__init__(parent)
        self.setWindowTitle("Add Custom Column")
        self.result_def: CustomColumnDef | None = None
        layout = QVBoxLayout(self)
        recents = load_recent_columns()
        if recents:
            layout.addWidget(QLabel("Recent columns (click to fill):"))
            from PyQt6.QtWidgets import QPushButton

            row = QHBoxLayout()
            for defn in recents[:5]:
                btn = QPushButton(f"{defn.name}")
                btn.clicked.connect(
                    lambda checked, d=defn: (
                        self.name_edit.setText(d.name),
                        self.path_edit.setText(d.json_path),
                    )
                )
                row.addWidget(btn)
            layout.addLayout(row)
        form = QFormLayout()
        self.name_edit = QLineEdit(name)
        self.name_edit.setPlaceholderText("Column header, e.g. SNR")
        self.path_edit = QLineEdit(json_path)
        self.path_edit.setPlaceholderText("JSON path, e.g. metrics.snr_db or tx.mode")
        form.addRow("Display name:", self.name_edit)
        form.addRow("JSON path:", self.path_edit)
        layout.addLayout(form)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.name_edit.setFocus()

    def _on_accept(self):
        name = self.name_edit.text().strip()
        path = self.path_edit.text().strip()
        if not name or not path:
            self.name_edit.setStyleSheet("border: 2px solid red;" if not name else "")
            self.path_edit.setStyleSheet("" if name else "border: 2px solid red;")
            self.result_def = None
            return
        self.result_def = CustomColumnDef(name=name, json_path=path)
        save_recent_column(self.result_def)
        self.accept()


class ColumnFilterDialog(QDialog):
    """Filter editor with a type dropdown (owner spec):

    numeric column     -> "Numeric Range" (default) or "Substring Match"
    categorical column -> "Checkboxes" (default) or "Substring Match"

    ``result_filter`` is None after "Clear Filter" or an empty substring
    (caller pops the column's filter); otherwise a ``ColumnFilter``.
    """

    TYPE_LABELS = {
        "range": "Numeric Range",
        "values": "Checkboxes",
        "substring": "Substring Match",
    }

    def __init__(self, column_name: str, value_samples: list, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Filter “{column_name}”")
        self.result_filter: ColumnFilter | None = None
        numeric_vals = [
            v
            for v in value_samples
            if isinstance(v, (int, float)) and not isinstance(v, bool)
        ]
        self.is_numeric = len(numeric_vals) > 0 and all(
            v is None or isinstance(v, (int, float, bool)) for v in value_samples
        )
        self.eligible = (
            ["range", "substring"] if self.is_numeric else ["values", "substring"]
        )

        layout = QVBoxLayout(self)

        type_row = QHBoxLayout()
        type_row.addWidget(QLabel("Filter type:"))
        self.type_combo = QComboBox()
        for kind in self.eligible:
            self.type_combo.addItem(self.TYPE_LABELS[kind])
        type_row.addWidget(self.type_combo)
        type_row.addStretch(1)
        layout.addLayout(type_row)

        self.stack = QStackedWidget()
        self._pages: dict[str, QWidget] = {}

        # --- Numeric Range page (Min and/or Max) ---
        page = QWidget()
        row = QHBoxLayout(page)
        row.setContentsMargins(0, 0, 0, 0)
        self.min_edit = QLineEdit()
        self.max_edit = QLineEdit()
        if numeric_vals:
            lo, hi = (
                min(float(v) for v in numeric_vals),
                max(float(v) for v in numeric_vals),
            )
            self.min_edit.setPlaceholderText(f"min (data min: {lo:g})")
            self.max_edit.setPlaceholderText(f"max (data max: {hi:g})")
        row.addWidget(QLabel("Min:"))
        row.addWidget(self.min_edit)
        row.addWidget(QLabel("Max:"))
        row.addWidget(self.max_edit)
        self._pages["range"] = page
        self.stack.addWidget(page)

        # --- Checkboxes page (distinct values + Select All/None) ---
        page = QWidget()
        vbox = QVBoxLayout(page)
        vbox.setContentsMargins(0, 0, 0, 0)
        btn_row = QHBoxLayout()
        select_all = QPushButton("Select All")
        select_none = QPushButton("Select None")
        select_all.clicked.connect(lambda: self._set_all_checks(Qt.CheckState.Checked))
        select_none.clicked.connect(
            lambda: self._set_all_checks(Qt.CheckState.Unchecked)
        )
        btn_row.addWidget(select_all)
        btn_row.addWidget(select_none)
        btn_row.addStretch(1)
        vbox.addLayout(btn_row)
        self.value_list = QListWidget()
        distinct = sorted({str(v) for v in value_samples if v is not None})
        for text in distinct:
            item = QListWidgetItem(text)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked)
            self.value_list.addItem(item)
        vbox.addWidget(self.value_list)
        self._pages["values"] = page
        self.stack.addWidget(page)

        # --- Substring page ---
        page = QWidget()
        sub_row = QHBoxLayout(page)
        sub_row.setContentsMargins(0, 0, 0, 0)
        sub_row.addWidget(QLabel("Contains:"))
        self.substring_edit = QLineEdit()
        self.substring_edit.setPlaceholderText("Row matches if its value contains…")
        sub_row.addWidget(self.substring_edit)
        self._pages["substring"] = page
        self.stack.addWidget(page)

        layout.addWidget(self.stack)
        self.type_combo.currentIndexChanged.connect(self._on_type_changed)
        self._on_type_changed(0)  # default = first eligible kind

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
            | QDialogButtonBox.StandardButton.RestoreDefaults
        )
        buttons.button(QDialogButtonBox.StandardButton.RestoreDefaults).setText(
            "Clear Filter"
        )
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        # Clear Filter must actually clear: result_filter None AND accept,
        # so _open_filter_dialog calls proxy.set_column_filter(col, None).
        buttons.button(QDialogButtonBox.StandardButton.RestoreDefaults).clicked.connect(
            self._on_clear_filter
        )
        layout.addWidget(buttons)

    def _on_type_changed(self, index: int):
        self.stack.setCurrentWidget(self._pages[self.eligible[index]])

    def _set_all_checks(self, state: Qt.CheckState):
        for i in range(self.value_list.count()):
            self.value_list.item(i).setCheckState(state)

    def _on_clear_filter(self):
        """Clear this column's filter: accept with result_filter=None."""
        self.result_filter = None
        self.accept()

    def _on_accept(self):
        kind = self.eligible[self.type_combo.currentIndex()]
        if kind == "range":
            lo = self.min_edit.text().strip()
            hi = self.max_edit.text().strip()
            try:
                lo_f = float(lo) if lo else None
                hi_f = float(hi) if hi else None
            except ValueError:
                QMessageBox.warning(self, "Filter", "Min/Max must be numeric.")
                return
            if lo_f is not None and hi_f is not None and lo_f > hi_f:
                QMessageBox.warning(self, "Filter", "Min must be <= Max.")
                return
            self.result_filter = ColumnFilter(kind="range", min=lo_f, max=hi_f)
        elif kind == "values":
            checked = {
                self.value_list.item(i).text()
                for i in range(self.value_list.count())
                if self.value_list.item(i).checkState() == Qt.CheckState.Checked
            }
            self.result_filter = ColumnFilter(
                kind="values", values=checked, exclude=False
            )
        else:  # substring
            text = self.substring_edit.text()
            self.result_filter = (
                ColumnFilter(kind="substring", substring=text) if text else None
            )
        self.accept()
