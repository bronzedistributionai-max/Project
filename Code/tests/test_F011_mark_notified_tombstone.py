"""F-011 (2026-04-22) — mark_notified* must not match soft-deleted rows.

Pre-fix: the UPDATE in ``cases_db.mark_notified`` and
``cases_db.mark_notified_batch`` filtered only on ``id`` (single) or
``id IN (...)`` (batch). A case soft-deleted between the SELECT in
``get_cases_to_notify`` and this UPDATE still physically existed
(tombstone row with ``deleted_at=CURRENT_TIMESTAMP``), so the UPDATE
landed on the tombstone. ``cursor.rowcount`` reported success, the
all-or-nothing rollback contract the docstring advertised never
fired, and the caller queued a notification for a case the user had
just deleted.

Post-fix: ``AND deleted_at IS NULL`` is appended to both UPDATEs. The
tombstone no longer matches, rowcount drops below ``len(batch)``, the
existing ``BEGIN IMMEDIATE`` + rollback + raise chain activates
(unchanged — it was always correct, just starved of truthful input),
and the caller in ``logic.get_cases_to_notify`` aborts the cycle
without queueing. The next scheduled tick re-fetches a fresh live-
only candidate set.

═══ WHY THIS TEST EXISTS ═══
The bug was silent: the code ran "successfully" and a notification
was delivered. The only observable symptom was a user report — "I
deleted this case but got a reminder anyway." Without a test that
pins the predicate + the rollback invariant, a future developer
cleaning up the UPDATE text could drop the ``AND deleted_at IS NULL``
filter (thinking it is redundant because the SELECT already filtered)
and silently reintroduce the exact same bug with zero test output
difference.
"""

import pytest

from modules import cases_db, database
from utils.exceptions import DatabaseError


@pytest.fixture
def tmp_db(tmp_path):
    """Isolated SQLite database per test, same pattern as test_cases_db_unit."""
    db_path = tmp_path / 'test.db'
    database._db_path = db_path
    database._is_shutting_down = False
    if hasattr(database._local, 'conn'):
        database._local.conn = None
    database.initialize(db_path)
    yield db_path
    if hasattr(database._local, 'conn') and database._local.conn:
        try:
            database._local.conn.close()
        except Exception:
            pass
        database._local.conn = None


def _insert(mark_text: str) -> int:
    return cases_db.insert_case({
        'mark_text': mark_text, 'exp_date_is_na': 1,
    })


def _raw_select_notified(case_id: int) -> tuple[int, object]:
    """Read notified_today + last_notified directly, bypassing the
    soft-delete filter in ``get_case_by_id``. The test needs to see
    the tombstone row's state, which the user-facing read path hides
    by design.
    """
    conn = database.get_connection()
    row = conn.execute(
        'SELECT notified_today, last_notified, deleted_at FROM cases WHERE id = ?',
        (case_id,),
    ).fetchone()
    assert row is not None, f'case id={case_id} vanished from DB'
    return row['notified_today'], row['last_notified']


def _raw_deleted_at(case_id: int) -> object:
    conn = database.get_connection()
    row = conn.execute(
        'SELECT deleted_at FROM cases WHERE id = ?', (case_id,),
    ).fetchone()
    assert row is not None
    return row['deleted_at']


# ── Single-case path: mark_notified ────────────────────────────────────

