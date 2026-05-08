"""Tests for modules.logic — run_check_cycle(), get_cases_to_notify(), _should_notify().

Priority 2: This is the core business logic for the monitoring system.
Uses dependency injection (cases_fetcher, thresholds_fetcher) to avoid real DB.
"""

import pytest
import queue

from modules.logic import run_check_cycle, get_cases_to_notify, _should_notify
from utils.deadline_status import DeadlineStatus
from utils.exceptions import DatabaseError


# ══════════════════════════════════════════════════════════════════════════
#  _should_notify() — decision table
# ══════════════════════════════════════════════════════════════════════════

class TestShouldNotify:
    @pytest.fixture
    def thresholds(self):
        return {'alert': 90, 'danger': 30, 'notify_expired': True}

    def test_expired_with_notify_enabled(self, thresholds):
        assert _should_notify(DeadlineStatus.EXPIRED, thresholds) is True

    def test_expired_with_notify_disabled(self, thresholds):
        thresholds['notify_expired'] = False
        assert _should_notify(DeadlineStatus.EXPIRED, thresholds) is False

    def test_danger_always_true(self, thresholds):
        assert _should_notify(DeadlineStatus.DANGER, thresholds) is True

    def test_warning_always_true(self, thresholds):
        assert _should_notify(DeadlineStatus.WARNING, thresholds) is True

    def test_safe_always_false(self, thresholds):
        assert _should_notify(DeadlineStatus.SAFE, thresholds) is False

    def test_na_always_false(self, thresholds):
        assert _should_notify(DeadlineStatus.NA, thresholds) is False


# ══════════════════════════════════════════════════════════════════════════
#  get_cases_to_notify() — integration with mock fetchers
# ══════════════════════════════════════════════════════════════════════════

def _make_case(
    case_id=1, days=-5, status=DeadlineStatus.EXPIRED,
    notified_today=0, exp_date_is_na=0, is_monitored=1,
):
    """Helper to build a case dict matching cases_db output."""
    return {
        'id': case_id,
        'days_remaining': days,
        'deadline_status': status,
        'notified_today': notified_today,
        'exp_date_is_na': exp_date_is_na,
        'is_monitored': is_monitored,
        'mark_text': f'TM-{case_id}',
    }


def _default_thresholds():
    return {'alert': 90, 'danger': 30, 'notify_expired': True, 'repeat_notifications': False}


def _repeat_thresholds():
    return {'alert': 90, 'danger': 30, 'notify_expired': True, 'repeat_notifications': True}


def test_read_thresholds_snapshot_retries_until_generation_is_stable(monkeypatch):
    """Long-lived threshold cache must capture settings + generation together."""
    from modules import logic as _logic

    generations = iter([1, 2, 2, 2])
    monkeypatch.setattr(_logic.settings_db, 'get_generation', lambda: next(generations))
    monkeypatch.setattr(_logic.settings_db, 'get_int', lambda key: 90 if 'alert' in str(key) else 30)
    monkeypatch.setattr(
        _logic.settings_db,
        'get_bool',
        lambda key: False if 'repeat' in str(key) else True,
    )

    snapshot, generation = _logic._read_thresholds_snapshot()

    assert generation == 2
    assert snapshot == {
        'alert': 90,
        'danger': 30,
        'notify_expired': True,
        'repeat_notifications': False,
    }


