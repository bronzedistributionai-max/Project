"""
ui/redesign/import_window.py — 2-step Excel import interface (direct, no mapping).
No direct SQL, no event_bus from here, no import pandas.

Step 1: File selection + essential role assignment
    User selects an Excel file and assigns which columns correspond
    to system fields (Trademark Name, Deadline, App No, Country).
    All columns are imported as-is — role assignment only identifies
    key fields for notifications and duplicate detection.

Step 2: Analysis report + import result
    Validates, shows summary, handles duplicates, and writes to DB.
"""

from __future__ import annotations
import logging
import os
import threading
from dataclasses import dataclass

from PyQt6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog,
    QFrame, QHBoxLayout, QLabel, QMessageBox, QProgressBar, QPushButton,
    QRadioButton, QScrollArea, QVBoxLayout, QWidget,
)
from PyQt6.QtCore import Qt, QThread, QTimer, pyqtSignal

from modules import column_meta_db, excel_importer, import_validator, import_writer, settings_db
# R2-1: do NOT do `from modules.import_validator import apply_corrections`.
# That binding is captured at IMPORT time and silently bypasses the
# api_client monkey-patch installed in client mode. Always go through the
# `import_validator` module reference so sys.modules dispatch wins.
from ui import theme
from ui.base_window import BaseWindow
from utils.column_names import sanitize_column_name
from utils import event_bus
from utils.setting_keys import Events, SystemKeys

_DEFAULT_MAX_EXCEL_MB: int = 50  # Fallback if setting not found
_WORKER_TIMEOUT_SECONDS: int = 300  # 5-minute timeout for background tasks

logger = logging.getLogger(__name__)

# Essential roles the user assigns to Excel columns during import
_ESSENTIAL_ROLES_UI: list[tuple[str, str, bool]] = [
    # (role_key, display_label, is_required)
    ('trademark_name', 'Trademark Name', True),
    ('deadline', 'Deadline / Expiry Date', False),
    ('app_no', 'Application Number', False),
    ('country', 'Country / Region', False),
    ('status', 'Status', False),
]

# Keywords for auto-detecting role assignments from Excel headers
_ROLE_KEYWORDS: dict[str, list[str]] = {
    'trademark_name': ['trademark', 'mark', 'brand'],
    'deadline': ['deadline', 'expiry', 'expiration', 'due'],
    'app_no': ['app_no', 'application', 'serial', 'case_no'],
    'country': ['country', 'region', 'jurisdiction'],
    'status': ['status'],
}


@dataclass
class DetectedDateColumn:
    """Result of date-column auto-detection for a single column.

    F-039 (2026-04-28): the detector now reports per-column metadata
    (year range, sample count, confidence verdict) so the UI can ask
    the user to confirm suspicious matches instead of silently typing
    every Excel-serial-castable column as a date.
    """
    column_name: str
    confident: bool
    year_min: int
    year_max: int
    sample_count: int
    suspicion_reason: str  # empty when confident=True


