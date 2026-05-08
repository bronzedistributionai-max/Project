"""utils/change_listener.py
============================================================================
Client-side long-poll thread that subscribes to the server's /changes
endpoint and republishes server-fired events on the client's local
event_bus (R3-1).

Behavior:
    - Spawns a daemon QThread that loops on GET /changes?since=<seq>&timeout=30
    - On a change-set: marshals to the Qt main thread and republishes the
      events on the local event_bus, so existing UI subscriptions
      (e.g. main_window's table refresh) work unchanged.
    - On full_resync=true: publishes Events.FORCE_RESYNC.
    - R5-8: never started in server mode.
    - R9-2: subscribes to RPC_DISABLED → stop / RPC_ENABLED → restart.

Round 3 / Step 32 scope: plain Python thread driving requests directly
through the api_client session. The QThread/QMetaObject marshalling is
deferred to Round 8 (UI integration). For now we publish through
event_bus.publish, which already marshals cross-thread (audit fix F-01).
"""

from __future__ import annotations

import logging
import threading
from typing import Any

logger = logging.getLogger(__name__)

_thread: threading.Thread | None = None
_stop_flag = threading.Event()
_paused_flag = threading.Event()
_last_seq: int = 0
# Batch 06 / Snake.md 3.10: record the server epoch so we can detect
# a server restart that reset the change_log seq. Mismatch → force
# full_resync and reset our ``_last_seq``.
_last_epoch: str | None = None
_lock = threading.Lock()

# Batch 06 / Snake.md 3.13: escalate log level on sustained failure so
# a silent misconfiguration surfaces at WARNING after three bad polls
# instead of living forever at DEBUG.
_CONSECUTIVE_FAILURE_WARN_AT: int = 3
_consecutive_failures: int = 0

# CL-5 fix (2026-04-20): generation token for the active listener.
# Every successful start() increments this counter and captures the
# new value as the spawned thread's "my_token". The thread checks
# ``_listener_token == my_token`` at the top of every loop iteration
# AND immediately after the blocking ``poll_changes`` HTTP call
# returns. If a stop()/start() cycle happened while the thread was
# blocked, ``_listener_token`` advances → the stale thread sees a
# mismatch and exits BEFORE publishing data that the new (current)
# listener has already fetched or will fetch — preventing the
# duplicate-listener / duplicate-event scenario where ``_stop_flag``
# alone was insufficient because ``start()`` clears it before the
# old thread can observe it.
_listener_token: int = 0

# CL-6 fix (2026-04-20): one-shot guard for the RPC pause/resume
# event_bus subscriptions. ``_wire_rpc_state_events`` was previously
# called on every ``start()``; combined with event_bus's lack of
# subscribe-time deduplication (see EB-4 in event_bus audit), each
# stop→start cycle appended a duplicate subscriber. The handlers
# (_on_rpc_disabled / _on_rpc_enabled) are idempotent so functional
# impact was zero, but the subscriber list grew unboundedly. This
# flag pins the wire-up to a single execution per process lifetime.
_rpc_events_wired: bool = False


def _is_client_mode() -> bool:
    try:
        from utils import app_config
        return app_config.exists() and app_config.role() == "client"
    except Exception:
        return False


def start() -> None:
    """R5-8: only starts in client mode. Idempotent."""
    global _thread, _listener_token
    if _thread is not None and _thread.is_alive():
        return
    if not _is_client_mode():
        logger.debug("change_listener: not in client mode, skipping start")
        return
    # CL-5 fix (2026-04-20): bump the token BEFORE clearing _stop_flag
    # so any thread that a previous start() spawned — and that is
    # currently blocked inside ``api_client.poll_changes`` — observes
    # the mismatch when its HTTP returns and exits without publishing.
    # Read of _listener_token is a single atomic int op in CPython, so
    # no lock is required for the worker thread to observe the bump.
    _listener_token += 1
    my_token = _listener_token
    _stop_flag.clear()
    _paused_flag.clear()
    _wire_rpc_state_events()
    _thread = threading.Thread(
        target=_loop, args=(my_token,),
        name="rpc-change-listener", daemon=True,
    )
    _thread.start()
    logger.info("change_listener started")


def stop() -> None:
    global _thread
    _stop_flag.set()
    if _thread is not None:
        _thread.join(timeout=2.0)
    _thread = None
    logger.info("change_listener stopped")


def is_running() -> bool:
    return _thread is not None and _thread.is_alive() and not _stop_flag.is_set()


def get_last_seq() -> int:
    with _lock:
        return _last_seq


def _on_rpc_disabled(_=None) -> None:
    """F-006: pause the long-poll loop on RPC disable (version mismatch)."""
    _paused_flag.set()


def _on_rpc_enabled(_=None) -> None:
    """F-006: resume the long-poll loop on RPC re-enable."""
    _paused_flag.clear()


def _wire_rpc_state_events() -> None:
    """R9-2: pause when RPC is disabled (version mismatch), resume on RPC_ENABLED.

    F-006: previously this used lambdas which event_bus.subscribe rejects
    with ValueError. The bare-except below silently swallowed the error
    and the change_listener kept polling /changes against a server it
    had been told to stop talking to. Module-level functions fix the
    weakref-vs-temporary-callable problem and make the subscription
    actually take effect.

    CL-6 fix (2026-04-20): one-shot guard. event_bus.subscribe does NOT
    deduplicate (see EB-4 in event_bus audit), and start() is called
    once per process at app launch. If start() is ever called again
    (rare — would require an external API caller, not the current
    pause/resume path), the previous code re-subscribed both handlers,
    growing the subscriber list each time. The handlers are
    idempotent so functional impact was zero, but the leak grew the
    event_bus state unboundedly across stop→start cycles. The flag
    pins wire-up to ONCE per process — subscriptions persist for the
    life of the process which is correct (the handlers only react to
    pause/resume events that may fire any time).
    """
    global _rpc_events_wired
    if _rpc_events_wired:
        return
    _rpc_events_wired = True
    from utils import event_bus
    from utils.setting_keys import Events
    event_bus.subscribe(Events.RPC_DISABLED, _on_rpc_disabled)
    event_bus.subscribe(Events.RPC_ENABLED, _on_rpc_enabled)