def test_get_thresholds_self_heals_when_generation_drift_is_detected(monkeypatch):
    """A missed hook/event must not leave the threshold cache stale forever."""
    from modules import logic as _logic

    monkeypatch.setattr(
        _logic,
        '_cached_thresholds',
        {'alert': 90, 'danger': 30, 'notify_expired': True, 'repeat_notifications': False},
    )
    monkeypatch.setattr(_logic, '_cached_thresholds_generation', 3)
    monkeypatch.setattr(_logic, '_last_refresh_failed_at', 0.0)
    monkeypatch.setattr(_logic, '_last_stale_generation_warned', None)
    monkeypatch.setattr(_logic.settings_db, 'get_generation', lambda: 4)

    refreshed: dict | None = None

    def _fake_refresh():
        nonlocal refreshed
        refreshed = {
            'alert': 120,
            'danger': 45,
            'notify_expired': False,
            'repeat_notifications': True,
        }
        _logic._cached_thresholds = dict(refreshed)
        _logic._cached_thresholds_generation = 4

    monkeypatch.setattr(_logic, '_refresh_thresholds_cache', _fake_refresh)

    out = _logic._get_thresholds()

    assert out == refreshed
    assert _logic._cached_thresholds_generation == 4


def test_threshold_cache_health_reports_self_contained_stale_metadata(monkeypatch):
    """Health path must observe stale state without triggering a refresh."""
    from modules import logic as _logic

    monkeypatch.setattr(
        _logic,
        '_cached_thresholds',
        {'alert': 90, 'danger': 30, 'notify_expired': True, 'repeat_notifications': False},
    )
    monkeypatch.setattr(_logic, '_cached_thresholds_generation', 5)
    monkeypatch.setattr(_logic.settings_db, 'get_generation', lambda: 8)

    status = _logic.threshold_cache_health()

    assert status == {
        'has_cache': True,
        'cached_gen': 5,
        'current_gen': 8,
        'is_stale': True,
        'age': 3,
    }


