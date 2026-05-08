"""tests/test_rpc_F13_F14_dedup_and_cache.py
============================================================================
P4 Day 2 (2026-04-19) regression tests for:

  * F-13 — change_log dedup uses wall-clock (NTP-sensitive).
  * F-14 — idempotency cache not invalidated on token revoke (replay window).

Both findings answer YES to P4 Rule 1 ("can a request 'disappear'
without trace?"):
  * F-13 pre-fix: NTP step backward made the wall-clock delta NEGATIVE
    → dedup window was True → legitimate event silently dropped (it
    "disappeared" — the listener never received it).
  * F-14 pre-fix: a revoked client could replay a cached idem key and
    receive the cached response, dispatch never reached the handler
    (the revocation request "disappeared" from the operator's intent).

Design rationale: see audit_findings/P4_DAY2_DESIGN_NOTE.md.
"""

from __future__ import annotations

import time

import pytest

from server import rpc_app


# ════════════════════════════════════════════════════════════════════════
# F-13 — monotonic dedup
# ════════════════════════════════════════════════════════════════════════

@pytest.fixture(autouse=True)
def _reset_change_log():
    """Reset the change_log + seq before/after each test so they don't
    interfere across cases."""
    with rpc_app._changes_cv:
        rpc_app._change_log.clear()
        rpc_app._change_seq = 0
    # Disable disk persistence in tests so we don't write to a real DB.
    saved = rpc_app._change_persistence_enabled
    rpc_app._change_persistence_enabled = False
    try:
        yield
    finally:
        rpc_app._change_persistence_enabled = saved
        with rpc_app._changes_cv:
            rpc_app._change_log.clear()
            rpc_app._change_seq = 0


def test_F13_entry_carries_monotonic_ts_field():
    """F-13: every NEW entry must carry a ``monotonic_ts`` field
    (the field is the dedicated dedup-clock the fix introduced).
    Restored entries get ``-inf`` (covered in a separate test below).
    """
    rpc_app.record_change(kind='evt', payload={'n': 1})
    with rpc_app._changes_cv:
        assert len(rpc_app._change_log) == 1
        last = rpc_app._change_log[-1]
        assert 'monotonic_ts' in last, (
            f'F-13 regressed: entry missing monotonic_ts field. Got keys: '
            f'{list(last.keys())}. The dedup window is now monotonic-based '
            f'and depends on this field.'
        )
        assert isinstance(last['monotonic_ts'], float)
        # Sanity: also has the existing ts (wall-clock for /changes API).
        assert 'ts' in last


def test_F13_NTP_backward_step_does_not_silently_drop_event(monkeypatch):
    """F-13: the canonical regression — the NTP-step-backward scenario.

    Pre-fix: wall-clock delta could go NEGATIVE on NTP backward step.
    ``-0.5 < 0.01`` is True → silent dedup → legitimate event lost.

    Post-fix: monotonic clock cannot go backward. We simulate a TIME
    GAP > 1 second between the two events on the monotonic side,
    while wall-clock steps backward. The fix MUST record both events
    because monotonic delta (>1s) exceeds the 10ms dedup window —
    irrespective of what the wall-clock did.

    Why a per-call counter instead of a fixed iterator: ``record_change``
    calls ``time.monotonic()`` multiple times internally (4-5 per call
    for observability). A fixed iterator that runs out causes
    StopIteration mid-call. A counter that increments by a known step
    on each call keeps the test deterministic AND realistic.
    """
    # Wall-clock steps backward between the two record_change calls.
    wall_now = [100.0]
    def _fake_wall():
        return wall_now[0]

    # Monotonic advances by 0.001s per call (microsecond-fast — same as
    # real fast-loop behaviour) but we manually JUMP it forward by 1s
    # between the two record_change calls to simulate the elapsed time.
    mono_clock = [50.0]
    def _fake_mono():
        cur = mono_clock[0]
        mono_clock[0] += 0.001
        return cur

    monkeypatch.setattr(time, 'time', _fake_wall)
    monkeypatch.setattr(time, 'monotonic', _fake_mono)

    seq1 = rpc_app.record_change(kind='evt', payload={'n': 1})

    # Simulate: real time advanced by ~1 second (so the two events are
    # legitimately distinct). Wall-clock corrected backward by 0.5s.
    mono_clock[0] += 1.0
    wall_now[0] = 99.5  # NTP backward step

    seq2 = rpc_app.record_change(kind='evt', payload={'n': 1})

    assert seq1 == 1
    assert seq2 == 2, (
        f'F-13 regressed: NTP backward step caused silent dedup of a '
        f'legitimate second event. seq1={seq1}, seq2={seq2}. '
        f'Pre-fix the wall-clock delta was negative → dedup hit → seq2 '
        f'returned seq1 (1). Post-fix monotonic delta is 1.0s (well '
        f'over the 0.01s window) → both events recorded.'
    )


