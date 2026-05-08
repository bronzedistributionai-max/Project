"""
ui/redesign/table_widget.py
Custom table implementation with dynamic columns, pagination, sorting,
inline editing, context menu, and selection support for the Glassmorphism redesign.

Uses fixed pixel widths per column with horizontal scrolling when columns
exceed the visible area. Header and row scroll positions are synced.
"""

from __future__ import annotations

import math
import logging
from typing import Any, Callable

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QComboBox, QScrollArea, QFrame, QSizePolicy, QCheckBox,
)
from PyQt6.QtCore import Qt, pyqtSignal, QPoint, QTimer
from PyQt6.QtGui import QColor, QPainter, QPen

from ui.redesign.styles import (
    TABLE_CARD_QSS, TABLE_HEADER_BAR_QSS,
    COMBO_BOX_QSS, COLUMN_HEADER_QSS, PAGINATION_BAR_QSS,
    PAGE_BTN_ACTIVE_QSS, PAGE_BTN_INACTIVE_QSS, PRIMARY_BTN_QSS,
    GHOST_BTN_QSS, ACTION_ICON_BTN_QSS, RECORD_COUNT_BADGE_QSS,
    SCROLLBAR_QSS, FONT_FAMILY, STATUS_BADGE_MAP, status_badge_qss,
    TEXT_DOTS, TEXT_HEADER_SEP,
    ROW_SELECTED_RGBA, ROW_HOVERED_RGBA, ROW_BORDER_RGBA,
    ACCENT_PRIMARY, OVERLAY_RGBA,
)

logger = logging.getLogger(__name__)

# Status sort order: Expired=0, Danger=1, Warning=2, Safe=3, N/A=4
_STATUS_SORT_ORDER = {"Expired": 0, "Danger": 1, "Warning": 2, "Safe": 3, "N/A": 4}

_NON_EDITABLE_COLS = frozenset({
    'id', 'days_remaining', 'deadline_status', 'status_name',
    'version', 'notified_today', 'last_notified', 'created_at',
    'exp_date_is_na', 'exp_date_invalid', 'status_color', 'is_monitored',
    'logo',
})

# Subtle row background tint by deadline status (12% opacity for glassmorphism harmony).
# Lazily initialised on first use so the import of DeadlineStatus is deferred.
_ROW_STATUS_TINT: dict | None = None

def _get_row_status_tint() -> dict:
    """Build row tint colors from user settings (cached until invalidated)."""
    global _ROW_STATUS_TINT
    if _ROW_STATUS_TINT is None:
        from utils.deadline_status import DeadlineStatus
        from utils import colors
        _ALPHA = 30  # subtle tint opacity
        tint = {}
        for status in (DeadlineStatus.EXPIRED, DeadlineStatus.DANGER,
                       DeadlineStatus.WARNING, DeadlineStatus.SAFE):
            hex_color = colors.get_row_color(status)
            qc = QColor(hex_color)
            qc.setAlpha(_ALPHA)
            tint[status] = qc
        _ROW_STATUS_TINT = tint
    return _ROW_STATUS_TINT


def invalidate_row_tint_cache() -> None:
    """Clear the cached row tint colors so they are rebuilt from settings."""
    global _ROW_STATUS_TINT
    _ROW_STATUS_TINT = None

# Fixed column widths (pixels) per role/type
_CHECKBOX_COL_WIDTH = 36
_ACTIONS_COL_WIDTH = 100
_COL_MARGINS = 32  # left 16 + right 16

# Minimum font size and maximum font size for table content
_MIN_FONT_SIZE = 9
_MAX_FONT_SIZE = 22
_DEFAULT_FONT_SIZE = 13


def _row_height(font_size: int) -> int:
    """Dynamic row height that scales with font size."""
    return max(48, font_size * 3 + 9)


def _header_height(font_size: int) -> int:
    """Dynamic header height that scales with font size."""
    return max(38, font_size * 2 + 12)


def _col_pixel_width(col: dict) -> int:
    """Compute fixed pixel width for a single column."""
    col_name = col.get('column_name', '')
    role = col.get('essential_role')
    ctype = col.get('column_type', 'text')
    # Virtual columns
    if col_name == 'id':
        return 50
    if col_name == 'days_remaining':
        return 70
    if role == 'trademark_name':
        return 200
    if ctype == 'date' or role == 'deadline':
        return 130
    if col_name == 'deadline_status' or ctype == 'deadline_status':
        return 100
    if col_name == 'status_name':
        return 120
    if role == 'country' or col_name == 'country':
        return 120
    return 140


def _deadline_status_sort_key(case: dict) -> int:
    label = _deadline_status_label(case)
    return _STATUS_SORT_ORDER.get(label, 4)


def _load_dynamic_columns() -> list[dict]:
    """Load visible columns from column_meta_db, injecting virtual columns.

    Virtual columns (id, days_remaining, status_name) mirror the original
    main_window.py behaviour — they are not stored in column_meta but are
    present in the data returned by cases_db.get_all_with_status().

    Returns list of dicts with keys: column_name, display_name, column_type, essential_role.
    Falls back to hardcoded essentials if column_meta_db is unavailable.
    """
    # ``_filterable`` (DONIG.md §4.2): gates the funnel icon on column
    # headers. Virtual columns default to False because they're computed
    # client-side and have no physical column behind them. Status is the
    # exception: it's virtual (populated via JOIN on status_types) but
    # user-filterable via a special path in main_window's filter popup.
    _ID_COL = {"column_name": "id", "display_name": "#", "column_type": "integer", "essential_role": None, "_virtual": True, "_filterable": False}
    _DAYS_COL = {"column_name": "days_remaining", "display_name": "Days", "column_type": "integer", "essential_role": None, "_virtual": True, "_filterable": False}
    _STATUS_COL = {"column_name": "status_name", "display_name": "Status", "column_type": "text", "essential_role": None, "_virtual": True, "_filterable": True}
    _DEADLINE_STATUS_COL = {"column_name": "deadline_status", "display_name": "Deadline", "column_type": "deadline_status", "essential_role": None, "_virtual": True, "_filterable": False}

    try:
        from modules import column_meta_db
        all_cols = column_meta_db.get_all()
        visible = [c for c in all_cols if c.get('is_visible', True)]
        if visible:
            # Inject virtual columns: id first, days_remaining after deadline, status_name last
            result: list[dict] = [_ID_COL]

            deadline_col = column_meta_db.get_column_for_role('deadline')
            for col in visible:
                result.append(col)
                if col['column_name'] == deadline_col:
                    result.append(_DAYS_COL)

            # If no deadline column found, still append days_remaining
            if not any(c['column_name'] == 'days_remaining' for c in result):
                result.append(_DAYS_COL)

            result.append(_STATUS_COL)
            result.append(_DEADLINE_STATUS_COL)
            return result
    except Exception as exc:
        logger.warning('Failed to load dynamic columns: %s — using fallback', exc)

    # Fallback: hardcoded essential columns with virtuals
    return [
        _ID_COL,
        {"column_name": "mark_text", "display_name": "Mark Name", "column_type": "text", "essential_role": "trademark_name"},
        {"column_name": "country", "display_name": "Country", "column_type": "text", "essential_role": "country"},
        {"column_name": "exp_date", "display_name": "Expiry Date", "column_type": "date", "essential_role": "deadline"},
        _DAYS_COL,
        _STATUS_COL,
        _DEADLINE_STATUS_COL,
    ]


def _build_sort_key(col: dict) -> Callable[[dict], Any]:
    """Build a sort key function for a dynamic column."""
    col_name = col['column_name']
    role = col.get('essential_role')

    if role == 'trademark_name':
        return lambda c: str(c.get(col_name) or c.get("mark_text") or c.get("trademark") or "").lower()
    if col_name == 'deadline_status' or col.get('column_type') == 'deadline_status':
        return lambda c: _deadline_status_sort_key(c)

    # Numeric columns — sort by numeric value (None/invalid → large number)
    if col_name in ('id', 'days_remaining') or col.get('column_type') == 'integer':
        def _num_key(c, _cn=col_name):
            v = c.get(_cn)
            if v is None:
                return 999_999_999
            try:
                return int(v)
            except (ValueError, TypeError):
                return 999_999_999
        return _num_key

    # Generic sort: lower-case string comparison
    return lambda c: str(c.get(col_name) or "").lower()


