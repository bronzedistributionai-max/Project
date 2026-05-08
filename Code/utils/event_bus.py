"""Pub/Sub event system — the sole communication channel between all application components.

Ensures every callback is executed on the main thread via QTimer.singleShot(0) to protect
Qt widgets from access by other threads. Uses WeakMethod to prevent memory leaks
when windows are closed.

Usage:
    event_bus.set_root(root)                                    # once
    event_bus.subscribe(Events.SETTINGS_CHANGED, self.handler)  # subscribe
    event_bus.publish(Events.SETTINGS_CHANGED)                  # publish
    event_bus.unsubscribe(Events.SETTINGS_CHANGED, self.handler)# unsubscribe
"""

import threading
import weakref
import logging
from typing import Any, Callable

from PyQt6.QtCore import QObject, QMetaObject, Qt, Q_ARG, pyqtSlot
from PyQt6.QtWidgets import QWidget

logger = logging.getLogger(__name__)

_root: QWidget | None = None
_subscribers: dict[str, list] = {}
_lock = threading.RLock()  # RLock: allows reentrant acquire (e.g. callback that unsubscribes during publish)


# F-01: main-thread marshaller. publish() may be called from any thread
# (APScheduler workers, import worker, history_db failure path). The
# marshaller is a QObject that LIVES on the main (GUI) thread; routing
# dispatches through it via QueuedConnection guarantees the callback runs
# on the main thread even when the caller is a worker. Without this,
# calling QTimer.singleShot from a non-owning thread is undefined in Qt
# and silently drops the callback.
class _MainThreadMarshaller(QObject):
    @pyqtSlot(object, object)
    def _dispatch(self, callback, data) -> None:  # runs on main thread
        _safe_dispatch(callback, data)


_marshaller: '_MainThreadMarshaller | None' = None

# Batch 07 / Snake.md 6.12: one-shot warning latch so the fallback
# path (publish before set_root OR after shutdown) doesn't spam logs
# if it's being hit repeatedly from a worker thread. First occurrence
# is enough to surface the class of bug.
_off_thread_fallback_warned: bool = False


def set_root(root: QWidget) -> None:
    """Sets the root window for scheduling callbacks on the main thread.

    Called once from main.py after creating the QMainWindow root.

    Args:
        root: the main application window (QMainWindow).

    Raises:
        RuntimeError: if root is None — prevents silent failure where
                      publish() falls back to direct calls in production.
    """
    if root is None:
        raise RuntimeError(
            'event_bus.set_root() called with None — '
            'pass a valid QWidget root after creating it.'
        )
    global _root, _marshaller
    _root = root
    # F-01: create the marshaller parented to root so it lives on the
    # GUI thread. Any worker-thread publish() will then use
    # QMetaObject.invokeMethod with QueuedConnection to hop to this
    # thread before dispatching the callback.
    _marshaller = _MainThreadMarshaller(root)
    # Batch 07 / Snake.md 6.11: pin the marshaller to the GUI thread
    # explicitly + assert that ``set_root`` itself was called from
    # there. The previous code inherited thread affinity from
    # ``root``, which broke silently if a test or future refactor
    # ever constructed the root off-thread. Now it's a loud failure
    # at startup rather than a mysterious "callbacks never fire" bug.
    try:
        from PyQt6.QtWidgets import QApplication
        app = QApplication.instance()
        if app is not None:
            gui_thread = app.thread()
            if _marshaller.thread() is not gui_thread:
                # Parented to root but somehow not on the GUI thread —
                # move it explicitly. This can only happen if root
                # itself was constructed off-thread.
                _marshaller.moveToThread(gui_thread)
            import threading as _thr_mod
            # Warn if set_root is called OFF the GUI thread; this is
            # not fatal but strongly suggests a startup bug.
            if _thr_mod.current_thread() is not _thr_mod.main_thread():
                logger.warning(
                    'event_bus.set_root: called from non-main thread (%s). '
                    'Marshaller thread affinity may be wrong.',
                    _thr_mod.current_thread().name,
                )
    except Exception as exc:
        # QApplication not yet created (test harness) — benign.
        logger.debug('event_bus.set_root: thread affinity check skipped: %s', exc)
    # F-003: assert the invariant that the QTimer fallback branch in
    # publish() relies on. The two should always be set together — if
    # they ever diverge it is a programmer bug, not a defensive case
    # the fallback should silently swallow.
    assert _marshaller is not None, 'marshaller must be set together with root'


