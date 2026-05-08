"""SQLite connection management + table creation + schema migration.

Solves three problems:
    1. Thread Safety: threading.local() gives each thread its own connection.
    2. Connection Leaks: A regular set() tracks all connections; atexit closes
       all on exit. _ConnectionWrapper enables weakref support for sqlite3.Connection.
    3. Connection Health: SELECT 1 detects stale connections and replaces them.

    Dead connections from terminated threads are cleaned up periodically by
    _cleanup_dead_connections() every _CLEANUP_INTERVAL_SECONDS.

    R3-7: uvicorn worker-thread compatibility.
        Each FastAPI request runs in a worker thread from the anyio thread
        pool. The thread-local pattern here creates a fresh connection per
        worker thread on first call (database.py:get_connection), and
        _cleanup_dead_connections sweeps closed-thread connections every
        ~60 seconds — matching uvicorn's thread recycling cadence. This
        contract is verified by tests/test_rpc_thread_lifecycle.py and
        tests/test_rpc_dispatch.py.

Usage:
    from modules.database import get_connection, initialize
    initialize()            # once at startup
    conn = get_connection() # anywhere DB is needed
"""

import threading
import atexit
import sqlite3
import logging
import time
from contextlib import contextmanager
from pathlib import Path

import re

from utils.helpers import DB_PATH

logger = logging.getLogger(__name__)

_SAFE_COL_RE = re.compile(r'^[a-zA-Z_][a-zA-Z0-9_]*$')


def _safe_col(name: str) -> str:
    """Validate a column name before SQL interpolation (defense-in-depth)."""
    if not _SAFE_COL_RE.match(name):
        raise RuntimeError(f'Unsafe column name from column_meta: {name!r}')
    return name

class _ConnectionWrapper:
    """Thin wrapper around sqlite3.Connection to enable weakref support.

    sqlite3.Connection does not support weakref by default.
    Wrapping it in a class with __weakref__ slot allows WeakSet tracking,
    which means Python can automatically clean up dead connections
    when their owning thread dies — no manual cleanup needed.

    All attribute access is transparently delegated to the real connection
    via __getattr__, so callers use this exactly like sqlite3.Connection.

    Dunder method delegation:
        Python looks up dunder methods on the type, not the instance, so
        __getattr__ cannot intercept them. The following are explicitly
        delegated because they are used in the codebase:
            __enter__ / __exit__  — context manager (used by `with conn:`)
            backup()             — C-level method requiring real self

        Other dunder methods (__bool__, __hash__, __repr__, __del__, etc.)
        are NOT delegated because no code path invokes them on a connection
        object. __del__ is intentionally omitted: connection lifecycle is
        managed by close_all() + atexit, not by garbage collection.
        If a future change requires a dunder, add an explicit delegation here
        rather than relying on __getattr__ — it will not work for dunders.
    """
    # Issue 004 FIX (2026-04-18): ``_tainted`` is a wrapper-local flag set
    # by ``atomic_ddl_transaction`` when a critical cleanup pragma (e.g.
    # ``PRAGMA foreign_keys = ON``) could not be restored. ``get_connection``
    # drops and replaces any tainted connection on the next call so the
    # thread-local cache never hands out an FK-disabled handle.
    __slots__ = (
        '_conn', '__weakref__', '_owner_thread', '_owner_thread_obj',
        '_tainted',
    )

    def __init__(self, conn: sqlite3.Connection) -> None:
        object.__setattr__(self, '_conn', conn)
        object.__setattr__(self, '_tainted', False)

    def __getattr__(self, name: str):
        return getattr(object.__getattribute__(self, '_conn'), name)

    def __setattr__(self, name: str, value) -> None:
        if name in (
            '_conn', '__weakref__', '_owner_thread',
            '_owner_thread_obj', '_tainted',
        ):
            object.__setattr__(self, name, value)
        else:
            setattr(object.__getattribute__(self, '_conn'), name, value)

    def __enter__(self):
        object.__getattribute__(self, '_conn').__enter__()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        return object.__getattribute__(self, '_conn').__exit__(exc_type, exc_val, exc_tb)

    def backup(self, target, *, pages: int = -1, progress=None) -> None:
        """Delegate backup() to the real sqlite3.Connection.

        sqlite3.Connection.backup() is a C-level method that checks the type
        of 'self'. __getattr__ delegation finds the method but 'self' remains
        the wrapper, which can cause failures. This explicit method ensures
        the real connection is used as the source.
        """
        object.__getattribute__(self, '_conn').backup(target, pages=pages, progress=progress)

_local = threading.local()
_all_connections: set = set()
_db_path: Path | None = None  # Set by initialize() — allows tests to inject ':memory:'

# F-001: per-thread re-entrancy guard for _resolve_connection_timeout.
# settings_db.get_int → settings_db.get → get_connection. On the very first
# get_connection() in any thread, _local.conn is still None, so naively
# calling _resolve_connection_timeout would recurse until RecursionError —
# leaking ~1000 SQLite connections (one per unwinding frame) before the
# broad ``except Exception`` in the resolver catches it. The guard makes
# the resolver return the default immediately on re-entry, breaking the
# cycle without any leaked connections.
# _ConnectionWrapper supports weakref — dead connections cleaned up automatically
_lock = threading.Lock()
_is_shutting_down: bool = False
_db_generation: int = 0

# ─────────────────────────────────────────────────────────────────────────
# F-005 runtime guard (2026-04-22 review follow-up)
# ─────────────────────────────────────────────────────────────────────────
# ``restore_from_backup`` runs a filesystem transaction on ``app.db`` +
# its sidecars. The sidecars-first ordering closes the "stale WAL next
# to new DB" window, but that alone is not sufficient: SQLite's runtime
# behaviour depends on MORE than files (OS file locks, WAL journaling
# state, connection pool caches). If ANY caller opens a connection on
# ``app.db`` while restore is mid-flight:
#   * Windows file locks taken by the open may block our ``Path.rename``
#     or ``Path.replace``, raising errors mid-commit.
#   * The caller's connection sees a DB in an intermediate state
#     (source→tmp→replace); its view is undefined.
#   * The OS WAL file handle held by that caller can prevent the
#     sidecar rename from succeeding.
#
# The flag below is the RUNTIME ENFORCEMENT of the invariant documented
# in ``restore_from_backup``'s banner: ``get_connection`` raises if
# called while restore is in progress. Turns an assumption
# ("no code currently opens the DB during restore") into an enforced
# rule that any future refactor adding a pre-init DB probe / scheduler
# bootstrap / signal handler will hit immediately instead of silently
# corrupting state.
#
# A simple module-level bool is sufficient — Python GIL makes single-
# attribute reads/writes atomic. No lock needed. The flag is set at
# the top of ``restore_from_backup`` and cleared in its ``finally``.
_restore_in_progress: bool = False

# ── Dead-connection cleanup throttle ───────────────────────────────
# _cleanup_dead_connections() scans all active threads and compares
# them to _all_connections. Running it on every get_connection() call
# (200+ times per session) is wasteful since dead connections in this
# app are extremely rare (only when APScheduler recreates its thread).
# Running every _CLEANUP_INTERVAL_SECONDS is sufficient and efficient.
_CLEANUP_INTERVAL_SECONDS: float = 60.0    # run cleanup every 60 s (D-01 hardening)

# ── DB connection timeouts (D-02 hardening) ────────────────────────
# Defaults are conservative so behaviour matches the previous code base
# unless the user overrides via settings. Clamps prevent a corrupt
# settings row from either stalling the UI forever or starving writers.
_DB_MAIN_TIMEOUT_DEFAULT: int = 15
_DB_BG_TIMEOUT_DEFAULT: int = 30
_DB_MAIN_TIMEOUT_RANGE = (5, 60)
_DB_BG_TIMEOUT_RANGE = (10, 120)


def _resolve_connection_timeout(is_main: bool) -> int:
    """Return the per-connection timeout for the current thread.

    Reads optional overrides from settings_db; falls back to defaults
    if settings_db is unavailable (e.g. during early initialize() before
    the app_settings table exists). Always returns a value within the
    documented clamp range so a misconfigured override cannot break
    the application.

    F-001: ``settings_db.get_int`` calls ``get_connection`` which calls
    this function again. On the very first call in any thread the
    thread-local connection is still ``None`` so without a guard we
    would recurse until ``RecursionError``, leaking one SQLite
    connection per unwinding stack frame. A thread-local re-entry
    flag short-circuits the second entry and returns the default,
    breaking the cycle cleanly.
    """
    default = _DB_MAIN_TIMEOUT_DEFAULT if is_main else _DB_BG_TIMEOUT_DEFAULT
    lo, hi = _DB_MAIN_TIMEOUT_RANGE if is_main else _DB_BG_TIMEOUT_RANGE
    # Re-entrancy guard — return the default if we're already inside
    # _resolve_connection_timeout on this thread.
    if getattr(_local, 'resolving_timeout', False):
        return default
    _local.resolving_timeout = True
    try:
        # Local import to avoid a hard import cycle: settings_db imports
        # database for get_connection(). At call time the cycle is broken
        # because both modules are fully loaded.
        from modules import settings_db
        key = 'DB_MAIN_THREAD_TIMEOUT' if is_main else 'DB_BACKGROUND_TIMEOUT'
        raw = settings_db.get_int(key, default=default)
        value = int(raw)
    except Exception:
        return default
    finally:
        _local.resolving_timeout = False
    if value < lo:
        return lo
    if value > hi:
        return hi
    return value
_last_cleanup_time: float = 0.0            # timestamp of last cleanup (monotonic)
# ── End throttle config ────────────────────────────────────────────

CURRENT_SCHEMA_VERSION: int = 24


def _assert_migration_blocks_ascending() -> None:
    """R6-11: defensive check that `if version < N:` blocks in initialize()
    appear in strictly ascending N order. Catches the v15-after-v18 footgun
    where a developer adds v20 in the wrong place and breaks fresh installs.

    Idempotent: runs once per process via a module-level flag.
    """
    global _migration_order_checked
    if _migration_order_checked:
        return
    _migration_order_checked = True
    try:
        import inspect
        import re
        src = inspect.getsource(initialize)
        seen: list[int] = []
        for m in re.finditer(r'if\s+version\s*<\s*(\d+)\s*:', src):
            seen.append(int(m.group(1)))
        # Strict ascending check
        for i in range(1, len(seen)):
            if seen[i] < seen[i - 1]:
                # Note: log only — fresh installs DO work because all blocks
                # are `if` not `elif`. The warning surfaces the footgun for
                # the next developer to fix.
                import logging as _logging
                _logging.getLogger(__name__).warning(
                    'R6-11: migration blocks out of order: %s '
                    '(block v%d appears after v%d). Fix by reordering the '
                    'blocks inside initialize() into strict ascending order.',
                    seen, seen[i], seen[i - 1],
                )
                break
    except Exception:
        pass


_migration_order_checked: bool = False

# Workspace scopes — every case row belongs to exactly one scope.
# 'trademarks' is the historical default; all pre-v16 rows are migrated to it.
SCOPE_TRADEMARKS: str = 'trademarks'
SCOPE_LAW: str = 'law'
VALID_SCOPES: frozenset[str] = frozenset({SCOPE_TRADEMARKS, SCOPE_LAW})
DEFAULT_SCOPE: str = SCOPE_TRADEMARKS
_fts_available: bool = False


@contextmanager
def atomic_ddl_transaction(conn: '_ConnectionWrapper', *,
                           foreign_keys_off: bool = False):
    """Context manager for atomic DDL migrations (F-16).

    Python's sqlite3 module with default isolation_level="" issues implicit
    COMMIT before DDL statements (CREATE TABLE, ALTER TABLE, DROP TABLE),
    breaking atomicity of table-rebuild migrations.

    This context manager temporarily switches the underlying connection to
    isolation_level=None (true autocommit mode) where Python passes SQL
    directly to SQLite without interference. It then wraps all operations
    in an explicit BEGIN IMMEDIATE / COMMIT transaction. SQLite natively
    supports transactional DDL, so CREATE, DROP, and ALTER TABLE can all
    be rolled back within the transaction.

    Args:
        conn: The _ConnectionWrapper to operate on.
        foreign_keys_off: If True, sets PRAGMA foreign_keys = OFF and
            PRAGMA legacy_alter_table = ON before BEGIN. This is required
            for table-rebuild migrations that rename parent tables:
            - foreign_keys OFF disables FK constraint checking
            - legacy_alter_table ON prevents ALTER TABLE RENAME from
              updating FK references in child tables (which would leave
              broken references after the old table is dropped)
            Both PRAGMAs are no-ops inside a transaction, so they must
            be issued before BEGIN.

    Usage:
        with atomic_ddl_transaction(conn):
            conn.execute('ALTER TABLE foo RENAME TO _foo_old')
            conn.execute('CREATE TABLE foo (...)')
            conn.execute('INSERT INTO foo SELECT ... FROM _foo_old')
            conn.execute('DROP TABLE _foo_old')
        # COMMIT on clean exit, ROLLBACK on exception
    """
    raw = object.__getattribute__(conn, '_conn')
    old_isolation = raw.isolation_level
    try:
        # Flush any pending implicit transaction before switching mode
        try:
            raw.commit()
        except Exception:
            pass

        # True autocommit — Python won't issue implicit COMMITs on DDL
        raw.isolation_level = None

        if foreign_keys_off:
            raw.execute('PRAGMA foreign_keys = OFF')
            # Prevent RENAME from updating FK references in child tables
            raw.execute('PRAGMA legacy_alter_table = ON')

        raw.execute('BEGIN IMMEDIATE')
        yield conn
        raw.execute('COMMIT')
    except BaseException:
        try:
            raw.execute('ROLLBACK')
        except Exception:
            pass
        raise
    finally:
        if foreign_keys_off:
            try:
                raw.execute('PRAGMA legacy_alter_table = OFF')
            except Exception as _la_exc:
                # Cosmetic PRAGMA — log at debug and carry on. Leaving
                # ``legacy_alter_table=ON`` is benign outside a RENAME.
                logger.debug(
                    'atomic_ddl_transaction: legacy_alter_table OFF '
                    'failed: %s', _la_exc,
                )
            try:
                raw.execute('PRAGMA foreign_keys = ON')
            except Exception as _fk_exc:
                # Issue 004 FIX (2026-04-18): FK enforcement is a
                # correctness invariant. Previously this exception was
                # swallowed and the thread-local cache kept handing out
                # a connection with FK=OFF — future INSERTs on this
                # thread could create orphan rows silently. We now mark
                # the wrapper tainted so ``get_connection`` drops it on
                # the next call and builds a fresh one (where the
                # default PRAGMA re-applies cleanly).
                logger.error(
                    'atomic_ddl_transaction: could not restore '
                    'PRAGMA foreign_keys = ON (%s) — marking connection '
                    'tainted; it will be replaced on the next '
                    'get_connection call.', _fk_exc,
                )
                try:
                    object.__setattr__(conn, '_tainted', True)
                except Exception as _taint_exc:
                    logger.debug(
                        'atomic_ddl_transaction: could not taint '
                        'connection wrapper: %s', _taint_exc,
                    )
        raw.isolation_level = old_isolation


def is_fts_available() -> bool:
    """Returns True if FTS5 trigram search was successfully initialised.

    Set during initialize() by checking whether cases_fts exists in sqlite_master.
    False on SQLite builds that lack the trigram tokenizer — LIKE fallback is used instead.
    """
    return _fts_available


def _cleanup_dead_connections() -> None:
    """Remove connections from threads that no longer exist.

    With a regular set (not WeakSet), dead connections must be removed
    explicitly. This function scans for connections whose owning thread
    has terminated and removes them.
    """
    # F-003 fix: use the stored thread object's is_alive() instead of
    # comparing idents. Thread idents can be reused by Python after a
    # thread terminates, which would cause a dead connection to be
    # falsely matched to a new alive thread with the same ident.
    with _lock:
        dead = []
        for c in _all_connections:
            owner = getattr(c, '_owner_thread_obj', None)
            if owner is not None and not owner.is_alive():
                dead.append(c)
            elif owner is None:
                # Legacy connection without _owner_thread_obj — fall back
                # to ident check for backward compatibility.
                alive_idents = {t.ident for t in threading.enumerate()}
                if getattr(c, '_owner_thread', None) not in alive_idents:
                    dead.append(c)
        for c in dead:
            try:
                c.close()
            except Exception:
                # ME-9: connection close failures during cleanup are
                # benign (the owning thread is already gone) but worth
                # noting at debug level for diagnosis.
                logger.debug(
                    '_cleanup_dead_connections: close failed', exc_info=True,
                )
            _all_connections.discard(c)
        count = len(_all_connections)
    if count > 0:
        logger.debug(
            '_cleanup_dead_connections: %d active connection(s) tracked', count
        )


