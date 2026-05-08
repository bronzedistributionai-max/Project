"""
ui/redesign/import_issue_inspector.py
═════════════════════════════════════════════════════════════════════════════
Interactive issue inspector for Excel imports.

Opens from Step 2 of ImportWindow when the user clicks one of the stat chips
(Duplicate / Invalid / Needs fixing / Warnings). Shows the problematic rows
in a searchable list with a rich detail panel on the right:

- Duplicate mode: side-by-side comparison of the file row vs the conflicting
  row (either the first occurrence in the same file or the existing DB case).
  Differing fields are highlighted in amber; the key fields that caused the
  collision get a purple left-border.

- Invalid mode: full row shown as a key/value table with a red reason banner.

- Fixable mode: editable correction UI with live YYYY-MM-DD validation;
  merges the functionality of the old CorrectionWindow into the inspector.

- Warning mode: plain list of warning strings.

Inherits from BaseWindow → automatic subscription management + cleanup.
═════════════════════════════════════════════════════════════════════════════
"""

from __future__ import annotations

import logging
from typing import Callable

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMessageBox, QPushButton, QScrollArea, QSplitter, QVBoxLayout, QWidget,
)

# F-038 (2026-04-28): import dataclasses from utils.rpc_types, not
# modules.import_validator. In client mode the latter resolves to a
# ``_RemoteModule`` proxy whose attribute access returns RPC callables
# rather than the real type — making ``isinstance(x, WarningItem)`` raise
# ``TypeError: isinstance() arg 2 must be a type``. utils.rpc_types is
# the canonical class registry shared by client and server (R2-2) and
# is loaded before sys.modules is monkey-patched, so it always holds
# the genuine dataclass.
from utils.rpc_types import ImportReport, WarningItem
from ui import theme
from ui.base_window import BaseWindow
from utils.date_utils import to_date
from utils.exceptions import ImportValidationError

logger = logging.getLogger(__name__)


# Columns that should not be shown in the detail view (internal markers)
_HIDDEN_FIELDS = frozenset({
    '_existing_case_id', '_duplicate_of_row', '_row_num',
    '_unmatched_status_name', '_raw_status',
    'exp_date_is_na',
})


def _fmt(value) -> str:
    """Format any cell value for display."""
    if value is None or value == '':
        return '—'
    return str(value)