def _make_ref(callback: Callable) -> weakref.ref:
    """Creates a WeakMethod for bound methods, or weakref.ref for regular functions.

    WeakMethod prevents memory leaks: when an object is deleted (e.g. a window closes),
    the reference dies automatically and is cleaned up on the next publish().

    Args:
        callback: the function or bound method to store.

    Returns:
        weak reference to the callback.
    """
    if hasattr(callback, '__self__'):
        return weakref.WeakMethod(callback)
    return weakref.ref(callback)


def subscribe(event: str, callback: Callable) -> None:
    """Subscribes to an event — callback is called on publish.

    WARNING: Do NOT pass lambdas or local closures — they will be immediately
    garbage-collected because event_bus stores weak references. Use a bound
    method or a module-level function instead. If you must use a lambda, store
    a strong reference to it on the owning object (e.g., self._my_callback = lambda: ...).

    Args:
        event: event name (from Events in setting_keys.py).
        callback: function that accepts one parameter (data).
    """
    # Guard: lambdas and local closures die immediately with weakref.
    # Reject them outright to prevent silent subscription loss.
    if hasattr(callback, '__name__') and callback.__name__ == '<lambda>':
        raise ValueError(
            f'event_bus.subscribe: lambda passed for event={event!r} — '
            f'weak reference will be garbage-collected immediately. '
            f'Use a bound method or store a strong reference instead.'
        )
    # F-004: nested (local) functions die when the enclosing scope exits.
    # We CANNOT hard-reject here because legitimate callers (notably the
    # test suite and any caller that explicitly stashes the callable in
    # its own frame for the lifetime of a synchronous operation) keep a
    # strong reference in their own frame. Logging at WARNING (not the
    # historical DEBUG) makes the smell visible in production logs so a
    # repeat of F-004 (silently dropped subscribers) is caught quickly.
    # The structural fix lives at the call sites: any caller whose
    # owning frame outlives the subscription MUST keep its own strong
    # ref to the callable (see rpc_app._change_log_handlers for the
    # canonical pattern).
    _qn = getattr(callback, '__qualname__', '') or ''
    if '<locals>' in _qn and not hasattr(callback, '__self__'):
        logger.warning(
            'event_bus.subscribe: local function %r passed for event=%r — '
            'weakref will be garbage-collected when the enclosing scope '
            'exits. The caller MUST keep a strong reference to the '
            'callable for as long as the subscription should remain '
            'active. Bound methods on long-lived owners are preferred. '
            '(F-004)',
            _qn, event,
        )
    # ─────────────────────────────────────────────────────────────────
    # EVT-02 FIX (2026-04-17): bound methods on instances of a
    # locally-defined class also have ``<locals>`` in their qualname
    # (``Outer._maker.<locals>.Inner.on_event``) and pass the
    # ``__self__`` guard above because they are bound. They are still
    # vulnerable to the same lifetime trap: the Inner class is GC'd
    # when Outer._maker returns unless the caller keeps a reference,
    # and the bound method (a fresh object at each attribute access)
    # cannot be held alive by the WeakMethod alone. Raise a SECOND
    # warning that specifically names this pattern so F-004-class
    # bugs are caught even when the hint above is silenced by the
    # presence of ``__self__``.
    # ─────────────────────────────────────────────────────────────────
    if hasattr(callback, '__self__') and '<locals>' in _qn:
        _owner = callback.__self__
        _owner_qn = getattr(type(_owner), '__qualname__', '') or ''
        if '<locals>' in _owner_qn:
            logger.warning(
                'event_bus.subscribe: bound method of a LOCAL class '
                '%r passed for event=%r — the owning instance will be '
                'garbage-collected when the defining frame exits unless '
                'the caller keeps a strong ref to it. Prefer module- or '
                'class-level owners for long-lived subscriptions. (EVT-02)',
                _qn, event,
            )
    with _lock:
        _subscribers.setdefault(event, []).append(_make_ref(callback))


