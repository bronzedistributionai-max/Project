"""Batch 09 — UI / Qt lifecycle regression tests.

Covers Snake.md findings 5.2, 5.3, 5.4, 5.5, 5.6, 5.7, 5.8, 5.9, 5.10,
5.11, 5.12, 5.13, 5.14, 5.15, 5.16, 5.17, 5.18, 5.19.

Most tests are source-inspection based because exercising Qt widgets
at runtime requires a QApplication + careful teardown — the patterns
already in place in the existing suite's ``qapp`` fixture.
"""

from __future__ import annotations

import inspect
import re
from pathlib import Path


# ── 5.7 — terminate() removal ────────────────────────────────────────────
def test_import_window_no_longer_calls_terminate():
    src = (Path(__file__).resolve().parent.parent / 'ui' / 'redesign' /
           'import_window.py').read_text(encoding='utf-8')
    code_only = '\n'.join(
        line for line in src.splitlines()
        if not line.lstrip().startswith('#')
    )
    assert '.terminate()' not in code_only, (
        'ui/redesign/import_window.py must not call QThread.terminate() — 5.7 regressed.'
    )


# ── 5.11 — active_worker list tracking ───────────────────────────────────
def test_import_window_tracks_workers_in_list():
    src = (Path(__file__).resolve().parent.parent / 'ui' / 'redesign' /
           'import_window.py').read_text(encoding='utf-8')
    assert '_active_workers' in src, (
        'import_window must track multiple live workers — 5.11 regressed.'
    )


# ── 5.2 — SyncWorker replaced with QTimer.singleShot ─────────────────────
def test_settings_window_sync_no_longer_uses_qthread():
    src = (Path(__file__).resolve().parent.parent / 'ui' /
           'settings_window.py').read_text(encoding='utf-8')
    # The helper body must use QTimer.singleShot, not class _SyncWorker(QThread).
    body = src.split('def _sync_startup_with_registry')[1].split('\n    def ')[0]
    # Strip comments + the docstring block so the commentary on the old
    # QThread approach doesn't trip the check.
    body_no_docstring = re.sub(r'""".*?"""', '', body, flags=re.DOTALL)
    body_code_only = '\n'.join(
        line for line in body_no_docstring.splitlines()
        if not line.lstrip().startswith('#')
    )
    assert 'QThread' not in body_code_only, (
        'settings_window._sync_startup_with_registry must not spawn a '
        'QThread — 5.2 regressed.'
    )
    assert 'QTimer.singleShot' in body_code_only


# ── 5.10 — settings N+1 RPC eliminated ───────────────────────────────────
def test_settings_boolean_row_parses_locally():
    from ui import settings_window
    src = inspect.getsource(settings_window)
    bool_branch = src.split("elif input_type == 'boolean':")[1].split('elif')[0]
    assert 'settings_db.get_bool' not in bool_branch, (
        'boolean row must parse value locally — 5.10 regressed.'
    )


def test_settings_reset_defaults_uses_settings_db_boundary():
    src = (Path(__file__).resolve().parent.parent / 'ui' /
           'settings_window.py').read_text(encoding='utf-8')
    body = src.split('def _on_reset_defaults')[1].split('\n    def ')[0]
    assert 'settings_db.restore_defaults()' in body, (
        'settings_window reset path must call the public settings_db '
        'helper so client mode goes through RPC cleanly.'
    )
    assert 'database.get_connection()' not in body, (
        'settings_window reset path must not grab a raw local DB '
        'connection — client mode has no initialized local SQLite DB.'
    )


# ── 5.4 — DetailWindow defers rebuild ────────────────────────────────────
def test_detail_window_defers_rebuild():
    from ui.redesign import detail_window
    src = inspect.getsource(detail_window.DetailWindow._on_case_updated)
    assert 'QTimer.singleShot' in src
    assert '_rebuild_candidate_frames' in src


def test_detail_window_has_rebuild_helper():
    from ui.redesign import detail_window
    assert hasattr(detail_window.DetailWindow, '_rebuild_candidate_frames')


# ── 5.5 — QMessageBox explicit defaults ──────────────────────────────────
def test_common_actions_confirm_passes_yes_no_default_no():
    src = (Path(__file__).resolve().parent.parent / 'ui' /
           'common_actions.py').read_text(encoding='utf-8')
    # Both confirm sites (single + batch) must pass Yes | No, default=No.
    occurrences = re.findall(
        r'StandardButton\.Yes\s*\|\s*QMessageBox\.StandardButton\.No',
        src,
    )
    assert len(occurrences) >= 2, (
        'common_actions must pass explicit Yes|No in both confirm sites — '
        '5.5 regressed. Found %d occurrences.' % len(occurrences)
    )