def get_connection() -> _ConnectionWrapper:
    """Returns a SQLite connection specific to the current thread.

    - If there is a live connection → returns it directly.
    - If the connection is stale (closed) → cleans it up and creates a new one.
    - Cleans up connections from dead threads every _CLEANUP_INTERVAL_SECONDS
      (not on every call — scanning all threads on every DB access is wasteful).
    - If there is no connection → creates a new one with PRAGMAs.
    - If shutdown is in progress → raises ProgrammingError immediately.

    Settings for each new connection:
        - row_factory = sqlite3.Row (name-based access)
        - journal_mode = WAL (concurrent read and write)
        - synchronous = NORMAL (performance/safety balance with WAL)
        - foreign_keys = ON (enable foreign key constraints)

    Returns:
        sqlite3.Connection ready for use.
    """
    if _is_shutting_down:
        raise sqlite3.ProgrammingError('Database is shutting down — connection refused')
    # F-005 follow-up (2026-04-22): hard-block connections while
    # ``restore_from_backup`` is mid-commit. Without this, a concurrent
    # open would take a file lock that prevents our rename/replace, AND
    # see an intermediate filesystem state whose semantics are undefined.
    # See the banner in ``restore_from_backup`` for the full rationale.
    if _restore_in_progress:
        raise sqlite3.ProgrammingError(
            'Database restore in progress — get_connection refused. '
            'This is a runtime invariant: no caller may open a connection '
            'on app.db while restore_from_backup is executing. If you '
            'hit this, some startup code path was added between '
            'helpers.ensure_dirs() and database.initialize() that opens '
            'the DB too early — move that work AFTER _setup_database.'
        )
    # ── Throttled cleanup of dead-thread connections ───────────────
    # _lock protects _last_cleanup_time from concurrent reads/writes.
    # Cleanup itself is called outside the lock to avoid re-entrancy
    # (_cleanup_dead_connections also acquires _lock internally).
    global _last_cleanup_time
    now = time.monotonic()
    with _lock:
        _run_cleanup = (now - _last_cleanup_time >= _CLEANUP_INTERVAL_SECONDS)
        if _run_cleanup:
            _last_cleanup_time = now  # update first — prevents double cleanup on concurrent calls
    if _run_cleanup:
        _cleanup_dead_connections()
    # ── End throttled cleanup ──────────────────────────────────────
    
    conn: sqlite3.Connection | None = getattr(_local, 'conn', None)

    # Issue 004 FIX (2026-04-18): drop any connection whose
    # ``atomic_ddl_transaction`` failed to restore a critical PRAGMA
    # (see the wrapper's ``_tainted`` slot). A tainted connection is
    # syntactically alive (SELECT 1 passes) but holds a broken
    # invariant (FK enforcement off) so the health check below would
    # not notice. Drop it here BEFORE the health check.
    if conn is not None and getattr(conn, '_tainted', False):
        logger.warning(
            'get_connection: replacing tainted connection '
            '(atomic_ddl_transaction could not restore a critical pragma)'
        )
        try:
            conn.close()
        except Exception as _close_exc:
            logger.debug(
                'get_connection: failed to close tainted connection: %s',
                _close_exc,
            )
        with _lock:
            _all_connections.discard(conn)
        _local.conn = None
        conn = None

    # F-03: if reopen() bumped the DB generation, drop any cached
    # thread-local connection so the caller gets a fresh one below.
    if conn is not None and getattr(_local, 'generation', 0) != _db_generation:
        try:
            conn.close()
        except Exception:
            pass
        with _lock:
            _all_connections.discard(conn)
        _local.conn = None
        conn = None

    # Check that the connection is still alive
    if conn is not None:
        try:
            conn.execute('SELECT 1')
            return conn
        except (sqlite3.ProgrammingError, sqlite3.OperationalError) as health_exc:
            # F-003: a transient ``OperationalError`` (database locked,
            # disk I/O hiccup, briefly malformed file) used to propagate
            # uncaught and pin the thread-local connection to a broken
            # handle for the rest of the thread's lifetime. Background
            # threads (scheduler, notifier) only recovered on full
            # restart. Treat OperationalError the same way we already
            # treat the ProgrammingError "closed" case — drop the broken
            # connection and rebuild it on the next path below.
            logger.warning(
                'Database connection is stale — creating a new one (%s: %s)',
                type(health_exc).__name__, health_exc,
            )
            # Drop the thread-local reference FIRST so a re-entrant call
            # (e.g. settings_db lookup during cleanup) cannot retrieve the
            # dead connection. If close()/discard() raise unexpectedly we
            # still leave thread-local in a clean state.
            _local.conn = None
            try:
                conn.close()
            except Exception as close_exc:
                logger.debug(
                    'get_connection: failed to close stale connection: %s',
                    close_exc,
                )
            with _lock:
                _all_connections.discard(conn)
            conn = None

    # Main thread gets a shorter timeout than workers to keep the UI
    # responsive, but it must still be long enough to outlast a typical
    # writer-held lock during a large import batch. The previous 5 s value
    # was too aggressive: a writer holding the lock for ~6–8 s caused the
    # main thread to mis-detect the connection as stale and recreate it,
    # corrupting transaction isolation. 15 s is the safer floor.
    # The values can be overridden via app_settings (DB_MAIN_THREAD_TIMEOUT
    # and DB_BACKGROUND_TIMEOUT) but they are clamped to a sane range so a
    # corrupt setting cannot stall the UI indefinitely or starve writers.
    is_main = threading.current_thread() is threading.main_thread()
    timeout = _resolve_connection_timeout(is_main)

    # F-03: ``_resolve_connection_timeout`` reaches into ``settings_db.get_int``
    # which itself calls ``get_connection()``. The recursive call's
    # ``_resolve_connection_timeout`` short-circuits via ``_local.resolving_timeout``,
    # but the recursive ``get_connection`` proceeds to actually create a real
    # connection (because ``_local.conn`` is None at that point) and stores it
    # in ``_local.conn``. Without the re-check below, the OUTER call would then
    # ignore that fresh connection and create a SECOND one on the same thread,
    # leaking the first into ``_all_connections`` until shutdown. Picking up
    # the recursive-path connection here costs one ``SELECT 1`` health probe
    # and avoids the duplicate. ``tainted`` and generation drift are already
    # handled at the top of this function and would have rejected a stale one.
    #
    # F-03 INVARIANT (audit follow-up 2026-04-19): any object stored in
    # ``_local.conn`` is FULLY initialised by construction. The recursive
    # creation path below this comment runs the entire init sequence
    # (sqlite3.connect → row_factory → all PRAGMAs → wrapper → owner-thread
    # tagging) BEFORE the assignment ``_local.conn = conn``. Because the
    # assignment is the LAST step inside any successful creation, observing
    # a non-None ``_local.conn`` from a re-entrant call guarantees the
    # connection is past every PRAGMA and ready for SQL. The ``SELECT 1``
    # probe below confirms it can answer queries (catches the rare case
    # where the recursive path produced a handle that died immediately).
    # If a future refactor moves the assignment earlier in the creation
    # sequence, this invariant breaks and the re-check below may hand back
    # a half-configured connection — re-validate carefully.
    _existing = getattr(_local, 'conn', None)
    if _existing is not None:
        try:
            _existing.execute('SELECT 1')
            return _existing
        except (sqlite3.ProgrammingError, sqlite3.OperationalError):
            # Recursive-path connection is broken (extremely rare in the
            # same tick). Fall through to creation; clean up the broken
            # handle so the new one replaces it cleanly.
            try:
                _existing.close()
            except Exception:
                pass
            with _lock:
                _all_connections.discard(_existing)
            _local.conn = None

    if _db_path is None:
        raise sqlite3.ProgrammingError(
            'database.initialize() must be called before get_connection()'
        )
    # DB-09 FIX (2026-04-17): check_same_thread=False.
    # Previously the default (True) meant close_all(), called from main
    # thread at shutdown, could not close connections owned by worker
    # threads (scheduler, anyio pool, QThread backup workers). Those
    # connections stayed open, SQLite could not TRUNCATE the WAL, and
    # the next launch had to replay a large WAL — which on BSOD/power
    # loss corrupted the DB, which the 2026-04-17 auto-recovery dialog
    # was built to mitigate. The ROOT CAUSE was WAL never being
    # truncated cleanly.
    #
    # Safety: the project already serialises every WRITE through
    # utils.write_lock (file-level lock-ordering contract). READS are
    # per-thread (each thread has its own thread-local ``_local.conn``)
    # so no cursor is shared across threads. check_same_thread=False
    # only relaxes the threading check in the sqlite3 Python binding
    # itself; it does not make SQLite any less safe — it simply lets
    # close_all() run from the coordinator thread, which is exactly
    # what shutdown needs.
    _raw = sqlite3.connect(_db_path, timeout=timeout, check_same_thread=False)
    _raw.row_factory = sqlite3.Row
    _raw.execute('PRAGMA journal_mode=WAL')
    _raw.execute('PRAGMA synchronous=NORMAL')
    _raw.execute('PRAGMA foreign_keys=ON')
    # M5: both knobs live in app_config.json under sensible defaults so
    # operators on slow SMB links can raise them without touching code.
    # Import here (lazy) so ``database`` stays usable in pure-unit tests
    # that never build a config file.
    try:
        from utils import app_config as _ac
        _wal_size_cap = int(_ac.get("db_wal_size_limit_bytes", 67_108_864))
        _wal_autocp_pages = int(_ac.get("db_wal_autocheckpoint_pages", 200))
    except Exception:
        _wal_size_cap = 67_108_864
        _wal_autocp_pages = 200
    _raw.execute(f'PRAGMA journal_size_limit={_wal_size_cap}')
    # Production-grade (2026-04-17): aggressive auto-checkpoint so the WAL
    # never grows large enough to cause a crash-recovery rollback on next
    # startup. Default SQLite threshold is 1000 pages (~4 MB); we lower it
    # to 200 pages (~800 KB) so an unexpected process kill loses at most a
    # few hundred pending writes instead of 4+ MB worth. Cheap on modern
    # SSDs (checkpoints run in ~1 ms); the trade-off is worth the safety.
    _raw.execute(f'PRAGMA wal_autocheckpoint={_wal_autocp_pages}')
    conn = _ConnectionWrapper(_raw)
    conn._owner_thread = threading.current_thread().ident
    # F-003 fix: store a reference to the thread object itself so
    # _cleanup_dead_connections can use is_alive() instead of relying
    # on thread ident uniqueness (idents can be reused by Python).
    conn._owner_thread_obj = threading.current_thread()
    _local.conn = conn
    _local.generation = _db_generation
    with _lock:
        _all_connections.add(conn)

    logger.debug('New database connection created for thread %s (timeout=%ds)', threading.current_thread().name, timeout)
    return conn


def close_all() -> None:
    """Closes all tracked SQLite connections.

    Executed automatically on application exit via atexit.
    Idempotent — safe to call multiple times (atexit + explicit _quit_app).
    Sets _is_shutting_down before closing to prevent new connections
    from being returned between close and actual program exit.

    Runs PRAGMA wal_checkpoint(TRUNCATE) before closing to shrink the
    WAL file to zero on exit, preventing a large WAL replay on next startup.
    """
    global _is_shutting_down
    if _is_shutting_down:
        return  # already called — avoid double checkpoint
    _is_shutting_down = True
    # Close all tracked connections FIRST so they release WAL read references.
    with _lock:
        for wrapper in list(_all_connections):
            try:
                wrapper.close()
            except sqlite3.ProgrammingError:
                pass  # cross-thread close — connection will be freed by GC
            except Exception as exc:
                logger.warning('close_all: failed to close a connection: %s', exc)
        _all_connections.clear()
    logger.debug('All database connections closed')
    # THEN checkpoint the WAL — no readers remain, TRUNCATE can fully succeed.
    # On failure (disk full, permissions, locked file, etc.) we escalate to
    # ERROR and publish a DB_HEALTH_DEGRADED event so the next session and
    # the tray icon can surface the problem instead of silently growing the
    # WAL until the next startup. close_all() never raises — partial cleanup
    # is preferable to crashing during shutdown.
    # F-08: when ``initialize()`` was never called this run (early
    # startup failure, atexit firing on a process that died before
    # _setup_database), ``_db_path`` is None — but a hot-killed previous
    # process may still have left a ``.db-wal`` we should checkpoint
    # for next-launch hygiene. Fall back to the canonical DB_PATH only
    # when its file exists, so a genuine first-run with no DB on disk
    # remains a clean no-op.
    _target_db = _db_path
    if _target_db is None:
        try:
            if DB_PATH.exists():
                _target_db = DB_PATH
        except Exception:
            _target_db = None
    if _target_db is not None:
        # Snapshot the WAL size BEFORE we try to checkpoint so we can
        # verify after the fact whether the TRUNCATE actually shrank
        # the file. The checkpoint call can "succeed" at the SQL layer
        # while silently leaving the WAL populated — on Windows this
        # happens when another process (antivirus scan, Explorer
        # preview, a forgotten ``.db-wal`` file handle in a dev REPL)
        # has a read lock. Without this verification the next launch
        # would inherit a multi-MB WAL, slowing startup and — in the
        # worst case that motivated this check — silently replaying a
        # stale WAL into a fresh DB restore path.
        _wal_path = Path(str(_target_db) + '-wal')
        _wal_size_before = 0
        try:
            if _wal_path.exists():
                _wal_size_before = _wal_path.stat().st_size
        except OSError:
            pass  # best-effort — we log what we can
        try:
            # F-05: explicit 30s timeout so the checkpoint can out-wait
            # a lingering writer during shutdown instead of raising
            # ``database is locked`` after the 5s default.
            _chk = sqlite3.connect(str(_target_db), timeout=30)
            # DB-13 FIX (2026-04-17): inspect the actual PRAGMA result
            # instead of comparing the post-checkpoint WAL size against
            # an arbitrary 1 MB threshold. SQLite returns a three-tuple
            # ``(busy, pages_log, pages_ckpt)`` where:
            #   * busy != 0   → another connection held a read lock and
            #                   the checkpoint could not truncate. This
            #                   IS the "next launch will replay" case.
            #   * pages_log   → number of frames still in the WAL after
            #                   the checkpoint. TRUNCATE on success = 0.
            #   * pages_ckpt  → frames moved from WAL to the main DB.
            # File size was a noisy proxy — a large valid write
            # transaction in-flight would inflate the WAL legitimately
            # and trigger a spurious CRITICAL on every shutdown. The
            # API-level check gives us the true signal.
            _ckpt_busy = 1
            _ckpt_pages_remaining = -1
            try:
                _row = _chk.execute(
                    'PRAGMA wal_checkpoint(TRUNCATE)'
                ).fetchone()
                if _row is not None:
                    _ckpt_busy = _row[0] if _row[0] is not None else 0
                    _ckpt_pages_remaining = _row[1] if _row[1] is not None else 0
            except Exception:
                # Keep the pessimistic defaults so the degraded branch
                # fires — a PRAGMA failure is at least as bad as busy.
                pass
            finally:
                _chk.close()
            _wal_size_after = 0
            try:
                if _wal_path.exists():
                    _wal_size_after = _wal_path.stat().st_size
            except OSError:
                pass
            # Degraded signal: busy != 0 means another connection held
            # a read lock and the WAL could not be truncated — exactly
            # the "next launch will replay" scenario the old heuristic
            # was trying to detect. We deliberately do NOT flag on
            # ``pages_remaining > 0`` alone because a success that
            # overlapped with a long-lived reader can legitimately
            # leave frames in place until that reader finishes. The
            # file-size check is kept ONLY as additional logging
            # context, not as the gate.
            if _ckpt_busy != 0:
                logger.critical(
                    'close_all: WAL checkpoint reported BUSY '
                    '(pages_remaining=%d, %d bytes on disk, was %d before) '
                    '— another process is holding a read lock on %s. '
                    'Next launch will replay this WAL.',
                    _ckpt_pages_remaining, _wal_size_after,
                    _wal_size_before, _wal_path,
                )
                try:
                    import sys as _sys
                    print(
                        f'close_all: WAL checkpoint incomplete '
                        f'({_wal_size_after} bytes remain in '
                        f'{_wal_path.name}) — next launch will replay.',
                        file=_sys.stderr,
                    )
                except Exception:
                    pass
                try:
                    from utils import event_bus
                    from utils.setting_keys import Events
                    event_bus.publish(
                        getattr(Events, 'DB_HEALTH_DEGRADED', 'db_health_degraded'),
                        {
                            'reason': 'wal_checkpoint_incomplete',
                            'wal_bytes_remaining': _wal_size_after,
                        },
                    )
                except Exception:
                    pass
            else:
                logger.debug(
                    'close_all: WAL checkpoint verified (%d→%d bytes)',
                    _wal_size_before, _wal_size_after,
                )
        except Exception as exc:
            logger.error('close_all: WAL checkpoint failed: %s', exc)
            # F-05: also print to stderr so ops see the failure even
            # after the Qt event loop and event_bus are gone.
            try:
                import sys as _sys
                print(
                    f'close_all: WAL checkpoint failed: {exc}',
                    file=_sys.stderr,
                )
            except Exception:
                pass
            try:
                from utils import event_bus
                from utils.setting_keys import Events
                event_bus.publish(getattr(Events, 'DB_HEALTH_DEGRADED', 'db_health_degraded'), {
                    'reason': 'wal_checkpoint_failed',
                    'error': str(exc),
                })
            except Exception:
                pass  # event bus may already be down during shutdown


def reopen() -> None:
    """Re-arm ``get_connection`` after a successful ``close_all`` rollback.

    F-012 fix: ``close_all`` sets ``_is_shutting_down = True`` and there
    used to be no way to clear that flag without restarting the process.
    The settings window's restore-failure-with-auto-recovery path runs
    ``close_all`` as part of its critical section, then on rollback the
    DB file is restored to its pre-close state — but every subsequent
    ``get_connection`` raises ``Database is shutting down`` and the user
    is told their data was recovered while the running app is actually
    dead in place.

    This function is the explicit "we aborted close_all, the file is
    in its expected state, please resume serving connections" signal.
    Safe to call only after every tracked connection has been closed
    (which ``close_all`` already guarantees) and the DB file is in a
    state ``get_connection`` can open. The thread-local cache is
    cleared so any thread that held a now-closed handle gets a fresh
    one on its next call.
    """
    global _is_shutting_down, _db_generation
    _is_shutting_down = False
    _db_generation += 1  # all threads will see stale on next get_connection
    try:
        _local.conn = None
    except Exception:
        pass


atexit.register(close_all)


# ════════════════════════════════════════════════════════════════════════
#  Auto-recovery (production hardening, 2026-04-17)
# ════════════════════════════════════════════════════════════════════════
#
# The problem this addresses:
#     SQLite uses WAL (Write-Ahead Logging). If the exe is force-killed
#     (BSOD, power loss, Stop-Process -Force, Task Manager "End task")
#     mid-checkpoint, the WAL can become inconsistent with the main DB.
#     SQLite's recovery protocol errs on the side of caution: it
#     discards the suspect WAL and presents the caller with whatever
#     state the main DB had at its last clean checkpoint. In extreme
#     cases that's a page-0 empty file — a "new database" appears with
#     zero cases, and the user sees a blank app they spent months
#     populating.
#
# What we do:
#     Before ``initialize()`` creates tables, we ask two questions:
#       1. Does the target DB path exist AND have zero live cases?
#       2. Is there a recent backup on disk with non-zero cases?
#     If both are true, we return structured recovery info to the
#     caller. main.py can then show a user-visible "Restore?" dialog
#     and, on yes, copy the backup over the empty DB BEFORE
#     ``initialize()`` touches it.
#
# Why this runs BEFORE initialize():
#     ``initialize()`` would happily create tables in a zero-page file
#     and stamp it at the current schema version — after which the
#     "empty DB" is indistinguishable from a legitimate fresh install
#     and the recovery signal is gone.

def _count_backup_cases(backup_path: Path) -> int:
    """Open ``backup_path`` read-only and return its live-case count.

    Returns 0 on any error (unreadable / no cases table / corrupt).
    Read-only mode prevents SQLite from creating a hot-journal beside
    the backup file while we inspect it.
    """
    # MAIN-15 FIX (2026-04-17): percent-encode path components so a
    # Windows username containing '%'/'#'/'?' does not cause SQLite's
    # URI parser to mis-interpret the path (which would silently
    # return 0 cases and wrongly trigger a "your DB is empty" recovery
    # prompt, potentially letting the user overwrite a healthy DB with
    # an older backup).
    from urllib.parse import quote as _url_quote
    _uri = 'file:' + _url_quote(str(backup_path), safe='/\\:')
    try:
        conn = sqlite3.connect(_uri + '?mode=ro', uri=True)
        try:
            row = conn.execute(
                'SELECT COUNT(*) FROM cases WHERE deleted_at IS NULL'
            ).fetchone()
            return int(row[0]) if row else 0
        finally:
            conn.close()
    except Exception:
        return 0


