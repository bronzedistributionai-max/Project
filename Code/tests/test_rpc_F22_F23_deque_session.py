"""tests/test_rpc_F22_F23_deque_session.py
============================================================================
P4 Day 3 (2026-04-19) regression tests for:

  * F-22 — apply_change_log_config_from_app_config rebinds the
    _change_log global mid-write (potential split-brain on local refs).
  * F-23 — _get_session bumps last_poll for completed sessions →
    sessions never age out → memory leak.

Both findings answer YES (or partial) to P4 Rule 1
("can a request 'disappear' without trace?"):
  * F-22: silent if a future producer captures a local reference; loud
    after Patch (logged WARNING when entries dropped on cap reduction).
  * F-23: requests don't disappear, but observability degrades — the
    sessions metric (``tradem_import_sessions_active``) climbs forever,
    making it impossible to spot a real session leak in the noise.

Design: see audit_findings/P4_DAY2_DESIGN_NOTE.md (Day 3 follows the
same template).
"""

from __future__ import annotations

import time
from collections import deque

import pytest

from server import rpc_app


# ════════════════════════════════════════════════════════════════════════
# F-22 — change_log rebind safety
# ════════════════════════════════════════════════════════════════════════

@pytest.fixture(autouse=True)
def _reset_change_log_and_cap():
    """Reset _change_log + _change_seq + _CHANGE_LOG_CAP before/after."""
    saved_cap = rpc_app._CHANGE_LOG_CAP
    saved_persistence = rpc_app._change_persistence_enabled
    rpc_app._change_persistence_enabled = False
    with rpc_app._changes_cv:
        rpc_app._change_log.clear()
        rpc_app._change_seq = 0
    yield
    rpc_app._change_persistence_enabled = saved_persistence
    with rpc_app._changes_cv:
        rpc_app._change_log.clear()
        rpc_app._change_seq = 0
        # Restore the cap (reset deque to a fresh one with original cap).
        rpc_app._change_log = deque(maxlen=saved_cap)
        rpc_app._CHANGE_LOG_CAP = saved_cap


def test_F22_append_change_helper_synthesises_monotonic_ts_for_legacy_callers(caplog):
    """F-22 abstraction (post-second-review, 2026-04-19): the
    ``_append_change`` helper MUST gracefully synthesise the F-13
    invariant field for any caller that bypasses it. Surfaces a
    WARNING so the offending producer is identifiable.

    Mechanical enforcement > social comment: the previous F-22 patch
    relied on a comment ("never capture local ref"). The critical
    reviewer flagged this as weak. The helper makes the invariant
    enforced AT THE GATE.
    """
    import logging
    bad_entry = {
        'seq': 12345,
        'kind': 'legacy_producer',
        'ts': 1.0,
        # NO monotonic_ts — simulates a future producer that bypassed
        # F-13 awareness.
        'payload': None,
    }
    # Reset state so the new entry lands in an empty deque.
    with rpc_app._changes_cv:
        rpc_app._change_log.clear()

    with caplog.at_level(logging.WARNING):
        rpc_app._append_change(bad_entry)

    with rpc_app._changes_cv:
        assert len(rpc_app._change_log) == 1
        stored = rpc_app._change_log[-1]
        assert 'monotonic_ts' in stored, (
            'F-22 abstraction regressed: _append_change did not synthesise '
            'the missing monotonic_ts. The dedup invariant is now broken '
            'for any legacy producer that routes through the helper.'
        )
        assert stored['monotonic_ts'] == float('-inf'), (
            f'F-22 abstraction regressed: monotonic_ts sentinel is wrong. '
            f'Expected -inf so the next live event always passes dedup. '
            f'Got {stored["monotonic_ts"]!r}.'
        )

    warn_msgs = [r.message for r in caplog.records if r.levelno == logging.WARNING]
    assert any(
        'F-13 invariant' in m and 'legacy_producer' in m for m in warn_msgs
    ), (
        f'F-22 abstraction regressed: bypassed-invariant case was NOT '
        f'logged at WARNING with the producer name. Operators cannot '
        f'find the offending site. Captured: {warn_msgs}'
    )


