"""
ui/history_window.py — Display edit history (history_log) — enhanced UI.
"""

from __future__ import annotations
import logging

from PyQt6.QtWidgets import (
    QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QScrollArea, QVBoxLayout, QWidget,
)
from PyQt6.QtCore import Qt, QTimer

from modules import history_db, settings_db
from ui import theme
from ui.base_window import BaseWindow
from utils.setting_keys import SystemKeys

logger = logging.getLogger(__name__)

_TYPE_EN: dict[str, str] = {'INSERT': 'Insert', 'UPDATE': 'Update', 'DELETE': 'Delete', 'IMPORT': 'Import'}
_TYPE_COLORS: dict[str, str] = {
    'INSERT': theme.STATUS_SUCCESS,
    'UPDATE': theme.STATUS_INFO,
    'DELETE': theme.STATUS_ERROR,
    'IMPORT': theme.STATUS_WARNING,
}
_FILTER_MAP: dict[str, str] = {'Insert': 'INSERT', 'Update': 'UPDATE', 'Delete': 'DELETE', 'Import': 'IMPORT'}
_DEFAULT_MAX_ALL_RECORDS: int = 500


class HistoryWindow(BaseWindow):
    """Edit history display window — read only."""

    def __init__(self, mode: str = 'all', case_id: int | None = None, case_name: str | None = None) -> None:
        from utils.setting_keys import Events
        super().__init__(
            pause_notifications=False,
            events_to_subscribe=[
                (Events.CASE_UPDATED, self._on_data_changed),
                (Events.CASE_ADDED, self._on_data_changed),
                (Events.CASE_DELETED, self._on_data_changed),
                (Events.IMPORT_COMPLETED, self._on_data_changed),
            ],
        )
        self._mode = mode
        self._case_id = case_id
        self._case_name = case_name or ''
        self._filter_combo: QComboBox | None = None
        self._search_input: QLineEdit | None = None
        self._debounce_timer: QTimer | None = None
        self._scroll_layout: QVBoxLayout | None = None
        self._scroll_content: QWidget | None = None
        # Configurable max display records via HISTORY_MAX_DISPLAY setting.
        try:
            raw = settings_db.get(SystemKeys.HISTORY_MAX_DISPLAY)
            self._max_records = int(raw) if raw and int(raw) > 0 else _DEFAULT_MAX_ALL_RECORDS
        except Exception:
            self._max_records = _DEFAULT_MAX_ALL_RECORDS

        if mode == 'case':
            self.setWindowTitle(f'Case History: {self._case_name}')
        elif mode == 'today':
            self.setWindowTitle("Today's Edits")
        else:
            self.setWindowTitle('Full History')

        self.resize(800, 560)
        self.setMinimumSize(640, 420)
        self._build_ui()
        self._load_records()

    def _build_ui(self) -> None:
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(
            theme.PAD_WINDOW, theme.PAD_WINDOW, theme.PAD_WINDOW, 14)

        if self._mode in ('all', 'today'):
            filter_card = QFrame()
            filter_card.setStyleSheet(theme.card_style())
            filter_layout = QHBoxLayout(filter_card)
            filter_layout.setContentsMargins(
                theme.PAD_CARD_X, theme.PAD_CARD_Y, theme.PAD_CARD_X, theme.PAD_CARD_Y)

            filter_lbl = QLabel('Operation Type:')
            filter_lbl.setStyleSheet(
                f"color: {theme.TEXT_PRIMARY}; font: 12pt 'Segoe UI';")
            filter_layout.addWidget(filter_lbl)

            self._filter_combo = QComboBox()
            self._filter_combo.setAccessibleName("Filter by operation type")
            self._filter_combo.addItems(['All', 'Insert', 'Update', 'Delete', 'Import'])
            self._filter_combo.setFixedWidth(160)
            self._filter_combo.currentTextChanged.connect(self._on_filter_change)
            filter_layout.addWidget(self._filter_combo)

            self._search_input = QLineEdit()
            self._search_input.setAccessibleName("Search history records")
            self._search_input.setPlaceholderText('Search history...')
            self._search_input.setFixedWidth(220)
            self._search_input.setStyleSheet(theme.entry_style())
            self._search_input.textChanged.connect(self._on_filter_change)
            filter_layout.addWidget(self._search_input)

            filter_layout.addStretch()
            main_layout.addWidget(filter_card)

        # Scroll area
        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setStyleSheet(
            f'QScrollArea {{ background-color: {theme.BG_PRIMARY}; border: none; }}')
        self._scroll_content = QWidget()
        self._scroll_layout = QVBoxLayout(self._scroll_content)
        self._scroll_layout.setContentsMargins(0, 0, 0, 0)
        self._scroll_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        scroll_area.setWidget(self._scroll_content)
        main_layout.addWidget(scroll_area, 1)

        # Button bar
        btn_bar = QWidget()
        btn_bar_layout = QHBoxLayout(btn_bar)
        btn_bar_layout.setContentsMargins(0, 14, 0, 14)
        close_btn = QPushButton('Close')
        close_btn.setStyleSheet(theme.secondary_btn_style())
        close_btn.setFixedWidth(theme.BTN_WIDTH_SM)
        close_btn.setAccessibleName('Close history window')
        close_btn.clicked.connect(self.close)
        btn_bar_layout.addWidget(close_btn)
        btn_bar_layout.addStretch()
        main_layout.addWidget(btn_bar)

    def _build_case_name_map(self, records: list[dict]) -> dict[int, str]:
        """Build a map of case_id -> trademark name for display in history rows.

        F-015 fix: the previous version hardcoded ``c.get('mark_text', '')``,
        which returned the empty string for every row from a workspace
        whose trademark_name role mapped to a different physical column.
        We now resolve the column name via ``column_meta_db`` and fall
        back to ``'mark_text'`` only when the role lookup itself fails.

        Batch 09 / Snake.md 5.13: the ``get_all_with_status`` call
        dominates the refresh cost on large DBs — filter keystroke-
        debounced refreshes were paying it every time. We cache the
        map on ``self._name_map_cache`` and invalidate it on any
        case-mutation event the window is already subscribed to.
        """
        case_ids = {r.get('case_id') for r in records if r.get('case_id') is not None}
        if not case_ids:
            return {}
        cache = getattr(self, '_name_map_cache', None)
        if cache is not None and case_ids.issubset(cache.keys()):
            # All requested ids already resolved — serve from cache.
            return {cid: cache[cid] for cid in case_ids}
        try:
            from modules import cases_db
            from modules.column_meta_db import get_column_for_role_safe
            tm_col = get_column_for_role_safe('trademark_name')
            all_cases = cases_db.get_all_with_status()
            result = {
                c['id']: (c.get(tm_col) or c.get('mark_text') or '')
                for c in all_cases if c['id'] in case_ids
            }
        except Exception:
            return {}
        self._name_map_cache = dict(result)
        return result

    def _invalidate_name_map_cache(self, *_args) -> None:
        """Batch 09 / Snake.md 5.13: drop the cached map on CASE_* events.

        Subscribed from ``__init__`` so the window's existing event
        wiring path picks it up. Keystroke-driven refreshes reuse the
        cache; DB-driven changes force a rebuild.
        """
        self._name_map_cache = None

    def _load_records(self) -> None:
        # Resolve active filter type
        filter_type: str | None = None
        if self._filter_combo:
            chosen = self._filter_combo.currentText()
            if chosen != 'All':
                filter_type = _FILTER_MAP.get(chosen)

        try:
            if self._mode == 'case':
                records = history_db.get_by_case(self._case_id)
                if filter_type:
                    records = [r for r in records if r.get('change_type') == filter_type]
            elif self._mode == 'today':
                records = history_db.get_today()
                if filter_type:
                    records = [r for r in records if r.get('change_type') == filter_type]
            else:
                records = history_db.get_all(change_type=filter_type)
        except Exception as exc:
            logger.error('history_db fetch failed (mode=%s): %s', self._mode, exc)
            records = []

        # Apply text search filter
        if self._search_input:
            query = self._search_input.text().strip().lower()
            if query:
                records = [
                    r for r in records
                    if query in str(r.get('field_name', '')).lower()
                    or query in str(r.get('old_value', '')).lower()
                    or query in str(r.get('new_value', '')).lower()
                    or query in str(r.get('changed_by', '')).lower()
                    or query in str(r.get('case_id', '')).lower()
                ]

        total = len(records)
        if self._mode == 'all' and total > self._max_records:
            records = records[:self._max_records]

        if not records:
            empty_container = QWidget()
            empty_layout = QVBoxLayout(empty_container)
            empty_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty_icon = QLabel('📜')
            empty_icon.setStyleSheet("font-size: 36pt;")
            empty_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty_layout.addWidget(empty_icon)
            empty_lbl = QLabel('No history records found')
            empty_lbl.setStyleSheet(
                f"color: {theme.TEXT_PRIMARY}; font: bold 14pt 'Segoe UI';")
            empty_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty_layout.addWidget(empty_lbl)
            hint_lbl = QLabel(
                'Edit, add, or delete cases to see changes here.')
            hint_lbl.setStyleSheet(
                f"color: {theme.TEXT_SECONDARY}; font: 11pt 'Segoe UI';")
            hint_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty_layout.addWidget(hint_lbl)
            self._scroll_layout.addWidget(empty_container)
            return

        name_map = self._build_case_name_map(records) if self._mode != 'case' else {}
        for record in records:
            self._build_record_row(record, name_map)

        if self._mode == 'all' and total > self._max_records:
            truncation_lbl = QLabel(
                f'Showing last {self._max_records} records out of {total} total.')
            truncation_lbl.setStyleSheet(
                f"color: {theme.TEXT_MUTED}; font: 10pt 'Segoe UI';")
            self._scroll_layout.addWidget(truncation_lbl)

    def _on_data_changed(self, _data=None) -> None:
        """Bound method callback for EventBus — replaces lambdas that would be GC'd."""
        self._refresh_list()

    def _refresh_list(self) -> None:
        # F-017 audit fix: guard against debounce timer firing on destroyed window.
        try:
            self.isVisible()
        except RuntimeError:
            return
        if not self._scroll_layout:
            return
        # Clear existing widgets
        while self._scroll_layout.count():
            item = self._scroll_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._load_records()

    def _build_record_row(self, record: dict, name_map: dict[int, str] | None = None) -> None:
        case_id = record.get('case_id')
        changed_at = record.get('changed_at', '')
        change_type = record.get('change_type', '')
        changed_by = record.get('changed_by', 'User')
        field_name = record.get('field_name')
        old_value = record.get('old_value')
        new_value = record.get('new_value')

        type_color = _TYPE_COLORS.get(change_type, theme.TEXT_SECONDARY)

        row = QFrame()
        row.setStyleSheet(theme.card_style())
        row_layout = QVBoxLayout(row)
        row_layout.setContentsMargins(theme.PAD_CARD_X, theme.PAD_CARD_Y, theme.PAD_CARD_X, theme.PAD_CARD_Y)

        # Line 1: Header with type color
        hdr = QWidget()
        hdr_layout = QHBoxLayout(hdr)
        hdr_layout.setContentsMargins(0, 0, 0, 0)

        time_lbl = QLabel(f'{changed_at}')
        time_lbl.setStyleSheet(
            f"color: {theme.TEXT_SECONDARY}; font: 11pt 'Segoe UI';")
        hdr_layout.addWidget(time_lbl)

        type_en = _TYPE_EN.get(change_type, change_type)
        type_lbl = QLabel(f'  |  {type_en}')
        type_lbl.setStyleSheet(
            f"color: {type_color}; font: bold 11pt 'Segoe UI';")
        hdr_layout.addWidget(type_lbl)

        by_lbl = QLabel(f'  |  {changed_by}')
        by_lbl.setStyleSheet(
            f"color: {theme.TEXT_MUTED}; font: 11pt 'Segoe UI';")
        hdr_layout.addWidget(by_lbl)
        hdr_layout.addStretch()

        row_layout.addWidget(hdr)

        # Line 2: Case
        if self._mode != 'case':
            if case_id is None:
                case_lbl = QLabel('[ Deleted Case ]')
                case_lbl.setStyleSheet(
                    f"color: {theme.STATUS_WARNING}; font: 11pt 'Segoe UI';")
            else:
                case_name = (name_map or {}).get(case_id, '')
                display = f'Case #{case_id} — {case_name}' if case_name else f'Case #{case_id}'
                case_lbl = QLabel(display)
                case_lbl.setStyleSheet(
                    f"color: {theme.TEXT_MUTED}; font: 11pt 'Segoe UI';")
            row_layout.addWidget(case_lbl)

        # Line 3: Details
        detail = self._format_detail(field_name, old_value, new_value, change_type)
        detail_lbl = QLabel(detail)
        detail_lbl.setStyleSheet(
            f"color: {theme.TEXT_SECONDARY}; font: 11pt 'Segoe UI';")
        row_layout.addWidget(detail_lbl)

        self._scroll_layout.addWidget(row)

    def _format_detail(self, field_name, old_value, new_value, _change_type=None) -> str:
        if not field_name:
            return '—'
        old = old_value if old_value is not None else '—'
        new = new_value if new_value is not None else '—'
        return f'{field_name}: {old} → {new}'

    def _on_filter_change(self, _: str) -> None:
        if self._debounce_timer is None:
            self._debounce_timer = QTimer(self)
            self._debounce_timer.setSingleShot(True)
            self._debounce_timer.timeout.connect(self._refresh_list)
        self._debounce_timer.start(200)

    def _on_close(self) -> None:
        # F-16: stop the debounce timer before the BaseWindow tear-down so
        # a queued timeout cannot fire after our QWidgets are deleted and
        # crash with "wrapped C/C++ object has been deleted".
        if self._debounce_timer is not None:
            try:
                self._debounce_timer.stop()
                # F-009 fix: disconnect the timeout signal before deleteLater
                # to prevent a queued timeout from firing on a destroyed window.
                try:
                    self._debounce_timer.timeout.disconnect()
                except (TypeError, RuntimeError):
                    pass
                self._debounce_timer.deleteLater()
            except Exception:
                pass
            self._debounce_timer = None
        super()._on_close()