def check_recovery_needed(
    db_path: Path | None = None,
    backups_dir: Path | None = None,
    max_backups_to_scan: int = 30,
) -> dict | None:
    """Detect a potentially-corrupted / wiped DB and propose a restore.

    Must be called BEFORE :func:`initialize` and BEFORE
    :func:`get_connection` — those would trigger ``_create_all_tables``
    on an apparently empty file and permanently erase the recovery
    signal.

    Returns:
        Dict with ``needs_recovery``, ``reason``, ``latest_backup``,
        ``latest_backup_cases``, ``latest_backup_age_hours``, and
        ``current_db_size`` — or ``None`` when everything looks fine
        (genuine first-run, healthy DB with data, or no backups
        available to restore from).
    """
    import time as _time
    from utils.helpers import DB_PATH as _DEFAULT_DB_PATH, BACKUPS_DIR as _DEFAULT_BACKUPS_DIR

    target_db = Path(db_path) if db_path is not None else _DEFAULT_DB_PATH
    target_backups = Path(backups_dir) if backups_dir is not None else _DEFAULT_BACKUPS_DIR

    # Does the DB have live cases? If yes, nothing to recover.
    current_size = target_db.stat().st_size if target_db.exists() else 0
    current_cases = 0
    if target_db.exists():
        # MAIN-15 FIX: same URI-escape treatment as _count_backup_cases.
        from urllib.parse import quote as _url_quote_main
        _uri_main = 'file:' + _url_quote_main(str(target_db), safe='/\\:')
        try:
            conn = sqlite3.connect(_uri_main + '?mode=ro', uri=True)
            try:
                row = conn.execute(
                    'SELECT COUNT(*) FROM cases WHERE deleted_at IS NULL'
                ).fetchone()
                current_cases = int(row[0]) if row else 0
            except sqlite3.OperationalError:
                current_cases = 0  # cases table doesn't exist yet
            finally:
                conn.close()
        except Exception:
            current_cases = 0  # unreadable → treat as empty

    if current_cases > 0:
        return None  # DB has data, recovery not needed.

    # DB is empty / missing. Is there a backup with cases?
    if not target_backups.exists():
        return None  # No backups folder, genuine first run.

    try:
        backups = sorted(
            target_backups.glob('*.db'),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
    except Exception:
        return None
    if not backups:
        return None  # No backups on disk, genuine first run.

    latest_valid: Path | None = None
    latest_cases = 0
    for candidate in backups[:max_backups_to_scan]:
        cases = _count_backup_cases(candidate)
        if cases > 0:
            latest_valid = candidate
            latest_cases = cases
            break

    if latest_valid is None:
        return None  # All backups empty too — genuine first run of project.

    age_hours = (_time.time() - latest_valid.stat().st_mtime) / 3600.0
    if not target_db.exists():
        reason_shape = 'DB file is missing'
    elif current_size <= 4096:  # smallest valid SQLite file = 1 page = 4096 B
        reason_shape = f'DB file is a page-zero empty shell ({current_size} bytes)'
    else:
        reason_shape = f'DB file exists ({current_size} bytes) but has 0 live cases'

    return {
        'needs_recovery': True,
        'reason': (
            f'{reason_shape}, but backup "{latest_valid.name}" contains '
            f'{latest_cases} cases from {age_hours:.1f} hours ago. '
            f'This usually indicates the app was force-killed (power loss, '
            f'BSOD, or Task Manager "End task") and SQLite rolled back to '
            f'a blank page during crash recovery.'
        ),
        'latest_backup': latest_valid,
        'latest_backup_cases': latest_cases,
        'latest_backup_age_hours': age_hours,
        'current_db_size': current_size,
    }


def _validate_sqlite_db_readable(db_path: Path) -> None:
    """Open ``db_path`` read-only and run ``PRAGMA integrity_check`` +
    verify the ``cases`` table exists.

    Raises ``RuntimeError`` on any failure: unreadable file, corrupt
    database, missing expected schema. Used by :func:`restore_from_backup`
    as a gate both BEFORE starting the swap (reject corrupt backups
    early) and AFTER the swap completes (catch a copy that silently
    produced an unusable DB due to a filesystem / filter-driver bug).

    Read-only URI (``mode=ro``) so an unrelated writer cannot affect
    the check, and so a corrupt DB cannot be "fixed" by SQLite's own
    auto-recovery during our validation. 5 s timeout is defensive —
    the caller guarantees no concurrent writers during restore, so
    the only reason this could block is disk / filter-driver latency.
    """
    import sqlite3 as _sqlite3
    uri = f'file:{db_path}?mode=ro'
    conn = _sqlite3.connect(uri, uri=True, timeout=5)
    try:
        row = conn.execute('PRAGMA integrity_check').fetchone()
        if not row or row[0] != 'ok':
            raise RuntimeError(
                f'integrity_check failed for {db_path}: {row!r}'
            )
        row = conn.execute(
            "SELECT name FROM sqlite_master "
            "WHERE type='table' AND name='cases'"
        ).fetchone()
        if not row:
            raise RuntimeError(
                f'{db_path} opened but has no "cases" table — '
                f'not a TrademarkMonitor database'
            )
    finally:
        conn.close()


def restore_from_backup(backup_path: Path, db_path: Path | None = None) -> None:
    """Atomically replace ``db_path`` with ``backup_path``, clearing
    stale WAL/SHM.

    Must be called BEFORE :func:`initialize` — we assume no connections
    are open against ``db_path`` when this runs. The stale
    ``app.db-wal`` / ``app.db-shm`` files from the corrupted session
    are removed so SQLite does NOT try to replay them against the
    freshly-restored DB (which would undo the restore).

    ─── F-005 FIX (2026-04-22) — atomic, all-or-nothing ───────────────
    Pre-fix the function had two independent silent-corruption paths:

      * Branch A (stale WAL attached): ``app.db-wal.rename`` failing
        was caught + logged + ignored. ``shutil.copy2`` then produced
        a fresh ``app.db`` but the OLD session's WAL still sat beside
        it. SQLite's next open replayed that WAL against the restored
        DB → partial undo of the restore. User saw some data missing
        from the "recovered" state, with no indication why.

      * Branch B (original stranded): ``app.db`` rename succeeded but
        ``shutil.copy2`` failed (disk full, AV block, source vanished).
        The caller (``main.py``) was told restore failed and "the app
        will continue startup with the current database" — but the
        current database was no longer at the canonical path. The
        fallback ``_setup_database`` then created a BLANK DB over the
        missing original, permanently losing user data.

    Post-fix sequence is a strict commit / rollback state machine:

        1. Validate source backup via PRAGMA integrity_check. Reject
           early if the backup itself is corrupt — no restore started.
        2. Copy backup → a unique ``.restore_<hex>.tmp`` file in the
           SAME directory as ``target_db``. Same-volume → subsequent
           ``Path.replace`` is atomic.
        3. Validate the tmp copy with integrity_check. Reject if the
           copy introduced corruption (disk error mid-copy) — tmp
           cleaned up, nothing mutated at the canonical path.
        4. Commit phase (tracked for rollback):
             a. Rename original ``app.db`` → ``.broken_<ts>``.
             b. ``tmp.replace(app.db)`` — THE atomic commit point.
             c. Quarantine any surviving ``-wal`` / ``-shm`` sidecars.
                Failure here is fatal — SQLite would replay the stale
                WAL and partially undo the restore.
             d. Post-restore integrity_check on the live
                ``app.db``. Catches a swap that produced an unusable
                DB (NTFS driver bug, AV interception).
        5. On ANY failure after step 4a, rollback in reverse order:
             - Un-quarantine sidecars that were renamed.
             - ``os.replace(.broken_<ts>, app.db)`` — puts the
               original back at the canonical path.
             - Clean the tmp file.
           If rollback itself fails, log CRITICAL — the state is
           partially corrupt and manual recovery is needed.

    Raises:
        FileNotFoundError: if ``backup_path`` does not exist.
        RuntimeError: on any failure in the integrity_check gates or
            the commit phase. The exception message names the failed
            step; ``__cause__`` preserves the underlying OS / SQLite
            error. The caller can trust: either this returned normally
            (``app.db`` holds the backup's content, validated) OR this
            raised (``app.db`` holds the original content, rolled
            back), with NO "partial restore" state in between.
    """
    import time as _time
    from utils.helpers import DB_PATH as _DEFAULT_DB_PATH

    target_db = Path(db_path) if db_path is not None else _DEFAULT_DB_PATH
    source = Path(backup_path)
    if not source.exists():
        # Input-validation abort — not a state mutation, no guard needed.
        raise FileNotFoundError(f'Backup not found: {source}')

    # ─── Runtime guard: block external get_connection for the body ───
    # Invariant #3 from the banner above. Setting the flag here, AFTER
    # the cheap input-validation abort, means a missing-backup error
    # doesn't disturb concurrent app state. Cleared unconditionally in
    # the finally at the end of the function — any exit path (success,
    # raise, SystemExit) leaves the flag False so a retry works.
    global _restore_in_progress
    if _restore_in_progress:
        # Defensive: two concurrent restores would fight over tmp files
        # and sidecar quarantines. Callers never do this in practice
        # (restore is main-thread, pre-QApplication), but refuse
        # explicitly so a future bug cannot hide as a race.
        raise RuntimeError(
            'restore_from_backup: another restore is already in progress '
            'on this process. Two concurrent restores would corrupt state.'
        )
    _restore_in_progress = True
    try:
        _do_restore_from_backup(source, target_db, _time.strftime('.broken_%Y%m%d_%H%M%S'))
    finally:
        _restore_in_progress = False


_ISOLATED_DATA_DIR_SUFFIX: str = '.__restore_in_progress__'


def _do_restore_from_backup(
    source: Path, target_db: Path, quarantine_suffix: str,
) -> None:
    """Body of :func:`restore_from_backup`. Extracted so the public
    entry-point owns ONLY the ``_restore_in_progress`` guard / finally
    — the transactional state machine lives here undisturbed.

    ─── RUNTIME-ENFORCED (not documentation-enforced) ────────────────
    The first thing this function does is assert that
    ``_restore_in_progress`` is True. The public wrapper sets it; any
    caller that reaches this function via a different path (monkey
    patching, test helper, future refactor that "just calls the
    private helper directly") bypasses the connection guard in
    ``get_connection``. The runtime check below turns the docstring
    warning into an unconditional precondition — a violation raises
    immediately instead of silently running without isolation.
    """
    # Enforce the contract: this function must ONLY be reached via
    # the public ``restore_from_backup`` wrapper, which is responsible
    # for latching the ``_restore_in_progress`` flag that gates
    # ``get_connection``. A direct call here would run the state
    # machine + directory isolation WITHOUT the connection guard,
    # re-opening the F-005 review-follow-up hole.
    if not _restore_in_progress:
        raise RuntimeError(
            '_do_restore_from_backup called directly. This is a PRIVATE '
            'helper — the public entry point is restore_from_backup(), '
            'which sets _restore_in_progress to gate get_connection(). '
            'Calling the private helper bypasses the runtime guard and '
            're-introduces the F-005 concurrency hole.'
        )

    import shutil as _shutil
    import secrets as _secrets

    target_db.parent.mkdir(parents=True, exist_ok=True)

    # ─── Step 1: validate SOURCE is a usable SQLite DB ────────────
    # Cheapest check first — reject a corrupt backup BEFORE touching
    # anything at the canonical path.
    try:
        _validate_sqlite_db_readable(source)
    except Exception as exc:
        raise RuntimeError(
            f'restore_from_backup: source backup {source} is not a valid '
            f'TrademarkMonitor database: {exc}'
        ) from exc

    # ─── Step 2: copy SOURCE → a unique tmp in the same directory ─────
    # Same directory = same volume on every supported deployment,
    # which guarantees the subsequent ``Path.replace`` is atomic.
    # Unique suffix so two concurrent restores (unsupported but
    # defensive) cannot collide on tmp.
    tmp_path: Path | None = target_db.with_suffix(
        target_db.suffix + f'.restore_{_secrets.token_hex(4)}.tmp'
    )
    try:
        _shutil.copy2(source, tmp_path)
    except Exception as exc:
        try:
            if tmp_path is not None:
                tmp_path.unlink(missing_ok=True)
        except Exception:
            pass
        raise RuntimeError(
            f'restore_from_backup: could not copy backup to temp '
            f'({tmp_path}): {exc}'
        ) from exc

    # ─── Step 3: validate the TMP copy ────────────────────────────────
    # Catches disk errors that silently produced a truncated or
    # bit-flipped copy — happens with flaky USB / SMB / network shares.
    try:
        _validate_sqlite_db_readable(tmp_path)
    except Exception as exc:
        try:
            tmp_path.unlink(missing_ok=True)
        except Exception:
            pass
        raise RuntimeError(
            f'restore_from_backup: temp copy failed integrity check '
            f'({tmp_path}): {exc}'
        ) from exc

    # ═══════════════════════════════════════════════════════════════════
    # F-005 CRITICAL INVARIANT (2026-04-22 review follow-up v2)
    # ═══════════════════════════════════════════════════════════════════
    # This function implements a filesystem-level TRANSACTION. FOUR
    # guarantees the caller relies on — any refactor that breaks any
    # of them reintroduces the F-005 bug class:
    #
    #   1. EXIT STATE = ENTRY STATE (on failure).
    #      If this function raises, the canonical ``target_db`` path
    #      holds exactly what it held on entry (same bytes, or still
    #      missing if the entry state had no file there), paired with
    #      its ORIGINAL sidecars. No partial restore, no orphan WAL
    #      attached to a new DB, no tmp debris.
    #
    #   2. EXIT STATE = VALIDATED BACKUP (on success).
    #      If this function returns normally, ``target_db`` holds the
    #      backup's content + passes ``_validate_sqlite_db_readable``.
    #      No stale sidecars exist at the canonical path.
    #
    #   3. NO EXTERNAL CONNECTIONS OPEN ON target_db DURING EXECUTION.
    #      The caller MUST NOT open a SQLite connection on target_db
    #      (directly or via ``database.get_connection``) between entry
    #      and return/raise. Runtime enforcement: ``_restore_in_progress``
    #      is set at entry and cleared in ``finally``; ``get_connection``
    #      raises ``ProgrammingError`` while the flag is set. This
    #      converts "no concurrent opens" from a documented assumption
    #      into an enforced rule — a future startup refactor that opens
    #      the DB too early hits the guard immediately.
    #
    #      Exception: internal ``_validate_sqlite_db_readable`` uses
    #      ``sqlite3.connect`` directly (NOT ``get_connection``) so it
    #      bypasses the guard by design. That is the ONLY permitted
    #      internal connection during restore; it is synchronous and
    #      bounded, opening and closing fully within its step.
    #
    #   4. CANONICAL PATH IS UNREACHABLE AT THE OS LEVEL during commit
    #      (BEST-EFFORT — see fallback note below).
    #      The commit phase runs inside a RENAMED data directory
    #      (``DATA_DIR.__restore_in_progress__``) WHEN THE RENAME
    #      SUCCEEDS. Any caller — in-process OR external — that
    #      attempts ``sqlite3.connect`` (or any ``open``) on the
    #      canonical ``DATA_DIR/app.db`` path during commit gets
    #      ``FileNotFoundError`` / ``ERROR_PATH_NOT_FOUND`` because the
    #      parent directory is missing.
    #
    #      This closes the last gap that invariant #3 could not: the
    #      Python-API flag only guards ``database.get_connection``;
    #      ``sqlite3.connect`` directly (future refactor, migration
    #      script, debugger), AV real-time scanner, Windows Search
    #      indexer, and external processes ALL bypass any in-process
    #      flag. A missing parent directory bypasses NOTHING — the
    #      OS refuses the ``CreateFileW`` / ``open`` outright.
    #
    #      ─── FALLBACK: best-effort, not mandatory ───────────────────
    #      On Windows, ``MoveFileW`` on a directory fails with
    #      ``ERROR_SHARING_VIOLATION`` if ANY file inside has an open
    #      handle — commonly an antivirus real-time scan of a backup
    #      or case-file at that exact moment. Making the rename a
    #      HARD precondition would turn AV activity into a frequent
    #      "restore failed, try again" — trading a theoretical
    #      attack (external ``sqlite3 app.db`` CLI during startup
    #      recovery) for a real availability cost.
    #
    #      Therefore: if the rename FAILS, we log WARNING and
    #      continue with invariants #1, #2, #3 only. Those three
    #      layers (sidecars-first + commit/rollback + runtime guard)
    #      close the ORIGINAL F-005 bug class completely. Invariant
    #      #4 is an additional hardening against external processes,
    #      applied when the OS cooperates. An operator who sees the
    #      WARNING log can close offending tools before a future
    #      restore if they want the full 4-layer guarantee.
    #
    #      Cost: one directory rename on entry + one on exit, ONLY
    #      when the rename succeeds. Same-volume, atomic on NTFS
    #      (MoveFileExW) and POSIX (rename(2)). Microseconds. No
    #      content moved.
    #
    # ─── ORDERING ─ DO NOT CHANGE ──────────────────────────────────────
    # The commit phase MUST run in this exact order:
    #
    #   4a. Quarantine stale sidecars FIRST (not after the swap).
    #   4b. Quarantine the original ``app.db``.
    #   4c. ``tmp.replace(target_db)`` — THE atomic commit point.
    #   4d. Post-restore integrity_check on the live ``target_db``.
    #
    # Why sidecars FIRST (the load-bearing ordering decision):
    #   If the swap ran before the sidecar quarantine, there would be a
    #   window — however brief — where the NEW app.db coexists with the
    #   OLD ``-wal`` / ``-shm``. Any observer that opens the DB during
    #   that window (AV real-time scanner, Windows Search indexer, a
    #   filter driver, or a future refactor that adds a pre-init DB
    #   probe) triggers SQLite's WAL replay of the stale ``-wal``
    #   AGAINST the restored DB — partially undoing the restore before
    #   the user ever sees it. Quarantining sidecars first ELIMINATES
    #   the window: when the new app.db appears via ``replace``, there
    #   are no stale sidecars to replay.
    #
    # ─── DO NOT ────────────────────────────────────────────────────────
    #   ✗ Reorder to put the swap before the sidecar quarantine.
    #       Reintroduces the "stale WAL replayed against new DB" window
    #       (see above). The microsecond-scale risk compounds across
    #       every AV scanner / indexer / filter driver in the wild.
    #
    #   ✗ Drop the post-restore validation (step 4d).
    #       A ``replace`` that succeeds at the filesystem level can
    #       still produce a corrupt file on pathological drivers
    #       (NTFS bug, filter driver, disk error that slipped past
    #       step 3). Without step 4d, the user sees "Recovery
    #       Complete" on a broken DB and the NEXT startup fails with
    #       a cryptic SQLite error.
    #
    #   ✗ Log-and-continue on sidecar rename failure (old Branch A).
    #       The original F-005 bug — a stale WAL attached to a
    #       restored DB silently undoing the restore. Fail loud and
    #       roll back, don't degrade silently.
    #
    #   ✗ Copy directly to ``target_db`` (old Branch B).
    #       If the copy fails mid-write, the canonical path is
    #       truncated / missing / corrupt. Always copy to tmp first,
    #       validate, then atomic-replace.
    #
    # ─── TESTS THAT PIN THIS CONTRACT ──────────────────────────────────
    # tests/test_auto_recovery.py :: TestRestoreFromBackupAtomicCommit
    #   * test_F005_scenario_A_sidecar_failure_aborts_before_swap
    #   * test_F005_scenario_B_copy_failure_rolls_back_original
    #   * test_F005_corrupt_backup_is_rejected_before_any_rename
    #   * test_F005_post_restore_validation_catches_corrupt_copy
    #   * test_F005_state_preserved_on_every_failure_injection_point
    # Breaking the ordering OR the rollback invariant makes at least one
    # of these fail.
    # ═══════════════════════════════════════════════════════════════════
    # ─── ISOLATE (best-effort): rename data dir so the canonical path
    # is unreachable at the OS level for the commit's duration ────────
    #
    # Invariant #4 above is BEST-EFFORT. The rationale for the fallback
    # below — NOT a retreat to sloppy engineering:
    #
    # On Windows, ``MoveFileW`` on a directory fails with
    # ``ERROR_SHARING_VIOLATION`` if ANY file inside has an open handle
    # with insufficient sharing. In a real desktop environment (the
    # only environment this app runs in), an antivirus real-time
    # scanner holds brief read handles on files it's actively scanning
    # — which is continuously. Making the rename a hard precondition
    # would convert an exotic theoretical attack vector
    # (external ``sqlite3 app.db`` CLI during startup recovery — a
    # user action that essentially nobody does) into a FREQUENT
    # user-visible "restore failed, try again" under AV activity.
    #
    # The fallback: log WARNING and continue with the 3 already-tested
    # layers — sidecars-first ordering, F-09 promotion check, and the
    # ``_restore_in_progress`` runtime guard for in-process callers.
    # Those alone close the ORIGINAL F-005 bug class completely. The
    # fourth layer (directory isolation) adds defense against external
    # processes when available; when unavailable, we have clear logging
    # and degraded protection, NOT a silent downgrade.
    data_dir = target_db.parent
    isolated_dir = data_dir.parent / (data_dir.name + _ISOLATED_DATA_DIR_SUFFIX)
    if isolated_dir.exists():
        # A stale isolated directory from a crashed previous restore.
        # Refusing is safer than merging: operator intervention makes
        # the recovery path explicit + preserves any forensic state.
        # NOT affected by the best-effort fallback — a stale dir is an
        # explicit signal of a prior crash, not an AV-hold condition.
        try:
            tmp_path.unlink(missing_ok=True)
        except Exception:
            pass
        raise RuntimeError(
            f'restore_from_backup: stale isolation directory {isolated_dir} '
            f'exists from a prior crashed restore. Rename it back to '
            f'{data_dir.name} (or move it aside for forensics) and retry.'
        )

    isolation_applied: bool = False
    try:
        data_dir.rename(isolated_dir)
        isolation_applied = True
        logger.debug(
            'restore_from_backup: OS-level isolation engaged (%s → %s)',
            data_dir, isolated_dir,
        )
    except Exception as rename_exc:
        # Rename blocked — typically AV scanner / Windows Search holds
        # a handle on a file inside ``data/``. Fall back to 3-layer
        # protection (sidecars-first + runtime guard + validation).
        # Operators monitoring logs see the WARNING and can close
        # offending tools before a future restore.
        logger.warning(
            'restore_from_backup: OS-level directory isolation NOT '
            'available (%s). Continuing with 3-layer protection '
            '(sidecars-first + runtime guard + validation). External '
            'processes that bypass database.get_connection MAY race '
            'this restore. Common cause: antivirus real-time scan on '
            'a file inside %s. To enable isolation on next restore, '
            'close any file viewer / indexer before clicking Restore.',
            rename_exc, data_dir,
        )
        # isolation_applied stays False; commit phase operates on the
        # ORIGINAL data_dir paths (same as pre-isolation code).

    # ``effective_dir`` is the directory the commit phase operates
    # inside — either the isolated name (strong mode) or the original
    # canonical name (fallback mode). Downstream code doesn't branch:
    # it just uses these remapped variables.
    effective_dir = isolated_dir if isolation_applied else data_dir
    isolated_target = effective_dir / target_db.name
    isolated_tmp: Path | None = effective_dir / tmp_path.name
    original_quarantined: Path | None = None
    # Each entry: (quarantined_path, original_path). Reverse-apply on
    # rollback so the live tree ends up exactly as it was pre-restore.
    sidecars_quarantined: list[tuple[Path, Path]] = []

    try:
        try:
            # 4a: quarantine stale sidecars FIRST. See the ordering note
            # above — this eliminates the stale-WAL-beside-new-DB window.
            for ext in ('-wal', '-shm'):
                sidecar = Path(str(isolated_target) + ext)
                if sidecar.exists():
                    q_sidecar = Path(str(sidecar) + quarantine_suffix)
                    sidecar.rename(q_sidecar)
                    sidecars_quarantined.append((q_sidecar, sidecar))

            # 4b: quarantine the original app.db if it exists. After this
            # the canonical path has no file — but the canonical path is
            # already invisible (directory isolated), so observers see
            # nothing either way.
            if isolated_target.exists():
                q_original = Path(str(isolated_target) + quarantine_suffix)
                isolated_target.rename(q_original)
                original_quarantined = q_original

            # 4c: atomic swap — tmp becomes the new app.db inside the
            # isolated directory. Once the directory is renamed back,
            # this file appears at ``DATA_DIR/app.db`` atomically.
            isolated_tmp.replace(isolated_target)
            isolated_tmp = None  # consumed by replace — no cleanup needed

            # 4d: post-restore validation on the isolated target.
            _validate_sqlite_db_readable(isolated_target)

        except Exception as commit_exc:
            logger.error(
                'restore_from_backup: commit phase failed (%s) — '
                'rolling back to pre-restore state.',
                commit_exc,
            )

            # Rollback in REVERSE order of what we did in the commit
            # phase: (c) undo replace, (b) un-quarantine original,
            # (a) un-quarantine sidecars. All operations stay INSIDE
            # the isolated directory — the outer finally renames it
            # back to the canonical name after the rollback settles.
            if original_quarantined is not None:
                try:
                    original_quarantined.replace(isolated_target)
                except Exception as undo_exc:
                    logger.critical(
                        'restore rollback: could NOT restore original DB '
                        '%s → %s: %s.',
                        original_quarantined, isolated_target, undo_exc,
                    )

            for q_sidecar, original_sidecar in reversed(sidecars_quarantined):
                try:
                    q_sidecar.rename(original_sidecar)
                except Exception as undo_exc:
                    logger.error(
                        'restore rollback: could NOT un-quarantine sidecar '
                        '%s → %s: %s.',
                        q_sidecar, original_sidecar, undo_exc,
                    )

            # Clean the tmp inside isolated dir if it still exists.
            if isolated_tmp is not None:
                try:
                    isolated_tmp.unlink(missing_ok=True)
                except Exception:
                    pass

            raise RuntimeError(
                f'restore_from_backup: commit phase failed ({commit_exc}). '
                f'Rolled back — original database state preserved.'
            ) from commit_exc
    finally:
        # Rename the directory back ONLY if isolation was actually
        # applied. Under the fallback path ``isolation_applied`` is
        # False and ``effective_dir == data_dir`` — no rename to undo.
        if isolation_applied:
            # ALWAYS rename back on the isolation path — success OR
            # failure. If this rename-back fails, the application is
            # stranded without a data directory at the expected path
            # — a catastrophic state that needs operator intervention.
            try:
                isolated_dir.rename(data_dir)
            except Exception as back_exc:
                logger.critical(
                    'restore_from_backup: could NOT rename isolation '
                    'directory back (%s → %s): %s. Application data '
                    'is stranded at the isolated path; the next '
                    'startup will fail to find it. Manual recovery: '
                    'rename %s → %s and relaunch.',
                    isolated_dir, data_dir, back_exc,
                    isolated_dir, data_dir,
                )
                # Re-raise this as the primary exception if the
                # commit phase itself succeeded — otherwise the
                # caller would think the restore was successful
                # while the filesystem is broken. If the commit
                # phase already raised, that exception wins (the
                # standard finally-suppresses-return rule).
                raise RuntimeError(
                    f'restore_from_backup: commit succeeded but '
                    f'isolation rename-back failed ({back_exc}). '
                    f'Manual recovery required.'
                ) from back_exc

    logger.info(
        'restore_from_backup: DB restored from %s → %s (%.1f MB) — '
        'atomic commit + isolation + post-validation passed',
        source, target_db, target_db.stat().st_size / 1024 / 1024,
    )


def initialize(db_path: Path | None = None) -> None:
    """Creates tables and indexes if they do not exist and runs migrations.

    Uses PRAGMA user_version to track schema version:
        - user_version = 0 → first run → create all tables.
        - user_version = CURRENT_SCHEMA_VERSION → nothing to create.
        - user_version < CURRENT_SCHEMA_VERSION → incremental migration.

    Must be called once from main.py at startup.

    Args:
        db_path: Optional path to the SQLite database file.
                 Defaults to DB_PATH from utils/helpers.py.
                 Pass ':memory:' or a temp Path in tests for isolation.
    """
    global _db_path, _is_shutting_down
    _is_shutting_down = False  # reset in case close_all() was called previously (e.g. in tests)
    _db_path = db_path if db_path is not None else DB_PATH
    # Split-brain guard (2026-04-18): the prior dev-mode forked to the
    # project folder and caused surgery-on-one-DB-while-app-reads-another
    # chaos. helpers.get_base_dir() now always returns LOCALAPPDATA, but
    # this guard catches any code path that tries to bypass it with an
    # ad-hoc project-local path. Tests use :memory: or pytest's tmp_path,
    # both of which are allowed — only the specific "project_root/data"
    # anti-pattern is refused.
    try:
        _resolved = Path(str(_db_path)).resolve()
        if (
            str(_db_path) != ':memory:'
            and _resolved.name == 'app.db'
            and _resolved.parent.name == 'data'
            and _resolved.parent.parent.name == 'Trademark'
        ):
            raise RuntimeError(
                f'Refusing to initialize DB at legacy project-folder path: '
                f'{_resolved}. Use LOCALAPPDATA via helpers.DB_PATH, or '
                f'an explicit :memory: / tmp path in tests.'
            )
    except RuntimeError:
        raise
    except Exception:
        pass  # resolve() failures are non-fatal — don't block startup
    _assert_migration_blocks_ascending()  # R6-11: warn if blocks out of order
    conn = get_connection()

    # ── Integrity check on startup ────────────────────────────────────
    # PRAGMA quick_check is faster than integrity_check (skips index
    # consistency) and sufficient for detecting page-level corruption
    # caused by power loss or disk errors. Runs once at startup.
    # :memory: databases are always clean — skip the check for tests.
    if str(_db_path) != ':memory:':
        try:
            integrity_result = conn.execute('PRAGMA quick_check').fetchone()
            # F-08: ``quick_check`` may legally return None on extremely
            # degraded files — a bare ``integrity_result[0]`` would raise
            # TypeError and the broad except below would silently
            # continue startup against a corrupted DB.
            if integrity_result is None or integrity_result[0] != 'ok':
                _issue = (
                    integrity_result[0] if integrity_result else 'no result'
                )
                logger.critical(
                    'initialize: database integrity check FAILED: %s',
                    _issue,
                )
                raise RuntimeError(
                    f'Database integrity check failed: {_issue}.\n'
                    f'The database file may be corrupted.\n'
                    f'Please restore from a backup in: {_db_path.parent / "backups"}'
                )
            logger.info('initialize: database integrity check passed')
        except RuntimeError:
            raise  # re-raise our own RuntimeError
        except Exception as exc:
            # quick_check itself failed — log but continue (non-fatal)
            logger.warning('initialize: integrity check could not run: %s', exc)

    version: int = conn.execute('PRAGMA user_version').fetchone()[0]

    # Guard: DB from a future version — stop early to prevent silent downgrade
    if version > CURRENT_SCHEMA_VERSION:
        raise RuntimeError(
            f'Database schema version {version} is newer than this application '
            f'supports (max: {CURRENT_SCHEMA_VERSION}). '
            f'Please update the application.'
        )

    # Auto-backup before any migration — gives a restore point if a future
    # migration fails or leaves the schema in an unexpected state.
    if 0 < version < CURRENT_SCHEMA_VERSION:
        _backup_path = _db_path.parent / f'{_db_path.stem}_pre_migration_v{version}{_db_path.suffix}'
        try:
            _bak_raw = sqlite3.connect(str(_backup_path))
            try:
                conn.backup(_bak_raw)
            finally:
                _bak_raw.close()
            logger.info(
                'initialize: pre-migration backup created at %s (upgrading v%d → v%d)',
                _backup_path, version, CURRENT_SCHEMA_VERSION,
            )
        except Exception as exc:
            raise RuntimeError(
                f'Cannot migrate database without a backup (v{version} → v{CURRENT_SCHEMA_VERSION}). '
                f'Backup failed: {exc}'
            ) from exc

    if version < 1:
        logger.info('First run — creating database schema (version 1)')
        _create_all_tables(conn)

    if version < 2:
        conn.execute("UPDATE status_types SET name = 'Ongoing' WHERE LOWER(name) = 'ongoing'")
        logger.info("Migrated status name 'ongoing' → 'Ongoing' (version 2)")

    # ═══ Future migrations ═══
    # ─────────────────────────────────────────────────────────────────
    # MIGRATION CHECKLIST — Adding a new field to the cases table:
    # Follow this checklist in order to avoid silent data loss.
    #
    # Step 1 — database.py (this file):
    #   a) Add migration block: if version < N: ALTER TABLE cases ADD COLUMN ...
    #   b) Increment CURRENT_SCHEMA_VERSION to N at the top of this file.
    #   c) Add logger.info('Schema migrated to version N')
    #
    # Step 2 — modules/cases_db.py:
    #   a) Add the new field name to _ALLOWED_CASE_FIELDS frozenset.
    #   b) import_writer.py inherits it automatically.
    #
    # Step 3 — modules/import_validator.py:
    #   a) If the field is plain text: add it to _SIMPLE_TEXT_FIELDS list.
    #   b) If the field is a date: add processing in _process_date_field().
    #   c) If the field needs special handling: add a dedicated section
    #      in the Stage 2 row-processing loop.
    #
    # Step 4 — ui/redesign/record_form.py:
    #   a) Add an input widget for the new field in the form layout.
    #   b) Ensure the field is included in _collect_fields() or equivalent.
    #
    # Step 5 — ui/redesign/table_widget.py + ui/redesign/main_window.py
    #   (optional, if the field should be visible in the live UI):
    #     a) ``ui/redesign/table_widget.py`` builds its column list dynamically
    #        from ``column_meta_db.get_all()`` so most fields appear automatically
    #        once Step 2 is done; only special-case rendering (badges, color
    #        coding, custom widths) needs an entry in ``_col_pixel_width`` /
    #        ``_build_*_cell``.
    #     b) ``ui/redesign/main_window.py`` only needs touching for stat-card
    #        wiring or filter dropdowns. Plain user fields require no changes
    #        there.
    # NOTE: the legacy ``ui/main_window.py`` file was removed (F-007) — do NOT
    # recreate it. The live main window is ``ui/redesign/main_window.py``.
    #
    # ⚠️ Fields NOT in _ALLOWED_CASE_FIELDS are silently dropped by
    #    _prepare_insert_fields() in import_writer.py — no error, no warning.
    #    Always complete Step 2 before testing import functionality.
    # ─────────────────────────────────────────────────────────────────

    if version < 3:
        # Add HISTORY_RETENTION_DAYS setting for existing databases.
        # New databases receive it via settings_db.insert_defaults().
        # INSERT OR IGNORE is safe — if the key already exists, nothing happens.
        conn.execute(
            "INSERT OR IGNORE INTO app_settings "
            "(key, value, label, category, input_type) "
            "VALUES ('history_retention_days', '365', "
            "'History retention (days)', 'system', 'number')"
        )
        conn.commit()
        logger.info(
            'Schema migrated to version 3: '
            'added history_retention_days setting for automatic log cleanup'
        )

    if version < 4:
        # Add unique index to prevent duplicate cases (same mark_text + app_no + country).
        # Wrapped in try/except: if existing DB has duplicates the index cannot be created,
        # in which case a warning is logged and the user should deduplicate manually.
        try:
            conn.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_cases_unique "
                "ON cases(LOWER(TRIM(mark_text)), "
                "COALESCE(LOWER(TRIM(app_no)), ''), "
                "COALESCE(LOWER(TRIM(country)), ''))"
            )
            logger.info(
                'Schema migrated to version 4: added unique index on cases '
                '(mark_text, app_no, country)'
            )
        except sqlite3.IntegrityError:
            # Batch 02 / Snake.md 2.17: the legacy COALESCE-form index
            # created here is superseded by v11's NULLIF form (rebuilt
            # by rebuild_unique_index on every startup) and from v21
            # onward the live form is a PARTIAL UNIQUE INDEX that
            # ignores tombstones. Collisions in the old form are
            # handled automatically by the post-migration rebuild;
            # users no longer need to manually de-duplicate.
            logger.info(
                'Schema v4: legacy unique index skipped due to collision — '
                'will be rebuilt in the NULLIF/partial form after all '
                'migrations land. No user action required.'
            )

    if version < 5:
        conn.execute(
            'CREATE INDEX IF NOT EXISTS idx_history_changed_at '
            'ON history_log(changed_at)'
        )
        logger.info('Schema migrated to version 5: added index on history_log(changed_at)')

    if version < 6:
        try:
            # DB-01 FIX (2026-04-17): gate the owner_name reference on the
            # column actually existing. A hand-built schema (or a
            # misapplied earlier migration) might have dropped
            # owner_name before reaching v6; the bare INSERT would then
            # fail with "no such column: owner_name" and leave the FTS
            # table half-populated. The rebuild path at ``rebuild_fts_triggers``
            # already has this guard — we now apply the same discipline
            # at initial creation. When owner_name is absent we project
            # the empty string so the FTS schema shape (3 columns) stays
            # stable and the downstream triggers need not branch.
            _has_owner_name_v6 = _has_cases_column(conn, 'owner_name')
            _owner_select = (
                "COALESCE(owner_name,'')"
                if _has_owner_name_v6 else "''"
            )
            conn.execute(
                "CREATE VIRTUAL TABLE IF NOT EXISTS cases_fts USING fts5("
                "mark_text, app_no, owner_name, tokenize='trigram')"
            )
            conn.execute(
                "INSERT INTO cases_fts(rowid, mark_text, app_no, owner_name) "
                f"SELECT id, mark_text, COALESCE(app_no,''), {_owner_select} "
                "FROM cases"
            )
            conn.execute(
                "CREATE TRIGGER IF NOT EXISTS cases_fts_ai AFTER INSERT ON cases BEGIN "
                "INSERT INTO cases_fts(rowid, mark_text, app_no, owner_name) "
                "VALUES (new.id, new.mark_text, COALESCE(new.app_no,''), COALESCE(new.owner_name,'')); "
                "END"
            )
            conn.execute(
                "CREATE TRIGGER IF NOT EXISTS cases_fts_ad AFTER DELETE ON cases BEGIN "
                "DELETE FROM cases_fts WHERE rowid = old.id; "
                "END"
            )
            conn.execute(
                "CREATE TRIGGER IF NOT EXISTS cases_fts_au AFTER UPDATE ON cases BEGIN "
                "UPDATE cases_fts SET mark_text = new.mark_text, "
                "app_no = COALESCE(new.app_no,''), "
                "owner_name = COALESCE(new.owner_name,'') "
                "WHERE rowid = old.id; "
                "END"
            )
            logger.info('Schema migrated to version 6: FTS5 trigram search enabled')
        except Exception as exc:
            logger.warning(
                'Schema version 6: FTS5 trigram unavailable on this SQLite build — '
                'text search will use LIKE. Error: %s', exc
            )

    if version < 7:
        try:
            conn.execute("DROP TRIGGER IF EXISTS cases_fts_ad")
            conn.execute("DROP TRIGGER IF EXISTS cases_fts_au")
            conn.execute(
                "CREATE TRIGGER cases_fts_ad AFTER DELETE ON cases BEGIN "
                "DELETE FROM cases_fts WHERE rowid = old.id; "
                "END"
            )
            conn.execute(
                "CREATE TRIGGER cases_fts_au AFTER UPDATE ON cases BEGIN "
                "UPDATE cases_fts SET mark_text = new.mark_text, "
                "app_no = COALESCE(new.app_no,''), "
                "owner_name = COALESCE(new.owner_name,'') "
                "WHERE rowid = old.id; "
                "END"
            )
            logger.info('Schema migrated to version 7: fixed FTS5 triggers for content-bearing table')
        except Exception as exc:
            logger.warning('Schema version 7: FTS5 trigger fix failed. Error: %s', exc)

    if version < 8:
        # v8 was cost_approval column — now part of v9 redesign, skip if upgrading
        logger.info('Schema version 8: skipped (superseded by v9 redesign)')

    if version < 9:
        # Schema v9: complete cases table redesign.
        # Uses rename-and-recreate strategy to preserve existing data.
        # Wrapped in atomic_ddl_transaction (F-16) to ensure the entire
        # rename → create → copy → drop sequence is atomic.
        row_count = conn.execute('SELECT COUNT(*) FROM cases').fetchone()[0]

        with atomic_ddl_transaction(conn):
            # Drop old FTS objects first (they reference the old schema)
            conn.execute('DROP TRIGGER IF EXISTS cases_fts_ai')
            conn.execute('DROP TRIGGER IF EXISTS cases_fts_ad')
            conn.execute('DROP TRIGGER IF EXISTS cases_fts_au')
            conn.execute('DROP TABLE IF EXISTS cases_fts')
            conn.execute('DROP INDEX IF EXISTS idx_cases_unique')
            conn.execute('DROP INDEX IF EXISTS idx_deadline')
            conn.execute('DROP INDEX IF EXISTS idx_na')

            if row_count == 0:
                # Empty table — safe to drop and recreate cleanly
                conn.execute('DROP TABLE IF EXISTS cases')
            else:
                # Data exists — rename old table, create new, migrate data
                conn.execute('ALTER TABLE cases RENAME TO _cases_old_v8')

            # Clear stale column mappings and UI prefs
            conn.execute('DELETE FROM column_mappings')
            conn.execute("DELETE FROM app_settings WHERE key = 'ui_column_visibility'")

            # Recreate cases table with new schema.
            conn.execute('''
                CREATE TABLE IF NOT EXISTS cases (
                    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
                    continent               TEXT,
                    country                 TEXT,
                    registration_office     TEXT,
                    mark_text               TEXT NOT NULL,
                    logo                    TEXT,
                    classes                 TEXT,
                    no_of_tm_reg_per_class  TEXT,
                    app_no                  TEXT,
                    transaction_type        TEXT,
                    app_date                DATE,
                    reg_date                DATE,
                    reg_no                  TEXT,
                    exp_date                DATE,
                    exp_date_is_na          INTEGER DEFAULT 0,
                    owner_name              TEXT,
                    status_id               INTEGER REFERENCES status_types(id),
                    comments_observations   TEXT,
                    receipts_certificates   TEXT,
                    ip_office_extract       TEXT,
                    last_notified           DATE,
                    notified_today          INTEGER DEFAULT 0,
                    created_at              DATETIME DEFAULT CURRENT_TIMESTAMP,
                    version                 INTEGER DEFAULT 1,
                    CHECK (exp_date IS NOT NULL OR exp_date_is_na = 1)
                )
            ''')
            conn.execute('CREATE INDEX IF NOT EXISTS idx_exp_date     ON cases(exp_date)')
            conn.execute('CREATE INDEX IF NOT EXISTS idx_status_id    ON cases(status_id)')
            conn.execute('CREATE INDEX IF NOT EXISTS idx_exp_date_na  ON cases(exp_date_is_na)')
            conn.execute('''
                CREATE UNIQUE INDEX IF NOT EXISTS idx_cases_unique
                    ON cases(LOWER(TRIM(mark_text)),
                             COALESCE(LOWER(TRIM(app_no)), ''),
                             COALESCE(LOWER(TRIM(country)), ''))
            ''')

            # Migrate data from old table if it existed
            if row_count > 0:
                # Detect which columns exist in the old table to build a safe
                # INSERT ... SELECT that only copies columns present in both tables.
                old_cols_rows = conn.execute('PRAGMA table_info(_cases_old_v8)').fetchall()
                old_col_names = {r[1] for r in old_cols_rows}
                new_cols_rows = conn.execute('PRAGMA table_info(cases)').fetchall()
                new_col_names = [r[1] for r in new_cols_rows if r[1] != 'id']
                # Only migrate columns that exist in both old and new schema
                shared_cols = [c for c in new_col_names if c in old_col_names]
                if shared_cols:
                    cols_str = ', '.join(f'"{c}"' for c in shared_cols)
                    try:
                        conn.execute(
                            f'INSERT INTO cases ({cols_str}) '
                            f'SELECT {cols_str} FROM _cases_old_v8'
                        )
                        migrated = conn.execute('SELECT COUNT(*) FROM cases').fetchone()[0]
                        logger.info(
                            'Schema v9: migrated %d rows from old table (%d shared columns)',
                            migrated, len(shared_cols),
                        )
                        conn.execute('DROP TABLE IF EXISTS _cases_old_v8')
                    except sqlite3.IntegrityError as exc:
                        # Some rows may violate new constraints (e.g. CHECK on exp_date).
                        # Log and continue — data is preserved in _cases_old_v8
                        # for manual recovery. Do NOT drop the old table here.
                        logger.warning(
                            'Schema v9: bulk migration failed due to constraint violation: %s — '
                            'old data preserved in _cases_old_v8 table for manual recovery',
                            exc,
                        )
        # atomic_ddl_transaction commits on clean exit

        # Recreate FTS5 with new columns
        try:
            conn.execute(
                "CREATE VIRTUAL TABLE IF NOT EXISTS cases_fts USING fts5("
                "mark_text, app_no, owner_name, tokenize='trigram')"
            )
            conn.execute(
                "CREATE TRIGGER IF NOT EXISTS cases_fts_ai AFTER INSERT ON cases BEGIN "
                "INSERT INTO cases_fts(rowid, mark_text, app_no, owner_name) "
                "VALUES (new.id, new.mark_text, COALESCE(new.app_no,''), COALESCE(new.owner_name,'')); "
                "END"
            )
            conn.execute(
                "CREATE TRIGGER IF NOT EXISTS cases_fts_ad AFTER DELETE ON cases BEGIN "
                "DELETE FROM cases_fts WHERE rowid = old.id; "
                "END"
            )
            conn.execute(
                "CREATE TRIGGER IF NOT EXISTS cases_fts_au AFTER UPDATE ON cases BEGIN "
                "UPDATE cases_fts SET mark_text = new.mark_text, "
                "app_no = COALESCE(new.app_no,''), "
                "owner_name = COALESCE(new.owner_name,'') "
                "WHERE rowid = old.id; "
                "END"
            )
            # Populate FTS index from migrated data
            if row_count > 0:
                conn.execute(
                    "INSERT INTO cases_fts(rowid, mark_text, app_no, owner_name) "
                    "SELECT id, mark_text, COALESCE(app_no,''), COALESCE(owner_name,'') "
                    "FROM cases"
                )
        except Exception as exc:
            logger.warning('Schema v9: FTS5 setup failed — LIKE fallback: %s', exc)
        logger.info('Schema migrated to version 9: cases table redesigned')

    if version < 10:
        # Schema v10: add column_meta table for dynamic columns.
        # Create the table (IF NOT EXISTS for fresh installs that already have it)
        conn.execute('''
            CREATE TABLE IF NOT EXISTS column_meta (
                column_name   TEXT PRIMARY KEY,
                display_name  TEXT NOT NULL,
                column_type   TEXT DEFAULT 'text',
                essential_role TEXT,
                sort_order    INTEGER DEFAULT 999,
                is_visible    INTEGER DEFAULT 1,
                created_at    DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        ''')

        # Seed column_meta with the canonical user-editable columns only.
        # 2026-04-23 Option A cleanup: reduced from 17 to 5 canonical.
        # The 12 removed (continent, registration_office, classes,
        # no_of_tm_reg_per_class, transaction_type, app_date, reg_date,
        # reg_no, owner_name, comments_observations, receipts_certificates,
        # ip_office_extract) are cleaned from EXISTING databases by the
        # v24 migration; fresh DBs start clean from here.
        # Only insert if table is empty (fresh install already has them from _create_all_tables)
        existing_meta = conn.execute('SELECT COUNT(*) FROM column_meta').fetchone()[0]
        if existing_meta == 0:
            _seed_columns = [
                # (column_name, display_name, column_type, essential_role, sort_order)
                ('mark_text',  'Mark text',                    'text',  'trademark_name', 1),
                ('exp_date',   'Exp. date',                    'date',  'deadline',       2),
                ('app_no',     'App. no.',                     'text',  'app_no',         3),
                ('country',    'COUNTRIES OF REGISTRARY',      'text',  'country',        4),
                ('logo',       'Logo',                         'text',  None,             5),
            ]
            for col_name, disp_name, col_type, role, order in _seed_columns:
                conn.execute(
                    'INSERT OR IGNORE INTO column_meta '
                    '(column_name, display_name, column_type, essential_role, sort_order) '
                    'VALUES (?, ?, ?, ?, ?)',
                    (col_name, disp_name, col_type, role, order),
                )
            logger.info('Schema v10: seeded column_meta with %d canonical columns', len(_seed_columns))

        # Remove the CHECK constraint on exp_date by recreating the table
        # This is needed because dynamic columns mean exp_date may not exist
        # We keep the constraint logic in application code instead
        # NOTE: We do NOT recreate the table here to avoid data loss risk.
        # The CHECK constraint remains but is handled by cases_db validation.

        conn.commit()
        logger.info('Schema migrated to version 10: column_meta table added')

    if version < 11:
        # ── Migration v11: Remove NOT NULL from mark_text ─────────────
        # The dynamic column system allows any column to serve the
        # trademark_name role. The hardcoded NOT NULL on mark_text
        # prevents importing when the user's data uses a different
        # column name for trademarks. Also removes the CHECK constraint
        # on exp_date which has the same issue with dynamic deadline columns.
        #
        # Strategy: read current columns via PRAGMA table_info, rebuild
        # the table without constraints, copy data, swap tables.
        logger.info('Schema v11: rebuilding cases table to remove NOT NULL / CHECK constraints')

        # 1. Read all current columns (original + dynamic from ALTER TABLE)
        cols_info = conn.execute('PRAGMA table_info(cases)').fetchall()
        # cols_info: (cid, name, type, notnull, dflt_value, pk)

        # 2. Build column definitions without NOT NULL on mark_text
        col_defs: list[str] = []
        col_names: list[str] = []
        for cid, name, col_type, notnull, dflt_value, pk in cols_info:
            if pk:
                col_defs.append(f'"{name}" {col_type or "INTEGER"} PRIMARY KEY AUTOINCREMENT')
            else:
                parts = [f'"{name}"', col_type or 'TEXT']
                # Remove NOT NULL from mark_text — keep it for other columns
                if notnull and name != 'mark_text':
                    parts.append('NOT NULL')
                if dflt_value is not None:
                    parts.append(f'DEFAULT {dflt_value}')
                col_defs.append(' '.join(parts))
            col_names.append(f'"{name}"')

        # 3. Add foreign key (not visible in PRAGMA table_info)
        col_defs_str = ',\n                '.join(col_defs)
        col_names_str = ', '.join(col_names)

        # 4. Rebuild: create temp → copy → drop original → rename
        # Wrapped in atomic_ddl_transaction (F-16) with foreign_keys_off
        # to ensure the entire table rebuild is atomic. If any step fails,
        # all DDL (including DROP TABLE) is rolled back.
        with atomic_ddl_transaction(conn, foreign_keys_off=True):
            conn.execute(f'''
                CREATE TABLE cases_v11_tmp (
                    {col_defs_str},
                    FOREIGN KEY (status_id) REFERENCES status_types(id)
                )
            ''')
            conn.execute(f'''
                INSERT INTO cases_v11_tmp ({col_names_str})
                SELECT {col_names_str} FROM cases
            ''')

            # 5. Drop old triggers, indexes, table
            conn.execute('DROP TRIGGER IF EXISTS cases_fts_ai')
            conn.execute('DROP TRIGGER IF EXISTS cases_fts_ad')
            conn.execute('DROP TRIGGER IF EXISTS cases_fts_au')
            conn.execute('DROP INDEX IF EXISTS idx_cases_unique')
            conn.execute('DROP INDEX IF EXISTS idx_exp_date')
            conn.execute('DROP INDEX IF EXISTS idx_status_id')
            conn.execute('DROP INDEX IF EXISTS idx_exp_date_na')
            conn.execute('DROP TABLE cases')

            # 6. Rename temp → cases
            conn.execute('ALTER TABLE cases_v11_tmp RENAME TO cases')

            # 7. Recreate indexes
            conn.execute('CREATE INDEX IF NOT EXISTS idx_exp_date    ON cases(exp_date)')
            conn.execute('CREATE INDEX IF NOT EXISTS idx_status_id   ON cases(status_id)')
            conn.execute('CREATE INDEX IF NOT EXISTS idx_exp_date_na ON cases(exp_date_is_na)')
            try:
                conn.execute(
                    "CREATE UNIQUE INDEX IF NOT EXISTS idx_cases_unique "
                    "ON cases(LOWER(TRIM(mark_text)), "
                    "COALESCE(LOWER(TRIM(app_no)), ''), "
                    "COALESCE(LOWER(TRIM(country)), ''))"
                )
            except sqlite3.IntegrityError:
                logger.warning('Schema v11: idx_cases_unique skipped — duplicates exist')

            # 8. Recreate FTS triggers (if FTS table exists)
            fts_exists = conn.execute(
                "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='cases_fts'"
            ).fetchone()[0] > 0
            if fts_exists:
                conn.execute(
                    "CREATE TRIGGER IF NOT EXISTS cases_fts_ai AFTER INSERT ON cases BEGIN "
                    "INSERT INTO cases_fts(rowid, mark_text, app_no, owner_name) "
                    "VALUES (new.id, new.mark_text, COALESCE(new.app_no,''), "
                    "COALESCE(new.owner_name,'')); END"
                )
                conn.execute(
                    "CREATE TRIGGER IF NOT EXISTS cases_fts_ad AFTER DELETE ON cases BEGIN "
                    "DELETE FROM cases_fts WHERE rowid = old.id; END"
                )
                conn.execute(
                    "CREATE TRIGGER IF NOT EXISTS cases_fts_au AFTER UPDATE ON cases BEGIN "
                    "UPDATE cases_fts SET mark_text = new.mark_text, "
                    "app_no = COALESCE(new.app_no,''), "
                    "owner_name = COALESCE(new.owner_name,'') "
                    "WHERE rowid = old.id; END"
                )
        # atomic_ddl_transaction commits on clean exit, restores FK ON

        logger.info(
            'Schema migrated to version 11: removed NOT NULL from mark_text, '
            'removed CHECK constraint on exp_date'
        )

    if version < 12:
        # Schema v12: add missing indexes for performance and integrity.
        # idx_notification_case: FK index on notification_log(case_id) —
        #   prevents full table scan on case deletion with ON DELETE SET NULL.
        # idx_history_type_date: composite index for get_all() filtering.
        # idx_column_meta_role: partial UNIQUE on essential_role — prevents
        #   duplicate role assignments at the DB level.
        conn.execute(
            'CREATE INDEX IF NOT EXISTS idx_notification_case '
            'ON notification_log(case_id)'
        )
        conn.execute(
            'CREATE INDEX IF NOT EXISTS idx_history_type_date '
            'ON history_log(change_type, changed_at DESC)'
        )
        conn.execute(
            'CREATE INDEX IF NOT EXISTS idx_history_changed_at '
            'ON history_log(changed_at)'
        )
        try:
            conn.execute(
                'CREATE UNIQUE INDEX IF NOT EXISTS idx_column_meta_role '
                'ON column_meta(essential_role) WHERE essential_role IS NOT NULL'
            )
        except sqlite3.IntegrityError:
            logger.warning(
                'Schema v12: idx_column_meta_role skipped — '
                'duplicate essential roles exist. Please fix manually.'
            )
        conn.commit()
        logger.info(
            'Schema migrated to version 12: added idx_notification_case, '
            'idx_history_type_date, idx_history_changed_at, idx_column_meta_role'
        )

    if version < 13:
        # Schema v13: replace wasteful boolean index with partial index,
        # add composite status+deadline index for filtered queries.
        conn.execute('DROP INDEX IF EXISTS idx_exp_date_na')
        conn.execute(
            'CREATE INDEX IF NOT EXISTS idx_cases_na_only '
            'ON cases(id) WHERE exp_date_is_na = 1'
        )
        conn.execute(
            'CREATE INDEX IF NOT EXISTS idx_cases_status_deadline '
            'ON cases(status_id, exp_date)'
        )
        conn.commit()
        logger.info(
            'Schema migrated to version 13: replaced idx_exp_date_na with '
            'idx_cases_na_only, added idx_cases_status_deadline'
        )

    if version < 14:
        # Schema v14:
        # (a) Rebuild status_types with COLLATE NOCASE on name to prevent
        #     case-only duplicate statuses at the DB level (Finding #5).
        # (b) Replace idx_history_case with composite index covering ORDER BY
        #     to eliminate filesort in get_by_case() (Finding #17).
        try:
            # Wrapped in atomic_ddl_transaction (F-16) — if any step fails,
            # the RENAME is rolled back and status_types remains intact.
            # foreign_keys_off=True because RENAME with FK ON updates FK
            # references in child tables (cases.status_id → _status_types_old),
            # which would leave broken FK references after DROP.
            with atomic_ddl_transaction(conn, foreign_keys_off=True):
                conn.execute('ALTER TABLE status_types RENAME TO _status_types_old')
                conn.execute('''
                    CREATE TABLE status_types (
                        id           INTEGER PRIMARY KEY AUTOINCREMENT,
                        name         TEXT UNIQUE NOT NULL COLLATE NOCASE,
                        color_hex    TEXT DEFAULT '#AAAAAA',
                        is_monitored INTEGER DEFAULT 1,
                        sort_order   INTEGER DEFAULT 99,
                        created_at   DATETIME DEFAULT CURRENT_TIMESTAMP
                    )
                ''')
                # Keep only one row per case-insensitive name (lowest id wins)
                conn.execute('''
                    INSERT INTO status_types (id, name, color_hex, is_monitored, sort_order, created_at)
                    SELECT id, name, color_hex, is_monitored, sort_order, created_at
                    FROM _status_types_old
                    WHERE id IN (SELECT MIN(id) FROM _status_types_old GROUP BY LOWER(name))
                ''')
                conn.execute('DROP TABLE _status_types_old')
            # atomic_ddl_transaction commits on clean exit
            logger.info('Schema migrated to version 14a: status_types.name now COLLATE NOCASE')
        except Exception as exc:
            # Rollback already happened inside atomic_ddl_transaction —
            # status_types is intact, no manual recovery needed.
            logger.error('Schema v14a (status_types COLLATE NOCASE) failed: %s', exc)

        # (b) Composite index on history_log for get_by_case() queries
        try:
            with atomic_ddl_transaction(conn):
                conn.execute('DROP INDEX IF EXISTS idx_history_case')
                conn.execute(
                    'CREATE INDEX IF NOT EXISTS idx_history_case_date '
                    'ON history_log(case_id, changed_at DESC)'
                )
            logger.info('Schema migrated to version 14b: composite index idx_history_case_date')
        except Exception as exc:
            logger.warning('Schema v14b (history_log composite index) failed: %s', exc)

    # F-002 fix: v15 block moved here from after v18 to restore ascending order.
    if version < 15:
        # Schema v15: partial index on notified_today.
        # mark_notified_batch() and the check cycle scan
        # `WHERE notified_today = 0` on every run. Without an index this
        # forces a full table scan which becomes painful past ~10k rows.
        # A partial index keyed on the deadline column is small (only
        # rows pending notification) and free to maintain (most updates
        # touch unnotified rows already in the index).
        try:
            conn.execute(
                'CREATE INDEX IF NOT EXISTS idx_cases_notify_pending '
                'ON cases(exp_date) WHERE notified_today = 0'
            )
            conn.commit()
            logger.info(
                'Schema migrated to version 15: added partial index '
                'idx_cases_notify_pending on cases(exp_date) WHERE notified_today=0'
            )
        except Exception as exc:
            logger.warning('Schema v15: notify_pending index creation failed: %s', exc)

    if version < 16:
        # Schema v16: workspace scope column.
        # Adds a 'scope' column to cases so a single database can host two
        # logically separate workspaces (trademarks / law) with shared
        # column_meta and status_types but separate row sets. Existing rows
        # are migrated to SCOPE_TRADEMARKS so behaviour stays unchanged.
        # The unique index is rebuilt later (rebuild_unique_index) to
        # include scope so the same trademark/app/country combo can exist
        # in BOTH workspaces without colliding.
        try:
            cols = [r[1] for r in conn.execute('PRAGMA table_info(cases)').fetchall()]
            if 'scope' not in cols:
                conn.execute(
                    f"ALTER TABLE cases ADD COLUMN scope TEXT NOT NULL "
                    f"DEFAULT '{SCOPE_TRADEMARKS}'"
                )
                # Backfill (defensive — DEFAULT should already cover this).
                conn.execute(
                    f"UPDATE cases SET scope = '{SCOPE_TRADEMARKS}' "
                    f"WHERE scope IS NULL OR scope = ''"
                )
            conn.execute(
                'CREATE INDEX IF NOT EXISTS idx_cases_scope ON cases(scope)'
            )
            conn.commit()
            logger.info(
                "Schema migrated to version 16: added 'scope' column "
                "and idx_cases_scope (default scope='%s')",
                SCOPE_TRADEMARKS,
            )
        except Exception as exc:
            logger.error('Schema v16: scope column migration failed: %s', exc)

    if version < 17:
        # Schema v17: scope-aware column_meta table.
        #
        # Until v16 the workspace separation existed only on the cases
        # table (rows tagged with scope='trademarks' / 'law'). The
        # column_meta metadata, however, was global — every workspace
        # saw the same column list, the same display labels, and the
        # same essential-role assignments. From the user's perspective
        # the two tabs were identical except for which rows happened to
        # be visible, defeating the purpose of having separate tabs.
        #
        # v17 makes column_meta scope-aware:
        #   * a synthetic id PK replaces the old column_name PK so the
        #     same physical column (e.g. mark_text) can be registered
        #     under both 'trademarks' and 'law' with different labels;
        #   * UNIQUE(scope, column_name) enforces per-scope uniqueness;
        #   * idx_column_meta_role becomes (scope, essential_role) so
        #     each workspace assigns its own roles independently;
        #   * existing rows are tagged scope='trademarks' so behaviour
        #     for the old workspace is unchanged;
        #   * a minimal default set is seeded for scope='law' so the
        #     law workspace boots with workable Case Name + Hearing
        #     Date columns instead of an empty grid.
        try:
            existing_cols = [
                r[1] for r in conn.execute('PRAGMA table_info(column_meta)').fetchall()
            ]
            # Step 1 — table-shape migration. Only fires on databases
            # that pre-date v17 (no scope column yet). Fresh installs
            # already get the new shape from ``_create_all_tables`` and
            # skip this branch entirely.
            if 'scope' not in existing_cols:
                with atomic_ddl_transaction(conn):
                    # Recreate the table — SQLite cannot drop a PRIMARY KEY
                    # constraint with ALTER TABLE.
                    conn.execute(
                        '''
                        CREATE TABLE column_meta_new (
                            id            INTEGER PRIMARY KEY AUTOINCREMENT,
                            scope         TEXT NOT NULL DEFAULT 'trademarks',
                            column_name   TEXT NOT NULL,
                            display_name  TEXT NOT NULL,
                            column_type   TEXT DEFAULT 'text',
                            essential_role TEXT,
                            sort_order    INTEGER DEFAULT 999,
                            is_visible    INTEGER DEFAULT 1,
                            created_at    DATETIME DEFAULT CURRENT_TIMESTAMP,
                            UNIQUE(scope, column_name)
                        )
                        '''
                    )
                    conn.execute(
                        '''
                        INSERT INTO column_meta_new
                            (scope, column_name, display_name, column_type,
                             essential_role, sort_order, is_visible, created_at)
                        SELECT
                            'trademarks', column_name, display_name, column_type,
                            essential_role, sort_order, is_visible, created_at
                        FROM column_meta
                        '''
                    )
                    conn.execute('DROP TABLE column_meta')
                    conn.execute('ALTER TABLE column_meta_new RENAME TO column_meta')
                    # Recreate the partial unique index in its scoped form.
                    conn.execute('DROP INDEX IF EXISTS idx_column_meta_role')
                    conn.execute(
                        'CREATE UNIQUE INDEX idx_column_meta_role '
                        'ON column_meta(scope, essential_role) '
                        'WHERE essential_role IS NOT NULL'
                    )

            # Step 2 — seed the 'law' scope by mirroring whatever columns
            # the trademarks scope currently exposes. This step runs on
            # BOTH fresh installs and old DBs being migrated, gated only
            # on whether the law scope already has rows. Without the
            # outer ``if 'scope' not in cols`` guard above this would
            # only fire on legacy DBs and fresh installs would get an
            # empty law workspace where validation rejects every field.
            #
            # The two workspaces share the same physical columns on the
            # cases table — cloning the metadata rows means the law tab
            # boots with the full default set (mark_text, exp_date,
            # country, app_no, owner_name, …) so that:
            #   * cases_db.insert_case validation accepts the same
            #     fields in either workspace,
            #   * the law workspace is immediately usable instead of
            #     starting empty,
            #   * the user can later differentiate it freely by
            #     renaming display_name labels, hiding columns, or
            #     adding law-specific columns (court, plaintiff,
            #     defendant) that stay invisible in the trademarks
            #     workspace.
            # The "completely separate workspaces" requirement comes
            # from the *ability* to diverge, not from a forced
            # divergent starting point.
            law_count = conn.execute(
                "SELECT COUNT(*) FROM column_meta WHERE scope = 'law'"
            ).fetchone()[0]
            if law_count == 0:
                conn.execute(
                    '''
                    INSERT OR IGNORE INTO column_meta
                        (scope, column_name, display_name, column_type,
                         essential_role, sort_order, is_visible)
                    SELECT 'law', column_name, display_name, column_type,
                           essential_role, sort_order, is_visible
                    FROM column_meta
                    WHERE scope = 'trademarks'
                    '''
                )
                conn.commit()
                logger.info(
                    'Schema v17: cloned %d trademarks columns into the '
                    'law scope so the second workspace tab is usable '
                    'out of the box.',
                    conn.execute(
                        "SELECT COUNT(*) FROM column_meta WHERE scope = 'law'"
                    ).fetchone()[0],
                )
            logger.info(
                'Schema migrated to version 17: column_meta is now '
                'scope-aware (existing rows tagged trademarks, law '
                'scope mirrors the trademarks default set)'
            )
        except Exception as exc:
            logger.error(
                'Schema v17: column_meta scope migration failed: %s',
                exc, exc_info=True,
            )

    if version < 18:
        # Schema v18: repair broken column_meta rows whose ``column_name``
        # does not match a physical column on the cases table.
        #
        # Background: the first version of the v17 migration seeded the
        # 'law' scope with two hardcoded rows (``mark_text`` /
        # ``exp_date``) instead of cloning the user's actual trademarks
        # column set. For users whose physical cases table had been
        # customized via Excel imports — so that the trademark column
        # was renamed to e.g. ``trademark`` and the deadline column to
        # ``deadline`` — the law scope ended up referencing
        # ``mark_text`` and ``exp_date`` columns that simply do not
        # exist on the cases table. Any insert into the law workspace
        # would then fail with::
        #
        #     OperationalError: table cases has no column named mark_text
        #
        # This migration scans every column_meta row, drops the ones
        # whose column_name is missing from the live cases schema, and
        # — when an essential_role is involved — transfers the role to
        # the surviving row in the same scope so the workspace stays
        # functional. Idempotent: re-running on a healthy DB is a no-op.
        try:
            physical = {
                r[1] for r in conn.execute('PRAGMA table_info(cases)').fetchall()
            }
            broken_rows = conn.execute(
                'SELECT id, scope, column_name, essential_role '
                'FROM column_meta'
            ).fetchall()
            broken_rows = [
                r for r in broken_rows if r[2] not in physical
            ]
            if broken_rows:
                logger.warning(
                    'Schema v18: found %d column_meta row(s) referencing '
                    'columns that do not exist on the cases table — '
                    'repairing now.',
                    len(broken_rows),
                )
                with atomic_ddl_transaction(conn):
                    for row_id, row_scope, row_col, row_role in broken_rows:
                        # Try to transfer the role to a surviving row in
                        # the same scope before deleting the broken one.
                        if row_role:
                            survivor = conn.execute(
                                'SELECT id, essential_role FROM column_meta '
                                'WHERE scope = ? AND column_name IN ('
                                '  SELECT column_name FROM column_meta '
                                "  WHERE scope = 'trademarks' "
                                '    AND essential_role = ?'
                                ') AND id != ?',
                                (row_scope, row_role, row_id),
                            ).fetchone()
                            if survivor and survivor[1] is None:
                                # Clear the broken row's role first to
                                # avoid violating idx_column_meta_role
                                # (UNIQUE on (scope, essential_role)).
                                conn.execute(
                                    'UPDATE column_meta SET essential_role = NULL '
                                    'WHERE id = ?', (row_id,),
                                )
                                conn.execute(
                                    'UPDATE column_meta SET essential_role = ? '
                                    'WHERE id = ?', (row_role, survivor[0]),
                                )
                                logger.info(
                                    'Schema v18: transferred role %r in '
                                    'scope %r from broken row id=%d (%s) '
                                    'to surviving row id=%d',
                                    row_role, row_scope, row_id,
                                    row_col, survivor[0],
                                )
                        conn.execute(
                            'DELETE FROM column_meta WHERE id = ?',
                            (row_id,),
                        )
                        logger.info(
                            'Schema v18: dropped broken column_meta row '
                            'id=%d scope=%r column_name=%r',
                            row_id, row_scope, row_col,
                        )
                conn.commit()
                logger.info(
                    'Schema migrated to version 18: repaired %d '
                    'broken column_meta row(s).',
                    len(broken_rows),
                )
            else:
                logger.info(
                    'Schema migrated to version 18: column_meta is '
                    'already consistent (no repair needed).'
                )
        except Exception as exc:
            logger.error(
                'Schema v18: column_meta repair migration failed: %s',
                exc, exc_info=True,
            )

    if version < 19:
        # Schema v19 (R4-8): non-destructive ALTER adding history_log.ip_address.
        # Records the client IP for every audit-trail entry so a dispute
        # ("I didn't make that change") can be cross-checked against the
        # office DHCP table. Nullable so existing rows + server-mode local
        # edits remain valid without backfill.
        try:
            cols = [r[1] for r in conn.execute('PRAGMA table_info(history_log)')]
            if 'ip_address' not in cols:
                conn.execute('ALTER TABLE history_log ADD COLUMN ip_address TEXT')
                conn.commit()
                logger.info('Schema migrated to version 19: added history_log.ip_address')
        except Exception as exc:
            logger.warning('Schema v19: ip_address column add failed: %s', exc)

    if version < 20:
        # Schema v20 (Patch 1, #20): soft-delete support.
        # A nullable timestamp on cases lets delete_case keep rows around
        # for a 30-day undo window. All user-facing read paths in cases_db
        # were updated to add WHERE deleted_at IS NULL so the rows are
        # invisible until the scheduled purge_old_deletions hard-deletes
        # them. The index keeps WHERE filters and the purge query cheap.
        try:
            cols = [r[1] for r in conn.execute('PRAGMA table_info(cases)')]
            if 'deleted_at' not in cols:
                conn.execute('ALTER TABLE cases ADD COLUMN deleted_at TIMESTAMP')
                conn.commit()
                logger.info(
                    'Schema migrated to version 20: added cases.deleted_at'
                )
            # Index is created unconditionally — IF NOT EXISTS keeps it idempotent
            # and covers the ``_create_all_tables`` path for fresh installs.
            conn.execute(
                'CREATE INDEX IF NOT EXISTS idx_cases_deleted_at '
                'ON cases(deleted_at) WHERE deleted_at IS NOT NULL'
            )
            conn.commit()
        except Exception as exc:
            logger.warning('Schema v20: deleted_at column add failed: %s', exc)

    if version < 21:
        # Schema v21 (Batch 02 — Snake.md 2.4+2.10, 2.7, 2.11):
        #   A. Add history_log.case_id_snapshot — a denormalised copy of
        #      case_id that is NEVER NULLed on FK cascade, so audit
        #      trails survive the 30-day purge.
        #   B. Rebuild idx_cases_unique as a PARTIAL index excluding
        #      tombstones, so a user can re-create a trademark whose
        #      original is in the 30-day Undo window.
        #   C. Rebuild the cases_fts AU trigger so soft-deleted rows are
        #      removed from FTS rather than re-inserted. Prevents FTS
        #      bloat at scale and avoids false-positive rowids in search.
        # Each sub-step is independently guarded so a failure in one does
        # not block the others.
        try:
            cols = [r[1] for r in conn.execute('PRAGMA table_info(history_log)')]
            if 'case_id_snapshot' not in cols:
                conn.execute(
                    'ALTER TABLE history_log ADD COLUMN case_id_snapshot INTEGER'
                )
                # Back-fill: every existing row has a valid case_id (or NULL
                # from a previous hard-delete), copy it into the snapshot
                # for pre-existing history.
                conn.execute(
                    'UPDATE history_log SET case_id_snapshot = case_id '
                    'WHERE case_id IS NOT NULL AND case_id_snapshot IS NULL'
                )
                conn.commit()
                logger.info(
                    'Schema v21 (A): added history_log.case_id_snapshot + back-fill'
                )
            conn.execute(
                'CREATE INDEX IF NOT EXISTS idx_history_case_snapshot '
                'ON history_log(case_id_snapshot, changed_at DESC)'
            )
            conn.commit()
        except Exception as exc:
            logger.warning('Schema v21 (A): case_id_snapshot migration failed: %s', exc)

        try:
            # Rebuild idx_cases_unique as a partial index. We count any
            # tombstone/live collision pairs up front and WARN — in
            # principle a duplicate can exist (tombstone of X + live X)
            # because the pre-v21 unique index treated them as
            # colliding. With the partial index they are no longer a
            # problem. We do not auto-merge; we just surface the count
            # so the admin knows what the Undo buffer contains.
            try:
                dup_count = conn.execute(
                    'SELECT COUNT(*) FROM ('
                    '  SELECT scope, '
                    '         LOWER(TRIM(mark_text)) AS m, '
                    '         LOWER(TRIM(app_no)) AS a, '
                    '         LOWER(TRIM(country)) AS c '
                    '  FROM cases '
                    '  GROUP BY scope, m, a, c '
                    '  HAVING COUNT(*) > 1 AND MIN(deleted_at IS NULL) = 0 '
                    ')'
                ).fetchone()[0]
                if dup_count:
                    logger.info(
                        'Schema v21 (B): %d tombstone/live identity '
                        'pair(s) found — partial index handles them.',
                        dup_count,
                    )
            except Exception:
                pass
            # rebuild_unique_index() is idempotent and uses the current
            # essential-role mapping; it now emits the ``WHERE
            # deleted_at IS NULL`` clause (see cases_db patch).
            rebuild_unique_index()
            logger.info(
                'Schema v21 (B): idx_cases_unique rebuilt as partial index'
            )
        except Exception as exc:
            logger.warning('Schema v21 (B): unique-index rebuild failed: %s', exc)

        try:
            # Rebuild the FTS AU trigger so soft-deleted rows drop OUT
            # of FTS instead of being re-inserted on the update that
            # sets deleted_at. The helper already rebuilds all three
            # triggers atomically and repopulates the FTS table.
            rebuild_fts_triggers()
            logger.info(
                'Schema v21 (C): FTS AU trigger rebuilt (skips tombstones)'
            )
        except Exception as exc:
            logger.warning('Schema v21 (C): FTS trigger rebuild failed: %s', exc)

    if version < 22:
        # Schema v22 (Batch 07 — Snake.md 6.6):
        # Persistent dead-letter table for the notification pipeline.
        # Previously ``logic._dead_letter`` was an in-memory set — lost
        # on every process restart. Users who closed+reopened the app
        # across midnight lost the retry queue and got silenced for
        # the rest of the day. The table is tiny (one row per case in
        # retry); reading it at startup + writing on each add/remove
        # is microsecond-cost even at worst-case dead-letter
        # capacities.
        #
        # Issue 010 FIX (2026-04-18): wrap the DDL in
        # ``atomic_ddl_transaction`` to match every other migration in
        # this file. Previously the two CREATE statements + explicit
        # ``commit()`` ran without the txn envelope, and the outer
        # ``try: ... except: logger.warning(...)`` swallowed the failure
        # so the migration loop advanced to v23 over a partially-landed
        # v22. The new shape is the atomic one used by v9/v12/v16/v17/
        # v18/v21/v23 — a mid-flight failure rolls back, the exception
        # propagates out of ``_migrate``, and ``user_version`` stays at
        # 21 so the next launch retries cleanly.
        with atomic_ddl_transaction(conn):
            conn.execute(
                'CREATE TABLE IF NOT EXISTS notification_dead_letter ('
                '  case_id   INTEGER PRIMARY KEY, '
                '  added_at  DATETIME DEFAULT CURRENT_TIMESTAMP'
                ')'
            )
            conn.execute(
                'CREATE INDEX IF NOT EXISTS idx_dead_letter_added_at '
                'ON notification_dead_letter(added_at)'
            )
        logger.info(
            'Schema migrated to version 22: added notification_dead_letter'
        )

    if version < 23:
        # ════════════════════════════════════════════════════════════════
        # Schema v23 (2026-04-18) — SUPERSEDED by v24 (Option A cleanup).
        #
        # 2026-04-23 change: the original v23 body (which added 15
        # law-native physical columns + seeded law metadata) is now
        # a no-op. Under the Option A model, both scopes share the
        # SAME physical schema (canonical 5) and differ ONLY in
        # display_names. v24 below enforces that invariant and
        # deletes the cruft v23 would otherwise create.
        #
        # We keep the version gate so the migration chain advances to
        # 23 cleanly — ``CURRENT_SCHEMA_VERSION`` is now 24, and the
        # v24 block does the canonical reset.
        logger.info(
            'Schema migrated to version 23: no-op (superseded by v24 '
            'canonical reset; old law-native seed removed).'
        )

    if version < 24:
        # ════════════════════════════════════════════════════════════════
        # Schema v24 (2026-04-23) — Option A canonical reset.
        #
        # User-approved model: both scopes expose the SAME 5 canonical
        # column_names and differ ONLY in display_name. Anything else
        # in column_meta is removed, and the corresponding physical
        # columns on ``cases`` are DROP'd (user chose hard delete).
        #
        # Canonical 5 per scope:
        #   mark_text (role: trademark_name)
        #   exp_date  (role: deadline)
        #   app_no    (role: app_no)
        #   country   (role: country)
        #   logo      (no role)
        #
        # Preserved by this migration:
        #   * Five physical columns above + all system columns (id,
        #     version, status_id, notified_today, last_notified,
        #     exp_date_is_na, created_at, scope, deleted_at).
        #
        # Dropped by this migration:
        #   * All column_meta rows (any scope) whose column_name is
        #     NOT one of the canonical 5.
        #   * Every physical column on ``cases`` that is NOT canonical
        #     AND NOT a system column. Hard delete — any data in those
        #     columns is permanently lost. Requires SQLite >= 3.35 for
        #     ALTER TABLE DROP COLUMN.
        #
        # Idempotent: re-running against an already-canonical DB is a
        # true no-op.
        # ════════════════════════════════════════════════════════════════
        try:
            _CANONICAL_COLUMNS = {
                'mark_text', 'exp_date', 'app_no', 'country', 'logo',
            }
            # Physical columns on ``cases`` that are NOT user-visible
            # metadata but MUST be preserved (primary key, row lifecycle,
            # foreign keys, scope partition).
            _SYSTEM_PHYSICAL = {
                'id', 'version', 'notified_today', 'last_notified',
                'exp_date_is_na', 'status_id', 'created_at', 'scope',
                'deleted_at',
            }
            _KEEP_PHYSICAL = _CANONICAL_COLUMNS | _SYSTEM_PHYSICAL

            # Canonical metadata per scope. column_name is identical
            # across scopes (Option A); display_name differs so each
            # workspace reads naturally for its domain.
            _CANONICAL_META = {
                'trademarks': [
                    # (column_name, display_name, column_type, essential_role, sort_order)
                    ('mark_text',  'Mark text',                    'text',  'trademark_name', 1),
                    ('exp_date',   'Exp. date',                    'date',  'deadline',       2),
                    ('app_no',     'App. no.',                     'text',  'app_no',         3),
                    ('country',    'COUNTRIES OF REGISTRARY',      'text',  'country',        4),
                    ('logo',       'Logo',                         'text',  None,             5),
                ],
                'law': [
                    ('mark_text',  'Client / Brand Owner',         'text',  'trademark_name', 1),
                    ('exp_date',   'Hearing date',                 'date',  'deadline',       2),
                    ('app_no',     'Case number',                  'text',  'app_no',         3),
                    ('country',    'Country',                      'text',  'country',        4),
                    ('logo',       'Logo',                         'text',  None,             5),
                ],
            }

            _meta_before_tm = conn.execute(
                "SELECT COUNT(*) FROM column_meta WHERE scope='trademarks'"
            ).fetchone()[0]
            _meta_before_law = conn.execute(
                "SELECT COUNT(*) FROM column_meta WHERE scope='law'"
            ).fetchone()[0]

            with atomic_ddl_transaction(conn):
                # Step 0a — drop FTS triggers that reference soon-to-be-
                # dropped physical columns. Leaving them in place makes
                # ALTER TABLE DROP COLUMN fail with "no such column:
                # new.owner_name" (or similar). rebuild_fts_triggers()
                # in Step 4 recreates them against the new schema.
                conn.execute('DROP TRIGGER IF EXISTS cases_fts_ai')
                conn.execute('DROP TRIGGER IF EXISTS cases_fts_ad')
                conn.execute('DROP TRIGGER IF EXISTS cases_fts_au')

                # Step 0b — F-014 (2026-04-24): drop role-driven indexes
                # that may still reference a non-canonical physical column
                # about to be removed in Step 3. SQLite rejects DROP
                # COLUMN while ANY surviving index still names the
                # column (not only partial/expression indexes — any
                # definition). In production-reachable pre-v24 DBs the
                # import → set_essential_role flow could have rebound
                # trademark_name / deadline / app_no / country to a
                # physical column whose name is NOT in the canonical 5,
                # leaving ``idx_cases_unique`` / ``idx_exp_date`` /
                # ``idx_cases_status_deadline`` pointed at a doomed
                # column. Without this drop the migration aborts with:
                #     OperationalError: error in index idx_cases_unique
                #     after drop column: no such column: <col>
                # These three indexes are rebuilt from canonical
                # metadata in Step 4 via rebuild_dynamic_indexes().
                conn.execute('DROP INDEX IF EXISTS idx_cases_unique')
                conn.execute('DROP INDEX IF EXISTS idx_cases_unique_tmp')
                conn.execute('DROP INDEX IF EXISTS idx_exp_date')
                conn.execute('DROP INDEX IF EXISTS idx_cases_status_deadline')

                # Step 1 — purge non-canonical column_meta rows across
                # BOTH scopes. Must run BEFORE the canonical upsert
                # (step 2) so the ``essential_role`` partial unique
                # index (scope, role) cannot collide with a stale row
                # claiming the same role.
                placeholders = ','.join('?' * len(_CANONICAL_COLUMNS))
                conn.execute(
                    f'DELETE FROM column_meta '
                    f'WHERE column_name NOT IN ({placeholders})',
                    tuple(_CANONICAL_COLUMNS),
                )

                # Also reset ``essential_role`` on any surviving row
                # (e.g. a pre-v24 law row with role=trademark_name on
                # the wrong column). Step 2 below reassigns roles
                # authoritatively.
                conn.execute(
                    'UPDATE column_meta SET essential_role = NULL'
                )

                # Step 2 — authoritative canonical metadata per scope.
                # INSERT OR IGNORE on (scope, column_name) unique index
                # → no-op when row exists; UPDATE then normalises
                # display_name / type / role / sort_order.
                for scope_name, rows in _CANONICAL_META.items():
                    for col_name, disp_name, col_type, role, sort_order in rows:
                        conn.execute(
                            'INSERT OR IGNORE INTO column_meta '
                            '(scope, column_name, display_name, column_type, '
                            ' essential_role, sort_order, is_visible) '
                            'VALUES (?, ?, ?, ?, NULL, ?, 1)',
                            (scope_name, col_name, disp_name, col_type, sort_order),
                        )
                        conn.execute(
                            'UPDATE column_meta SET '
                            'display_name = ?, column_type = ?, '
                            'essential_role = ?, sort_order = ?, is_visible = 1 '
                            'WHERE scope = ? AND column_name = ?',
                            (disp_name, col_type, role, sort_order,
                             scope_name, col_name),
                        )

                # Step 3 — drop non-canonical physical columns from
                # ``cases``. Hard delete: any data in these columns is
                # lost. User approved (Option 2-B on the 2026-04-23
                # decision matrix).
                physical_cols = {
                    r[1] for r in conn.execute(
                        'PRAGMA table_info(cases)'
                    ).fetchall()
                }
                _to_drop = [c for c in physical_cols if c not in _KEEP_PHYSICAL]

                # Step 3a — F-014 defensive sweep: Step 0b handles the
                # three role-driven indexes by name, but legacy DBs and
                # custom user tooling may have created OTHER indexes
                # that name a doomed column (e.g. a stray
                # ``CREATE INDEX idx_brand_alias ON cases(brand_alias)``
                # left over from an older migration or an ad-hoc repair).
                # Scan sqlite_master for any index on ``cases`` whose
                # SQL textually references a column in ``_to_drop`` and
                # drop it before the ALTER. Conservative substring match
                # is safe: any remaining index we incorrectly drop is
                # one that survives the DROP COLUMN anyway, and the
                # canonical role-driven indexes are recreated in Step 4;
                # leaving a doomed index in place guarantees the ALTER
                # fails and the whole migration aborts.
                if _to_drop:
                    idx_rows = conn.execute(
                        "SELECT name, sql FROM sqlite_master "
                        "WHERE type='index' AND tbl_name='cases' "
                        "AND sql IS NOT NULL"
                    ).fetchall()
                    for _idx_name, _idx_sql in idx_rows:
                        for _col in _to_drop:
                            # Quoted form ("col" / 'col' / [col] / `col`)
                            # or bare identifier with word boundaries.
                            # Word-boundary regex handles the common
                            # ``CREATE INDEX x ON cases(col)`` form that
                            # SQLite normalises without quotes.
                            _bare = re.compile(
                                r'\b' + re.escape(_col) + r'\b'
                            )
                            if (
                                f'"{_col}"' in _idx_sql
                                or f"'{_col}'" in _idx_sql
                                or f'[{_col}]' in _idx_sql
                                or f'`{_col}`' in _idx_sql
                                or _bare.search(_idx_sql)
                            ):
                                conn.execute(
                                    f'DROP INDEX IF EXISTS "{_idx_name}"'
                                )
                                break

                _dropped: list[str] = []
                for col in _to_drop:
                    conn.execute(
                        f'ALTER TABLE cases DROP COLUMN "{col}"'
                    )
                    _dropped.append(col)

            # Step 4 — rebuild the role-driven indexes + FTS triggers
            # against canonical metadata written in Step 2. Runs
            # unconditionally: even when no physical column was
            # dropped, Step 2 may have re-normalised essential-role
            # mappings (e.g. demoting a stale role on a surviving
            # non-canonical column via the UPDATE...SET
            # essential_role=NULL statement above), and the live
            # index/trigger definitions must track those mappings.
            # ``rebuild_dynamic_indexes`` covers idx_cases_unique,
            # idx_exp_date, idx_cases_status_deadline, and FTS
            # triggers + FTS index in one call.
            rebuild_dynamic_indexes()

            _meta_after_tm = conn.execute(
                "SELECT COUNT(*) FROM column_meta WHERE scope='trademarks'"
            ).fetchone()[0]
            _meta_after_law = conn.execute(
                "SELECT COUNT(*) FROM column_meta WHERE scope='law'"
            ).fetchone()[0]

            logger.info(
                'Schema migrated to version 24: canonical reset — '
                'trademarks %d→%d, law %d→%d, dropped %d physical column(s): %s',
                _meta_before_tm, _meta_after_tm,
                _meta_before_law, _meta_after_law,
                len(_dropped),
                ', '.join(sorted(_dropped)) if _dropped else '(none)',
            )
        except Exception as exc:
            logger.error(
                'Schema v24: canonical reset FAILED (%s). Application '
                'may show stale non-canonical columns; investigate and '
                're-run by bumping schema version manually.',
                exc, exc_info=True,
            )
            raise

    # ── Post-migration: verify critical indexes exist ─────────────────
    # idx_cases_unique may be missing if migration v4 failed due to
    # pre-existing duplicates. Re-attempt creation on every startup
    # so the protection is restored once the user deduplicates.
    # Uses rebuild_unique_index() which reads dynamic column names from
    # column_meta_db, ensuring the index matches the current role assignments.
    idx_row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='index' AND name='idx_cases_unique'"
    ).fetchone()
    if idx_row is None:
        logger.warning('initialize: idx_cases_unique missing — attempting to create')
        rebuild_unique_index()
    else:
        # Auto-migrate old index that used COALESCE(...,'') — this caused
        # rows with empty essentials to collide. The new form uses NULLIF
        # so each NULL is distinct. Rebuild once on startup if needed.
        existing_sql = idx_row[0] or ''
        _is_legacy_coalesce = (
            'COALESCE' in existing_sql.upper()
            and 'NULLIF' not in existing_sql.upper()
        )
        # v16: also rebuild if the index does not yet include the scope
        # column — pre-v16 indexes would prevent the same trademark from
        # existing in both workspaces.
        # F-20: query PRAGMA index_info so a user column whose name
        # contains the substring "scope" (e.g. "horoscope") cannot
        # falsely satisfy this check via substring matching.
        try:
            _info = conn.execute(
                "PRAGMA index_info('idx_cases_unique')"
            ).fetchall()
            _index_cols = [r[2] for r in _info]
            _missing_scope = 'scope' not in _index_cols
        except Exception:
            _missing_scope = 'scope' not in existing_sql.lower()
        # Batch 02 / Snake.md 2.4+2.10: also rebuild whenever the index
        # is missing the partial WHERE clause so upgraded DBs converge
        # on the new shape. The check is source-text based because
        # sqlite_master.sql is the authoritative representation and
        # PRAGMA index_info does not expose WHERE predicates.
        _missing_partial_where = (
            'deleted_at' not in existing_sql.lower()
            and any(
                r[1] == 'deleted_at'
                for r in conn.execute('PRAGMA table_info(cases)').fetchall()
            )
        )
        if _is_legacy_coalesce or _missing_scope or _missing_partial_where:
            logger.info(
                'initialize: rebuilding idx_cases_unique '
                '(legacy_coalesce=%s, missing_scope=%s, missing_partial_where=%s)',
                _is_legacy_coalesce, _missing_scope, _missing_partial_where,
            )
            rebuild_unique_index()

    # Advance schema version only if the cases table exists — a proxy for
    # "critical migrations succeeded".  If a migration catastrophically failed
    # (e.g. v9 table recreation), leaving user_version at the old value forces
    # the migration to re-run on next startup instead of silently skipping it.
    critical_ok = conn.execute(
        "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='cases'"
    ).fetchone()[0] > 0
    if critical_ok:
        # G-3: post-migration normalizations are gated on the cases table
        # actually existing — otherwise a fresh install or a half-failed
        # migration would emit a misleading "no such table" error.

        # Normalize legacy "no info" / "n/a" sentinels stored in the deadline
        # column. They were imported by an older version of the validator and
        # now spam the log on every read. Convert them to a proper N/A state
        # (deadline=NULL, exp_date_is_na=1) once on startup.
        try:
            from modules import column_meta_db as _cmdb_norm
            _dl = _safe_col(_cmdb_norm.get_essential_mapping().get('deadline', 'exp_date'))
            _sentinels = (
                'no info', 'no information', 'no data', 'no date',
                'n/a', 'n.a', 'n.a.', 'none', 'null', 'nil',
                'tbd', 'tba', 'pending', 'unknown', 'unspecified',
                'not available', 'not applicable', 'not specified', 'not set',
                '-', '—', '–', '.', '..', '...',
                'لا يوجد', 'لايوجد', 'غير محدد', 'غير معروف', 'لا معلومات',
            )
            _placeholders = ','.join('?' * len(_sentinels))
            cur = conn.execute(
                f'UPDATE cases SET "{_dl}" = NULL, exp_date_is_na = 1 '
                f'WHERE "{_dl}" IS NOT NULL '
                f'  AND LOWER(TRIM("{_dl}")) IN ({_placeholders})',
                _sentinels,
            )
            if cur.rowcount:
                conn.commit()
                logger.info(
                    'initialize: normalized %d sentinel deadline value(s) to N/A',
                    cur.rowcount,
                )
        except Exception as exc:
            logger.warning('initialize: deadline sentinel normalization failed: %s', exc)

        # Normalize legacy Arabic 'changed_by' values left over from an older
        # version of the code whose default was 'المستخدم'. The current
        # default is 'User'; mixing both confuses the history window.
        try:
            cur = conn.execute(
                "UPDATE history_log SET changed_by = 'User' WHERE changed_by = 'المستخدم'"
            )
            if cur.rowcount:
                conn.commit()
                logger.info(
                    'initialize: normalized %d legacy changed_by values to "User"',
                    cur.rowcount,
                )
        except Exception as exc:
            logger.warning('initialize: changed_by normalization failed: %s', exc)

        # PRAGMA does not support parameterized queries — f-string is the only option.
        # Explicit int() cast + range assertion guard against future misuse.
        _safe_version = int(CURRENT_SCHEMA_VERSION)
        assert 0 < _safe_version < 1000, f'Invalid schema version: {_safe_version}'
        conn.execute(f'PRAGMA user_version = {_safe_version}')
    else:
        logger.error(
            'initialize: critical table "cases" missing after migration — '
            'user_version NOT advanced (will retry on next startup)'
        )
    conn.commit()

    # Detect FTS5 availability for this session
    global _fts_available
    row = conn.execute(
        "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='cases_fts'"
    ).fetchone()
    _fts_available = (row[0] > 0)
    logger.debug('initialize: FTS5 trigram search %s', 'available' if _fts_available else 'not available — using LIKE')

    # Reconcile dynamic indexes and FTS triggers with current essential role
    # mappings on every startup. Initial creation and migrations use hardcoded
    # column names; this ensures they always match the current column_meta state.
    if critical_ok:
        try:
            rebuild_dynamic_indexes()
        except Exception as exc:
            logger.warning('initialize: dynamic index rebuild failed: %s', exc)


