"""Batch 07 — Scheduler / notifications resilience regression tests.

Covers Snake.md findings 6.4, 6.5, 6.6, 6.7, 6.8, 6.9, 6.10, 6.11,
6.12, 6.13, 6.14, 6.15, 6.16, 6.17, 6.18.
"""

from __future__ import annotations

import inspect
import time


# ── 6.7 — Sentry capture helper in scheduler ─────────────────────────────
def test_scheduler_exposes_sentry_capture_helper():
    from modules import scheduler
    assert hasattr(scheduler, '_capture_scheduler_exception')


def test_scheduler_except_blocks_call_sentry_capture():
    from modules import scheduler
    src = inspect.getsource(scheduler)
    assert '_capture_scheduler_exception(exc, job=' in src, (
        'Scheduler job except blocks must forward exceptions to '
        '_capture_scheduler_exception — 6.7 regressed.'
    )


# ── 6.14 — Purge folder cleanup under write_lock ─────────────────────────
def test_run_purge_deletions_holds_write_lock_during_cleanup():
    from modules import scheduler
    src = inspect.getsource(scheduler._run_purge_deletions)
    assert 'write_lock' in src
    assert 'file_manager.delete_case_folder(' in src
    # The cleanup CALL must live inside the ``with write_lock:`` block —
    # compare positions of the actual call site (not docstring mention).
    assert 'with write_lock:' in src
    assert src.index('with write_lock:') < src.index(
        'file_manager.delete_case_folder('
    )


# ── 6.10 — NOTIFY_STARTUP dedup ──────────────────────────────────────────
def test_setting_key_notify_startup_last_fired_exists():
    from utils.setting_keys import SystemKeys
    assert hasattr(SystemKeys, 'NOTIFY_STARTUP_LAST_FIRED')


def test_scheduler_start_code_checks_last_fired():
    from modules import scheduler
    src = inspect.getsource(scheduler.start)
    assert 'NOTIFY_STARTUP_LAST_FIRED' in src


# ── 6.9 — Dup startup-job concurrency guard ──────────────────────────────
def test_run_protected_cycle_uses_nonblocking_lock():
    from modules import scheduler
    src = inspect.getsource(scheduler.run_protected_cycle)
    assert 'blocking=False' in src
    assert '_run_cycle_lock' in src


def test_run_cycle_lock_exists():
    from modules import scheduler
    assert hasattr(scheduler, '_run_cycle_lock')


# ── 6.15 — queue.Full → dead-letter even in repeat_mode ──────────────────
def test_queue_full_in_repeat_mode_dead_letters_candidates():
    from modules import logic
    # Scan the whole module source — the queue-full path lives in
    # ``_run_cycle_locked`` (factored out of ``get_cases_to_notify``).
    src = inspect.getsource(logic)
    # The else-branch of "if not repeat_mode" must merge candidate
    # ids into the dead-letter set.
    assert "new_ids = {c['id'] for c in candidates}" in src
    # And the merge with the prior snapshot must happen there too.
    assert "merged = new_ids | dead_ids_snapshot" in src


def test_logic_threshold_cache_is_generation_aware():
    from modules import logic
    src = inspect.getsource(logic)
    assert '_cached_thresholds_generation' in src
    assert 'settings_db.get_generation()' in src
    assert 'generation mismatch' in src.lower()


# ── 6.18 — Circuit breaker wall-clock fallback ───────────────────────────
def test_circuit_breaker_records_wall_clock_at_open():
    from utils.circuit_breaker import CircuitBreaker
    cb = CircuitBreaker(max_failures=1, reset_after_seconds=300)
    cb.record_failure()
    assert cb._opened_at is not None
    assert cb._opened_at_wall is not None


def test_circuit_breaker_reset_elapsed_uses_max_of_clocks():
    from utils.circuit_breaker import CircuitBreaker
    cb = CircuitBreaker(max_failures=1, reset_after_seconds=0.1)
    cb.record_failure()
    # Wait long enough for the wall clock but FAKE the monotonic
    # so it never advanced (simulating a VM with frozen monotonic).
    with cb._lock:
        cb._opened_at = time.monotonic()  # reset monotonic to "now" — no progress
    time.sleep(0.2)
    # The wall clock *did* advance; max-of-clocks lets us reset.
    assert cb.try_reset() is True


# ── 6.17 — listener reschedule decay ─────────────────────────────────────
def test_listener_reschedule_has_decay_constants():
    from modules import scheduler
    assert hasattr(scheduler, '_LISTENER_RESCHEDULE_DECAY_SECONDS')
    assert scheduler._LISTENER_RESCHEDULE_DECAY_SECONDS > 0


def test_listener_reschedule_tracks_last_increment():
    from modules import scheduler
    assert hasattr(scheduler, '_listener_reschedule_last_incr')


# ── 6.8 — Laptop resume detection ────────────────────────────────────────
def test_health_check_detects_suspend_gap():
    from modules import scheduler
    src = inspect.getsource(scheduler._log_health_status)
    assert '_SUSPEND_DETECT_THRESHOLD_SECONDS' in src
    assert 'catch-up cycle' in src or 'resume from suspend' in src.lower()


# ── 6.11 + 6.12 — event_bus hardening ────────────────────────────────────
def test_event_bus_set_root_pins_marshaller_to_gui_thread():
    from utils import event_bus
    src = inspect.getsource(event_bus.set_root)
    assert 'moveToThread' in src or 'gui_thread' in src


def test_event_bus_tracks_off_thread_fallback_warning_flag():
    from utils import event_bus
    assert hasattr(event_bus, '_off_thread_fallback_warned')


# ── 6.13 — Pause counter leak protection ─────────────────────────────────
def test_app_state_exposes_pause_count_accessor():
    from utils import app_state
    assert callable(getattr(app_state, 'pause_count', None))


