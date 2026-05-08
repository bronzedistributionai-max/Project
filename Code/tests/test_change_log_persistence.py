"""Step 43 / R4-5: change_log SQLite persistence + restore on startup."""

import pytest

from modules import database
from server import rpc_app


@pytest.fixture
def env(tmp_path):
    db_path = tmp_path / "clog.db"
    database._db_path = db_path
    database._is_shutting_down = False
    if hasattr(database._local, "conn"):
        database._local.conn = None
    database.initialize(db_path)
    # Reset rpc_app state
    with rpc_app._changes_lock:
        rpc_app._change_seq = 0
        rpc_app._change_log.clear()
    rpc_app._change_subscribed = False
    rpc_app._change_persistence_enabled = False
    yield db_path
    database.close_all()
    # Teardown must also clear persistence + change-log state so the
    # NEXT test's fixture starts on a clean slate. Without this, tests
    # downstream that don't enable persistence themselves still see
    # ``_change_persistence_enabled=True`` and the dedup in M4 finds
    # entries from a prior test — both flip correct test behaviour
    # into spurious failures.
    rpc_app._change_persistence_enabled = False
    with rpc_app._changes_lock:
        rpc_app._change_seq = 0
        rpc_app._change_log.clear()


def test_ensure_table_creates_change_log(env):
    rpc_app._ensure_change_log_table()
    assert rpc_app._change_persistence_enabled is True
    conn = database.get_connection()
    cols = [r[1] for r in conn.execute("PRAGMA table_info(change_log)")]
    assert {"seq", "ts", "kind", "payload_json"}.issubset(set(cols))


def test_record_change_persists_row(env):
    rpc_app._ensure_change_log_table()
    rpc_app.record_change(kind="case_updated", payload={"id": 7})
    conn = database.get_connection()
    rows = conn.execute("SELECT seq, kind, payload_json FROM change_log").fetchall()
    assert len(rows) == 1
    assert rows[0]["kind"] == "case_updated"
    assert "7" in rows[0]["payload_json"]


def test_restore_from_db_advances_seq(env):
    rpc_app._ensure_change_log_table()
    rpc_app.record_change(kind="case_added")
    rpc_app.record_change(kind="case_updated")
    rpc_app.record_change(kind="case_deleted")
    last_seq = rpc_app._change_seq
    assert last_seq == 3

    # Simulate a server restart: clear in-memory state, then restore.
    with rpc_app._changes_lock:
        rpc_app._change_seq = 0
        rpc_app._change_log.clear()

    rpc_app._restore_change_log_from_db()
    assert rpc_app._change_seq == last_seq
    assert len(rpc_app._change_log) == 3
    kinds = [e["kind"] for e in rpc_app._change_log]
    assert kinds == ["case_added", "case_updated", "case_deleted"]


def test_persistence_disabled_means_no_op(env):
    rpc_app._change_persistence_enabled = False
    # Should not raise
    rpc_app.record_change(kind="case_updated", payload=None)
    rpc_app._restore_change_log_from_db()


def test_record_change_rolls_back_seq_on_persist_failure(env, monkeypatch):
    """error.md #23 — persist-first atomicity.

    If the on-disk INSERT fails (disk full, locked file, schema drift),
    ``record_change`` must:
      1. Roll back ``_change_seq`` so the failed seq isn't consumed.
      2. NOT append the entry to the in-memory deque — readers must
         never observe an event that wasn't durably persisted.
      3. Re-raise so the caller knows the event is lost.

    Without this, the process could hand out seq=N to a failed write,
    then hand out seq=N+1 to a later write that succeeded. On restart,
    ``_change_seq`` restores from disk = N (the failed write's seq was
    never persisted, so max(disk) = previous success < N). The very
    next event would reuse seq=N+1 — silent corruption of any client
    holding last_seq=N+1 from before the crash."""
    rpc_app._ensure_change_log_table()
    # Successful write as baseline.
    seq_before = rpc_app.record_change(kind="case_added", payload={"id": 1})
    assert seq_before == 1
    deque_len_before = len(rpc_app._change_log)

    # Break persistence on the NEXT call only, then restore so we can
    # verify the recovery path (subsequent successful write takes the
    # reclaimed seq).
    original_persist = rpc_app._persist_change

    def _boom(_entry):
        raise RuntimeError("simulated disk failure")

    monkeypatch.setattr(rpc_app, "_persist_change", _boom)
    with pytest.raises(RuntimeError):
        rpc_app.record_change(kind="case_updated", payload={"id": 2})

    # seq must NOT have advanced — the failed write's slot is reclaimed
    # so the next successful write reuses it (consistent with disk).
    assert rpc_app._change_seq == seq_before, (
        f"seq advanced to {rpc_app._change_seq} despite persist failure — "
        f"memory drifted ahead of disk (corruption hazard)"
    )
    # The failed entry must NOT be in the in-memory deque.
    assert len(rpc_app._change_log) == deque_len_before, (
        "deque accepted an entry that failed to persist — readers would "
        "observe a phantom event"
    )
    # Restore the real persist so the recovery path can run. Using
    # ``setattr`` directly (not monkeypatch) because we want the
    # restoration BEFORE teardown.
    monkeypatch.setattr(rpc_app, "_persist_change", original_persist)
    # A subsequent successful write takes the next seq cleanly.
    seq_after = rpc_app.record_change(kind="case_updated", payload={"id": 3})
    assert seq_after == seq_before + 1