def test_F22_append_change_uses_module_global_not_local_ref():
    """F-22 mechanical guard: ``_append_change`` MUST use the module-
    level ``_change_log`` global (so it sees the post-rebind deque),
    NOT a local capture. Verified via source inspection — a local
    capture would defeat the F-22 purpose.
    """
    import inspect
    src = inspect.getsource(rpc_app._append_change)
    # The actual append must reference the module attribute by name —
    # not a local alias bound at function definition or earlier.
    assert '_change_log.append' in src, (
        'F-22 abstraction regressed: _append_change does not call '
        '_change_log.append directly. Any indirect path risks holding '
        'a stale reference to the pre-rebind deque.'
    )
    # Anti-pattern check: ensure no local-binding of the deque before
    # the append.
    body = src.split('"""', 2)
    code_only = body[2] if len(body) >= 3 else src
    assert 'log = _change_log' not in code_only, (
        'F-22 abstraction regressed: _append_change captured the deque '
        'in a local variable. After apply_change_log_config_from_app_'
        'config rebinds the global, this local would point at the orphan.'
    )


def test_F22_rebind_holds_persist_lock(monkeypatch):
    """F-22 fix: ``apply_change_log_config_from_app_config`` MUST hold
    ``_persist_lock`` around the rebind so no entry-producer is
    mid-write. Without this, a future producer that captures a local
    reference to ``_change_log`` would write to the orphan deque.

    Verified by patching app_config to return a different cap, then
    calling apply_change_log_config_from_app_config while the test
    holds ``_persist_lock`` — the rebind MUST block. We use a tiny
    timeout to detect the block.
    """
    from utils import app_config
    monkeypatch.setattr(app_config, 'get', lambda key, default=None: (
        500 if key == 'change_log_ring_capacity'
        else (30 if key == 'change_log_retention_days' else default)
    ))

    # Hold _persist_lock from this thread; spawn the rebind on another
    # thread and verify it cannot complete while we hold the lock.
    import threading as _th
    rebind_done = _th.Event()

    def _do_rebind():
        rpc_app.apply_change_log_config_from_app_config()
        rebind_done.set()

    rpc_app._persist_lock.acquire()
    try:
        t = _th.Thread(target=_do_rebind, daemon=True)
        t.start()
        # Without the F-22 fix, the rebind would acquire only _changes_cv
        # (which we don't hold) and complete in microseconds.
        # With the fix, it must wait for _persist_lock.
        completed = rebind_done.wait(timeout=0.5)
        assert not completed, (
            'F-22 regressed: apply_change_log_config_from_app_config '
            'completed while _persist_lock was held by another caller. '
            'Means the rebind is NOT serialised against in-flight '
            'record_change → split-brain risk if a future producer '
            'captures a local ref to _change_log.'
        )
    finally:
        rpc_app._persist_lock.release()
        # Now the thread should complete.
        rebind_done.wait(timeout=2.0)


def test_F22_capacity_reduction_logs_dropped_count(monkeypatch, caplog):
    """F-22: when capacity is reduced AND the live deque has more
    entries than the new cap, the dropped count MUST be logged so
    operators can correlate "client demanded full_resync" with their
    own config change.

    Pre-patch: silent loss of in-memory entries.
    Post-patch: WARNING with dropped count.
    """
    import logging

    # Populate the deque with 5 entries (well above the new cap of 2).
    for i in range(5):
        rpc_app.record_change(kind='evt', payload={'i': i})
    assert len(rpc_app._change_log) == 5

    from utils import app_config
    monkeypatch.setattr(app_config, 'get', lambda key, default=None: (
        2 if key == 'change_log_ring_capacity'
        else (30 if key == 'change_log_retention_days' else default)
    ))

    with caplog.at_level(logging.WARNING):
        rpc_app.apply_change_log_config_from_app_config()

    # 5 → 2: dropped 3.
    assert len(rpc_app._change_log) == 2
    warn_msgs = [r.message for r in caplog.records if r.levelno == logging.WARNING]
    assert any('F-22' in m and 'dropped 3' in m for m in warn_msgs), (
        f'F-22 regressed: capacity-reduction drop was NOT logged with '
        f'count. Operators cannot link client full_resync requests to '
        f'their own config change. Captured: {warn_msgs}'
    )


