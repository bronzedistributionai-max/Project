"""
ui/redesign/record_form.py
═════════════════════════════════════════════════════════════════════════════
Single Responsibility:
    Add / edit form for a single case — the front door for manual input.

Two modes:
    Add (case=None):
        All fields empty → insert_case → history_log (INSERT) → CASE_ADDED.
    Edit (case=dict):
        Fields populated → update_case (Optimistic Locking)
        → history_log (UPDATE — changed fields only) → CASE_UPDATED.

Optimistic Locking:
    _original_version is saved on open.
    cases_db.update_case checks version ← one additional retry on conflict.
    record_form catches DatabaseError ← displays error message (form stays open).

justify=right for: comments_observations (Arabic content).

Save flow:
    _on_save → _collect_fields → _validate_fields
    → _save_new / _save_edit
    → _log_changes (history_db)
    → _publish_event (CASE_ADDED / CASE_UPDATED)
    → _on_close (BaseWindow cleanup)

No direct SQL — everything via cases_db / history_db / status_db.
═════════════════════════════════════════════════════════════════════════════
"""

from __future__ import annotations

import logging
from pathlib import Path

from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFileDialog, QFrame,
    QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton,
    QScrollArea, QTextEdit, QVBoxLayout, QWidget,
)
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QShortcut, QKeySequence

from modules import (
    case_service, cases_db, column_meta_db, file_manager, status_db,
)
# F-038 (2026-04-28): import dataclasses from utils.rpc_types — see
# import_issue_inspector.py for the full rationale. ``FileSpec`` is
# used as a constructor below (``FileSpec(...)``); on a proxy that
# would issue an RPC call instead of building the dataclass locally.
from utils.rpc_types import FileSpec, SaveResult
from ui import theme
from ui.base_window import BaseWindow
from utils.date_utils import to_date, validate_deadline_value
from utils.exceptions import DatabaseError, ImportValidationError
from utils.setting_keys import Events

logger = logging.getLogger(__name__)

_STATUS_PLACEHOLDER: str = '— Select Status —'

# Default max character length for text fields
_DEFAULT_MAX_LENGTH = 500


def _build_form_fields() -> list[tuple[str, str, str, str | None]]:
    """Build field definitions dynamically from column_meta.

    Returns list of (field_name, label, widget_type, justify).
    Includes system fields: exp_date_is_na, status_id.
    """
    fields: list[tuple[str, str, str, str | None]] = []
    deadline_col = column_meta_db.get_column_for_role('deadline')

    try:
        all_meta = column_meta_db.get_all()
    except Exception:
        all_meta = []

    for m in all_meta:
        col_name = m['column_name']
        display = m['display_name']
        col_type = m.get('column_type', 'text')
        role = m.get('essential_role')

        # Mark required fields with *
        label = f'{display} *' if role == 'trademark_name' else display

        # Map column_type to widget_type
        if col_type == 'date':
            widget_type = 'date'
            label = f'{display} (YYYY-MM-DD)' if role != 'trademark_name' else label
        else:
            widget_type = 'entry'

        # Right-justify comment/observation fields (Arabic content)
        justify = 'right' if 'comment' in col_name.lower() or 'observation' in col_name.lower() else 'left'
        fields.append((col_name, label, widget_type, justify))

        # Insert exp_date_is_na checkbox right after the deadline column
        if col_name == deadline_col:
            fields.append(('exp_date_is_na', 'No Exp. Date (N/A)', 'checkbox', None))

    # Always add status dropdown
    fields.append(('status_id', 'Status', 'dropdown', None))

    return fields


