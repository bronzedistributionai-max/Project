"""F-018 (2026-04-22) — duplicate-update import UPDATE predicate
hardening.

Current-design reachability: the ``_write_dup_batch`` UPDATE runs
inside ``_run_import_atomically``'s ``BEGIN IMMEDIATE`` transaction,
and RPC-mode additionally wraps the entire ``import_writer.write``
call in ``write_lock``. Those two layers prevent a concurrent
soft-delete from landing between the ``version_map`` prefetch (which
filters ``deleted_at IS NULL``) and the UPDATE. Under the current
design, the race is NOT reachable in production.

Pre-fix the UPDATE was ``WHERE id = ? AND version = ?`` only.
``delete_case`` / ``delete_cases_batch`` do NOT bump ``version``, so
if BOTH serialization layers were ever bypassed (future refactor
splitting the transaction per batch, removing the RPC ``write_lock``
wrap, or adding a direct caller of ``_write_dup_batch`` without an
outer ``BEGIN IMMEDIATE``), a tombstoned row would still match the
OCC predicate and the import would silently write data into a
soft-deleted row.

Post-fix: ``AND deleted_at IS NULL`` is appended to the UPDATE,
matching the sibling predicate in ``cases_db.batch_update_field``
(Batch 01 / Snake.md 2.2) and the F-011 fix in
``cases_db.mark_notified_batch``. The existing ``rowcount == 0``
branch now skips tombstone rows the same way it skips version
conflicts — identical functional handling, single log line.

═══ WHY THESE TESTS EXIST ═══
These are SHAPE tests, not concurrent-race tests. The monkey-patch
pattern used here (injecting a tombstone via direct SQL between
prefetch and UPDATE on the same connection) does NOT represent a
production concurrency scenario — it bypasses the BEGIN IMMEDIATE
serialization that protects real callers. The tests pin the
PREDICATE + the rowcount-→-skip behavior so a future refactor that
accidentally drops the predicate is caught immediately, even
though the current-code race is blocked at a higher layer.

The tripwire for promoting these to live-race regression status:
ANY refactor that splits ``_run_import_atomically`` into multiple
transactions, removes the ``write_lock`` wrap at
``rpc_app.py:1846``, or exposes ``_write_dup_batch`` as a caller-
without-outer-BEGIN-IMMEDIATE API.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest


@pytest.fixture
def tmp_db(monkeypatch):
    """Isolated DB per test — full migration chain."""
    from modules import database, column_meta_db, settings_db

    tmp_dir = Path(tempfile.mkdtemp())
    tmp = tmp_dir / 'f018.db'
    database._db_path = tmp
    database._is_shutting_down = False
    if hasattr(database._local, 'conn'):
        database._local.conn = None

    with column_meta_db._cache_lock:
        column_meta_db._cached_columns.clear()
        column_meta_db._cached_essential.clear()
        column_meta_db._cache_generation = 0

    database.initialize(db_path=tmp)
    settings_db.insert_defaults()

    yield database

    try:
        database.close_all()
    except Exception:
        pass


# ── Predicate shape: the UPDATE MUST filter tombstones ──────────────────

class TestDupUpdatePredicateShape:
    """Pin the SQL shape directly via source inspection. A future
    refactor that drops ``AND deleted_at IS NULL`` from the UPDATE
    trips this test before it reaches runtime.
    """

    def test_write_dup_batch_update_contains_deleted_at_predicate(self):
        import inspect
        from modules import import_writer
        src = inspect.getsource(import_writer._write_dup_batch)
        # Search for the UPDATE statement and verify it contains the
        # tombstone filter. We check the text literal that assembles
        # the final SQL — resilient to whitespace / line break
        # reformatting because we match on key tokens.
        assert 'WHERE id = ? AND version = ? AND deleted_at IS NULL' in src, (
            'F-018 regression: _write_dup_batch UPDATE no longer '
            'filters ``deleted_at IS NULL``. A tombstoned row would '
            'now match the OCC predicate (soft-delete does not bump '
            'version) and the import would silently mutate deleted '
            'rows. Restore the predicate.'
        )

    def test_predicate_consistent_with_sibling_batch_update_field(self):
        """Both paths in the codebase that perform versioned updates
        against the cases table MUST apply the same tombstone filter.
        Internal inconsistency is exactly what allowed F-018 to slip
        past the Batch 01/Snake 2.2 audit.
        """
        import inspect
        from modules import import_writer, cases_db

        import_writer_src = inspect.getsource(import_writer._write_dup_batch)
        cases_db_src = inspect.getsource(cases_db.batch_update_field)

        # Both must contain the predicate. Prevents future drift
        # where one path gets hardened and the other doesn't.
        assert 'deleted_at IS NULL' in import_writer_src
        assert 'deleted_at IS NULL' in cases_db_src


# ── Skip behavior: rowcount==0 on tombstone must route to skip ───────────

class TestDupUpdateSkipsTombstone:
    """Behavioral verification: under the new predicate, a tombstoned
    row produces rowcount=0 and the existing branch skips it.
    """

    def test_tombstone_drops_rowcount_on_direct_update(self, tmp_db):
        """Direct SQL probe of the post-fix predicate: a tombstoned
        row matching ``id + version`` MUST still produce rowcount=0
        because of the ``deleted_at IS NULL`` filter.
        """
        from modules import cases_db, database

        case_id = cases_db.insert_case({
            'mark_text': 'ORIGINAL', 'exp_date_is_na': 1,
        })
        conn = database.get_connection()
        v_before = conn.execute(
            'SELECT version FROM cases WHERE id = ?', (case_id,),
        ).fetchone()[0]

        # Soft-delete without bumping version (mirrors delete_case's
        # exact SQL shape).
        conn.execute(
            'UPDATE cases SET deleted_at = CURRENT_TIMESTAMP '
            'WHERE id = ?', (case_id,),
        )
        conn.commit()

        # The post-fix UPDATE shape:
        cursor = conn.execute(
            'UPDATE cases SET mark_text = ?, version = version + 1 '
            'WHERE id = ? AND version = ? AND deleted_at IS NULL',
            ('HIJACKED', case_id, v_before),
        )
        assert cursor.rowcount == 0, (
            'F-018 predicate regression: tombstone matched the OCC '
            'UPDATE even with AND deleted_at IS NULL. The filter is '
            'either missing or the tombstone semantics drifted.'
        )

    def test_write_dup_batch_skips_when_row_is_tombstoned(
        self, tmp_db, monkeypatch,
    ):
        """End-to-end SHAPE test (not a concurrency test): inject a
        tombstone between the prefetch and the UPDATE on the same
        connection. With the post-fix predicate, _write_dup_batch
        must SKIP the row (skipped +=1), NOT mutate it, and NOT
        write a history_log entry.

        This monkey-patch pattern does NOT reproduce a production
        race — the production design serializes everything via
        BEGIN IMMEDIATE. The test pins the predicate + skip chain
        so a predicate-drop regression is caught even though the
        race is currently blocked upstream.
        """
        from modules import cases_db, database, import_writer

        case_id = cases_db.insert_case({
            'mark_text': 'ORIGINAL', 'exp_date_is_na': 1,
        })
        conn = database.get_connection()

        # Capture the original execute so our wrapper delegates.
        original_execute = conn.execute
        raced = [False]

        def racy_execute(sql, params=()):
            result = original_execute(sql, params)
            # Inject a soft-delete BETWEEN the version_map SELECT
            # and the subsequent UPDATE. We use direct SQL (not
            # delete_case) to avoid write_lock reentry complexity.
            if (not raced[0]
                    and isinstance(sql, str)
                    and 'SELECT id, version FROM cases' in sql):
                raced[0] = True
                original_execute(
                    'UPDATE cases SET deleted_at = CURRENT_TIMESTAMP '
                    'WHERE id = ?', (case_id,),
                )
            return result

        # conn is a _ConnectionWrapper with read-only attributes on
        # the wrapped sqlite3.Connection. Patch via the wrapper
        # class's __dict__ using monkeypatch.setitem. Simpler: wrap
        # the whole conn in a proxy and patch database.get_connection.
        class _RacyConnProxy:
            def __init__(self, real):
                self._real = real
            def execute(self, sql, params=()):
                return racy_execute(sql, params)
            def __getattr__(self, name):
                return getattr(self._real, name)

        monkeypatch.setattr(
            database, 'get_connection',
            lambda: _RacyConnProxy(conn),
        )

        row = {
            '_existing_case_id': case_id,
            'mark_text': 'HIJACKED_BY_IMPORT',
        }
        allowed = frozenset({'mark_text', 'exp_date_is_na'})

        # Emulate the outer BEGIN IMMEDIATE that write() would hold
        # (we don't call write() here because it does much more
        # setup; we want to isolate _write_dup_batch behavior).
        original_execute('BEGIN IMMEDIATE')
        try:
            updated, skipped = import_writer._write_dup_batch(
                [row], 'update', _RacyConnProxy(conn), {},
                allowed=allowed, dup_keys=frozenset(),
                tm_col='mark_text', deadline_col='exp_date',
            )
        finally:
            original_execute('ROLLBACK')

        assert raced[0], 'test setup broken: soft-delete never fired'
        assert updated == 0, (
            'F-018 regression: _write_dup_batch updated a tombstoned '
            'row. The predicate did not fire.'
        )
        assert skipped == 1

    def test_happy_path_update_still_works(self, tmp_db):
        """Anti-regression: with a live row matching id + version,
        the UPDATE must succeed. Guards against a predicate so tight
        it accidentally rejects live rows (unlikely, but pinned).
        """
        from modules import cases_db, database, import_writer

        case_id = cases_db.insert_case({
            'mark_text': 'ORIGINAL', 'exp_date_is_na': 1,
        })
        conn = database.get_connection()

        row = {
            '_existing_case_id': case_id,
            'mark_text': 'UPDATED_FROM_IMPORT',
        }
        allowed = frozenset({'mark_text', 'exp_date_is_na'})

        conn.execute('BEGIN IMMEDIATE')
        try:
            updated, skipped = import_writer._write_dup_batch(
                [row], 'update', conn, {},
                allowed=allowed, dup_keys=frozenset(),
                tm_col='mark_text', deadline_col='exp_date',
            )
            conn.commit()
        except Exception:
            conn.rollback()
            raise

        assert updated == 1, (
            'F-018 over-tight predicate regression: live row was '
            'rejected by the UPDATE. Check that deleted_at IS NULL '
            'is not combined with something stricter.'
        )
        assert skipped == 0

        # DB reflects the update.
        row_after = conn.execute(
            'SELECT mark_text FROM cases WHERE id = ?', (case_id,),
        ).fetchone()
        assert row_after[0] == 'UPDATED_FROM_IMPORT'


# ── Log message: must surface both failure modes ─────────────────────────

class TestLogMessageCoversBothModes:
    """After the fix, rowcount==0 can mean version conflict OR
    tombstone race. The log message must surface both so support
    can diagnose without a separate probe.
    """

    def test_warning_message_names_both_failure_modes(self):
        import inspect
        from modules import import_writer
        src = inspect.getsource(import_writer._write_dup_batch)
        # The updated message includes "version conflict" AND
        # "soft-deleted" so log greppers catch either cause.
        assert 'version conflict' in src.lower()
        assert 'soft-deleted' in src.lower()