class _StatusBadge(QLabel):
    """Inline badge pill for deadline status column — uses user-configured colors."""

    # Map badge text to DeadlineStatus enum (lazy import)
    _TEXT_TO_STATUS = None

    @classmethod
    def _get_status_map(cls):
        if cls._TEXT_TO_STATUS is None:
            from utils.deadline_status import DeadlineStatus
            cls._TEXT_TO_STATUS = {
                "Expired": DeadlineStatus.EXPIRED,
                "Danger": DeadlineStatus.DANGER,
                "Warning": DeadlineStatus.WARNING,
                "Safe": DeadlineStatus.SAFE,
                "N/A": DeadlineStatus.NA,
            }
        return cls._TEXT_TO_STATUS

    def __init__(self, status_text: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setText(status_text)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)

        # Read color from user settings (not hardcoded)
        status_map = self._get_status_map()
        status_enum = status_map.get(status_text)
        if status_enum is not None:
            from utils import colors
            hex_color = colors.get_row_color(status_enum)
            qc = QColor(hex_color)
            bg = f"rgba({qc.red()}, {qc.green()}, {qc.blue()}, 0.10)"
            self.setStyleSheet(status_badge_qss(bg, hex_color))
        else:
            info = STATUS_BADGE_MAP.get(status_text, STATUS_BADGE_MAP["N/A"])
            self.setStyleSheet(status_badge_qss(info["bg"], info["color"]))

        self.setFixedHeight(22)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)


class _ColumnHeaders(QWidget):
    """Column headers row with sort support — uses fixed pixel widths."""

    sort_clicked = pyqtSignal(str)  # emits column_name (DB name, not display)
    header_context_menu = pyqtSignal(QPoint)  # emits global_pos
    select_all_toggled = pyqtSignal(bool)  # emits checked state
    # Smart filter (DONIG.md §4.2): emitted when the user clicks the
    # per-column funnel button. Payload is the DB column name; the
    # receiver queries the anchor geometry via ``funnel_anchor(col_name)``.
    filter_clicked = pyqtSignal(str)

    def __init__(self, columns: list[dict], col_widths: list[int], font_size: int = _DEFAULT_FONT_SIZE, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("ColumnHeaders")
        self.setStyleSheet(COLUMN_HEADER_QSS)
        self.setFixedHeight(_header_height(font_size))

        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(
            lambda pos: self.header_context_menu.emit(self.mapToGlobal(pos))
        )

        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(16, 0, 16, 0)
        self._layout.setSpacing(0)

        # Select All checkbox
        self._select_all_cb = QCheckBox(self)
        self._select_all_cb.setFixedWidth(_CHECKBOX_COL_WIDTH)
        self._select_all_cb.setStyleSheet(f"""
            QCheckBox {{
                spacing: 0px;
                padding-left: 8px;
            }}
            QCheckBox::indicator {{
                width: 16px;
                height: 16px;
                border: 1.5px solid rgba(99, 82, 221, 0.30);
                border-radius: 4px;
                background-color: rgba(255, 255, 255, 0.60);
            }}
            QCheckBox::indicator:checked {{
                background-color: #6352DD;
                border-color: #6352DD;
            }}
        """)
        self._select_all_cb.stateChanged.connect(
            lambda state: self.select_all_toggled.emit(state == Qt.CheckState.Checked.value)
        )
        self._layout.addWidget(self._select_all_cb)

        self._buttons: list[QPushButton] = []
        self._col_names: list[str] = []
        self._funnel_btns: dict[str, QPushButton] = {}
        self._col_is_date: dict[str, bool] = {}
        self._sort_column: str | None = None
        self._sort_ascending: bool = True

        header_font_size = max(9, font_size - 3)
        _FUNNEL_W = 22

        # Smart filter funnel QSS: unmistakably visible — solid chip at rest,
        # darker chip on hover, accent + chip when the column has an active
        # filter. Rebuilt 2026-04-18 after two user reports that subtle
        # colors made the affordance blend into the header background.
        _funnel_qss = f"""
            QPushButton {{
                background-color: rgba(99, 82, 221, 0.12);
                border: 1px solid rgba(99, 82, 221, 0.22);
                border-radius: 4px;
                padding: 0px;
                font-size: {header_font_size + 3}px;
                font-weight: bold;
                color: #5244B3;
                margin: 2px 0px;
            }}
            QPushButton:hover {{
                background-color: rgba(99, 82, 221, 0.22);
                border-color: rgba(99, 82, 221, 0.36);
                color: #2D1F7A;
            }}
            QPushButton[active="true"] {{
                background-color: #6352DD;
                border-color: #6352DD;
                color: white;
            }}
        """

        # DONIG.md §4.2: a column gets a funnel iff ``_filterable`` is True
        # (or the flag is missing, in which case the default is "on" for any
        # real/physical column). Explicitly-unfilterable virtual columns
        # (id, days_remaining, deadline_status) show a spacer so the row
        # geometry stays stable.
        for i, col in enumerate(columns):
            display = col.get('display_name', col['column_name']).upper()
            col_name = col['column_name']
            filterable = col.get('_filterable', not col.get('_virtual'))
            col_type = (col.get('column_type') or '').lower()
            self._col_is_date[col_name] = col_type == 'date'

            # Wrap funnel button + text button in a single fixed-width
            # cell so the layout budget stays identical to the old
            # single-button layout (col_widths[i]).
            cell = QWidget(self)
            cell.setFixedWidth(col_widths[i])
            cell_layout = QHBoxLayout(cell)
            cell_layout.setContentsMargins(0, 0, 0, 0)
            # v4 polish (2026-04-20): spacing 2 → 4 between funnel and
            # text, leaving 2px breathing room on the right edge of
            # each cell. Without this the math was an exact fit
            # (btn_w + funnel_w + 2 = cell_w) → text felt visually
            # crowded against the next column. Total budget consumed:
            # funnel(22) + spacing(4) + btn(cell_w - 28) = cell_w - 2,
            # so 2px right padding stays as visual relief.
            cell_layout.setSpacing(4)

            # Header rebuild v4 (2026-04-20): the funnel is added BEFORE
            # the text button (LEFT-side placement, was RIGHT-side in v3).
            #
            # Why the move: with the funnel on the right edge of the
            # cell, it visually sat flush against the NEXT column's text,
            # making users think the chip belonged to the column to its
            # right (e.g. CONTINENT's chip looked like it belonged to
            # COUNTRIES). The geometry diagnostic (header-geometry log)
            # confirmed every funnel was created, sized, and within its
            # cell — yet the user-perceived "missing CONTINENT funnel"
            # turned out to be this adjacency illusion. Putting the
            # chip directly to the LEFT of the column name unambiguously
            # ties each chip to the column it filters.
            #
            # Row alignment: rows use single full-width widgets per
            # column (see _TableRow), so they align on cell boundaries
            # regardless of internal child order. Swapping funnel/text
            # order INSIDE each header cell does not break alignment.
            # v4 polish: -28 = -22 (funnel) - 4 (spacing) - 2 (right
            # breathing room). v3 used -24 which left 0 right padding.
            _btn_w = max(0, col_widths[i] - _FUNNEL_W - 6)

            if not filterable:
                # Spacer goes on the LEFT too so unfilterable columns
                # keep the same left-padding as filterable ones — this
                # is what keeps the column NAMES vertically aligned
                # across filterable / unfilterable headers.
                spacer = QWidget()
                spacer.setFixedWidth(_FUNNEL_W)
                cell_layout.addWidget(spacer)
            else:
                funnel = QPushButton("▾", cell)
                funnel.setFixedWidth(_FUNNEL_W)
                funnel.setMinimumWidth(_FUNNEL_W)
                funnel.setMaximumWidth(_FUNNEL_W)
                funnel.setCursor(Qt.CursorShape.PointingHandCursor)
                funnel.setToolTip(f"Filter {display}")
                funnel.setStyleSheet(_funnel_qss)
                funnel.setProperty("active", "false")
                funnel.setVisible(True)
                funnel.clicked.connect(
                    lambda checked, cn=col_name: self.filter_clicked.emit(cn)
                )
                cell_layout.addWidget(funnel)
                self._funnel_btns[col_name] = funnel

            btn = QPushButton(display, cell)
            btn.setSizePolicy(
                btn.sizePolicy().horizontalPolicy(),
                btn.sizePolicy().verticalPolicy(),
            )
            # Hard-cap the text button so total width fits without
            # layout tricks. Any overflow in the display text is elided
            # by Qt's internal drawing logic.
            btn.setMinimumWidth(0)
            btn.setFixedWidth(_btn_w)
            btn.setStyleSheet(f"""
                QPushButton {{
                    color: #8070C0;
                    font-family: {FONT_FAMILY};
                    font-size: {header_font_size}px;
                    font-weight: bold;
                    text-align: left;
                    border: none;
                    background: transparent;
                    padding: 0 4px;
                }}
                QPushButton:hover {{
                    color: #5244B3;
                }}
            """)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda checked, cn=col_name: self._on_sort_click(cn))
            cell_layout.addWidget(btn)

            # Diagnostic trail: log what we built for this column so we
            # can confirm from runtime logs whether mark_text got a funnel.
            try:
                logger.debug(
                    'header-build: col=%s filterable=%s btn_w=%d '
                    'funnel_created=%s',
                    col_name, filterable, _btn_w,
                    col_name in self._funnel_btns,
                )
            except Exception:
                pass

            self._buttons.append(btn)
            self._col_names.append(col_name)
            self._layout.addWidget(cell)

        # Funnel-visibility diagnostic (2026-04-20, v2):
        # ──────────────────────────────────────────────────────────────
        # Critical-review patch: v1 compared cell_actual vs col_widths[i]
        # — but both are the SAME fixed value we set, so the comparison
        # was a tautology. The informative measurements are the CHILDREN:
        # if Qt squeezed btn or funnel below their configured widths,
        # OR if funnel.x()+funnel.width() spills past cell.width(), THAT
        # is what causes a missing funnel. We capture btn + funnel + cell
        # for each column and defer a probe to the next event loop tick
        # so the layout pass has finished.
        #
        # Per-column output answers FIVE questions:
        #   btn_w_actual    = QPushButton.width() after layout (may shrink
        #                     if cell is squeezed).
        #   funnel_w_actual = funnel button.width() (likewise).
        #   cell_w_actual   = QWidget.width() of the cell wrapper.
        #   sum_children    = btn_w + funnel_w + spacing (2).
        #   funnel_within   = (funnel.x + funnel.width) <= cell.width.
        #
        # Decision matrix when we read continent's line:
        #   * cell_w < sum_children       → cell got squeezed (layout bug).
        #   * funnel_w == 0               → Qt collapsed it (zero-budget).
        #   * funnel_within == False       → funnel painted outside cell
        #                                    (right-edge clipping by parent).
        #   * funnel.isVisible() == False  → something hid it after build.
        #   * everything OK + still missing → paint/z-index/overlay.
        _spacing = 2  # cell_layout.setSpacing above
        _diagnostic_rows = []
        for i, col in enumerate(columns):
            cn = col.get('column_name', '')
            # Cell index in the parent layout: +1 for the SelectAll checkbox.
            item = self._layout.itemAt(i + 1)
            cell_widget = item.widget() if item is not None else None
            btn_widget = self._buttons[i] if i < len(self._buttons) else None
            funnel_widget = self._funnel_btns.get(cn)
            _diagnostic_rows.append(
                (cn, cell_widget, btn_widget, funnel_widget)
            )

        def _probe_geometry() -> None:
            for cn, cell_w, btn_w, funnel_w in _diagnostic_rows:
                if cell_w is None:
                    continue
                cell_actual = cell_w.width()
                btn_actual = btn_w.width() if btn_w is not None else -1
                if funnel_w is not None:
                    funnel_actual = funnel_w.width()
                    funnel_x = funnel_w.x()
                    funnel_visible = funnel_w.isVisible() and funnel_actual > 0
                    funnel_within = (funnel_x + funnel_actual) <= cell_actual
                else:
                    funnel_actual = 0
                    funnel_x = -1
                    funnel_visible = False
                    funnel_within = True  # no funnel → not relevant
                sum_children = btn_actual + (
                    funnel_actual + _spacing if funnel_actual > 0 else 0
                )
                logger.info(
                    'header-geometry: col=%s cell_w=%d btn_w=%d funnel_w=%d '
                    'sum_children=%d funnel_x=%d funnel_visible=%s '
                    'within_cell=%s',
                    cn, cell_actual, btn_actual, funnel_actual,
                    sum_children, funnel_x, funnel_visible, funnel_within,
                )

        # 0ms timer = run after current paint pass + layout settle.
        QTimer.singleShot(0, _probe_geometry)

        # Actions column header (not sortable)
        lbl = QLabel("ACT.")
        lbl.setStyleSheet(f"""
            QLabel {{
                color: #8070C0;
                font-family: {FONT_FAMILY};
                font-size: {header_font_size}px;
                font-weight: bold;
            }}
        """)
        lbl.setFixedWidth(_ACTIONS_COL_WIDTH)
        self._layout.addWidget(lbl)
        self._layout.addStretch()

        # Set total minimum width so horizontal scroll works
        total_w = _CHECKBOX_COL_WIDTH + sum(col_widths) + _ACTIONS_COL_WIDTH + _COL_MARGINS + 20
        self.setMinimumWidth(total_w)

    def set_select_all_checked(self, checked: bool) -> None:
        """Update the select-all checkbox without emitting signals."""
        self._select_all_cb.blockSignals(True)
        self._select_all_cb.setChecked(checked)
        self._select_all_cb.blockSignals(False)

    # ── Smart filter (DONIG.md §4.2) public surface ──────────────────
    def set_active_filter_columns(self, active: set[str]) -> None:
        """Mark the funnel icon on the given columns as active.

        Called by the table host whenever the filter state changes so the
        header reflects it. Columns not in ``active`` revert to subtle.
        """
        for cn, btn in self._funnel_btns.items():
            is_active = "true" if cn in active else "false"
            if btn.property("active") != is_active:
                btn.setProperty("active", is_active)
                # Repolish so dynamic property-based QSS updates apply.
                btn.style().unpolish(btn)
                btn.style().polish(btn)

    def funnel_anchor(self, column_name: str) -> QPoint | None:
        """Return a global position suitable for anchoring the filter popup
        just below the column's funnel button. None if unknown column.
        """
        btn = self._funnel_btns.get(column_name)
        if btn is None:
            return None
        return btn.mapToGlobal(btn.rect().bottomRight())

    def is_date_column(self, column_name: str) -> bool:
        """Whether the column type is 'date' (drives popup mode selection)."""
        return bool(self._col_is_date.get(column_name, False))

    def _on_sort_click(self, col_name: str) -> None:
        if self._sort_column == col_name:
            self._sort_ascending = not self._sort_ascending
        else:
            self._sort_column = col_name
            self._sort_ascending = True
        self._update_labels()
        self.sort_clicked.emit(col_name)

    def _update_labels(self) -> None:
        for btn, cn in zip(self._buttons, self._col_names):
            base_text = btn.text().replace(" ▲", "").replace(" ▼", "")
            if cn == self._sort_column:
                arrow = " ▲" if self._sort_ascending else " ▼"
                btn.setText(base_text + arrow)
            else:
                btn.setText(base_text)

    def get_sort_state(self) -> tuple[str | None, bool]:
        return self._sort_column, self._sort_ascending

    def clear_sort(self) -> None:
        self._sort_column = None
        self._sort_ascending = True
        self._update_labels()