def test_F22_capacity_increase_no_drop_no_warning(monkeypatch, caplog):
    """F-22 boundary: capacity INCREASE preserves all entries — no drop,
    no WARNING. Only reductions trigger the audit log."""
    import logging

    for i in range(3):
        rpc_app.record_change(kind='evt', payload={'i': i})

    from utils import app_config
    monkeypatch.setattr(app_config, 'get', lambda key, default=None: (
        20_000 if key == 'change_log_ring_capacity'
        else (30 if key == 'change_log_retention_days' else default)
    ))

    with caplog.at_level(logging.WARNING):
        rpc_app.apply_change_log_config_from_app_config()

    assert len(rpc_app._change_log) == 3  # all preserved
    warn_msgs = [
        r.message for r in caplog.records
        if r.levelno == logging.WARNING and 'F-22' in r.message
    ]
    assert warn_msgs == [], (
        f'F-22 regressed: capacity INCREASE triggered a "dropped" '
        f'WARNING. Captured: {warn_msgs}'
    )


# ════════════════════════════════════════════════════════════════════════
# F-23 — completed session leak
# ════════════════════════════════════════════════════════════════════════

@pytest.fixture(autouse=True)
def _isolated_sessions():
    """Wipe _import_sessions before/after so leak tests are deterministic."""
    saved = dict(rpc_app._import_sessions)
    rpc_app._import_sessions.clear()
    yield
    rpc_app._import_sessions.clear()
    rpc_app._import_sessions.update(saved)


def test_F23_completed_session_does_not_bump_last_poll(monkeypatch):
    """F-23: ``_get_session`` MUST NOT bump ``last_poll`` for sessions
    where ``done=True``. Pre-patch: every poll refreshed last_poll
    even after completion → buggy pollers kept the entry alive
    forever → memory leak.

    Critical-review fix (2026-04-19): inject a deterministic clock
    instead of ``time.sleep(0.01)``. The wall-clock sleep is fragile
    AND it's the exact hazard the conftest guard
    ``_guard_time_attrs_not_leaked`` warned about — a leaked monkey-
    patch from another test could freeze monotonic and make this
    test pass-by-coincidence.
    """
    # Deterministic clock — every call returns one more than the last.
    clock = [1000.0]
    def _next_tick():
        clock[0] += 1.0
        return clock[0]
    monkeypatch.setattr(time, 'monotonic', _next_tick)

    sid = rpc_app._new_session()  # tick = 1001
    sess = rpc_app._import_sessions[sid]
    sess['done'] = True

    initial_last_poll = sess['last_poll']
    rpc_app._get_session(sid)  # would tick = 1002 if it bumped

    assert sess['last_poll'] == initial_last_poll, (
        f'F-23 regressed: _get_session bumped last_poll for a completed '
        f'session. The sweep would never collect it → memory leak. '
        f'before={initial_last_poll}, after={sess["last_poll"]}'
    )


def test_F23_active_session_still_bumps_last_poll(monkeypatch):
    """F-23 boundary: active (not-done) sessions MUST keep getting
    last_poll bumps so a legitimate active poll keeps the entry alive.

    Critical-review fix: deterministic clock injection (no sleep).
    """
    clock = [2000.0]
    def _next_tick():
        clock[0] += 1.0
        return clock[0]
    monkeypatch.setattr(time, 'monotonic', _next_tick)

    sid = rpc_app._new_session()  # tick = 2001
    sess = rpc_app._import_sessions[sid]
    sess['done'] = False  # explicitly not done

    initial_last_poll = sess['last_poll']
    rpc_app._get_session(sid)  # tick = 2002 — must update sess['last_poll']

    assert sess['last_poll'] > initial_last_poll, (
        f'F-23 regressed: _get_session did NOT bump last_poll for an '
        f'ACTIVE session. The sweep would prematurely cancel it as '
        f'"abandoned" even though the client is actively polling. '
        f'before={initial_last_poll}, after={sess["last_poll"]}'
    )