class RecordForm(BaseWindow):
    """Add / edit form for a single case.

    Add mode (case=None): all fields empty.
    Edit mode (case=dict): fields populated + Optimistic Locking.

    Subscribes to SETTINGS_CHANGED to update status dropdown dynamically.
    Inherits from BaseWindow → 3 automatic services: event_bus + pause + cleanup.
    """

    def __init__(self, case: dict | None = None, parent=None) -> None:
        # Batch 01 / Snake.md 5.1: accept an optional Qt parent so callers
        # (DetailWindow.Edit button) can adopt the form into the right
        # window tree for modality + lifetime management. Forwarded to
        # BaseWindow which already accepts ``parent`` as first positional.
        super().__init__(
            parent,
            events_to_subscribe=[
                (Events.STATUSES_CHANGED, self._on_settings_changed),
                # R8-14: gate Save while disconnected from the server
                (Events.SERVER_UNREACHABLE, self._on_server_unreachable),
                (Events.SERVER_RECONNECTED, self._on_server_reconnected),
                # R8-6: gate Save while a long import is holding write_lock
                (Events.IMPORT_IN_PROGRESS_START, self._on_import_blocking),
                (Events.IMPORT_IN_PROGRESS_END, self._on_import_unblocking),
            ],
        )

        self._case = case
        self._is_edit = case is not None

        # Optimistic Locking — save version when form opens
        self._original_version: int | None = (
            case['version'] if self._is_edit else None
        )

        # UI element references
        self._entries: dict[str, QLineEdit | QTextEdit | QCheckBox | QComboBox] = {}
        self._na_cb: QCheckBox | None = None
        self._status_combo: QComboBox | None = None
        self._statuses: list[dict] = []
        self._saving: bool = False
        self._is_dirty: bool = False
        self._save_btn: QPushButton | None = None

        # Logo
        self._logo_pending_path: str | None = None
        self._logo_label: QLabel | None = None

        # F-019 (2026-04-24): the legacy named attachment pickers
        # (``receipts_certificates``, ``ip_office_extract``) were removed
        # together with their physical columns in the v24 canonical
        # reset. Generic per-case attachments continue to flow through
        # ``_pending_files`` below.

        # Attachments
        self._pending_files: list[str] = []
        self._existing_files: list[str] = []
        self._files_list_layout: QVBoxLayout | None = None

        # ── Window setup ──
        if self._is_edit:
            tm_col_name = column_meta_db.get_column_for_role('trademark_name') or 'mark_text'
            self.setWindowTitle(f"Edit Case: {case.get(tm_col_name, '')}")
        else:
            self.setWindowTitle('Add New Case')

        self.resize(700, 750)
        self.setMinimumSize(600, 620)

        self._build_ui()

        if self._is_edit:
            self._populate_fields()

        # Bind dirty tracking AFTER populating fields to avoid false positives
        self._bind_dirty_tracking()

        # Set explicit tab order for form fields
        self._setup_tab_order()

        # Ctrl+S — Save shortcut
        QShortcut(QKeySequence('Ctrl+S'), self).activated.connect(self._on_save)

    # ── Build UI ──────────────────────────────────────────────────────

    def _build_ui(self) -> None:
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(
            theme.PAD_WINDOW, theme.PAD_WINDOW, theme.PAD_WINDOW, 14)

        # Scrollable frame
        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setStyleSheet(
            f'QScrollArea {{ background-color: {theme.BG_PRIMARY}; border: none; }}')
        scroll_content = QWidget()
        scroll_layout = QVBoxLayout(scroll_content)
        scroll_layout.setContentsMargins(0, 0, 0, 0)
        scroll_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        scroll_area.setWidget(scroll_content)

        # Load statuses for dropdown
        self._statuses = status_db.get_all()

        # Build fields dynamically
        self._form_fields = _build_form_fields()
        tm_col = column_meta_db.get_column_for_role('trademark_name')

        # Single card with all fields
        card = QFrame()
        card.setStyleSheet(theme.card_style())
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(
            theme.PAD_CARD_X, theme.PAD_CARD_Y, theme.PAD_CARD_X, theme.PAD_CARD_Y)

        title_lbl = QLabel('Case Details')
        title_lbl.setStyleSheet(theme.section_title_style())
        card_layout.addWidget(title_lbl)

        for field_name, label, widget_type, justify in self._form_fields:
            self._build_field(card_layout, field_name, label, widget_type, justify)

            # Add logo picker after the trademark name field
            if field_name == tm_col:
                self._build_logo_picker(card_layout)

        scroll_layout.addWidget(card)

        # Attachments card
        self._build_attachments_card(scroll_layout)

        main_layout.addWidget(scroll_area, 1)

        # Bottom button bar
        btn_bar = QWidget()
        btn_layout = QHBoxLayout(btn_bar)
        btn_layout.setContentsMargins(0, 0, 0, 0)

        save_text = 'Save Edit' if self._is_edit else '+ Add'
        self._save_btn = QPushButton(save_text)
        self._save_btn.setAccessibleName('Save case')
        self._save_btn.setStyleSheet(theme.success_btn_style())
        self._save_btn.setFixedWidth(theme.BTN_WIDTH_MD)
        self._save_btn.clicked.connect(self._on_save)
        btn_layout.addWidget(self._save_btn)

        btn_layout.addStretch()

        cancel_btn = QPushButton('Cancel')
        cancel_btn.setAccessibleName('Cancel and close')
        cancel_btn.setStyleSheet(theme.secondary_btn_style())
        cancel_btn.setFixedWidth(theme.BTN_WIDTH_SM)
        cancel_btn.clicked.connect(self.close)
        btn_layout.addWidget(cancel_btn)

        main_layout.addWidget(btn_bar)

        # Ensure exp_date field state matches initial checkbox state
        self._on_exp_date_na_toggle()

    def _build_field(self, parent_layout: QVBoxLayout, field_name: str,
                     label: str, widget_type: str, justify: str | None) -> None:
        """Build a single UI element inside a card."""

        if widget_type == 'checkbox':
            self._na_cb = QCheckBox(label)
            self._na_cb.setChecked(False)
            self._na_cb.setStyleSheet(
                f"color: {theme.TEXT_PRIMARY}; font: 12pt 'Segoe UI';")
            self._na_cb.stateChanged.connect(self._on_exp_date_na_toggle)
            parent_layout.addWidget(self._na_cb)
            self._entries[field_name] = self._na_cb

        elif widget_type == 'dropdown':
            lbl = QLabel(label)
            lbl.setStyleSheet(
                f"color: {theme.TEXT_SECONDARY}; font: 12pt 'Segoe UI';")
            parent_layout.addWidget(lbl)

            status_names = [s['name'] for s in self._statuses]
            self._status_combo = QComboBox()
            self._status_combo.addItems([_STATUS_PLACEHOLDER] + status_names)
            self._status_combo.setMinimumWidth(260)
            self._status_combo.setMaximumWidth(500)
            parent_layout.addWidget(self._status_combo)
            self._entries[field_name] = self._status_combo

        else:
            # entry (regular or date)
            lbl = QLabel(label)
            lbl.setStyleSheet(
                f"color: {theme.TEXT_SECONDARY}; font: 12pt 'Segoe UI';")
            parent_layout.addWidget(lbl)

            if widget_type == 'entry':  # All text entries get expand button
                entry_row = QWidget()
                entry_row_layout = QHBoxLayout(entry_row)
                entry_row_layout.setContentsMargins(0, 0, 0, 0)

                entry = QLineEdit()
                entry.setMaxLength(_DEFAULT_MAX_LENGTH)
                entry.setStyleSheet(theme.entry_style())
                entry.setMinimumWidth(260)
                entry.setMaximumWidth(500)
                entry_row_layout.addWidget(entry)

                expand_btn = QPushButton('...')
                expand_btn.setFixedSize(theme.ICON_BTN_SIZE, theme.ENTRY_HEIGHT)
                expand_btn.setStyleSheet(theme.secondary_btn_style())
                expand_btn.setToolTip('Edit in a larger text box (multi-line)')
                expand_btn.setAccessibleName('Expand field')
                expand_btn.clicked.connect(
                    lambda checked, e=entry, l=label: self._on_expand_field(e, l))
                entry_row_layout.addWidget(expand_btn)
                entry_row_layout.addStretch()

                parent_layout.addWidget(entry_row)
            else:
                entry = QLineEdit()
                entry.setStyleSheet(theme.entry_style())
                entry.setMinimumWidth(260)
                entry.setMaximumWidth(500)
                entry.setPlaceholderText('YYYY-MM-DD')
                # Inline date validation on focus lost
                entry.editingFinished.connect(
                    lambda e=entry, l=label: self._on_date_field_blur(e, l))
                parent_layout.addWidget(entry)

            if justify == 'right':
                entry.setAlignment(Qt.AlignmentFlag.AlignRight)

            self._entries[field_name] = entry

    # ── Logo picker ────────────────────────────────────────────────────────

    _IMAGE_TYPES = 'Images (*.png *.jpg *.jpeg *.bmp *.gif *.tiff *.webp);;All Files (*.*)'

    def _build_logo_picker(self, parent_layout: QVBoxLayout) -> None:
        lbl = QLabel('Logo')
        lbl.setStyleSheet(
            f"color: {theme.TEXT_SECONDARY}; font: 12pt 'Segoe UI';")
        parent_layout.addWidget(lbl)

        row = QWidget()
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)

        choose_btn = QPushButton('Choose Image')
        choose_btn.setStyleSheet(theme.primary_btn_style())
        choose_btn.setFixedWidth(130)
        choose_btn.setToolTip('Select a logo image for this case')
        choose_btn.setAccessibleName('Choose logo image')
        choose_btn.clicked.connect(self._on_choose_logo)
        row_layout.addWidget(choose_btn)

        current_text = 'No logo selected'
        if self._is_edit:
            existing = file_manager.get_logo_path(self._case['id'])
            if existing:
                current_text = existing.name

        self._logo_label = QLabel(current_text)
        self._logo_label.setStyleSheet(
            f"color: {theme.TEXT_PRIMARY}; font: 12pt 'Segoe UI';")
        row_layout.addWidget(self._logo_label, 1)

        parent_layout.addWidget(row)

    def _on_choose_logo(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self, 'Select Logo Image', '', self._IMAGE_TYPES)
        if not file_path:
            return
        self._logo_pending_path = file_path
        name = Path(file_path).name
        if self._logo_label:
            self._logo_label.setText(name)

    # ── Document attachment pickers ──

    _FILE_TYPES = (
        'All Supported (*.pdf *.doc *.docx *.xls *.xlsx *.png *.jpg *.jpeg *.bmp *.gif *.tiff);;'
        'PDF (*.pdf);;Word (*.doc *.docx);;Excel (*.xls *.xlsx);;'
        'Images (*.png *.jpg *.jpeg *.bmp *.gif *.tiff);;All Files (*.*)'
    )

    # F-019 (2026-04-24): ``_build_attachment_picker`` +
    # ``_on_choose_attachment`` + ``_on_clear_attachment`` removed.
    # They backed two named pickers whose target columns
    # (``receipts_certificates``, ``ip_office_extract``) no longer exist
    # post-v24. The generic Attachments card below handles per-case
    # files without carrying dedicated columns.

    # ── Attachments UI ──────────────────────────────────────────────────────

    def _build_attachments_card(self, parent_layout: QVBoxLayout) -> None:
        card = QFrame()
        card.setStyleSheet(theme.card_style())
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(
            theme.PAD_CARD_X, theme.PAD_CARD_Y, theme.PAD_CARD_X, theme.PAD_CARD_Y)

        title = QLabel('Attachments')
        title.setStyleSheet(theme.section_title_style())
        card_layout.addWidget(title)

        # Button row
        btn_row = QWidget()
        btn_row_layout = QHBoxLayout(btn_row)
        btn_row_layout.setContentsMargins(0, 0, 0, 0)

        add_btn = QPushButton('+ Add Files')
        add_btn.setStyleSheet(theme.primary_btn_style())
        add_btn.setFixedWidth(120)
        add_btn.clicked.connect(self._on_add_files)
        btn_row_layout.addWidget(add_btn)

        if self._is_edit:
            open_btn = QPushButton('Open Folder')
            open_btn.setStyleSheet(theme.secondary_btn_style())
            open_btn.setFixedWidth(120)
            open_btn.clicked.connect(self._on_open_case_folder)
            btn_row_layout.addWidget(open_btn)

        btn_row_layout.addStretch()
        card_layout.addWidget(btn_row)

        # File list container
        files_container = QWidget()
        self._files_list_layout = QVBoxLayout(files_container)
        self._files_list_layout.setContentsMargins(0, 0, 0, 0)
        card_layout.addWidget(files_container)

        # Load existing files in edit mode
        if self._is_edit:
            self._existing_files = [
                str(f) for f in file_manager.list_files(self._case['id'])
            ]

        self._refresh_file_list()
        parent_layout.addWidget(card)

    def _on_add_files(self) -> None:
        file_paths, _ = QFileDialog.getOpenFileNames(
            self, 'Select files to attach', '', self._FILE_TYPES)
        if not file_paths:
            return
        # RT-3: enforce ``_MAX_FILES_PER_CASE`` at the UI level so a user
        # who picks thousands of files in the file dialog does not
        # explode the in-memory pending list (which would later show a
        # massive error modal listing every rejected file when
        # ``file_manager.copy_files`` finally trims it). Reject extra
        # picks up front and tell the user how many slots remain.
        max_files = file_manager._MAX_FILES_PER_CASE
        existing_count = len(self._existing_files) + len(self._pending_files)
        remaining_slots = max(0, max_files - existing_count)

        if remaining_slots <= 0:
            QMessageBox.warning(
                self, 'File Limit Reached',
                f'This case already has the maximum {max_files} attachments. '
                f'Remove an existing file before adding more.',
            )
            return

        new_paths = [fp for fp in file_paths if fp not in self._pending_files]
        accepted = new_paths[:remaining_slots]
        rejected = len(new_paths) - len(accepted)

        for fp in accepted:
            self._pending_files.append(fp)

        if rejected > 0:
            QMessageBox.warning(
                self, 'File Limit Reached',
                f'Only {len(accepted)} of the {len(new_paths)} selected '
                f'file(s) were added — the {max_files}-file per-case limit '
                f'leaves no room for the remaining {rejected}.',
            )
        self._refresh_file_list()

    def _on_open_case_folder(self) -> None:
        if self._is_edit:
            file_manager.open_case_folder(self._case['id'])

    def _on_remove_pending(self, path: str) -> None:
        if path in self._pending_files:
            self._pending_files.remove(path)
            self._refresh_file_list()

    def _refresh_file_list(self) -> None:
        if self._files_list_layout is None:
            return

        # Clear current list
        while self._files_list_layout.count():
            item = self._files_list_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        has_files = bool(self._existing_files or self._pending_files)

        if not has_files:
            lbl = QLabel('No files attached.')
            lbl.setStyleSheet(
                f"color: {theme.TEXT_SECONDARY}; font: 12pt 'Segoe UI';")
            self._files_list_layout.addWidget(lbl)
            return

        for fp in self._existing_files:
            name = Path(fp).name
            row = QWidget()
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 1, 0, 1)
            name_lbl = QLabel(f'  {name}')
            name_lbl.setStyleSheet(
                f"color: {theme.TEXT_PRIMARY}; font: 12pt 'Segoe UI';")
            row_layout.addWidget(name_lbl, 1)
            saved_lbl = QLabel('(saved)')
            saved_lbl.setStyleSheet(
                f"color: {theme.TEXT_SECONDARY}; font: 11pt 'Segoe UI';")
            row_layout.addWidget(saved_lbl)
            self._files_list_layout.addWidget(row)

        for fp in self._pending_files:
            name = Path(fp).name
            row = QWidget()
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 1, 0, 1)
            name_lbl = QLabel(f'  {name}')
            name_lbl.setStyleSheet(
                f"color: {theme.TEXT_PRIMARY}; font: 12pt 'Segoe UI';")
            row_layout.addWidget(name_lbl, 1)
            new_lbl = QLabel('(new)')
            new_lbl.setStyleSheet(
                f"color: {theme.BTN_SUCCESS}; font: 11pt 'Segoe UI';")
            row_layout.addWidget(new_lbl)
            remove_btn = QPushButton('✕')
            remove_btn.setFixedSize(theme.ICON_BTN_SIZE, theme.ICON_BTN_SIZE)
            remove_btn.setStyleSheet(theme.danger_btn_style())
            remove_btn.setToolTip('Remove this file')
            remove_btn.setAccessibleName('Remove file')
            remove_btn.clicked.connect(
                lambda checked, p=fp: self._on_remove_pending(p))
            row_layout.addWidget(remove_btn)
            self._files_list_layout.addWidget(row)

    # ── Populate fields in edit mode ─────────────────────────────────────────

    def _populate_fields(self) -> None:
        if not self._case:
            return

        for field_name, _, widget_type, _ in self._form_fields:
            value = self._case.get(field_name)
            widget = self._entries.get(field_name)

            if widget is None:
                continue

            if widget_type == 'checkbox':
                self._na_cb.setChecked(bool(value))
                self._on_exp_date_na_toggle()

            elif widget_type == 'dropdown':
                status_name = self._get_status_name(value)
                if status_name and self._status_combo:
                    idx = self._status_combo.findText(status_name)
                    if idx >= 0:
                        self._status_combo.setCurrentIndex(idx)

            else:
                # entry / date
                if value is not None and isinstance(widget, QLineEdit):
                    widget.setText(str(value))

    # ── Collect and validate fields ─────────────────────────────────────────

    def _collect_fields(self) -> dict:
        fields: dict = {}

        deadline_col = column_meta_db.get_column_for_role('deadline')

        for field_name, _, widget_type, _ in self._form_fields:
            widget = self._entries.get(field_name)
            if widget is None:
                continue

            if widget_type == 'checkbox':
                fields['exp_date_is_na'] = int(self._na_cb.isChecked())

            elif widget_type == 'dropdown':
                status_name = self._status_combo.currentText() if self._status_combo else ''
                fields['status_id'] = self._get_status_id(status_name)

            else:
                # entry / date
                raw = widget.text().strip() if isinstance(widget, QLineEdit) else ''

                if field_name == deadline_col and fields.get('exp_date_is_na'):
                    fields[field_name] = None
                else:
                    fields[field_name] = raw or None

        self._validate_fields(fields)
        return fields

    def _validate_fields(self, fields: dict) -> None:
        tm_col = column_meta_db.get_column_for_role('trademark_name')
        deadline_col = column_meta_db.get_column_for_role('deadline')

        # Required: trademark name
        if tm_col and not fields.get(tm_col):
            raise ValueError('The trademark name field is required.')

        # Required: status
        if self._status_combo and self._status_combo.currentText() == _STATUS_PLACEHOLDER:
            raise ValueError('Please select a Status for this case.')

        # Required: deadline (unless N/A)
        if deadline_col and not fields.get('exp_date_is_na') and not fields.get(deadline_col):
            raise ValueError(
                'The deadline field is required.\n'
                'If there is no expiry date, please enable "No Exp. Date (N/A)".'
            )

        if deadline_col and fields.get('exp_date_is_na') and fields.get(deadline_col):
            fields[deadline_col] = None

        # Max length check for all text fields
        for field_name, label, widget_type, _ in self._form_fields:
            if widget_type not in ('entry',):
                continue
            val = fields.get(field_name)
            if val and len(str(val)) > _DEFAULT_MAX_LENGTH:
                raise ValueError(
                    f'"{label.rstrip(" *")}" is too long ({len(str(val)):,} characters).\n'
                    f'Maximum allowed: {_DEFAULT_MAX_LENGTH:,} characters.'
                )

        # CR-1: STRICT deadline validation. Previously the deadline field
        # fell through ``normalize_deadline_field`` (best-effort) and any
        # unparseable string was silently persisted, causing the case to
        # be classified ``N/A`` forever and never trigger an alert. We
        # now reject the value here so the user can either fix it or
        # mark the case as N/A via the dialog in ``_on_save``.
        if (deadline_col and not fields.get('exp_date_is_na')
                and fields.get(deadline_col)):
            try:
                parsed = validate_deadline_value(fields[deadline_col])
            except ImportValidationError:
                # Re-raise verbatim — _on_save catches this and shows the
                # "Invalid date" choice dialog (Mark as N/A vs Fix it).
                raise
            if parsed is not None:
                # Pre-normalize to ISO so cases_db sees a clean value and
                # the SQL fast path applies.
                fields[deadline_col] = parsed.isoformat()

        # Validate ANY OTHER date-typed fields (not the primary deadline,
        # which was already strictly validated above).
        date_fields = [
            f[0] for f in self._form_fields
            if f[2] == 'date' and f[0] != deadline_col
        ]
        for date_field in date_fields:
            val = fields.get(date_field)
            if val:
                try:
                    to_date(val, 0)
                except Exception:
                    raise ValueError(
                        f'The date "{val}" is invalid.\n'
                        'Required format: YYYY-MM-DD'
                    )

    # ── Save ─────────────────────────────────────────────────────────────

    def _reset_save_button(self) -> None:
        """Re-enable the Save button and restore its original label."""
        save_text = 'Save Edit' if self._is_edit else '+ Add'
        if self._save_btn is not None:
            self._save_btn.setEnabled(True)
            self._save_btn.setText(save_text)
        self._saving = False
        # F-010 fix: clear the auto-N/A flag on any save failure so a
        # subsequent manual save cannot silently inherit the N/A override
        # from a previous failed attempt.
        self._na_was_auto_set = False

    # R8-14 / R8-6: Save button gating for disconnect + import-in-progress.
    def _on_server_unreachable(self, _data=None) -> None:
        if self._save_btn is not None:
            self._save_btn.setEnabled(False)
            self._save_btn.setText('Reconnecting…')
            self._save_btn.setToolTip('غير متصل بالخادم — سيُعاد التفعيل عند عودة الاتصال.')

    def _on_server_reconnected(self, _data=None) -> None:
        if not self._saving:
            self._reset_save_button()
            if self._save_btn is not None:
                self._save_btn.setToolTip('')

    def _on_import_blocking(self, _data=None) -> None:
        if self._save_btn is not None:
            self._save_btn.setEnabled(False)
            self._save_btn.setToolTip('عملية استيراد قيد التنفيذ — الحفظ معطّل مؤقتاً.')

    def _on_import_unblocking(self, _data=None) -> None:
        if not self._saving:
            self._reset_save_button()
            if self._save_btn is not None:
                self._save_btn.setToolTip('')

    def _prompt_invalid_deadline(self, raw_value: str, error_msg: str) -> bool:
        """CR-1: Show the user a choice when the entered deadline cannot be parsed.

        Returns True if the user chose to mark the case as N/A (the form
        state has been mutated to reflect that). Returns False if the user
        chose to fix the value (the form is left untouched and focus is
        restored to the deadline field).
        """
        deadline_col = column_meta_db.get_column_for_role('deadline')

        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle('Invalid Deadline')
        box.setText(
            f'The deadline value "{raw_value}" could not be understood as a date.'
        )
        box.setInformativeText(
            f'{error_msg}\n\n'
            'Choose how to proceed:\n'
            '  • Fix the value — return to the form and correct it.\n'
            '  • Mark as N/A — save the case with no expiry date '
            '(no deadline alerts will fire for it).'
        )
        fix_btn = box.addButton('Fix the value', QMessageBox.ButtonRole.RejectRole)
        na_btn = box.addButton('Mark as N/A', QMessageBox.ButtonRole.AcceptRole)
        box.setDefaultButton(fix_btn)
        box.exec()

        if box.clickedButton() is na_btn:
            # Flip the N/A checkbox so the next save attempt persists the
            # case correctly. _on_exp_date_na_toggle clears the field too.
            if self._na_cb is not None:
                self._na_cb.setChecked(True)
            return True

        # User chose to fix — restore focus to the deadline entry.
        if deadline_col:
            widget = self._entries.get(deadline_col)
            if isinstance(widget, QLineEdit):
                widget.setFocus()
                widget.selectAll()
        return False

    def _on_save(self) -> None:
        if self._saving:
            return
        self._saving = True

        if self._save_btn is not None:
            self._save_btn.setEnabled(False)
            self._save_btn.setText('Saving...')

        try:
            self._on_save_inner()
        finally:
            # F-011 audit fix: always reset _saving so the button cannot
            # become permanently disabled after a failed recursive save.
            self._saving = False

    def _on_save_inner(self) -> None:
        """Inner save logic, separated so _on_save can guarantee _saving reset."""
        try:
            fields = self._collect_fields()
        except ImportValidationError as exc:
            # CR-1: deadline could not be parsed. Offer the user a choice
            # rather than silently persisting an unparseable string.
            deadline_col = column_meta_db.get_column_for_role('deadline')
            raw_value = ''
            if deadline_col:
                widget = self._entries.get(deadline_col)
                if isinstance(widget, QLineEdit):
                    raw_value = widget.text().strip()
            chose_na = self._prompt_invalid_deadline(raw_value, str(exc))
            self._reset_save_button()
            if chose_na:
                # PU-8: mark that N/A was auto-set as a side-effect of
                # the invalid-date dialog so the recursive save can
                # confirm it explicitly with the user before persisting.
                self._na_was_auto_set = True
                self._on_save()
            return
        except ValueError as exc:
            QMessageBox.critical(self, 'Data Error', str(exc))
            self._reset_save_button()
            return

        # PU-8: When N/A was auto-toggled by the invalid-deadline dialog
        # and the recursive save reached this point, surface the side
        # effect explicitly. Without this confirmation, a *secondary*
        # validation failure (e.g. another date field) would silently
        # leave N/A enabled — the user would fix that other field, save
        # again, and the case would be persisted without any deadline
        # alerts even though they only meant to fix the secondary error.
        if getattr(self, '_na_was_auto_set', False):
            self._na_was_auto_set = False
            reply = QMessageBox.question(
                self, 'Confirm No Deadline',
                'You marked the deadline as "No Exp. Date" because the '
                'original value could not be parsed.\n\n'
                'This case will NOT trigger any deadline alerts.\n\n'
                'Save it as N/A?',
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                # Revert the N/A toggle so the user can fix the original
                # deadline value instead.
                if self._na_cb is not None:
                    self._na_cb.setChecked(False)
                self._reset_save_button()
                return

        try:
            if self._is_edit:
                self._save_edit(fields)
            else:
                self._save_new(fields)
            # UI-09 FIX (2026-04-17): drop the explicit ``_on_close()``.
            # ``self.close()`` dispatches ``closeEvent`` which calls
            # ``_on_close()`` via BaseWindow — calling it twice was only
            # harmless because of _should_pause/_subscriptions guards,
            # but it's noise and fragile against future refactors.
            self.close()

        except DatabaseError as exc:
            QMessageBox.critical(self, 'Save Error', str(exc))
            self._reset_save_button()
        except Exception:
            # ME-14: Never leak raw exception text to the user — it can
            # contain stack-trace fragments, file paths, or DB internals.
            # Log the full traceback and show a generic message instead.
            logger.exception('Unexpected error saving case')
            QMessageBox.critical(
                self, 'Unexpected Error',
                'Could not save the case due to an unexpected error.\n'
                'The technical details have been written to the application log.',
            )
            self._reset_save_button()

    # ── Save delegation to case_service ──────────────────────────────────
    #
    # CR-2 / CR-3 / HI-5: Until batch 3, _save_new and _save_edit owned the
    # full multi-step save dance (insert/update + file copy + history +
    # publish) AND the version threading for chained file updates. That
    # arrangement caused two real problems:
    #   * file warnings disappeared into logger.error and the user never
    #     learned which attachment failed to attach;
    #   * each iteration of the attachment loop reused a stale version
    #     variable and relied on cases_db.update_case's internal retry
    #     to recover, doubling DB traffic for every attachment.
    # The orchestration now lives in modules/case_service.py and the form
    # only has to (a) build a list of FileSpec, (b) call create_case /
    # update_case, and (c) surface the aggregated warnings.

    def _build_file_specs(self) -> list[FileSpec]:
        """Translate the form's pending state into FileSpec objects.

        ``None`` slots (untouched fields) are skipped by case_service so
        we can pass them through verbatim. ``''`` slots (the user
        explicitly cleared an attachment) become a "set this column to
        NULL" operation inside the service.
        """
        specs: list[FileSpec] = []
        if self._logo_pending_path is not None:
            specs.append(FileSpec(
                field_name='logo',
                src_path=self._logo_pending_path,
                kind='logo',
            ))
        # F-019 (2026-04-24): the legacy named-attachment loop over
        # ``_attachment_pending`` was removed together with the
        # associated UI pickers. Generic attachments flow through
        # ``_pending_files`` → ``general_files`` in case_service.
        return specs

    def _show_file_warnings(self, result: SaveResult) -> None:
        """Surface any non-fatal file warnings collected by the service.

        This replaces the old behavior where logo / attachment failures
        only landed in the application log. The user now sees exactly
        which file did not attach, while the case itself remains saved.
        """
        if not result.file_warnings:
            return
        QMessageBox.warning(
            self, 'Save Completed With Warnings',
            'The case was saved, but some file operations did not '
            'complete successfully:\n\n' +
            '\n'.join(f'  • {w}' for w in result.file_warnings),
        )

    def _save_new(self, fields: dict) -> None:
        result = case_service.create_case(
            fields=fields,
            file_specs=self._build_file_specs(),
            general_files=list(self._pending_files) or None,
        )
        self._show_file_warnings(result)

    def _save_edit(self, fields: dict) -> None:
        case_id = self._case['id']
        old_case = cases_db.get_case_by_id(case_id)
        if old_case is None:
            raise DatabaseError('Case not found — it may have been deleted.')

        result = case_service.update_case(
            case_id=case_id,
            fields=fields,
            original_version=self._original_version,
            file_specs=self._build_file_specs(),
            general_files=list(self._pending_files) or None,
            old_case=old_case,
        )
        self._show_file_warnings(result)

    # ── UI interactions ───────────────────────────────────────────────────────

    # PU-7: backup of the deadline text so toggling N/A on then off
    # restores the original value instead of leaving the field empty.
    _deadline_backup: str = ''

    def _on_exp_date_na_toggle(self, _state: int = 0) -> None:
        deadline_col = column_meta_db.get_column_for_role('deadline')
        if not deadline_col:
            return
        exp_date_widget = self._entries.get(deadline_col)
        if not isinstance(exp_date_widget, QLineEdit):
            return

        if self._na_cb and self._na_cb.isChecked():
            # PU-7: stash the current text so unchecking N/A can restore
            # it. Without this, a user who accidentally toggles N/A on
            # then off loses the deadline they had typed and gets an
            # empty required field with no way back.
            self._deadline_backup = exp_date_widget.text()
            exp_date_widget.clear()
            exp_date_widget.setEnabled(False)
        else:
            exp_date_widget.setEnabled(True)
            # PU-7: only restore when the field is currently empty so
            # we never overwrite text the user typed *after* unchecking.
            if not exp_date_widget.text() and self._deadline_backup:
                exp_date_widget.setText(self._deadline_backup)
            self._deadline_backup = ''

    def _on_date_field_blur(self, entry: QLineEdit, label: str) -> None:
        """Validate date fields inline when the field loses focus."""
        value = entry.text().strip()
        if not value:
            # Reset border to normal
            entry.setStyleSheet(theme.entry_style())
            return
        try:
            to_date(value, 0)
            # Valid — green border
            entry.setStyleSheet(
                theme.entry_style()
                + f' QLineEdit {{ border-color: {theme.STATUS_SUCCESS}; }}')
        except Exception:
            # Invalid — red border
            entry.setStyleSheet(
                theme.entry_style()
                + f' QLineEdit {{ border-color: {theme.STATUS_ERROR}; }}')

    # ── Expand field popup ──────────────────────────────────────────────

    def _on_expand_field(self, entry: QLineEdit, label: str) -> None:
        popup = QDialog(self)
        # UI-18 FIX (2026-04-17): set WA_DeleteOnClose so the QDialog's
        # C++ object is destroyed promptly on close instead of leaking
        # until Python GC gets around to collecting the wrapper. Every
        # expand-click previously accumulated one hidden QDialog for
        # the form's lifetime.
        popup.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        popup.setWindowTitle(f'Edit — {label}')
        popup.resize(550, 300)
        popup.setMinimumSize(400, 200)
        # Batch 09 / Snake.md 5.12: ApplicationModal blocks ALL input
        # from the parent (and from any event_bus-driven refresh that
        # mutates the form) while the popup is open. The previous
        # ``setModal(True)`` was only window-modal — events from
        # background threads (STATUSES_CHANGED / SETTINGS_CHANGED) could
        # still re-enter the form's slots via the Qt event loop,
        # repainting widgets underneath the popup and landing the Apply
        # click on whatever was repositioned beneath.
        popup.setWindowModality(Qt.WindowModality.ApplicationModal)

        layout = QVBoxLayout(popup)
        layout.setContentsMargins(
            theme.PAD_WINDOW, theme.PAD_WINDOW, theme.PAD_WINDOW, theme.PAD_WINDOW)

        # Header
        header = QLabel(label)
        header.setStyleSheet(
            f"color: {theme.TEXT_ACCENT}; font: bold 15pt 'Segoe UI';")
        layout.addWidget(header)

        # Textbox
        textbox = QTextEdit()
        textbox.setStyleSheet(
            f'QTextEdit {{ background-color: {theme.BG_INPUT}; color: {theme.TEXT_PRIMARY};'
            f' border: 1px solid {theme.BORDER_DEFAULT};'
            f' border-radius: {theme.ENTRY_CORNER}px;'
            f" font: 12pt 'Segoe UI'; }}")
        current = entry.text()
        if current:
            textbox.setPlainText(current)
        textbox.setFocus()
        layout.addWidget(textbox, 1)

        # Button bar
        btn_bar = QWidget()
        btn_layout = QHBoxLayout(btn_bar)
        btn_layout.setContentsMargins(0, 0, 0, 0)

        was_enabled = entry.isEnabled()

        def _apply() -> None:
            new_text = textbox.toPlainText().strip()
            entry.setEnabled(True)
            entry.clear()
            if new_text:
                entry.setText(new_text)
            entry.setEnabled(was_enabled)
            self._mark_dirty()
            popup.accept()

        apply_btn = QPushButton('Apply')
        apply_btn.setStyleSheet(theme.success_btn_style())
        apply_btn.setFixedWidth(theme.BTN_WIDTH_MD)
        apply_btn.clicked.connect(_apply)
        btn_layout.addWidget(apply_btn)

        btn_layout.addStretch()

        cancel_btn = QPushButton('Cancel')
        cancel_btn.setStyleSheet(theme.secondary_btn_style())
        cancel_btn.setFixedWidth(theme.BTN_WIDTH_SM)
        cancel_btn.clicked.connect(popup.reject)
        btn_layout.addWidget(cancel_btn)

        layout.addWidget(btn_bar)

        # Keyboard shortcuts
        QShortcut(QKeySequence('Ctrl+Return'), popup).activated.connect(_apply)
        QShortcut(QKeySequence('Escape'), popup).activated.connect(popup.reject)

        popup.exec()

    # ── Dirty tracking (unsaved changes) ─────────────────────────────────

    def _bind_dirty_tracking(self) -> None:
        for field_name, _, widget_type, _ in self._form_fields:
            widget = self._entries.get(field_name)
            if widget is None:
                continue

            if widget_type == 'checkbox':
                widget.stateChanged.connect(lambda *_a: self._mark_dirty())

            elif widget_type == 'dropdown':
                if self._status_combo is not None:
                    self._status_combo.currentTextChanged.connect(
                        lambda *_a: self._mark_dirty())

            else:
                if isinstance(widget, QLineEdit):
                    widget.textChanged.connect(lambda *_a: self._mark_dirty())

    def _mark_dirty(self) -> None:
        self._is_dirty = True

    def _has_unsaved_changes(self) -> bool:
        if self._is_dirty:
            return True
        if self._logo_pending_path:
            return True
        if self._pending_files:
            return True
        return False

    def _on_close(self) -> None:
        super()._on_close()

    def closeEvent(self, event) -> None:
        """Override to handle unsaved changes check before close."""
        if self._has_unsaved_changes() and not self._saving:
            # Batch 09 / Snake.md 5.5: explicit Yes | No, default=No.
            # Pressing Enter on the dialog KEEPS the edits now instead
            # of discarding them (the previous default varied by Qt
            # platform plugin).
            reply = QMessageBox.question(
                self, 'Unsaved Changes',
                'You have unsaved changes.\n\n'
                'Are you sure you want to close without saving?',
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
        super().closeEvent(event)

    # ── Update status dropdown ──────────────────────────────────────────

    def _on_settings_changed(self, data: object = None) -> None:
        self._reload_status_options()

    def _reload_status_options(self) -> None:
        self._statuses = status_db.get_all()
        names = [s['name'] for s in self._statuses]
        choices = [_STATUS_PLACEHOLDER] + names if names else [_STATUS_PLACEHOLDER]
        if self._status_combo:
            current = self._status_combo.currentText()
            self._status_combo.clear()
            self._status_combo.addItems(choices)
            idx = self._status_combo.findText(current)
            if idx >= 0:
                self._status_combo.setCurrentIndex(idx)

    # ── Tab order ──────────────────────────────────────────────────────────

    def _setup_tab_order(self) -> None:
        """Set explicit tab order for form fields to ensure logical navigation."""
        widgets = []
        for field_name, _, widget_type, _ in self._form_fields:
            widget = self._entries.get(field_name)
            if widget is not None:
                widgets.append(widget)
        if self._save_btn:
            widgets.append(self._save_btn)
        for i in range(len(widgets) - 1):
            self.setTabOrder(widgets[i], widgets[i + 1])

    # ── Helper functions ──────────────────────────────────────────────────────

    def _get_status_name(self, status_id: int | None) -> str | None:
        if status_id is None:
            return None
        for s in self._statuses:
            if s['id'] == status_id:
                return s['name']
        return None

    def _get_status_id(self, status_name: str) -> int | None:
        if not status_name:
            return None
        for s in self._statuses:
            if s['name'] == status_name:
                return s['id']
        return None