class _TableRow(QWidget):
    """Single table row with fixed-width columns."""

    edit_clicked = pyqtSignal(int)
    delete_clicked = pyqtSignal(int)
    context_menu_requested = pyqtSignal(int, object)
    selection_toggled = pyqtSignal(int, bool)
    inline_edit_requested = pyqtSignal(int, str, object)

    def __init__(
        self,
        case: dict,
        columns: list[dict],
        col_widths: list[int],
        selected: bool = False,
        font_size: int = _DEFAULT_FONT_SIZE,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._case = case
        self._case_id = case.get("id", 0)
        self._selected = selected
        self._columns = columns
        self._deadline_status = case.get("deadline_status")
        self.setFixedHeight(_row_height(font_size))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._hovered = False
        self._context_menu_active = False

        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._on_context_menu)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 0, 16, 0)
        layout.setSpacing(0)

        # Row selection checkbox
        self._checkbox = QCheckBox(self)
        self._checkbox.setFixedWidth(_CHECKBOX_COL_WIDTH)
        self._checkbox.setChecked(selected)
        self._checkbox.setStyleSheet(f"""
            QCheckBox {{
                spacing: 0px;
                padding-left: 8px;
            }}
            QCheckBox::indicator {{
                width: 16px;
                height: 16px;
                border: 1.5px solid rgba(99, 82, 221, 0.25);
                border-radius: 4px;
                background-color: rgba(255, 255, 255, 0.50);
            }}
            QCheckBox::indicator:checked {{
                background-color: #6352DD;
                border-color: #6352DD;
            }}
        """)
        self._checkbox.stateChanged.connect(self._on_checkbox_changed)
        layout.addWidget(self._checkbox)

        for i, col in enumerate(columns):
            col_name = col['column_name']
            role = col.get('essential_role')
            col_type = col.get('column_type', 'text')
            raw_val = case.get(col_name, "")

            # Clean deadline display value: strip prefixes + format as ISO
            if role == 'deadline' and raw_val:
                raw_val = self._clean_deadline_display(raw_val)

            if role == 'trademark_name':
                widget = self._build_mark_name_cell(case, raw_val, font_size)
            elif col_name == 'deadline_status' or col_type == 'deadline_status':
                widget = self._build_deadline_status_cell(case)
            elif col_name == 'status_name':
                widget = self._build_generic_cell(raw_val, col, font_size)
            elif role == 'country' or col_name == 'country':
                widget = self._build_country_cell(raw_val, font_size)
            else:
                widget = self._build_generic_cell(raw_val, col, font_size)

            # Highlight invalid deadline values with red text
            if role == 'deadline' and case.get('exp_date_invalid'):
                widget.setStyleSheet(widget.styleSheet().replace(
                    'color: #5244B3',
                    'color: #DC3636',
                ))
                widget.setToolTip('تنسيق التاريخ غير صالح — افتح القضية للتعديل')

            # Make cell double-clickable for inline edit
            widget.setProperty("_col_name", col_name)
            widget.setProperty("_col_val", raw_val)
            if col_name in _NON_EDITABLE_COLS:
                widget.setCursor(Qt.CursorShape.PointingHandCursor)
                widget.setToolTip("Double-click to open case form")
            else:
                widget.setCursor(Qt.CursorShape.IBeamCursor)
                widget.setToolTip("Double-click to edit")
            # F-008 fix: accept the event to prevent propagation to parent,
            # and call the original handler for proper Qt event chain.
            def _make_dblclick_handler(cn, v):
                def handler(ev):
                    self.inline_edit_requested.emit(self._case_id, cn, v)
                    ev.accept()
                return handler
            widget.mouseDoubleClickEvent = _make_dblclick_handler(col_name, raw_val)
            widget.setFixedWidth(col_widths[i])
            layout.addWidget(widget)

        # Actions column
        actions = QWidget(self)
        actions.setFixedWidth(_ACTIONS_COL_WIDTH)
        actions_layout = QHBoxLayout(actions)
        actions_layout.setContentsMargins(4, 0, 4, 0)
        actions_layout.setSpacing(6)

        edit_btn = QPushButton("✎", actions)
        edit_btn.setToolTip("Edit")
        edit_btn.setStyleSheet(ACTION_ICON_BTN_QSS)
        edit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        edit_btn.clicked.connect(lambda: self.edit_clicked.emit(self._case_id))
        actions_layout.addWidget(edit_btn)

        del_btn = QPushButton("✕", actions)
        del_btn.setToolTip("Delete")
        del_btn.setStyleSheet(ACTION_ICON_BTN_QSS.replace(
            'color: #6352DD', 'color: #DC3636'
        ))
        del_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        del_btn.clicked.connect(lambda: self.delete_clicked.emit(self._case_id))
        actions_layout.addWidget(del_btn)

        actions_layout.addStretch()
        layout.addWidget(actions)
        layout.addStretch()

        # Set total minimum width so horizontal scroll works
        total_w = _CHECKBOX_COL_WIDTH + sum(col_widths) + _ACTIONS_COL_WIDTH + _COL_MARGINS + 20
        self.setMinimumWidth(total_w)

    def _on_checkbox_changed(self, state: int) -> None:
        checked = state == Qt.CheckState.Checked.value
        self._selected = checked
        self.selection_toggled.emit(self._case_id, checked)
        self.update()

    def _build_mark_name_cell(self, case: dict, raw_val: Any, font_size: int) -> QWidget:
        col1 = QWidget()
        col1_layout = QVBoxLayout(col1)
        col1_layout.setContentsMargins(4, 4, 8, 4)
        col1_layout.setSpacing(2)

        mark_name = raw_val or case.get("mark_text") or case.get("trademark") or case.get("trademark_name") or case.get("mark_name", "—")
        name_label = QLabel(str(mark_name))
        name_label.setStyleSheet(f"""
            QLabel {{
                font-family: {FONT_FAMILY};
                font-size: {font_size}px;
                font-weight: bold;
                color: #2D1F7A;
                background: transparent;
            }}
        """)
        col1_layout.addWidget(name_label)

        class_info = case.get("class_info") or case.get("classes") or case.get("class") or case.get("nice_class", "")
        class_label = QLabel(str(class_info) if class_info else "")
        class_label.setStyleSheet(f"""
            QLabel {{
                font-family: {FONT_FAMILY};
                font-size: {max(font_size - 3, 9)}px;
                color: #9B8FD4;
                background: transparent;
            }}
        """)
        col1_layout.addWidget(class_label)
        return col1

    def _build_deadline_status_cell(self, case: dict) -> QWidget:
        status_text = _deadline_status_label(case)
        badge = _StatusBadge(status_text)
        container = QWidget()
        cl = QHBoxLayout(container)
        cl.setContentsMargins(4, 0, 0, 0)
        cl.addWidget(badge)
        cl.addStretch()
        return container

    def _build_country_cell(self, raw_val: Any, font_size: int) -> QWidget:
        country = str(raw_val) if raw_val else "—"
        flag = _country_flag(country)
        lbl = QLabel(f"{flag} {country}")
        lbl.setStyleSheet(f"""
            QLabel {{
                font-family: {FONT_FAMILY};
                font-size: {font_size - 1}px;
                color: #5244B3;
                background: transparent;
                padding: 0 4px;
            }}
        """)
        return lbl

    @staticmethod
    def _clean_deadline_display(raw_val) -> str:
        """Clean deadline value for display: strip prefixes and format as ISO."""
        from utils.date_utils import clean_deadline, to_date
        cleaned = clean_deadline(raw_val)
        try:
            parsed = to_date(cleaned)
            if parsed is not None:
                return parsed.isoformat()
        except Exception:
            pass
        return cleaned  # return cleaned text even if parsing fails

    def _build_generic_cell(self, raw_val: Any, col: dict, font_size: int) -> QWidget:
        text = str(raw_val) if raw_val else "—"
        full_text = text  # preserve for tooltip
        # Replace newlines with space for single-line display
        text = text.replace('\n', ' ').replace('\r', ' ')
        lbl = QLabel(text)
        lbl.setStyleSheet(f"""
            QLabel {{
                font-family: {FONT_FAMILY};
                font-size: {font_size - 1}px;
                color: #5244B3;
                background: transparent;
                padding: 0 4px;
            }}
        """)
        lbl.setWordWrap(False)
        if len(full_text) > 18:
            lbl.setToolTip(full_text)
        return lbl

    def _on_context_menu(self, pos) -> None:
        self._context_menu_active = True
        self._hovered = True
        self.update()
        global_pos = self.mapToGlobal(pos)
        self.context_menu_requested.emit(self._case_id, global_pos)

    def clear_context_menu_active(self) -> None:
        """Call after context menu closes to restore normal hover behaviour."""
        self._context_menu_active = False
        self._hovered = self.underMouse()
        self.update()

    def mousePressEvent(self, event) -> None:
        """Ctrl+Click to toggle selection."""
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self._checkbox.setChecked(not self._checkbox.isChecked())
        else:
            super().mousePressEvent(event)

    def set_selected(self, selected: bool) -> None:
        self._selected = selected
        self.update()

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()

    def leaveEvent(self, event) -> None:
        if not self._context_menu_active:
            self._hovered = False
            self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        # Deadline-status background tint (subtle, 12% opacity)
        status_color = _get_row_status_tint().get(self._deadline_status)
        if status_color and not self._selected:
            p.fillRect(self.rect(), status_color)

        if self._selected:
            p.fillRect(self.rect(), QColor(*ROW_SELECTED_RGBA))
        elif self._hovered:
            p.fillRect(self.rect(), QColor(*ROW_HOVERED_RGBA))
        # Bottom border
        p.setPen(QPen(QColor(*ROW_BORDER_RGBA), 1))
        p.drawLine(16, self.height() - 1, self.width() - 16, self.height() - 1)
        p.end()


