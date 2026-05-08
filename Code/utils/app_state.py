"""Manages shared application state between main.py and child windows.

Solves three architectural problems:
    1. Circular imports: an intermediate file that imports nothing and is imported by all.
    2. Multiple windows: counter instead of boolean to track the number of open windows.
    3. Thread safety: Lock protects the counter from race conditions.

Usage:
    - base_window.__init__() → pause_notifications()
    - base_window._on_close() → resume_notifications()
    - main.py._drain_queue() → is_notifications_paused()
    - import_window._run_in_thread() → set_import_active(True/False)
    - main.py._quit_app() → is_import_active()
"""

import logging
import threading
from contextlib import contextmanager

_lock = threading.RLock()  # F-17: RLock for safe re-entry from callbacks
_pause_count: int = 0
_import_active: bool = False
# G-10: optional canceller registered by the running import worker so the
# shutdown path can signal cooperative cancellation instead of just yanking
# the database out from under the worker.
_import_canceller = None  # Callable[[], None] | None

# v16: active workspace scope. All scoped DB queries read this. Persisted in
# app_settings under SystemKeys.ACTIVE_SCOPE so it survives restarts.
_active_scope: str = 'trademarks'

# R7-1: per-request scope ContextVar — set by the FastAPI middleware on
# every RPC call from the X-Caller-Scope header. get_active_scope() prefers
# the contextvar over the singleton, so all data-layer fallback paths
# (cases_db._resolve_scope, column_meta_db._resolve_scope, import_writer.write)
# automatically pick up the right scope per request. This is the structural
# fix that supersedes F-2 (the SCOPE_AWARE_FUNCTIONS whitelist becomes
# defense-in-depth instead of the only protection).
from contextvars import ContextVar as _ContextVar
_current_scope_cv: _ContextVar[str | None] = _ContextVar(
    'current_scope', default=None
)


def set_current_scope(scope: str | None):
    """Set the per-request scope contextvar. Returns a token for reset()."""
    return _current_scope_cv.set(scope)


def reset_current_scope(token) -> None:
    _current_scope_cv.reset(token)


# Issues 001 / 002 / 008 FIX (2026-04-18): the ``_scope_frozen`` flag and
# its three accessors (``freeze_active_scope``, ``unfreeze_active_scope``,
# ``is_scope_frozen``) were removed. The flag was originally the R6-6
# server-mode defense that made ``set_active_scope`` a hard no-op so the
# server operator's UI tab clicks could not poison the singleton that
# data-layer fallback paths might read while serving an RPC for a
# different client. F-012 later removed that no-op from
# ``set_active_scope`` because the ContextVar-based isolation
# (``_current_scope_cv`` below, consulted FIRST by ``get_active_scope``)
# already covers every RPC path, and the no-op was visually freezing the
# server PC's own UI tabs. After F-012 the flag, its setters, and the
# launcher calls to them were no-ops — dead code that future reviewers
# could easily mistake for an active defense. They are gone. The true
# isolation is ``_current_scope_cv``; see the ``get_active_scope``
# docstring for the definitive story.

logger = logging.getLogger(__name__)


def pause_notifications() -> None:
    """Increments the pause counter by 1.

    Called when a child window opens (from base_window.__init__ if pause_notifications=True).
    Protected by threading.Lock to ensure thread safety.
    """
    global _pause_count
    with _lock:
        _pause_count += 1


def resume_notifications() -> None:
    """Decrements the pause counter by 1 (does not go below zero).

    Called when a child window closes (from base_window._on_close if _should_pause=True).
    The max(0, ...) guard prevents negative values in case resume is called twice
    (e.g. when an exception during destroy causes _on_close to be called twice).
    """
    global _pause_count
    with _lock:
        if _pause_count == 0:
            logger.warning('resume_notifications: counter already 0 — mismatched pause/resume call')
        _pause_count = max(0, _pause_count - 1)


def is_notifications_paused() -> bool:
    """True if at least one child window is open.

    Called from main.py._drain_queue() every second to determine whether
    the notification_queue should be read and notifications displayed.
    """
    with _lock:
        return _pause_count > 0