def _create_all_tables(conn: sqlite3.Connection) -> None:
    """Creates all tables (6) and indexes (5) — version one.

    Uses executescript to execute all commands in a single batch.
    IF NOT EXISTS protects against errors when restarting after a partial failure.
    """
    conn.executescript('''
        -- ══════════════════════════════════════════════
        -- Table 1: status_types — case status types
        -- Must be created before cases due to FOREIGN KEY
        -- ══════════════════════════════════════════════
        -- F-004 fix: COLLATE NOCASE matches v14 migration target schema.
        CREATE TABLE IF NOT EXISTS status_types (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            name         TEXT UNIQUE NOT NULL COLLATE NOCASE,
            color_hex    TEXT DEFAULT '#AAAAAA',
            is_monitored INTEGER DEFAULT 1,
            sort_order   INTEGER DEFAULT 99,
            created_at   DATETIME DEFAULT CURRENT_TIMESTAMP
        );

        -- ══════════════════════════════════════════════
        -- Table 2: cases — trademark registry records
        -- ══════════════════════════════════════════════
        CREATE TABLE IF NOT EXISTS cases (
            id                      INTEGER PRIMARY KEY AUTOINCREMENT,
            continent               TEXT,
            country                 TEXT,
            registration_office     TEXT,
            mark_text               TEXT,
            logo                    TEXT,
            classes                 TEXT,
            no_of_tm_reg_per_class  TEXT,
            app_no                  TEXT,
            transaction_type        TEXT,
            app_date                DATE,
            reg_date                DATE,
            reg_no                  TEXT,
            exp_date                DATE,
            exp_date_is_na          INTEGER DEFAULT 0,
            owner_name              TEXT,
            status_id               INTEGER REFERENCES status_types(id),
            comments_observations   TEXT,
            receipts_certificates   TEXT,
            ip_office_extract       TEXT,
            last_notified           DATE,
            notified_today          INTEGER DEFAULT 0,
            created_at              DATETIME DEFAULT CURRENT_TIMESTAMP,
            version                 INTEGER DEFAULT 1,
            scope                   TEXT NOT NULL DEFAULT 'trademarks',
            -- Patch 1 (#20): soft-delete timestamp. NULL = live row.
            deleted_at              TIMESTAMP
        );

        -- ══════════════════════════════════════════════
        -- Table 3: app_settings — settings
        -- ══════════════════════════════════════════════
        CREATE TABLE IF NOT EXISTS app_settings (
            key        TEXT PRIMARY KEY,
            value      TEXT NOT NULL,
            label      TEXT,
            category   TEXT,
            input_type TEXT
        );

        -- ══════════════════════════════════════════════
        -- Table 4: notification_log — notification log
        -- ══════════════════════════════════════════════
        CREATE TABLE IF NOT EXISTS notification_log (
            id      INTEGER PRIMARY KEY AUTOINCREMENT,
            case_id INTEGER REFERENCES cases(id) ON DELETE SET NULL,
            sent_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            action  TEXT CHECK(action IN ('ok', 'viewed_details')) NOT NULL
        );

        -- ══════════════════════════════════════════════
        -- Table 5: history_log — edit log (Audit Log)
        -- ══════════════════════════════════════════════
        -- Batch 02 / Snake.md 2.7: ``case_id_snapshot`` is a denormalised
        -- copy of ``case_id`` set at insert time. Unlike ``case_id`` it
        -- is NEVER NULLed by the ``ON DELETE SET NULL`` cascade, so
        -- ``get_by_case`` can still find audit rows for a case that was
        -- hard-deleted by the 30-day purge. Legal-deadline audit trails
        -- must survive purge.
        CREATE TABLE IF NOT EXISTS history_log (
            id                INTEGER PRIMARY KEY AUTOINCREMENT,
            case_id           INTEGER REFERENCES cases(id) ON DELETE SET NULL,
            case_id_snapshot  INTEGER,
            changed_by        TEXT DEFAULT 'User',
            field_name        TEXT,
            old_value         TEXT,
            new_value         TEXT,
            change_type       TEXT CHECK(change_type IN ('UPDATE', 'INSERT', 'DELETE', 'IMPORT')) NOT NULL,
            changed_at        DATETIME DEFAULT CURRENT_TIMESTAMP
        );

        -- ══════════════════════════════════════════════
        -- Table 6: column_mappings — Excel column mapping
        -- ══════════════════════════════════════════════
        CREATE TABLE IF NOT EXISTS column_mappings (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            excel_column TEXT NOT NULL UNIQUE,
            app_field    TEXT NOT NULL
        );

        -- ══════════════════════════════════════════════
        -- Table 7a: notification_dead_letter (Batch 07 / Snake.md 6.6)
        -- ══════════════════════════════════════════════
        -- Case ids whose notification failed to deliver (queue full,
        -- mark-and-rollback failed). Hydrated into logic._dead_letter
        -- at startup; drained by the next successful cycle.
        CREATE TABLE IF NOT EXISTS notification_dead_letter (
            case_id   INTEGER PRIMARY KEY,
            added_at  DATETIME DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS idx_dead_letter_added_at
            ON notification_dead_letter(added_at);

        -- ══════════════════════════════════════════════
        -- Table 7: column_meta — dynamic column metadata (v17 scope-aware)
        -- ══════════════════════════════════════════════
        -- Each scope (trademarks/law) gets its own visible column set
        -- via independent rows; the same physical column in cases can
        -- be exposed under different display names per workspace.
        -- column_name is no longer a PRIMARY KEY because the same name
        -- (e.g. ``mark_text``) is intentionally registered for both
        -- scopes pointing to the shared physical column.
        CREATE TABLE IF NOT EXISTS column_meta (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            scope         TEXT NOT NULL DEFAULT 'trademarks',
            column_name   TEXT NOT NULL,
            display_name  TEXT NOT NULL,
            column_type   TEXT DEFAULT 'text',
            essential_role TEXT,
            sort_order    INTEGER DEFAULT 999,
            is_visible    INTEGER DEFAULT 1,
            created_at    DATETIME DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(scope, column_name)
        );

        -- ══════════════════════════════════════════════
        -- Indexes — Batch 02 / Snake.md 2.14: fresh installs now get
        -- every index the migrations would add (v15 notify_pending,
        -- v16 scope, v20 deleted_at, v21 history_case_snapshot) so
        -- fresh-install shape matches upgraded shape exactly.
        -- ══════════════════════════════════════════════
        CREATE INDEX IF NOT EXISTS idx_exp_date          ON cases(exp_date);
        CREATE INDEX IF NOT EXISTS idx_status_id         ON cases(status_id);
        CREATE INDEX IF NOT EXISTS idx_cases_na_only      ON cases(id) WHERE exp_date_is_na = 1;
        CREATE INDEX IF NOT EXISTS idx_cases_status_deadline ON cases(status_id, exp_date);
        CREATE INDEX IF NOT EXISTS idx_notification_date ON notification_log(sent_at);
        CREATE INDEX IF NOT EXISTS idx_notification_case ON notification_log(case_id);
        -- F-006 fix: composite index matches v14 migration target schema.
        CREATE INDEX IF NOT EXISTS idx_history_case_date ON history_log(case_id, changed_at DESC);
        CREATE INDEX IF NOT EXISTS idx_history_changed_at ON history_log(changed_at);
        CREATE INDEX IF NOT EXISTS idx_history_type_date ON history_log(change_type, changed_at DESC);
        -- Batch 02 / Snake.md 2.7: index the denormalised snapshot column
        -- so ``get_by_case`` can find audit rows after hard-delete.
        CREATE INDEX IF NOT EXISTS idx_history_case_snapshot
            ON history_log(case_id_snapshot, changed_at DESC);
        -- v15: partial index on pending notifications.
        CREATE INDEX IF NOT EXISTS idx_cases_notify_pending
            ON cases(exp_date) WHERE notified_today = 0;
        -- v16: scope column index.
        CREATE INDEX IF NOT EXISTS idx_cases_scope ON cases(scope);
        -- v20: partial index on soft-delete timestamp.
        CREATE INDEX IF NOT EXISTS idx_cases_deleted_at
            ON cases(deleted_at) WHERE deleted_at IS NOT NULL;
        -- Batch 02 / Snake.md 2.4+2.10: PARTIAL unique index. Tombstones
        -- are excluded from uniqueness so a user can re-create the same
        -- trademark after soft-deleting the original (Undo remains safe
        -- because a live+tombstone pair sharing an identity means the
        -- tombstone was restored into a newly-duplicate state — see the
        -- 2.4 finding for the Restore-after-create error path, which is
        -- now the ONLY time IntegrityError can reasonably fire here).
        CREATE UNIQUE INDEX IF NOT EXISTS idx_cases_unique
            ON cases(scope,
                     NULLIF(LOWER(TRIM(mark_text)), ''),
                     NULLIF(LOWER(TRIM(app_no)), ''),
                     NULLIF(LOWER(TRIM(country)), ''))
            WHERE deleted_at IS NULL;
        -- v17: partial unique index now scoped — each workspace can
        -- assign its own essential roles independently.
        CREATE UNIQUE INDEX IF NOT EXISTS idx_column_meta_role
            ON column_meta(scope, essential_role) WHERE essential_role IS NOT NULL;
    ''')