class TestMarkNotifiedSingleTombstoneSafe:
    def test_raises_on_soft_deleted_case(self, tmp_db):
        """mark_notified() on a tombstone must raise DatabaseError.

        This is the F-011 contract: a case that was soft-deleted after
        selection MUST NOT be marked. Pre-fix this silently succeeded.
        """
        case_id = _insert('TM-1')
        cases_db.delete_case(case_id)  # tombstone it
        assert _raw_deleted_at(case_id) is not None, (
            'test setup broken: soft-delete did not tombstone the row'
        )

        with pytest.raises(DatabaseError) as excinfo:
            cases_db.mark_notified(case_id)
        # Message must surface the race context so support engineers
        # can recognise it without reading source.
        assert 'soft-deleted' in str(excinfo.value) or 'no longer exists' in str(excinfo.value)

    def test_tombstone_not_mutated_on_failure(self, tmp_db):
        """Rollback invariant: the failed mark must leave the row
        untouched. If notified_today/last_notified are written to the
        tombstone, an Undo of the delete would resurface a case in
        'already notified today' state the user never saw.
        """
        case_id = _insert('TM-2')
        cases_db.delete_case(case_id)

        with pytest.raises(DatabaseError):
            cases_db.mark_notified(case_id)

        notified_today, last_notified = _raw_select_notified(case_id)
        assert notified_today == 0, (
            'tombstone was marked notified_today=1 — rollback failed, '
            'F-011 regression'
        )
        assert last_notified is None, (
            'tombstone got a last_notified timestamp — rollback failed'
        )

    def test_raises_on_missing_case(self, tmp_db):
        """Pre-F-011 behaviour for an outright-missing case is preserved:
        mark_notified of a non-existent id still raises. The fix must
        not regress this older ME-7 contract.
        """
        with pytest.raises(DatabaseError):
            cases_db.mark_notified(999999)

    def test_happy_path_unchanged(self, tmp_db):
        """A live case still marks cleanly. The deleted_at filter must
        not accidentally reject live rows (deleted_at IS NULL is the
        steady state for an active case).
        """
        case_id = _insert('TM-3')
        cases_db.mark_notified(case_id)

        notified_today, last_notified = _raw_select_notified(case_id)
        assert notified_today == 1
        assert last_notified is not None


# ── Batch path: mark_notified_batch ────────────────────────────────────

class TestMarkNotifiedBatchTombstoneSafe:
    def test_single_tombstone_in_batch_rolls_back_all(self, tmp_db):
        """The canonical F-011 scenario.

        Batch = [A, B, C, D, E]; E is soft-deleted between fetch and
        mark. Pre-fix: rowcount = 5 (tombstone still matched), so the
        existing rowcount-check never fired and E was queued for
        notification. Post-fix: rowcount = 4 → mismatch → rollback →
        DatabaseError → A/B/C/D are ALSO not marked (all-or-nothing).

        The all-or-nothing guarantee is not a gold-plating: the caller
        in logic.get_cases_to_notify relies on it to safely restore
        the dead-letter snapshot and skip the cycle. A partial commit
        would leave A–D with notified_today=1 in the DB but with no
        notification actually delivered — silent lost notifications.
        """
        ids = [_insert(f'TM-{i}') for i in range(5)]
        victim = ids[-1]
        cases_db.delete_case(victim)

        with pytest.raises(DatabaseError) as excinfo:
            cases_db.mark_notified_batch(ids)
        assert 'soft-deleted' in str(excinfo.value) or 'no longer exist' in str(excinfo.value)

        # All-or-nothing: every live case in the batch must also have
        # been rolled back. This is the "Partial Batch Silent Loss"
        # scenario — if A–D stay marked while the cycle aborts, they
        # never reach the queue AND never appear in tomorrow's fetch
        # (notified_today=1 filters them out until the daily reset).
        for cid in ids[:-1]:
            notified_today, last_notified = _raw_select_notified(cid)
            assert notified_today == 0, (
                f'case {cid} was marked notified_today=1 despite '
                f'batch rollback — partial-commit regression (F-011)'
            )
            assert last_notified is None, (
                f'case {cid} got a last_notified timestamp despite '
                f'batch rollback'
            )

        # The tombstone itself is also unchanged.
        notified_today, last_notified = _raw_select_notified(victim)
        assert notified_today == 0
        assert last_notified is None

    def test_all_live_batch_marks_successfully(self, tmp_db):
        """Happy path: a batch with no tombstones marks every case.
        Guards against an over-tight predicate that accidentally
        filters live rows.
        """
        ids = [_insert(f'TM-live-{i}') for i in range(3)]
        cases_db.mark_notified_batch(ids)

        for cid in ids:
            notified_today, last_notified = _raw_select_notified(cid)
            assert notified_today == 1
            assert last_notified is not None

    def test_all_tombstones_batch_rolls_back(self, tmp_db):
        """Degenerate case: every id in the batch is already tombstoned.
        The rowcount mismatch is len(batch) → 0, the rollback fires,
        nothing is marked.
        """
        ids = [_insert(f'TM-dead-{i}') for i in range(3)]
        for cid in ids:
            cases_db.delete_case(cid)

        with pytest.raises(DatabaseError):
            cases_db.mark_notified_batch(ids)

        for cid in ids:
            notified_today, _ = _raw_select_notified(cid)
            assert notified_today == 0

    def test_empty_batch_noop_unchanged(self, tmp_db):
        """The empty-batch fast path predates F-011 and must stay
        silent."""
        cases_db.mark_notified_batch([])  # must not raise