def test_record_change_disabled_mode_does_not_raise_or_rollback(env):
    """When persistence is OFF, ``_persist_change`` returns early. The
    persist-first guard must treat that as success — the in-memory
    deque IS the source of truth. This preserves the legacy standalone
    behaviour where change_log lives only in memory."""
    rpc_app._change_persistence_enabled = False
    with rpc_app._changes_lock:
        rpc_app._change_seq = 0
        rpc_app._change_log.clear()
    seq = rpc_app.record_change(kind="case_added", payload={"id": 1})
    assert seq == 1
    assert len(rpc_app._change_log) == 1
    assert rpc_app._change_log[0]["kind"] == "case_added"


# ── error.md #32 (M4) — atomic change_log helper tests ─────────────────
def test_reserve_change_seq_in_txn_inserts_using_caller_conn(env):
    """Core M4 contract: the helper INSERTs into change_log using the
    passed connection, so a ``conn.commit()`` that follows commits
    BOTH the caller's write AND the change_log row as one transaction.
    A crash between the two INSERTs is now impossible."""
    rpc_app._ensure_change_log_table()
    from modules.database import get_connection
    conn = get_connection()
    with rpc_app._changes_lock:
        rpc_app._change_seq = 0
        rpc_app._change_log.clear()

    # Fake a caller's transaction: BEGIN, do some work, reserve a
    # change_log row, COMMIT.
    conn.execute('BEGIN IMMEDIATE')
    conn.execute(
        "INSERT INTO cases (mark_text, version) VALUES (?, 1)",
        ("Atomic Helper Test",),
    )
    entry = rpc_app.reserve_change_seq_in_txn(
        conn, kind='case_added', payload={'id': 1, 'test': True},
    )
    conn.commit()

    # Helper must have returned a non-None entry (persistence enabled).
    assert entry is not None
    assert entry['seq'] == 1
    assert entry['kind'] == 'case_added'
    # Row IS on disk in the same txn — exactly one seq=1 row.
    rows = conn.execute(
        "SELECT seq, kind FROM change_log WHERE seq=?", (entry['seq'],),
    ).fetchall()
    assert len(rows) == 1
    assert rows[0]['kind'] == 'case_added'


def test_reserve_returns_none_when_persistence_disabled(env):
    """Standalone / test mode (no change_log table) must be a no-op
    so the caller's existing commit path still works without any
    atomic-helper coupling."""
    rpc_app._change_persistence_enabled = False
    from modules.database import get_connection
    conn = get_connection()
    entry = rpc_app.reserve_change_seq_in_txn(
        conn, kind='case_added', payload={'id': 99},
    )
    assert entry is None, (
        f'expected None in standalone mode, got: {entry}'
    )


def test_rollback_reserved_change_undoes_seq_allocation(env):
    """When the caller's transaction is rolled back, the reserved seq
    must be released so a subsequent successful write picks it up
    again. Without this, a failed caller creates a permanent gap in
    the seq series that clients observe as "missing event"."""
    rpc_app._ensure_change_log_table()
    from modules.database import get_connection
    conn = get_connection()
    with rpc_app._changes_lock:
        rpc_app._change_seq = 10  # pre-existing seq high-water

    conn.execute('BEGIN IMMEDIATE')
    entry = rpc_app.reserve_change_seq_in_txn(
        conn, kind='case_updated', payload={'id': 7},
    )
    assert entry is not None
    assert entry['seq'] == 11
    # Caller decides to abort.
    conn.rollback()
    rpc_app.rollback_reserved_change(entry)
    # Seq reclaimed — the next reserve picks it up again.
    with rpc_app._changes_lock:
        assert rpc_app._change_seq == 10


def test_record_change_dedup_against_recent_atomic_entry(env):
    """The event_bus subscriber path (``record_change``) dedups against
    an in-memory entry with identical (kind, payload) recorded within
    the last second — this prevents a double-INSERT when the caller
    used the atomic helper AND the legacy event_bus path still fires
    for local UI subscribers."""
    rpc_app._ensure_change_log_table()
    from modules.database import get_connection
    conn = get_connection()
    with rpc_app._changes_lock:
        rpc_app._change_seq = 0
        rpc_app._change_log.clear()

    # Atomic helper records seq=1.
    conn.execute('BEGIN IMMEDIATE')
    conn.execute(
        "INSERT INTO cases (mark_text, version) VALUES (?, 1)",
        ("Dedup Test",),
    )
    entry = rpc_app.reserve_change_seq_in_txn(
        conn, kind='case_added', payload={'id': 42},
    )
    conn.commit()
    rpc_app.publish_change_after_commit(entry)

    seq_before = rpc_app._change_seq
    # Legacy subscriber fires record_change with the SAME (kind, payload).
    returned_seq = rpc_app.record_change(
        kind='case_added', payload={'id': 42},
    )
    # Dedup kicked in — seq didn't advance, returned value is the
    # existing atomic entry's seq.
    assert rpc_app._change_seq == seq_before, (
        'record_change allocated a new seq for a duplicate event — '
        'dedup missed, change_log will have two rows for one case'
    )
    assert returned_seq == entry['seq']