def is_fts_error(exc: Exception) -> bool:
    """Returns True if the exception is FTS5-related.

    Checks for explicit 'fts5' or 'cases_fts' mention in the error message,
    or 'SQL logic error' combined with trigger/FTS indicators when FTS5 is enabled.
    This avoids masking unrelated SQL errors as FTS issues.

    Used by fts_retry() for FTS error recovery (rebuild + retry).
    """
    msg = str(exc).lower()
    if 'fts5' in msg or 'fts_content' in msg or 'cases_fts' in msg:
        return True
    if _fts_available and 'sql logic error' in msg:
        if any(t in msg for t in ('cases_fts', 'cases_fts_ai', 'cases_fts_ad', 'cases_fts_au')):
            return True
    return False


def fts_retry(operation, conn, context: str, *,
              on_rollback=None, max_retries: int = 1):
    """Execute an operation with FTS error recovery: rollback → rebuild → retry once.

    Centralizes the FTS5 trigger failure recovery pattern (CF-01) that was
    previously duplicated across cases_db.py and import_writer.py.

    Args:
        operation: Callable that performs the DB operation. Called with no args.
                   Must return its result (e.g. cursor, count).
        conn: The DB connection — used for rollback on failure.
        context: Log context string (e.g. 'insert_case', 'delete_cases_batch').
        on_rollback: Optional callable invoked after rollback (e.g. to restore
                     cache state). Called on both initial failure and retry failure.

    Returns:
        The return value of operation().

    Raises:
        The original exception if it's not FTS-related.
        The retry exception if the retry also fails.
    """
    attempts = 0
    while True:
        try:
            return operation()
        except sqlite3.OperationalError as exc:
            conn.rollback()
            if on_rollback:
                on_rollback()
            if not is_fts_error(exc):
                raise
            attempts += 1
            if attempts > max_retries:
                logger.error(
                    '%s: FTS5 retry budget (%d) exhausted — giving up: %s',
                    context, max_retries, exc,
                )
                raise
            logger.warning(
                '%s: FTS5 trigger failed (attempt %d/%d) — rebuilding index and retrying: %s',
                context, attempts, max_retries, exc,
            )
            rebuild_fts_index()
            # F-007 audit fix: surface FTS degradation so the UI can show
            # a non-blocking warning. Follows the same pattern used by
            # close_all() when WAL checkpoint fails.
            try:
                from utils import event_bus
                from utils.setting_keys import Events
                event_bus.publish(Events.DB_HEALTH_DEGRADED, {
                    'reason': 'fts_index_rebuilt',
                    'context': context,
                    'error': str(exc),
                })
            except Exception:
                pass  # event bus may be unavailable during early init


