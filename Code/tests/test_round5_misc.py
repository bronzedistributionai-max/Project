"""Round 5 (R5-2 / R5-4 / R5-5 / R5-9) — misc verifications.

Most R5 items were implemented in earlier rounds (R5-1/3/6/7/8/10).
This file covers the remaining behaviors.
"""

import re
from pathlib import Path

import pytest

from modules import database, scheduler
from server import rpc_app


PROJECT_ROOT = Path(__file__).resolve().parent.parent


# ── R5-2: closeEvent sets self._cancelled when user confirms ─────────────
def test_import_window_closeevent_sets_cancelled_flag():
    src = (PROJECT_ROOT / "ui" / "redesign" / "import_window.py").read_text(encoding="utf-8")
    # The closeEvent must call self._cancelled.set() inside the YES branch.
    # Search for the pattern within the closeEvent function body.
    m = re.search(r"def closeEvent\([^)]+\)[^\n]*:(.*?)def \w", src, re.S)
    assert m is not None
    body = m.group(1)
    assert "self._cancelled.set()" in body


# ── R5-4: change_log heartbeat job + helper ──────────────────────────────
def test_change_log_heartbeat_job_id_constant():
    assert hasattr(scheduler, "_CHANGE_LOG_HEARTBEAT_JOB_ID")
    assert scheduler._CHANGE_LOG_HEARTBEAT_JOB_ID == "change_log_heartbeat"


def test_run_change_log_heartbeat_no_op_when_disabled(monkeypatch):
    rpc_app._change_persistence_enabled = False
    # Should not raise
    scheduler._run_change_log_heartbeat()


def test_run_change_log_heartbeat_records_when_enabled(tmp_path):
    db_path = tmp_path / "hb.db"
    database._db_path = db_path
    database._is_shutting_down = False
    if hasattr(database._local, "conn"):
        database._local.conn = None
    database.initialize(db_path)
    try:
        # Reset state
        with rpc_app._changes_lock:
            rpc_app._change_seq = 0
            rpc_app._change_log.clear()
            # F-001 follow-up (2026-04-28): also reset _persisted_seq
            # — the /changes visibility cursor only advances forward, so
            # a leaked value from a peer test makes
            # current_change_seq() report a non-zero baseline and the
            # heartbeat-bumps-by-one assertion fails.
            rpc_app._persisted_seq = 0
        rpc_app._ensure_change_log_table()
        before = rpc_app.current_change_seq()
        scheduler._run_change_log_heartbeat()
        after = rpc_app.current_change_seq()
        assert after == before + 1
        assert rpc_app._change_log[-1]["kind"] == "heartbeat"
    finally:
        # P4 closure (2026-04-19): reset _change_persistence_enabled
        # in the same finally block so a random-order run cannot leak
        # ``True`` into a downstream test whose DB schema has no
        # change_log table — that would crash any cases_db write
        # going through reserve_change_seq_in_txn (F-13). Discovered
        # via the pytest-randomly stability proof on 2026-04-19.
        rpc_app._change_persistence_enabled = False
        with rpc_app._changes_lock:
            rpc_app._change_seq = 0
            rpc_app._change_log.clear()
            rpc_app._persisted_seq = 0
        database.close_all()


# ── R5-5: server clock sanity check ──────────────────────────────────────
def test_main_logs_clock_sanity_check():
    src = (PROJECT_ROOT / "main.py").read_text(encoding="utf-8")
    assert "R5-5" in src
    assert "_dt.now" in src or "datetime.now" in src
    assert "2024" in src and "2030" in src


# ── R5-9: v19 migration test compatibility (sanity) ──────────────────────
def test_history_log_has_ip_address_after_v19(tmp_path):
    db_path = tmp_path / "v19.db"
    database._db_path = db_path
    database._is_shutting_down = False
    if hasattr(database._local, "conn"):
        database._local.conn = None
    database.initialize(db_path)
    try:
        conn = database.get_connection()
        cols = [r[1] for r in conn.execute("PRAGMA table_info(history_log)")]
        assert "ip_address" in cols
        # Existing test_history_db.py inserts with the legacy 6-column shape;
        # ip_address is nullable so the legacy INSERT still works.
        from modules import history_db
        from utils.setting_keys import ChangeType
        conn.execute("INSERT INTO cases (mark_text, version) VALUES ('A', 1)")
        conn.commit()
        history_db.log(1, "field", "old", "new", ChangeType.UPDATE,
                       changed_by="legacy")  # no ip_address arg
        row = conn.execute(
            "SELECT changed_by, ip_address FROM history_log "
            "ORDER BY id DESC LIMIT 1"
        ).fetchone()
        assert row["changed_by"] == "legacy"
        assert row["ip_address"] is None
    finally:
        database.close_all()