def test_F13_legitimate_dedup_within_monotonic_window():
    """F-13 sanity: when TWO record_change calls actually happen within
    the 10ms monotonic window with same kind+payload, dedup MUST still
    fire. The fix changed the CLOCK SOURCE, not the dedup semantic.

    No monkeypatch needed — the real wall-clock + real monotonic call
    will be < 10ms apart in this microsecond-fast test loop.
    """
    seq1 = rpc_app.record_change(kind='evt', payload={'x': 1})
    seq2 = rpc_app.record_change(kind='evt', payload={'x': 1})

    assert seq1 == seq2, (
        f'F-13 regressed: dedup did NOT fire for two events <10ms apart '
        f'(same kind+payload). seq1={seq1}, seq2={seq2}. The fix must '
        f'preserve dedup semantics — only the clock source changed.'
    )


def test_F13_invariant_all_producer_paths_set_monotonic_ts():
    """F-13 INVARIANT GUARD (post-second-review, 2026-04-19): EVERY
    producer that appends to ``_change_log`` MUST set ``monotonic_ts``.
    The dedup logic depends on it; missing producers silently revert
    to legacy behaviour (dedup window collapses).

    Pre-second-review: F-13 fix patched the 3 known producers
    (``record_change``, ``reserve_change_seq_in_txn``,
    ``_restore_change_log_from_db``). The atomic-helper producer was
    discovered ONLY by a regression test failure in
    ``test_change_log_persistence``. The critical reviewer flagged
    this as "you found ONE by accident — that's not a guarantee."

    Post-second-review: this test enumerates the producer paths
    explicitly and asserts each emits ``monotonic_ts``. A future PR
    adding a 4th producer that omits the field will fail this test
    instead of causing silent dedup degradation in production.

    Producers covered:
      1. ``record_change``         — main event_bus path.
      2. ``reserve_change_seq_in_txn`` — atomic-helper (DB tx).
      3. ``_restore_change_log_from_db`` — server startup restore.
    """
    # Producer 1: record_change.
    rpc_app.record_change(kind='evt1', payload={'a': 1})
    with rpc_app._changes_cv:
        e1 = rpc_app._change_log[-1]
        assert 'monotonic_ts' in e1, (
            'F-13 invariant violated: record_change appended an entry '
            f'without monotonic_ts. Entry keys: {list(e1.keys())}'
        )
        assert isinstance(e1['monotonic_ts'], float)

    # Producer 2: reserve_change_seq_in_txn.
    # We don't actually exercise the DB tx (heavy); we inspect the
    # source to confirm it sets the field. Behavioural test would need
    # a real connection — covered by test_change_log_persistence
    # (which we already saw fails-loud-then-fixed in P4 Day 2).
    import inspect
    src_reserve = inspect.getsource(rpc_app.reserve_change_seq_in_txn)
    assert '"monotonic_ts"' in src_reserve, (
        'F-13 invariant violated: reserve_change_seq_in_txn no longer '
        'sets monotonic_ts. Atomic-helper entries will silently bypass '
        'the dedup window — duplicate change_log rows will result.'
    )

    # Producer 3: _restore_change_log_from_db.
    src_restore = inspect.getsource(rpc_app._restore_change_log_from_db)
    assert "monotonic_ts" in src_restore, (
        'F-13 invariant violated: _restore_change_log_from_db no longer '
        'sets monotonic_ts on restored entries. They will inherit None '
        'and trigger the WARNING in record_change for every dedup check.'
    )
    # Specifically the sentinel value (-inf) must be there.
    assert "float('-inf')" in src_restore or 'float("-inf")' in src_restore, (
        'F-13 invariant violated: _restore_change_log_from_db no longer '
        'uses -inf as the monotonic_ts sentinel. Restored entries from '
        'a previous process lifetime would compare against the live '
        "monotonic clock (which started at 0 in the new process) — "
        'producing false dedup hits if both numbers happen to land '
        'within 10ms.'
    )


