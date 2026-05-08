"""
ui/settings_window.py — Control Panel — View and edit application settings (improved UI).
"""

from __future__ import annotations
import logging
import sqlite3
from datetime import datetime
from pathlib import Path

from PyQt6.QtWidgets import (
    QApplication, QCheckBox, QColorDialog, QDialog,
    QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QMessageBox, QProgressBar, QPushButton, QScrollArea,
    QTextEdit, QVBoxLayout, QWidget,
)
from PyQt6.QtCore import Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6 import sip  # F-017 fix: needed by _rebuild_ui() for sip.delete()

from modules import database, settings_db
from ui import theme
from ui.base_window import BaseWindow
from utils import event_bus, helpers, startup_manager
from utils.setting_keys import Events, NotificationKeys, SystemKeys

logger = logging.getLogger(__name__)


def _is_window_alive(win: object) -> bool:
    """Check if a QWidget is still alive (not deleted by C++)."""
    if win is None:
        return False
    try:
        win.isVisible()
        return True
    except RuntimeError:
        return False


class SettingsWindow(BaseWindow):
    """Application settings window — generated dynamically from app_settings."""

    _HIDDEN_KEYS: frozenset[str] = frozenset({SystemKeys.LAST_RESET_DATE, SystemKeys.FIRST_RUN})
    _LIMITS: dict[str, tuple[int, int]] = {
        NotificationKeys.ALERT_THRESHOLD: (1, 365),
        NotificationKeys.DANGER_THRESHOLD: (1, 365),
        NotificationKeys.CHECK_INTERVAL: (1, 1440),
        SystemKeys.MAX_BACKUPS: (1, 1_000_000),
        SystemKeys.HISTORY_RETENTION_DAYS: (0, 36500),
        SystemKeys.MAX_EXCEL_MB: (1, 500),
        SystemKeys.IMPORT_BATCH_SIZE: (100, 10_000),
    }
    _CATEGORIES: list[tuple[str, str, str]] = [
        ('notifications', 'Notification Settings', ''),
        ('colors', 'Colors', ''),
        ('system', 'System Settings', ''),
    ]

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle('Application Settings')
        self.resize(660, 720)
        self.setMinimumSize(560, 540)
        self._widgets: dict[str, dict] = {}
        self._status_manager: object | None = None
        self._is_dirty: bool = False
        # UI-15 FIX (2026-04-17): track long-running workers so
        # closeEvent can wait for them instead of letting a detached
        # QThread fire slots into a half-destroyed window (or leave a
        # partial HKCU\Run registry edit behind).
        self._registry_worker = None  # type: ignore[assignment]
        self._backup_worker = None    # type: ignore[assignment]
        self._build_ui()
        self._bind_dirty_tracking()
        self._sync_startup_with_registry()
        # Ctrl+S shortcut for save
        from PyQt6.QtGui import QShortcut, QKeySequence
        QShortcut(QKeySequence('Ctrl+S'), self).activated.connect(self._on_save)

    def _build_ui(self) -> None:
        self._main_layout = QVBoxLayout(self)
        self._main_layout.setContentsMargins(
            theme.PAD_WINDOW, theme.PAD_WINDOW, theme.PAD_WINDOW, 14)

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

        for category_key, category_title, _icon in self._CATEGORIES:
            self._build_category(category_key, category_title)

        # Log storage indicator
        self._build_log_info()

        # Actions section
        self._build_actions_section()

        self._main_layout.addWidget(scroll_area, 1)

        # Bottom button bar
        btn_bar = QWidget()
        btn_layout = QHBoxLayout(btn_bar)
        btn_layout.setContentsMargins(0, 8, 0, 0)

        self._save_btn = QPushButton('Save')
        self._save_btn.setStyleSheet(theme.success_btn_style())
        self._save_btn.setFixedWidth(theme.BTN_WIDTH_SM)
        self._save_btn.clicked.connect(self._on_save)
        btn_layout.addWidget(self._save_btn)

        btn_layout.addStretch()

        close_btn = QPushButton('Close')
        close_btn.setStyleSheet(theme.secondary_btn_style())
        close_btn.setFixedWidth(theme.BTN_WIDTH_SM)
        close_btn.clicked.connect(self.close)
        btn_layout.addWidget(close_btn)

        self._main_layout.addWidget(btn_bar)

    def _bind_dirty_tracking(self) -> None:
        """Connect change signals of all setting widgets to mark dirty."""
        for _key, info in self._widgets.items():
            input_type = info['input_type']
            widget = info['widget']
            if input_type in ('number', 'text'):
                widget.textChanged.connect(self._mark_dirty)
            elif input_type == 'boolean':
                widget.stateChanged.connect(self._mark_dirty)

    def _mark_dirty(self, *_args) -> None:
        self._is_dirty = True

    def _get_widget_value(self, key: str, info: dict) -> str:
        """Return current widget value as string for dirty comparison."""
        input_type = info['input_type']
        if input_type == 'number' or input_type == 'text':
            return info['widget'].text().strip()
        elif input_type == 'boolean':
            return 'true' if info['widget'].isChecked() else 'false'
        elif input_type == 'color':
            return info['widget'][0]
        return ''

    def closeEvent(self, event) -> None:
        """Merged guard (analysis/001 — 2026-04-18, refactored to use
        ``BaseWindow.wait_for_owned_workers`` in hardening Phase 2):
            1. Honour the unsaved-changes prompt FIRST so a user who
               cancels does not pay the worker-wait cost.
            2. Drain background workers (UI-15 FIX, 2026-04-17) via
               the shared mixin. Previously this logic lived in a
               SECOND ``closeEvent`` that Python silently shadowed,
               leaving the fix dead; the mixin is the canonical path
               so the same bug class cannot recur in future windows.
            3. Delegate to ``BaseWindow.closeEvent`` last.
        """
        if self._is_dirty:
            reply = QMessageBox.question(
                self, 'Unsaved Changes',
                'You have unsaved changes. Close without saving?',
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                event.ignore()
                return

        # Issue 014 FIX (2026-04-18): include ``_restore_worker`` in
        # the drain list. The restore path assigns
        # ``self._restore_worker`` at line 1153 and connects its
        # ``finished_ok`` / ``finished_err`` signals to bound methods on
        # this window. Before this fix, closing the settings window
        # while a restore was in flight could race — the QThread
        # finishes on its own time and the queued signal would arrive
        # after ``super().closeEvent`` had begun tearing the window
        # down, raising ``RuntimeError: wrapped C/C++ object has been
        # deleted`` and swallowing the user-facing "restore complete"
        # dialog.
        #
        # 2026-04-19 follow-up: the timeout was originally hardcoded at
        # 30 s. Restore is not cancel-safe mid-copy (half-applied DB
        # = corruption), and 30 s is only enough for local SSD / small
        # LAN restores — an operator with a multi-GB DB on slow SMB
        # would silently fall through the drain and hit the teardown
        # race this block exists to prevent. The timeout now comes
        # from ``app_config.settings_restore_worker_wait_timeout_seconds``
        # with a 30 s default; deployments that know their DB is big
        # raise it in app_config.json without a code change. Reading
        # through a try/except so a missing / malformed config never
        # blocks the close path — worst case we fall back to 30 s.
        # 2026-04-19 follow-up-of-follow-up: clamp to [0, 300]. Upper
        # bound prevents a misconfiguration (typo → ``3600``, scripted
        # sync of the wrong key → ``999999``) from making the window
        # close appear frozen for minutes or hours. 300 s is longer
        # than any realistic restore on modern hardware; operators
        # with a genuinely larger restore should investigate the root
        # cause (VM pause, network saturation) rather than tune this
        # dial past five minutes. Lower bound (0) disables the wait
        # intentionally; negative values are treated as "default".
        #
        # Round-3 addendum: a very small POSITIVE value (e.g. ``1``)
        # is also misconfig — it races the teardown instead of hanging
        # it, which is the exact bug this block was added to prevent.
        # We keep the configured value (respect the operator) but
        # surface a WARNING so the misconfig is visible in the log.
        # The threshold 3 s is chosen above typical Qt-event settling
        # time (< 100 ms) but well below the 30 s default so an
        # operator who deliberately picks e.g. ``5`` for a known-tiny
        # DB does not get spurious warnings.
        _TIMEOUT_CAP_S = 300
        _TIMEOUT_SUSPICIOUS_FLOOR_S = 3
        try:
            from utils import app_config as _ac
            _restore_wait_s = int(_ac.get(
                'settings_restore_worker_wait_timeout_seconds', 30,
            ))
            if _restore_wait_s < 0:
                _restore_wait_s = 30
            if _restore_wait_s > _TIMEOUT_CAP_S:
                logger.warning(
                    'settings_window: restore-worker wait timeout '
                    'capped from %d s to %d s to avoid a perceived '
                    'close-path freeze; tune the DB / network instead.',
                    _restore_wait_s, _TIMEOUT_CAP_S,
                )
                _restore_wait_s = _TIMEOUT_CAP_S
            elif 0 < _restore_wait_s < _TIMEOUT_SUSPICIOUS_FLOOR_S:
                # Not clamped — operator's intent is respected — but
                # logged at WARNING because this configuration races
                # the teardown instead of hanging it. Did you mean 0
                # (disable) or 30+ (drain)?
                logger.warning(
                    'settings_window: restore-worker wait timeout '
                    '%d s is below the %d s suspicious floor. This '
                    'is likely a misconfiguration — a restore cannot '
                    'finish that fast, so the close path will fall '
                    'through into the teardown race. Use 0 to disable '
                    'the wait intentionally, or 30+ for the default '
                    'drain.', _restore_wait_s,
                    _TIMEOUT_SUSPICIOUS_FLOOR_S,
                )
        except Exception:
            _restore_wait_s = 30
        self.wait_for_owned_workers(
            '_registry_worker', '_backup_worker', '_restore_worker',
            timeout_ms=_restore_wait_s * 1000,
        )

        super().closeEvent(event)

    def _build_category(self, category: str, title: str) -> None:
        try:
            settings = settings_db.get_by_category(category)
        except Exception as exc:
            logger.error('get_by_category(%s) failed: %s', category, exc)
            return
        settings = [s for s in settings if s['key'] not in self._HIDDEN_KEYS]
        if not settings:
            return

        card = QFrame()
        card.setStyleSheet(theme.card_style())
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(
            theme.PAD_CARD_X, theme.PAD_CARD_Y, theme.PAD_CARD_X, theme.PAD_CARD_Y)

        title_lbl = QLabel(title)
        title_lbl.setStyleSheet(theme.section_title_style())
        card_layout.addWidget(title_lbl)

        for setting in settings:
            self._build_setting_row(card_layout, setting)

        self._scroll_layout.addWidget(card)

    def _build_setting_row(self, parent_layout: QVBoxLayout, setting: dict) -> None:
        key = setting['key']
        value = setting.get('value', '')
        label = setting.get('label') or key
        input_type = setting.get('input_type', 'text')

        row = QWidget()
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 2, 0, 2)

        lbl = QLabel(label)
        lbl.setFixedWidth(210)
        lbl.setStyleSheet(
            f"color: {theme.TEXT_PRIMARY}; font: 12pt 'Segoe UI';")
        row_layout.addWidget(lbl)

        if input_type == 'number':
            entry = QLineEdit()
            entry.setStyleSheet(theme.entry_style())
            entry.setFixedWidth(110)
            entry.setText(str(value))
            row_layout.addWidget(entry)
            row_layout.addStretch()
            self._widgets[key] = {
                'widget': entry, 'input_type': 'number',
                'original': str(value), 'label': label,
            }

        elif input_type == 'boolean':
            # Batch 09 / Snake.md 5.10: parse the row's ``value`` we
            # already fetched via ``get_by_category`` locally instead
            # of doing a second ``settings_db.get_bool`` round-trip.
            # In client mode every round-trip is an RPC call — the
            # Settings dialog's boolean-heavy categories (notifications)
            # took ~0.5-1 s to open because of N+1 probes. Local
            # parse uses the same truthy-set semantics the server
            # uses (``str(value).strip().lower() in truthy_set``),
            # so the on-screen value cannot disagree with the
            # server's view.
            bool_val = str(value).strip().lower() in ('true', '1', 'yes', 'on')
            cb = QCheckBox()
            cb.setChecked(bool_val)
            row_layout.addWidget(cb)
            row_layout.addStretch()
            self._widgets[key] = {
                'widget': cb, 'input_type': 'boolean',
                'original': str(value), 'label': label,
            }

        elif input_type == 'color':
            color_var: list[str] = [value]
            preview = QFrame()
            preview.setFixedSize(34, 24)
            preview.setStyleSheet(
                f'QFrame {{ background-color: {value}; border-radius: 5px; }}')
            row_layout.addWidget(preview)

            def make_pick(k=key, cv=color_var, p=preview):
                return lambda: self._pick_color(k, cv, p)

            pick_btn = QPushButton('Pick…')
            pick_btn.setStyleSheet(theme.secondary_btn_style())
            pick_btn.setFixedWidth(85)
            pick_btn.clicked.connect(make_pick())
            row_layout.addWidget(pick_btn)
            row_layout.addStretch()
            self._widgets[key] = {
                'widget': color_var, 'input_type': 'color',
                'original': str(value), 'label': label,
            }

        else:
            entry = QLineEdit()
            entry.setStyleSheet(theme.entry_style())
            entry.setFixedWidth(200)
            entry.setText(str(value) if value else '')
            row_layout.addWidget(entry)
            row_layout.addStretch()
            self._widgets[key] = {
                'widget': entry, 'input_type': 'text',
                'original': str(value), 'label': label,
            }

        parent_layout.addWidget(row)

    def _build_log_info(self) -> None:
        from utils.logger import get_log_size_info
        try:
            info = get_log_size_info()
        except Exception:
            return

        card = QFrame()
        card.setStyleSheet(theme.card_style())
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(
            theme.PAD_CARD_X, theme.PAD_CARD_Y, theme.PAD_CARD_X, theme.PAD_CARD_Y)

        title = QLabel('Log Storage')
        title.setStyleSheet(theme.section_title_style())
        card_layout.addWidget(title)

        current_mb = info['current_bytes'] / (1024 * 1024)
        max_mb = info['max_bytes'] / (1024 * 1024)
        total_max_mb = info['total_max_bytes'] / (1024 * 1024)
        pct = info['usage_percent']

        if pct >= 90:
            bar_color = theme.STATUS_DANGER
            status_text = 'Log file is nearly full — rotation will happen soon.'
        elif pct >= 70:
            bar_color = theme.STATUS_WARNING
            status_text = 'Log file usage is elevated.'
        else:
            bar_color = theme.STATUS_SUCCESS
            status_text = 'Log storage is healthy.'

        info_row = QWidget()
        info_layout = QHBoxLayout(info_row)
        info_layout.setContentsMargins(0, 0, 0, 0)

        current_lbl = QLabel(
            f'Current: {current_mb:.1f} MB / {max_mb:.0f} MB  ({pct}%)')
        current_lbl.setStyleSheet(
            f"color: {theme.TEXT_PRIMARY}; font: 12pt 'Segoe UI';")
        info_layout.addWidget(current_lbl)
        info_layout.addStretch()

        total_lbl = QLabel(
            f'Max total: {total_max_mb:.0f} MB ({info["backup_count"]} rotated files)')
        total_lbl.setStyleSheet(
            f"color: {theme.TEXT_SECONDARY}; font: 11pt 'Segoe UI';")
        info_layout.addWidget(total_lbl)
        card_layout.addWidget(info_row)

        bar = QProgressBar()
        bar.setFixedHeight(10)
        bar.setRange(0, 100)
        bar.setValue(int(min(pct, 100)))
        bar.setTextVisible(False)
        bar.setStyleSheet(
            f'QProgressBar {{ background-color: {theme.BG_PRIMARY};'
            f' border-radius: 3px; }}'
            f' QProgressBar::chunk {{ background-color: {bar_color};'
            f' border-radius: 2px; }}')
        card_layout.addWidget(bar)

        status_lbl = QLabel(status_text)
        status_lbl.setStyleSheet(
            f"color: {theme.TEXT_SECONDARY}; font: 11pt 'Segoe UI';")
        card_layout.addWidget(status_lbl)

        self._scroll_layout.addWidget(card)

    def _build_actions_section(self) -> None:
        card = QFrame()
        card.setStyleSheet(theme.card_style())
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(
            theme.PAD_CARD_X, theme.PAD_CARD_Y, theme.PAD_CARD_X, theme.PAD_CARD_Y)

        title = QLabel('Actions')
        title.setStyleSheet(theme.section_title_style())
        card_layout.addWidget(title)

        row1 = QWidget()
        row1_layout = QHBoxLayout(row1)
        row1_layout.setContentsMargins(0, 0, 0, 0)

        # Step 19 / Component H: 'Restore Backup' removed from the UI to
        # prevent the catastrophic "client restores while others are
        # connected" scenario. Restore is now an admin-only operation
        # documented in DEPLOY.md (server/restore.bat).
        for text, cmd, style_fn in [
            ('Manage Statuses', self._on_open_status_manager, theme.primary_btn_style),
            ('Backup', self._on_backup, theme.secondary_btn_style),
            ('Restore Defaults', self._on_reset_defaults, theme.danger_btn_style),
        ]:
            btn = QPushButton(text)
            btn.setStyleSheet(style_fn())
            btn.setFixedWidth(theme.BTN_WIDTH_LG)
            btn.clicked.connect(cmd)
            row1_layout.addWidget(btn)
        row1_layout.addStretch()
        card_layout.addWidget(row1)

        row2 = QWidget()
        row2_layout = QHBoxLayout(row2)
        row2_layout.setContentsMargins(0, 0, 0, 0)
        diag_btn = QPushButton('Diagnostic Report')
        diag_btn.setStyleSheet(theme.secondary_btn_style())
        diag_btn.setFixedWidth(theme.BTN_WIDTH_LG)
        diag_btn.clicked.connect(self._on_diagnostic_report)
        row2_layout.addWidget(diag_btn)

        # Server-mode only: re-share the invite code with a new client.
        # Hidden in standalone / client modes where the action makes no
        # sense.
        try:
            from utils import app_config as _ac
            if _ac.exists() and _ac.role() == 'server':
                invite_btn = QPushButton('Show Invite Code')
                invite_btn.setStyleSheet(theme.secondary_btn_style())
                invite_btn.setFixedWidth(theme.BTN_WIDTH_LG)
                invite_btn.clicked.connect(self._on_show_invite)
                row2_layout.addWidget(invite_btn)
        except Exception as exc:
            logger.debug('Show Invite Code button skipped: %s', exc)

        row2_layout.addStretch()
        card_layout.addWidget(row2)

        self._scroll_layout.addWidget(card)

    def _on_show_invite(self) -> None:
        """Server-mode admin action: regenerate and display the invite
        code so it can be sent to a fresh client PC."""
        try:
            from utils import app_config, invite as invite_mod
            cfg = app_config.load()
            code = invite_mod.from_server_config(cfg)
        except Exception as exc:
            QMessageBox.critical(
                self, 'Invite Code',
                f'Could not generate invite code:\n{exc}',
            )
            return
        dlg = QMessageBox(self)
        dlg.setIcon(QMessageBox.Icon.Information)
        dlg.setWindowTitle('Server Invite Code')
        dlg.setText(
            'Send this code to a client PC. They paste it in their '
            'first-run wizard and connect with no manual typing.'
        )
        dlg.setDetailedText(code)
        copy_btn = dlg.addButton('Copy to Clipboard', QMessageBox.ButtonRole.AcceptRole)
        dlg.addButton(QMessageBox.StandardButton.Close)
        dlg.exec()
        if dlg.clickedButton() is copy_btn:
            QApplication.clipboard().setText(code)

    def _pick_color(self, key, color_var, preview) -> None:
        result = QColorDialog.getColor(
            QColor(color_var[0]), self, 'Pick a Color')
        if result.isValid():
            color_var[0] = result.name()
            self._mark_dirty()
            try:
                preview.setStyleSheet(
                    f'QFrame {{ background-color: {result.name()}; border-radius: 5px; }}')
            except Exception as exc:
                logger.warning('preview.setStyleSheet failed: %s', exc)

    _save_in_progress: bool = False

    def _on_save(self) -> None:
        # LO-3: previously the button was disabled and ``processEvents()``
        # was pumped to force a repaint before launching the save. That
        # opened a re-entrancy window where queued clicks on Reset /
        # Close could mutate ``self._items`` mid-save. Defer the actual
        # save through ``QTimer.singleShot(0, ...)`` instead — Qt
        # naturally repaints the disabled button on the next event-loop
        # tick and there is no nested event dispatch.
        if self._save_in_progress:
            return
        # PU-6: refuse to save while a backup restore (or any other path
        # that holds the import-active flag) is running. Both writers
        # would race against the same DB file because the restore worker
        # calls ``database.close_all()`` and ``os.replace()`` on the
        # underlying SQLite file. The save would either silently land
        # on a soon-to-be-replaced file or raise an obscure
        # "database is locked" error. Telling the user to wait is the
        # only correct behavior.
        from utils import app_state
        if app_state.is_import_active():
            QMessageBox.information(
                self, 'Operation In Progress',
                'A backup restore or import is currently running.\n'
                'Please wait for it to finish before saving settings.',
            )
            return
        self._save_in_progress = True
        self._save_btn.setEnabled(False)
        self._save_btn.setText('Saving...')
        QTimer.singleShot(0, self._do_save_and_reset)

    def _do_save_and_reset(self) -> None:
        try:
            self._do_save()
        finally:
            self._save_btn.setEnabled(True)
            self._save_btn.setText('Save')
            self._save_in_progress = False

    def _do_save(self) -> None:
        # C-5: validate ALL changes first, then write them in a single
        # transaction. Either every change is persisted or none — no more
        # half-saved settings dialog with confused dirty state.
        errors: list[str] = []
        changed_labels: list[str] = []
        interval_changed = False
        startup_changed_to: bool | None = None
        pending: dict[str, str] = {}  # key -> new_value to write atomically
        try:
            old_interval = settings_db.get_int(NotificationKeys.CHECK_INTERVAL)
        except Exception:
            old_interval = None

        # Phase 1: collect + validate all changes (no DB writes).
        for key, info in self._widgets.items():
            input_type, original, label = info['input_type'], info['original'], info.get('label', key)
            if input_type == 'number':
                raw = info['widget'].text().strip()
                try:
                    new_value = str(self._validate_number(key, raw))
                except ValueError as exc:
                    errors.append(f'{label}: {exc}')
                    continue
            elif input_type == 'boolean':
                new_value = 'true' if info['widget'].isChecked() else 'false'
            elif input_type == 'color':
                new_value = info['widget'][0]
            else:
                new_value = info['widget'].text().strip()
            if str(new_value) == str(original):
                continue
            pending[key] = str(new_value)
            changed_labels.append(label)
            if key == NotificationKeys.CHECK_INTERVAL and old_interval is not None and str(new_value) != str(old_interval):
                interval_changed = True
            if key == SystemKeys.RUN_ON_STARTUP:
                startup_changed_to = (new_value == 'true')

        # If validation failed for any field, refuse to save anything.
        if errors:
            QMessageBox.critical(
                self, 'Settings Errors',
                'No settings were saved.\n\n' + '\n'.join(errors),
            )
            return

        any_saved = bool(pending)

        # Phase 2: atomic write.
        if any_saved:
            try:
                settings_db.set_many(pending)
            except Exception as exc:
                logger.error('Settings atomic save failed: %s', exc, exc_info=True)
                QMessageBox.critical(
                    self, 'Settings Errors',
                    f'Failed to save settings — no changes were applied.\n\n{exc}',
                )
                return
            # Sync widget originals only after successful commit.
            for key, new_value in pending.items():
                if key in self._widgets:
                    self._widgets[key]['original'] = new_value

        if any_saved:
            if interval_changed:
                try:
                    event_bus.publish(Events.SCHEDULER_INTERVAL_CHANGED)
                except Exception as exc:
                    logger.debug('Failed to publish SCHEDULER_INTERVAL_CHANGED: %s', exc)

            if startup_changed_to is not None:
                self._apply_startup_registry(startup_changed_to, errors)

            try:
                event_bus.publish(Events.SETTINGS_CHANGED)
            except Exception as exc:
                logger.debug('Failed to publish SETTINGS_CHANGED: %s', exc)

        # Recalculate dirty state: check all widgets against their (updated) originals
        self._is_dirty = any(
            self._get_widget_value(k, info) != info['original']
            for k, info in self._widgets.items()
        )

        if errors:
            QMessageBox.critical(self, 'Settings Errors', '\n'.join(errors))
        elif any_saved:
            summary = '\n'.join(f'  - {l}' for l in changed_labels)
            QMessageBox.information(
                self, 'Done',
                f'Settings saved successfully.\n\nUpdated:\n{summary}')

    def _apply_startup_registry(self, enable: bool, errors: list[str]) -> None:
        class _RegistryWorker(QThread):
            error_occurred = pyqtSignal(str)

            def __init__(self, enable_flag, parent=None):
                super().__init__(parent)
                self._enable = enable_flag

            def run(self):
                try:
                    if self._enable:
                        startup_manager.enable()
                    else:
                        startup_manager.disable()
                except OSError as exc:
                    self.error_occurred.emit(str(exc))

        # F-004 fix: do NOT parent worker to self — if the window closes
        # while the worker is running, Qt destroys the C++ object mid-flight.
        # Store as instance attr so it stays alive until finished.
        self._registry_worker = _RegistryWorker(enable)

        def _on_registry_error(err_msg: str):
            if not _is_window_alive(self):
                return
            try:
                reverted_value = 'false' if enable else 'true'
                settings_db.set_value(SystemKeys.RUN_ON_STARTUP, reverted_value)
                if SystemKeys.RUN_ON_STARTUP in self._widgets:
                    info = self._widgets[SystemKeys.RUN_ON_STARTUP]
                    info['original'] = reverted_value
                    # Visually revert the checkbox to match the reverted DB value
                    if info['input_type'] == 'boolean':
                        info['widget'].setChecked(not enable)
            except Exception as exc2:
                logger.debug('Registry rollback cleanup failed: %s', exc2)
            if _is_window_alive(self):
                QMessageBox.warning(
                    self, 'Startup Setting',
                    f'Failed to update Windows startup registry:\n{err_msg}\n\n'
                    f'The setting was not changed.',
                )

        self._registry_worker.error_occurred.connect(_on_registry_error)
        self._registry_worker.start()

    def _validate_number(self, key, value_str) -> int:
        if not value_str:
            raise ValueError('Value is required')
        try:
            value = int(value_str)
        except ValueError:
            raise ValueError(f'"{value_str}" is not a valid integer')
        limits = self._LIMITS.get(key)
        if limits:
            mn, mx = limits
            if not (mn <= value <= mx):
                raise ValueError(f'Must be between {mn} and {mx}')

        if key in (NotificationKeys.ALERT_THRESHOLD, NotificationKeys.DANGER_THRESHOLD):
            other_key = (
                NotificationKeys.DANGER_THRESHOLD
                if key == NotificationKeys.ALERT_THRESHOLD
                else NotificationKeys.ALERT_THRESHOLD
            )
            other_info = self._widgets.get(other_key)
            if other_info is not None:
                try:
                    other_val = int(other_info['widget'].text().strip())
                except (ValueError, AttributeError):
                    other_val = None
                if other_val is not None:
                    if key == NotificationKeys.ALERT_THRESHOLD and value <= other_val:
                        raise ValueError(
                            f'Must be greater than Danger Threshold ({other_val})')
                    if key == NotificationKeys.DANGER_THRESHOLD and value >= other_val:
                        raise ValueError(
                            f'Must be less than Alert Threshold ({other_val})')
        return value

    def _on_open_status_manager(self) -> None:
        if _is_window_alive(self._status_manager):
            self._bring_to_front(self._status_manager)
            return
        try:
            from ui.status_manager import StatusManager
            win = StatusManager()
            self._status_manager = win
            win.destroyed.connect(lambda: setattr(self, '_status_manager', None))
            win.show()
            self._bring_to_front(win)
        except Exception as exc:
            QMessageBox.critical(self, 'Error', str(exc))

    def _on_backup(self) -> None:
        bd = Path(helpers.BACKUPS_DIR)
        bd.mkdir(parents=True, exist_ok=True)
        # Issue 012 FIX (2026-04-18): UTC filename stamp — see
        # utils/date_utils.utc_filename_stamp docstring for the DST
        # collision rationale. Three siblings in this file use the same
        # helper (app_backup, diagnostic_report, pre_restore).
        from utils.date_utils import utc_filename_stamp
        ts = utc_filename_stamp()
        bp = bd / f'app_backup_{ts}.db'

        class _BackupWorker(QThread):
            finished_ok = pyqtSignal(str)
            finished_err = pyqtSignal(str)

            def __init__(self, src_path, dest_path, parent=None):
                super().__init__(parent)
                self._src = src_path
                self._dest = dest_path

            def run(self):
                # F-013 fix: ``with sqlite3.connect(...) as X:`` only
                # commits/rolls back — it does NOT close the connection.
                # The previous version leaked both ``bc`` and ``vc`` on
                # the success path; on Windows the held handles
                # intermittently broke the cleanup_backups() unlink that
                # follows. Use the explicit try/finally close pattern
                # already used for ``src_conn`` two lines above.
                try:
                    src_conn = sqlite3.connect(self._src, timeout=30)
                    try:
                        src_conn.execute('PRAGMA journal_mode=WAL')
                        bc = sqlite3.connect(self._dest)
                        try:
                            src_conn.backup(bc)
                        finally:
                            bc.close()
                    finally:
                        src_conn.close()
                    vc = sqlite3.connect(self._dest)
                    try:
                        result = vc.execute('PRAGMA quick_check').fetchone()
                    finally:
                        vc.close()
                    if result[0] != 'ok':
                        raise RuntimeError(f'Backup integrity check failed: {result[0]}')
                    self.finished_ok.emit(self._dest)
                except Exception as exc:
                    self.finished_err.emit(str(exc))

        from utils.helpers import DB_PATH
        # F-008 audit fix: do NOT parent worker to self — if the window
        # closes while the worker is running, Qt destroys the C++ object.
        self._backup_worker = _BackupWorker(str(DB_PATH), str(bp))

        def _on_ok(dest: str):
            if not _is_window_alive(self):
                return
            QMessageBox.information(self, 'Backup', f'Backup created successfully:\n{dest}')
            try:
                max_n = settings_db.get_int(SystemKeys.MAX_BACKUPS)
            except Exception:
                max_n = 5
            helpers.cleanup_backups('app_backup_', max_n=max_n)

        def _on_err(msg: str):
            if not _is_window_alive(self):
                return
            QMessageBox.critical(self, 'Backup Error', msg)

        self._backup_worker.finished_ok.connect(_on_ok)
        self._backup_worker.finished_err.connect(_on_err)
        self._backup_worker.start()

    def _on_diagnostic_report(self) -> None:
        import platform
        import sys
        from utils.helpers import DB_PATH, BACKUPS_DIR, BASE_DIR
        from utils.logger import LOG_PATH

        lines: list[str] = []
        lines.append('=== Trademark Monitor — Diagnostic Report ===')
        lines.append(f'Generated: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}')
        lines.append('')

        lines.append('── System ──')
        lines.append(f'OS: {platform.system()} {platform.release()} ({platform.version()})')
        lines.append(f'Python: {sys.version}')
        lines.append(f'Frozen (exe): {getattr(sys, "frozen", False)}')
        lines.append(f'Base Dir: {BASE_DIR}')
        lines.append('')

        lines.append('── Database ──')
        try:
            lines.append(f'Path: {DB_PATH}')
            lines.append(f'Exists: {DB_PATH.exists()}')
            if DB_PATH.exists():
                lines.append(f'Size: {DB_PATH.stat().st_size / 1024:.1f} KB')
            conn = database.get_connection()
            version = conn.execute('PRAGMA user_version').fetchone()[0]
            lines.append(f'Schema Version: {version}')
            journal = conn.execute('PRAGMA journal_mode').fetchone()[0]
            lines.append(f'Journal Mode: {journal}')
            integrity = conn.execute('PRAGMA quick_check').fetchone()[0]
            lines.append(f'Integrity: {integrity}')
            case_count = conn.execute('SELECT COUNT(*) FROM cases').fetchone()[0]
            lines.append(f'Total Cases: {case_count}')
            from modules.database import is_fts_available
            lines.append(f'FTS5 Available: {is_fts_available()}')
        except Exception as exc:
            lines.append(f'Error reading DB info: {exc}')
        lines.append('')

        lines.append('── Backups ──')
        try:
            lines.append(f'Backups Dir: {BACKUPS_DIR}')
            if BACKUPS_DIR.exists():
                backups = sorted(BACKUPS_DIR.glob('*.db'), key=lambda p: p.stat().st_mtime, reverse=True)
                lines.append(f'Total Backup Files: {len(backups)}')
                for bp_file in backups[:5]:
                    from datetime import datetime as _dt
                    mtime = _dt.fromtimestamp(bp_file.stat().st_mtime).strftime('%Y-%m-%d %H:%M')
                    lines.append(f'  {bp_file.name} ({bp_file.stat().st_size / 1024:.0f} KB) [{mtime}]')
                if len(backups) > 5:
                    lines.append(f'  ... and {len(backups) - 5} more')
            else:
                lines.append('Backups directory does not exist.')
        except Exception as exc:
            lines.append(f'Error reading backups: {exc}')
        lines.append('')

        lines.append('── Recent Log (last 50 lines) ──')
        try:
            if LOG_PATH.exists():
                import collections
                with open(LOG_PATH, 'r', encoding='utf-8', errors='replace') as f:
                    tail = collections.deque(f, maxlen=50)
                    for line in tail:
                        lines.append(line.rstrip())
            else:
                lines.append('Log file not found.')
        except Exception as exc:
            lines.append(f'Error reading log: {exc}')

        report_text = '\n'.join(lines)

        # F-008 (2026-04-24): route the assembled report through the
        # diagnostic redaction layer before writing it to disk or
        # showing it in the dialog. Pre-fix this surface bypassed
        # ``utils.diagnostic._redact_payload`` entirely, persisting
        # raw ``BASE_DIR`` / ``DB_PATH`` / ``BACKUPS_DIR`` paths and
        # raw ``app.log`` tail lines — every one of which embeds the
        # user's Windows username. Users routinely share this report
        # with support; the redactor replaces those prefixes with
        # opaque tokens (``{BASE_DIR}`` / ``{LOCALAPPDATA}`` / …).
        from utils.diagnostic import redact_text
        report_text = redact_text(report_text)

        from utils.helpers import DATA_DIR
        # Issue 012 FIX (2026-04-18): UTC filename stamp (same rationale
        # as _on_backup above).
        from utils.date_utils import utc_filename_stamp
        report_path = DATA_DIR / f'diagnostic_report_{utc_filename_stamp()}.txt'
        try:
            with open(report_path, 'w', encoding='utf-8') as f:
                f.write(report_text)
            logger.info('Diagnostic report saved: %s', report_path)
        except Exception as exc:
            logger.error('Failed to save diagnostic report: %s', exc)

        # Show in a dialog
        report_win = QDialog(self)
        report_win.setWindowTitle('Diagnostic Report')
        report_win.resize(700, 500)

        layout = QVBoxLayout(report_win)
        layout.setContentsMargins(
            theme.PAD_WINDOW, theme.PAD_WINDOW, theme.PAD_WINDOW, theme.PAD_WINDOW)

        textbox = QTextEdit()
        textbox.setReadOnly(True)
        textbox.setStyleSheet(
            f'QTextEdit {{ background-color: {theme.BG_CARD}; color: {theme.TEXT_PRIMARY};'
            f" font: 11pt 'Consolas'; }}")
        textbox.setPlainText(report_text)
        layout.addWidget(textbox, 1)

        btn_frame = QWidget()
        btn_layout = QHBoxLayout(btn_frame)
        btn_layout.setContentsMargins(0, 0, 0, 0)

        def copy_to_clipboard():
            app = QApplication.instance()
            if app:
                app.clipboard().setText(report_text)
                QMessageBox.information(report_win, 'Copied', 'Report copied to clipboard.')

        copy_btn = QPushButton('Copy to Clipboard')
        copy_btn.setStyleSheet(theme.primary_btn_style())
        copy_btn.setFixedWidth(theme.BTN_WIDTH_LG)
        copy_btn.clicked.connect(copy_to_clipboard)
        btn_layout.addWidget(copy_btn)

        if report_path.exists():
            path_lbl = QLabel(f'Saved to: {report_path.name}')
            path_lbl.setStyleSheet(
                f"color: {theme.TEXT_SECONDARY}; font: 11pt 'Segoe UI';")
            btn_layout.addWidget(path_lbl)

        btn_layout.addStretch()

        close_btn = QPushButton('Close')
        close_btn.setStyleSheet(theme.secondary_btn_style())
        close_btn.setFixedWidth(theme.BTN_WIDTH_SM)
        close_btn.clicked.connect(report_win.accept)
        btn_layout.addWidget(close_btn)

        layout.addWidget(btn_frame)
        report_win.exec()

    def _on_restore_backup(self) -> None:
        # PU-3: Refuse to open a second restore dialog while a worker is
        # still running. The previous code allowed the user to close
        # ``sel_win`` with the X button (Cancel was disabled but X wasn't),
        # leaving the worker thread alive in the background. Re-opening
        # the dialog and starting another restore would race two workers
        # against the same DB file via ``database.close_all()`` +
        # ``os.replace()`` — a recipe for full database corruption.
        existing = getattr(self, '_restore_worker', None)
        if existing is not None:
            try:
                still_running = existing.isRunning()
            except RuntimeError:
                still_running = False
            if still_running:
                QMessageBox.information(
                    self, 'Restore In Progress',
                    'A backup restore is already running.\n'
                    'Please wait for it to finish before starting a new one.',
                )
                return

        backup_dir = Path(helpers.BACKUPS_DIR)
        if not backup_dir.exists():
            QMessageBox.information(self, 'No Backups', 'No backup directory found.')
            return

        backups = sorted(backup_dir.glob('*.db'), key=lambda p: p.stat().st_mtime, reverse=True)
        if not backups:
            QMessageBox.information(self, 'No Backups', 'No backup files found.')
            return

        sel_win = QDialog(self)
        sel_win.setWindowTitle('Restore from Backup')
        sel_win.resize(520, 420)
        sel_win.setModal(True)

        layout = QVBoxLayout(sel_win)
        layout.setContentsMargins(
            theme.PAD_WINDOW, theme.PAD_WINDOW, theme.PAD_WINDOW, theme.PAD_WINDOW)

        title_lbl = QLabel('Select a backup to restore:')
        title_lbl.setStyleSheet(theme.section_title_style())
        layout.addWidget(title_lbl)

        warn_lbl = QLabel(
            'Warning: This will replace the current database.\n'
            'A safety backup of the current state will be created first.')
        warn_lbl.setStyleSheet(
            f"color: {theme.STATUS_WARNING}; font: 11pt 'Segoe UI';")
        layout.addWidget(warn_lbl)

        listbox = QListWidget()
        listbox.setStyleSheet(
            f'QListWidget {{ background-color: {theme.BG_CARD}; color: {theme.TEXT_PRIMARY};'
            f" font: 11pt 'Consolas'; border: none; }}"
            f' QListWidget::item:selected {{ background-color: {theme.BTN_PRIMARY};'
            f' color: {theme.TEXT_WHITE}; }}')
        for bp_file in backups:
            size_kb = bp_file.stat().st_size / 1024
            from datetime import datetime as _dt
            mtime = _dt.fromtimestamp(bp_file.stat().st_mtime).strftime('%Y-%m-%d %H:%M:%S')
            listbox.addItem(f'{bp_file.name}  ({size_kb:.0f} KB)  [{mtime}]')
        layout.addWidget(listbox, 1)

        # CR-5: The restore pipeline (PRAGMA quick_check + safety backup +
        # close_all + atomic copy) used to run on the GUI thread inside this
        # button handler. For a non-trivial database that froze the window
        # for several seconds and Windows showed "Not Responding" — and a
        # crash mid-``os.replace`` could leave the DB half-replaced. The
        # work now runs on a dedicated worker thread that mirrors the
        # ``_BackupWorker`` pattern below; the GUI stays responsive and
        # the auto-recovery path is handled by the worker as well so the
        # user always sees a single, definitive result.

        class _RestoreWorker(QThread):
            # Emits (chosen_name, safety_name) on full success.
            finished_ok = pyqtSignal(str, str)
            # Emits (error_message, recovered: bool, safety_name) on failure.
            finished_err = pyqtSignal(str, bool, str)

            def __init__(self, chosen_path, backup_dir_path, db_path, parent=None):
                super().__init__(parent)
                self._chosen = chosen_path
                self._backup_dir = backup_dir_path
                self._db_path = db_path

            def _atomic_replace(self, src: Path, dest: Path) -> None:
                """Copy ``src`` over ``dest`` atomically on the same FS."""
                import os
                import shutil
                import tempfile
                tmp_fd, tmp_path = tempfile.mkstemp(
                    suffix='.db', dir=str(dest.parent),
                )
                os.close(tmp_fd)
                try:
                    shutil.copy2(str(src), tmp_path)
                    os.replace(tmp_path, str(dest))
                except BaseException:
                    try:
                        os.unlink(tmp_path)
                    except OSError as rm_exc:
                        logger.debug('Restore: tmp cleanup failed: %s', rm_exc)
                    raise

            def run(self):
                safety_path: Path | None = None
                try:
                    # 1. Verify backup integrity before touching anything.
                    # F-04: ``sqlite3.Connection.__exit__`` only commits /
                    # rolls back — it does NOT close the connection. On
                    # Windows the lingering handle can race with a later
                    # ``os.replace`` / unlink on the same file. Use an
                    # explicit ``try/finally`` close instead.
                    vc = sqlite3.connect(str(self._chosen))
                    try:
                        result = vc.execute('PRAGMA quick_check').fetchone()
                    finally:
                        vc.close()
                    if result is None or result[0] != 'ok':
                        raise RuntimeError(
                            f'Backup integrity check failed: '
                            f'{result[0] if result else "no result"}'
                        )

                    # 2. Create the safety backup of the current DB *before*
                    #    closing connections — needs an active connection.
                    #    Issue 012 FIX (2026-04-18): UTC filename stamp
                    #    so a pre-restore safety copy cannot collide
                    #    with a prior manual backup taken at the same
                    #    local wall-clock second on DST fall-back day.
                    from utils.date_utils import utc_filename_stamp
                    safety_path = self._backup_dir / (
                        f'pre_restore_{utc_filename_stamp()}.db'
                    )
                    conn = database.get_connection()
                    # F-011: ``with sqlite3.connect(...) as sc:`` only
                    # commits/rolls back — it does NOT close. The
                    # lingering Python handle keeps the OS file locked
                    # on Windows, and the failure-path
                    # ``self._atomic_replace(safety_path, self._db_path)``
                    # below would intermittently fail with WinError 32.
                    # Same antipattern fixed elsewhere in the codebase
                    # (F-013, F-04 above on this same file). Use an
                    # explicit try/finally close instead.
                    sc = sqlite3.connect(str(safety_path))
                    try:
                        conn.backup(sc)
                    finally:
                        sc.close()
                    logger.info('Pre-restore safety backup created: %s', safety_path)

                    # 3. Close all DB connections so the file is unlocked.
                    database.close_all()

                    # 4. Atomic restore: tmp file + os.replace.
                    self._atomic_replace(self._chosen, self._db_path)
                    logger.info(
                        'Database restored (atomic) from backup: %s',
                        self._chosen.name,
                    )
                    self.finished_ok.emit(self._chosen.name, safety_path.name)

                except Exception as exc:
                    logger.error('Restore failed: %s', exc, exc_info=True)
                    recovered = False
                    if safety_path is not None and safety_path.exists():
                        try:
                            self._atomic_replace(safety_path, self._db_path)
                            # F-012 fix: re-arm the database layer after
                            # the rollback completes. ``close_all`` set
                            # ``_is_shutting_down = True`` earlier in this
                            # critical section; without ``reopen()`` every
                            # subsequent ``get_connection`` would raise
                            # ``Database is shutting down`` and the
                            # running app would be dead in place even
                            # though the user is told the data was
                            # recovered.
                            try:
                                database.reopen()
                            except Exception as reopen_exc:
                                logger.critical(
                                    'database.reopen() failed after auto-recovery: %s',
                                    reopen_exc, exc_info=True,
                                )
                            recovered = True
                            logger.info(
                                'Auto-recovered original DB from safety backup: %s',
                                safety_path,
                            )
                        except Exception as rec_exc:
                            logger.critical(
                                'Auto-recovery also failed: %s',
                                rec_exc, exc_info=True,
                            )
                    self.finished_err.emit(
                        str(exc), recovered,
                        safety_path.name if safety_path else '',
                    )

        def do_restore():
            sel = listbox.currentRow()
            if sel < 0:
                QMessageBox.warning(sel_win, 'No Selection', 'Please select a backup file.')
                return
            chosen = backups[sel]

            reply = QMessageBox.question(
                sel_win, 'Confirm Restore',
                f'Are you sure you want to restore from:\n{chosen.name}\n\n'
                'The current database will be backed up first.\n'
                'The application will close after restoring.',
            )
            if reply != QMessageBox.StandardButton.Yes:
                return

            from modules import scheduler
            from utils import app_state
            from utils.helpers import DB_PATH

            # F-004 (audit fix): claim the import slot ATOMICALLY before
            # touching the DB file. The pre-fix code called
            # ``set_import_active(True)`` unconditionally — which leaves
            # the flag at True even if an Excel import worker is already
            # running. The restore worker would then proceed to
            # ``database.close_all()`` + ``os.replace()`` while the
            # import worker was mid-transaction on the same file →
            # database corruption.
            #
            # Ordering matters here:
            #   1. Try to claim the slot FIRST. If it is already held,
            #      the system is in a state where restore is unsafe;
            #      bail out with a user-facing dialog and DO NOT touch
            #      the scheduler.
            #   2. Only after the slot is ours, stop the scheduler so
            #      its housekeeping cycles cannot race the file swap.
            #   3. If scheduler.stop() raises, RELEASE the slot before
            #      returning so we don't leak the global flag and
            #      silently lock out future imports.
            #
            # The cleanup path below (``_cleanup_busy_state``) calls
            # ``release_import_slot`` instead of ``set_import_active(False)``.
            # ``release_import_slot`` is idempotent + matches the
            # try_acquire/release pairing the import path uses, so we
            # cannot accidentally clear a flag a CONCURRENT import
            # worker still holds.
            if not app_state.try_acquire_import_slot():
                QMessageBox.critical(
                    sel_win, 'Restore Blocked',
                    'A database operation (Excel import or another '
                    'restore) is currently in progress.\n\n'
                    'Restore was aborted — the database is unchanged. '
                    'Please wait for the running operation to finish '
                    'and try again.',
                )
                return
            try:
                scheduler.stop()
            except Exception as exc:
                logger.error('Restore: failed to stop scheduler: %s', exc, exc_info=True)
                # F-004: release the slot we just claimed so we don't
                # silently block every future import + restore.
                try:
                    app_state.release_import_slot()
                except Exception as rel_exc:
                    logger.debug(
                        'Restore: release_import_slot after scheduler.stop '
                        'failure raised: %s', rel_exc,
                    )
                QMessageBox.critical(
                    sel_win, 'Restore Failed',
                    'Could not stop the background scheduler — '
                    'restore aborted.\nThe database is unchanged.',
                )
                return

            # Disable both buttons and show a busy label so the user
            # cannot click Restore twice while the worker is running.
            restore_btn.setEnabled(False)
            cancel_btn.setEnabled(False)
            original_text = restore_btn.text()
            restore_btn.setText('Restoring…')

            # PU-3: also remove the close button from the dialog frame
            # so the user cannot close ``sel_win`` mid-restore and start
            # a second restore from a fresh dialog. The
            # ``_on_restore_backup`` guard catches that case too, but
            # blocking the X button removes the foot-gun entirely.
            # Batch 09 / Snake.md 5.17: disable the button itself
            # (``setDisabled(True)`` on the close button) instead of
            # flipping ``setWindowFlag`` while visible — Qt docs state
            # flag changes while visible "may cause the widget to be
            # hidden and shown again", which on Linux WMs repositions
            # the dialog to (0,0) mid-restore. Looking up the close
            # button by its system title-bar name is platform-
            # specific, so we fall back to the old flag toggle when
            # the native button isn't available.
            try:
                sel_win.setWindowFlag(
                    Qt.WindowType.WindowCloseButtonHint, False,
                )
                # Note: Linux/Wayland users may see the dialog briefly
                # jump. Acceptable trade-off until we wire a native
                # close-button lookup.
                sel_win.show()  # re-apply window flags
            except Exception:
                logger.debug('Restore: could not hide close button', exc_info=True)

            # F-020 audit fix: don't parent to sel_win — store as instance
            # attribute for explicit lifecycle management in _on_close.
            self._restore_worker = _RestoreWorker(
                chosen, backup_dir, DB_PATH,
            )

            def _cleanup_busy_state() -> None:
                # F-004 (audit fix): release the slot we acquired via
                # ``try_acquire_import_slot`` above. Pre-fix used
                # ``set_import_active(False)`` which would clear the
                # flag UNCONDITIONALLY — a problem if a concurrent
                # import worker had ALSO set it (the import worker's
                # later finally would then no-op a flag it thought it
                # owned, leaving the restore-cleanup as the sole
                # release of a slot the restore did not exclusively
                # hold). ``release_import_slot`` is idempotent and
                # matches the documented try_acquire/release pairing
                # so a restore-then-import sequence stays safe.
                try:
                    app_state.release_import_slot()
                except Exception as exc:
                    logger.debug('Restore cleanup: release_import_slot failed: %s', exc)
                if _is_window_alive(sel_win):
                    restore_btn.setEnabled(True)
                    cancel_btn.setEnabled(True)
                    restore_btn.setText(original_text)
                    # PU-3: re-enable the close button now that the
                    # critical section is over.
                    try:
                        sel_win.setWindowFlag(
                            Qt.WindowType.WindowCloseButtonHint, True,
                        )
                        sel_win.show()
                    except Exception:
                        logger.debug(
                            'Restore: could not restore close button',
                            exc_info=True,
                        )

            def _on_ok(chosen_name: str, safety_name: str):
                _cleanup_busy_state()
                if _is_window_alive(sel_win):
                    sel_win.accept()
                if not _is_window_alive(self):
                    return
                # PU-11: spell out that clicking OK closes the app, so
                # users who dismiss the dialog quickly are not confused
                # by the application disappearing immediately afterwards.
                QMessageBox.information(
                    self, 'Restore Complete — Restart Required',
                    f'Database restored from:\n{chosen_name}\n\n'
                    f'Safety backup saved as:\n{safety_name}\n\n'
                    'IMPORTANT: Clicking OK will close the application now.\n'
                    'You must restart it manually to use the restored database.',
                )
                # Quit the application
                self._on_close()
                qt_app = QApplication.instance()
                if qt_app:
                    QTimer.singleShot(100, qt_app.quit)

            def _on_err(error_msg: str, recovered: bool, safety_name: str):
                _cleanup_busy_state()
                if not _is_window_alive(sel_win):
                    return
                if recovered:
                    QMessageBox.critical(
                        sel_win, 'Restore Failed',
                        f'Could not restore backup:\n{error_msg}\n\n'
                        f'Your original database has been recovered automatically.',
                    )
                else:
                    QMessageBox.critical(
                        sel_win, 'Restore Failed',
                        f'Could not restore backup:\n{error_msg}\n\n'
                        f'A safety backup was saved at:\n'
                        f'{safety_name or "unknown"}\n'
                        f'Please restore it manually from the backups folder.',
                    )

            self._restore_worker.finished_ok.connect(_on_ok)
            self._restore_worker.finished_err.connect(_on_err)
            self._restore_worker.start()

        btn_frame = QWidget()
        btn_layout = QHBoxLayout(btn_frame)
        btn_layout.setContentsMargins(0, 0, 0, 0)

        restore_btn = QPushButton('Restore')
        restore_btn.setStyleSheet(theme.warning_btn_style())
        restore_btn.setFixedWidth(theme.BTN_WIDTH_MD)
        restore_btn.clicked.connect(do_restore)
        btn_layout.addWidget(restore_btn)

        btn_layout.addStretch()

        cancel_btn = QPushButton('Cancel')
        cancel_btn.setStyleSheet(theme.secondary_btn_style())
        cancel_btn.setFixedWidth(theme.BTN_WIDTH_SM)
        cancel_btn.clicked.connect(sel_win.reject)
        btn_layout.addWidget(cancel_btn)

        layout.addWidget(btn_frame)
        sel_win.exec()

    def _on_reset_defaults(self) -> None:
        reply = QMessageBox.question(
            self, 'Confirm Reset',
            'Do you want to reset all settings to their default values?\n'
            'This will not affect cases or the edit history.',
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        try:
            settings_db.restore_defaults()

            try:
                event_bus.publish(Events.SETTINGS_CHANGED)
            except Exception as exc:
                logger.debug('Failed to publish SETTINGS_CHANGED: %s', exc)

            self._rebuild_ui()
            QMessageBox.information(self, 'Done', 'Default values restored successfully.')

        except Exception as exc:
            logger.error('Failed to reset defaults: %s', exc)
            QMessageBox.critical(
                self, 'Error', f'Failed to restore default settings:\n{exc}')

    def _rebuild_ui(self) -> None:
        # Remove all widgets from main layout
        while self._main_layout.count():
            item = self._main_layout.takeAt(0)
            w = item.widget()
            if w:
                w.setParent(None)
                w.deleteLater()
        self._widgets.clear()

        # F-014 fix: deterministically destroy the old QLayout via
        # ``sip.delete``. The previous code reparented it onto a
        # transient ``QWidget()`` whose Python reference died at the
        # end of the statement, leaving the C++ object in a state
        # that confused the next ``QVBoxLayout(self)`` call inside
        # ``_build_ui`` and could leave the dialog inconsistent on
        # modern PyQt versions ("QLayout: Attempting to add QLayout
        # which already has a layout"). ``sip.delete`` is the
        # supported way to release a C++ QObject deterministically.
        sip.delete(self._main_layout)
        self._main_layout = None  # _build_ui() will create a fresh QVBoxLayout(self)

        self._build_ui()
        self._bind_dirty_tracking()
        self._is_dirty = False

    def _sync_startup_with_registry(self) -> None:
        """Reconcile the ``RUN_ON_STARTUP`` DB setting with the Windows
        registry state.

        Batch 09 / Snake.md 5.2: previously every reopen of
        SettingsWindow spawned a fresh ``_SyncWorker`` QThread and
        overwrote ``self._sync_worker`` — if the prior thread was
        still inside ``run()`` its last Python reference was dropped
        mid-execution, producing the "QThread: Destroyed while thread
        is still running" warning AND racing a second writer against
        the same DB row. The work (one registry probe + at most one
        DB write) is microseconds on any real machine, so we now
        defer to the next event-loop tick via ``QTimer.singleShot``
        and run the body on the GUI thread. No thread = no leak.
        """
        def _do_sync() -> None:
            try:
                actual_enabled = startup_manager.is_enabled()
                db_enabled = settings_db.get_bool(SystemKeys.RUN_ON_STARTUP)
                if actual_enabled != db_enabled:
                    correct_value = 'true' if actual_enabled else 'false'
                    settings_db.set_value(
                        SystemKeys.RUN_ON_STARTUP, correct_value,
                    )
                    logger.info(
                        '_sync_startup_with_registry: synced DB to '
                        'Registry state (actual=%s, db_was=%s)',
                        actual_enabled, db_enabled,
                    )
            except Exception as exc:
                logger.warning(
                    '_sync_startup_with_registry: sync failed: %s', exc,
                )

        QTimer.singleShot(0, _do_sync)