def _get_essential_mapping_safe() -> dict[str, str]:
    """Get essential role → column_name mapping, with safe fallbacks.

    Used by rebuild functions that must not fail even if column_meta_db
    is unavailable (e.g. during early initialization).
    """
    try:
        from modules import column_meta_db
        return column_meta_db.get_essential_mapping()
    except Exception:
        logger.debug('_get_essential_mapping_safe: column_meta_db unavailable', exc_info=True)
        return {}


def _has_cases_column(conn, col_name: str) -> bool:
    """Check if a column exists in the cases table."""
    cols = {r[1] for r in conn.execute('PRAGMA table_info(cases)').fetchall()}
    return col_name in cols


def rebuild_fts_index() -> None:
    """Rebuild the FTS5 index from the cases table using dynamic columns.

    Uses essential role mappings to determine which columns to index.
    Falls back to original column names if mappings are unavailable.
    Handles owner_name dynamically — uses empty string if column is missing.

    Safe to call at any time — uses DELETE + re-INSERT within the FTS table.
    Does not modify the cases table itself.
    """
    if not _fts_available:
        return

    mapping = _get_essential_mapping_safe()
    tm_col = _safe_col(mapping.get('trademark_name', 'mark_text'))
    app_col = _safe_col(mapping.get('app_no', 'app_no'))

    # BUG-01 FIX: initialize conn before the try so the except handler can
    # safely check it. If get_connection() raises (DB locked/corrupt/shutting
    # down), the previous code would raise UnboundLocalError from conn.rollback()
    # which masked the original failure and broke the fts_retry contract.
    conn = None
    try:
        conn = get_connection()
        # owner_name may not exist if the user created a fresh DB with custom columns
        owner_expr = "COALESCE(owner_name,'')" if _has_cases_column(conn, 'owner_name') else "''"
        # DB-01 FIX (2026-04-17): exclude soft-deleted rows from the FTS
        # rebuild. The cases_fts_au trigger correctly filters tombstones
        # (Batch 02 / 2.11) but every rebuild re-injected them,
        # inflating the FTS and causing search results to show then
        # be filtered out by the outer ``cases.deleted_at IS NULL``
        # join — users saw fewer rows than the FTS claimed.
        _has_deleted = _has_cases_column(conn, 'deleted_at')
        where_clause = ' WHERE deleted_at IS NULL' if _has_deleted else ''
        conn.execute('BEGIN IMMEDIATE')
        conn.execute('DELETE FROM cases_fts')
        conn.execute(
            f'INSERT INTO cases_fts(rowid, mark_text, app_no, owner_name) '
            f'SELECT id, COALESCE("{tm_col}",\'\'), '
            f'COALESCE("{app_col}",\'\'), '
            f'{owner_expr} FROM cases{where_clause}'
        )
        conn.commit()
        logger.info('rebuild_fts_index: FTS5 index re-populated (tm=%s, app=%s)', tm_col, app_col)
    except Exception as exc:
        if conn is not None:
            try:
                conn.rollback()
            except Exception:
                pass
        logger.warning('rebuild_fts_index: failed: %s', exc)