# ── Predicate-pinning tests: guard against future refactor ─────────────

class TestPredicatePinned:
    """These tests read the UPDATE SQL indirectly via behaviour, so a
    refactor that "simplifies" the WHERE clause will trip at least one
    of them. The point is belt-and-braces — the behavioural tests
    above already cover the functional contract, but a developer
    skimming the file should see the predicate called out explicitly.
    """

    def test_tombstone_rowcount_zero_in_single(self, tmp_db):
        """Direct predicate probe for mark_notified's WHERE clause:
        a tombstoned row must produce rowcount=0, which is what
        triggers the DatabaseError path.
        """
        case_id = _insert('TM-probe-1')
        cases_db.delete_case(case_id)

        # If the predicate lacks ``AND deleted_at IS NULL``, this call
        # would succeed silently. The raise is the observable proxy
        # for rowcount=0.
        with pytest.raises(DatabaseError):
            cases_db.mark_notified(case_id)

    def test_tombstone_rowcount_drops_in_batch(self, tmp_db):
        """Batch-level predicate probe: a single tombstone in an
        otherwise-live batch must cause rowcount < len(batch), which
        is what triggers the early-break + rollback path. The raise
        is the observable proxy.
        """
        ids = [_insert(f'TM-probe-b-{i}') for i in range(2)]
        cases_db.delete_case(ids[0])

        with pytest.raises(DatabaseError):
            cases_db.mark_notified_batch(ids)


# ── Cross-layer integration: logic.get_cases_to_notify honours rollback ─

