"""ui/redesign/filter_popup.py — per-column filter popup (funnel target).

Rendered when the user clicks a funnel icon next to a column header. See
``DONIG.md`` for the design rationale.

Two modes:
    * ``column_type='text'`` (default) → checkbox list of distinct values +
      internal search + "(Blank)" bucket for NULL / empty values.
    * ``column_type='date'`` → two date pickers (From / To) + a checkbox for
      "(Blank)".

The popup is intentionally decoupled from the database. Callers pass a
``values_provider`` callable (no args) that returns the current list of
distinct values for this column. The popup re-invokes it on every open so
cascading reflects the latest filter state — not a stale cache.
"""
from __future__ import annotations

from typing import Callable, Iterable, Sequence

from PyQt6.QtCore import QDate, Qt, pyqtSignal
from PyQt6.QtGui import QKeyEvent
from PyQt6.QtWidgets import (
    QCheckBox,
    QDateEdit,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ui.redesign.styles import (
    ACCENT_PRIMARY,
    DATE_EDIT_QSS,
    FONT_FAMILY,
    SEARCH_INPUT_QSS,
)

# Sentinel displayed in the UI for NULL / empty string values. Users see
# this; the underlying filter value is Python ``None``.
BLANK_LABEL = "(Blank)"

# Keep the popup compact. Scrollable inner list handles long value lists.
_POPUP_MIN_WIDTH = 260
_POPUP_MAX_WIDTH = 340
_LIST_MAX_HEIGHT = 260


_POPUP_QSS = f"""
QDialog#FilterPopup {{
    background-color: rgba(255, 255, 255, 0.98);
    border: 1px solid rgba(99, 82, 221, 0.24);
    border-radius: 10px;
}}
QLabel#FilterPopupTitle {{
    color: #2D1F7A;
    font-family: {FONT_FAMILY};
    font-size: 13px;
    font-weight: bold;
}}
QPushButton#FilterPopupLink {{
    background: transparent;
    border: none;
    color: {ACCENT_PRIMARY};
    font-family: {FONT_FAMILY};
    font-size: 11px;
    padding: 0px 4px;
}}
QPushButton#FilterPopupLink:hover {{
    text-decoration: underline;
}}
QPushButton#FilterPopupPrimary {{
    background-color: {ACCENT_PRIMARY};
    color: white;
    border: none;
    border-radius: 6px;
    padding: 6px 14px;
    font-family: {FONT_FAMILY};
    font-size: 12px;
    font-weight: bold;
}}
QPushButton#FilterPopupPrimary:hover {{
    background-color: #5244B3;
}}
QPushButton#FilterPopupSecondary {{
    background-color: rgba(99, 82, 221, 0.08);
    color: #2D1F7A;
    border: 1px solid rgba(99, 82, 221, 0.18);
    border-radius: 6px;
    padding: 6px 14px;
    font-family: {FONT_FAMILY};
    font-size: 12px;
}}
QPushButton#FilterPopupSecondary:hover {{
    background-color: rgba(99, 82, 221, 0.14);
}}
QCheckBox {{
    color: #2D1F7A;
    font-family: {FONT_FAMILY};
    font-size: 12px;
    padding: 2px 4px;
}}
QCheckBox:hover {{
    background-color: rgba(99, 82, 221, 0.06);
    border-radius: 4px;
}}
QScrollArea {{
    background: transparent;
    border: 1px solid rgba(99, 82, 221, 0.12);
    border-radius: 6px;
}}
"""


class FilterPopup(QDialog):
    """Popup that gathers a filter selection and emits it on Apply.

    Signals:
        applied: Emitted on Apply click. For text columns the payload is
            a ``list[str | None]`` — values checked by the user (None in
            the list means the "(Blank)" bucket is selected). For date
            columns the payload is ``tuple[str | None, str | None, bool]``
            → ``(from_iso, to_iso, include_blank)``.
        cleared: Emitted on Clear click. No payload — caller should drop
            this column's filter entry entirely.
    """

    applied = pyqtSignal(object)
    cleared = pyqtSignal()

    def __init__(
        self,
        *,
        column_name: str,
        display_name: str,
        column_type: str = "text",
        values_provider: Callable[[], Sequence] | None = None,
        initial_selection=None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._column_name = column_name
        self._display_name = display_name
        self._column_type = "date" if column_type == "date" else "text"
        self._values_provider = values_provider
        self._initial_selection = initial_selection

        # Frameless tool popup — clicking outside dismisses (Qt.Popup).
        self.setObjectName("FilterPopup")
        self.setWindowFlag(Qt.WindowType.Popup)
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
        self.setStyleSheet(_POPUP_QSS)
        self.setMinimumWidth(_POPUP_MIN_WIDTH)
        self.setMaximumWidth(_POPUP_MAX_WIDTH)

        self._build_ui()
        self._load_values()

    # ── Layout ────────────────────────────────────────────────────────
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)

        # Title + Clear link
        header_row = QHBoxLayout()
        header_row.setContentsMargins(0, 0, 0, 0)
        title = QLabel(f"Filter: {self._display_name}")
        title.setObjectName("FilterPopupTitle")
        header_row.addWidget(title)
        header_row.addStretch(1)
        clear_link = QPushButton("Clear")
        clear_link.setObjectName("FilterPopupLink")
        clear_link.setCursor(Qt.CursorShape.PointingHandCursor)
        clear_link.clicked.connect(self._on_clear)
        header_row.addWidget(clear_link)
        root.addLayout(header_row)

        if self._column_type == "date":
            self._build_date_body(root)
        else:
            self._build_text_body(root)

        # Footer: Apply / Cancel
        footer = QHBoxLayout()
        footer.addStretch(1)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.setObjectName("FilterPopupSecondary")
        cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel_btn.clicked.connect(self.reject)
        apply_btn = QPushButton("Apply")
        apply_btn.setObjectName("FilterPopupPrimary")
        apply_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        apply_btn.clicked.connect(self._on_apply)
        apply_btn.setDefault(True)
        footer.addWidget(cancel_btn)
        footer.addWidget(apply_btn)
        root.addLayout(footer)

    def _build_text_body(self, root: QVBoxLayout) -> None:
        self._search_input = QLineEdit()
        self._search_input.setPlaceholderText("Search…")
        self._search_input.setStyleSheet(SEARCH_INPUT_QSS)
        self._search_input.textChanged.connect(self._on_search_changed)
        root.addWidget(self._search_input)

        # Select all / Clear helpers
        helper_row = QHBoxLayout()
        helper_row.setContentsMargins(0, 0, 0, 0)
        sel_all = QPushButton("Select all")
        sel_all.setObjectName("FilterPopupLink")
        sel_all.setCursor(Qt.CursorShape.PointingHandCursor)
        sel_all.clicked.connect(lambda: self._set_all_checkboxes(True))
        clear_all = QPushButton("Clear")
        clear_all.setObjectName("FilterPopupLink")
        clear_all.setCursor(Qt.CursorShape.PointingHandCursor)
        clear_all.clicked.connect(lambda: self._set_all_checkboxes(False))
        helper_row.addWidget(sel_all)
        helper_row.addStretch(1)
        helper_row.addWidget(clear_all)
        root.addLayout(helper_row)

        # Scrollable checkbox list
        self._list_host = QWidget()
        self._list_layout = QVBoxLayout(self._list_host)
        self._list_layout.setContentsMargins(6, 6, 6, 6)
        self._list_layout.setSpacing(2)
        self._list_layout.addStretch(1)

        scroll = QScrollArea()
        scroll.setWidget(self._list_host)
        scroll.setWidgetResizable(True)
        scroll.setMaximumHeight(_LIST_MAX_HEIGHT)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        root.addWidget(scroll)

        self._checkboxes: list[QCheckBox] = []

    def _build_date_body(self, root: QVBoxLayout) -> None:
        initial_from, initial_to, include_blank = self._parse_initial_date()

        from_row = QHBoxLayout()
        from_row.addWidget(QLabel("From:"))
        self._from_edit = QDateEdit()
        self._from_edit.setCalendarPopup(True)
        self._from_edit.setDisplayFormat("yyyy-MM-dd")
        self._from_edit.setSpecialValueText(" ")  # blank state support
        self._from_edit.setStyleSheet(DATE_EDIT_QSS)
        self._from_edit.setMinimumDate(QDate(1970, 1, 1))
        if initial_from:
            qd = QDate.fromString(initial_from, "yyyy-MM-dd")
            if qd.isValid():
                self._from_edit.setDate(qd)
            else:
                self._from_edit.setDate(self._from_edit.minimumDate())
        else:
            self._from_edit.setDate(self._from_edit.minimumDate())
        from_row.addWidget(self._from_edit)
        root.addLayout(from_row)

        to_row = QHBoxLayout()
        to_row.addWidget(QLabel("To:"))
        self._to_edit = QDateEdit()
        self._to_edit.setCalendarPopup(True)
        self._to_edit.setDisplayFormat("yyyy-MM-dd")
        self._to_edit.setSpecialValueText(" ")
        self._to_edit.setStyleSheet(DATE_EDIT_QSS)
        self._to_edit.setMinimumDate(QDate(1970, 1, 1))
        if initial_to:
            qd = QDate.fromString(initial_to, "yyyy-MM-dd")
            if qd.isValid():
                self._to_edit.setDate(qd)
            else:
                self._to_edit.setDate(self._to_edit.minimumDate())
        else:
            self._to_edit.setDate(self._to_edit.minimumDate())
        to_row.addWidget(self._to_edit)
        root.addLayout(to_row)

        self._blank_checkbox = QCheckBox(f"Include {BLANK_LABEL}")
        self._blank_checkbox.setChecked(bool(include_blank))
        root.addWidget(self._blank_checkbox)

    # ── Data loading ──────────────────────────────────────────────────
    def _load_values(self) -> None:
        if self._column_type != "text":
            return
        values: Iterable = []
        if self._values_provider is not None:
            try:
                values = self._values_provider() or []
            except Exception:
                # Provider failure shouldn't crash the popup — leave list
                # empty so user sees an empty state rather than a traceback.
                values = []
        selected_set = {
            v for v in (self._initial_selection or []) if v is not None
        }
        select_blank = (
            self._initial_selection is not None
            and any(v is None for v in self._initial_selection)
        )
        # Drop any existing checkboxes (defensive — load_values may be
        # called more than once if the popup is ever recycled).
        for cb in self._checkboxes:
            cb.setParent(None)
        self._checkboxes = []

        for v in values:
            if v is None:
                cb = QCheckBox(BLANK_LABEL)
                cb.setProperty("filter_value", None)
                cb.setChecked(select_blank)
            else:
                cb = QCheckBox(str(v))
                cb.setProperty("filter_value", str(v))
                cb.setChecked(str(v) in selected_set)
            # Insert before the trailing stretch so the layout keeps tidy.
            insert_idx = max(0, self._list_layout.count() - 1)
            self._list_layout.insertWidget(insert_idx, cb)
            self._checkboxes.append(cb)

    # ── Behaviour ─────────────────────────────────────────────────────
    def _on_search_changed(self, text: str) -> None:
        needle = (text or "").strip().casefold()
        for cb in self._checkboxes:
            if not needle:
                cb.setVisible(True)
            else:
                cb.setVisible(needle in cb.text().casefold())

    def _set_all_checkboxes(self, checked: bool) -> None:
        for cb in self._checkboxes:
            if cb.isVisible():
                cb.setChecked(checked)

    def _on_apply(self) -> None:
        if self._column_type == "date":
            payload = self._collect_date_payload()
        else:
            payload = self._collect_text_payload()
        self.applied.emit(payload)
        self.accept()

    def _on_clear(self) -> None:
        self.cleared.emit()
        self.accept()

    # ── Payload helpers ───────────────────────────────────────────────
    def _collect_text_payload(self) -> list:
        out: list = []
        for cb in self._checkboxes:
            if cb.isChecked():
                v = cb.property("filter_value")
                # Pickled None survives QVariant round-trip as None.
                out.append(v)
        return out

    def _collect_date_payload(self) -> tuple:
        from_val = self._qdate_to_iso(self._from_edit)
        to_val = self._qdate_to_iso(self._to_edit)
        include_blank = self._blank_checkbox.isChecked()
        return (from_val, to_val, include_blank)

    @staticmethod
    def _qdate_to_iso(edit: QDateEdit) -> str | None:
        qd = edit.date()
        if qd == edit.minimumDate():
            # User left this bound blank.
            return None
        return qd.toString("yyyy-MM-dd")

    def _parse_initial_date(self) -> tuple[str | None, str | None, bool]:
        init = self._initial_selection
        if isinstance(init, (tuple, list)) and len(init) >= 2:
            _from = init[0] if init[0] else None
            _to = init[1] if init[1] else None
            _blank = bool(init[2]) if len(init) >= 3 else False
            return _from, _to, _blank
        return None, None, False

    # ── Keyboard affordance ───────────────────────────────────────────
    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.reject()
            return
        super().keyPressEvent(event)