class TestGetCasesToNotify:

    def test_expired_case_added_to_queue(self):
        """An expired, unnotified, monitored case should be queued."""
        cases = [_make_case(case_id=1, status=DeadlineStatus.EXPIRED)]
        marked_ids = []

        def mock_mark_batch(ids):
            marked_ids.extend(ids)

        q = queue.Queue()
        # Monkey-patch mark_notified_batch to avoid DB
        import modules.cases_db as cases_db
        original = cases_db.mark_notified_batch
        cases_db.mark_notified_batch = mock_mark_batch
        try:
            get_cases_to_notify(
                q,
                cases_fetcher=lambda: cases,
                thresholds_fetcher=_default_thresholds,
            )
        finally:
            cases_db.mark_notified_batch = original

        assert not q.empty()
        result = q.get_nowait()
        assert len(result) == 1
        assert result[0]['id'] == 1
        assert marked_ids == [1]

    def test_already_notified_skipped(self):
        """Cases with notified_today=1 should be skipped."""
        cases = [_make_case(notified_today=1)]
        q = queue.Queue()
        get_cases_to_notify(
            q,
            cases_fetcher=lambda: cases,
            thresholds_fetcher=_default_thresholds,
        )
        assert q.empty()

    def test_na_deadline_skipped(self):
        """Cases with deadline_is_na=1 should be skipped."""
        cases = [_make_case(exp_date_is_na=1)]
        q = queue.Queue()
        get_cases_to_notify(
            q,
            cases_fetcher=lambda: cases,
            thresholds_fetcher=_default_thresholds,
        )
        assert q.empty()

    def test_unmonitored_status_skipped(self):
        """Cases with is_monitored=0 should be skipped."""
        cases = [_make_case(is_monitored=0)]
        q = queue.Queue()
        get_cases_to_notify(
            q,
            cases_fetcher=lambda: cases,
            thresholds_fetcher=_default_thresholds,
        )
        assert q.empty()

    def test_safe_case_not_notified(self):
        """SAFE cases should not trigger notification."""
        cases = [_make_case(status=DeadlineStatus.SAFE, days=200)]
        q = queue.Queue()
        get_cases_to_notify(
            q,
            cases_fetcher=lambda: cases,
            thresholds_fetcher=_default_thresholds,
        )
        assert q.empty()

    def test_no_candidates_empty_queue(self):
        """Empty case list produces no notifications."""
        q = queue.Queue()
        get_cases_to_notify(
            q,
            cases_fetcher=lambda: [],
            thresholds_fetcher=_default_thresholds,
        )
        assert q.empty()

    def test_null_is_monitored_treated_as_monitored(self):
        """Cases with is_monitored=None (no status assigned) should be treated as monitored."""
        cases = [_make_case(is_monitored=None, status=DeadlineStatus.DANGER, days=5)]
        marked_ids = []

        import modules.cases_db as cases_db
        original = cases_db.mark_notified_batch
        cases_db.mark_notified_batch = lambda ids: marked_ids.extend(ids)
        try:
            q = queue.Queue()
            get_cases_to_notify(
                q,
                cases_fetcher=lambda: cases,
                thresholds_fetcher=_default_thresholds,
            )
        finally:
            cases_db.mark_notified_batch = original

        assert not q.empty()

    def test_repeat_mode_notifies_already_notified_cases(self):
        """When repeat_notifications=ON, cases with notified_today=1 should still be queued."""
        cases = [_make_case(notified_today=1, status=DeadlineStatus.EXPIRED)]
        marked_ids = []

        import modules.cases_db as cases_db
        original = cases_db.mark_notified_batch
        cases_db.mark_notified_batch = lambda ids: marked_ids.extend(ids)
        try:
            q = queue.Queue()
            get_cases_to_notify(
                q,
                cases_fetcher=lambda: cases,
                thresholds_fetcher=_repeat_thresholds,
            )
        finally:
            cases_db.mark_notified_batch = original

        assert not q.empty()
        result = q.get_nowait()
        assert len(result) == 1
        assert result[0]['id'] == 1

    def test_repeat_mode_off_skips_notified(self):
        """When repeat_notifications=OFF, cases with notified_today=1 are skipped (default behavior)."""
        cases = [_make_case(notified_today=1, status=DeadlineStatus.EXPIRED)]
        q = queue.Queue()
        get_cases_to_notify(
            q,
            cases_fetcher=lambda: cases,
            thresholds_fetcher=_default_thresholds,
        )
        assert q.empty()

    def test_repeat_mode_still_filters_na_and_unmonitored(self):
        """Repeat mode only skips notified_today — other filters still apply."""
        cases = [
            _make_case(case_id=1, notified_today=1, exp_date_is_na=1, status=DeadlineStatus.EXPIRED),
            _make_case(case_id=2, notified_today=1, is_monitored=0, status=DeadlineStatus.DANGER),
            _make_case(case_id=3, notified_today=1, status=DeadlineStatus.SAFE, days=200),
        ]
        q = queue.Queue()
        get_cases_to_notify(
            q,
            cases_fetcher=lambda: cases,
            thresholds_fetcher=_repeat_thresholds,
        )
        assert q.empty()

    def test_db_error_swallowed_not_circuit_breaker_trip(self):
        """CR-05: DB errors must NOT propagate — otherwise 5 transient hiccups
        trip the circuit breaker and stop monitoring for 5 minutes. The cycle
        should just be skipped and retried on the next interval."""
        def failing_fetcher():
            raise DatabaseError('DB is locked')

        q = queue.Queue()
        # Must not raise
        get_cases_to_notify(
            q,
            cases_fetcher=failing_fetcher,
            thresholds_fetcher=_default_thresholds,
        )
        assert q.empty()


# ══════════════════════════════════════════════════════════════════════════
#  run_check_cycle() — wrapper
# ══════════════════════════════════════════════════════════════════════════

class TestRunCheckCycle:
    def test_completes_without_error(self):
        """run_check_cycle with empty cases completes normally."""
        q = queue.Queue()
        run_check_cycle(
            q,
            cases_fetcher=lambda: [],
            thresholds_fetcher=_default_thresholds,
        )
        assert q.empty()

    def test_swallows_db_error(self):
        """CR-05: DB errors are swallowed inside run_check_cycle so the
        scheduler's circuit breaker does not trip on transient DB hiccups."""
        def failing_fetcher():
            raise DatabaseError('connection failed')

        q = queue.Queue()
        run_check_cycle(
            q,
            cases_fetcher=failing_fetcher,
            thresholds_fetcher=_default_thresholds,
        )
        assert q.empty()


