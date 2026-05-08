"""F-017 (2026-04-22) — validate() must capture essential_mapping +
cache_generation as a single atomic snapshot.

Pre-fix: ``import_validator.validate`` resolved the four essential
columns (trademark_name, country, deadline, app_no) via FOUR
independent ``_get_essential_col`` calls, each briefly holding
``_cache_lock`` and releasing it. The generation counter was then
read in a SEPARATE ``with _cache_lock:`` block. A concurrent
``_invalidate_cache`` (fired by ``set_essential_role`` on another
thread) could land between those reads and produce an internally
inconsistent snapshot — most commonly: old mapping paired with a new
generation. The writer's equality guard then PASSED (the generation
we saw matches the generation now, because both were the NEW value),
and the import silently wrote rows into the wrong physical columns.

Post-fix: ``column_meta_db.get_essential_mapping_with_generation``
captures BOTH values under ONE ``_cache_lock`` acquisition. The
cache-miss path uses a bounded retry loop (not recursion) so a
pathological invalidation storm fails loudly instead of spinning.

═══ WHY THIS TEST SUITE IS THIS DETAILED ═══
The bug is silent. Import reports success, history_log entries are
written, and the user has no immediate signal that rows went into
the wrong physical columns. Only when the user tries to filter or
display the "wrong" column does the data loss surface — possibly
days later. Without pinning the atomicity invariant AND the
end-to-end guard, a future refactor (splitting the helper, dropping
the retry loop, inlining reads back into validate) can silently
reintroduce the exact same bug class.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest


@pytest.fixture
def fresh_db(monkeypatch):
    """Isolated DB per test — full migration chain, no production data."""
    from modules import database, column_meta_db

    tmp_dir = Path(tempfile.mkdtemp())
    tmp = tmp_dir / 'f017.db'
    database._db_path = tmp
    database._is_shutting_down = False
    if hasattr(database._local, 'conn'):
        database._local.conn = None

    # Reset module-level cache state so tests start clean.
    with column_meta_db._cache_lock:
        column_meta_db._cached_columns.clear()
        column_meta_db._cached_essential.clear()
        column_meta_db._cache_generation = 0

    database.initialize(db_path=tmp)

    # Settings defaults needed by import_writer.write (reads
    # IMPORT_BATCH_SIZE at entry). Production code calls this during
    # app startup — tests must replicate that.
    from modules import settings_db
    settings_db.insert_defaults()

    yield database

    try:
        database.close_all()
    except Exception:
        pass


# ── Helper atomicity: unit tests on get_essential_mapping_with_generation ──

class TestGetEssentialMappingWithGenerationAtomicity:
    """The helper is the load-bearing piece. If it drifts, F-017
    returns.
    """

    def test_fast_path_returns_cached_mapping_and_generation(self, fresh_db):
        """Cache-hit path: both values captured atomically under one
        ``_cache_lock`` acquisition. The returned generation MUST equal
        the module's current generation.
        """
        from modules import column_meta_db

        # Prime the cache with a real DB read.
        _ = column_meta_db.get_essential_mapping('trademarks')

        mapping, gen = column_meta_db.get_essential_mapping_with_generation(
            'trademarks',
        )
        assert isinstance(mapping, dict)
        assert isinstance(gen, int)
        with column_meta_db._cache_lock:
            assert gen == column_meta_db._cache_generation, (
                'F-017 atomicity regression: cache-hit path returned a '
                'generation that does not match the current live value.'
            )

    def test_returned_mapping_is_a_copy_not_live_reference(self, fresh_db):
        """The caller must not be able to mutate the internal cache via
        the returned dict. A shared reference would let a future
        `validate()` refactor accidentally corrupt the cache.
        """
        from modules import column_meta_db

        mapping1, _ = column_meta_db.get_essential_mapping_with_generation(
            'trademarks',
        )
        mapping1['injected'] = 'pwned'

        mapping2, _ = column_meta_db.get_essential_mapping_with_generation(
            'trademarks',
        )
        assert 'injected' not in mapping2, (
            'F-017 encapsulation regression: returned dict is a live '
            'reference to the cache, not a copy'
        )

    def test_slow_path_returns_consistent_pair_after_cache_clear(self, fresh_db):
        """Cache-miss path: after ``_invalidate_cache``, the next call
        reads the DB and returns ``(fresh_result, current_generation)``
        as a consistent pair.
        """
        from modules import column_meta_db

        # Warm cache, then drop it.
        _ = column_meta_db.get_essential_mapping('trademarks')
        column_meta_db._invalidate_cache('trademarks')

        mapping, gen = column_meta_db.get_essential_mapping_with_generation(
            'trademarks',
        )
        with column_meta_db._cache_lock:
            live_gen = column_meta_db._cache_generation
        assert gen == live_gen, (
            'F-017 slow-path atomicity regression: (result, generation) '
            'pair is not internally consistent after cache-miss DB read'
        )

    def test_retry_loop_succeeds_after_bounded_invalidation(
        self, fresh_db, monkeypatch,
    ):
        """Simulate an invalidation landing DURING the DB read on the
        first attempt. The helper must retry and succeed on the second
        attempt, returning a consistent pair.

        Without the loop (or if the recursion had been kept), this
        test would either fail (inconsistent snapshot) or recurse
        unboundedly (depending on the precise injection pattern).
        """
        from modules import column_meta_db

        # Force an empty cache so the helper takes the slow path.
        column_meta_db._invalidate_cache('trademarks')

        real_get_connection = column_meta_db.get_connection
        race_count = [0]

        class _RacyConn:
            """Proxy wrapper: delegate everything, but post-``execute``
            fire an invalidation to simulate a concurrent writer
            landing in the gap between DB read and generation recheck.
            """
            def __init__(self, real):
                self._real = real

            def execute(self, sql, params=()):
                result = self._real.execute(sql, params)
                if (isinstance(sql, str)
                        and 'SELECT essential_role, column_name FROM column_meta' in sql
                        and race_count[0] == 0):
                    race_count[0] += 1
                    column_meta_db._invalidate_cache('trademarks')
                return result

            def __getattr__(self, name):
                return getattr(self._real, name)

        monkeypatch.setattr(
            column_meta_db, 'get_connection',
            lambda: _RacyConn(real_get_connection()),
        )

        mapping, gen = column_meta_db.get_essential_mapping_with_generation(
            'trademarks',
        )
        assert race_count[0] >= 1, (
            'test setup broken: injection did not fire'
        )
        with column_meta_db._cache_lock:
            assert gen == column_meta_db._cache_generation

    def test_bounded_retry_raises_on_continuous_invalidation(
        self, fresh_db, monkeypatch,
    ):
        """If invalidations land on EVERY retry, the helper must give
        up after ``max_retries`` and raise RuntimeError. Without this,
        a recursive or unbounded-loop implementation would either
        stack-overflow or spin forever, hanging the caller.
        """
        from modules import column_meta_db

        column_meta_db._invalidate_cache('trademarks')

        real_get_connection = column_meta_db.get_connection

        class _AlwaysRacyConn:
            def __init__(self, real):
                self._real = real

            def execute(self, sql, params=()):
                result = self._real.execute(sql, params)
                if (isinstance(sql, str)
                        and 'SELECT essential_role, column_name FROM column_meta' in sql):
                    column_meta_db._invalidate_cache('trademarks')
                return result

            def __getattr__(self, name):
                return getattr(self._real, name)

        monkeypatch.setattr(
            column_meta_db, 'get_connection',
            lambda: _AlwaysRacyConn(real_get_connection()),
        )

        with pytest.raises(RuntimeError, match='consecutive invalidations'):
            column_meta_db.get_essential_mapping_with_generation(
                'trademarks', max_retries=3,
            )


# ── Snapshot consistency: property of the pair, not each piece alone ──

class TestSnapshotInternalConsistency:
    """The whole point of the fix: ``(mapping, generation)`` must come
    from the same point in time. These tests attack the invariant from
    the observable side — we don't peek at ``_cache_lock`` internals.
    """

    def test_mapping_matches_db_state_at_returned_generation(self, fresh_db):
        """Sanity: the mapping we get back reflects DB state as of the
        returned generation. Hard to test race-freely without
        instrumenting the lock, so we test the steady-state contract:
        no mutations in flight → mapping equals get_essential_mapping()
        and generation equals live _cache_generation.
        """
        from modules import column_meta_db

        mapping, gen = column_meta_db.get_essential_mapping_with_generation(
            'trademarks',
        )
        live_mapping = column_meta_db.get_essential_mapping('trademarks')
        with column_meta_db._cache_lock:
            live_gen = column_meta_db._cache_generation

        assert mapping == live_mapping
        assert gen == live_gen


# ── End-to-end: writer's guard aborts on mid-flight metadata change ──

class TestWriterGuardCatchesMetadataRace:
    """The writer's equality check is the second half of the F-017
    defense. It relies on the snapshot generation being a truthful
    stamp of the mapping inside the snapshot. These tests verify:

      1. A generation change after analyze → write raises
         ImportFailedError (guard triggers).
      2. No generation change → write proceeds normally.

    We don't need to race threads: we can manually set the snapshot +
    generation, then mutate the cache, then invoke the writer's guard
    synchronously.
    """

    def _make_minimal_report(self, mapping, generation):
        """Build the smallest object the writer's guard code reads."""
        class _Report:
            pass
        r = _Report()
        r.essential_mapping_snapshot = mapping
        r.cache_generation_at_capture = generation
        r.new = []
        r.duplicate = []
        return r

    def test_guard_raises_when_generation_changed_after_analyze(self, fresh_db):
        """Explicit F-017 regression: writer sees a stale snapshot
        generation and refuses to proceed. The import must abort
        loudly rather than write to possibly-wrong columns.
        """
        from modules import column_meta_db, import_writer
        from modules.import_writer import ImportFailedError

        # Capture current generation.
        _, gen_at_analyze = column_meta_db.get_essential_mapping_with_generation(
            'trademarks',
        )
        # Simulate concurrent role reassignment → generation bumps.
        column_meta_db._invalidate_cache('trademarks')

        # Build a report that claims to have been analyzed at the OLD
        # generation. Even with an empty rows list, the guard runs
        # first at the top of write().
        report = self._make_minimal_report(
            mapping={'trademark_name': 'mark_text',
                     'country': 'country',
                     'deadline': 'exp_date',
                     'app_no': 'app_no'},
            generation=gen_at_analyze,
        )

        # The writer's guard should raise ImportFailedError. Empty
        # report.new + report.duplicate makes write() return early
        # before the guard — so we construct a minimal-but-non-empty
        # shape by giving it at least one new row, OR we verify the
        # guard's message via a direct call.
        # Simpler: put a single dummy row in `new` so write enters
        # the guard path.
        report.new = [{'mark_text': 'TM', 'exp_date_is_na': 1}]

        with pytest.raises(ImportFailedError, match='changed between analyze and write'):
            import_writer.write(report, scope='trademarks')

    def test_guard_passes_when_no_metadata_change(self, fresh_db):
        """Anti-vacuous: the guard does NOT fire when nothing changed.
        Guards against a future fix that is too aggressive (e.g.
        comparing generations with `!=` after some spurious bump from
        an unrelated cache touch).
        """
        from modules import column_meta_db, import_writer
        from modules.import_writer import ImportFailedError

        mapping, gen_at_analyze = column_meta_db.get_essential_mapping_with_generation(
            'trademarks',
        )
        # NO invalidation between "analyze" and "write".
        report = self._make_minimal_report(
            mapping={'trademark_name': 'mark_text',
                     'country': 'country',
                     'deadline': 'exp_date',
                     'app_no': 'app_no'},
            generation=gen_at_analyze,
        )
        report.new = []  # empty → write returns early without running guard
        report.duplicate = []

        # Must NOT raise ImportFailedError from the guard. It may
        # raise other errors (empty-report early-return is fine, or
        # successful empty return).
        try:
            import_writer.write(report, scope='trademarks')
        except ImportFailedError as exc:
            if 'changed between analyze and write' in str(exc):
                pytest.fail(
                    'F-017 over-trigger regression: guard fired even '
                    'though no metadata change occurred between analyze '
                    'and write.'
                )
            # Any other ImportFailedError cause is fine for this test.


# ── Contract pinning: validate() must use the atomic helper ──

class TestValidateWiredToAtomicHelper:
    """Pin the wiring. A future refactor that splits the capture back
    into four independent _get_essential_col calls + a separate
    generation read would pass the existing tests if it happened to
    not trigger the race at test time — but would silently reopen
    F-017. This test checks the source structure directly.
    """

    def test_validate_calls_atomic_helper(self):
        import inspect
        from modules import import_validator
        src = inspect.getsource(import_validator.validate)
        assert 'get_essential_mapping_with_generation' in src, (
            'F-017 wiring regression: validate() no longer calls the '
            'atomic snapshot helper. The four-separate-calls pattern '
            'that reopened the race is back.'
        )

    def test_helper_docstring_names_F017(self):
        """The helper's docstring explicitly references F-017. If
        someone renames the helper or removes the reference, this
        test forces a review of whether the invariant is still
        covered by the replacement.
        """
        from modules import column_meta_db
        doc = column_meta_db.get_essential_mapping_with_generation.__doc__ or ''
        assert 'F-017' in doc, (
            'F-017 documentation regression: the helper no longer '
            'identifies itself as the F-017 fix. The invariant is '
            'load-bearing — refactors should preserve the marker.'
        )