class _EmptyState(QWidget):
    """Empty state displayed when there are no records or no filter results."""

    add_clicked = pyqtSignal()
    import_clicked = pyqtSignal()
    clear_filters_clicked = pyqtSignal()

    def __init__(self, mode: str = "no_data", parent: QWidget | None = None) -> None:
        """mode: 'no_data' (database is empty) or 'no_results' (filters returned nothing)."""
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.setSpacing(12)

        is_no_results = mode == "no_results"

        icon_text = "🔍" if is_no_results else "📋"
        icon_container = QLabel(icon_text)
        icon_container.setFixedSize(56, 56)
        icon_container.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_container.setStyleSheet(f"""
            QLabel {{
                background-color: rgba(99, 82, 221, 0.06);
                border: 1.5px dashed rgba(99, 82, 221, 0.20);
                border-radius: 14px;
                font-size: 22px;
            }}
        """)
        layout.addWidget(icon_container, 0, Qt.AlignmentFlag.AlignCenter)

        title_text = "No matching cases found" if is_no_results else "No trademark cases yet"
        title = QLabel(title_text)
        title.setStyleSheet(f"""
            QLabel {{
                font-family: {FONT_FAMILY};
                font-size: 14px;
                font-weight: bold;
                color: #2D1F7A;
            }}
        """)
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title)

        subtitle_text = (
            "Try adjusting your search or filters\n"
            "to find what you're looking for."
        ) if is_no_results else (
            "Start building your portfolio — add your first\n"
            "trademark or import from an Excel file."
        )
        subtitle = QLabel(subtitle_text)
        subtitle.setStyleSheet(f"""
            QLabel {{
                font-family: {FONT_FAMILY};
                font-size: 12px;
                color: #9B8FD4;
            }}
        """)
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        subtitle.setMaximumWidth(240)
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle, 0, Qt.AlignmentFlag.AlignCenter)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        btn_row.setAlignment(Qt.AlignmentFlag.AlignCenter)

        if is_no_results:
            clear_btn = QPushButton("Clear Filters", self)
            clear_btn.setStyleSheet(PRIMARY_BTN_QSS)
            clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            clear_btn.clicked.connect(self.clear_filters_clicked.emit)
            btn_row.addWidget(clear_btn)
        else:
            add_btn = QPushButton("+ Add Case", self)
            add_btn.setStyleSheet(PRIMARY_BTN_QSS)
            add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            add_btn.clicked.connect(self.add_clicked.emit)
            btn_row.addWidget(add_btn)

            import_btn = QPushButton("↑ Import Excel", self)
            import_btn.setStyleSheet(GHOST_BTN_QSS)
            import_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            import_btn.clicked.connect(self.import_clicked.emit)
            btn_row.addWidget(import_btn)

        layout.addLayout(btn_row)


