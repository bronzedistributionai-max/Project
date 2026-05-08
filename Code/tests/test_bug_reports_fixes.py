"""tests/test_bug_reports_fixes.py
============================================================================
Dedicated tests for the 10 bugs documented in bug_reports/ (BUG-01..BUG-10).

Each test exercises the exact scenario the bug report describes. The pattern
is: arrange the broken state, trigger the code path, assert the invariant
the fix promises. These tests would FAIL on the pre-fix code and PASS on
the post-fix code — they're proofs of the fix, not just regression coverage.

Run:
    python -m pytest tests/test_bug_reports_fixes.py -v
"""

from __future__ import annotations

import logging
import threading
import time

import pytest


# ═════════════════════════════════════════════════════════════════════════
# BUG-01 — UnboundLocalError in rebuild_fts_index on get_connection failure
# ═════════════════════════════════════════════════════════════════════════
def test_bug01_rebuild_fts_index_survives_get_connection_failure(
    fresh_db, monkeypatch, caplog
):
    """Pre-fix: get_connection() raising made the except handler reference
    an unbound `conn` → UnboundLocalError masked the real error.
    Post-fix: `conn = None` before try + `if conn is not None` guard makes
    the except handler log a warning cleanly."""
    from modules import database

    # Pretend the DB is in a broken state — get_connection raises.
    def _explode():
        raise RuntimeError("simulated DB shutdown during rebuild")

    monkeypatch.setattr(database, "get_connection", _explode)

    # Must NOT raise UnboundLocalError.
    with caplog.at_level(logging.WARNING, logger="modules.database"):
        database.rebuild_fts_index()

    warnings = [
        r for r in caplog.records
        if "rebuild_fts_index: failed" in r.getMessage()
    ]
    assert warnings, (
        "Expected a 'rebuild_fts_index: failed' warning — instead the "
        "except handler crashed (UnboundLocalError not guarded)."
    )


# ═════════════════════════════════════════════════════════════════════════
# BUG-02 — delete_case audit failure must roll back the UPDATE
# ═════════════════════════════════════════════════════════════════════════
def test_bug02_delete_case_rolls_back_when_audit_insert_fails(fresh_db):
    """Pre-fix: audit INSERT failure was logged as warning; conn.commit()
    then persisted the soft-delete without an audit row — legal gap.
    Post-fix: the audit failure re-raises, outer except rolls back the
    UPDATE, cases.deleted_at stays NULL."""
    from modules import cases_db, database

    cid = cases_db.insert_case({"mark_text": "AuditFail02", "country": "US"})

    # Force the audit INSERT to fail by dropping history_log entirely.
    # (insert_case above already committed its own history row.)
    conn = database.get_connection()
    conn.execute("DROP TABLE history_log")
    conn.commit()

    with pytest.raises(Exception):
        cases_db.delete_case(cid)

    # The UPDATE must have been rolled back.
    row = conn.execute(
        "SELECT deleted_at FROM cases WHERE id = ?", (cid,)
    ).fetchone()
    assert row is not None, "case row missing entirely"
    assert row[0] is None, (
        f"deleted_at should be NULL after audit-rollback, got {row[0]!r} "
        "— the soft-delete UPDATE was not rolled back."
    )


# ═════════════════════════════════════════════════════════════════════════
# BUG-03 — undelete_case audit failure must roll back the UPDATE
# ═════════════════════════════════════════════════════════════════════════
def test_bug03_undelete_case_rolls_back_when_audit_insert_fails(fresh_db):
    """Same pattern as BUG-02 but for the restore path."""
    from modules import cases_db, database

    cid = cases_db.insert_case({"mark_text": "AuditFail03", "country": "US"})
    cases_db.delete_case(cid)  # soft-delete first

    # Drop history_log to force undelete's audit INSERT to fail.
    conn = database.get_connection()
    conn.execute("DROP TABLE history_log")
    conn.commit()

    with pytest.raises(Exception):
        cases_db.undelete_case(cid)

    # deleted_at must still be set — the restore UPDATE was rolled back.
    row = conn.execute(
        "SELECT deleted_at FROM cases WHERE id = ?", (cid,)
    ).fetchone()
    assert row is not None
    assert row[0] is not None, (
        "deleted_at should remain set after audit-rollback "
        "— the restore UPDATE was not rolled back."
    )