def _detect_date_columns(
    rows: list[dict],
    col_mapping: dict[str, str],
    essential_cols: set[str],
) -> list[DetectedDateColumn]:
    """Detect non-role columns that contain date values (without modifying DB).

    Samples up to 100 rows. If >= 80% of non-null values in a column parse
    as dates, the column is a candidate. The detector then classifies each
    candidate as ``confident`` or ``suspicious`` based on the *distribution*
    of parsed years — protecting against the Excel-serial false-positive
    where small integer columns (``sn``, ``classes``) decode as 1900-19xx
    dates and get permanently typed as date columns.

    Heuristic for confident → suspicious:
      * median parsed year < 1970        — likely small Excel-serial cast
      * year range < 2 years AND median < 2000  — narrow & old, suspicious

    The actual column_meta update is deferred to the write phase so that
    cancelling the import does not leave permanent schema changes.
    """
    from utils.date_utils import to_date
    from utils.exceptions import ImportValidationError

    skip = essential_cols | {'_raw_status', 'status_id', 'exp_date_is_na', 'status_notes'}
    detected: list[DetectedDateColumn] = []

    # Fetch column metadata once before the loop (avoids O(columns) DB queries)
    try:
        _meta_by_col = {m['column_name']: m for m in column_meta_db.get_all()}
    except Exception:
        _meta_by_col = {}

    # Deduplicate DB columns (multiple headers may map to the same column)
    checked: set[str] = set()
    for db_col in col_mapping.values():
        if db_col in skip or db_col.startswith('_') or db_col in checked:
            continue
        checked.add(db_col)

        # Skip if already typed as date in column_meta
        try:
            meta = _meta_by_col.get(db_col)
            if meta and meta.get('column_type') == 'date':
                continue
        except Exception:
            continue

        # Sample values from first 100 rows; collect parsed years for
        # confidence analysis below (not just a count).
        non_null_count = 0
        parsed_years: list[int] = []
        for row in rows[:100]:
            val = row.get(db_col)
            if val is None:
                continue
            non_null_count += 1
            try:
                d = to_date(val)
                if d is not None:
                    parsed_years.append(d.year)
            except (ImportValidationError, Exception):
                pass

        if non_null_count == 0:
            continue
        if len(parsed_years) / non_null_count < 0.8:
            continue

        # F-039 confidence classification.
        year_min = min(parsed_years)
        year_max = max(parsed_years)
        median_year = sorted(parsed_years)[len(parsed_years) // 2]
        year_range = year_max - year_min

        suspicion = ''
        if median_year < 1970:
            suspicion = (
                f'median parsed year is {median_year} — values look like small '
                f'integers cast to Excel-epoch dates, not real dates.'
            )
        elif year_range < 2 and median_year < 2000:
            suspicion = (
                f'all parsed dates fall in {year_min}-{year_max} — narrow '
                f'range in the early 1900s suggests a number column.'
            )

        detected.append(DetectedDateColumn(
            column_name=db_col,
            confident=not suspicion,
            year_min=year_min,
            year_max=year_max,
            sample_count=len(parsed_years),
            suspicion_reason=suspicion,
        ))
        logger.info(
            'Auto-detected date column (deferred): %s [%s] %d-%d (n=%d)%s',
            db_col,
            'confident' if not suspicion else 'suspicious',
            year_min, year_max, len(parsed_years),
            f' — {suspicion}' if suspicion else '',
        )

    return detected


class _DateConfirmDialog(QDialog):
    """F-039 (2026-04-28): user confirmation for auto-detected date columns.

    Shows every candidate the detector found, with its parsed year range
    and a suspicion notice when the heuristic flagged it. Confident
    candidates are pre-checked; suspicious ones are unchecked so the
    user opts in deliberately.

    Returns the set of column names the user kept (via ``picked()``).
    """

    def __init__(
        self,
        detections: list[DetectedDateColumn],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle('Confirm Date Columns')
        self.setMinimumWidth(560)
        self._checkboxes: dict[str, QCheckBox] = {}

        root = QVBoxLayout(self)
        root.setSpacing(10)

        intro = QLabel(
            'The importer detected the following columns as possible dates. '
            'Confirm which ones should be treated as date fields — '
            'unchecked columns will be imported as plain text.'
        )
        intro.setWordWrap(True)
        intro.setStyleSheet(
            f"color: {theme.TEXT_PRIMARY}; font: 11pt 'Segoe UI';"
        )
        root.addWidget(intro)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet('QScrollArea { border: none; }')
        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(8)

        for d in detections:
            row = self._build_row(d)
            body_layout.addWidget(row)
        body_layout.addStretch()
        scroll.setWidget(body)
        root.addWidget(scroll, 1)

        bb = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel,
            parent=self,
        )
        bb.button(QDialogButtonBox.StandardButton.Ok).setText('Continue')
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        root.addWidget(bb)

    def _build_row(self, d: DetectedDateColumn) -> QWidget:
        card = QFrame()
        card.setStyleSheet(
            f"QFrame {{ background-color: {theme.BG_CARD};"
            f" border: 1px solid {theme.BORDER_DEFAULT};"
            f" border-radius: 8px; padding: 10px 12px; }}"
        )
        lay = QVBoxLayout(card)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setSpacing(4)

        cb = QCheckBox(d.column_name)
        cb.setChecked(d.confident)
        cb.setStyleSheet(
            f"QCheckBox {{ color: {theme.TEXT_PRIMARY};"
            f" font: bold 11pt 'Segoe UI'; spacing: 8px; }}"
        )
        self._checkboxes[d.column_name] = cb
        lay.addWidget(cb)

        meta = QLabel(
            f'Parsed years: {d.year_min}–{d.year_max} '
            f'(from {d.sample_count} sampled value'
            f'{"s" if d.sample_count != 1 else ""})'
        )
        meta.setStyleSheet(
            f"color: {theme.TEXT_SECONDARY}; font: 10pt 'Segoe UI'; padding-left: 24px;"
        )
        lay.addWidget(meta)

        if d.suspicion_reason:
            warn = QLabel(f'⚠ {d.suspicion_reason}')
            warn.setWordWrap(True)
            warn.setStyleSheet(
                f"color: {theme.STATUS_WARNING}; font: 10pt 'Segoe UI'; "
                f"padding-left: 24px;"
            )
            lay.addWidget(warn)

        return card

    def picked(self) -> set[str]:
        """Return the set of column names whose checkbox is checked."""
        return {name for name, cb in self._checkboxes.items() if cb.isChecked()}


class _TaskWorker(QThread):
    """Generic background task worker with finished/error signals.

    F-011 fix: this worker is used for *read-only* analysis tasks
    (sheet enumeration, header reading, ``_read_and_validate``). It
    must NOT touch the global import slot — that slot is reserved for
    the actual write phase performed by ``_ImportWriteWorker``.
    Conflating the two caused two failures:

      * Picking a file in a second window failed with "Another import
        is already in progress" even though no write was happening.
      * The slot was held for the entire analyze duration, blocking
        unrelated UIs from previewing files.

    The single-write invariant is preserved by ``_ImportWriteWorker.run``
    which still acquires the slot.
    """
    finished = pyqtSignal(object)
    error = pyqtSignal(object)

    def __init__(self, task, parent=None):
        super().__init__(parent)
        self._task = task

    def run(self):
        # Lifecycle invariant (2026-04-19): exactly ONE of
        # ``finished`` or ``error`` is emitted per run — they are
        # mutually exclusive (``try`` success path vs ``except``
        # failure path). Consumers that connect both signals to the
        # same slot (e.g. ``worker.finished.connect(deleteLater)`` +
        # ``worker.error.connect(deleteLater)``) will observe the
        # slot invoked exactly once per run. This invariant is
        # load-bearing for Issue 015's ``deleteLater`` cleanup in
        # ``_run_in_thread`` — a future refactor that emits both
        # signals (progress-then-error, partial-success) would need
        # to revisit that connection or introduce a terminal-state
        # guard on the worker itself.
        try:
            result = self._task()
            self.finished.emit(result)
        except Exception as exc:
            # H-12: log before emitting — if the UI was closed and the
            # error signal has no live receiver, the exception would
            # otherwise vanish silently.
            logger.error('_TaskWorker failed: %s', exc, exc_info=True)
            try:
                self.error.emit(exc)
            except Exception:
                pass


class _ImportWriteWorker(QThread):
    """Import writer worker with progress reporting."""
    finished = pyqtSignal(object)
    error = pyqtSignal(object)
    progress = pyqtSignal(int, int)

    def __init__(self, report, on_duplicate, cancel_event,
                 deferred_date_cols=None, parent=None, *, scope: str | None = None):
        super().__init__(parent)
        self._report = report
        self._on_duplicate = on_duplicate
        self._cancel_event = cancel_event
        self._deferred_date_cols = deferred_date_cols or []
        self._scope = scope

    def run(self):
        from utils import app_state
        if not app_state.try_acquire_import_slot():
            try:
                self.error.emit(RuntimeError('Another import is already in progress.'))
            except Exception:
                pass
            return
        try:
            result = import_writer.write(
                self._report, self._on_duplicate,
                progress_callback=lambda p, t: self.progress.emit(p, t),
                cancel_event=self._cancel_event,
                deferred_date_cols=self._deferred_date_cols,
                scope=self._scope,
            )
            self.finished.emit(result)
        except Exception as exc:
            # H-12: log before emitting so the failure is never lost.
            logger.error('_ImportWriteWorker failed: %s', exc, exc_info=True)
            try:
                self.error.emit(exc)
            except Exception:
                pass
        finally:
            app_state.release_import_slot()


class ImportWindow(BaseWindow):
    """2-step Excel import: select file → analyze & import."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle('Import from Excel — Step 1 of 2: Select File')
        self.resize(780, 620)
        self.setMinimumSize(660, 490)

        self._file_path: str | None = None
        self._original_file_path: str | None = None  # Step 15 / F-8 (B): pre-stage source
        self._staged_file_path: str | None = None    # server-local staged path
        self._sheet_names: list[str] = []
        self._sheet_name: str | None = None
        self._headers: list[str] = []
        self._role_combos: dict[str, QComboBox] = {}
        self._report = None
        self._raw_rows: list[dict] = []
        self._on_duplicate: str = 'skip'
        self._result = None
        self._detected_date_cols: list[str] = []
        self._created_columns: list[str] = []
        self._import_completed: bool = False
        self._write_started: bool = False
        self._dup_skip_radio: QRadioButton | None = None
        self._dup_update_radio: QRadioButton | None = None
        self._step2_scroll: QScrollArea | None = None
        self._loading_lbl: QLabel | None = None
        self._progress_bar: QProgressBar | None = None
        self._progress_lbl: QLabel | None = None
        self._cancelled = threading.Event()
        self._active_worker: QThread | None = None
        self._watchdog_timer: QTimer | None = None
        # F-022 (2026-04-28) — Feature #1: per-row deletion in inspector.
        # ────────────────────────────────────────────────────────────
        # ``_deleted_row_indices`` holds ORIGINAL ``_raw_rows`` indices
        # the user has excluded from the import. The originals stay in
        # ``_raw_rows`` (so Restore All can re-include them) but are
        # never passed to validate() / apply_corrections() / writer.
        #
        # ``_index_map[filtered_position] = original_index`` is the
        # translation table the inspector callbacks rely on. Whenever
        # we re-validate, we build a filtered list of rows by
        # iterating ``_raw_rows`` and skipping anything in
        # ``_deleted_row_indices``. The same iteration produces a fresh
        # ``_index_map`` so position-N in the filtered list maps back
        # to the correct original row.
        #
        # Inspector callbacks always speak FILTERED indices (= the
        # ``row_index`` field on WarningItem and on invalid entries).
        # Translation happens in ``_on_corrections_applied`` and
        # ``_on_delete_rows_requested`` — the inspector itself never
        # touches ``_raw_rows`` and never sees original indices.
        self._deleted_row_indices: set[int] = set()
        self._index_map: list[int] = []
        # F-025 (2026-04-28) — Feature #3: "Continue without fixing".
        # When True, the F-020 gate in _show_step_2 lets Confirm Import
        # through even with unresolved fixable_items. _on_confirm_import
        # then converts each fixable into an explicit N/A correction
        # (empty string), which the validator turns into exp_date=NULL +
        # exp_date_is_na=1 (the legitimate "no deadline" state). The
        # writer's defence-in-depth raise stays intact — by the time
        # write() runs, fixable_items is empty.
        self._continue_without_fix: bool = False
        # v16: target workspace for this import. Resolved from a dialog
        # the user sees on Step 1; defaults to whatever tab they currently
        # have open if they cancel the picker.
        from utils import app_state as _app_state
        from modules.database import VALID_SCOPES
        _saved = _app_state.get_active_scope()
        self._target_scope: str = _saved if _saved in VALID_SCOPES else 'trademarks'
        self._build_ui()

    # ── Step indicator labels ─────────────────────────────────────────────
    _STEP_LABELS: list[str] = ['Select File', 'Import']

    def _build_ui(self) -> None:
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(
            theme.PAD_WINDOW, theme.PAD_WINDOW, theme.PAD_WINDOW, 14)

        # Step indicator bar
        self._step_frame = QWidget()
        step_frame_layout = QHBoxLayout(self._step_frame)
        step_frame_layout.setContentsMargins(0, 0, 0, 0)
        self._step_indicators: list[tuple[QLabel, QLabel]] = []  # (circle, label)

        for i, label_text in enumerate(self._STEP_LABELS):
            step_box = QWidget()
            step_box_layout = QVBoxLayout(step_box)
            step_box_layout.setContentsMargins(0, 0, 0, 0)
            step_box_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

            circle = QLabel(str(i + 1))
            circle.setFixedSize(28, 28)
            circle.setAlignment(Qt.AlignmentFlag.AlignCenter)
            circle.setStyleSheet(
                f"QLabel {{ background-color: {theme.BTN_SECONDARY};"
                f" color: {theme.TEXT_PRIMARY}; border-radius: 14px;"
                f" font: bold 12pt 'Segoe UI'; }}"
            )
            step_box_layout.addWidget(circle, alignment=Qt.AlignmentFlag.AlignCenter)

            lbl = QLabel(label_text)
            lbl.setStyleSheet(
                f"color: {theme.TEXT_SECONDARY}; font: 10pt 'Segoe UI';")
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            step_box_layout.addWidget(lbl)

            self._step_indicators.append((circle, lbl))
            step_frame_layout.addWidget(step_box, 1)

            if i < len(self._STEP_LABELS) - 1:
                connector = QFrame()
                connector.setFixedHeight(2)
                connector.setStyleSheet(
                    f'QFrame {{ background-color: {theme.BORDER_DEFAULT}; }}')
                step_frame_layout.addWidget(connector, 1)

        main_layout.addWidget(self._step_frame)

        # Content frame
        self._content_frame = QWidget()
        self._content_layout = QVBoxLayout(self._content_frame)
        self._content_layout.setContentsMargins(0, theme.PAD_ITEM, 0, 0)
        main_layout.addWidget(self._content_frame, 1)

        # Button frame
        self._btn_frame = QWidget()
        self._btn_layout = QHBoxLayout(self._btn_frame)
        self._btn_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.addWidget(self._btn_frame)

        self._show_step_1()

    def _update_step_indicator(self, active_step: int) -> None:
        for i, (circle, lbl) in enumerate(self._step_indicators):
            step_num = i + 1
            if step_num < active_step:
                circle.setStyleSheet(
                    f"QLabel {{ background-color: {theme.BTN_SUCCESS};"
                    f" color: {theme.TEXT_WHITE}; border-radius: 14px;"
                    f" font: bold 12pt 'Segoe UI'; }}")
                lbl.setStyleSheet(
                    f"color: {theme.TEXT_PRIMARY}; font: 10pt 'Segoe UI';")
            elif step_num == active_step:
                circle.setStyleSheet(
                    f"QLabel {{ background-color: {theme.BTN_PRIMARY};"
                    f" color: {theme.TEXT_WHITE}; border-radius: 14px;"
                    f" font: bold 12pt 'Segoe UI'; }}")
                lbl.setStyleSheet(
                    f"color: {theme.TEXT_ACCENT}; font: 10pt 'Segoe UI';")
            else:
                circle.setStyleSheet(
                    f"QLabel {{ background-color: {theme.BTN_SECONDARY};"
                    f" color: {theme.TEXT_PRIMARY}; border-radius: 14px;"
                    f" font: bold 12pt 'Segoe UI'; }}")
                lbl.setStyleSheet(
                    f"color: {theme.TEXT_SECONDARY}; font: 10pt 'Segoe UI';")

    def _clear_content(self) -> None:
        # UI-13 FIX (2026-04-17): null out references to widgets whose
        # C++ objects we are about to schedule for deletion. Without
        # this, ``self._progress_bar`` kept pointing at a zombie
        # wrapper — the truthy check ``if self._progress_bar:`` passed
        # but ``setValue`` raised RuntimeError on the dead C++ object.
        self._progress_bar = None
        self._progress_lbl = None
        while self._content_layout.count():
            item = self._content_layout.takeAt(0)
            w = item.widget()
            if w:
                w.setParent(None)
                w.deleteLater()

    def _update_buttons(self, *, back_text=None, back_cmd=None,
                        next_text=None, next_cmd=None, next_enabled=True,
                        cancel=False, close=False) -> None:
        while self._btn_layout.count():
            item = self._btn_layout.takeAt(0)
            w = item.widget()
            if w:
                w.setParent(None)
                w.deleteLater()

        if back_text and back_cmd:
            btn = QPushButton(back_text)
            btn.setStyleSheet(theme.secondary_btn_style())
            btn.setFixedWidth(theme.BTN_WIDTH_SM)
            btn.clicked.connect(back_cmd)
            self._btn_layout.addWidget(btn)

        if next_text:
            btn = QPushButton(next_text)
            btn.setStyleSheet(theme.primary_btn_style())
            btn.setFixedWidth(theme.BTN_WIDTH_LG)
            btn.setEnabled(next_enabled)
            if next_cmd:
                btn.clicked.connect(next_cmd)
            self._btn_layout.addWidget(btn)

        self._btn_layout.addStretch()

        if cancel:
            btn = QPushButton('Cancel')
            btn.setStyleSheet(theme.danger_btn_style())
            btn.setFixedWidth(theme.BTN_WIDTH_SM)
            btn.clicked.connect(self.close)
            self._btn_layout.addWidget(btn)

        if close:
            btn = QPushButton('Close')
            btn.setStyleSheet(theme.secondary_btn_style())
            btn.setFixedWidth(theme.BTN_WIDTH_SM)
            btn.clicked.connect(self.close)
            self._btn_layout.addWidget(btn)

    # ── Window lifecycle ───────────────────────────────────────────────────────

    def closeEvent(self, event) -> None:
        """Confirm before closing during an active import."""
        if self._write_started and not self._import_completed:
            reply = QMessageBox.question(
                self, 'Import in Progress',
                'An import is currently running. Cancel it?',
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            # R5-2: signal cancellation so the in-flight import_writer.write
            # rolls back. In client mode the api_client's poller forwards this
            # to POST /import/cancel/<sid>; the server then sets the session
            # cancel flag and the existing cancel_event polling inside
            # import_writer.write triggers a clean rollback. The 60-second
            # session sweeper is the safety net if the poller never runs.
            self._cancelled.set()
        # Step 15 / F-8: release the staged copy on the share before close.
        self._cleanup_staged_file()
        super().closeEvent(event)

    def _on_close(self) -> None:
        if not self._import_completed:
            self._cancelled.set()
        # G-10: defensive — always clear our canceller registration on close
        # so a stale callback can't reach a destroyed window during shutdown.
        try:
            from utils import app_state as _app_state
            _app_state.register_import_canceller(None)
        except Exception:
            pass
        self._stop_watchdog()

        # analysis/007 + hardening Phase 2: delegate worker drain to the
        # shared ``BaseWindow.wait_for_owned_workers`` mixin. It covers
        # BOTH the named latest-worker attribute AND the full list —
        # previously handled by a bespoke inline loop that waited only
        # on ``_active_worker`` and silently leaked older workers.
        # Batch 09 / Snake.md 5.7 still applies (no ``terminate()``); the
        # mixin honours that contract and leaks to the OS on timeout.
        self._cancelled.set()
        leaked = self.wait_for_owned_workers(
            '_active_worker',
            worker_list='_active_workers',
            timeout_ms=30000,
        )
        if leaked:
            logger.error(
                'Import window close: %d worker(s) did not stop within 30s — '
                'leaking thread(s) to avoid terminate() locking write_lock '
                'permanently. Process exit will reap them.',
                leaked,
            )
        self._active_worker = None

        self._cleanup_created_columns()
        super()._on_close()

    def _cleanup_created_columns(self) -> None:
        """Remove columns created during analysis if no rows were committed.

        F-010 fix: the previous guard skipped cleanup whenever
        ``_write_started`` OR ``_import_completed`` was True. The atomic
        write phase, however, can FAIL — at which point ``_show_result``
        sets ``_import_completed = True`` and zero rows have been
        written. With the old guard the columns leaked into ``column_meta``
        permanently, contradicting the failure dialog's promise that
        the database was not modified. We now skip cleanup ONLY when
        the import actually committed rows.

        Essential columns are skipped (they cannot be deleted).
        """
        if not self._created_columns:
            return
        wrote_rows = (
            self._import_completed
            and self._result is not None
            and (
                getattr(self._result, 'inserted', 0)
                + getattr(self._result, 'updated', 0)
            ) > 0
        )
        if wrote_rows:
            return
        for col_name in self._created_columns:
            try:
                # F-009: delete from the TARGET scope so cleanup mirrors
                # the scoped creation in _read_and_validate. Deleting
                # from the active scope (the historical default) would
                # leave a phantom column in the target workspace.
                column_meta_db.delete_column(col_name, scope=self._target_scope)
                logger.info('Cleanup: removed unused column %s', col_name)
            except ValueError:
                # Essential column or not found — skip silently
                pass
            except Exception as exc:
                logger.warning('Cleanup: failed to delete column %s: %s', col_name, exc)
        self._created_columns = []

    # ── Threading helpers ──────────────────────────────────────────────────────

    def _run_in_thread(self, task, on_success, on_error=None) -> None:
        """Run task in a QThread; deliver result via signals.

        Batch 09 / Snake.md 5.11: prior callers replaced
        ``self._active_worker`` without waiting for the previous worker
        to finish, which leaked the earlier ``_TaskWorker``. On rapid
        user actions (pick file → pick sheet → back, in quick
        succession) the older worker could deliver its result AFTER
        the UI had moved on, rendering stale data. We now track every
        live worker in ``_active_workers`` and prune on completion; the
        terminate-less ``_on_close`` pathway waits for all of them.

        Issue 015 FIX (2026-04-18): tracking-the-worker is not the
        same as ignoring-its-result. The previous gate — ``if not
        self._cancelled.is_set(): on_success(result)`` — fires the
        stale worker's ``on_success`` against the UI that has already
        moved on, because ``_cancelled`` is only set on an explicit
        user cancel, not on supersession by a newer ``_run_in_thread``
        call. We now stamp every worker with a monotonic generation
        number and bump the generation on each new launch; finished/
        errored callbacks drop their result when they are no longer
        the latest. ``_stop_watchdog`` also runs only for the latest
        worker — otherwise a stale finish would reset the watchdog
        that guards the *live* worker and silently lift its timeout.
        """
        # Monotonic generation per window. A new call to
        # _run_in_thread supersedes every still-running worker;
        # superseded workers complete on their own but their
        # on_success / on_error is dropped.
        self._worker_generation = getattr(self, '_worker_generation', 0) + 1
        my_generation = self._worker_generation
        worker = _TaskWorker(task, parent=self)
        worker._generation = my_generation  # opaque tag; only we read it
        if not hasattr(self, '_active_workers'):
            self._active_workers: list = []
        self._active_workers.append(worker)

        def _drop_from_active() -> None:
            try:
                self._active_workers.remove(worker)
            except (ValueError, AttributeError):
                pass

        def _is_latest() -> bool:
            return getattr(self, '_worker_generation', 0) == my_generation

        def _on_finished(result):
            _drop_from_active()
            if not _is_latest():
                # Stale worker: do not stop the live watchdog and do
                # not fire on_success — it would overwrite UI state
                # the user has already moved past.
                return
            self._stop_watchdog()
            if not self._cancelled.is_set():
                on_success(result)

        def _on_error(exc):
            _drop_from_active()
            if not _is_latest():
                return
            self._stop_watchdog()
            if on_error and not self._cancelled.is_set():
                on_error(exc)

        worker.finished.connect(_on_finished)
        worker.error.connect(_on_error)
        # Issue 015 follow-up (2026-04-19): schedule the QObject for
        # deletion after BOTH signals so the import window does not
        # accumulate dead _TaskWorker children over its lifetime.
        # Without this, ``parent=self`` at line 529 keeps every
        # finished worker parented to the window — a long-lived
        # session with many "pick file → pick sheet → back" cycles
        # grows ``QObject.children(self)`` without bound, and the
        # closures above (``_on_finished``, ``_on_error``) stay
        # reachable via the still-connected signal objects until the
        # window itself closes. ``deleteLater`` posts a
        # ``DeferredDelete`` event that Qt processes on the next event
        # loop tick AFTER all already-queued slots for the signal have
        # run — so it is safe to connect alongside the other slots;
        # the stale-generation check inside ``_on_finished`` /
        # ``_on_error`` has already decided whether to fire the
        # callback by the time the delete event is processed.
        #
        # ``_TaskWorker.run`` (lines 149-161) emits EXACTLY ONE of the
        # two signals per run (``finished`` on the try path, ``error``
        # on the except path — they are mutually exclusive branches).
        # So ``deleteLater`` is invoked exactly once; Qt would also
        # handle a double invocation idempotently, but the current
        # worker implementation makes the double-emit case impossible.
        #
        # ⚠️ DO NOT move either connect() inside ``_is_latest()`` or
        # inside ``_on_finished`` / ``_on_error``. Cleanup is
        # UNCONDITIONAL and independent of the generation gate —
        # ``_is_latest()`` decides whether to fire the business
        # callback; lifecycle management is orthogonal. Folding the
        # two together would leak every stale worker as a
        # permanently-parented QObject child.
        worker.finished.connect(worker.deleteLater)
        worker.error.connect(worker.deleteLater)
        self._active_worker = worker  # keep for back-compat (5.7 close path)
        self._start_watchdog(on_error)
        worker.start()

    def _start_watchdog(self, on_error=None) -> None:
        """Start a QTimer watchdog that fires if the worker exceeds timeout.

        F-009 fix: the watchdog now triggers a *cooperative cancel*
        instead of releasing the global import slot underneath the
        running worker. The previous behaviour created two distinct
        failure modes:

          1. Concurrent imports — the slot was free while the original
             worker was still inside ``BEGIN IMMEDIATE``, so a second
             worker could acquire the slot and race the first.
          2. Phantom success — the worker could eventually commit
             successfully after the UI had already shown a timeout
             failure ("Your database was NOT modified" — false).

        The fix sets ``self._cancelled`` (which ``import_writer.write``
        already honours between batches and inside the atomic txn) and
        leaves slot release to the worker's own ``finally`` block.
        Genuinely wedged workers are then escalated by the H-10 ladder
        in ``_on_close``.
        """
        self._stop_watchdog()
        self._watchdog_timer = QTimer(self)
        self._watchdog_timer.setSingleShot(True)

        def _on_timeout():
            if self._cancelled.is_set():
                return
            logger.error(
                'Import worker thread exceeded %d-second timeout — '
                'signalling cooperative cancel',
                _WORKER_TIMEOUT_SECONDS,
            )
            # Cooperative cancel: the worker checks this between batches
            # and inside import_writer.write. The worker's own finally
            # block releases the import slot once it actually exits.
            self._cancelled.set()
            if on_error:
                on_error(TimeoutError(
                    f'The import did not finish within {_WORKER_TIMEOUT_SECONDS // 60} minutes. '
                    f'Cancellation has been requested — please wait while it rolls back.'
                ))

        self._watchdog_timer.timeout.connect(_on_timeout)
        self._watchdog_timer.start(_WORKER_TIMEOUT_SECONDS * 1000)

    def _stop_watchdog(self) -> None:
        if self._watchdog_timer is not None:
            self._watchdog_timer.stop()
            self._watchdog_timer = None

    def _set_loading(self, loading: bool, message: str = '') -> None:
        for i in range(self._btn_layout.count()):
            item = self._btn_layout.itemAt(i)
            w = item.widget() if item else None
            if isinstance(w, QPushButton):
                w.setEnabled(not loading)

        if loading:
            if self._loading_lbl is None:
                self._loading_lbl = QLabel(message)
                self._loading_lbl.setStyleSheet(
                    f"color: {theme.TEXT_MUTED}; font: 11pt 'Segoe UI';")
                self._btn_layout.insertWidget(0, self._loading_lbl)
            else:
                self._loading_lbl.setText(message)
        else:
            if self._loading_lbl is not None:
                self._loading_lbl.setParent(None)
                self._loading_lbl.deleteLater()
                self._loading_lbl = None

    # ═══ Step 1: File Selection (direct — no mapping) ═══

    def _show_step_1(self) -> None:
        self.setWindowTitle('Import from Excel — Step 1 of 2: Select File')
        self._update_step_indicator(1)
        self._clear_content()

        # File selection card
        file_card = QFrame()
        file_card.setStyleSheet(theme.card_style())
        file_card_layout = QVBoxLayout(file_card)
        file_card_layout.setContentsMargins(
            theme.PAD_CARD_X, theme.PAD_CARD_Y, theme.PAD_CARD_X, theme.PAD_CARD_Y)

        title_lbl = QLabel('Select File')
        title_lbl.setStyleSheet(theme.section_title_style())
        file_card_layout.addWidget(title_lbl)

        hint_lbl = QLabel(
            'Choose an Excel file to import. All columns will be imported directly as-is.')
        hint_lbl.setWordWrap(True)
        hint_lbl.setStyleSheet(
            f"color: {theme.TEXT_MUTED}; font: 10pt 'Segoe UI';")
        file_card_layout.addWidget(hint_lbl)

        file_row = QWidget()
        file_row_layout = QHBoxLayout(file_row)
        file_row_layout.setContentsMargins(0, 10, 0, 0)

        self._file_label = QLabel(self._original_file_path or self._file_path or 'No file selected yet')
        self._file_label.setWordWrap(True)
        self._file_label.setStyleSheet(
            f"color: {theme.TEXT_SECONDARY}; font: 12pt 'Segoe UI';")
        file_row_layout.addWidget(self._file_label, 1)

        choose_btn = QPushButton('Choose File...')
        choose_btn.setStyleSheet(theme.primary_btn_style())
        choose_btn.setFixedWidth(130)
        choose_btn.setToolTip('Select an Excel file to import')
        choose_btn.setAccessibleName('Choose Excel file')
        choose_btn.clicked.connect(self._on_choose_file)
        file_row_layout.addWidget(choose_btn)

        file_card_layout.addWidget(file_row)

        # Show selected sheet name (if any)
        if self._file_path and self._sheet_name and len(self._sheet_names) > 1:
            sheet_lbl = QLabel(f'Selected sheet: {self._sheet_name}')
            sheet_lbl.setStyleSheet(
                f"color: {theme.TEXT_ACCENT}; font: bold 11pt 'Segoe UI'; padding-top: 6px;")
            file_card_layout.addWidget(sheet_lbl)

        # Show detected columns if file already selected and a sheet is chosen
        if self._file_path and self._headers:
            self._add_columns_preview(file_card_layout)

        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setStyleSheet(
            f'QScrollArea {{ background-color: {theme.BG_PRIMARY}; border: none; }}')
        scroll_content = QWidget()
        scroll_layout = QVBoxLayout(scroll_content)
        scroll_layout.setContentsMargins(0, 0, 0, 0)
        scroll_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        scroll_area.setWidget(scroll_content)
        self._content_layout.addWidget(scroll_area, 1)

        scroll_layout.addWidget(file_card)

        # Multi-sheet picker — shown when no sheet selected yet
        if self._file_path and len(self._sheet_names) > 1 and not self._headers:
            self._add_sheet_picker_card(scroll_layout)

        if self._file_path and self._headers:
            self._add_roles_card(scroll_layout)

        # Buttons depend on state:
        #   - No file / picking sheet → only Cancel
        #   - Sheet chosen (headers loaded) → Import button + Cancel
        #     (and Back to sheets if multi-sheet)
        if self._file_path and self._headers:
            back_text = None
            back_cmd = None
            if len(self._sheet_names) > 1:
                back_text = '\u2190 Sheets'
                back_cmd = self._on_back_to_sheets
            self._update_buttons(
                back_text=back_text, back_cmd=back_cmd,
                next_text='Import \u2192', next_cmd=self._on_next_to_step_2,
                cancel=True)
        else:
            self._update_buttons(cancel=True)

    def _add_sheet_picker_card(self, parent_layout: QVBoxLayout) -> None:
        """Show a card with one button per sheet — user picks which to import."""
        from PyQt6.QtWidgets import QGridLayout

        card = QFrame()
        card.setStyleSheet(theme.card_style())
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(
            theme.PAD_CARD_X, theme.PAD_CARD_Y, theme.PAD_CARD_X, theme.PAD_CARD_Y)

        title = QLabel(f'Select a Sheet ({len(self._sheet_names)} found)')
        title.setStyleSheet(theme.section_title_style())
        card_layout.addWidget(title)

        hint = QLabel(
            'This workbook contains multiple sheets. Each sheet is treated '
            'as a separate import. Click a sheet to configure its columns.')
        hint.setWordWrap(True)
        hint.setStyleSheet(
            f"color: {theme.TEXT_MUTED}; font: 10pt 'Segoe UI';")
        card_layout.addWidget(hint)

        grid_widget = QWidget()
        grid = QGridLayout(grid_widget)
        grid.setContentsMargins(0, 10, 0, 0)
        grid.setSpacing(10)

        cols = 3
        for i, sheet in enumerate(self._sheet_names):
            btn = QPushButton(sheet)
            btn.setMinimumHeight(54)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setStyleSheet(
                f"QPushButton {{"
                f" background-color: {theme.BTN_PRIMARY};"
                f" color: {theme.TEXT_WHITE};"
                f" border: none; border-radius: 10px;"
                f" font: bold 11pt 'Segoe UI';"
                f" padding: 8px 14px; }}"
                f"QPushButton:hover {{ background-color: {theme.BTN_PRIMARY_HOVER}; }}"
            )
            btn.setToolTip(f'Configure import for sheet "{sheet}"')
            btn.clicked.connect(lambda _checked=False, s=sheet: self._select_sheet(s))
            grid.addWidget(btn, i // cols, i % cols)

        card_layout.addWidget(grid_widget)
        parent_layout.addWidget(card)

    def _on_back_to_sheets(self) -> None:
        """Return to the sheet picker without losing the file selection."""
        self._sheet_name = None
        self._headers = []
        # Drop any columns created for the previous sheet attempt
        self._cleanup_created_columns()
        self._show_step_1()

    def _add_columns_preview(self, parent_layout: QVBoxLayout) -> None:
        """Show a preview of detected Excel columns."""
        sep = QFrame()
        sep.setFixedHeight(1)
        sep.setStyleSheet(f'QFrame {{ background-color: {theme.BORDER_DEFAULT}; }}')
        parent_layout.addWidget(sep)

        cols_title = QLabel(f'Detected Columns ({len(self._headers)}):')
        cols_title.setStyleSheet(
            f"color: {theme.TEXT_ACCENT}; font: bold 11pt 'Segoe UI';")
        parent_layout.addWidget(cols_title)

        cols_text = ', '.join(self._headers)
        cols_lbl = QLabel(cols_text)
        cols_lbl.setWordWrap(True)
        cols_lbl.setStyleSheet(
            f"color: {theme.TEXT_SECONDARY}; font: 11pt 'Segoe UI';")
        parent_layout.addWidget(cols_lbl)

    def _auto_detect_roles(self) -> dict[str, str]:
        """Try to auto-detect which Excel headers match essential roles.

        Matching is strict to avoid false positives like "Counter Party" being
        mistaken for "Country":
          1. Sanitized-name equality with existing essential column names.
          2. Sanitized-name equality with any keyword for the role.
          3. Word-boundary match: the keyword must appear as a whole token
             in the header (tokens split on non-alphanumeric chars), never
             as an arbitrary substring.
        """
        import re as _re

        detected: dict[str, str] = {}
        used_headers: set[str] = set()

        def _tokens(text: str) -> set[str]:
            return {t for t in _re.split(r'[^a-z0-9]+', text.lower()) if t}

        # 1. Exact sanitized match against existing essential column names
        try:
            mapping = column_meta_db.get_essential_mapping()
            for role_key, _, _ in _ESSENTIAL_ROLES_UI:
                col_name = mapping.get(role_key)
                if not col_name:
                    continue
                for header in self._headers:
                    if header in used_headers:
                        continue
                    if sanitize_column_name(header) == col_name:
                        detected[role_key] = header
                        used_headers.add(header)
                        break
        except Exception as exc:
            logger.debug('auto-detect: sanitized-match pass failed: %s', exc)

        # 2. Exact sanitized match against role keywords
        for role_key, _, _ in _ESSENTIAL_ROLES_UI:
            if role_key in detected:
                continue
            keywords = _ROLE_KEYWORDS.get(role_key, [])
            for header in self._headers:
                if header in used_headers:
                    continue
                sanitized = sanitize_column_name(header)
                if sanitized in keywords:
                    detected[role_key] = header
                    used_headers.add(header)
                    break

        # 3. Whole-token match (keyword appears as a full token in the header)
        for role_key, _, _ in _ESSENTIAL_ROLES_UI:
            if role_key in detected:
                continue
            keywords = _ROLE_KEYWORDS.get(role_key, [])
            for header in self._headers:
                if header in used_headers:
                    continue
                header_tokens = _tokens(header)
                if any(kw in header_tokens for kw in keywords):
                    detected[role_key] = header
                    used_headers.add(header)
                    break

        return detected

    def _add_roles_card(self, parent_layout: QVBoxLayout) -> None:
        """Show essential role assignment dropdowns."""
        roles_card = QFrame()
        roles_card.setStyleSheet(theme.card_style())
        roles_layout = QVBoxLayout(roles_card)
        roles_layout.setContentsMargins(
            theme.PAD_CARD_X, theme.PAD_CARD_Y, theme.PAD_CARD_X, theme.PAD_CARD_Y)

        title = QLabel('Assign Essential Columns')
        title.setStyleSheet(theme.section_title_style())
        roles_layout.addWidget(title)

        hint = QLabel(
            'Select which columns from your file correspond to these system fields.\n'
            'All columns will be imported — these assignments help the system\n'
            'identify key fields for notifications and duplicate detection.')
        hint.setWordWrap(True)
        hint.setStyleSheet(
            f"color: {theme.TEXT_MUTED}; font: 10pt 'Segoe UI';")
        roles_layout.addWidget(hint)

        self._role_combos = {}
        auto_detected = self._auto_detect_roles()

        for role_key, display_label, required in _ESSENTIAL_ROLES_UI:
            row_widget = QWidget()
            row_layout = QHBoxLayout(row_widget)
            row_layout.setContentsMargins(0, 4, 0, 4)

            label_text = f'{display_label} *' if required else display_label
            lbl = QLabel(label_text)
            lbl.setFixedWidth(200)
            lbl.setStyleSheet(
                f"color: {theme.TEXT_PRIMARY}; font: 11pt 'Segoe UI';")
            row_layout.addWidget(lbl)

            combo = QComboBox()
            combo.addItem('-- Not assigned --', None)
            for header in self._headers:
                combo.addItem(header, header)
            combo.setMinimumWidth(250)

            # Auto-detect pre-selection
            if role_key in auto_detected:
                header = auto_detected[role_key]
                idx = self._headers.index(header) + 1  # +1 for "Not assigned"
                combo.setCurrentIndex(idx)

            self._role_combos[role_key] = combo
            row_layout.addWidget(combo, 1)
            roles_layout.addWidget(row_widget)

        parent_layout.addWidget(roles_card)

    def _ask_target_scope(self) -> bool:
        """Show a small dialog asking which workspace to import into.

        Returns True if the user picked a scope, False if they cancelled.
        Stores the choice on self._target_scope so the writer can stamp
        every inserted row with it.
        """
        from PyQt6.QtWidgets import (
            QDialog as _QDialog, QVBoxLayout as _QV, QLabel as _QL,
            QRadioButton as _QR, QDialogButtonBox as _QBB,
        )
        from modules.database import SCOPE_TRADEMARKS, SCOPE_LAW

        dlg = _QDialog(self)
        dlg.setWindowTitle('Import target')
        dlg.setMinimumWidth(360)
        v = _QV(dlg)
        v.addWidget(_QL('Which workspace should this file be imported into?'))
        rb_tm = _QR('Trademarks')
        # 2026-04-20: display-label rename Law → Legal TM.
        # 2026-04-28: further renamed to "Legal Cases" per user
        # request. The internal SCOPE_LAW scope id is unchanged so
        # DB / config / scheduler keep working — only the user-
        # visible label moves.
        rb_law = _QR('Legal Cases')
        if self._target_scope == SCOPE_LAW:
            rb_law.setChecked(True)
        else:
            rb_tm.setChecked(True)
        v.addWidget(rb_tm)
        v.addWidget(rb_law)
        bb = _QBB(_QBB.StandardButton.Ok | _QBB.StandardButton.Cancel, parent=dlg)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        v.addWidget(bb)
        if dlg.exec() != _QDialog.DialogCode.Accepted:
            return False
        self._target_scope = SCOPE_LAW if rb_law.isChecked() else SCOPE_TRADEMARKS
        logger.info('import: target scope = %s', self._target_scope)
        return True

    def _on_choose_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, 'Choose Excel File', '',
            'Excel Files (*.xlsx *.xls);;All Files (*.*)')
        if not path:
            return
        # v16: ask the user which workspace this file targets BEFORE
        # we read it. Cancelling the picker cancels the whole import.
        if not self._ask_target_scope():
            return
        size_mb = os.path.getsize(path) / (1024 * 1024)
        max_mb = settings_db.get_int(SystemKeys.MAX_EXCEL_MB) or _DEFAULT_MAX_EXCEL_MB
        if size_mb > max_mb:
            QMessageBox.critical(
                self, 'File Too Large',
                f'The selected file is {size_mb:.1f} MB.\n'
                f'Maximum supported size is {max_mb} MB.\n'
                f'You can change this limit in Settings \u2192 System.',
            )
            return

        # Step 15 / F-8 strategy B: stage the file ONCE for the entire wizard
        # so all 3 excel_importer calls (get_sheet_names → get_headers →
        # read_file) reference the same server-local copy. In server/standalone
        # mode this is a no-op pass-through.
        self._cleanup_staged_file()
        self._original_file_path = path

        # UPLD-01 FIX (2026-04-22): stage on a worker thread instead of
        # blocking the GUI.
        # Pre-fix the call ran synchronously on the Qt main thread, so the
        # whole wizard (and any other Qt window the app owned) froze for up
        # to the stage-atomic-promote timeout (was 10 s, now configurable).
        # On a slow / VPN / AV-scanned LAN that meant "Not Responding" in
        # the title bar and the user rage-closing what looked like a dead
        # app — the exact user-visible incident UPLD-01 documents.
        # Handing the upload to the existing ``_run_in_thread`` helper
        # keeps the UI responsive while the SMB operation runs; the
        # success / error callbacks fire back on the main thread so the
        # existing "reading workbook..." → sheet-loaded flow continues
        # unchanged from that point.
        self._begin_staging(path)

    def _begin_staging(self, path: str) -> None:
        """Kick off ``upload_staging.stage_for_upload`` on a worker thread.

        Split out of ``_on_choose_file`` so the Retry button on the
        failure dialog can re-enter this path without re-running the
        file picker / size check / scope picker above it.
        """
        self._set_loading(True, 'Uploading file to shared folder...')
        from utils import upload_staging

        def _stage() -> str:
            return upload_staging.stage_for_upload(path)

        self._run_in_thread(
            task=_stage,
            on_success=lambda staged, p=path: self._on_staged(p, staged),
            on_error=lambda exc, p=path: self._on_stage_error(p, exc),
        )

    def _on_staged(self, original_path: str, staged: str) -> None:
        """Worker callback: the file is now on the server's staging share.

        ``original_path`` is the client-local path the user picked; we
        log the pair so a support ticket can correlate a stage success
        to the UPLD-01 observability line emitted by upload_staging.
        """
        logger.info('import: staged %r → %r', original_path, staged)
        self._staged_file_path = staged
        self._set_loading(True, 'Reading workbook...')
        self._run_in_thread(
            task=lambda p=staged: excel_importer.get_sheet_names(p),
            on_success=lambda sheets, p=staged: self._on_sheets_loaded(p, sheets),
            on_error=self._on_file_error,
        )

    def _on_stage_error(self, path: str, exc: Exception) -> None:
        """Worker callback: staging failed — show the error and stop.

        UPLD-02 revert (2026-04-22, follow-up to reviewer feedback):
        the Retry button introduced in the first UPLD-01 attempt made
        the ghost-directory problem documented by UPLD-02 worse: each
        click hit the same race window in ``upload_staging`` and could
        leak another ``<uuid>/`` ghost on the share. The race itself
        is now closed in ``upload_staging.stage_for_upload`` (grace
        wait + authoritative disk-state check + pending-orphan drain),
        but re-enabling the Retry button without first validating that
        the fix handles repeated clicks under real SMB load would put
        us right back in the position the reviewer flagged.

        Reverting to the single-OK dialog keeps staging correctness
        invariant: one timeout = one ghost, drained on the next genuine
        stage attempt or by the server-side 1 h sweeper. The
        wizard-restart cost is a small UX price for a CORRECT staging
        system; the Retry button can come back in a future iteration
        once the race fix has been proven under repeated clicks in
        integration tests.
        """
        self._set_loading(False)
        from utils import upload_staging

        actionable = isinstance(
            exc,
            (
                upload_staging.UNCAuthenticationError,
                upload_staging.UNCOperationTimeout,
                FileNotFoundError,
            ),
        )
        log_fn = logger.warning if actionable else logger.error
        log_fn('import: failed to stage %s: %s', path, exc)
        dialog_fn = QMessageBox.warning if actionable else QMessageBox.critical
        dialog_fn(
            self, 'Upload Failed',
            f'Could not copy the file to the shared staging folder.\n\n'
            f'Error: {exc}',
        )

    def _cleanup_staged_file(self) -> None:
        """Remove the staged copy from the shared share. Idempotent.

        F-013 (2026-04-24): dispatch the cleanup through the async
        helper so the Qt main thread never waits on a degraded SMB
        share. Pre-fix this path called the synchronous
        ``cleanup_staged``, which on an unreachable share could block
        the GUI for tens of seconds (Windows' SMB redirector doesn't
        surface the error until its own long OS-level timeout). The
        server-side ``cleanup_orphans`` sweep (1 h TTL) is the
        backstop if the async cleanup itself fails.
        """
        if not self._staged_file_path:
            return
        try:
            from utils import upload_staging
            upload_staging.cleanup_staged_async(self._staged_file_path)
        except Exception as exc:
            logger.warning('import: cleanup_staged_async dispatch failed: %s', exc)
        finally:
            self._staged_file_path = None

    def _on_sheets_loaded(self, path: str, sheets: list[str]) -> None:
        self._set_loading(False)
        if not sheets:
            QMessageBox.warning(self, 'Empty File', 'No sheets found.')
            return
        self._file_path = path
        self._sheet_names = sheets
        self._sheet_name = None
        self._headers = []
        if len(sheets) == 1:
            # Single sheet — load directly
            self._select_sheet(sheets[0])
        else:
            # Multi-sheet — show picker
            self._show_step_1()

    def _select_sheet(self, sheet: str) -> None:
        if not self._file_path:
            return
        self._sheet_name = sheet
        self._set_loading(True, f'Reading sheet "{sheet}"...')
        self._run_in_thread(
            task=lambda p=self._file_path, s=sheet: excel_importer.get_headers(p, sheet_name=s),
            on_success=lambda headers, p=self._file_path: self._on_headers_loaded(p, headers),
            on_error=self._on_file_error,
        )

    def _on_headers_loaded(self, path: str, headers: list[str]) -> None:
        self._set_loading(False)
        if not headers:
            QMessageBox.warning(
                self, 'Empty File',
                'No columns found in the selected file.')
            return
        self._file_path = path
        self._headers = headers
        # Refresh step 1 to show the columns preview
        self._show_step_1()

    def _on_file_error(self, exc: Exception) -> None:
        self._set_loading(False)
        logger.error('File read error: %s', exc)
        QMessageBox.critical(
            self, 'File Read Error',
            'Could not read the selected file.\n\n'
            'Possible causes:\n'
            '  - The file is open in another program\n'
            '  - The file format is unsupported or corrupted\n'
            '  - You do not have read permission\n\n'
            f'Details: {exc}')

    def _on_next_to_step_2(self) -> None:
        if not self._file_path:
            QMessageBox.critical(
                self, 'Error', 'Please select an Excel file first.')
            return

        # Get role assignments from dropdowns
        role_assignments: dict[str, str] = {}
        for role_key, combo in self._role_combos.items():
            header = combo.currentData()
            if header is not None:
                role_assignments[role_key] = header

        # Validate: trademark_name is required
        if 'trademark_name' not in role_assignments:
            QMessageBox.warning(
                self, 'Required Field',
                'Please assign the "Trademark Name" column.\n'
                'This field is required for import.')
            return

        # Validate: no duplicate header assignments across roles
        seen_headers: dict[str, str] = {}  # header → first role that used it
        for role_key, header in role_assignments.items():
            display_label = next(
                (lbl for rk, lbl, _ in _ESSENTIAL_ROLES_UI if rk == role_key), role_key)
            if header in seen_headers:
                first_label = seen_headers[header]
                QMessageBox.warning(
                    self, 'Duplicate Assignment',
                    f'The column "{header}" is assigned to both '
                    f'"{first_label}" and "{display_label}".\n'
                    f'Each column can only be assigned to one role.')
                return
            seen_headers[header] = display_label

        file_path = self._file_path
        headers = list(self._headers)

        self._set_loading(True, 'Reading and analyzing file...')

        # F-009: capture the target scope ONCE so the inner closure
        # threads it through every column_meta_db call. The previous
        # version dropped scope entirely and silently mutated the
        # ACTIVE workspace's column_meta even when the user picked a
        # different target — permanently polluting the wrong workspace.
        _target_scope_local = self._target_scope

        def _read_and_validate():
            # Get existing essential role → DB column mapping for the
            # TARGET workspace (not the active one).
            try:
                existing_roles = column_meta_db.get_essential_mapping(_target_scope_local)
            except Exception:
                existing_roles = {}

            # Reverse lookup: which header is assigned to which role
            header_to_role: dict[str, str] = {}
            for role, hdr in role_assignments.items():
                header_to_role[hdr] = role

            # Track which columns exist BEFORE we create new ones
            # (for cleanup if user cancels before importing).
            # F-009: also scoped to the TARGET workspace.
            existing_cols_before = set(column_meta_db.get_user_columns(_target_scope_local))

            # Names of all essential-role columns — any regular header whose
            # sanitized name collides with one of these (without being
            # explicitly assigned to that role) must be diverted to a suffixed
            # name to avoid silently overwriting the essential column.
            essential_col_names: set[str] = set(existing_roles.values())

            # Build column mapping: Excel header → DB column name
            # Status role is special: maps to internal '_raw_status' field
            # (not a DB column — resolved to status_id by validator)
            col_mapping: dict[str, str] = {}
            used_db_cols: set[str] = set()
            skipped_columns: list[str] = []

            # Ensure status_notes column exists when status role is assigned
            # (status notes from _split_status are saved in this column).
            # F-009: registered in the TARGET scope only.
            if 'status' in role_assignments:
                _status_notes_ok = column_meta_db.ensure_column_exists(
                    'status_notes', 'Status Notes', scope=_target_scope_local)
                if not _status_notes_ok:
                    raise ValueError(
                        'Failed to create the "status_notes" column in the database. '
                        'Status notes from the Excel file cannot be saved. '
                        'Please check database permissions or try again.'
                    )
            for header in headers:
                role = header_to_role.get(header)

                # Status role → internal field, not a DB column
                if role == 'status':
                    col_mapping[header] = '_raw_status'
                    continue

                if role and role in existing_roles:
                    # This header is assigned to a role that already has a DB column
                    # → map directly to the existing column (e.g. "Trademark" → mark_text)
                    db_col = existing_roles[role]
                    col_mapping[header] = db_col
                    used_db_cols.add(db_col)
                else:
                    # Regular column — create if it doesn't exist
                    sanitized = sanitize_column_name(header)

                    # Guard: never let an unassigned header overwrite an
                    # essential column just because their sanitized names
                    # collide (e.g. "Country" sanitized == 'country' which
                    # is the essential country column). Divert to a suffix.
                    if sanitized in essential_col_names:
                        base = sanitized
                        suffix = 2
                        while (
                            f'{base}_{suffix}' in essential_col_names
                            or f'{base}_{suffix}' in used_db_cols
                        ):
                            suffix += 1
                        sanitized = f'{base}_{suffix}'
                        logger.info(
                            'Diverted header %r away from essential column %r -> %r',
                            header, base, sanitized,
                        )

                    # Deduplicate: avoid two headers mapping to same DB column
                    if sanitized in used_db_cols:
                        base = sanitized
                        suffix = 2
                        while f'{base}_{suffix}' in used_db_cols:
                            suffix += 1
                        sanitized = f'{base}_{suffix}'

                    # F-009: register in the TARGET scope so a cross-
                    # workspace import does not silently pollute the
                    # active workspace's column_meta.
                    if not column_meta_db.ensure_column_exists(
                        sanitized, header, scope=_target_scope_local,
                    ):
                        logger.warning(
                            'Skipping column %r — failed to create in DB', header)
                        skipped_columns.append(header)
                        continue

                    col_mapping[header] = sanitized
                    used_db_cols.add(sanitized)

                    # If assigned to a role that has no existing column, set it
                    # in the TARGET workspace only — F-009.
                    if role:
                        column_meta_db.set_essential_role(
                            sanitized, role, scope=_target_scope_local,
                        )

            column_meta_db.refresh_cache(_target_scope_local)

            # Read file — mapping converts Excel headers to DB column names.
            # F-37 fix (2026-04-19): collect any formula cells that
            # excel_importer scrubs so we can surface a non-blocking warning
            # via report.warnings — without this list, formula drops were
            # only visible in the log, where users never see them.
            formula_drops: list[dict] = []
            rows = excel_importer.read_file(
                file_path, col_mapping, sheet_name=self._sheet_name or 0,
                formula_cells_out=formula_drops,
            )

            # Auto-detect date columns from data (deferred — DB not modified yet).
            # F-039 (2026-04-28): the detector now returns DetectedDateColumn
            # objects with confidence metadata. We validate with ONLY the
            # confident matches first; any suspicious candidates are surfaced
            # to the user via _DateConfirmDialog in _on_done. If the user
            # opts any in, _on_done runs a second validate() with the
            # expanded set — avoiding a re-validate in the common case
            # where the confident set matches the user's intent.
            detections = _detect_date_columns(
                rows, col_mapping, set(existing_roles.values()))
            confident_cols = [d.column_name for d in detections if d.confident]

            # Validate (pass confident date cols so validator processes them).
            # v16: scope-aware so duplicates are checked only against rows
            # already in the target workspace.
            extra_dates = frozenset(confident_cols) if confident_cols else None
            report = import_validator.validate(
                rows,
                extra_date_fields=extra_dates,
                scope=self._target_scope,
            )

            # Surface skipped columns as a warning visible to the user
            if skipped_columns:
                names = ', '.join(skipped_columns)
                report.warnings.insert(0, (
                    f'{len(skipped_columns)} column(s) could not be imported '
                    f'(reserved name conflict): {names}'
                ))

            # F-37 fix (2026-04-19): surface formula scrubs to the user.
            # Pre-fix: formula cells were silently replaced with None and
            # rows that became all-None were silently dropped — the user
            # saw "imported X rows" with no clue that some cells (or whole
            # rows) were lost because of unevaluated formulas. The log
            # warnings inside _clean_value were invisible to non-technical
            # users in production.
            if formula_drops:
                # Build a sample of up to 3 (row, column) pairs so the
                # warning gives actionable context without bloating the UI.
                sample_count = min(3, len(formula_drops))
                samples = ', '.join(
                    f'row {fd["row_index"] + 1} col "{fd["column"]}"'
                    for fd in formula_drops[:sample_count]
                )
                more_suffix = (
                    f' (+{len(formula_drops) - sample_count} more)'
                    if len(formula_drops) > sample_count else ''
                )
                report.warnings.insert(0, (
                    f'{len(formula_drops)} cell(s) contained Excel formulas '
                    f'and were skipped — sample: {samples}{more_suffix}. '
                    f'In Excel, convert formulas to values '
                    f'(Copy → Paste Values) and re-import to keep these cells.'
                ))

            # Warn if deadline role was not assigned — cases won't trigger notifications
            if 'deadline' not in role_assignments:
                report.warnings.insert(0, (
                    'No "Deadline" column assigned — all imported cases will have '
                    'no expiry date and will NOT trigger deadline notifications.'
                ))

            # Determine which columns were newly created (in the target scope).
            existing_cols_after = set(column_meta_db.get_user_columns(_target_scope_local))
            created_columns = sorted(existing_cols_after - existing_cols_before)

            return rows, report, detections, confident_cols, created_columns

        def _on_done(result):
            rows, report, detections, confident_cols, created_cols = result
            self._set_loading(False)
            # F-022 (2026-04-28): pre-stamp every raw row with its original
            # 1-based Excel row number so subsequent re-validations on a
            # filtered subset still display the correct row numbers in
            # warnings, fixable items, and duplicate references. The
            # validator reads this via ``row.get('_row_num', i + 1)``.
            for i, r in enumerate(rows):
                r['_row_num'] = i + 1
            self._raw_rows = rows
            # Reset deletion state for this fresh import attempt.
            self._deleted_row_indices = set()
            self._index_map = list(range(len(rows)))

            # F-039 (2026-04-28): if the detector flagged any suspicious
            # candidate, ask the user before treating it as a date column.
            # When the user keeps the suspicious selections off (the common
            # case for ``sn`` / ``classes`` / id columns), we keep the
            # already-validated report and skip a re-run. Only when they
            # opt at least one suspicious column in do we re-validate with
            # the expanded set so the report reflects the new date semantics.
            final_date_cols = list(confident_cols)
            has_suspicious = any(not d.confident for d in detections)
            if has_suspicious:
                dlg = _DateConfirmDialog(detections, parent=self)
                if dlg.exec() == QDialog.DialogCode.Accepted:
                    final_date_cols = sorted(dlg.picked())
                    if set(final_date_cols) != set(confident_cols):
                        try:
                            extra_dates = (
                                frozenset(final_date_cols)
                                if final_date_cols else None
                            )
                            report = import_validator.validate(
                                rows,
                                extra_date_fields=extra_dates,
                                scope=self._target_scope,
                            )
                        except Exception as exc:
                            logger.error(
                                're-validate after date confirm failed: %s', exc)
                            QMessageBox.critical(
                                self, 'Validation Error',
                                f'Could not re-validate with the confirmed date '
                                f'columns:\n{exc}',
                            )
                            return

            self._report = report
            self._detected_date_cols = final_date_cols
            self._created_columns = created_cols
            self._show_step_2()

        def _on_err(exc):
            self._set_loading(False)
            logger.error('read/validate failed: %s', exc)
            QMessageBox.critical(
                self, 'Read Error',
                'Could not process the file data.\n\n'
                'The file may be corrupted or in an unsupported format.\n\n'
                f'Details: {exc}')

        self._run_in_thread(_read_and_validate, _on_done, _on_err)

    # ═══ Step 2: Analysis Report + Import ═══

    def _show_step_2(self) -> None:
        self.setWindowTitle('Import from Excel \u2014 Step 2 of 2: Import')
        self._update_step_indicator(2)
        self._clear_content()
        report = self._report
        if report is None:
            return

        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setStyleSheet(
            f'QScrollArea {{ background-color: {theme.BG_PRIMARY}; border: none; }}')
        scroll_content = QWidget()
        scroll_layout = QVBoxLayout(scroll_content)
        scroll_layout.setContentsMargins(0, 0, 0, 0)
        scroll_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        scroll_area.setWidget(scroll_content)
        self._step2_scroll = scroll_area
        self._content_layout.addWidget(scroll_area, 1)

        # Summary card
        summary_card = QFrame()
        summary_card.setStyleSheet(theme.card_style())
        summary_layout = QVBoxLayout(summary_card)
        summary_layout.setContentsMargins(
            theme.PAD_CARD_X, theme.PAD_CARD_Y, theme.PAD_CARD_X, theme.PAD_CARD_Y)

        title = QLabel('Analysis Summary')
        title.setStyleSheet(theme.section_title_style())
        summary_layout.addWidget(title)

        n_new = len(report.new)
        n_dup = len(report.duplicate)
        n_bad = len(report.invalid)
        n_sta = len(report.new_statuses) if hasattr(report, 'new_statuses') else 0

        # New count — non-clickable label (no details to inspect)
        new_lbl = QLabel(f'New: {n_new} cases')
        new_lbl.setStyleSheet(
            f"color: {theme.STATUS_SUCCESS if n_new else theme.TEXT_MUTED};"
            f" font: 12pt 'Segoe UI';")
        summary_layout.addWidget(new_lbl)

        # Clickable chips for issue categories
        n_fix = len(getattr(report, 'fixable_items', []))
        n_warn = len(getattr(report, 'warnings', []))

        chips_row = QHBoxLayout()
        chips_row.setSpacing(8)
        chips_row.addWidget(self._make_stat_chip(
            'Duplicate', n_dup, theme.STATUS_WARNING, 'duplicate'))
        chips_row.addWidget(self._make_stat_chip(
            'Invalid', n_bad, theme.STATUS_ERROR, 'invalid'))
        chips_row.addWidget(self._make_stat_chip(
            'Needs fixing', n_fix, theme.BTN_WARNING, 'fixable'))
        chips_row.addWidget(self._make_stat_chip(
            'Warnings', n_warn, theme.STATUS_INFO, 'warning'))
        chips_row.addStretch()
        summary_layout.addLayout(chips_row)

        if n_sta:
            sta_lbl = QLabel(
                f'New statuses: {n_sta} (will be added automatically)')
            sta_lbl.setStyleSheet(
                f"color: {theme.STATUS_INFO}; font: 11pt 'Segoe UI';")
            summary_layout.addWidget(sta_lbl)

        # F-022: Restore All — visible only when rows have been excluded.
        # Lets the user undo deletions from Step 2 without re-picking
        # the file. The button shows the current excluded count so
        # they know what they'd be restoring.
        n_excluded = len(self._deleted_row_indices)
        if n_excluded > 0:
            excl_row = QHBoxLayout()
            excl_row.setSpacing(8)

            excl_lbl = QLabel(
                f'⦸ {n_excluded} row(s) excluded from this import')
            excl_lbl.setStyleSheet(
                f"color: {theme.TEXT_MUTED}; font: 11pt 'Segoe UI';")
            excl_row.addWidget(excl_lbl)

            restore_btn = QPushButton(f'↩ Restore All Excluded ({n_excluded})')
            restore_btn.setStyleSheet(theme.secondary_btn_style())
            restore_btn.setFixedWidth(220)
            restore_btn.clicked.connect(self._restore_all_excluded)
            excl_row.addWidget(restore_btn)

            excl_row.addStretch()
            summary_layout.addLayout(excl_row)

        hint = QLabel('Click any chip above to inspect the affected rows.')
        hint.setStyleSheet(
            f"color: {theme.TEXT_MUTED}; font: 10pt 'Segoe UI';")
        summary_layout.addWidget(hint)

        scroll_layout.addWidget(summary_card)

        # Duplicate option
        self._dup_skip_radio = None
        self._dup_update_radio = None
        if report.duplicate:
            dup_card = QFrame()
            dup_card.setStyleSheet(theme.card_style())
            dup_layout = QVBoxLayout(dup_card)
            dup_layout.setContentsMargins(
                theme.PAD_CARD_X, theme.PAD_CARD_Y, theme.PAD_CARD_X, theme.PAD_CARD_Y)

            dup_title = QLabel('Handle Duplicates')
            dup_title.setStyleSheet(theme.section_title_style())
            dup_layout.addWidget(dup_title)

            btn_group = QButtonGroup(dup_card)
            self._dup_skip_radio = QRadioButton('Skip duplicates (default)')
            self._dup_skip_radio.setChecked(True)
            self._dup_skip_radio.setStyleSheet(
                f"color: {theme.TEXT_PRIMARY}; font: 12pt 'Segoe UI';")
            btn_group.addButton(self._dup_skip_radio)
            dup_layout.addWidget(self._dup_skip_radio)

            self._dup_update_radio = QRadioButton('Update duplicates with new data')
            self._dup_update_radio.setStyleSheet(
                f"color: {theme.TEXT_PRIMARY}; font: 12pt 'Segoe UI';")
            btn_group.addButton(self._dup_update_radio)
            dup_layout.addWidget(self._dup_update_radio)

            scroll_layout.addWidget(dup_card)

        # Fixable items are now reachable via the "Needs fixing" stat chip
        # which opens IssueInspectorWindow(mode='fixable') — the same window
        # the old "Correct Data" button used to open through CorrectionWindow.
        # Keeping both paths would duplicate identical functionality.

        # F-020 (2026-04-24): unresolved fixable items (date-parse
        # failures) block Confirm Import. Without this gate, the user
        # could skip the inspector and commit rows whose original
        # deadlines got silently replaced with ``exp_date=NULL`` +
        # ``exp_date_is_na=1`` \u2014 legitimate-looking "no deadline" rows
        # that hide the parse failure and suppress notifications.
        # ``import_writer.write`` enforces the same check as a
        # defence-in-depth raise; keeping both gates means the Confirm
        # button is visibly disabled (clearer UX) while any non-UI
        # caller still gets the hard error.
        #
        # F-025 (2026-04-28) \u2014 Feature #3: a checkbox lets the user
        # explicitly opt in to "treat unfixed dates as N/A". When checked,
        # _on_confirm_import auto-converts every fixable item to an empty
        # correction (validator turns it into exp_date=NULL + is_na=1)
        # BEFORE calling write() \u2014 so the writer guard still sees an
        # empty fixable_items list and the F-020 invariant holds.
        has_rows = bool(report.new or report.duplicate)
        n_unresolved = len(getattr(report, 'fixable_items', []))
        can_import = has_rows and (n_unresolved == 0 or self._continue_without_fix)
        self._update_buttons(
            back_text='\u2190 Back', back_cmd=self._on_back_to_step_1,
            next_text='Confirm Import \u2192', next_cmd=self._on_confirm_import,
            next_enabled=can_import, cancel=True)

        if not has_rows:
            warn_lbl = QLabel('No importable data found')
            warn_lbl.setStyleSheet(
                f"color: {theme.STATUS_WARNING}; font: 11pt 'Segoe UI';")
            self._btn_layout.insertWidget(0, warn_lbl)
        elif n_unresolved > 0:
            # Combined widget: warning text + opt-in checkbox.
            warn_box = QWidget()
            wb_layout = QVBoxLayout(warn_box)
            wb_layout.setContentsMargins(0, 0, 0, 0)
            wb_layout.setSpacing(2)

            warn_lbl = QLabel(
                f'{n_unresolved} row(s) need fixing before import \u2014 '
                f'open the "Needs fixing" chip to correct each date or '
                f'explicitly mark it as N/A.'
            )
            warn_lbl.setStyleSheet(
                f"color: {theme.STATUS_WARNING}; font: 11pt 'Segoe UI';")
            warn_lbl.setWordWrap(True)
            wb_layout.addWidget(warn_lbl)

            cb = QCheckBox(
                f'Continue anyway \u2014 treat the {n_unresolved} unfixed '
                f'date(s) as "No date" (exp_date_is_na=1).'
            )
            cb.setChecked(self._continue_without_fix)
            cb.setStyleSheet(
                f"QCheckBox {{ color: {theme.TEXT_PRIMARY};"
                f" font: 11pt 'Segoe UI'; spacing: 6px; }}")
            cb.toggled.connect(self._on_continue_without_fix_toggled)
            wb_layout.addWidget(cb)

            self._btn_layout.insertWidget(0, warn_box)

    def _make_stat_chip(
        self,
        label: str,
        count: int,
        color: str,
        mode: str,
    ) -> QPushButton:
        """Build a clickable stat chip that opens the issue inspector.

        Disabled (and muted) when count == 0.
        """
        btn = QPushButton(f'{label}: {count}')
        enabled = count > 0
        if enabled:
            btn.setStyleSheet(
                f"QPushButton {{ background-color: rgba(255, 255, 255, 0.60);"
                f" color: {theme.TEXT_PRIMARY};"
                f" border: 1px solid {theme.BORDER_DEFAULT};"
                f" border-left: 4px solid {color};"
                f" border-radius: 8px; padding: 6px 14px;"
                f" font: bold 11pt 'Segoe UI'; text-align: left; }}"
                f" QPushButton:hover {{ background-color: {theme.BG_HOVER}; }}"
            )
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _=False, m=mode: self._on_open_inspector(m))
        else:
            btn.setStyleSheet(
                f"QPushButton {{ background-color: rgba(255, 255, 255, 0.30);"
                f" color: {theme.TEXT_MUTED};"
                f" border: 1px dashed {theme.BORDER_DEFAULT};"
                f" border-radius: 8px; padding: 6px 14px;"
                f" font: 11pt 'Segoe UI'; text-align: left; }}"
            )
            btn.setEnabled(False)
        btn.setMinimumHeight(36)
        return btn

    def _on_open_inspector(self, mode: str) -> None:
        if not self._report:
            return
        from ui.redesign.import_issue_inspector import IssueInspectorWindow
        # Both 'fixable' and 'invalid' expose a "Save & re-validate" UI inside
        # the inspector — both must receive the corrections callback so
        # _apply_invalid_fix() / _on_apply_clicked() can push changes back
        # through apply_corrections(). 'duplicate' is view-only.
        callback = (
            self._on_corrections_applied
            if mode in ('fixable', 'invalid')
            else None
        )
        # F-022: per-row deletion is wired only for the modes that
        # show actionable rows (invalid + fixable). For duplicate, the
        # existing skip/merge resolution covers the same need; for
        # warning, there are no row-level entries to delete.
        delete_cb = (
            self._on_delete_rows_requested
            if mode in ('fixable', 'invalid')
            else None
        )
        win = IssueInspectorWindow(
            report=self._report,
            mode=mode,
            on_apply_corrections=callback,
            parent=self,
            on_delete_rows=delete_cb,
        )
        win.setModal(False)
        win.show()
        win.raise_()
        win.activateWindow()

    def _on_back_to_step_1(self) -> None:
        # Clear any in-flight / terminal state from a previous attempt so
        # the user can start a completely fresh import. Without this reset,
        # flags set by a failed (or previously-completed) run would leak
        # into the next attempt — e.g. closeEvent() would misreport
        # "in progress" and the confirm-import handler would see stale
        # state from the prior worker.
        self._step2_scroll = None
        self._write_started = False
        self._import_completed = False
        self._result = None
        self._cancelled.clear()
        # F-022: deletion state is per-file — reset so a fresh file pick
        # doesn't inherit excluded indices from the previous attempt.
        self._deleted_row_indices = set()
        self._index_map = []
        # F-025: per-file opt-in — never preserve "continue without fixing"
        # across separate import attempts.
        self._continue_without_fix = False
        self._show_step_1()

    def _on_corrections_applied(self, corrections: list[dict]) -> None:
        if not corrections:
            return
        # ──────────────────────────────────────────────────────────────
        # F-022 (2026-04-28): index translation contract
        # ──────────────────────────────────────────────────────────────
        # ``corrections[*]['row_index']`` is a FILTERED index (from the
        # most recent validate() call on the FILTERED subset). We must:
        #
        # 1) Build the same filtered list of rows that the inspector
        #    saw — by walking ``_raw_rows`` and skipping anything in
        #    ``_deleted_row_indices``. The order MUST match the order
        #    used to build ``_index_map`` so corrections land on the
        #    intended row.
        # 2) Hand that filtered list to ``apply_corrections``, which
        #    deep-copies it, applies corrections by filtered index, then
        #    re-validates and returns a (modified_filtered, new_report).
        # 3) Merge the modified filtered rows back into ``_raw_rows``
        #    at their ORIGINAL positions via ``_index_map``. This keeps
        #    deleted rows untouched in their original slots so a future
        #    Restore All can re-include them with their stamped
        #    ``_row_num``.
        # ──────────────────────────────────────────────────────────────
        try:
            extra_dates = frozenset(self._detected_date_cols) if self._detected_date_cols else None
            filtered_rows = [self._raw_rows[oi] for oi in self._index_map]

            # Snapshot for rollback — if validate() raises, no state changes.
            saved_raw_rows = list(self._raw_rows)
            saved_report = self._report

            modified_filtered, new_report = import_validator.apply_corrections(
                filtered_rows, corrections,
                extra_date_fields=extra_dates,
                scope=self._target_scope,
            )

            # Merge modified filtered rows back into _raw_rows at original
            # positions. ``apply_corrections`` returns a NEW deep-copied
            # list, so we cannot rely on identity — we must write each
            # entry back via _index_map.
            new_raw_rows = list(self._raw_rows)
            for fi, oi in enumerate(self._index_map):
                new_raw_rows[oi] = modified_filtered[fi]

            # Commit on success only.
            self._raw_rows = new_raw_rows
            self._report = new_report

            self._rebuild_step2()
            QMessageBox.information(
                self, 'Corrections Applied',
                f'{len(corrections)} correction(s) applied.\n'
                'The data has been re-validated — please review the updated summary.',
            )
        except Exception as exc:
            # Rollback in case state was mutated mid-flight.
            try:
                self._raw_rows = saved_raw_rows  # type: ignore[name-defined]
                self._report = saved_report      # type: ignore[name-defined]
            except NameError:
                pass
            logger.error('Failed to apply corrections: %s', exc)
            QMessageBox.critical(
                self, 'Correction Error',
                f'Failed to apply corrections:\n{exc}')

    def _on_delete_rows_requested(self, filtered_indices: list[int]) -> None:
        """Exclude rows from the import (Feature #1, F-022).

        Called from the issue inspector with FILTERED indices (the same
        coordinate space the inspector uses internally). We translate
        each one to its ORIGINAL ``_raw_rows`` index via
        ``self._index_map``, add to ``_deleted_row_indices``, rebuild
        ``_index_map`` and the filtered list, re-validate, and refresh
        Step 2. State mutations are wrapped in a snapshot/rollback so a
        failed re-validate leaves the window in a consistent state.
        """
        if not filtered_indices:
            return

        # Snapshot for rollback.
        saved_deleted = set(self._deleted_row_indices)
        saved_index_map = list(self._index_map)
        saved_report = self._report

        try:
            new_deleted = set(self._deleted_row_indices)
            for fi in filtered_indices:
                if 0 <= fi < len(self._index_map):
                    new_deleted.add(self._index_map[fi])

            # Rebuild filtered list + new index_map in lock-step so they
            # stay consistent: ``new_index_map[i]`` is the original
            # _raw_rows index of ``filtered_rows[i]``.
            new_index_map: list[int] = []
            filtered_rows: list[dict] = []
            for orig_i, row in enumerate(self._raw_rows):
                if orig_i in new_deleted:
                    continue
                new_index_map.append(orig_i)
                filtered_rows.append(row)

            extra_dates = frozenset(self._detected_date_cols) if self._detected_date_cols else None
            new_report = import_validator.validate(
                filtered_rows,
                extra_date_fields=extra_dates,
                scope=self._target_scope,
            )

            # Commit on success only.
            self._deleted_row_indices = new_deleted
            self._index_map = new_index_map
            self._report = new_report

            self._rebuild_step2()
            n = len(filtered_indices)
            QMessageBox.information(
                self, 'Rows Excluded',
                f'{n} row(s) excluded from this import.\n'
                f'The remaining rows have been re-validated.\n'
                f'Use "Restore All Excluded ({len(self._deleted_row_indices)})" '
                f'in the summary to undo.',
            )
        except Exception as exc:
            # Rollback to pre-call state.
            self._deleted_row_indices = saved_deleted
            self._index_map = saved_index_map
            self._report = saved_report
            logger.error('Failed to apply row deletions: %s', exc)
            QMessageBox.critical(
                self, 'Deletion Error',
                f'Failed to apply row deletions:\n{exc}\n\n'
                'No changes were made.')

    def _restore_all_excluded(self) -> None:
        """Re-include every previously-excluded row and re-validate.

        Resets ``_deleted_row_indices`` to empty and ``_index_map`` to
        the identity, then re-validates the full ``_raw_rows`` list and
        rebuilds Step 2.
        """
        if not self._deleted_row_indices:
            return
        n_before = len(self._deleted_row_indices)
        reply = QMessageBox.question(
            self, 'Restore excluded rows?',
            f'Restore all {n_before} excluded row(s) into this import?\n\n'
            'Each will be re-validated; you can re-exclude any of them '
            'individually afterwards.',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        saved_deleted = set(self._deleted_row_indices)
        saved_index_map = list(self._index_map)
        saved_report = self._report
        try:
            self._deleted_row_indices = set()
            self._index_map = list(range(len(self._raw_rows)))
            extra_dates = frozenset(self._detected_date_cols) if self._detected_date_cols else None
            self._report = import_validator.validate(
                self._raw_rows,
                extra_date_fields=extra_dates,
                scope=self._target_scope,
            )
            self._rebuild_step2()
        except Exception as exc:
            # Rollback.
            self._deleted_row_indices = saved_deleted
            self._index_map = saved_index_map
            self._report = saved_report
            logger.error('Failed to restore excluded rows: %s', exc)
            QMessageBox.critical(
                self, 'Restore Error',
                f'Failed to restore excluded rows:\n{exc}\n\n'
                'No changes were made.')

    def _rebuild_step2(self) -> None:
        self._clear_content()
        self._step2_scroll = None
        self._show_step_2()

    def _on_continue_without_fix_toggled(self, checked: bool) -> None:
        """Toggle the F-025 opt-in. Re-runs Step 2 so the Confirm
        button's enabled state reflects the new value."""
        self._continue_without_fix = bool(checked)
        # Cheaper than _rebuild_step2 — only the bottom bar changes.
        # But _show_step_2 also handles the warning banner re-render,
        # so a full rebuild is the safest path and the cost is trivial.
        self._rebuild_step2()

    def _on_confirm_import(self) -> None:
        # F-025 (2026-04-28) — Feature #3: if "continue without fixing"
        # is enabled and the report still carries fixable_items,
        # auto-convert each one into an explicit empty correction.
        # apply_corrections runs the full validator pipeline, which
        # treats empty values via the "parsed is None" branch in
        # _process_date_field — clearing the fixable_item, setting
        # exp_date=NULL and exp_date_is_na=1. After this conversion,
        # report.fixable_items is empty and the writer's F-020 guard
        # passes naturally; no special-casing in import_writer needed.
        report = self._report
        if (
            self._continue_without_fix
            and report is not None
            and report.fixable_items
        ):
            try:
                auto_corrections = [
                    {
                        'row_index': it.row_index,
                        'field_name': it.field_name,
                        'new_value': '',  # explicit empty → parsed None → is_na=1
                    }
                    for it in report.fixable_items
                ]
                # Reuse the standard correction path so _index_map
                # translation + snapshot/rollback semantics apply
                # uniformly. _on_corrections_applied also calls
                # _rebuild_step2 which leaves the user back on Step 2
                # — but with an EMPTY fixable_items list.
                #
                # We need to commit to the import directly afterwards,
                # not bounce back to Step 2 + force a second click.
                # Inline the apply path here:
                from modules import import_validator as _iv
                extra_dates = (
                    frozenset(self._detected_date_cols)
                    if self._detected_date_cols else None
                )
                filtered_rows = [self._raw_rows[oi] for oi in self._index_map]
                modified_filtered, new_report = _iv.apply_corrections(
                    filtered_rows, auto_corrections,
                    extra_date_fields=extra_dates,
                    scope=self._target_scope,
                )
                new_raw_rows = list(self._raw_rows)
                for fi, oi in enumerate(self._index_map):
                    new_raw_rows[oi] = modified_filtered[fi]
                self._raw_rows = new_raw_rows
                self._report = new_report
                report = new_report
                if report.fixable_items:
                    # Defensive: a future validator change could leave
                    # items behind. Refuse to commit silently — abort
                    # with a clear message so the user can investigate.
                    QMessageBox.critical(
                        self, 'Conversion failed',
                        f'Auto-conversion to N/A left '
                        f'{len(report.fixable_items)} item(s) unresolved. '
                        f'Please open the "Needs fixing" inspector and '
                        f'correct or exclude them manually.',
                    )
                    self._rebuild_step2()
                    return
            except Exception as exc:
                logger.error('Auto-N/A conversion failed: %s', exc)
                QMessageBox.critical(
                    self, 'Continue Failed',
                    f'Could not convert unfixed values to N/A:\n{exc}\n\n'
                    'No data was imported. Open the "Needs fixing" '
                    'inspector and correct each row manually.',
                )
                return

        on_duplicate = 'skip'
        if self._dup_update_radio and self._dup_update_radio.isChecked():
            on_duplicate = 'update'
        self._on_duplicate = on_duplicate

        self._set_loading(True, 'Importing cases...')
        self._show_progress_bar()
        self._write_started = True

        worker = _ImportWriteWorker(
            report, on_duplicate, self._cancelled,
            deferred_date_cols=list(self._detected_date_cols),
            parent=self,
            scope=self._target_scope,
        )

        # G-10: register the cancel-event setter so a global shutdown
        # (main._quit_app) can cooperatively cancel this import instead of
        # tearing the database out from under it.
        from utils import app_state as _app_state
        _app_state.register_import_canceller(self._cancelled.set)

        def _on_done(result):
            # F-007 audit fix: guard against callbacks on a destroyed window.
            try:
                self.isVisible()
            except RuntimeError:
                _app_state.register_import_canceller(None)
                return
            self._stop_watchdog()
            self._hide_progress_bar()
            self._set_loading(False)
            _app_state.register_import_canceller(None)
            if not self._cancelled.is_set():
                self._import_completed = True
                self._result = result
                self._show_result(success=True, result=result)
                # Publish on the main thread so the event_bus QTimer fires
                event_bus.publish(Events.IMPORT_COMPLETED, result)

        def _on_err(exc):
            # F-007 audit fix: guard against callbacks on a destroyed window.
            try:
                self.isVisible()
            except RuntimeError:
                _app_state.register_import_canceller(None)
                return
            self._stop_watchdog()
            self._hide_progress_bar()
            self._set_loading(False)
            _app_state.register_import_canceller(None)
            if not self._cancelled.is_set():
                logger.error('import_writer.write failed: %s', exc)
                self._show_result(success=False, error=exc)

        def _on_progress(processed: int, total: int):
            # F-011 fix: guard against callbacks on a destroyed window.
            try:
                if self._cancelled.is_set():
                    return
                self.isVisible()  # raises RuntimeError if C++ object deleted
                self._update_progress(processed, total)
            except RuntimeError:
                return  # window already destroyed — skip silently

        worker.finished.connect(_on_done)
        worker.error.connect(_on_err)
        worker.progress.connect(_on_progress)
        self._active_worker = worker
        self._start_watchdog(on_error=_on_err)
        worker.start()

    def _show_progress_bar(self) -> None:
        self._progress_lbl = QLabel('0%')
        self._progress_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._progress_lbl.setStyleSheet(
            f"color: {theme.TEXT_MUTED}; font: 11pt 'Segoe UI';")
        self._content_layout.addWidget(self._progress_lbl)

        self._progress_bar = QProgressBar()
        self._progress_bar.setFixedWidth(400)
        self._progress_bar.setFixedHeight(14)
        self._progress_bar.setMinimum(0)
        self._progress_bar.setMaximum(100)
        self._progress_bar.setValue(0)
        self._progress_bar.setTextVisible(False)
        self._progress_bar.setStyleSheet(
            f'QProgressBar {{ background-color: {theme.BG_INPUT};'
            f' border: none; border-radius: 3px; }}'
            f' QProgressBar::chunk {{ background-color: {theme.BTN_SUCCESS};'
            f' border-radius: 2px; }}')
        self._content_layout.addWidget(
            self._progress_bar, alignment=Qt.AlignmentFlag.AlignCenter)

    def _update_progress(self, processed: int, total: int) -> None:
        if total <= 0:
            return
        fraction = min(processed / total, 1.0)
        if self._progress_bar:
            self._progress_bar.setValue(int(fraction * 100))
        if self._progress_lbl:
            self._progress_lbl.setText(
                f'{processed:,} / {total:,}  ({fraction:.0%})')

    def _hide_progress_bar(self) -> None:
        if self._progress_bar:
            self._progress_bar.setParent(None)
            self._progress_bar.deleteLater()
            self._progress_bar = None
        if self._progress_lbl:
            self._progress_lbl.setParent(None)
            self._progress_lbl.deleteLater()
            self._progress_lbl = None

    # ═══ Result Display ═══

    def _show_result(self, success: bool, result=None, error=None) -> None:
        """Show import result — replaces step 2 content in-place.

        Args:
            success:  True for successful imports.
            result:   WriteResult on success.
            error:    The exception object (preferred) or a string on failure.
                      When an Exception is passed, ImportFailedError.__cause__
                      is extracted for the user-facing reason so the real
                      cause (FTS error, cache mismatch, validation, etc.)
                      surfaces instead of the generic wrapper message.
        """
        self._clear_content()

        result_card = QFrame()
        result_card.setStyleSheet(theme.card_style())
        result_layout = QVBoxLayout(result_card)
        result_layout.setContentsMargins(theme.PAD_WINDOW, theme.PAD_WINDOW, theme.PAD_WINDOW, theme.PAD_WINDOW)

        if success and result is not None:
            title = QLabel('Import completed successfully!')
            title.setStyleSheet(
                f"color: {theme.STATUS_SUCCESS}; font: bold 18pt 'Segoe UI';")
            title.setAlignment(Qt.AlignmentFlag.AlignCenter)
            result_layout.addWidget(title)
            result_layout.addSpacing(20)

            details = [
                f'Inserted:       {result.inserted} cases',
                f'Updated:        {result.updated} cases',
                f'Skipped:        {result.skipped} cases',
            ]
            if getattr(result, 'statuses_added', 0):
                details.append(f'New statuses: {result.statuses_added}')
            if getattr(result, 'backup_path', None):
                details.append(f'Backup:\n    {result.backup_path}')
            for line in details:
                lbl = QLabel(line)
                lbl.setStyleSheet(
                    f"color: {theme.TEXT_PRIMARY}; font: 12pt 'Segoe UI';")
                result_layout.addWidget(lbl)
            result_layout.addStretch()
            self._content_layout.addWidget(result_card, 1)
            self._update_buttons(close=True)
            return

        # ── Failure path ──────────────────────────────────────────────
        # Import is atomic (CR-01): a failed import writes ZERO rows.
        # The old UI said "some cases may have been written" — that was
        # a pre-atomic leftover and is categorically wrong. Now we tell
        # the user plainly that the database was not touched and give
        # them a clear next step.

        # Extract the underlying cause and the backup path if the error
        # is an ImportFailedError. Fall back to str(error) for anything
        # else (generic exceptions / legacy string errors).
        reason_text = ''
        backup_path = ''
        if isinstance(error, Exception):
            cause = getattr(error, '__cause__', None)
            if cause is not None:
                reason_text = f'{type(cause).__name__}: {cause}'
            else:
                reason_text = str(error) or type(error).__name__
            backup_path = getattr(error, 'backup_path', '') or ''
        elif error:
            reason_text = str(error)

        title = QLabel('Import failed')
        title.setStyleSheet(
            f"color: {theme.STATUS_ERROR}; font: bold 18pt 'Segoe UI';")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        result_layout.addWidget(title)
        result_layout.addSpacing(15)

        # Headline reassurance — the single most important fact for the
        # user: their data is intact.
        safe_lbl = QLabel(
            'Your database was NOT modified. All existing cases are safe.')
        safe_lbl.setWordWrap(True)
        safe_lbl.setStyleSheet(
            f"color: {theme.STATUS_SUCCESS}; font: bold 12pt 'Segoe UI';")
        result_layout.addWidget(safe_lbl)
        result_layout.addSpacing(10)

        # Actual reason (from __cause__ when available).
        if reason_text:
            reason_title = QLabel('What went wrong:')
            reason_title.setStyleSheet(
                f"color: {theme.TEXT_PRIMARY}; font: bold 11pt 'Segoe UI';")
            result_layout.addWidget(reason_title)

            err_lbl = QLabel(reason_text)
            err_lbl.setWordWrap(True)
            err_lbl.setTextInteractionFlags(
                Qt.TextInteractionFlag.TextSelectableByMouse)
            err_lbl.setStyleSheet(
                f"QLabel {{ background-color: rgba(0,0,0,0.04);"
                f" color: {theme.TEXT_PRIMARY};"
                f" border-radius: 6px; padding: 8px 12px;"
                f" font: 11pt 'Consolas', monospace; }}")
            result_layout.addWidget(err_lbl)
            result_layout.addSpacing(12)

        # Actionable next step.
        next_lbl = QLabel(
            'What to do next:\n'
            '  • Press "Back" to return to step 1 and try again.\n'
            '  • If the problem repeats, check logs/app.log for details.')
        next_lbl.setWordWrap(True)
        next_lbl.setStyleSheet(
            f"color: {theme.TEXT_SECONDARY}; font: 11pt 'Segoe UI';")
        result_layout.addWidget(next_lbl)

        # Backup path — shown as secondary info. The backup is a safety
        # net only; since the DB was not modified, the user does NOT
        # need to restore from it. We say so explicitly to avoid panic.
        if backup_path:
            result_layout.addSpacing(10)
            bkp_lbl = QLabel(
                f'A safety backup was kept at:\n    {backup_path}\n'
                '(No action needed — your database is already in its '
                'pre-import state.)')
            bkp_lbl.setWordWrap(True)
            bkp_lbl.setTextInteractionFlags(
                Qt.TextInteractionFlag.TextSelectableByMouse)
            bkp_lbl.setStyleSheet(
                f"color: {theme.TEXT_MUTED}; font: 10pt 'Segoe UI';")
            result_layout.addWidget(bkp_lbl)

        result_layout.addStretch()
        self._content_layout.addWidget(result_card, 1)

        # Mark the import flow as terminated (failed) so closeEvent() does
        # not prompt "Cancel it?" — nothing is in progress anymore, the
        # write worker already finished (with an error) and rolled back.
        # This flag is interpreted as "the import flow has reached a
        # terminal state" regardless of success/failure.
        self._import_completed = True

        # F-010 fix: drop columns created during analyze immediately on
        # the terminal failure path. The atomic rollback inside
        # ``import_writer.write`` left the cases table empty, but the
        # column_meta + ALTER TABLE that ran during ``_read_and_validate``
        # are NOT covered by that rollback (they ran in their own
        # transactions). Without this call those columns would persist
        # forever even though the user was just told the database was
        # not modified.
        self._cleanup_created_columns()

        # Offer a Back button so the user can retry without closing
        # the whole flow. _on_back_to_step_1 resets step-2 state.
        self._update_buttons(
            back_text='\u2190 Back',
            back_cmd=self._on_back_to_step_1,
            close=True,
        )