class _PaginationBar(QWidget):
    """Pagination controls bar."""

    page_changed = pyqtSignal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("PaginationBar")
        self.setStyleSheet(PAGINATION_BAR_QSS)
        self.setFixedHeight(44)

        self._current_page = 1
        self._total_pages = 1
        self._total_items = 0
        self._page_size = 25

        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(16, 0, 16, 0)
        self._layout.setSpacing(6)

        self._info_label = QLabel("Showing 0–0 of 0 cases")
        self._info_label.setStyleSheet(f"""
            QLabel {{
                font-family: {FONT_FAMILY};
                font-size: 11px;
                color: #9B8FD4;
            }}
        """)
        self._layout.addWidget(self._info_label)
        self._layout.addStretch()

        self._buttons_container = QWidget()
        self._buttons_layout = QHBoxLayout(self._buttons_container)
        self._buttons_layout.setContentsMargins(0, 0, 0, 0)
        self._buttons_layout.setSpacing(4)
        self._layout.addWidget(self._buttons_container)

    def update_pagination(self, total_items: int, page_size: int, current_page: int) -> None:
        self._total_items = total_items
        self._page_size = page_size
        self._total_pages = max(1, math.ceil(total_items / page_size))
        self._current_page = max(1, min(current_page, self._total_pages))

        if total_items == 0:
            self._info_label.setText("Showing 0–0 of 0 cases")
        else:
            start = (self._current_page - 1) * page_size + 1
            end = min(self._current_page * page_size, total_items)
            self._info_label.setText(f"Showing {start}–{end} of {total_items} cases")

        self._rebuild_buttons()

    def _rebuild_buttons(self) -> None:
        while self._buttons_layout.count():
            child = self._buttons_layout.takeAt(0)
            if child.widget():
                child.widget().deleteLater()

        tp = self._total_pages
        cp = self._current_page

        if tp <= 1:
            return

        self._add_nav_btn("«", 1, cp == 1)
        self._add_nav_btn("<", cp - 1, cp == 1)
        pages = _compute_page_range(cp, tp)

        for pg in pages:
            if pg == -1:
                dots = QLabel("…")
                dots.setStyleSheet(f"QLabel {{ color: {TEXT_DOTS}; font-family: {FONT_FAMILY}; font-size: 11px; }}")
                dots.setFixedSize(20, 30)
                dots.setAlignment(Qt.AlignmentFlag.AlignCenter)
                self._buttons_layout.addWidget(dots)
            else:
                btn = QPushButton(str(pg), self._buttons_container)
                btn.setFixedSize(30, 30)
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                if pg == cp:
                    btn.setStyleSheet(PAGE_BTN_ACTIVE_QSS)
                else:
                    btn.setStyleSheet(PAGE_BTN_INACTIVE_QSS)
                    btn.clicked.connect(lambda checked, p=pg: self._go_to_page(p))
                self._buttons_layout.addWidget(btn)

        self._add_nav_btn(">", cp + 1, cp == tp)
        self._add_nav_btn("»", tp, cp == tp)

    def _add_nav_btn(self, text: str, target_page: int, disabled: bool) -> None:
        btn = QPushButton(text, self._buttons_container)
        btn.setFixedSize(30, 30)
        btn.setStyleSheet(PAGE_BTN_INACTIVE_QSS)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setEnabled(not disabled)
        if not disabled:
            btn.clicked.connect(lambda: self._go_to_page(target_page))
        self._buttons_layout.addWidget(btn)

    def _go_to_page(self, page: int) -> None:
        if page != self._current_page:
            self._current_page = page
            self.page_changed.emit(page)


def _compute_page_range(current: int, total: int) -> list[int]:
    """Compute list of page numbers to show. -1 = ellipsis."""
    if total <= 7:
        return list(range(1, total + 1))

    pages: list[int] = []
    if current <= 4:
        pages = list(range(1, 6)) + [-1, total]
    elif current >= total - 3:
        pages = [1, -1] + list(range(total - 4, total + 1))
    else:
        pages = [1, -1, current - 1, current, current + 1, -1, total]
    return pages