# ═════════════════════════════════════════════════════════════════════════
# BUG-04 — undelete_cases_batch audit failure rolls back the batch
# ═════════════════════════════════════════════════════════════════════════
def test_bug04_undelete_batch_rolls_back_all_when_audit_fails(fresh_db):
    """Pre-fix: a mid-batch audit INSERT failure committed all UPDATEs but
    only a prefix of audit rows. Post-fix: raise propagates, outer except
    rolls back the full batch."""
    from modules import cases_db, database

    ids = [
        cases_db.insert_case({"mark_text": f"BatchFail{i}", "country": "US"})
        for i in range(5)
    ]
    for cid in ids:
        cases_db.delete_case(cid)

    # Drop history_log to force the batch audit to fail.
    conn = database.get_connection()
    conn.execute("DROP TABLE history_log")
    conn.commit()

    with pytest.raises(Exception):
        cases_db.undelete_cases_batch(ids)

    # All rows must still be soft-deleted — the entire batch UPDATE rolled back.
    rows = conn.execute(
        f"SELECT id, deleted_at FROM cases WHERE id IN "
        f"({','.join('?' * len(ids))})",
        ids,
    ).fetchall()
    assert all(r[1] is not None for r in rows), (
        "Some rows have deleted_at=NULL — the batch UPDATE was not fully "
        "rolled back, audit rows diverge from row state."
    )


# ═════════════════════════════════════════════════════════════════════════
# BUG-05 — rebuild_fts_triggers is idempotent (atomic wrapper)
# ═════════════════════════════════════════════════════════════════════════
def test_bug05_rebuild_fts_triggers_is_idempotent(fresh_db):
    """Verifies that repeated calls to rebuild_fts_triggers leave the DB in
    a consistent state: exactly 3 FTS triggers. The atomic wrapper ensures
    either all 3 are rebuilt or all 3 originals remain — never a partial
    state. A pre-fix implementation that used separate DROP+CREATE steps
    could leave the DB with 0 triggers if interrupted mid-way."""
    from modules import database

    conn = database.get_connection()

    def _count_fts_triggers():
        return conn.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='trigger' "
            "AND name LIKE 'cases_fts_%'"
        ).fetchone()[0]

    initial = _count_fts_triggers()
    assert initial == 3, f"Expected 3 initial FTS triggers, got {initial}"

    # Call rebuild multiple times — each must leave exactly 3 triggers.
    for i in range(3):
        database.rebuild_fts_triggers()
        count = _count_fts_triggers()
        assert count == 3, (
            f"After rebuild #{i + 1}: expected 3 triggers, got {count} "
            "— the atomic swap invariant is broken."
        )