def test_record_form_close_dialog_defaults_to_no():
    src = (Path(__file__).resolve().parent.parent / 'ui' / 'redesign' /
           'record_form.py').read_text(encoding='utf-8')
    # The unsaved-changes dialog must specify default=No.
    close_section = src.split("'Unsaved Changes'")[1].split('def ')[0]
    assert 'StandardButton.No' in close_section


# ── 5.3 + 5.14 — UndoToast lifecycle + resize ────────────────────────────
def test_undo_toast_has_resize_filter():
    from ui import undo_toast
    src = inspect.getsource(undo_toast)
    assert 'eventFilter' in src
    assert 'QEvent.Type.Resize' in src
    assert 'setMinimumWidth' in src and 'setMaximumWidth' in src
    assert 'setFixedWidth' not in inspect.getsource(undo_toast.UndoToast._reposition)


def test_undo_toast_handles_parent_destroyed():
    from ui import undo_toast
    src = inspect.getsource(undo_toast)
    assert 'parent.destroyed.connect' in src
    assert '_on_parent_destroyed' in src


def test_undo_toast_dismiss_deletes_before_hide():
    from ui import undo_toast
    src = inspect.getsource(undo_toast.UndoToast._dismiss)
    # deleteLater() must appear before hide() in the source.
    assert src.index('deleteLater') < src.index('self.hide')


# ── 5.9 — QPainter finally ───────────────────────────────────────────────
def test_tray_fallback_icon_wraps_painter_in_finally():
    from modules import tray
    src = inspect.getsource(tray._create_fallback_icon)
    assert 'try:' in src and 'finally:' in src
    assert 'painter.end()' in src


# ── 5.8 — tray.stop() balloon cleanup ────────────────────────────────────
def test_tray_stop_detaches_context_menu():
    from modules import tray
    src = inspect.getsource(tray.stop)
    assert 'setContextMenu(None)' in src
    assert 'processEvents' in src


# ── 5.6 — root closeEvent calls main_window.cleanup() ────────────────────
def test_root_closeevent_calls_main_window_cleanup():
    main_src = (Path(__file__).resolve().parent.parent / 'main.py').read_text(
        encoding='utf-8',
    )
    # Find the _RootWindow.closeEvent and verify it references cleanup().
    close_section = main_src.split('class _RootWindow')[1].split('\nclass ')[0]
    assert 'main_window.cleanup' in close_section or "cleanup = getattr(main_window" in close_section


# ── 5.12 — nested exec is application-modal ──────────────────────────────
def test_record_form_expand_popup_is_application_modal():
    from ui.redesign import record_form
    src = inspect.getsource(record_form.RecordForm._on_expand_field)
    assert 'ApplicationModal' in src


# ── 5.13 — history_window name-map cache ─────────────────────────────────
def test_history_window_caches_name_map():
    from ui import history_window
    src = inspect.getsource(history_window)
    assert '_name_map_cache' in src
    assert '_invalidate_name_map_cache' in src


# ── 5.16 — dialog_service fast path on GUI thread ────────────────────────
def test_dialog_service_has_gui_thread_predicate():
    from ui import dialog_service
    assert hasattr(dialog_service, '_on_gui_thread')
    src = inspect.getsource(dialog_service.show_error)
    # The body must include the direct-call branch guarded by the predicate.
    assert '_on_gui_thread()' in src
    assert 'QMessageBox.critical' in src


# ── 5.18 — inspector super() before attrs ────────────────────────────────
def test_issue_inspector_calls_super_before_attrs():
    from ui.redesign import import_issue_inspector
    src = inspect.getsource(import_issue_inspector.IssueInspectorWindow.__init__)
    # super().__init__ must appear before the first self._report assignment.
    assert src.index('super().__init__(parent)') < src.index('self._report = report')


# ── 5.19 — base_window close visibility ──────────────────────────────────
def test_base_window_publishes_health_degraded_on_cleanup_failure():
    from ui import base_window
    src = inspect.getsource(base_window.BaseWindow.closeEvent)
    assert 'DB_HEALTH_DEGRADED' in src


# ── 5.17 — settings restore-backup flicker documented ────────────────────
def test_settings_restore_backup_documents_setwindowflag_risk():
    src = (Path(__file__).resolve().parent.parent / 'ui' /
           'settings_window.py').read_text(encoding='utf-8')
    # The commentary must reference the flag-flip flicker trade-off so
    # a future refactor knows the existing behaviour is intentional.
    assert 'setWindowFlag' in src
    assert 'flicker' in src.lower() or 'jump' in src.lower()


# ── 5.15 — first_run Test Connection is non-blocking ─────────────────────
def test_first_run_test_connection_uses_qthread():
    from ui import first_run_dialog
    # _RolePage._on_test_connection should reference QThread for the probe.
    src = inspect.getsource(first_run_dialog._RolePage._on_test_connection)
    assert 'QThread' in src
    assert 'pyqtSignal' in src