def test_F23_lifecycle_slow_read_extends_grace_within_cap(monkeypatch):
    """F-23 LIFECYCLE PATCH (post-second-review, 2026-04-19): a SLOW
    client that polls AFTER completion gets fresh grace via
    ``last_read_at`` — but only up to the hard cap.

    Pre-lifecycle-patch: completed session was swept exactly
    ``_SESSION_GRACE_SECONDS`` after completion, regardless of slow
    reads. A client that polled at T+45s but got the actual result
    at T+65s would find the session already gone (race risk).

    Post-lifecycle-patch: each post-completion poll bumps
    ``last_read_at``, extending the sweep window. The hard cap
    (``_SESSION_MAX_LIFETIME_AFTER_COMPLETION_SECONDS``) bounds the
    total live duration so a buggy infinite poller still cannot leak.
    """
    monkeypatch.setattr(rpc_app, '_SESSION_GRACE_SECONDS', 10.0)
    monkeypatch.setattr(
        rpc_app, '_SESSION_MAX_LIFETIME_AFTER_COMPLETION_SECONDS', 50.0,
    )
    clock = [4000.0]
    monkeypatch.setattr(time, 'monotonic', lambda: clock[0])

    sid = rpc_app._new_session()
    sess = rpc_app._import_sessions[sid]
    sess['done'] = True  # last_poll captured at 4000

    # Slow client: poll every 8s (within grace=10s) for 32 seconds.
    # Each poll bumps last_read_at — sweep should NOT collect.
    for offset in (8.0, 16.0, 24.0, 32.0):
        clock[0] = 4000.0 + offset
        rpc_app._get_session(sid)  # bumps last_read_at, NOT last_poll
        rpc_app._sweep_abandoned_sessions()
        assert sid in rpc_app._import_sessions, (
            f'F-23 lifecycle regressed: slow read at +{offset}s caused '
            f'sweep to collect prematurely. last_read_at extension is '
            f'broken — slow legitimate clients lose final state.'
        )

    # Fast-forward past the HARD CAP — even with last_read_at refreshes,
    # the session MUST be collected. last_poll is still 4000; cap is
    # 50 → at clock=4060, age_since_completion=60 > cap=50 → swept.
    clock[0] = 4060.0
    rpc_app._get_session(sid)  # would bump last_read_at to 4060
    rpc_app._sweep_abandoned_sessions()
    assert sid not in rpc_app._import_sessions, (
        f'F-23 lifecycle regressed: hard cap did NOT bound the leak. '
        f'A buggy infinite poller could keep the session alive forever '
        f'via last_read_at extensions. The cap is the safety net.'
    )


def test_F23_completed_session_eventually_swept(monkeypatch):
    """F-23 end-to-end: a completed session that's polled repeatedly
    MUST eventually age out via _sweep_abandoned_sessions. Pre-patch
    it would NEVER age out (last_poll kept getting bumped). Post-patch
    it ages out at last_poll + _SESSION_GRACE_SECONDS regardless of
    polling behaviour.

    Critical-review fix: deterministic clock — no time.sleep. Mock
    monotonic to advance by controlled steps so we step the clock past
    the grace window without real wall-clock waiting (which is fragile
    AND triggers the conftest leak guard if the patch escapes).
    """
    monkeypatch.setattr(rpc_app, '_SESSION_GRACE_SECONDS', 10.0)
    clock = [3000.0]
    monkeypatch.setattr(time, 'monotonic', lambda: clock[0])

    sid = rpc_app._new_session()  # last_poll captured at clock=3000
    sess = rpc_app._import_sessions[sid]
    sess['done'] = True

    # Simulate buggy poller that keeps polling AFTER completion at the
    # SAME clock value (no real time elapsed). The F-23 fix means polls
    # do NOT bump last_poll for done sessions — so last_poll stays at
    # 3000 even as we advance the clock below.
    rpc_app._get_session(sid)
    rpc_app._get_session(sid)
    rpc_app._get_session(sid)

    # Advance clock past the grace window (10s) — the sweep should now
    # see ``now (3020) - last_poll (3000) > 10`` and collect.
    clock[0] = 3020.0

    rpc_app._sweep_abandoned_sessions()
    assert sid not in rpc_app._import_sessions, (
        'F-23 regressed: completed session was NOT swept after '
        'grace window despite repeated polling. Pre-patch the polls '
        'reset last_poll; post-patch they should not for done sessions.'
    )