def test_bug05_rebuild_fts_triggers_preserves_originals_on_inner_failure(
    fresh_db,
):
    """The key atomicity proof: if a CREATE TRIGGER raises mid-sequence,
    atomic_ddl_transaction rolls back the DROPs → all 3 original triggers
    remain. A pre-fix implementation would have left 0 triggers."""
    from modules import database

    conn = database.get_connection()

    initial_names = {
        row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='trigger' "
            "AND name LIKE 'cases_fts_%'"
        ).fetchall()
    }
    assert len(initial_names) == 3

    # sqlite3.Connection.execute is a C-level read-only slot and cannot be
    # monkey-patched. Use set_authorizer — SQLite's built-in per-statement
    # authorization hook — to deny the 2nd CREATE TRIGGER.
    # SQLITE_CREATE_TRIGGER = 7; returning SQLITE_DENY = 1 raises
    # sqlite3.DatabaseError("not authorized") from inside execute.
    raw = object.__getattribute__(conn, "_conn")

    def _authorizer(action, arg1, arg2, arg3, arg4):
        # action 7 = SQLITE_CREATE_TRIGGER; arg1 = trigger name
        if action == 7 and arg1 == "cases_fts_ad":
            return 1  # SQLITE_DENY
        return 0  # SQLITE_OK

    raw.set_authorizer(_authorizer)
    try:
        # rebuild_fts_triggers swallows its own exception internally
        database.rebuild_fts_triggers()
    finally:
        raw.set_authorizer(None)

    # After the failed rebuild, all 3 original triggers must still exist
    # (atomic_ddl_transaction rolled back the DROPs).
    final_names = {
        row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='trigger' "
            "AND name LIKE 'cases_fts_%'"
        ).fetchall()
    }
    assert final_names == initial_names, (
        f"Atomic rollback broken: triggers changed from "
        f"{sorted(initial_names)} to {sorted(final_names)}. "
        f"Pre-fix would have 0 triggers here."
    )


# ═════════════════════════════════════════════════════════════════════════
# BUG-06 — concurrent audit failures publish the alert exactly once
# ═════════════════════════════════════════════════════════════════════════
def test_bug06_concurrent_audit_failures_publish_alert_once(
    fresh_db, monkeypatch
):
    """Pre-fix: release-lock → check latch → publish → acquire lock → set
    latch. Two threads could observe latch=False simultaneously and both
    publish. Post-fix: latch set inside the same lock acquisition that
    tests the threshold → exactly one publisher."""
    from modules import database, history_db

    # Reset state so every failure crosses the threshold.
    with history_db._failure_lock:
        history_db._consecutive_failures = 0
        history_db._alert_shown = False
    threshold = history_db._FAILURE_ALERT_THRESHOLD

    # Count how many times event_bus.publish is called.
    publish_count = [0]
    count_lock = threading.Lock()

    def _counting_publish(event, data=None):
        with count_lock:
            publish_count[0] += 1

    from utils import event_bus
    monkeypatch.setattr(event_bus, "publish", _counting_publish)

    # Break the history_log so every log() call fails.
    conn = database.get_connection()
    conn.execute("DROP TABLE history_log")
    conn.commit()

    # Spawn enough threads to cross the threshold in parallel.
    NUM_THREADS = threshold + 5

    def _fail_log():
        try:
            history_db.log(1, "field", "old", "new", "UPDATE")
        except Exception:
            pass  # history_db.log is documented best-effort at the top level

    threads = [threading.Thread(target=_fail_log) for _ in range(NUM_THREADS)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=5)

    # At least one publish must have fired (threshold crossed).
    # But NEVER more than one — the latch must prevent duplicates.
    assert publish_count[0] >= 1, (
        f"Expected at least 1 publish after {NUM_THREADS} failures "
        f"crossing threshold={threshold}, got 0."
    )
    assert publish_count[0] == 1, (
        f"Expected exactly 1 publish (latch prevents duplicates), got "
        f"{publish_count[0]}. The TOCTOU race is still present."
    )