class IssueInspectorWindow(BaseWindow):
    """Searchable inspector for import issues.

    ───────────────────────────────────────────────────────────────────────
    IMPORTANT — index semantics inside this window
    ───────────────────────────────────────────────────────────────────────
    Every ``row_index`` field stored on ``WarningItem`` and on each invalid
    entry is the index INTO the ``rows`` list that was passed to
    ``import_validator.validate()`` — which, after the user has excluded
    rows in ``import_window``, is a FILTERED subset of the original Excel
    rows. It is NOT the original row index in ``import_window._raw_rows``.

    The displayed row number (``display_row_num`` / ``row_num``) is the
    ORIGINAL Excel row number, read from a pre-stamped ``_row_num`` value
    on the row dict. Display number ≠ row_index in general.

    Translation between filtered and original indices is the responsibility
    of ``import_window._index_map``: the caller passes filtered rows into
    ``apply_corrections`` and writes results back at original positions.

    The inspector itself only ever speaks "filtered index" — both
    ``on_apply_corrections`` and ``on_delete_rows`` callbacks receive
    filtered indices that the caller then translates.

    Args:
        report: The ImportReport produced by import_validator.validate().
        mode: One of 'duplicate', 'invalid', 'fixable', 'warning'.
        on_apply_corrections: Callback invoked with the list of corrections
            when the user clicks "Apply Corrections" in fixable mode, or
            "Save & re-validate" on a single invalid row. Filtered indices.
            Signature: (corrections: list[dict]) -> None.
        on_delete_rows: Callback invoked with the list of FILTERED row
            indices to delete when the user clicks "Apply Deletions".
            Signature: (filtered_indices: list[int]) -> None.
    """

    _TITLES = {
        'duplicate': 'Duplicate Rows',
        'invalid': 'Invalid Rows',
        'fixable': 'Fixable Values',
        'warning': 'Warnings',
    }

    def __init__(
        self,
        report: ImportReport,
        mode: str,
        on_apply_corrections: Callable[[list[dict]], None] | None = None,
        parent=None,
        *,
        on_delete_rows: Callable[[list[int]], None] | None = None,
    ) -> None:
        # Batch 09 / Snake.md 5.18: super().__init__ runs FIRST so the
        # QDialog C++ half exists before any Python attribute is
        # assigned. The Qt idiom is: parent is installed + the widget
        # tree is valid BY THE TIME user-code-touching attributes
        # populate. Without this, any future call to ``self.parent()``
        # / ``self.window()`` inside ``_build_entries`` would fail
        # because the underlying QDialog didn't exist yet. Matches the
        # pattern the first-run dialog adopted in batch 01.
        super().__init__(parent)
        self.setWindowTitle(
            f'Import Inspector — {self._TITLES.get(mode, mode)}'
        )
        self.resize(1040, 640)
        self.setMinimumSize(820, 480)
        self.setStyleSheet(f'QDialog {{ background-color: {theme.BG_PRIMARY}; }}')

        self._report = report
        self._mode = mode
        self._on_apply_corrections = on_apply_corrections
        self._on_delete_rows = on_delete_rows

        # F-022 (2026-04-28) — pending row deletions.
        # Holds FILTERED indices (= ``row_index`` as seen on WarningItem
        # and invalid entries) marked for exclusion. Flushed in one shot
        # via ``on_delete_rows`` when the user clicks "Apply Deletions".
        # Inspector stays open between marking and applying so the user
        # can stack multiple deletions before paying the re-validate cost.
        self._pending_deletions: set[int] = set()

        # Cache of key fields (the ones that cause duplicates)
        self._key_fields: set[str] = set()
        if mode == 'duplicate':
            try:
                from modules.column_meta_db import get_column_for_role_safe
                self._key_fields = {
                    get_column_for_role_safe('trademark_name'),
                    get_column_for_role_safe('app_no'),
                    get_column_for_role_safe('country'),
                }
            except Exception:
                self._key_fields = {'mark_text', 'app_no', 'country'}

        # Build the list of entries to display. Each entry is (label, payload).
        self._entries: list[tuple[str, object]] = self._build_entries()

        # Fixable-mode widgets: {(row_index, field_name): (QLineEdit, QLabel)}
        self._fix_entries: dict[tuple[int, str], tuple[QLineEdit, QLabel]] = {}

        # F-023 (2026-04-28) — Feature #4: bulk-apply for invalid mode.
        # Same shape as ``_fix_entries`` but no validation status icon
        # (invalid rows can hold non-date values too — e.g. an empty
        # trademark_name field that just needs any non-empty string).
        # ``row_index`` is the FILTERED index (see class docstring).
        self._invalid_entries: dict[tuple[int, str], QLineEdit] = {}

        self._build_ui()

    # ══════════════════════════════════════════════════════════════════
    #  Entry collection
    # ══════════════════════════════════════════════════════════════════

    def _build_entries(self) -> list[tuple[str, object]]:
        """Return a list of (label, payload) to show in the left list.

        Each label is annotated with a "🗑 marked" tag when the entry's
        FILTERED row index is in ``self._pending_deletions``.
        """
        if self._mode == 'duplicate':
            out: list[tuple[str, object]] = []
            for row in self._report.duplicate:
                rn = row.get('_row_num', '?')
                tm = self._trademark_of(row)
                tag = '  ·  merged' if row.get('_resolution') == 'merge' else ''
                tag = '  ·  skipped' if row.get('_resolution') == 'skip' else tag
                out.append((f'Row {rn}  ·  {tm}{tag}', row))
            return out

        if self._mode == 'invalid':
            out_inv: list[tuple[str, object]] = []
            for inv in self._report.invalid:
                rn = inv.get('row_num', '?')
                tm = self._trademark_of(inv.get('row', {}))
                # ``row_index`` here is the FILTERED index — same coordinate
                # space as ``self._pending_deletions``.
                fi = inv.get('row_index')
                tag = '  ·  🗑 marked' if fi in self._pending_deletions else ''
                out_inv.append((f'Row {rn}  ·  {tm}{tag}', inv))
            return out_inv

        if self._mode == 'fixable':
            out_fix: list[tuple[str, object]] = []
            for it in self._report.fixable_items:
                # ``it.row_index`` is the FILTERED index.
                tag = '  ·  🗑 marked' if it.row_index in self._pending_deletions else ''
                out_fix.append((
                    f'Row {it.display_row_num}  ·  {it.case_trademark}  ·  {it.field_name}{tag}',
                    it,
                ))
            return out_fix

        if self._mode == 'warning':
            return [(w, w) for w in self._report.warnings]

        return []

    def _trademark_of(self, row: dict) -> str:
        """Extract the trademark name from a row, preferring the role column."""
        try:
            from modules.column_meta_db import get_column_for_role_safe
            col = get_column_for_role_safe('trademark_name')
        except Exception:
            col = 'mark_text'
        v = row.get(col) or row.get('mark_text') or row.get('trademark_name')
        return str(v).strip() if v else '(unnamed)'

    # ══════════════════════════════════════════════════════════════════
    #  Build UI
    # ══════════════════════════════════════════════════════════════════

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(
            theme.PAD_WINDOW, theme.PAD_WINDOW, theme.PAD_WINDOW, 14)
        root.setSpacing(12)

        # ── Header ────────────────────────────────────────────────────
        header = QHBoxLayout()
        header.setSpacing(12)

        title = QLabel(self._TITLES.get(self._mode, self._mode))
        title.setStyleSheet(
            f"color: {theme.TEXT_PRIMARY}; font: bold 16pt 'Segoe UI';")
        header.addWidget(title)

        badge = QLabel(str(len(self._entries)))
        badge_color = {
            'duplicate': theme.STATUS_WARNING,
            'invalid': theme.STATUS_ERROR,
            'fixable': theme.BTN_WARNING,
            'warning': theme.STATUS_WARNING,
        }.get(self._mode, theme.STATUS_INFO)
        badge.setStyleSheet(
            f"QLabel {{ background-color: {badge_color}; color: white;"
            f" border-radius: 11px; padding: 2px 12px;"
            f" font: bold 11pt 'Segoe UI'; }}")
        header.addWidget(badge)

        header.addStretch()

        self._search = QLineEdit()
        # F-024 (2026-04-28) — Feature #2: smart search.
        # Matches against row number, trademark, field name, original
        # value, AND every field of the row data (any visible value).
        # So typing "US" finds rows where country=US, "2024" finds
        # any row mentioning 2024 anywhere, etc.
        self._search.setPlaceholderText(
            'Search anywhere — row #, trademark, field, value, country…')
        self._search.setFixedWidth(360)
        self._search.setStyleSheet(theme.entry_style())
        self._search.textChanged.connect(self._on_search_changed)
        header.addWidget(self._search)

        # F-024 — "Delete all matching" button (only when delete is wired).
        # Shows the count of currently visible matches; clicking marks
        # every one for deletion in a single action.
        self._delete_matching_btn: QPushButton | None = None
        if self._mode in ('invalid', 'fixable') and self._on_delete_rows is not None:
            self._delete_matching_btn = QPushButton('🗑 Delete all matching (0)')
            self._delete_matching_btn.setStyleSheet(
                f"QPushButton {{ background-color: rgba(220, 38, 38, 0.12);"
                f" color: {theme.STATUS_ERROR};"
                f" border: 1px solid {theme.STATUS_ERROR};"
                f" border-radius: 6px; padding: 6px 12px;"
                f" font: bold 10pt 'Segoe UI'; }}"
                f" QPushButton:hover {{ background-color: rgba(220, 38, 38, 0.20); }}"
                f" QPushButton:disabled {{ color: {theme.TEXT_MUTED};"
                f" background: transparent; border: 1px dashed {theme.BORDER_DEFAULT}; }}")
            self._delete_matching_btn.setFixedWidth(220)
            self._delete_matching_btn.setEnabled(False)
            self._delete_matching_btn.clicked.connect(self._delete_all_matching)
            header.addWidget(self._delete_matching_btn)

        root.addLayout(header)

        # ── Body (warning-mode skips the splitter) ───────────────────
        if self._mode == 'warning':
            self._build_warning_body(root)
        else:
            splitter = QSplitter(Qt.Orientation.Horizontal)
            splitter.setChildrenCollapsible(False)

            # Left: list
            self._list = QListWidget()
            self._list.setStyleSheet(
                f"QListWidget {{ background-color: {theme.BG_CARD};"
                f" border: 1px solid {theme.BORDER_DEFAULT};"
                f" border-radius: 10px; padding: 6px;"
                f" color: {theme.TEXT_PRIMARY}; font: 11pt 'Segoe UI'; }}"
                f" QListWidget::item {{ padding: 8px 10px; border-radius: 6px; }}"
                f" QListWidget::item:selected {{ background-color: {theme.BTN_PRIMARY};"
                f" color: white; }}"
                f" QListWidget::item:hover {{ background-color: {theme.BG_HOVER}; }}"
            )
            for label, _payload in self._entries:
                self._list.addItem(QListWidgetItem(label))
            self._list.currentRowChanged.connect(self._on_row_selected)
            splitter.addWidget(self._list)

            # Right: detail scroll area
            self._detail_scroll = QScrollArea()
            self._detail_scroll.setWidgetResizable(True)
            self._detail_scroll.setStyleSheet(
                f'QScrollArea {{ background-color: transparent; border: none; }}')
            placeholder = QLabel('Select an item on the left to see details.')
            placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
            placeholder.setStyleSheet(
                f"color: {theme.TEXT_MUTED}; font: 12pt 'Segoe UI';")
            self._detail_scroll.setWidget(placeholder)
            splitter.addWidget(self._detail_scroll)

            splitter.setStretchFactor(0, 1)
            splitter.setStretchFactor(1, 2)
            splitter.setSizes([340, 680])
            root.addWidget(splitter, 1)

            if self._entries:
                self._list.setCurrentRow(0)
            else:
                self._show_empty_state()

        # ── Bottom bar ────────────────────────────────────────────────
        bar = QHBoxLayout()
        bar.setContentsMargins(0, 6, 0, 0)

        # F-023 (2026-04-28): Apply Corrections is now shared by fixable
        # AND invalid modes. The handler drains both ``_fix_entries`` +
        # ``_invalid_entries`` in one shot.
        if self._mode in ('fixable', 'invalid') and self._entries:
            apply_btn = QPushButton('Apply Corrections')
            apply_btn.setStyleSheet(theme.primary_btn_style())
            apply_btn.setFixedWidth(180)
            apply_btn.clicked.connect(self._on_apply_clicked)
            bar.addWidget(apply_btn)

        # Apply Deletions button — visible only when the parent passed an
        # ``on_delete_rows`` callback AND there are pending deletions.
        # Lives next to "Apply Corrections" so the user can stack both.
        self._apply_del_btn: QPushButton | None = None
        if self._mode in ('invalid', 'fixable') and self._on_delete_rows is not None:
            self._apply_del_btn = QPushButton('Apply Deletions (0)')
            self._apply_del_btn.setStyleSheet(
                f"QPushButton {{ background-color: {theme.STATUS_ERROR};"
                f" color: white; border: none; border-radius: 6px;"
                f" padding: 8px 16px; font: bold 11pt 'Segoe UI'; }}"
                f" QPushButton:hover {{ background-color: rgba(220, 38, 38, 0.85); }}")
            self._apply_del_btn.setFixedWidth(200)
            self._apply_del_btn.clicked.connect(self._apply_pending_deletions)
            self._apply_del_btn.setVisible(False)
            bar.addWidget(self._apply_del_btn)

        bar.addStretch()

        close_btn = QPushButton('Close')
        close_btn.setStyleSheet(theme.secondary_btn_style())
        close_btn.setFixedWidth(theme.BTN_WIDTH_SM)
        close_btn.clicked.connect(self.close)
        bar.addWidget(close_btn)

        root.addLayout(bar)

    def _show_empty_state(self) -> None:
        lbl = QLabel('Nothing to show.')
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl.setStyleSheet(f"color: {theme.TEXT_MUTED}; font: 12pt 'Segoe UI';")
        self._detail_scroll.setWidget(lbl)

    def _build_warning_body(self, root: QVBoxLayout) -> None:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet('QScrollArea { background: transparent; border: none; }')
        content = QWidget()
        lay = QVBoxLayout(content)
        lay.setAlignment(Qt.AlignmentFlag.AlignTop)
        lay.setSpacing(8)
        if not self._entries:
            empty = QLabel('No warnings.')
            empty.setStyleSheet(f"color: {theme.TEXT_MUTED}; font: 12pt 'Segoe UI';")
            lay.addWidget(empty)
        else:
            for label, _ in self._entries:
                card = QFrame()
                card.setStyleSheet(theme.card_style())
                cl = QHBoxLayout(card)
                cl.setContentsMargins(
                    theme.PAD_CARD_X, theme.PAD_CARD_Y,
                    theme.PAD_CARD_X, theme.PAD_CARD_Y)
                dot = QLabel('●')
                dot.setStyleSheet(f"color: {theme.STATUS_WARNING}; font: 14pt 'Segoe UI';")
                dot.setFixedWidth(18)
                cl.addWidget(dot)
                txt = QLabel(label)
                txt.setWordWrap(True)
                txt.setStyleSheet(f"color: {theme.TEXT_PRIMARY}; font: 11pt 'Segoe UI';")
                cl.addWidget(txt, 1)
                lay.addWidget(card)
        scroll.setWidget(content)
        root.addWidget(scroll, 1)

    # ══════════════════════════════════════════════════════════════════
    #  Search filter
    # ══════════════════════════════════════════════════════════════════

    def _on_search_changed(self, text: str) -> None:
        if self._mode == 'warning':
            return
        q = text.strip().lower()
        visible_count = 0
        for i in range(self._list.count()):
            item = self._list.item(i)
            payload = self._entries[i][1] if i < len(self._entries) else None
            matches = (not q) or self._entry_matches_query(payload, q, item.text())
            item.setHidden(not matches)
            if matches:
                visible_count += 1
        self._refresh_delete_matching_btn(visible_count, has_query=bool(q))

    def _entry_matches_query(self, payload, q: str, label: str) -> bool:
        """Return True if ``payload`` (a row, invalid entry, or WarningItem)
        matches the lowercase query ``q``.

        Searches: the list label, every value in the row's data, and
        — for fixable items — the original value and reason text.
        """
        if not q:
            return True
        if q in label.lower():
            return True
        # Extract the row dict to scan.
        row = None
        if isinstance(payload, WarningItem):
            row = None  # WarningItem has no full row; label + extras below.
            extras = (
                payload.original_value, payload.reason,
                payload.case_trademark, payload.field_name,
            )
            for v in extras:
                if v and q in str(v).lower():
                    return True
        elif isinstance(payload, dict):
            row = payload.get('row') if 'row' in payload else payload
        if isinstance(row, dict):
            for k, v in row.items():
                if k.startswith('_') or v is None:
                    continue
                if q in str(v).lower():
                    return True
        return False

    def _refresh_delete_matching_btn(self, visible_count: int, has_query: bool) -> None:
        if self._delete_matching_btn is None:
            return
        # Don't count rows already marked for deletion towards the
        # actionable count — they're already pending.
        if has_query:
            actionable = self._collect_visible_indices() - self._pending_deletions
            n = len(actionable)
        else:
            n = 0
        self._delete_matching_btn.setText(f'🗑 Delete all matching ({n})')
        self._delete_matching_btn.setEnabled(n > 0)

    def _collect_visible_indices(self) -> set[int]:
        """Return the set of FILTERED indices for currently-visible entries."""
        out: set[int] = set()
        for i in range(self._list.count()):
            item = self._list.item(i)
            if item.isHidden():
                continue
            if i >= len(self._entries):
                continue
            payload = self._entries[i][1]
            fi = None
            if isinstance(payload, WarningItem):
                fi = payload.row_index
            elif isinstance(payload, dict):
                fi = payload.get('row_index')
            if isinstance(fi, int):
                out.add(fi)
        return out

    def _delete_all_matching(self) -> None:
        """Mark every currently-visible row for deletion.

        F-024 (2026-04-28) — Feature #2: bulk-delete by search filter.
        The user types a query (e.g. "US" to match country=US, or
        "2024" to match any 2024 date), the list filters in real time,
        then this button marks every visible row at once. They still
        have to click "Apply Deletions" to flush — the same two-step
        confirm-then-apply UX as the per-row 🗑 button.
        """
        if self._on_delete_rows is None:
            return
        targets = self._collect_visible_indices() - self._pending_deletions
        if not targets:
            return
        n = len(targets)
        query = self._search.text().strip()
        reply = QMessageBox.question(
            self, 'Mark all matching rows?',
            f'Mark {n} row(s) matching "{query}" for deletion?\n\n'
            f'They will appear with the 🗑 tag. Click "Apply Deletions" '
            f'at the bottom to flush — or "↩ Restore" individually if '
            f'you change your mind.',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        self._pending_deletions |= targets
        self._refresh_after_pending_change()
        # The labels changed — re-run the filter so visibility stays in sync.
        self._on_search_changed(self._search.text())

    # ══════════════════════════════════════════════════════════════════
    #  Row selection → detail panel
    # ══════════════════════════════════════════════════════════════════

    def _on_row_selected(self, index: int) -> None:
        if index < 0 or index >= len(self._entries):
            return
        _, payload = self._entries[index]
        if self._mode == 'duplicate':
            widget = self._build_duplicate_detail(payload)
        elif self._mode == 'invalid':
            widget = self._build_invalid_detail(payload)
        elif self._mode == 'fixable':
            widget = self._build_fixable_detail(payload)
        else:
            widget = QLabel('')
        self._detail_scroll.setWidget(widget)

    # ────────────────────────────────────────────────
    #  Duplicate detail
    # ────────────────────────────────────────────────

    def _build_duplicate_detail(self, row: dict) -> QWidget:
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(8, 0, 8, 8)
        layout.setSpacing(10)

        # Fetch the "other" row
        other_row: dict | None = None
        existing_id = row.get('_existing_case_id')
        if existing_id is not None:
            try:
                from modules import cases_db
                other_row = cases_db.get_case_by_id(existing_id)
            except Exception as exc:
                logger.warning('failed to fetch existing case %s: %s', existing_id, exc)
            left_label = f'DB case #{existing_id}'
        else:
            dup_of = row.get('_duplicate_of_row')
            for n_row in self._report.new:
                if n_row.get('_row_num') == dup_of:
                    other_row = n_row
                    break
            left_label = f'Row {dup_of}'

        row_num = row.get('_row_num', '?')
        right_label = f'Row {row_num}'

        # ── Compact header banner ────────────────────────────────
        banner = QLabel(
            f'<b>{right_label}</b> collides with <b>{left_label}</b> on '
            f'trademark + app_no + country. '
            f'Edit the <b>Final</b> column (or click ← → to pick a side), '
            f'then press <b>Apply merge</b>.'
        )
        banner.setWordWrap(True)
        banner.setStyleSheet(
            f"QLabel {{ background-color: rgba(99, 82, 221, 0.10);"
            f" color: {theme.TEXT_PRIMARY};"
            f" border-left: 4px solid {theme.BTN_PRIMARY};"
            f" border-radius: 6px; padding: 8px 12px;"
            f" font: 11pt 'Segoe UI'; }}")
        layout.addWidget(banner)

        # ── Toolbar: show-identical toggle + action buttons ──────
        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)

        show_all_btn = QPushButton('Show identical fields')
        show_all_btn.setCheckable(True)
        show_all_btn.setStyleSheet(theme.secondary_btn_style())
        show_all_btn.setFixedWidth(180)
        toolbar.addWidget(show_all_btn)

        use_left_all = QPushButton('⇐ Use all from ' + left_label)
        use_left_all.setStyleSheet(theme.secondary_btn_style())
        use_left_all.setFixedWidth(180)
        toolbar.addWidget(use_left_all)

        use_right_all = QPushButton('Use all from ' + right_label + ' ⇒')
        use_right_all.setStyleSheet(theme.secondary_btn_style())
        use_right_all.setFixedWidth(180)
        toolbar.addWidget(use_right_all)

        toolbar.addStretch()

        status_lbl = QLabel('')
        status_lbl.setStyleSheet(
            f"color: {theme.STATUS_SUCCESS}; font: bold 11pt 'Segoe UI';")
        if row.get('_resolution') == 'merge':
            status_lbl.setText('✓ merged')
        elif row.get('_resolution') == 'skip':
            status_lbl.setText('⦸ skipped')
        toolbar.addWidget(status_lbl)

        layout.addLayout(toolbar)

        # ── Column headers ───────────────────────────────────────
        hdr = QFrame()
        hdr.setStyleSheet(
            f'QFrame {{ background-color: rgba(99, 82, 221, 0.08);'
            f' border-radius: 6px; }}')
        hl = QHBoxLayout(hdr)
        hl.setContentsMargins(8, 6, 8, 6)
        hl.setSpacing(8)
        for text, width, stretch in [
            ('Field', 150, 0),
            (left_label, 0, 3),
            ('', 72, 0),
            (right_label, 0, 3),
            ('Final', 0, 4),
        ]:
            lbl = QLabel(text)
            lbl.setStyleSheet(
                f"color: {theme.TEXT_ACCENT}; font: bold 10pt 'Segoe UI';"
                f" background: transparent;")
            if width:
                lbl.setFixedWidth(width)
            if stretch:
                hl.addWidget(lbl, stretch)
            else:
                hl.addWidget(lbl)
        layout.addWidget(hdr)

        # ── Merge table ──────────────────────────────────────────
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet(
            'QScrollArea { background: transparent; border: none; }')
        body = QWidget()
        body_lay = QVBoxLayout(body)
        body_lay.setContentsMargins(0, 0, 0, 0)
        body_lay.setSpacing(3)
        body_lay.setAlignment(Qt.AlignmentFlag.AlignTop)

        edits: dict[str, QLineEdit] = {}
        diff_rows: list[QFrame] = []
        same_rows: list[QFrame] = []

        # Union of field names from both rows + always include key fields,
        # sorted with key fields pinned to the top.
        union = {f for f in (list(row.keys()) + list((other_row or {}).keys()))
                 if f not in _HIDDEN_FIELDS and not f.startswith('_')}
        union |= {k for k in self._key_fields if k}
        all_fields = (
            sorted(f for f in union if f in self._key_fields)
            + sorted(f for f in union if f not in self._key_fields)
        )

        for fname in all_fields:
            left_val = (other_row or {}).get(fname)
            right_val = row.get(fname)
            is_key = fname in self._key_fields
            is_diff = left_val != right_val

            frow = self._build_merge_field_row(
                fname, left_val, right_val, is_key, is_diff, edits)
            body_lay.addWidget(frow)
            if is_diff or is_key:
                diff_rows.append(frow)
            else:
                frow.setVisible(False)
                same_rows.append(frow)

        if not diff_rows and not same_rows:
            empty = QLabel('No fields to compare.')
            empty.setStyleSheet(f"color: {theme.TEXT_MUTED}; font: 11pt 'Segoe UI';")
            body_lay.addWidget(empty)

        scroll.setWidget(body)
        layout.addWidget(scroll, 1)

        # Toggle handler
        def _toggle_all(checked: bool) -> None:
            for r in same_rows:
                r.setVisible(checked)
            show_all_btn.setText(
                'Hide identical fields' if checked else 'Show identical fields')
        show_all_btn.toggled.connect(_toggle_all)

        # "Use all" handlers — fill Final column from one side
        def _fill_from(source: dict | None) -> None:
            if source is None:
                return
            for fn, entry in edits.items():
                v = source.get(fn)
                entry.setText('' if v is None else str(v))
        use_left_all.clicked.connect(lambda: _fill_from(other_row))
        use_right_all.clicked.connect(lambda: _fill_from(row))

        # ── Bottom per-row action bar ────────────────────────────
        actions = QHBoxLayout()
        actions.setContentsMargins(0, 6, 0, 0)
        actions.setSpacing(8)

        merge_btn = QPushButton('Apply merge')
        merge_btn.setStyleSheet(theme.primary_btn_style())
        merge_btn.setFixedWidth(150)
        merge_btn.clicked.connect(
            lambda _=False, r=row, e=edits, s=status_lbl:
                self._apply_merge(r, e, s))
        actions.addWidget(merge_btn)

        skip_btn = QPushButton('Skip this row')
        skip_btn.setStyleSheet(theme.secondary_btn_style())
        skip_btn.setFixedWidth(130)
        skip_btn.clicked.connect(
            lambda _=False, r=row, s=status_lbl: self._mark_skip(r, s))
        actions.addWidget(skip_btn)

        actions.addStretch()
        layout.addLayout(actions)

        return container

    def _build_merge_field_row(
        self,
        field_name: str,
        left_val,
        right_val,
        is_key: bool,
        is_diff: bool,
        edits: dict,
    ) -> QFrame:
        """One row of the merge table: [Field | Left | ← → | Right | Final]."""
        w = QFrame()
        bg = 'transparent'
        border_left = 'none'
        if is_key:
            bg = 'rgba(99, 82, 221, 0.08)'
            border_left = f'3px solid {theme.BTN_PRIMARY}'
        elif is_diff:
            bg = 'rgba(202, 138, 4, 0.10)'
        w.setStyleSheet(
            f'QFrame {{ background-color: {bg}; border-left: {border_left};'
            f' border-radius: 4px; }}')
        lay = QHBoxLayout(w)
        lay.setContentsMargins(8, 3, 8, 3)
        lay.setSpacing(8)

        # Field name
        prefix = '🔒 ' if is_key else ''
        name = QLabel(f'{prefix}{field_name}')
        name.setFixedWidth(150)
        name.setToolTip(field_name)
        name.setStyleSheet(
            f"color: {theme.TEXT_SECONDARY}; font: bold 10pt 'Segoe UI';"
            f" background: transparent;")
        lay.addWidget(name)

        # Left value (read-only label)
        left_lbl = QLabel(_fmt(left_val))
        left_lbl.setWordWrap(True)
        left_lbl.setToolTip(_fmt(left_val))
        left_lbl.setStyleSheet(
            f"color: {theme.TEXT_PRIMARY}; font: 10pt 'Segoe UI';"
            f" background: transparent; padding: 4px 6px;")
        lay.addWidget(left_lbl, 3)

        # Pick buttons
        pick_box = QWidget()
        pick_lay = QHBoxLayout(pick_box)
        pick_lay.setContentsMargins(0, 0, 0, 0)
        pick_lay.setSpacing(2)
        pick_box.setFixedWidth(72)

        # Final editor (created first so buttons can reference it)
        final_entry = QLineEdit()
        final_entry.setText('' if right_val is None else str(right_val))
        final_entry.setStyleSheet(theme.entry_style())
        if is_key:
            final_entry.setReadOnly(True)
            final_entry.setStyleSheet(
                theme.entry_style()
                + ' QLineEdit { background-color: rgba(99, 82, 221, 0.08); }')

        def _pick_left():
            final_entry.setText('' if left_val is None else str(left_val))
        def _pick_right():
            final_entry.setText('' if right_val is None else str(right_val))

        btn_l = QPushButton('←')
        btn_l.setFixedSize(32, 26)
        btn_l.setToolTip(f'Use value from {_fmt(left_val)}')
        btn_l.setStyleSheet(
            f"QPushButton {{ background-color: {theme.BG_INPUT};"
            f" color: {theme.TEXT_PRIMARY};"
            f" border: 1px solid {theme.BORDER_DEFAULT};"
            f" border-radius: 5px; font: bold 11pt 'Segoe UI'; }}"
            f" QPushButton:hover {{ background-color: {theme.BG_HOVER}; }}"
            f" QPushButton:disabled {{ color: {theme.TEXT_MUTED};"
            f" background: transparent; border: none; }}")
        btn_l.clicked.connect(_pick_left)
        btn_l.setEnabled(not is_key)
        pick_lay.addWidget(btn_l)

        btn_r = QPushButton('→')
        btn_r.setFixedSize(32, 26)
        btn_r.setToolTip(f'Use value from {_fmt(right_val)}')
        btn_r.setStyleSheet(btn_l.styleSheet())
        btn_r.clicked.connect(_pick_right)
        btn_r.setEnabled(not is_key)
        pick_lay.addWidget(btn_r)

        lay.addWidget(pick_box)

        # Right value (read-only label)
        right_lbl = QLabel(_fmt(right_val))
        right_lbl.setWordWrap(True)
        right_lbl.setToolTip(_fmt(right_val))
        right_lbl.setStyleSheet(
            f"color: {theme.TEXT_PRIMARY}; font: 10pt 'Segoe UI';"
            f" background: transparent; padding: 4px 6px;")
        lay.addWidget(right_lbl, 3)

        # Final editor
        lay.addWidget(final_entry, 4)
        edits[field_name] = final_entry

        return w

    def _apply_merge(self, row: dict, edits: dict, status: QLabel) -> None:
        """Write Final column values back into the row dict and flag resolution."""
        changed = 0
        for field_name, entry in edits.items():
            new_text = entry.text()
            new_val = new_text if new_text != '' else None
            if row.get(field_name) != new_val:
                row[field_name] = new_val
                changed += 1
        row['_resolution'] = 'merge'
        # F-018 audit fix: guard against destroyed QLabel widget.
        try:
            status.setText(f'✓ merged — {changed} field(s)')
            status.setStyleSheet(
                f"color: {theme.STATUS_SUCCESS}; font: bold 11pt 'Segoe UI';")
        except RuntimeError:
            pass
        self._refresh_list_labels()

    def _mark_skip(self, row: dict, status: QLabel) -> None:
        row['_resolution'] = 'skip'
        # F-018 audit fix: guard against destroyed QLabel widget.
        try:
            status.setText('⦸ marked to skip')
            status.setStyleSheet(
                f"color: {theme.TEXT_MUTED}; font: bold 11pt 'Segoe UI';")
        except RuntimeError:
            pass
        self._refresh_list_labels()

    def _refresh_list_labels(self) -> None:
        """Rebuild list labels to reflect _resolution tags after user action."""
        if self._mode != 'duplicate':
            return
        current = self._list.currentRow()
        new_entries = self._build_entries()
        for i, (label, _) in enumerate(new_entries):
            if i < self._list.count():
                self._list.item(i).setText(label)
        self._entries = new_entries
        if current >= 0:
            self._list.setCurrentRow(current)

    def _build_row_card(
        self,
        title: str,
        row: dict,
        other: dict | None,
        *,
        compare: bool,
    ) -> QWidget:
        card = QFrame()
        card.setStyleSheet(theme.card_style())
        layout = QVBoxLayout(card)
        layout.setContentsMargins(
            theme.PAD_CARD_X, theme.PAD_CARD_Y,
            theme.PAD_CARD_X, theme.PAD_CARD_Y)
        layout.setSpacing(4)

        header = QLabel(title)
        header.setStyleSheet(theme.section_title_style())
        layout.addWidget(header)

        if not row:
            empty = QLabel('(not available)')
            empty.setStyleSheet(f"color: {theme.TEXT_MUTED}; font: 11pt 'Segoe UI';")
            layout.addWidget(empty)
            return card

        for field_name in sorted(row.keys()):
            if field_name in _HIDDEN_FIELDS or field_name.startswith('_'):
                continue
            value = row.get(field_name)
            other_val = other.get(field_name) if (compare and other) else None

            is_key = field_name in self._key_fields
            is_diff = compare and other is not None and other_val != value

            layout.addWidget(self._build_field_row(field_name, value, is_key, is_diff))

        return card

    def _build_field_row(
        self,
        field_name: str,
        value,
        is_key: bool,
        is_diff: bool,
    ) -> QWidget:
        w = QFrame()
        bg = 'transparent'
        border_left = 'none'
        if is_key:
            bg = 'rgba(99, 82, 221, 0.08)'
            border_left = f'3px solid {theme.BTN_PRIMARY}'
        elif is_diff:
            bg = 'rgba(202, 138, 4, 0.12)'
        w.setStyleSheet(
            f'QFrame {{ background-color: {bg}; border-left: {border_left};'
            f' border-radius: 4px; }}')
        lay = QHBoxLayout(w)
        lay.setContentsMargins(8, 4, 8, 4)
        lay.setSpacing(8)

        name = QLabel(field_name)
        name.setFixedWidth(140)
        name.setStyleSheet(
            f"color: {theme.TEXT_SECONDARY}; font: bold 10pt 'Segoe UI';")
        lay.addWidget(name)

        val = QLabel(_fmt(value))
        val.setWordWrap(True)
        val.setStyleSheet(
            f"color: {theme.TEXT_PRIMARY}; font: 11pt 'Segoe UI';")
        lay.addWidget(val, 1)
        return w

    # ────────────────────────────────────────────────
    #  Invalid detail
    # ────────────────────────────────────────────────

    def _build_invalid_detail(self, inv: dict) -> QWidget:
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(8, 0, 8, 8)
        layout.setSpacing(10)

        reason = inv.get('reason', 'Unknown reason')
        row_num = inv.get('row_num', '?')
        # NOTE: ``row_index`` is the FILTERED index from the most recent
        # validate() call — see class docstring. Pass it back unchanged
        # to ``on_apply_corrections`` / ``on_delete_rows``; the parent
        # window does the filtered → original translation.
        row_index = inv.get('row_index')
        bad_field = inv.get('field_name')
        row_data = inv.get('row', {})

        banner = QLabel(f'Row {row_num} — {reason}')
        banner.setWordWrap(True)
        banner.setStyleSheet(
            f"QLabel {{ background-color: rgba(220, 38, 38, 0.12);"
            f" color: {theme.STATUS_ERROR}; border-left: 4px solid {theme.STATUS_ERROR};"
            f" border-radius: 6px; padding: 10px 12px;"
            f" font: bold 11pt 'Segoe UI'; }}")
        layout.addWidget(banner)

        # ── Pending deletion banner ─────────────────────────────────
        if row_index in self._pending_deletions:
            pending = QLabel(
                '🗑 This row is marked for deletion. '
                'It will be excluded from the import when you click '
                '"Apply Deletions" at the bottom. '
                'Click "Restore" below to keep it.'
            )
            pending.setWordWrap(True)
            pending.setStyleSheet(
                f"QLabel {{ background-color: rgba(120, 120, 120, 0.15);"
                f" color: {theme.TEXT_PRIMARY};"
                f" border-left: 4px solid {theme.TEXT_MUTED};"
                f" border-radius: 6px; padding: 8px 12px;"
                f" font: 11pt 'Segoe UI'; }}")
            layout.addWidget(pending)

        # ── Editable fix card (for the flagged field) ──
        if row_index is not None and bad_field:
            fix_card = QFrame()
            fix_card.setStyleSheet(theme.card_style())
            fl = QVBoxLayout(fix_card)
            fl.setContentsMargins(
                theme.PAD_CARD_X, theme.PAD_CARD_Y,
                theme.PAD_CARD_X, theme.PAD_CARD_Y)
            fl.setSpacing(8)

            title = QLabel(f'Fix the value for "{bad_field}"')
            title.setStyleSheet(theme.section_title_style())
            fl.addWidget(title)

            # F-023 (2026-04-28) — Feature #4: invalid rows now follow the
            # bulk-apply pattern. Type into multiple rows, then click
            # "Apply Corrections" once at the bottom — instead of clicking
            # "Save & re-validate" after each row (slow + closes the
            # inspector after every single edit).
            hint = QLabel(
                'Enter the missing value, then move on to the next row. '
                'When done, click "Apply Corrections" at the bottom — '
                'all rows will be re-validated together.')
            hint.setWordWrap(True)
            hint.setStyleSheet(
                f"color: {theme.TEXT_SECONDARY}; font: 10pt 'Segoe UI';")
            fl.addWidget(hint)

            input_row = QHBoxLayout()
            lbl = QLabel(bad_field)
            lbl.setFixedWidth(150)
            lbl.setStyleSheet(
                f"color: {theme.TEXT_PRIMARY}; font: bold 11pt 'Segoe UI';")
            input_row.addWidget(lbl)

            # Reuse an existing entry if the user already typed into this
            # row earlier — same pattern as fixable mode. The QLineEdit
            # widget itself is kept across re-renders so its text stays
            # visible when the user navigates away and back.
            key = (row_index, bad_field)
            existing = self._invalid_entries.get(key)
            entry = QLineEdit()
            if existing is not None:
                entry.setText(existing.text())
            else:
                current = row_data.get(bad_field)
                entry.setText('' if current is None else str(current))
            entry.setStyleSheet(theme.entry_style())
            self._invalid_entries[key] = entry
            input_row.addWidget(entry, 1)
            fl.addLayout(input_row)

            layout.addWidget(fix_card)

        # ── Delete / Restore button row ─────────────────────────────
        if row_index is not None and self._on_delete_rows is not None:
            del_row = QHBoxLayout()
            del_row.setContentsMargins(0, 0, 0, 0)
            del_row.setSpacing(8)

            if row_index in self._pending_deletions:
                restore_btn = QPushButton('↩ Restore (keep this row)')
                restore_btn.setStyleSheet(theme.secondary_btn_style())
                restore_btn.setFixedWidth(220)
                restore_btn.clicked.connect(
                    lambda _=False, ri=row_index: self._unmark_delete(ri))
                del_row.addWidget(restore_btn)
            else:
                tm_label = self._trademark_of(row_data)
                del_btn = QPushButton('🗑 Exclude this row from import')
                del_btn.setStyleSheet(
                    f"QPushButton {{ background-color: {theme.STATUS_ERROR};"
                    f" color: white; border: none; border-radius: 6px;"
                    f" padding: 8px 16px; font: bold 11pt 'Segoe UI'; }}"
                    f" QPushButton:hover {{ background-color: rgba(220, 38, 38, 0.85); }}")
                del_btn.setFixedWidth(260)
                del_btn.clicked.connect(
                    lambda _=False, ri=row_index, rn=row_num, t=tm_label:
                        self._request_delete(ri, rn, t))
                del_row.addWidget(del_btn)

            del_row.addStretch()
            layout.addLayout(del_row)

        layout.addWidget(
            self._build_row_card('Row contents', row_data, None, compare=False))
        return container

    # ══════════════════════════════════════════════════════════════════
    #  Pending deletions (Feature #1)
    # ══════════════════════════════════════════════════════════════════
    # F-023 (2026-04-28): the per-row ``_apply_invalid_fix`` helper used
    # to close the inspector after a single Save & re-validate click.
    # Feature #4 retired that pattern in favour of the bulk Apply
    # Corrections button shared with fixable mode (handler:
    # ``_on_apply_clicked``). The per-row flow is no longer reachable
    # from the UI and the helper is gone — search history if you need
    # the old behaviour.

    def _request_delete(self, row_index: int, row_num, trademark: str) -> None:
        """Mark a row for deletion (no immediate side-effects).

        ``row_index`` is the FILTERED index (same coordinate space as
        ``self._pending_deletions``). The parent window translates it
        when ``_apply_pending_deletions`` fires the callback.
        """
        if row_index in self._pending_deletions:
            return
        # One confirmation per click — user can still Restore before Apply.
        reply = QMessageBox.question(
            self, 'Exclude row?',
            f'Exclude row {row_num} ("{trademark or "(unnamed)"}") from this import?\n\n'
            f'The row will be marked and removed when you click '
            f'"Apply Deletions" at the bottom. Other rows can still be '
            f'fixed before applying.',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        self._pending_deletions.add(row_index)
        self._refresh_after_pending_change()

    def _unmark_delete(self, row_index: int) -> None:
        """Restore a row that was previously marked for deletion."""
        self._pending_deletions.discard(row_index)
        self._refresh_after_pending_change()

    def _refresh_after_pending_change(self) -> None:
        """Refresh list labels + currently-shown detail panel + Apply bar."""
        # Rebuild list entries (so the "🗑 marked" tag appears/disappears).
        current = self._list.currentRow() if hasattr(self, '_list') else -1
        self._entries = self._build_entries()
        if hasattr(self, '_list'):
            for i, (label, _) in enumerate(self._entries):
                if i < self._list.count():
                    self._list.item(i).setText(label)
            if 0 <= current < self._list.count():
                # Re-select to refresh the detail panel showing pending state.
                self._list.setCurrentRow(current)
                self._on_row_selected(current)

        # Refresh the Apply Deletions button visibility / count.
        if hasattr(self, '_apply_del_btn') and self._apply_del_btn is not None:
            n = len(self._pending_deletions)
            self._apply_del_btn.setText(f'Apply Deletions ({n})')
            self._apply_del_btn.setVisible(n > 0)

    def _apply_pending_deletions(self) -> None:
        """Flush ``_pending_deletions`` to the parent's delete callback.

        Closes the inspector once the parent acknowledges — the parent
        re-validates and rebuilds Step 2, which makes any further
        interaction with this stale window confusing.
        """
        if not self._pending_deletions:
            return
        callback = self._on_delete_rows
        if callback is None:
            QMessageBox.warning(
                self, 'Not available',
                'Delete callback is not wired for this inspector.')
            return
        # FILTERED indices — caller translates to original via _index_map.
        filtered_indices = sorted(self._pending_deletions)
        n = len(filtered_indices)
        reply = QMessageBox.question(
            self, 'Apply deletions?',
            f'Exclude {n} row(s) from this import?\n\n'
            f'The remaining rows will be re-validated.',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        self.close()
        callback(filtered_indices)

    # ────────────────────────────────────────────────
    #  Fixable detail
    # ────────────────────────────────────────────────

    def _build_fixable_detail(self, item: WarningItem) -> QWidget:
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(8, 0, 8, 8)
        layout.setSpacing(10)

        # NOTE: ``item.row_index`` is the FILTERED index from the most
        # recent validate() call — see class docstring. The parent
        # window translates filtered → original via its ``_index_map``.
        is_marked = item.row_index in self._pending_deletions

        # ── Pending deletion banner ─────────────────────────────────
        if is_marked:
            pending = QLabel(
                '🗑 This row is marked for deletion. '
                'It will be excluded from the import when you click '
                '"Apply Deletions" at the bottom. '
                'Click "Restore" below to keep it.'
            )
            pending.setWordWrap(True)
            pending.setStyleSheet(
                f"QLabel {{ background-color: rgba(120, 120, 120, 0.15);"
                f" color: {theme.TEXT_PRIMARY};"
                f" border-left: 4px solid {theme.TEXT_MUTED};"
                f" border-radius: 6px; padding: 8px 12px;"
                f" font: 11pt 'Segoe UI'; }}")
            layout.addWidget(pending)

        card = QFrame()
        card.setStyleSheet(theme.card_style())
        cl = QVBoxLayout(card)
        cl.setContentsMargins(
            theme.PAD_CARD_X, theme.PAD_CARD_Y,
            theme.PAD_CARD_X, theme.PAD_CARD_Y)
        cl.setSpacing(8)

        header = QLabel(
            f'Row {item.display_row_num}  ·  {item.case_trademark}  ·  {item.field_name}')
        header.setStyleSheet(theme.section_title_style())
        cl.addWidget(header)

        orig = QLabel(f'Original value:  "{item.original_value}"')
        orig.setStyleSheet(
            f"QLabel {{ background-color: rgba(0,0,0,0.04);"
            f" color: {theme.TEXT_PRIMARY};"
            f" border-radius: 6px; padding: 6px 10px;"
            f" font: 11pt 'Consolas', monospace; }}")
        cl.addWidget(orig)

        reason_lbl = QLabel(f'Reason:  {item.reason}')
        reason_lbl.setWordWrap(True)
        reason_lbl.setStyleSheet(
            f"color: {theme.STATUS_WARNING}; font: 11pt 'Segoe UI';")
        cl.addWidget(reason_lbl)

        input_row = QHBoxLayout()
        lbl = QLabel('Corrected value:')
        lbl.setFixedWidth(130)
        lbl.setStyleSheet(f"color: {theme.TEXT_PRIMARY}; font: 11pt 'Segoe UI';")
        input_row.addWidget(lbl)

        key = (item.row_index, item.field_name)
        existing = self._fix_entries.get(key)
        entry = QLineEdit()
        entry.setPlaceholderText('YYYY-MM-DD')
        entry.setStyleSheet(theme.entry_style())
        status = QLabel('❌')
        status.setFixedWidth(30)
        status.setStyleSheet(f"color: {theme.STATUS_ERROR}; font: 14pt 'Segoe UI';")

        if existing is not None:
            entry.setText(existing[0].text())
            self._update_fix_status(entry.text(), status, item.field_name)

        entry.textChanged.connect(
            lambda text, s=status, fn=item.field_name:
                self._update_fix_status(text, s, fn))

        self._fix_entries[key] = (entry, status)

        input_row.addWidget(entry, 1)
        input_row.addWidget(status)
        cl.addLayout(input_row)

        layout.addWidget(card)

        # ── Delete / Restore button row ─────────────────────────────
        if self._on_delete_rows is not None:
            del_row = QHBoxLayout()
            del_row.setContentsMargins(0, 0, 0, 0)
            del_row.setSpacing(8)

            if is_marked:
                restore_btn = QPushButton('↩ Restore (keep this row)')
                restore_btn.setStyleSheet(theme.secondary_btn_style())
                restore_btn.setFixedWidth(220)
                restore_btn.clicked.connect(
                    lambda _=False, ri=item.row_index: self._unmark_delete(ri))
                del_row.addWidget(restore_btn)
            else:
                del_btn = QPushButton('🗑 Exclude this row from import')
                del_btn.setStyleSheet(
                    f"QPushButton {{ background-color: {theme.STATUS_ERROR};"
                    f" color: white; border: none; border-radius: 6px;"
                    f" padding: 8px 16px; font: bold 11pt 'Segoe UI'; }}"
                    f" QPushButton:hover {{ background-color: rgba(220, 38, 38, 0.85); }}")
                del_btn.setFixedWidth(260)
                del_btn.clicked.connect(
                    lambda _=False, ri=item.row_index, rn=item.display_row_num,
                           t=item.case_trademark:
                        self._request_delete(ri, rn, t))
                del_row.addWidget(del_btn)

            del_row.addStretch()
            layout.addLayout(del_row)

        layout.addStretch()
        return container

    def _update_fix_status(self, value: str, status: QLabel, field_name: str) -> None:
        v = (value or '').strip()
        ok = False
        if v:
            try:
                ok = to_date(v) is not None
            except (ImportValidationError, Exception):
                ok = False
        if ok:
            status.setText('✅')
            status.setStyleSheet(
                f"color: {theme.STATUS_SUCCESS}; font: 14pt 'Segoe UI';")
        else:
            status.setText('❌')
            status.setStyleSheet(
                f"color: {theme.STATUS_ERROR}; font: 14pt 'Segoe UI';")

    def _on_apply_clicked(self) -> None:
        """Bulk-apply collected corrections (fixable + invalid modes).

        F-023 (2026-04-28) — invalid mode joined the bulk pattern, so
        this method now drains BOTH ``_fix_entries`` (date corrections,
        validated against ``YYYY-MM-DD``) and ``_invalid_entries``
        (free-form corrections to fields like ``mark_text``, no format
        check required at this layer — the validator will re-check).
        """
        corrections: list[dict] = []
        invalid_dates: list[dict] = []

        # ── Fixable: date-format corrections (validated client-side) ──
        for (row_index, field_name), (entry, _status) in self._fix_entries.items():
            v = entry.text().strip()
            if not v:
                continue
            c = {'row_index': row_index, 'field_name': field_name, 'new_value': v}
            try:
                if to_date(v) is None:
                    invalid_dates.append(c)
                else:
                    corrections.append(c)
            except Exception:
                invalid_dates.append(c)

        # ── Invalid: free-form corrections (e.g. fill empty mark_text). ──
        # No client-side format check — the re-validate run inside
        # apply_corrections will surface anything still wrong.
        for (row_index, field_name), entry in self._invalid_entries.items():
            v = entry.text().strip()
            if not v:
                continue
            corrections.append({
                'row_index': row_index,
                'field_name': field_name,
                'new_value': v,
            })

        if invalid_dates:
            QMessageBox.warning(
                self, 'Invalid Corrections',
                f'{len(invalid_dates)} date correction(s) have invalid format.\n'
                'Required format: YYYY-MM-DD (e.g. 2024-12-31)')
            return

        if not corrections:
            QMessageBox.information(
                self, 'Nothing to apply',
                'Type a value into at least one row, then click '
                '"Apply Corrections" again.')
            return

        callback = self._on_apply_corrections
        self.close()
        if callback:
            callback(corrections)