def rebuild_fts_triggers() -> None:
    """Rebuild FTS5 triggers to use current essential role columns.

    Drops and recreates INSERT/DELETE/UPDATE triggers on the cases table
    so that FTS content tracks the correct dynamic columns.
    Handles owner_name dynamically — uses empty string if column is missing.
    Also repopulates the FTS index after trigger rebuild.

    Safe to call when essential roles change.
    No-op if FTS5 is not available.
    """
    if not _fts_available:
        return

    mapping = _get_essential_mapping_safe()
    tm_col = _safe_col(mapping.get('trademark_name', 'mark_text'))
    app_col = _safe_col(mapping.get('app_no', 'app_no'))

    # BUG-05 FIX: the previous implementation DROPped the 3 triggers first
    # then CREATEd them, each statement in SQLite autocommit mode. If any
    # CREATE failed (bad column mapping, reserved keyword, disk hiccup),
    # the DROPs were already permanent — leaving the DB with NO FTS
    # triggers and silent drift between cases and cases_fts. We now wrap
    # the DROP+CREATE swap in atomic_ddl_transaction so the whole block
    # is all-or-nothing; rebuild_fts_index() stays OUTSIDE the txn
    # because it opens its own BEGIN IMMEDIATE (nested BEGIN errors in
    # SQLite).
    conn = None
    try:
        conn = get_connection()
        has_owner = _has_cases_column(conn, 'owner_name')
        owner_new = "COALESCE(new.owner_name,'')" if has_owner else "''"

        with atomic_ddl_transaction(conn):
            conn.execute('DROP TRIGGER IF EXISTS cases_fts_ai')
            conn.execute('DROP TRIGGER IF EXISTS cases_fts_ad')
            conn.execute('DROP TRIGGER IF EXISTS cases_fts_au')

            conn.execute(
                f'CREATE TRIGGER cases_fts_ai AFTER INSERT ON cases BEGIN '
                f'INSERT INTO cases_fts(rowid, mark_text, app_no, owner_name) '
                f'VALUES (new.id, COALESCE(new."{tm_col}",\'\'), '
                f'COALESCE(new."{app_col}",\'\'), '
                f'{owner_new}); END'
            )

            conn.execute(
                'CREATE TRIGGER cases_fts_ad AFTER DELETE ON cases BEGIN '
                'DELETE FROM cases_fts WHERE rowid = old.id; END'
            )

            # Batch 02 / Snake.md 2.11: soft-deleted rows must DROP OUT
            # of FTS rather than re-enter on the UPDATE that flipped
            # deleted_at from NULL → timestamp. Without the conditional
            # re-insert, every soft-delete repopulates FTS for the
            # tombstone; search then returns false-positive rowids that
            # the outer ``WHERE cases.deleted_at IS NULL`` filter has to
            # discard. At 100k+ rows this bloats the FTS table
            # needlessly. On undelete (UPDATE that flips deleted_at back
            # to NULL) the row correctly re-enters FTS.
            conn.execute(
                f'CREATE TRIGGER cases_fts_au AFTER UPDATE ON cases BEGIN '
                f'DELETE FROM cases_fts WHERE rowid = old.id; '
                f'INSERT INTO cases_fts(rowid, mark_text, app_no, owner_name) '
                f'SELECT new.id, COALESCE(new."{tm_col}",\'\'), '
                f'COALESCE(new."{app_col}",\'\'), '
                f'{owner_new} '
                f'WHERE new.deleted_at IS NULL; END'
            )
        # atomic_ddl_transaction has COMMITed on clean exit or ROLLed BACK
        # on exception. If we reach this line, the swap is complete.
        logger.info(
            'rebuild_fts_triggers: triggers rebuilt (tm=%s, app=%s)',
            tm_col, app_col,
        )
    except Exception as exc:
        logger.error(
            'rebuild_fts_triggers: FAILED — original triggers preserved by '
            'atomic DDL rollback: %s', exc,
        )

    # Repopulate FTS index OUTSIDE the atomic_ddl_transaction so we do not
    # nest BEGIN IMMEDIATE blocks. Runs whether the trigger swap succeeded
    # or not: on success the index needs to match the new column sources;
    # on failure the old triggers are still intact and the rebuild still
    # keeps current data searchable. rebuild_fts_index swallows its own
    # errors and logs a warning (see BUG-01 fix for conn-init guard).
    rebuild_fts_index()