class TestLogicCycleAbortsOnTombstoneRace:
    """Close the loop across layers.

    The unit tests above pin the cases_db contract:
        tombstone in batch → DatabaseError + rollback.

    But the F-011 bug ultimately manifested as a USER-VISIBLE event:
        "I deleted a case and got a reminder for it anyway."

    That requires TWO layers to be correct:
        1. cases_db raises on tombstone (covered above).
        2. logic.get_cases_to_notify catches the raise and does NOT
           enqueue the candidates.

    The existing tests in tests/test_logic.py mock
    ``mark_notified_batch`` — they verify the HANDLER but not the
    end-to-end flow against a real DB with a real tombstone race. If
    some future refactor swaps the DatabaseError path for a
    best-effort retry or a warning log, the mocks keep passing while
    the production cycle silently notifies deleted cases.

    This integration test uses REAL cases_db.mark_notified_batch
    against a REAL tmp_db. The tombstone is introduced by wrapping
    mark_notified_batch so the soft-delete happens AFTER fetch but
    BEFORE the real mark — a deterministic stand-in for the UI thread
    interleaving the audit report describes.
    """

    def _reset_logic_state(self):
        """Defensive: clear dead_letter across tests so a leaky
        previous test can't pre-populate the snapshot and change our
        code path."""
        from modules import logic as _logic
        with _logic._dead_letter_lock:
            _logic._dead_letter.clear()
        _logic._dead_letter_hydrated = True  # skip DB hydration

    def test_cycle_does_not_enqueue_when_case_soft_deleted_mid_race(
        self, tmp_db, monkeypatch,
    ):
        """The canonical F-011 end-to-end scenario.

        Setup: a live case exists and would normally be queued.
        Race: ``mark_notified_batch`` is wrapped so a soft-delete
        lands between fetch and the real mark (the exact window the
        audit report describes).

        Post-fix expectations:
            * real mark_notified_batch raises DatabaseError (tombstone
              predicate now filters the row out).
            * ``get_cases_to_notify`` catches, does NOT put_nowait.
            * The live row's notified_today stays at 0 (rollback
              invariant — critical so the NEXT cycle can re-try).
            * No notification is delivered.

        Pre-fix behaviour (silent bug):
            * mark_notified_batch would "succeed" (tombstone matched).
            * Candidates would be queued.
            * User would receive a reminder for a case they just
              deleted.
        """
        import queue as _queue
        from modules import cases_db as _cases_db
        from modules import logic as _logic
        from utils.deadline_status import DeadlineStatus

        self._reset_logic_state()

        # Insert a real row so the real mark_notified_batch has
        # something to attempt the UPDATE against. The row is live
        # (deleted_at IS NULL); the race wrapper below tombstones it.
        case_id = _insert('TM-integration-1')

        # Synthetic candidate — we don't need get_all_with_status to
        # compute statuses; we just need logic to reach the mark step.
        # The candidate dict mirrors the fields logic actually reads.
        candidate = {
            'id': case_id,
            'days_remaining': -5,
            'deadline_status': DeadlineStatus.EXPIRED,
            'notified_today': 0,
            'exp_date_is_na': 0,
            'is_monitored': 1,
            'mark_text': 'TM-integration-1',
        }

        # Install the race: before the real mark runs, soft-delete
        # the case. This is the deterministic stand-in for "UI thread
        # deleted the case between our fetch and our mark" — the exact
        # scenario the audit report describes.
        original_mark_batch = _cases_db.mark_notified_batch

        def racy_mark_batch(ids):
            # delete_case acquires write_lock internally; write_lock is
            # an RLock and logic.get_cases_to_notify already holds it,
            # so re-entry from the same thread is safe. This mirrors
            # the reentrant-RPC case in production.
            _cases_db.delete_case(case_id)
            # Now the real mark runs and should observe rowcount<len
            # → DatabaseError.
            return original_mark_batch(ids)

        monkeypatch.setattr(_cases_db, 'mark_notified_batch', racy_mark_batch)
        # logic.py imports cases_db as a module and calls
        # ``cases_db.mark_notified_batch`` — patching the module
        # attribute above is sufficient; no logic-side rebind needed.

        q: _queue.Queue = _queue.Queue()
        _logic.get_cases_to_notify(
            q,
            cases_fetcher=lambda: [candidate],
            thresholds_fetcher=lambda: {
                'alert': 90, 'danger': 30,
                'notify_expired': True,
                'repeat_notifications': False,
            },
        )

        # ─ Invariant 1: no notification queued ─
        assert q.empty(), (
            'F-011 integration regression: cycle queued a notification '
            'for a case that was soft-deleted mid-race. The logic-layer '
            'handler failed to abort on DatabaseError.'
        )

        # ─ Invariant 2: DB rollback actually happened ─
        # The tombstone row's notified_today must still be 0. If the
        # rollback leaked, the row would carry notified_today=1 and
        # an Undo of the delete would resurface it in "already
        # notified" state.
        notified_today, last_notified = _raw_select_notified(case_id)
        assert notified_today == 0, (
            'F-011 rollback regression: tombstone was marked '
            'notified_today=1 despite DatabaseError being raised'
        )
        assert last_notified is None

        # ─ Invariant 3: the row IS tombstoned ─
        # Sanity check that the race actually happened — without
        # this, a broken monkeypatch could make all assertions pass
        # vacuously.
        assert _raw_deleted_at(case_id) is not None, (
            'test setup broken: soft-delete never ran, so F-011 was '
            'not exercised'
        )

    def test_cycle_enqueues_when_no_race_occurs(self, tmp_db):
        """Anti-regression: the same integration harness WITHOUT the
        race must successfully queue and mark. Guards against a test
        that passes because the plumbing is broken (e.g. fetcher
        always returns []).
        """
        import queue as _queue
        from modules import cases_db as _cases_db
        from modules import logic as _logic
        from utils.deadline_status import DeadlineStatus

        self._reset_logic_state()

        case_id = _insert('TM-integration-happy')
        candidate = {
            'id': case_id,
            'days_remaining': -5,
            'deadline_status': DeadlineStatus.EXPIRED,
            'notified_today': 0,
            'exp_date_is_na': 0,
            'is_monitored': 1,
            'mark_text': 'TM-integration-happy',
        }

        q: _queue.Queue = _queue.Queue()
        _logic.get_cases_to_notify(
            q,
            cases_fetcher=lambda: [candidate],
            thresholds_fetcher=lambda: {
                'alert': 90, 'danger': 30,
                'notify_expired': True,
                'repeat_notifications': False,
            },
        )

        # Queue receives the batch as a single item (list).
        assert not q.empty()
        delivered = q.get_nowait()
        assert [c['id'] for c in delivered] == [case_id]

        # Real DB reflects the mark.
        notified_today, last_notified = _raw_select_notified(case_id)
        assert notified_today == 1
        assert last_notified is not None