def unsubscribe(event: str, callback: Callable) -> None:
    """Unsubscribes a callback from an event.

    Compares bound methods via __self__ and __func__ directly because
    bound method objects are temporary (cb1 is cb2 = False even if same source).
    Also cleans up any dead references it encounters.

    Args:
        event: event name.
        callback: the callback to unsubscribe.
    """
    with _lock:
        if event not in _subscribers:
            return

        is_bound = hasattr(callback, '__self__')

        def _matches(ref):
            cb = ref()
            if cb is None:
                return True  # dead reference — remove it
            if is_bound and hasattr(cb, '__self__'):
                return (cb.__self__ is callback.__self__
                        and cb.__func__ is callback.__func__)
            return cb is callback

        _subscribers[event] = [r for r in _subscribers[event] if not _matches(r)]


def unsubscribe_all(owner_callbacks: list) -> None:
    """Unsubscribes a full list of (event, callback) pairs — for cleanup when a window closes.

    Called from BaseWindow._on_close() to ensure no subscriptions remain
    for a deleted window.

    Args:
        owner_callbacks: list of tuples [(event, callback), ...].
    """
    for event, callback in owner_callbacks:
        unsubscribe(event, callback)


def _safe_dispatch(callback: Callable, data: Any) -> None:
    """Invoke a callback with a destroyed-widget guard.

    If the callback is a bound method on a QWidget that has been
    destroyed between QTimer.singleShot(0) scheduling and actual execution,
    calling it would raise RuntimeError. This guard checks isVisible()
    first and silently skips dead widgets.

    For non-QWidget owners (e.g. module-level functions, plain objects),
    the callback is invoked directly without any guard.
    """
    try:
        owner = getattr(callback, '__self__', None)
        if owner is not None and isinstance(owner, QWidget):
            try:
                # Accessing any property on a deleted C++ QWidget raises RuntimeError
                owner.isVisible()
            except RuntimeError:
                return  # C++ object deleted — skip callback
        callback(data)
    except Exception:
        logger.error('event_bus callback failed', exc_info=True)