class TableCard(QWidget):
    """Complete table card with dynamic columns, horizontal scroll, and pagination."""

    add_case_clicked = pyqtSignal()
    edit_case_clicked = pyqtSignal(int)
    delete_case_clicked = pyqtSignal(int)
    import_clicked = pyqtSignal()
    clear_filters_clicked = pyqtSignal()
    row_context_menu = pyqtSignal(int, object)
    header_context_menu = pyqtSignal(QPoint)
    inline_edit_requested = pyqtSignal(int, str, object)
    font_size_changed = pyqtSignal(int)
    page_size_changed = pyqtSignal(int)
    # Smart filter (DONIG.md §4.2): fired when the user clicks a funnel
    # icon next to a column header. Host widget opens the FilterPopup.
    column_filter_clicked = pyqtSignal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("TableCard")
        self.setStyleSheet(TABLE_CARD_QSS)

        self._all_cases: list[dict] = []
        self._filtered_cases: list[dict] = []
        self._current_page = 1
        self._page_size = 25
        self._sort_column: str | None = None
        self._sort_ascending: bool = True
        self._selected_case_ids: set[int] = set()
        self._font_size: int = _DEFAULT_FONT_SIZE

        # Load dynamic columns and compute pixel widths
        self._dynamic_columns: list[dict] = _load_dynamic_columns()
        self._col_widths: list[int] = [_col_pixel_width(c) for c in self._dynamic_columns]

        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(0)

        # 1. Header bar (with font size controls)
        self._header_bar = self._build_header_bar()
        self._layout.addWidget(self._header_bar)

        # 2. Batch action bar (hidden by default)
        self._batch_bar = self._build_batch_bar()
        self._batch_bar.hide()
        self._layout.addWidget(self._batch_bar)

        # 3. Column headers inside a scroll area (synced with rows)
        self._headers_scroll = QScrollArea()
        self._headers_scroll.setFixedHeight(_header_height(self._font_size) + 2)
        self._headers_scroll.setWidgetResizable(True)
        self._headers_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._headers_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._headers_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._headers_scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")

        self._col_headers = _ColumnHeaders(self._dynamic_columns, self._col_widths, self._font_size, parent=self)
        self._col_headers.sort_clicked.connect(self._on_sort_clicked)
        self._col_headers.header_context_menu.connect(self.header_context_menu.emit)
        self._col_headers.select_all_toggled.connect(self._on_select_all)
        self._col_headers.filter_clicked.connect(self.column_filter_clicked.emit)
        self._headers_scroll.setWidget(self._col_headers)
        self._layout.addWidget(self._headers_scroll)

        # 4. Rows area (scrollable — both directions)
        self._rows_scroll = QScrollArea()
        self._rows_scroll.setWidgetResizable(True)
        self._rows_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._rows_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._rows_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._rows_scroll.setStyleSheet(SCROLLBAR_QSS + "QScrollArea { background: transparent; border: none; }")

        self._rows_container = QWidget()
        self._rows_container.setStyleSheet("background: transparent;")
        self._rows_layout = QVBoxLayout(self._rows_container)
        self._rows_layout.setContentsMargins(0, 0, 0, 0)
        self._rows_layout.setSpacing(0)
        self._rows_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self._rows_scroll.setWidget(self._rows_container)
        self._layout.addWidget(self._rows_scroll, 1)

        # Sync horizontal scroll between headers and rows (bidirectional)
        self._rows_scroll.horizontalScrollBar().valueChanged.connect(
            self._headers_scroll.horizontalScrollBar().setValue
        )
        self._headers_scroll.horizontalScrollBar().valueChanged.connect(
            self._rows_scroll.horizontalScrollBar().setValue
        )

        # Empty state
        self._empty_state = _EmptyState(parent=self._rows_container)
        self._empty_state.add_clicked.connect(self.add_case_clicked.emit)
        self._empty_state.import_clicked.connect(self.import_clicked.emit)
        self._empty_state.hide()
        self._rows_layout.addWidget(self._empty_state)

        # 5. Pagination bar
        self._pagination = _PaginationBar(self)
        self._pagination.page_changed.connect(self._on_page_changed)
        self._layout.addWidget(self._pagination)

        # 6. Loading overlay (F-012) — semi-transparent overlay shown during reloads
        self._loading_overlay = QLabel("Loading\u2026", self)
        self._loading_overlay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        or_, og_, ob_, oa_ = OVERLAY_RGBA
        self._loading_overlay.setStyleSheet(f"""
            QLabel {{
                background: rgba({or_}, {og_}, {ob_}, {oa_});
                color: {ACCENT_PRIMARY};
                font-family: {FONT_FAMILY};
                font-size: 16px;
                font-weight: bold;
                border-radius: 8px;
            }}
        """)
        self._loading_overlay.hide()
        self._loading_in_progress = False  # re-entrancy guard (F-14)

    # ── Loading overlay helpers (F-012) ──────────────────────────────

    def _show_loading_overlay(self) -> None:
        """Show a semi-transparent 'Loading...' overlay on top of the table rows.

        Uses a re-entrancy guard (F-14): processEvents() can dispatch queued
        events that trigger another reload, causing recursive calls. The guard
        prevents nested entry.
        """
        if self._loading_in_progress:
            return
        self._loading_in_progress = True
        self._loading_overlay.setGeometry(self._rows_scroll.geometry())
        self._loading_overlay.raise_()
        self._loading_overlay.show()
        # F-018 fix: removed QApplication.processEvents(). It pumped the
        # event loop mid-set_cases(), allowing reentrant calls (debounced
        # reload timers, event_bus callbacks) to modify _all_cases and
        # _filtered_cases while the outer call was still executing. The
        # overlay becomes visible at the next natural event loop tick.

    def _hide_loading_overlay(self) -> None:
        """Hide the loading overlay."""
        self._loading_overlay.hide()
        self._loading_in_progress = False

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self._loading_overlay.isVisible():
            self._loading_overlay.setGeometry(self._rows_scroll.geometry())

    def _build_header_bar(self) -> QWidget:
        bar = QWidget()
        bar.setObjectName("TableHeaderBar")
        bar.setStyleSheet(TABLE_HEADER_BAR_QSS)
        bar.setFixedHeight(48)

        layout = QHBoxLayout(bar)
        layout.setContentsMargins(16, 0, 16, 0)
        layout.setSpacing(10)

        # Title (subordinate to page-level title)
        title = QLabel("Cases Table")
        title.setStyleSheet(f"""
            QLabel {{
                font-family: {FONT_FAMILY};
                font-size: 13px;
                font-weight: bold;
                color: #5244B3;
            }}
        """)
        layout.addWidget(title)

        # Record count badge
        self._count_badge = QLabel("0")
        self._count_badge.setStyleSheet(RECORD_COUNT_BADGE_QSS)
        layout.addWidget(self._count_badge)

        layout.addStretch()

        # Font size controls (grouped together)
        self._font_controls_container = QWidget()
        font_layout = QHBoxLayout(self._font_controls_container)
        font_layout.setContentsMargins(0, 0, 0, 0)
        font_layout.setSpacing(4)

        font_minus = QPushButton("\u2212", self._font_controls_container)  # −
        font_minus.setFixedSize(32, 32)
        font_minus.setStyleSheet(GHOST_BTN_QSS)
        font_minus.setCursor(Qt.CursorShape.PointingHandCursor)
        font_minus.setToolTip("Decrease font size")
        font_minus.clicked.connect(self._decrease_font)
        font_layout.addWidget(font_minus)

        self._font_size_label = QLabel(f"{self._font_size}pt")
        self._font_size_label.setStyleSheet(f"""
            QLabel {{
                font-family: {FONT_FAMILY};
                font-size: 10px;
                color: #9B8FD4;
                min-width: 28px;
            }}
        """)
        self._font_size_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        font_layout.addWidget(self._font_size_label)

        font_plus = QPushButton("+", self._font_controls_container)
        font_plus.setFixedSize(32, 32)
        font_plus.setStyleSheet(GHOST_BTN_QSS)
        font_plus.setCursor(Qt.CursorShape.PointingHandCursor)
        font_plus.setToolTip("Increase font size")
        font_plus.clicked.connect(self._increase_font)
        font_layout.addWidget(font_plus)

        layout.addWidget(self._font_controls_container)

        # Separator
        self._header_sep = QLabel("|")
        self._header_sep.setStyleSheet(f"QLabel {{ color: {TEXT_HEADER_SEP}; font-size: 14px; }}")
        layout.addWidget(self._header_sep)

        # Page size selector
        self._page_size_combo = QComboBox(bar)
        self._page_size_combo.setStyleSheet(COMBO_BOX_QSS)
        for val in ["25", "50", "100", "200"]:
            self._page_size_combo.addItem(val)
        self._page_size_combo.currentTextChanged.connect(self._on_page_size_changed)
        layout.addWidget(self._page_size_combo)

        # Column management button
        col_mgr_btn = QPushButton("⚙", bar)
        col_mgr_btn.setFixedSize(32, 32)
        col_mgr_btn.setStyleSheet(GHOST_BTN_QSS)
        col_mgr_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        col_mgr_btn.setToolTip("Manage columns")
        col_mgr_btn.clicked.connect(
            lambda: self.header_context_menu.emit(col_mgr_btn.mapToGlobal(QPoint(0, col_mgr_btn.height())))
        )
        layout.addWidget(col_mgr_btn)

        return bar

    def _build_batch_bar(self) -> QWidget:
        """Floating batch action bar — shown when rows are selected."""
        bar = QWidget()
        bar.setStyleSheet(f"""
            QWidget {{
                background-color: rgba(99, 82, 221, 0.08);
                border-bottom: 1px solid rgba(99, 82, 221, 0.12);
            }}
        """)
        bar.setFixedHeight(44)

        layout = QHBoxLayout(bar)
        layout.setContentsMargins(16, 4, 16, 4)
        layout.setSpacing(10)

        self._batch_count_label = QLabel("0 selected")
        self._batch_count_label.setStyleSheet(f"""
            QLabel {{
                font-family: {FONT_FAMILY};
                font-size: 12px;
                font-weight: bold;
                color: #5244B3;
            }}
        """)
        layout.addWidget(self._batch_count_label)

        layout.addStretch()

        self._batch_status_btn = QPushButton("Change Status", bar)
        self._batch_status_btn.setStyleSheet(GHOST_BTN_QSS)
        self._batch_status_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._batch_status_btn.setToolTip("Change status for selected cases")
        layout.addWidget(self._batch_status_btn)

        # 2026-04-23: "Assign Owner" removed. The v24 canonical reset
        # drops ``owner_name`` from both scopes, so this button would
        # error out on every click with "Disallowed fields".

        self._batch_export_btn = QPushButton("Export", bar)
        self._batch_export_btn.setStyleSheet(GHOST_BTN_QSS)
        self._batch_export_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        layout.addWidget(self._batch_export_btn)

        self._batch_delete_btn = QPushButton("Delete", bar)
        self._batch_delete_btn.setStyleSheet(f"""
QPushButton {{
    background-color: rgba(220, 38, 38, 0.08);
    border: 1px solid rgba(220, 38, 38, 0.20);
    border-radius: 8px;
    padding: 8px 20px;
    min-height: 34px;
    max-height: 34px;
    font-family: {FONT_FAMILY};
    font-size: 12px;
    font-weight: bold;
    color: #DC2626;
}}
QPushButton:hover {{
    background-color: rgba(220, 38, 38, 0.15);
    border: 1px solid rgba(220, 38, 38, 0.30);
}}
QPushButton:pressed {{
    background-color: rgba(220, 38, 38, 0.22);
}}
""")
        self._batch_delete_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._batch_delete_btn.setToolTip("Delete selected cases (Delete)")
        layout.addWidget(self._batch_delete_btn)

        clear_btn = QPushButton("Clear Selection", bar)
        clear_btn.setStyleSheet(GHOST_BTN_QSS)
        clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        clear_btn.clicked.connect(self.clear_selection)
        layout.addWidget(clear_btn)

        return bar

    # ── Font size controls ────────────────────────────────────────────

    def _decrease_font(self) -> None:
        if self._font_size > _MIN_FONT_SIZE:
            self._font_size -= 1
            self._font_size_label.setText(f"{self._font_size}pt")
            self.font_size_changed.emit(self._font_size)
            self._rebuild_headers_for_font()
            self._refresh_rows()

    def _increase_font(self) -> None:
        if self._font_size < _MAX_FONT_SIZE:
            self._font_size += 1
            self._font_size_label.setText(f"{self._font_size}pt")
            self.font_size_changed.emit(self._font_size)
            self._rebuild_headers_for_font()
            self._refresh_rows()

    def _rebuild_headers_for_font(self) -> None:
        """Rebuild column headers with updated height for current font size."""
        h = _header_height(self._font_size)
        self._headers_scroll.setFixedHeight(h + 2)
        # takeWidget() removes the old widget without destroying it,
        # so we can safely call deleteLater() afterward.
        old = self._headers_scroll.takeWidget()
        self._col_headers = _ColumnHeaders(self._dynamic_columns, self._col_widths, self._font_size, parent=self)
        self._col_headers.sort_clicked.connect(self._on_sort_clicked)
        self._col_headers.header_context_menu.connect(self.header_context_menu.emit)
        self._col_headers.select_all_toggled.connect(self._on_select_all)
        self._col_headers.filter_clicked.connect(self.column_filter_clicked.emit)
        self._headers_scroll.setWidget(self._col_headers)
        if old is not None:
            old.deleteLater()
        # Restore sort visual state
        if self._sort_column:
            self._col_headers._sort_column = self._sort_column
            self._col_headers._sort_ascending = self._sort_ascending
            self._col_headers._update_labels()

    def set_font_size(self, size: int) -> None:
        """Set font size from external source (e.g., saved settings)."""
        self._font_size = max(_MIN_FONT_SIZE, min(_MAX_FONT_SIZE, size))
        self._font_size_label.setText(f"{self._font_size}pt")
        self._rebuild_headers_for_font()
        self._refresh_rows()

    # ── Public API ────────────────────────────────────────────────────

    def set_cases(self, cases: list[dict]) -> None:
        """Set the full dataset and refresh the table.

        R8-5: snapshot scroll position + selected case ids before reload
        and restore them after, so live event-bus refreshes don't yank the
        user back to the top of the table.
        """
        # Snapshot what to preserve
        prev_scroll = 0
        try:
            prev_scroll = self._rows_scroll.verticalScrollBar().value()
        except Exception:
            pass
        prev_selected = set(self._selected_case_ids)
        prev_page = self._current_page

        self._show_loading_overlay()
        try:
            self._all_cases = list(cases)
            # Restore selection only for ids that still exist
            existing_ids = {c.get('id') for c in self._all_cases}
            self._selected_case_ids = {
                cid for cid in prev_selected if cid in existing_ids
            }
            self._update_batch_bar()
            self._apply_filter()
            # Restore page (clamped) and scroll position
            # F-015 fix: calculate total pages locally — _total_pages lives
            # on _PaginationBar, not on TableCard.
            try:
                _total = max(1, math.ceil(len(self._filtered_cases) / self._page_size))
                self._current_page = max(1, min(prev_page, _total))
                self._refresh_rows()
                self._rows_scroll.verticalScrollBar().setValue(prev_scroll)
            except Exception:
                pass
        finally:
            self._hide_loading_overlay()

    def filter_by_text(self, text: str) -> None:
        """External search filter (from the main search row)."""
        self._show_loading_overlay()
        try:
            query = text.strip().lower()
            if query:
                self._filtered_cases = [
                    c for c in self._all_cases
                    if _case_matches_search(c, query)
                ]
            else:
                self._filtered_cases = list(self._all_cases)

            self._apply_sort()
            self._current_page = 1
            self._count_badge.setText(str(len(self._filtered_cases)))
            self._update_batch_bar()
            self._refresh_rows()
        finally:
            self._hide_loading_overlay()

    def get_filtered_count(self) -> int:
        return len(self._filtered_cases)

    def get_selected_case_ids(self) -> list[int]:
        return list(self._selected_case_ids)

    def get_selected_cases(self) -> list[dict]:
        return [c for c in self._all_cases if c.get("id") in self._selected_case_ids]

    def clear_selection(self) -> None:
        self._selected_case_ids.clear()
        self._update_batch_bar()
        self._refresh_rows()

    # ── Smart filter (DONIG.md §4.2) forwarding helpers ──────────────
    def set_active_filter_columns(self, active: set[str]) -> None:
        """Mark funnel icons on the listed columns as active."""
        self._col_headers.set_active_filter_columns(active)

    def funnel_anchor(self, column_name: str):
        """Global position to anchor the filter popup — under the funnel."""
        return self._col_headers.funnel_anchor(column_name)

    def is_date_column(self, column_name: str) -> bool:
        """Whether the column_type from column_meta is 'date'."""
        return self._col_headers.is_date_column(column_name)

    def _on_clear_filters(self) -> None:
        """Handle 'Clear Filters' from the empty state widget."""
        self._show_loading_overlay()
        try:
            self._filtered_cases = list(self._all_cases)
            self._apply_sort()
            self._current_page = 1
            self._count_badge.setText(str(len(self._filtered_cases)))
            self._refresh_rows()
            self.clear_filters_clicked.emit()
        finally:
            self._hide_loading_overlay()

    def reload_columns(self) -> None:
        """Reload column definitions from column_meta_db and rebuild headers."""
        self._show_loading_overlay()
        try:
            saved_sort = self._sort_column
            saved_asc = self._sort_ascending
            self._dynamic_columns = _load_dynamic_columns()
            self._col_widths = [_col_pixel_width(c) for c in self._dynamic_columns]
            # Rebuild column headers
            old_headers = self._col_headers
            self._col_headers = _ColumnHeaders(self._dynamic_columns, self._col_widths, self._font_size, parent=self)
            self._col_headers.sort_clicked.connect(self._on_sort_clicked)
            self._col_headers.header_context_menu.connect(self.header_context_menu.emit)
            self._col_headers.select_all_toggled.connect(self._on_select_all)
            self._col_headers.filter_clicked.connect(self.column_filter_clicked.emit)
            self._headers_scroll.setWidget(self._col_headers)
            try:
                old_headers.deleteLater()
            except RuntimeError:
                pass  # already deleted by setWidget taking ownership
            # Preserve sort state if the sorted column still exists
            if saved_sort and any(c['column_name'] == saved_sort for c in self._dynamic_columns):
                self._sort_column = saved_sort
                self._sort_ascending = saved_asc
                self._col_headers._sort_column = saved_sort
                self._col_headers._sort_ascending = saved_asc
                self._col_headers._update_labels()
            else:
                self._sort_column = None
                self._sort_ascending = True
            self._refresh_rows()
        finally:
            self._hide_loading_overlay()

    # ── Batch bar button accessors (for main_window to connect) ──────

    @property
    def batch_delete_btn(self) -> QPushButton:
        return self._batch_delete_btn

    @property
    def batch_status_btn(self) -> QPushButton:
        return self._batch_status_btn

    # 2026-04-23: ``batch_owner_btn`` property removed — the button
    # itself is gone (see v24 Option A: no ``owner_name`` column).

    @property
    def batch_export_btn(self) -> QPushButton:
        return self._batch_export_btn

    # ── Internal ─────────────────────────────────────────────────────

    def _apply_filter(self) -> None:
        self._filtered_cases = list(self._all_cases)

        self._apply_sort()
        self._current_page = 1
        self._count_badge.setText(str(len(self._filtered_cases)))
        self._update_batch_bar()
        self._refresh_rows()

    def _apply_sort(self) -> None:
        if not self._sort_column:
            return

        col_def = next((c for c in self._dynamic_columns if c['column_name'] == self._sort_column), None)
        if col_def:
            key_fn = _build_sort_key(col_def)
        else:
            col_name = self._sort_column
            key_fn = lambda c: str(c.get(col_name) or "").lower()

        try:
            self._filtered_cases.sort(key=key_fn, reverse=not self._sort_ascending)
        except Exception as exc:
            logger.warning('Sort failed on column %s: %s', self._sort_column, exc)

    def _on_sort_clicked(self, col_name: str) -> None:
        col, asc = self._col_headers.get_sort_state()
        self._sort_column = col
        self._sort_ascending = asc
        self._apply_sort()
        self._current_page = 1
        self._refresh_rows()

    def _on_page_size_changed(self, text: str) -> None:
        try:
            self._page_size = int(text)
        except ValueError:
            self._page_size = 10
        self._current_page = 1
        self.page_size_changed.emit(self._page_size)
        self._refresh_rows()

    def set_page_size(self, size: int) -> None:
        """Set page size from external source (e.g., saved settings)."""
        allowed = [25, 50, 100, 200]
        if size not in allowed:
            size = 25
        self._page_size = size
        # Update combo box without re-emitting the signal
        self._page_size_combo.blockSignals(True)
        self._page_size_combo.setCurrentText(str(size))
        self._page_size_combo.blockSignals(False)
        self._current_page = 1
        self._refresh_rows()

    def _on_page_changed(self, page: int) -> None:
        self._current_page = page
        self._refresh_rows()

    def _on_row_selection_changed(self, case_id: int, selected: bool) -> None:
        if selected:
            self._selected_case_ids.add(case_id)
        else:
            self._selected_case_ids.discard(case_id)
        self._update_batch_bar()
        self._update_select_all_state()

    def _on_select_all(self, checked: bool) -> None:
        """Handle select-all checkbox toggle from column headers."""
        # Select/deselect all cases on the current page
        start = (self._current_page - 1) * self._page_size
        end = min(start + self._page_size, len(self._filtered_cases))
        page_cases = self._filtered_cases[start:end]
        for case in page_cases:
            cid = case.get("id", 0)
            if checked:
                self._selected_case_ids.add(cid)
            else:
                self._selected_case_ids.discard(cid)
        self._update_batch_bar()
        self._refresh_rows()

    def _update_select_all_state(self) -> None:
        """Sync the select-all checkbox with current page selection state."""
        start = (self._current_page - 1) * self._page_size
        end = min(start + self._page_size, len(self._filtered_cases))
        page_cases = self._filtered_cases[start:end]
        if not page_cases:
            self._col_headers.set_select_all_checked(False)
            return
        all_selected = all(
            case.get("id", 0) in self._selected_case_ids for case in page_cases
        )
        self._col_headers.set_select_all_checked(all_selected)

    def _update_batch_bar(self) -> None:
        # Prune stale IDs: remove selections for cases no longer in the dataset
        valid_ids = {c.get("id", 0) for c in self._all_cases}
        self._selected_case_ids &= valid_ids

        count = len(self._selected_case_ids)
        if count > 0:
            total = len(self._filtered_cases)
            if count >= total:
                self._batch_count_label.setText(f"All {count} selected")
            else:
                self._batch_count_label.setText(f"{count} of {total} selected")
            self._batch_bar.show()
        else:
            self._batch_bar.hide()

    def _refresh_rows(self) -> None:
        # Clear existing rows
        while self._rows_layout.count():
            child = self._rows_layout.takeAt(0)
            if child.widget():
                child.widget().deleteLater()

        total = len(self._filtered_cases)
        is_empty = total == 0
        # Hide/show table controls based on data availability
        self._font_controls_container.setVisible(not is_empty)
        self._page_size_combo.setVisible(not is_empty)
        self._header_sep.setVisible(not is_empty)

        if is_empty:
            # F-005 fix: destroy previous empty-state widget to prevent
            # accumulation and duplicate signal emissions.
            if getattr(self, '_empty_state', None) is not None:
                try:
                    self._empty_state.deleteLater()
                except RuntimeError:
                    pass
            has_data = len(self._all_cases) > 0
            mode = "no_results" if has_data else "no_data"
            self._empty_state = _EmptyState(mode=mode, parent=self._rows_container)
            self._empty_state.add_clicked.connect(self.add_case_clicked.emit)
            self._empty_state.import_clicked.connect(self.import_clicked.emit)
            self._empty_state.clear_filters_clicked.connect(self._on_clear_filters)
            self._rows_layout.addWidget(self._empty_state)
            self._pagination.update_pagination(0, self._page_size, 1)
            return

        # Paginate
        start = (self._current_page - 1) * self._page_size
        end = min(start + self._page_size, total)
        page_cases = self._filtered_cases[start:end]

        for case in page_cases:
            case_id = case.get("id", 0)
            is_selected = case_id in self._selected_case_ids
            row = _TableRow(
                case,
                columns=self._dynamic_columns,
                col_widths=self._col_widths,
                selected=is_selected,
                font_size=self._font_size,
                parent=self._rows_container,
            )
            row.edit_clicked.connect(self.edit_case_clicked.emit)
            row.delete_clicked.connect(self.delete_case_clicked.emit)
            row.context_menu_requested.connect(
                lambda cid, pos: self.row_context_menu.emit(cid, pos)
            )
            row.selection_toggled.connect(self._on_row_selection_changed)
            row.inline_edit_requested.connect(self.inline_edit_requested.emit)
            self._rows_layout.addWidget(row)

        self._rows_layout.addStretch()
        self._pagination.update_pagination(total, self._page_size, self._current_page)