# ═════════════════════════════════════════════════════════════════════════
# BUG-07 — copy_attachment preserves old file on copy failure
# ═════════════════════════════════════════════════════════════════════════
def test_bug07_copy_attachment_preserves_old_file_on_failure(
    tmp_path, monkeypatch
):
    """Pre-fix: shutil.copy2(src, dest) truncates dest then fails → both
    old and new attachments gone. Post-fix: copy to .tmp + os.replace →
    old dest never truncated if copy fails."""
    import shutil
    from modules import file_manager

    # Redirect attachment folder into tmp_path so we don't touch real data.
    monkeypatch.setattr(file_manager, "CASE_FILES_DIR", tmp_path)

    case_id = 777
    subfolder = "receipts_certificates"
    attachment_folder = tmp_path / str(case_id) / subfolder
    attachment_folder.mkdir(parents=True)

    # Plant an existing valid attachment with a specific content.
    existing_name = "receipt.pdf"
    old_dest = attachment_folder / existing_name
    OLD_CONTENT = b"OLD_ATTACHMENT_VALID_BYTES_" * 100
    old_dest.write_bytes(OLD_CONTENT)

    # Prepare a source with the same filename (the replace scenario).
    src = tmp_path / existing_name
    src.write_bytes(b"NEW_CONTENT_should_never_land")

    # Sabotage shutil.copy2 to raise as if mid-copy.
    def _boom(*args, **kwargs):
        raise IOError("simulated disk/SMB fault mid-copy")

    monkeypatch.setattr(shutil, "copy2", _boom)

    # Call: must return None, old dest must be byte-identical.
    result = file_manager.copy_attachment(case_id, subfolder, str(src))
    assert result is None, "copy_attachment should signal failure with None"
    assert old_dest.exists(), "old attachment was destroyed by failed copy"
    assert old_dest.read_bytes() == OLD_CONTENT, (
        "old attachment bytes changed despite copy failure — the pre-fix "
        "truncate-then-copy behavior is still present."
    )
    # And: no .tmp residue.
    tmps = [p for p in attachment_folder.iterdir() if p.suffix == ".tmp"]
    assert not tmps, f"Unexpected .tmp residue: {tmps}"


# ═════════════════════════════════════════════════════════════════════════
# BUG-08 — _is_under rejects sibling-directory paths (no prefix match)
# ═════════════════════════════════════════════════════════════════════════
def test_bug08_is_under_rejects_sibling_directory():
    """Pre-fix: startswith('c:\\staging') accepted 'c:\\staging_backup\\x'.
    Post-fix: _is_under enforces a separator boundary."""
    import os
    from utils.upload_staging import _is_under

    # Exact match is allowed.
    assert _is_under(r"C:\staging", r"C:\staging") is True
    # Proper child is allowed.
    assert _is_under(r"C:\staging\sub\file.xlsx", r"C:\staging") is True
    # Case-insensitive on Windows via _normcase.
    assert _is_under(r"c:\STAGING\x", r"C:\staging") is True

    # The bug: sibling directory with same literal prefix must be REJECTED.
    assert _is_under(r"C:\staging_backup\x", r"C:\staging") is False, (
        "sibling directory C:\\staging_backup must not match parent "
        "C:\\staging — BUG-08 regression."
    )
    assert _is_under(r"C:\stagingX", r"C:\staging") is False
    # Totally unrelated path.
    assert _is_under(r"D:\elsewhere\file", r"C:\staging") is False


def test_bug08_is_already_staged_sibling_rejected(monkeypatch):
    """End-to-end: is_already_staged returns False for sibling paths even
    when they share a literal prefix."""
    from utils import upload_staging

    # Fake a staging config.
    monkeypatch.setattr(
        upload_staging, "_get_config",
        lambda: (r"\\server\TMFiles\_staging",
                 r"C:\TrademarkFiles\_staging"),
    )
    # Sibling under same parent → must be rejected.
    assert upload_staging.is_already_staged(
        r"C:\TrademarkFiles\_staging_backup\file.xlsx"
    ) is False
    # Legitimate staged path → still accepted.
    assert upload_staging.is_already_staged(
        r"C:\TrademarkFiles\_staging\abc\file.xlsx"
    ) is True