# ══════════════════════════════════════════════════════════════════════════
#  F-03: Date freshness guard — midnight boundary protection
# ══════════════════════════════════════════════════════════════════════════

class TestDateFreshnessGuard:
    """Verify that candidates are discarded when the date changes mid-cycle."""

    def test_date_change_discards_stale_candidates(self, monkeypatch):
        """If the date changes mid-cycle (midnight boundary), candidates should be discarded."""
        from datetime import date as real_date
        call_count = [0]

        class _FakeDate:
            """date.today() returns Apr 6 on first call, Apr 7 on subsequent calls."""
            @classmethod
            def today(cls):
                call_count[0] += 1
                if call_count[0] <= 1:
                    return real_date(2026, 4, 6)
                return real_date(2026, 4, 7)

        monkeypatch.setattr('modules.logic.date', _FakeDate)

        cases = [_make_case(case_id=1, status=DeadlineStatus.EXPIRED)]
        marked_ids = []

        import modules.cases_db as cases_db
        original = cases_db.mark_notified_batch
        cases_db.mark_notified_batch = lambda ids: marked_ids.extend(ids)
        try:
            q = queue.Queue()
            get_cases_to_notify(
                q,
                cases_fetcher=lambda: cases,
                thresholds_fetcher=_default_thresholds,
            )
        finally:
            cases_db.mark_notified_batch = original

        assert q.empty(), "Queue should be empty when date changes mid-cycle"
        assert marked_ids == [], "mark_notified_batch should not be called for stale candidates"

    def test_same_date_proceeds_normally(self):
        """When the date does NOT change, candidates should be queued as usual."""
        cases = [_make_case(case_id=1, status=DeadlineStatus.DANGER, days=3)]
        marked_ids = []

        import modules.cases_db as cases_db
        original = cases_db.mark_notified_batch
        cases_db.mark_notified_batch = lambda ids: marked_ids.extend(ids)
        try:
            q = queue.Queue()
            get_cases_to_notify(
                q,
                cases_fetcher=lambda: cases,
                thresholds_fetcher=_default_thresholds,
            )
        finally:
            cases_db.mark_notified_batch = original

        assert not q.empty(), "Queue should have candidates when date is stable"
        assert marked_ids == [1]


# ══════════════════════════════════════════════════════════════════════════
#  Dead-letter mechanism (F-01 / G-1 / H-1 / H-2)
# ══════════════════════════════════════════════════════════════════════════