# ══════════════════════════════════════════════════════════════════════════
#  Helpers
# ══════════════════════════════════════════════════════════════════════════

def _deadline_status_label(case: dict) -> str:
    """Get display label for deadline status."""
    from utils.deadline_status import DeadlineStatus
    status = case.get("deadline_status")
    if isinstance(status, DeadlineStatus):
        return {
            DeadlineStatus.EXPIRED: "Expired",
            DeadlineStatus.DANGER: "Danger",
            DeadlineStatus.WARNING: "Warning",
            DeadlineStatus.SAFE: "Safe",
            DeadlineStatus.NA: "N/A",
        }.get(status, "N/A")
    return "N/A"


def _get_expiry_date(case: dict) -> str:
    """Extract expiry date from case dict."""
    for key in ("exp_date", "expiry_date", "deadline"):
        val = case.get(key)
        if val:
            return str(val)
    for key, val in case.items():
        if val and ("date" in key.lower() or "expir" in key.lower() or "deadline" in key.lower()):
            return str(val)
    return "N/A"


def _alpha2_to_flag(code: str) -> str:
    """Convert an ISO 3166-1 alpha-2 code to its Regional Indicator Symbol flag emoji."""
    if len(code) != 2:
        return ""
    return "".join(chr(0x1F1E6 + ord(c) - ord("A")) for c in code.upper())


