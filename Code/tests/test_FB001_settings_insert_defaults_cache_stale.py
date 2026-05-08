"""2026-04-24 — Pattern B finding (cache → stale → overwrite): FB-001.

The cache-stale pattern hunt surfaced a real bug in
``settings_db.insert_defaults``:

    1. A reader queries ``get(key)`` for a key that doesn't exist
       yet. Returns ``None``. Cache records ``None`` for the key so
       subsequent misses don't round-trip to SQLite.
    2. ``insert_defaults()`` runs (startup-ordering quirk, test setup,
       manual reset). It INSERTs the default value in SQLite. It does
       NOT invalidate the cache.
    3. Next ``get(key)`` → cache hit → returns stale ``None`` even
       though SQLite now has the real default.

Reproducible: on a fresh DB, reading ``SystemKeys.IMPORT_BATCH_SIZE``
before ``insert_defaults()`` populates the cache with ``None``. After
``insert_defaults()`` inserts ``'1000'`` into the DB, subsequent
reads still return ``None`` from the stale cache entry. The bug is
silent — no log entry, no exception, just a stale value.

Impact: components that do ``get_int(SystemKeys.IMPORT_BATCH_SIZE)``
raise ``DatabaseError('Required setting ... not found')`` — as if
``insert_defaults`` never ran, even though the DB has the value.

Compare with ``restore_defaults()`` which correctly invalidates the
cache AFTER commit ([settings_db.py:650](modules/settings_db.py#L650)):
``insert_defaults`` has the same write+invalidate contract but
missed the invalidation step.

The fix: ``insert_defaults`` now acquires ``write_lock`` (same as
``restore_defaults``) and calls ``_invalidate_cache(None)`` after
commit. The managed-connection path (caller provides ``conn``, owns
the transaction) invalidates at function exit too — if the caller
rolls back, the invalidation was wasteful-but-safe (next read
re-populates from DB, which reflects the rollback).
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture
def fresh_db():
    from modules import database

    tmp = Path(tempfile.mkdtemp()) / 'insert_defaults_cache.db'
    database.initialize(db_path=tmp)
    yield database
    try:
        database.close_all()
    except Exception:
        pass


# ── Core: stale-cache bug reproducer ──────────────────────────────────

def test_FB001_insert_defaults_invalidates_cache_after_prior_read(fresh_db):
    """FB-001 regression: if a reader queried a key before
    insert_defaults ran, the cache must not keep serving the stale
    None after the default is inserted."""
    from modules import settings_db
    from utils.setting_keys import SystemKeys

    # Simulate a component reading a setting before insert_defaults.
    # This is the real startup-ordering scenario the bug targets.
    before = settings_db.get(SystemKeys.IMPORT_BATCH_SIZE)
    assert before is None  # key doesn't exist yet
    # Cache now contains {key: None} (negative cache).
    assert SystemKeys.IMPORT_BATCH_SIZE in settings_db._settings_cache
    assert settings_db._settings_cache[SystemKeys.IMPORT_BATCH_SIZE] is None

    # insert_defaults runs (as main.py does at startup, or as a test
    # fixture, or via a manual reset).
    settings_db.insert_defaults()

    # The DB now has the real default value.
    conn = fresh_db.get_connection()
    row = conn.execute(
        'SELECT value FROM app_settings WHERE key = ?',
        (SystemKeys.IMPORT_BATCH_SIZE,),
    ).fetchone()
    assert row is not None and row[0] is not None, (
        'DB should contain the default after insert_defaults'
    )

    # Next get() must see the DB value, not the stale cached None.
    after = settings_db.get(SystemKeys.IMPORT_BATCH_SIZE)
    assert after is not None, (
        f'FB-001 regression: get() returned stale None after '
        f'insert_defaults inserted the key. DB has {row[0]!r} but '
        f'cache serves None because insert_defaults did not '
        f'invalidate the cache.'
    )
    assert after == row[0]


def test_FB001_get_int_works_after_prior_miss(fresh_db):
    """End-to-end: get_int() raises DatabaseError pre-fix because the
    stale cached None survives insert_defaults and the required-but-
    missing guard fires."""
    from modules import settings_db
    from utils.setting_keys import SystemKeys

    # Prime the cache with a None.
    settings_db.get(SystemKeys.IMPORT_BATCH_SIZE)

    settings_db.insert_defaults()

    # This call must succeed — pre-fix it raised
    # "Required setting 'import_batch_size' not found".
    value = settings_db.get_int(SystemKeys.IMPORT_BATCH_SIZE)
    assert isinstance(value, int)
    assert value > 0


# ── Generation counter also bumps ─────────────────────────────────────

def test_FB001_generation_bumps_after_insert_defaults(fresh_db):
    """Callers that cache derived values using ``get_generation()`` as
    a freshness probe (per the consistency contract in
    ``settings_db.py``) need the counter to bump when insert_defaults
    materialises settings. Otherwise a pre-insert snapshot-reader
    would not realise the world changed."""
    from modules import settings_db

    # Trigger a cache miss so the generation is observable.
    settings_db.get('labels_migrated_v2')
    gen_before = settings_db.get_generation()

    settings_db.insert_defaults()

    gen_after = settings_db.get_generation()
    assert gen_after > gen_before, (
        f'FB-001 regression: get_generation() did not bump across '
        f'insert_defaults (before={gen_before}, after={gen_after}). '
        f'Callers that memoise settings-derived values cannot detect '
        f'the state change.'
    )


# ── Happy path preserved: idempotent re-run does not corrupt ──────────

def test_FB001_insert_defaults_is_still_idempotent(fresh_db):
    """The fix must not regress the INSERT-OR-IGNORE semantic. A user
    who ran the app, changed a setting, and restarted must not have
    their customisation clobbered by a second insert_defaults call."""
    from modules import settings_db
    from utils.setting_keys import NotificationKeys

    settings_db.insert_defaults()
    # Simulate user customisation.
    settings_db.set_value(NotificationKeys.CHECK_INTERVAL, '9999')
    assert settings_db.get(NotificationKeys.CHECK_INTERVAL) == '9999'

    # Second call (e.g. app restart).
    settings_db.insert_defaults()

    # The user's value survives.
    assert settings_db.get(NotificationKeys.CHECK_INTERVAL) == '9999'