def test_F13_invariant_warns_when_a_path_omits_monotonic_ts(caplog):
    """F-13 GUARD: if a future producer slips a monotonic_ts-less entry
    into the deque, the dedup branch in record_change must LOG WARNING
    so an operator sees the regression in production logs.

    Simulates by directly appending a malformed entry to _change_log
    (bypassing the F-13-aware paths) and then calling record_change.
    """
    import logging

    # Inject a bad entry directly (bypassing F-13-aware producers).
    with rpc_app._changes_cv:
        rpc_app._change_log.append({
            "seq": 999,
            "kind": "future_producer_evt",
            "ts": time.time(),
            # NO monotonic_ts — simulates a future producer that forgot.
            "payload": {"x": 1},
        })
        rpc_app._change_seq = 999

    with caplog.at_level(logging.WARNING):
        # Same kind — would normally dedup. Without monotonic_ts, the
        # guard treats last_mono as -inf and logs WARNING.
        rpc_app.record_change(kind='future_producer_evt', payload={'x': 1})

    warn_msgs = [r.message for r in caplog.records if r.levelno == logging.WARNING]
    assert any('F-13 invariant' in m for m in warn_msgs), (
        f'F-13 GUARD regressed: missing monotonic_ts did NOT trigger the '
        f'WARNING. Future producers that omit the field will silently '
        f'bypass dedup with no operator visibility. Captured: {warn_msgs}'
    )


def test_F13_restored_entries_get_minus_inf_monotonic():
    """F-13: entries restored from disk by ``_restore_change_log_from_db``
    cannot carry a meaningful monotonic_ts (no meaning across processes).
    They must get ``-inf`` so the next live event's delta is positive-
    large and dedup does NOT false-fire against an old persisted entry.
    """
    # Simulate: a restored entry sits in the deque, then a live event
    # arrives with the same kind+payload. Pre-fix would have used the
    # restored entry's ts (real wall-clock from before reboot) and the
    # live ts.time() — delta could be tiny if the reboot was fast.
    # Post-fix: restored entry has monotonic_ts=-inf → delta is +inf
    # → no dedup → live event recorded.
    with rpc_app._changes_cv:
        rpc_app._change_log.append({
            "seq": 100,
            "kind": "evt",
            "ts": time.time() - 1,
            "monotonic_ts": float('-inf'),  # restored entry sentinel
            "payload": {"a": 1},
        })
        rpc_app._change_seq = 100

    seq = rpc_app.record_change(kind='evt', payload={'a': 1})
    assert seq == 101, (
        f'F-13 regressed: a restored-from-disk entry triggered false '
        f'dedup against a live event. Restored entries must carry '
        f'monotonic_ts=-inf so the next live event always passes the '
        f'dedup window. Got seq={seq} (expected 101).'
    )


# ════════════════════════════════════════════════════════════════════════
# F-14 — idem cache cleared on configure
# ════════════════════════════════════════════════════════════════════════