# Aliases for common non-alpha-2 values (names, alpha-3, special codes)
_COUNTRY_ALIASES: dict[str, str] = {
    "USA": "US", "United States": "US",
    "UK": "GB", "United Kingdom": "GB",
    "Germany": "DE", "France": "FR", "Japan": "JP", "China": "CN",
    "South Korea": "KR", "India": "IN", "Brazil": "BR", "Australia": "AU",
    "Canada": "CA", "Italy": "IT", "Spain": "ES", "Mexico": "MX",
    "Russia": "RU", "Saudi Arabia": "SA",
    "UAE": "AE", "United Arab Emirates": "AE",
    "Turkey": "TR", "Türkiye": "TR",
    "Jordan": "JO", "Egypt": "EG",
    "European Union": "EU",
    "Netherlands": "NL", "Switzerland": "CH", "Sweden": "SE",
    "Norway": "NO", "Denmark": "DK", "Finland": "FI",
    "Poland": "PL", "Belgium": "BE", "Austria": "AT",
    "Portugal": "PT", "Ireland": "IE", "Greece": "GR",
    "Czech Republic": "CZ", "Czechia": "CZ",
    "Argentina": "AR", "Chile": "CL", "Colombia": "CO",
    "South Africa": "ZA", "Nigeria": "NG", "Kenya": "KE",
    "Israel": "IL", "Lebanon": "LB", "Iraq": "IQ", "Kuwait": "KW",
    "Qatar": "QA", "Bahrain": "BH", "Oman": "OM", "Yemen": "YE",
    "Morocco": "MA", "Tunisia": "TN", "Algeria": "DZ", "Libya": "LY",
    "Pakistan": "PK", "Bangladesh": "BD", "Sri Lanka": "LK",
    "Thailand": "TH", "Vietnam": "VN", "Indonesia": "ID",
    "Malaysia": "MY", "Philippines": "PH", "Singapore": "SG",
    "Taiwan": "TW", "Hong Kong": "HK",
    "New Zealand": "NZ",
}


def _country_flag(country: str) -> str:
    """Convert a country name or code to a flag emoji."""
    key = country.strip()
    if not key:
        return ""
    # Direct alpha-2 code (2 uppercase letters)
    if len(key) == 2 and key.isalpha():
        return _alpha2_to_flag(key.upper())
    # Alias lookup
    code = _COUNTRY_ALIASES.get(key)
    if code:
        return _alpha2_to_flag(code)
    return ""


def _case_matches_search(case: dict, query: str) -> bool:
    """Check if any field in the case matches the search query."""
    for key, val in case.items():
        if val is not None and query in str(val).lower():
            return True
    status_label = _deadline_status_label(case).lower()
    if query in status_label:
        return True
    return False