def pause_count() -> int:
    """Batch 07 / Snake.md 6.13: diagnostic accessor for the pause counter.

    Exposed so a health-check or support dialog can spot a leaked
    pause — the counter should return to zero once every open window
    has closed. A persistently non-zero count (with no open windows)
    indicates a window's ``__init__`` raised between the
    ``pause_notifications`` call and the window registering its
    ``_on_close`` handler. ``BaseWindow`` now wraps ``__init__`` in
    a try/except that releases on failure; this accessor makes the
    remaining invariant observable.
    """
    with _lock:
        return _pause_count


def set_import_active(active: bool) -> None:
    """Set or clear the import-in-progress flag.

    ⚠️ For new code, prefer try_acquire_import_slot() / release_import_slot()
    which provide an atomic test-and-set instead of a separate read+write.
    This function is retained for backward compatibility with the existing
    QThread.run() callsites that always set/clear the flag unconditionally.

    Called from import_window._run_in_thread():
        - True  when the background import thread starts.
        - False in the thread's finally block (always clears on completion or error).
    Protected by _lock for thread safety.
    """
    global _import_active
    with _lock:
        _import_active = active


def try_acquire_import_slot() -> bool:
    """Atomically claim the single import slot.

    Returns True if no import was running and the slot is now claimed
    by the caller. Returns False if another import already holds it.

    Use this BEFORE starting an import worker, to prevent the
    test-and-set race that exists when callers do
    ``if not is_import_active(): set_import_active(True)`` — the two
    calls each take the lock individually, so two threads can both
    observe ``False`` and both proceed to start an import.

    Pair with release_import_slot() in a finally block.
    """
    global _import_active
    with _lock:
        if _import_active:
            return False
        _import_active = True
        return True


def release_import_slot() -> None:
    """Release a slot previously claimed by try_acquire_import_slot().

    Idempotent: calling it when no import is active is a no-op (logged
    at debug only) so an over-eager finally block cannot raise.
    """
    global _import_active
    with _lock:
        if not _import_active:
            logger.debug('release_import_slot: slot already free — ignoring')
            return
        _import_active = False


def is_import_active() -> bool:
    """True if an Excel import thread is currently running.

    Called from main.py._quit_app() to decide whether to show a
    confirmation dialog before closing the application.
    """
    with _lock:
        return _import_active


def get_active_scope() -> str:
    """Return the currently active workspace scope ('trademarks' or 'law').

    R7-1: prefer the per-request contextvar over the singleton. On the
    server, every RPC request sets this contextvar from the
    X-Caller-Scope header; the singleton is meaningless under R6-6
    (set_active_scope is a no-op when frozen). On clients and standalone
    mode the contextvar is unset and the singleton is the source of truth.
    """
    cv = _current_scope_cv.get()
    if cv is not None:
        return cv
    with _lock:
        return _active_scope


def set_active_scope(scope: str, *, persist: bool = True, publish: bool = True) -> None:
    """Switch the active workspace scope.

    Args:
        scope: 'trademarks' or 'law' (validated).
        persist: When True, write to app_settings so it survives restarts.
        publish: When True, fire ACTIVE_SCOPE_CHANGED on the event_bus so
                 the UI can refresh the table and stats. Set False during
                 boot to avoid waking listeners that aren't ready yet.

    F-012: the original R6-6 freeze made this function a hard no-op in
    server mode to prevent the server PC's UI tab clicks from poisoning
    the singleton that RPC handlers might read while serving a different
    client. That over-corrected: every RPC request sets its own scope
    via ``_current_scope_cv`` (set by rpc_app._dispatch_sync from the
    X-Caller-Scope header), and ``get_active_scope`` already reads the
    ContextVar BEFORE the singleton. So the ContextVar fully isolates
    RPC paths from whatever the singleton holds — the singleton is
    meaningful ONLY for the local server-PC UI thread, where there is
    no per-request ContextVar. Letting the local UI update its own
    singleton is therefore safe AND necessary, because otherwise the
    workspace tabs are visually frozen on the server PC.

    Issues 001/002/008 (2026-04-18): the former ``_scope_frozen`` flag
    and its setters were removed entirely. They were already dead
    after F-012; the accessors survived only as a reviewer-trap. The
    ContextVar isolation above is the sole and sufficient defense.
    """
    from modules.database import VALID_SCOPES
    if scope not in VALID_SCOPES:
        raise ValueError(f'unknown scope: {scope!r}')
    global _active_scope
    with _lock:
        if _active_scope == scope:
            return
        _active_scope = scope
    if persist:
        try:
            from modules import settings_db
            from utils.setting_keys import SystemKeys
            # Use ``upsert`` instead of ``set_value`` so the call works
            # even on databases that pre-date the addition of
            # ``ACTIVE_SCOPE`` to ``insert_defaults``. Older installs do
            # not have the row yet (insert_defaults uses INSERT OR
            # IGNORE and only runs once), and ``set_value`` would raise
            # "key not found" on every workspace switch — flooding the
            # log and silently dropping the persisted value.
            settings_db.upsert(SystemKeys.ACTIVE_SCOPE, scope)
        except Exception as exc:
            logger.warning('set_active_scope: failed to persist: %s', exc)
    if publish:
        try:
            from utils import event_bus
            from utils.setting_keys import Events
            event_bus.publish(Events.ACTIVE_SCOPE_CHANGED, {'scope': scope})
        except Exception as exc:
            logger.debug('set_active_scope: event publish failed: %s', exc)