def publish(event: str, data: Any = None) -> None:
    """Publishes an event — calls all subscribers.

    If root is set → schedules via QTimer.singleShot(0) on the main thread.
    If root is not set (tests/early initialization) → direct call.
    Cleans up dead references automatically (lazy cleanup).

    Uses _safe_dispatch() to guard against RuntimeError when a subscriber's
    owning widget is destroyed between scheduling and execution.

    Ordering contract:
        Subscribers are dispatched via QTimer.singleShot(0) which queues them
        in FIFO order within the Qt event loop. Back-to-back publish() calls
        will have their subscribers executed in the order they were published.
        However, if a subscriber itself calls publish() synchronously, the
        inner event's subscribers are interleaved after the outer event's
        remaining subscribers. This is the expected Qt event loop behavior.

    Args:
        event: event name.
        data: optional data passed to subscribers (default None).
    """
    with _lock:
        refs = list(_subscribers.get(event, []))  # shallow copy — critical!

    alive = []

    for ref in refs:
        callback = ref()
        if callback is None:
            continue  # dead reference — skip it
        alive.append(ref)

        if _root is not None:
            # F-01: route through the main-thread marshaller via a queued
            # connection so worker-thread publishes are safely hopped to
            # the GUI thread. Calling QTimer.singleShot from a non-owning
            # thread is undefined in Qt and silently drops the callback.
            #
            # analysis/003 (2026-04-18): the previous code kept a
            # ``QTimer.singleShot`` fallback for the case ``_marshaller is
            # None``. ``set_root`` already asserts the two are paired, so
            # the fallback was unreachable in normal flow — but if any
            # future refactor cleared ``_marshaller`` while leaving
            # ``_root`` set, that fallback would silently invoke the
            # Qt-undefined off-thread ``QTimer.singleShot`` and drop the
            # callback. Replaced with a CRITICAL log + skip so the
            # invariant violation is loud instead of silent.
            if _marshaller is None:
                logger.critical(
                    'event_bus.publish: _root is set but _marshaller is None — '
                    'set_root invariant violated; event %r DROPPED.',
                    event,
                )
                continue
            try:
                QMetaObject.invokeMethod(
                    _marshaller,
                    '_dispatch',
                    Qt.ConnectionType.QueuedConnection,
                    Q_ARG(object, callback),
                    Q_ARG(object, data),
                )
            except Exception:
                # F-003: dispatch fails when Qt is being torn down (the
                # GUI thread has stopped processing events). The previous
                # behavior was log-and-swallow, which silently dropped
                # shutdown-critical events such as DB_HEALTH_DEGRADED
                # published from database.close_all. Mirror that file's
                # stderr fallback so the failure is visible even after
                # the logger is gone, and surface the event name + a
                # short payload preview for diagnostics.
                logger.error(
                    'event_bus.publish: dispatch failed for event=%s — '
                    'application may be shutting down',
                    event, exc_info=True,
                )
                try:
                    import sys as _sys
                    _preview = repr(data)
                    if len(_preview) > 200:
                        _preview = _preview[:200] + '…'
                    print(
                        f'event_bus.publish DROPPED event={event!r} '
                        f'payload={_preview}',
                        file=_sys.stderr,
                    )
                except Exception:
                    pass  # last-resort path; never raise from here
        else:
            # no root — direct call with protection.
            # Batch 07 / Snake.md 6.12: if we take this path off the
            # GUI thread (e.g. a worker published an event before
            # ``set_root`` ran), the subscriber executes on the
            # caller's thread — NOT the GUI thread. Any Qt widget
            # mutation in the callback is undefined. Surface a
            # WARNING the first time per process so the class of bug
            # is visible instead of manifesting as a random crash.
            import threading as _thr_mod
            if _thr_mod.current_thread() is not _thr_mod.main_thread():
                global _off_thread_fallback_warned
                if not _off_thread_fallback_warned:
                    logger.warning(
                        'event_bus.publish: called on thread %s before '
                        'set_root() was wired — callback runs on the '
                        'caller thread. Any Qt widget mutation inside '
                        'the callback is undefined. (Warned once.)',
                        _thr_mod.current_thread().name,
                    )
                    _off_thread_fallback_warned = True
            try:
                callback(data)
            except Exception:
                logger.error(
                    'Error in event callback: event=%s, callback=%s',
                    event, callback, exc_info=True
                )

    # Clean up dead references — only remove dead refs from the current list
    # instead of replacing the entire list, to preserve subscriptions added
    # concurrently during this publish() call.
    if len(alive) != len(refs):
        # F-11: compare the actual weakref objects by identity, not by
        # id(). Python recycles id() slots for short-lived objects, so
        # a concurrently-added subscriber could be falsely matched as
        # "dead". Snapshots in `refs` hold strong references to the
        # weakref objects so `r is x` is stable and correct.
        # Use identity comparison (not id()) because the comment below
        # promises it: `refs` holds strong references for the duration of
        # this function so `r is x` is stable and safe.
        dead_refs = [r for r in refs if all(r is not a for a in alive)]
        if dead_refs:
            with _lock:
                current = _subscribers.get(event, [])
                _subscribers[event] = [
                    r for r in current
                    if not any(r is d for d in dead_refs)
                ]