def rebuild_unique_index() -> None:
    """Rebuild idx_cases_unique based on current essential role columns.

    Drops the old unique index and creates a new one using the DB columns
    that currently serve the trademark_name, app_no, and country roles.

    Safe to call when essential roles change.
    Logs a warning if duplicates prevent index creation.
    """
    mapping = _get_essential_mapping_safe()
    tm_col = _safe_col(mapping.get('trademark_name', 'mark_text'))
    app_col = _safe_col(mapping.get('app_no', 'app_no'))
    country_col = _safe_col(mapping.get('country', 'country'))

    # F-002: wrap the entire DROP+CREATE swap inside an atomic DDL
    # transaction so a crash between DROP and CREATE cannot leave the
    # database without uniqueness protection. The temp index is still
    # built first to surface IntegrityError BEFORE we touch the live
    # index, but the swap itself is now all-or-nothing.
    conn = get_connection()
    _has_scope = any(
        r[1] == 'scope'
        for r in conn.execute('PRAGMA table_info(cases)').fetchall()
    )

    # Batch 02 / Snake.md 2.4+2.10: the partial WHERE clause excludes
    # tombstones from uniqueness. A user can re-create the same mark
    # after soft-deleting the original (previously impossible for 30
    # days). We also tolerate very old DBs lacking ``deleted_at``
    # (pre-v20) by falling back to a non-partial index for them.
    _has_deleted_at = any(
        r[1] == 'deleted_at'
        for r in conn.execute('PRAGMA table_info(cases)').fetchall()
    )
    _partial_clause = ' WHERE deleted_at IS NULL' if _has_deleted_at else ''

    def _build_index_sql(name: str) -> str:
        # NULLIF(...,'') turns empty strings into NULL. SQLite treats each
        # NULL as distinct in unique indexes, so any row with an empty
        # essential field is unique to itself — matches the validator rule
        # in import_validator._make_key (rows with any empty essential are
        # never grouped as duplicates).
        # The "scope" column is part of the index from v16 onward so the
        # same trademark/app/country combo can coexist in BOTH workspaces
        # without colliding. We tolerate older DBs lacking the column by
        # falling back to the 3-column form.
        if _has_scope:
            return (
                f'CREATE UNIQUE INDEX {name} '
                f'ON cases(scope, '
                f'NULLIF(LOWER(TRIM("{tm_col}")), \'\'), '
                f"NULLIF(LOWER(TRIM(\"{app_col}\")), ''), "
                f"NULLIF(LOWER(TRIM(\"{country_col}\")), ''))"
                f'{_partial_clause}'
            )
        return (
            f'CREATE UNIQUE INDEX {name} '
            f'ON cases(NULLIF(LOWER(TRIM("{tm_col}")), \'\'), '
            f"NULLIF(LOWER(TRIM(\"{app_col}\")), ''), "
            f"NULLIF(LOWER(TRIM(\"{country_col}\")), ''))"
            f'{_partial_clause}'
        )

    try:
        with atomic_ddl_transaction(conn):
            # Drop any leftover temp index from a prior failed run.
            conn.execute('DROP INDEX IF EXISTS idx_cases_unique_tmp')
            # Build the temp index first — if duplicates exist this raises
            # IntegrityError and the surrounding transaction rolls back,
            # leaving the live idx_cases_unique untouched.
            conn.execute(_build_index_sql('idx_cases_unique_tmp'))
            # Temp index succeeded → swap atomically inside the same txn.
            conn.execute('DROP INDEX IF EXISTS idx_cases_unique')
            conn.execute('DROP INDEX idx_cases_unique_tmp')
            conn.execute(_build_index_sql('idx_cases_unique'))
        logger.info(
            'rebuild_unique_index: index rebuilt (tm=%s, app=%s, country=%s)',
            tm_col, app_col, country_col,
        )
    except sqlite3.IntegrityError:
        # Rollback already happened inside the context manager — old
        # index survives intact.
        logger.warning(
            'rebuild_unique_index: duplicates exist — old index preserved. '
            'Please review and remove duplicates.'
        )
    except Exception as exc:
        logger.warning('rebuild_unique_index: failed: %s', exc)


def _rebuild_deadline_index() -> None:
    """Rebuild the deadline performance index based on current essential role.

    Ensures idx_exp_date always points to the column serving the deadline role,
    even after role reassignment.
    """
    mapping = _get_essential_mapping_safe()
    dl_col = _safe_col(mapping.get('deadline', 'exp_date'))
    try:
        conn = get_connection()
        conn.execute('DROP INDEX IF EXISTS idx_exp_date')
        conn.execute(f'CREATE INDEX idx_exp_date ON cases("{dl_col}")')
        conn.commit()
        logger.info('_rebuild_deadline_index: index rebuilt on %s', dl_col)
    except Exception as exc:
        logger.warning('_rebuild_deadline_index: failed: %s', exc)


def _rebuild_composite_status_deadline_index() -> None:
    """Rebuild composite index for status_id + deadline filtered queries."""
    mapping = _get_essential_mapping_safe()
    dl_col = _safe_col(mapping.get('deadline', 'exp_date'))
    try:
        conn = get_connection()
        conn.execute('DROP INDEX IF EXISTS idx_cases_status_deadline')
        conn.execute(
            f'CREATE INDEX idx_cases_status_deadline ON cases(status_id, "{dl_col}")'
        )
        conn.commit()
        logger.info('_rebuild_composite_status_deadline_index: index rebuilt (status_id, %s)', dl_col)
    except Exception as exc:
        logger.warning('_rebuild_composite_status_deadline_index: failed: %s', exc)


def rebuild_dynamic_indexes() -> None:
    """Rebuild all dynamic indexes (unique index + FTS triggers + deadline indexes).

    Called when essential role assignments change to ensure all DB-level
    structures reflect the current column mappings.
    """
    # Invalidate column_meta cache to ensure we read fresh data from the
    # current DB connection (important when DB path changes, e.g. in tests).
    try:
        from modules import column_meta_db
        column_meta_db._invalidate_cache()
    except Exception:
        pass
    rebuild_unique_index()
    rebuild_fts_triggers()
    _rebuild_deadline_index()
    _rebuild_composite_status_deadline_index()


def optimize_database() -> None:
    """Run PRAGMA optimize and VACUUM to maintain database health.

    PRAGMA optimize analyzes table statistics and updates them when beneficial.
    VACUUM reclaims space from deleted rows (import → delete cycles cause
    monotonic file growth without it).

    Safe to call periodically (SQLite no-ops if stats are already up to date).
    Called from scheduler.py on a weekly basis.

    Does not raise — optimization failure is non-critical and only logged.
    """
    try:
        conn = get_connection()
        conn.execute('PRAGMA optimize')
        logger.info('optimize_database: PRAGMA optimize completed')
    except Exception as exc:
        logger.warning('optimize_database: PRAGMA optimize failed: %s', exc)

    # VACUUM requires no open transaction and acquires an exclusive lock.
    # Use a dedicated short-lived connection to avoid conflicts with
    # thread-local connections that may have pending implicit transactions.
    # F-23: skip VACUUM if shutdown is in progress so the dedicated
    # connection cannot survive past close_all() and race os._exit /
    # WAL checkpoint. Also register the connection in _all_connections
    # for the duration of the VACUUM so an out-of-band shutdown will
    # close it cleanly.
    if _is_shutting_down:
        logger.info('optimize_database: VACUUM skipped — shutdown in progress')
        return
    # F-21 fix (2026-04-19): the legacy code opened a raw sqlite3.connect()
    # WITHOUT registering it in ``_all_connections``. The F-23 comment
    # above PROMISED the registration ("register the connection in
    # _all_connections for the duration of the VACUUM so an out-of-band
    # shutdown will close it cleanly") but the implementation never did
    # it. Result: a shutdown firing mid-VACUUM had to rely on the daemon
    # OS-level kill instead of a clean close, leaving WAL un-truncated
    # and the next launch potentially in the auto-recovery dialog.
    #
    # The fix: wrap the raw connection in ``_ConnectionWrapper`` (so it
    # supports weakref and integrates with close_all's WeakSet semantics
    # if a future refactor moves to weak tracking), register under the
    # module ``_lock`` for the duration of VACUUM, and unregister in the
    # finally before close. We deliberately do NOT apply the standard
    # PRAGMA discipline (foreign_keys=ON, synchronous=NORMAL, etc.) on
    # this connection — VACUUM is a structural operation that doesn't
    # exercise those settings; adding them would only widen the surface
    # for transient errors at no benefit.
    _vac_wrapper: _ConnectionWrapper | None = None
    try:
        _raw_vac = sqlite3.connect(str(_db_path or DB_PATH), timeout=60)
        _vac_wrapper = _ConnectionWrapper(_raw_vac)
        with _lock:
            _all_connections.add(_vac_wrapper)
        try:
            _raw_vac.execute('PRAGMA journal_mode=WAL')
            _raw_vac.execute('VACUUM')
            logger.info('optimize_database: VACUUM completed')
        finally:
            with _lock:
                _all_connections.discard(_vac_wrapper)
            try:
                _raw_vac.close()
            except Exception as close_exc:
                # close_all may have already closed it during a concurrent
                # shutdown — that's the very race this fix addresses.
                logger.debug(
                    'optimize_database: VACUUM connection close raised '
                    '(likely already closed by close_all): %s', close_exc,
                )
    except Exception as exc:
        # Belt-and-braces: ensure the wrapper is unregistered even if the
        # outer try raised before the inner finally ran (e.g. mkdir/connect
        # failure before _all_connections.add could complete is impossible
        # by ordering, but a future refactor could change that).
        if _vac_wrapper is not None:
            with _lock:
                _all_connections.discard(_vac_wrapper)
        logger.warning('optimize_database: VACUUM failed: %s', exc)