def load_active_scope_from_settings() -> None:
    """Restore the active scope from app_settings during boot.

    Called once from main._setup_services after the DB is ready. Falls back
    to the default scope if the setting is missing or invalid.
    """
    try:
        from modules import settings_db
        from modules.database import VALID_SCOPES, DEFAULT_SCOPE
        from utils.setting_keys import SystemKeys
        raw = settings_db.get(SystemKeys.ACTIVE_SCOPE)
        scope = raw if raw in VALID_SCOPES else DEFAULT_SCOPE
        global _active_scope
        with _lock:
            _active_scope = scope
        logger.info('load_active_scope_from_settings: active scope = %s', scope)
    except Exception as exc:
        logger.warning('load_active_scope_from_settings failed: %s', exc)


def register_import_canceller(fn) -> None:
    """G-10: register a callable invoked by signal_import_cancel().

    Called by the import window when it starts a write worker. The callable
    should set the cancel_event the worker watches. Pass None to clear.
    """
    global _import_canceller
    with _lock:
        _import_canceller = fn


def signal_import_cancel() -> bool:
    """Invoke the registered import canceller, if any.

    Returns True if a canceller was registered and invoked, False otherwise.
    Used by main._quit_app() so closing the app actually cancels a running
    import instead of silently tearing the DB out from under it.
    """
    with _lock:
        fn = _import_canceller
    if fn is None:
        return False
    try:
        fn()
        return True
    except Exception as exc:
        logger.error('signal_import_cancel: canceller raised: %s', exc)
        return False


def wait_for_import_idle(timeout_seconds: float) -> bool:
    """Spin-wait until is_import_active() becomes False, up to timeout.

    Returns True if the slot became free within the timeout, False otherwise.
    Used during shutdown after signal_import_cancel().
    """
    import time
    deadline = time.monotonic() + timeout_seconds
    # F-18: pump the Qt event loop while waiting so worker-thread
    # finished_err.emit / finished_ok.emit signals queued via
    # QueuedConnection can actually be processed and flip
    # is_import_active() to False. Without processEvents() the GUI
    # thread blocks for the full timeout on every shutdown that
    # caught an active import. processEvents is best-effort: if Qt
    # is not available (early-stage tests) we fall back to sleep.
    try:
        from PyQt6.QtCore import QCoreApplication
        _app = QCoreApplication.instance()
    except Exception:
        _app = None
    while time.monotonic() < deadline:
        if not is_import_active():
            return True
        if _app is not None:
            try:
                _app.processEvents()
            except Exception:
                pass
        time.sleep(0.05)
    return not is_import_active()


@contextmanager
def import_slot():
    """F-04: Context manager that guarantees release of the import slot.

    Replaces the manual try/finally pattern around try_acquire_import_slot()
    + release_import_slot(). If acquisition fails, raises RuntimeError so the
    caller cannot proceed accidentally. If the slot was acquired, the
    finally block always releases it — even if an exception escapes the
    body before the worker registers its own teardown.

    Usage::

        with app_state.import_slot():
            run_import(...)
    """
    if not try_acquire_import_slot():
        raise RuntimeError('import already in progress')
    try:
        yield
    finally:
        release_import_slot()