# ── Contract-shape pinning: API is exception-based, not return-value-based ─

class TestMarkNotifiedAPIContractPinned:
    """Pin the *shape* of the mark_notified* API so a future refactor
    that switches to a return-value protocol (``return False`` on
    race) cannot land silently.

    Why this matters: logic.get_cases_to_notify catches
    ``DatabaseError`` to abort the cycle. If someone refactors
    mark_notified_batch to return a status code instead of raising,
    the ``try/except DatabaseError`` in logic.py becomes a no-op —
    the deleted case gets queued to the user anyway, silently
    reintroducing F-011 with zero test-output delta.

    These tests are intentionally small and dumb. They exist ONLY to
    trip CI when the contract shape drifts. Swapping raise→return
    would be a deliberate decision that also requires updating the
    caller and this test.
    """

    def test_mark_notified_returns_none_on_success(self, tmp_db):
        """Success path returns ``None`` (no status code). Any code
        that reads the return value as a boolean/status is treating
        this API incorrectly.
        """
        case_id = _insert('TM-contract-1')
        result = cases_db.mark_notified(case_id)
        assert result is None

    def test_mark_notified_batch_returns_none_on_success(self, tmp_db):
        case_id = _insert('TM-contract-2')
        result = cases_db.mark_notified_batch([case_id])
        assert result is None

    def test_mark_notified_signals_failure_by_raising_not_returning(
        self, tmp_db,
    ):
        """The contract is: failure ⇒ exception, success ⇒ None. A
        future ``return False`` on race would make this test fail
        (no exception raised), forcing a visible code review of the
        API shape.
        """
        case_id = _insert('TM-contract-3')
        cases_db.delete_case(case_id)

        exception_raised = False
        returned_value = 'sentinel'
        try:
            returned_value = cases_db.mark_notified(case_id)
        except DatabaseError:
            exception_raised = True

        assert exception_raised, (
            'Contract regression: mark_notified returned instead of '
            'raising on a tombstoned row. logic.get_cases_to_notify '
            'catches DatabaseError; a silent return would let the '
            'cycle queue a notification for a deleted case. See the '
            'CROSS-LAYER CONTRACT block in modules/logic.py.'
        )
        # Sentinel check — if the exception fires we never reassigned
        # returned_value; belt-and-braces so a buggy patch that both
        # raises AND somehow returns doesn't fool the assertion.
        assert returned_value == 'sentinel'

    def test_mark_notified_batch_signals_failure_by_raising_not_returning(
        self, tmp_db,
    ):
        ids = [_insert(f'TM-contract-b-{i}') for i in range(2)]
        cases_db.delete_case(ids[0])

        exception_raised = False
        returned_value = 'sentinel'
        try:
            returned_value = cases_db.mark_notified_batch(ids)
        except DatabaseError:
            exception_raised = True

        assert exception_raised, (
            'Contract regression: mark_notified_batch returned '
            'instead of raising on a tombstoned row in the batch. '
            'See the CROSS-LAYER CONTRACT block in modules/logic.py.'
        )
        assert returned_value == 'sentinel'