# ═════════════════════════════════════════════════════════════════════════
# BUG-09 — _poll_loop surfaces persistent HTTP 500 via sparse warning
# ═════════════════════════════════════════════════════════════════════════
def test_bug09_poll_loop_logs_persistent_http_500(caplog, monkeypatch):
    """Pre-fix: non-200 responses were skipped silently; a 500-loop would
    tie up the progress bar for the full 1-hour deadline with zero log
    trace. Post-fix: non-200 raises RuntimeError into the except block,
    the consecutive-error counter advances, and the sparse warning fires."""
    import requests
    from modules import api_client

    class _MockResp:
        def __init__(self, status, payload=None):
            self.status_code = status
            self._payload = payload or {}
            self.headers = {}

        def raise_for_status(self):
            if self.status_code >= 400:
                raise requests.HTTPError(f"{self.status_code}")

        def json(self):
            return self._payload

    class _MockSession:
        def post(self, url, timeout=None, **kw):
            return _MockResp(200, {"session_id": "bug09-sid-abcdef"})

        def get(self, url, timeout=None, **kw):
            return _MockResp(500)  # persistent server error

    monkeypatch.setattr(api_client, "_session", _MockSession())
    monkeypatch.setattr(api_client, "_base_url", "http://mock")

    with caplog.at_level(logging.WARNING, logger="modules.api_client"):
        handle = api_client._start_import_session({})
        # Let the poll thread take a couple of iterations.
        time.sleep(1.2)
        api_client._stop_import_session(handle)

    hits = [
        r for r in caplog.records
        if "progress fetch failed" in r.getMessage()
    ]
    assert hits, (
        "Expected a 'progress fetch failed' warning for persistent HTTP "
        "500 from /import/progress — the non-200 branch is silent."
    )


# ═════════════════════════════════════════════════════════════════════════
# BUG-10 — session_id missing / malformed → RPCError, not KeyError
# ═════════════════════════════════════════════════════════════════════════
def test_bug10_import_start_missing_session_id_raises_rpc_error(monkeypatch):
    """Pre-fix: r.json()['session_id'] raised KeyError / TypeError, leaking
    a stack trace into the UI. Post-fix: RPCError with a diagnostic message."""
    from modules import api_client
    from utils.exceptions import RPCError

    class _Resp:
        status_code = 200
        headers = {}

        def raise_for_status(self):
            pass

        def json(self):
            return {"foo": "bar"}  # no session_id!

    class _Session:
        def post(self, url, timeout=None, **kw):
            return _Resp()

    monkeypatch.setattr(api_client, "_session", _Session())
    monkeypatch.setattr(api_client, "_base_url", "http://mock")

    with pytest.raises(RPCError) as exc_info:
        api_client._start_import_session({})
    assert "session_id" in str(exc_info.value), (
        "RPCError message should mention session_id for operator debugging."
    )


def test_bug10_import_start_non_json_body_raises_rpc_error(monkeypatch):
    """Proxy returns an HTML error page with 200 → clean RPCError, not
    ValueError from json decoder."""
    from modules import api_client
    from utils.exceptions import RPCError

    class _Resp:
        status_code = 200
        headers = {}

        def raise_for_status(self):
            pass

        def json(self):
            raise ValueError("Expecting value: line 1 column 1 (char 0)")

    class _Session:
        def post(self, url, timeout=None, **kw):
            return _Resp()

    monkeypatch.setattr(api_client, "_session", _Session())
    monkeypatch.setattr(api_client, "_base_url", "http://mock")

    with pytest.raises(RPCError) as exc_info:
        api_client._start_import_session({})
    assert "non-JSON" in str(exc_info.value)


def test_bug10_import_start_null_session_id_raises_rpc_error(monkeypatch):
    """Server returns {"session_id": null} → RPCError, not a None sid
    that would silently be used in subsequent URL paths."""
    from modules import api_client
    from utils.exceptions import RPCError

    class _Resp:
        status_code = 200
        headers = {}

        def raise_for_status(self):
            pass

        def json(self):
            return {"session_id": None}

    class _Session:
        def post(self, url, timeout=None, **kw):
            return _Resp()

    monkeypatch.setattr(api_client, "_session", _Session())
    monkeypatch.setattr(api_client, "_base_url", "http://mock")

    with pytest.raises(RPCError):
        api_client._start_import_session({})