def _loop(my_token: int) -> None:
    global _last_seq, _last_epoch, _consecutive_failures
    while not _stop_flag.is_set():
        # CL-5 fix (2026-04-20): if a stop()/start() cycle happened
        # while we were blocked, _listener_token has advanced. Exit
        # before doing more work — the new thread is the current
        # owner. _stop_flag may have been re-cleared by start() so
        # checking it alone is insufficient; the token tells us
        # "you are no longer the active listener" regardless.
        if _listener_token != my_token:
            break
        # Batch 06 / Snake.md 3.13: ``Event.wait`` exits immediately on
        # ``stop()`` so shutdown takes <50ms instead of waiting for
        # the next idle sleep.
        if _paused_flag.is_set():
            if _stop_flag.wait(0.5):
                break
            continue
        try:
            from modules import api_client
            from utils.exceptions import AuthenticationError
            if not api_client.is_dispatch_enabled():
                if _stop_flag.wait(0.5):
                    break
                continue
            if not api_client.is_configured():
                if _stop_flag.wait(2.0):
                    break
                continue
            since = _last_seq
            body = api_client.poll_changes(since=since, timeout=30)
            # CL-5 fix (2026-04-20): re-check immediately after the
            # blocking HTTP returns. Without this, an old thread that
            # was inside poll_changes during a stop()/start() cycle
            # would proceed to update _last_seq AND publish all the
            # changes it received — racing the new thread that is now
            # the rightful owner. With this check, a stale thread
            # discards the response (the new thread will refetch from
            # the up-to-date _last_seq) and exits cleanly.
            if _stop_flag.is_set() or _listener_token != my_token:
                break
            # Success — reset the failure counter.
            _consecutive_failures = 0
            # Batch 06 / Snake.md 3.10: epoch-change detection. Server
            # restart between two polls reissues fresh seq numbers; our
            # cached ``_last_seq`` is stale. Force a full resync and
            # reset to seq 0 so the next poll gets everything.
            srv_epoch = body.get("epoch")
            # CLI-16 FIX (2026-04-17): only act on epoch mismatch when
            # the server ACTIVELY reports a different epoch. A missing
            # epoch field (older server, transient blip) must NOT
            # overwrite the last-known good value — otherwise a
            # rolling-upgrade scenario (epoch=A → epoch missing →
            # epoch=A) causes spurious full-resyncs.
            # Additionally, update seq + epoch together under _lock so
            # a concurrent reader never sees a stale epoch paired with
            # the new seq or vice versa.
            new_seq = int(body.get("seq", since))
            with _lock:
                if srv_epoch and _last_epoch and srv_epoch != _last_epoch:
                    logger.warning(
                        'change_listener: server epoch changed (%s -> %s) — '
                        'forcing full resync',
                        _last_epoch, srv_epoch,
                    )
                    _last_seq = 0
                    _last_epoch = srv_epoch
                    # Defer the publish until AFTER releasing the lock
                    # to avoid running subscriber code with the lock
                    # held (event_bus.publish might marshal to the GUI
                    # thread and can take arbitrary time).
                    _do_full_resync = True
                else:
                    if srv_epoch:
                        _last_epoch = srv_epoch
                    _last_seq = new_seq
                    _do_full_resync = False
            if _do_full_resync:
                _publish_force_resync()
                continue
            if body.get("full_resync"):
                _publish_force_resync()
                continue
            for change in body.get("changes", []):
                _republish_change(change)
        except AuthenticationError as exc:
            # Batch 06 / Snake.md 3.13: auth failures are permanent —
            # retrying the same bad token forever leaks signal (which
            # IP is polling?) to any network observer AND burns the
            # server's rate-limiter budget. Stop the loop.
            logger.error(
                'change_listener: authentication failed (%s) — '
                'stopping poll loop. Re-configure the token via '
                'Settings / First-run wizard.', exc,
            )
            _stop_flag.set()
            break
        except Exception as exc:
            _consecutive_failures += 1
            if _consecutive_failures >= _CONSECUTIVE_FAILURE_WARN_AT:
                logger.warning(
                    "change_listener: poll error #%d: %s",
                    _consecutive_failures, exc,
                )
            else:
                logger.debug("change_listener: poll error: %s", exc)
            # Brief pause to avoid hot-spinning when the server is down.
            if _stop_flag.wait(2.0):
                break


def _republish_change(change: dict[str, Any]) -> None:
    try:
        from utils import event_bus
        kind = change.get("kind")
        if kind:
            event_bus.publish(kind, change.get("payload"))
    except Exception as exc:
        logger.debug("change_listener: republish %s failed: %s", change.get("kind"), exc)


def _publish_force_resync() -> None:
    try:
        from utils import event_bus
        from utils.setting_keys import Events
        event_bus.publish(Events.FORCE_RESYNC)
    except Exception as exc:
        logger.debug("change_listener: FORCE_RESYNC publish failed: %s", exc)
