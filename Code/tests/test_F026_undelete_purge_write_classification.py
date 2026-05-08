"""2026-04-24 — regression tests for AUDIT finding F-026.

F-026: ``cases_db.undelete_case``, ``cases_db.undelete_cases_batch``,
and ``cases_db.purge_old_deletions`` are real mutators — each opens
``BEGIN IMMEDIATE`` under ``write_lock`` and runs ``UPDATE`` /
``DELETE`` on ``cases``. But ``server/rpc_app.py`` classifies them
under ``READ_FUNCTIONS`` so the dispatcher's write-path fast-fail is
SKIPPED. When a long import holds the global write slot, a
restore/purge RPC from the client blocks INSIDE the mutator's own
``write_lock.acquire()`` instead of returning ``ImportInProgress``
immediately.

Client-side impact: ``api_client.call`` default timeout is 60 s and
non-idempotent post-send failures are not retried. So the Undo toast
(``ui/common_actions.py``) can surface a timeout/failure to the user
while the server-side restore keeps waiting behind the write gate and
eventually commits after the import finishes. The user saw "undo
failed", then the row comes back later on its own — a confusing
delayed-mutation UX.

The fix moves all three from ``READ_FUNCTIONS["cases_db"]`` to
``WRITE_FUNCTIONS["cases_db"]``. The dispatcher's
``is_write_function`` check (line 2022) then engages the 2-second
``write_lock.acquire`` attempt → ``ImportInProgress`` fast-fail → the
client sees a structured busy signal instead of a hanging request.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


# ── Classification guard: mutators must be writes, not reads ──────────

def test_undelete_case_is_classified_as_write():
    """F-026 regression: undelete_case acquires write_lock, runs
    BEGIN IMMEDIATE + UPDATE. It MUST be in WRITE_FUNCTIONS so the
    dispatcher's fast-fail path engages when an import is active."""
    from server import rpc_app

    assert 'undelete_case' in rpc_app.WRITE_FUNCTIONS.get('cases_db', set()), (
        'F-026 regression: undelete_case is missing from '
        'WRITE_FUNCTIONS["cases_db"]. Without this classification the '
        'RPC bypasses the 2-second write-slot timeout and can block on '
        'write_lock behind an in-progress import until the client '
        "times out."
    )
    assert 'undelete_case' not in rpc_app.READ_FUNCTIONS.get('cases_db', set()), (
        'F-026 regression: undelete_case is still in READ_FUNCTIONS. '
        'A function cannot live in both — the dispatcher keys off '
        'is_write_function(); a duplicated entry is ambiguous.'
    )


def test_undelete_cases_batch_is_classified_as_write():
    """Same reasoning as undelete_case — the batch variant has the
    same write_lock + BEGIN IMMEDIATE pattern."""
    from server import rpc_app

    assert 'undelete_cases_batch' in rpc_app.WRITE_FUNCTIONS.get('cases_db', set())
    assert 'undelete_cases_batch' not in rpc_app.READ_FUNCTIONS.get('cases_db', set())


def test_purge_old_deletions_is_classified_as_write():
    """purge_old_deletions hard-deletes rows past the retention
    window — unambiguously a write."""
    from server import rpc_app

    assert 'purge_old_deletions' in rpc_app.WRITE_FUNCTIONS.get('cases_db', set())
    assert 'purge_old_deletions' not in rpc_app.READ_FUNCTIONS.get('cases_db', set())


# ── Dispatcher-level proof: is_write_function recognises all three ────

def test_is_write_function_recognises_restore_purge():
    """Direct check against the classifier the dispatcher calls at
    line 2022 of _dispatch_sync. If these three return False, the
    dispatcher will skip the ImportInProgress fast-fail path."""
    from server import rpc_app

    for fn in ('undelete_case', 'undelete_cases_batch', 'purge_old_deletions'):
        assert rpc_app.is_write_function('cases_db', fn), (
            f'F-026 regression: is_write_function("cases_db", {fn!r}) '
            f'returned False. The dispatcher will skip the write-slot '
            f'fast-fail and block on write_lock during imports.'
        )


# ── Union still intact: functions remain RPC-callable ─────────────────

def test_restore_purge_still_in_rpc_allowlist_union():
    """Moving a function between READ_FUNCTIONS and WRITE_FUNCTIONS
    must not drop it from the RPC-callable set — the union of both is
    the authentication surface. The Undo toast / scheduler cleanup /
    any legitimate caller must still reach the function."""
    from server import rpc_app

    for fn in ('undelete_case', 'undelete_cases_batch', 'purge_old_deletions'):
        assert rpc_app.is_allowed_function('cases_db', fn), (
            f'F-026 regression: is_allowed_function("cases_db", {fn!r}) '
            f'returned False. The classification fix must not drop the '
            f'function from the RPC allowlist — only move it between '
            f'READ and WRITE buckets.'
        )


# ── Sibling mutators already correctly classified as writes ───────────

def test_existing_mutators_remain_writes():
    """Sanity: the classification fix must not regress any already-
    correct write classification. The siblings of the F-026 trio
    (delete_case, batch_update_field, etc.) stay in WRITE_FUNCTIONS."""
    from server import rpc_app

    writes = rpc_app.WRITE_FUNCTIONS.get('cases_db', set())
    for fn in ('insert_case', 'update_case', 'delete_case',
               'delete_cases_batch', 'batch_update_field',
               'mark_notified'):
        assert fn in writes, (
            f'{fn!r} must remain in WRITE_FUNCTIONS["cases_db"]'
        )


# ── Mutator contract: the functions really do mutate ──────────────────

def test_mutators_actually_acquire_write_lock():
    """Source-level proof that the three functions DO mutate. If a
    future refactor converts any of them into a pure read, this test
    surfaces the change so the classification can be revisited."""
    import inspect
    from modules import cases_db

    for name in ('undelete_case', 'undelete_cases_batch',
                 'purge_old_deletions'):
        fn = getattr(cases_db, name)
        src = inspect.getsource(fn)
        assert 'write_lock' in src, (
            f'{name} no longer references write_lock — either the '
            f'function has become a read (re-classify!) or the '
            f'lock-acquire pattern changed (update this assertion).'
        )
        assert 'BEGIN IMMEDIATE' in src, (
            f'{name} no longer opens BEGIN IMMEDIATE — refactor may '
            f'have changed the transactional contract.'
        )