def test_app_state_pause_count_returns_int(monkeypatch):
    from utils import app_state
    # Isolate the counter from other tests.
    monkeypatch.setattr(app_state, '_pause_count', 0)
    assert app_state.pause_count() == 0
    app_state.pause_notifications()
    try:
        assert app_state.pause_count() == 1
    finally:
        app_state.resume_notifications()


def test_base_window_wraps_pause_in_try_except():
    from pathlib import Path
    src = (Path(__file__).resolve().parent.parent / 'ui' /
           'base_window.py').read_text(encoding='utf-8')
    assert 'pause_notifications() raised' in src


# ── 6.5 + 6.4 — atomic_reset_notified relaxed ────────────────────────────
def test_atomic_reset_notified_no_longer_raises_off_main_thread(fresh_db):
    from modules import cases_db
    import threading

    exc_box: list[BaseException] = []

    def _call_from_worker():
        try:
            cases_db.atomic_reset_notified('2026-04-16')
        except BaseException as exc:
            exc_box.append(exc)

    t = threading.Thread(target=_call_from_worker)
    t.start()
    t.join(timeout=5.0)
    assert not exc_box, (
        f'atomic_reset_notified should not raise off main thread anymore; '
        f'got {exc_box!r}'
    )


# ── 6.6 — Persistent dead-letter table ───────────────────────────────────
def test_schema_v22_dead_letter_table(fresh_db):
    from modules import database
    conn = database.get_connection()
    # v23 (2026-04-18): CURRENT_SCHEMA_VERSION was bumped to 23 for the
    # scope-separation surgery. The dead_letter invariant (added in v22)
    # still holds: the table must exist and user_version reflects the
    # latest migration, not a frozen v22.
    version = conn.execute('PRAGMA user_version').fetchone()[0]
    assert version == database.CURRENT_SCHEMA_VERSION
    assert version >= 22
    # Table must exist.
    row = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' "
        "AND name='notification_dead_letter'"
    ).fetchone()
    assert row is not None


def test_dead_letter_add_persists_to_db(fresh_db):
    from modules import database, logic
    logic._dead_letter.clear()
    logic._dead_letter_add([101, 102])
    conn = database.get_connection()
    rows = conn.execute(
        'SELECT case_id FROM notification_dead_letter ORDER BY case_id'
    ).fetchall()
    assert [r[0] for r in rows] == [101, 102]


def test_dead_letter_drain_leaves_persistence_for_post_delivery_remove(fresh_db):
    """VALIDATION UPDATE (2026-04-17): CLI-06 fix changed the semantics
    of ``_dead_letter_drain`` deliberately. The old behaviour
    (drain clears BOTH memory AND persistence) caused the persisted
    copy to be wiped BEFORE delivery was confirmed — a crash between
    drain and successful put_nowait lost the entire retry queue.

    New contract:
      * ``_dead_letter_drain()`` empties only the in-memory set.
      * ``_dead_letter_persist_remove(ids)`` must be called AFTER
        confirmed delivery (i.e., after ``notification_queue.put_nowait``
        succeeds in ``logic._run_cycle_locked``).

    This test verifies the new contract: drain leaves the DB row intact
    so a crash-then-restart recovers the queue via hydrate.
    """
    from modules import database, logic
    logic._dead_letter.clear()
    logic._dead_letter_add([201, 202])
    drained = logic._dead_letter_drain()
    assert drained == {201, 202}
    # Memory empty
    assert not logic._dead_letter
    # Persistence INTACT — the CLI-06 fix: only successful delivery clears.
    conn = database.get_connection()
    rows = conn.execute(
        'SELECT COUNT(*) FROM notification_dead_letter'
    ).fetchone()
    assert rows[0] == 2, (
        'CLI-06 FIX: drain must leave persistence intact so crash-then-'
        'restart recovers the queue via hydrate.'
    )
    # Simulate successful delivery → the new remove helper clears the
    # persisted entries post-commit.
    logic._dead_letter_persist_remove({201, 202})
    rows = conn.execute(
        'SELECT COUNT(*) FROM notification_dead_letter'
    ).fetchone()
    assert rows[0] == 0


def test_dead_letter_hydrate_from_db_repopulates(fresh_db):
    from modules import database, logic
    # Seed the table directly.
    conn = database.get_connection()
    conn.execute(
        'INSERT INTO notification_dead_letter (case_id) VALUES (301), (302)'
    )
    conn.commit()
    # Reset the hydrated latch so the hydrate actually runs.
    logic._dead_letter.clear()
    logic._dead_letter_hydrated = False
    logic._dead_letter_hydrate_from_db()
    assert 301 in logic._dead_letter
    assert 302 in logic._dead_letter


# ── 6.16 — sample_data publishes event ───────────────────────────────────
def test_sample_data_loaded_event_defined():
    from utils.setting_keys import Events
    assert hasattr(Events, 'SAMPLE_DATA_LOADED')
    assert Events.SAMPLE_DATA_LOADED == 'sample_data_loaded'


def test_load_sample_cases_publishes_event(fresh_db):
    from utils import event_bus, sample_data
    from utils.setting_keys import Events
    published: list[tuple] = []
    orig = event_bus.publish

    def _spy(event, payload=None):
        published.append((event, payload))
        return orig(event, payload)

    event_bus.publish = _spy  # type: ignore[assignment]
    try:
        inserted = sample_data.load_sample_cases()
    finally:
        event_bus.publish = orig  # type: ignore[assignment]
    assert inserted > 0
    assert any(
        e == Events.SAMPLE_DATA_LOADED for e, _ in published
    ), 'sample_data.load_sample_cases must publish SAMPLE_DATA_LOADED'