# ── Observability + recovery pipeline (F-011 completeness) ─────────────

class TestFailurePipelineObservability:
    """Close the remaining gap the cross-layer integration test left:

    After the cycle aborts, is the system still OBSERVABLE and
    RECOVERABLE? An abort that vanishes silently is almost as bad as
    a double-notification — support engineers need to see the failure,
    prior dead-letter snapshots must survive, and the next cycle must
    be able to pick up the still-live cases that were rolled back.

    Three signals are load-bearing in
    ``get_cases_to_notify``'s DatabaseError branch (logic.py:722-735):

        1. ``_publish_mark_failure`` — UI/ops observability.
        2. ``_dead_letter_add(dead_ids_snapshot)`` — conditional
           restoration of the PRIOR cycle's dead-letter snapshot,
           which would otherwise be silently lost when this cycle
           fails mid-pipeline.
        3. The rolled-back candidates' ``notified_today=0`` state —
           which is what lets the NEXT cycle re-fetch and retry them.

    Without tests pinning all three, a future refactor that drops
    any one of them regresses silently.
    """

    def _reset_logic_state(self):
        from modules import logic as _logic
        with _logic._dead_letter_lock:
            _logic._dead_letter.clear()
        _logic._dead_letter_hydrated = True

    def _build_candidate(self, case_id: int, mark_text: str) -> dict:
        from utils.deadline_status import DeadlineStatus
        return {
            'id': case_id,
            'days_remaining': -5,
            'deadline_status': DeadlineStatus.EXPIRED,
            'notified_today': 0,
            'exp_date_is_na': 0,
            'is_monitored': 1,
            'mark_text': mark_text,
        }

    def _default_thresholds(self) -> dict:
        return {
            'alert': 90, 'danger': 30,
            'notify_expired': True,
            'repeat_notifications': False,
        }

    # ── Signal 1: publish_mark_failure ────────────────────────────

    def test_publish_mark_failure_is_called_on_tombstone_race(
        self, tmp_db, monkeypatch,
    ):
        """Observability invariant: when the mark step aborts, the
        event bus MUST see an AUDIT_LOG_FAILURE-class event. Without
        this, a silent cycle-abort in production would leave zero
        signal for the user or support engineer — the user just
        never gets their reminder and nobody knows why.

        We patch ``_publish_mark_failure`` at the module level so the
        test observes the exact function the failure branch calls.
        If the branch is refactored to emit a different event
        (different name, direct event_bus.publish, etc.), this test
        trips and forces a visible update.
        """
        import queue as _queue
        from modules import cases_db as _cases_db
        from modules import logic as _logic

        self._reset_logic_state()

        case_id = _insert('TM-obs-1')

        captured_calls: list[tuple[int, Exception]] = []

        def _capture_publish(count, exc):
            captured_calls.append((count, exc))

        monkeypatch.setattr(_logic, '_publish_mark_failure', _capture_publish)

        original_mark_batch = _cases_db.mark_notified_batch

        def racy_mark_batch(ids):
            _cases_db.delete_case(case_id)
            return original_mark_batch(ids)

        monkeypatch.setattr(_cases_db, 'mark_notified_batch', racy_mark_batch)

        q: _queue.Queue = _queue.Queue()
        _logic.get_cases_to_notify(
            q,
            cases_fetcher=lambda: [self._build_candidate(case_id, 'TM-obs-1')],
            thresholds_fetcher=self._default_thresholds,
        )

        assert len(captured_calls) == 1, (
            f'F-011 observability regression: '
            f'_publish_mark_failure was called {len(captured_calls)} times, '
            f'expected exactly 1. A silent mark abort leaves the user '
            f'and support engineers blind.'
        )
        count, exc = captured_calls[0]
        assert count == 1, (
            f'publish_mark_failure count argument drifted: '
            f'expected 1, got {count}'
        )
        # The exception reaching the publisher must be the DatabaseError
        # from the rowcount check, not some wrapping/re-raise — operators
        # rely on this message to diagnose the race.
        from utils.exceptions import DatabaseError as _DbErr
        assert isinstance(exc, _DbErr)

    # ── Signal 2: conditional _dead_letter_add ────────────────────

    def test_no_dead_letter_growth_without_prior_snapshot(
        self, tmp_db, monkeypatch,
    ):
        """The current-cycle candidates are NOT added to dead_letter
        on mark failure. The design choice is deliberate: their rows
        are still live with notified_today=0, so the NEXT cycle's
        SELECT naturally picks them up. Adding them to dead_letter
        here would double-count.

        This test pins that contract. A future refactor that
        "helpfully" adds the current candidates to dead_letter would
        trip this — which is the right moment to confirm the design
        decision is still intended (or document the change).
        """
        import queue as _queue
        from modules import cases_db as _cases_db
        from modules import logic as _logic

        self._reset_logic_state()
        case_id = _insert('TM-obs-2')

        original_mark_batch = _cases_db.mark_notified_batch

        def racy_mark_batch(ids):
            _cases_db.delete_case(case_id)
            return original_mark_batch(ids)

        monkeypatch.setattr(_cases_db, 'mark_notified_batch', racy_mark_batch)

        q: _queue.Queue = _queue.Queue()
        _logic.get_cases_to_notify(
            q,
            cases_fetcher=lambda: [self._build_candidate(case_id, 'TM-obs-2')],
            thresholds_fetcher=self._default_thresholds,
        )

        # Invariant: the current-cycle victim does NOT get promoted to
        # dead_letter. The tombstone makes it unrecoverable anyway; if
        # we added its id to dead_letter, the next cycle's SELECT would
        # skip it (tombstoned) and it would stay forever in the set.
        with _logic._dead_letter_lock:
            remaining = set(_logic._dead_letter)
        assert case_id not in remaining, (
            f'F-011 design regression: victim {case_id} was promoted '
            f'to dead_letter on current-cycle failure. Current-cycle '
            f'candidates must rely on natural retry via notified_today=0 '
            f'in DB, not dead_letter. See logic.py CROSS-LAYER CONTRACT.'
        )

    def test_prior_dead_letter_snapshot_is_restored_on_failure(
        self, tmp_db, monkeypatch,
    ):
        """The recovery invariant that DOES fire: if this cycle
        started with a non-empty dead-letter snapshot (unfinished
        work from a previous cycle), and THIS cycle now fails, those
        PRIOR ids must be put back so the next cycle retries them.

        Without this, a transient failure on cycle N would consume
        the dead-letter snapshot (via ``_dead_letter_drain``) and
        then discard it on the exception path — yesterday's deferred
        notifications silently lost.
        """
        import queue as _queue
        from modules import cases_db as _cases_db
        from modules import logic as _logic

        self._reset_logic_state()

        # Seed dead_letter with a prior-cycle id. We need a real row
        # for mark_notified_batch's WHERE id IN (...) to work, but we
        # use a DIFFERENT id from the victim so the snapshot is
        # genuinely "leftover from yesterday" rather than today's
        # candidate.
        prior_id = _insert('TM-obs-prior')
        with _logic._dead_letter_lock:
            _logic._dead_letter.add(prior_id)

        # Today's victim and candidate — distinct from prior_id.
        victim_id = _insert('TM-obs-victim')
        # Build candidates list so that prior_id comes in via the
        # dead-letter drain path AND victim_id via the main loop.
        # The fetcher returns both as live cases so logic assembles
        # the full batch.
        candidates_fetcher = lambda: [
            self._build_candidate(prior_id, 'TM-obs-prior'),
            self._build_candidate(victim_id, 'TM-obs-victim'),
        ]

        original_mark_batch = _cases_db.mark_notified_batch

        def racy_mark_batch(ids):
            # Delete the victim to force the rowcount mismatch →
            # DatabaseError → exception branch runs.
            _cases_db.delete_case(victim_id)
            return original_mark_batch(ids)

        monkeypatch.setattr(_cases_db, 'mark_notified_batch', racy_mark_batch)

        q: _queue.Queue = _queue.Queue()
        _logic.get_cases_to_notify(
            q,
            cases_fetcher=candidates_fetcher,
            thresholds_fetcher=self._default_thresholds,
        )

        # After the failure, dead_letter must still contain prior_id
        # (restored from the snapshot). If the exception branch
        # dropped it, the prior cycle's deferred work is lost.
        with _logic._dead_letter_lock:
            remaining = set(_logic._dead_letter)
        assert prior_id in remaining, (
            f'F-011 recovery regression: prior dead-letter id '
            f'{prior_id} was consumed by _dead_letter_drain but NOT '
            f'restored when this cycle failed. Prior cycles deferred '
            f'work is silently lost.'
        )

    # ── Signal 3: natural retry on the next cycle ──────────────────

    def test_still_live_batch_members_recover_on_next_cycle(
        self, tmp_db, monkeypatch,
    ):
        """The end-to-end recovery guarantee.

        Cycle 1: batch [A, B, C] with C tombstoned mid-race → full
            rollback → queue stays empty → A, B, C all still have
            notified_today=0 in DB (C as tombstone, A/B as live).
        Cycle 2 (no race): fetcher returns only A, B (C is gone from
            the live view). mark succeeds → queue gets [A, B].

        This is the strongest claim of the rollback design: no work
        is permanently lost for the innocent members of a poisoned
        batch. Without this test, a partial-commit regression (e.g.
        if someone removed BEGIN IMMEDIATE "for performance") would
        silently cost those innocent cases their notifications for
        the rest of the day.
        """
        import queue as _queue
        from modules import cases_db as _cases_db
        from modules import logic as _logic

        self._reset_logic_state()

        ids = [_insert(f'TM-recover-{i}') for i in range(3)]
        victim = ids[-1]

        # ── Cycle 1: race → failure ──
        original_mark_batch = _cases_db.mark_notified_batch

        def racy_mark_batch(batch_ids):
            _cases_db.delete_case(victim)
            return original_mark_batch(batch_ids)

        monkeypatch.setattr(_cases_db, 'mark_notified_batch', racy_mark_batch)

        q1: _queue.Queue = _queue.Queue()
        _logic.get_cases_to_notify(
            q1,
            cases_fetcher=lambda: [
                self._build_candidate(cid, f'TM-recover-{i}')
                for i, cid in enumerate(ids)
            ],
            thresholds_fetcher=self._default_thresholds,
        )
        assert q1.empty(), 'cycle 1 should have aborted'

        # Confirm pre-cycle-2 state: innocent cases still unnotified.
        for cid in ids[:-1]:
            nt, ln = _raw_select_notified(cid)
            assert nt == 0
            assert ln is None

        # ── Cycle 2: race healed, innocents must succeed ──
        # Restore the real mark_notified_batch so cycle 2 runs
        # without the injected delete.
        monkeypatch.setattr(_cases_db, 'mark_notified_batch', original_mark_batch)
        # Fetcher now reflects reality: victim is tombstoned and gone
        # from the live-case view.
        survivors = ids[:-1]
        q2: _queue.Queue = _queue.Queue()
        _logic.get_cases_to_notify(
            q2,
            cases_fetcher=lambda: [
                self._build_candidate(cid, f'TM-recover-{i}')
                for i, cid in enumerate(survivors)
            ],
            thresholds_fetcher=self._default_thresholds,
        )

        # ─ Invariant: innocents were queued on cycle 2 ─
        assert not q2.empty(), (
            'F-011 recovery regression: innocent members of a '
            'poisoned batch were not retried on the next cycle. '
            'The whole point of the rollback design is that they '
            'stay recoverable.'
        )
        delivered = q2.get_nowait()
        assert sorted(c['id'] for c in delivered) == sorted(survivors)

        # ─ Invariant: DB reflects the cycle-2 marks ─
        for cid in survivors:
            nt, ln = _raw_select_notified(cid)
            assert nt == 1
            assert ln is not None