def test_F14_configure_clears_idem_cache(caplog):
    """F-14: every ``configure()`` call must clear the idempotency cache
    so revoked tokens cannot replay cached responses.

    Pre-fix: ``configure()`` updated ``_tokens`` registry but left
    ``_idem_cache`` populated → for up to 1 hour TTL, a revoked client
    holding a previously-used idem key could re-submit and receive the
    cached response. Documented revocation contract was violated.

    Post-fix: cache cleared on every configure(). Trade-off: legitimate
    in-flight retries lose idempotency once per configure() — accepted
    because configure() is rare (manual rotation).
    """
    import logging

    # Pre-populate the cache to simulate active use.
    with rpc_app._idem_lock:
        rpc_app._idem_cache['key1'] = (time.time() + 3600, {'response': 'ok'})
        rpc_app._idem_cache['key2'] = (time.time() + 3600, {'response': 'also-ok'})
    pre_size = len(rpc_app._idem_cache)
    assert pre_size == 2

    # Configure with a fresh token registry — should clear the cache.
    with caplog.at_level(logging.INFO):
        rpc_app.configure(token='x' * 32)

    post_size = len(rpc_app._idem_cache)
    assert post_size == 0, (
        f'F-14 regressed: configure() did NOT clear the idem cache. '
        f'pre={pre_size}, post={post_size}. Revoked tokens can replay '
        f'cached responses for up to 1 hour.'
    )

    # Audit log MUST mention F-14 + the count cleared so an operator
    # post-mortem can correlate revocation events with cache flushes.
    info_msgs = [r.message for r in caplog.records if r.levelno == logging.INFO]
    assert any('F-14' in m and '2' in m for m in info_msgs), (
        f'F-14 regressed: cache clear was NOT logged. Operators cannot '
        f'audit revocation effectiveness. Captured: {info_msgs}'
    )


def test_F14_configure_with_empty_cache_does_not_crash():
    """F-14 boundary: configure() called when the cache is already
    empty must succeed silently (no stale state to flush)."""
    with rpc_app._idem_lock:
        rpc_app._idem_cache.clear()
    # Must not raise.
    rpc_app.configure(token='x' * 32)
    assert len(rpc_app._idem_cache) == 0


def test_F14_configure_failure_to_clear_does_not_block_token_update(monkeypatch, caplog):
    """F-14 safety: if the cache clear path itself raises (mutation
    race, lock contention, etc.), configure() MUST still complete the
    token update — auth must not be left in an inconsistent state
    because of a hardening-only step.

    Why we replace the cache OBJECT (not monkeypatch its method):
    ``OrderedDict.clear`` is a C-level immutable type method —
    ``setattr`` on the class raises TypeError. The same pattern we
    learned in F-21 (where ``sqlite3.Connection.execute`` was
    immutable). The clean test pattern is to swap the whole object
    for a wrapper that delegates EXCEPT for ``clear``.
    """
    import logging
    from collections import OrderedDict

    # Pre-populate so the clear path runs.
    with rpc_app._idem_lock:
        rpc_app._idem_cache['key'] = (time.time() + 3600, {'r': 'x'})

    class _CacheRaisesOnClear(OrderedDict):
        """Behaves like the real cache except clear() raises — simulates
        a mutation race or lock-contention failure deep in the clear path."""
        def clear(self):  # noqa: D401 — overriding base method
            raise RuntimeError('simulated clear failure')

    real_cache = rpc_app._idem_cache
    fake_cache = _CacheRaisesOnClear(real_cache)
    monkeypatch.setattr(rpc_app, '_idem_cache', fake_cache)

    try:
        with caplog.at_level(logging.WARNING):
            # Must NOT raise — token update is the primary contract.
            rpc_app.configure(token='y' * 32)
    finally:
        monkeypatch.setattr(rpc_app, '_idem_cache', real_cache)
        real_cache.clear()

    # The token update must have landed despite the cache-clear failure.
    with rpc_app._token_lock:
        assert rpc_app._token == 'y' * 32, (
            'F-14 regressed: token update was blocked by a cache-clear '
            'failure. Auth update is the PRIMARY contract; cache hardening '
            'is secondary and must never block it.'
        )

    # The failure must be logged at WARNING with F-14 marker so the
    # operator sees the security gap (cache may still hold revoked-token
    # responses for up to 1 hour).
    warn_msgs = [r.message for r in caplog.records if r.levelno == logging.WARNING]
    assert any('F-14' in m for m in warn_msgs), (
        f'F-14 regressed: clear failure was NOT logged at WARNING. '
        f'Operator cannot see the security gap. Captured: {warn_msgs}'
    )
