"""Batch 04 — write_lock hygiene + lifecycle polish regression tests.

Covers Snake.md findings 2.5, 2.13, 2.15, 3.22, 3.23.

Each test pins a specific invariant:
  2.5   Every non-cases writer acquires utils.write_lock.write_lock.
  2.13  settings_db hooks fire INSIDE the write_lock block.
  2.15  status_db.delete splits live vs tombstone counts in the error.
  3.22  rpc_app._token reads are guarded by _token_lock.
  3.23  main.py registers a SIGTERM handler.
"""

from __future__ import annotations

import inspect
import re

import pytest

from modules import cases_db, mapping_db, settings_db, status_db


# ── 2.5 / 2.13 — writers call write_lock ─────────────────────────────────
def _source_acquires_write_lock(func) -> bool:
    """Heuristic: the function's source references ``write_lock`` at the
    statement level (comments do not count). We strip comments so the
    test measures runtime behaviour rather than documentation.
    """
    src = inspect.getsource(func)
    code_only = '\n'.join(
        line for line in src.splitlines()
        if not line.lstrip().startswith('#')
    )
    return 'write_lock' in code_only


def test_settings_db_writers_take_write_lock():
    for func in (settings_db.set_value, settings_db.set_many, settings_db.upsert):
        assert _source_acquires_write_lock(func), (
            'settings_db.%s does not acquire write_lock — 2.5 regressed.'
            % func.__name__
        )


def test_status_db_writers_take_write_lock():
    for func in (status_db.add, status_db.update, status_db.delete):
        assert _source_acquires_write_lock(func), (
            'status_db.%s does not acquire write_lock.' % func.__name__
        )


def test_mapping_db_writers_take_write_lock():
    for func in (
        mapping_db.save_mapping,
        mapping_db.save_all,
        mapping_db.clear_mapping,
    ):
        assert _source_acquires_write_lock(func), (
            'mapping_db.%s does not acquire write_lock.' % func.__name__
        )


def test_history_db_writers_take_write_lock():
    from modules import history_db
    for func in (history_db.log, history_db.log_notification):
        assert _source_acquires_write_lock(func), (
            'history_db.%s does not acquire write_lock.' % func.__name__
        )
    # log_batch_delete uses a conditional context — presence of
    # ``write_lock`` (via the owns_conn branch) is enough.
    assert _source_acquires_write_lock(history_db.log_batch_delete)


def test_column_meta_writers_take_write_lock():
    from modules import column_meta_db
    for func in (
        column_meta_db.add_column,
        column_meta_db.rename_column,
        column_meta_db.delete_column,
        column_meta_db.set_essential_role,
        column_meta_db.reorder_columns,
        column_meta_db.update_column_type,
        column_meta_db.set_visibility,
    ):
        assert _source_acquires_write_lock(func), (
            'column_meta_db.%s does not acquire write_lock.' % func.__name__
        )


def test_settings_upsert_reentrant_inside_write_lock(fresh_db):
    """Runtime check: settings writer works when the caller ALREADY
    holds write_lock (reentrant RLock contract preserved — the common
    case is a cases_db write that nests a settings write via a cache
    hook). ``upsert`` is the writer we use because ``fresh_db`` does
    not seed defaults, so ``set_value`` would hit the "key not found"
    guard.
    """
    from utils.write_lock import write_lock
    with write_lock:
        # Must NOT deadlock. RLock is the correct tool.
        settings_db.upsert('batch04_ui_pref', 'value_a')
    # Same lock re-entered — still must not deadlock.
    with write_lock:
        settings_db.upsert('batch04_ui_pref', 'value_b')
    # Value visible from get().
    assert settings_db.get('batch04_ui_pref') == 'value_b'


# ── 2.15 — status_db.delete distinguishes live vs tombstone ──────────────
def test_status_delete_live_count_message(fresh_db):
    """Blocking on live cases names them explicitly."""
    from utils.exceptions import DatabaseError
    sid = status_db.add('TestStatus')
    cases_db.insert_case({'mark_text': 'LIVE_S', 'status_id': sid})
    with pytest.raises(DatabaseError, match='live case'):
        status_db.delete(sid)


def test_status_delete_tombstone_message(fresh_db):
    """Blocking on tombstones names them as recently-deleted."""
    from utils.exceptions import DatabaseError
    sid = status_db.add('TestStatusTomb')
    cid = cases_db.insert_case({'mark_text': 'TOMB_S', 'status_id': sid})
    cases_db.delete_case(cid)
    with pytest.raises(DatabaseError, match='recently-deleted'):
        status_db.delete(sid)


def test_status_delete_empty_succeeds(fresh_db):
    sid = status_db.add('EmptyStatus')
    # No cases attached — delete succeeds.
    status_db.delete(sid)
    assert status_db.get_by_id(sid) is None


# ── 3.22 — rpc_app _token lock ───────────────────────────────────────────
def test_rpc_app_exposes_token_lock():
    from server import rpc_app
    assert hasattr(rpc_app, '_token_lock'), (
        'rpc_app._token_lock missing — 3.22 regressed.'
    )


def test_rpc_app_check_auth_uses_token_lock():
    from server import rpc_app
    src = inspect.getsource(rpc_app._check_auth)
    assert '_token_lock' in src, (
        '_check_auth does not snapshot _token under _token_lock.'
    )


def test_rpc_app_configure_uses_token_lock():
    from server import rpc_app
    src = inspect.getsource(rpc_app.configure)
    assert '_token_lock' in src, (
        'configure() does not serialise _token writes under _token_lock.'
    )


# ── 3.23 — SIGTERM handler ───────────────────────────────────────────────
def test_main_registers_sigterm_handler():
    from pathlib import Path
    main_src = (Path(__file__).resolve().parent.parent / 'main.py').read_text(
        encoding='utf-8'
    )
    assert re.search(
        r'signal\.signal\(\s*signal\.SIGTERM\s*,', main_src,
    ), 'main.py does not register a SIGTERM handler — 3.23 regressed.'


def test_main_also_registers_sigbreak_on_windows():
    """On Windows we route Ctrl+Break / Task-Manager End Task to the
    same _quit_app path so shutdown is always graceful."""
    from pathlib import Path
    main_src = (Path(__file__).resolve().parent.parent / 'main.py').read_text(
        encoding='utf-8'
    )
    assert 'SIGBREAK' in main_src