class TestDeadLetter:
    """Verify the dead-letter set protects against transient failures
    without ever double-delivering or silently dropping a case."""

    def setup_method(self):
        # Each test starts with a clean dead-letter set.
        from modules import logic as _logic
        _logic.reset_dead_letter()

    def teardown_method(self):
        from modules import logic as _logic
        _logic.reset_dead_letter()

    def test_queue_full_with_failed_unmark_lands_in_dead_letter(self):
        """When the queue is full AND unmark also fails, the IDs must be
        pushed to the dead-letter set so the next cycle can retry — they
        must not be lost just because the rollback path raised."""
        from modules import logic as _logic
        import modules.cases_db as cases_db

        case = _make_case(case_id=42, status=DeadlineStatus.EXPIRED)

        original_mark = cases_db.mark_notified_batch
        original_unmark = cases_db.unmark_notified_batch
        cases_db.mark_notified_batch = lambda ids: None  # success
        cases_db.unmark_notified_batch = lambda ids: (_ for _ in ()).throw(
            DatabaseError("simulated rollback failure")
        )

        # Bounded queue with maxsize=0 acceptance: pre-fill it.
        q = queue.Queue(maxsize=1)
        q.put(['filler'])  # now full

        try:
            get_cases_to_notify(
                q,
                cases_fetcher=lambda: [case],
                thresholds_fetcher=_default_thresholds,
            )
        finally:
            cases_db.mark_notified_batch = original_mark
            cases_db.unmark_notified_batch = original_unmark

        # The queue still only has the filler — the candidate was rejected.
        assert q.qsize() == 1
        # ...but its ID landed in dead-letter for retry.
        with _logic._dead_letter_lock:
            assert 42 in _logic._dead_letter

    def test_mark_failure_restores_dead_letter_snapshot(self):
        """If a previous cycle parked IDs in the dead-letter, draining them
        and then failing mark_notified_batch on the same cycle must restore
        the snapshot — otherwise H-1 regression would silently lose them."""
        from modules import logic as _logic
        import modules.cases_db as cases_db

        # Pre-park a dead-letter ID from a previous cycle.
        _logic._dead_letter_add({99})

        case = _make_case(case_id=99, status=DeadlineStatus.EXPIRED, notified_today=1)

        original_mark = cases_db.mark_notified_batch
        cases_db.mark_notified_batch = lambda ids: (_ for _ in ()).throw(
            DatabaseError("simulated mark failure")
        )

        q = queue.Queue()
        try:
            get_cases_to_notify(
                q,
                cases_fetcher=lambda: [case],
                thresholds_fetcher=_default_thresholds,
            )
        finally:
            cases_db.mark_notified_batch = original_mark

        # Mark failed → nothing was queued.
        assert q.empty()
        # The drained snapshot must have been restored.
        with _logic._dead_letter_lock:
            assert 99 in _logic._dead_letter

    def test_repeat_mode_does_not_double_add_dead_letter_case(self):
        """H-2: in repeat_notifications mode the notified_today filter is
        bypassed, so a dead-letter case (which already has notified_today=1)
        must NOT be added a second time by the main candidate loop."""
        from modules import logic as _logic
        import modules.cases_db as cases_db

        _logic._dead_letter_add({7})
        # Same case object that the dead-letter restore + main loop will see.
        case = _make_case(
            case_id=7,
            status=DeadlineStatus.EXPIRED,
            notified_today=1,  # already marked
        )

        marked_ids = []
        original_mark = cases_db.mark_notified_batch
        cases_db.mark_notified_batch = lambda ids: marked_ids.extend(ids)

        q = queue.Queue()
        try:
            get_cases_to_notify(
                q,
                cases_fetcher=lambda: [case],
                thresholds_fetcher=_repeat_thresholds,
            )
        finally:
            cases_db.mark_notified_batch = original_mark

        assert not q.empty()
        delivered = q.get_nowait()
        # Exactly one entry — no double-add.
        assert len(delivered) == 1
        assert delivered[0]['id'] == 7
        # In repeat_mode, mark_notified_batch is intentionally skipped
        # (rows are already notified_today=1), so marked_ids stays empty.
        # The important assertion is the de-duplication above.
        assert marked_ids == []

    def test_dead_letter_id_for_deleted_case_is_silently_dropped(self):
        """If a dead-letter ID's case has been deleted from the DB by the
        time the next cycle runs, it must not crash and must not re-park
        itself indefinitely. Drain consumes it; nothing is restored."""
        from modules import logic as _logic
        import modules.cases_db as cases_db

        _logic._dead_letter_add({9999})  # case that no longer exists

        marked_ids = []
        original_mark = cases_db.mark_notified_batch
        cases_db.mark_notified_batch = lambda ids: marked_ids.extend(ids)

        q = queue.Queue()
        try:
            get_cases_to_notify(
                q,
                cases_fetcher=lambda: [],  # empty — case 9999 not present
                thresholds_fetcher=_default_thresholds,
            )
        finally:
            cases_db.mark_notified_batch = original_mark

        # Nothing queued, nothing marked.
        assert q.empty()
        assert marked_ids == []
        # Dead-letter is now empty — drain consumed it, no restore.
        with _logic._dead_letter_lock:
            assert 9999 not in _logic._dead_letter
