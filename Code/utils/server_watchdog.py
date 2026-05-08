"""utils/server_watchdog.py
============================================================================
Periodic GET /health probe (B.1) for client mode.

Behavior:
    - Polls /health every 30s.
    - On 2 consecutive failures: publishes Events.SERVER_UNREACHABLE.
    - On the next successful poll: publishes Events.SERVER_RECONNECTED.
    - On version mismatch (server version != client APP_VERSION):
        publishes Events.VERSION_MISMATCH and Events.RPC_DISABLED (R9-2).
    - When the version aligns again: publishes Events.RPC_ENABLED.
    - Lives on the Qt main thread via QTimer for cheap event-loop integration.

Round 1 scope: timer-based loop + event publication only. The disconnect
banner subscription in main_window and the long-poll change_listener are
in Round 3.
"""

from __future__ import annotations

import logging
import threading
import time

from utils.app_config import APP_VERSION
from utils.setting_keys import Events

logger = logging.getLogger(__name__)

# WDG-01 FIX (2026-04-17): log a structured WARNING when a probe round-
# trip took longer than this many seconds (but still returned 200). A
# slow /health does NOT trigger SERVER_UNREACHABLE — the server is
# reachable, just degraded — but it IS diagnostic of overload, garbage-
# collection pauses, or SMB latency. Exposing the signal lets ops
# correlate user-visible sluggishness with server-side saturation
# without shipping a full metrics stack. The threshold is multiplicative
# over the probe timeout so operators can widen ``watchdog_probe_
# timeout_seconds`` on flaky networks without re-tuning this constant.
_SLOW_RESPONSE_WARN_RATIO: float = 0.6


class ServerWatchdog:
    """Plain-Python watchdog (no Qt dependency) usable from tests + main.

    main.py wraps `tick()` in a QTimer; tests can call `tick()` directly.
    """

    def __init__(
        self,
        *,
        api_client,
        failure_threshold: int = 2,
        poll_interval_seconds: float = 30.0,
        probe_timeout_seconds: float = 5.0,
    ) -> None:
        self._api = api_client
        self._failure_threshold = failure_threshold
        self._interval = poll_interval_seconds
        self._probe_timeout = probe_timeout_seconds
        self._consecutive_failures = 0
        self._is_unreachable = False
        self._is_version_mismatch = False
        self._lock = threading.Lock()

    @property
    def poll_interval_seconds(self) -> float:
        return self._interval

    @property
    def is_unreachable(self) -> bool:
        return self._is_unreachable

    @property
    def is_version_mismatch(self) -> bool:
        return self._is_version_mismatch

    def tick(self) -> None:
        """Run one health probe and emit transition events as appropriate.

        WDG-01 FIX (2026-04-17): measure round-trip latency and log a
        structured WARNING when the server is responding (so NOT
        unreachable) but the response took a significant fraction of
        the probe timeout. Previously the watchdog was binary —
        ``success`` or ``failure`` — which meant a soft hang (server
        responding at 4s every tick with a 5s timeout) was invisible
        until it eventually crossed the timeout line and was reported
        as ``unreachable``. The slow-response WARNING gives operators
        a leading indicator: if they see it accumulating, the server
        is degraded even though the circuit is still "up".
        """
        started = time.monotonic()
        try:
            payload = self._api.health(timeout=self._probe_timeout)
        except Exception as exc:
            logger.debug("watchdog: probe failed: %s", exc)
            self._on_failure()
            return
        elapsed = time.monotonic() - started
        if elapsed > self._probe_timeout * _SLOW_RESPONSE_WARN_RATIO:
            logger.warning(
                'watchdog: /health responded slowly (%.2fs, >%.0f%% of %ss '
                'probe timeout) — server is reachable but degraded. Possible '
                'causes: CPU saturation, SMB contention, full GC pause, long '
                'DB write holding the connection pool.',
                elapsed,
                _SLOW_RESPONSE_WARN_RATIO * 100,
                self._probe_timeout,
            )
        self._on_success(payload)

    def _on_failure(self) -> None:
        with self._lock:
            self._consecutive_failures += 1
            crossed = (
                not self._is_unreachable
                and self._consecutive_failures >= self._failure_threshold
            )
            if crossed:
                self._is_unreachable = True
        if crossed:
            self._publish(Events.SERVER_UNREACHABLE)

    def _on_success(self, payload: dict) -> None:
        with self._lock:
            recovered = self._is_unreachable
            self._consecutive_failures = 0
            self._is_unreachable = False

        if recovered:
            self._publish(Events.SERVER_RECONNECTED)

        # Version-mismatch detection (F-11 / R9-2)
        server_version = payload.get("version")
        mismatch = server_version is not None and server_version != APP_VERSION
        with self._lock:
            was_mismatch = self._is_version_mismatch

        # Transition ordering (hardened): the dispatch flag IS the ground
        # truth that api_client._post_rpc consults on every call. Flip it
        # BEFORE committing the cached ``_is_version_mismatch`` state and
        # BEFORE publishing events so that:
        #   1. Subscribers react to a world where dispatch is already
        #      in the matching state (no UI tries to refresh after
        #      seeing RPC_ENABLED while dispatch is still disabled).
        #   2. If the flip fails, we do NOT commit the transition —
        #      ``_is_version_mismatch`` stays at its previous value, so
        #      the transition re-fires on the next tick and eventually
        #      recovers. Without this, a single transient failure would
        #      leave the client dispatching incompatible payloads for
        #      the rest of the session (silent data-corruption risk
        #      called out in Snake.md 3.14).
        if mismatch and not was_mismatch:
            try:
                self._api.set_dispatch_enabled(False)
            except Exception as exc:
                logger.error(
                    'watchdog: set_dispatch_enabled(False) failed — '
                    'deferring version-mismatch transition to next tick '
                    'so dispatch can be retried (keeps client payloads '
                    'compatible with server until flag actually flips): %s',
                    exc,
                )
                return
            with self._lock:
                self._is_version_mismatch = True
            self._publish(Events.VERSION_MISMATCH, {
                "client": APP_VERSION, "server": server_version,
            })
            self._publish(Events.RPC_DISABLED)
        elif not mismatch and was_mismatch:
            try:
                self._api.set_dispatch_enabled(True)
            except Exception as exc:
                logger.error(
                    'watchdog: set_dispatch_enabled(True) failed — '
                    'deferring recovery transition to next tick: %s', exc,
                )
                return
            with self._lock:
                self._is_version_mismatch = False
            self._publish(Events.RPC_ENABLED)

    def _publish(self, event: str, payload: dict | None = None) -> None:
        try:
            from utils import event_bus
            event_bus.publish(event, payload)
        except Exception as exc:
            # Batch 06 / Snake.md 3.14: raise log level from DEBUG to
            # WARNING. A failed reconnect/disconnect publish means the
            # UI banner is stuck in the wrong state — the only signal
            # the rest of the app has that server state changed.
            # Invisible at DEBUG in production logs.
            logger.warning(
                "watchdog: publish %s failed: %s", event, exc,
            )


# ── Module-level singleton helpers ──────────────────────────────────────
_watchdog: ServerWatchdog | None = None
_qt_timer = None


def start(api_client_module) -> ServerWatchdog:
    """Start the watchdog with a QTimer driving tick().

    Poll interval and probe timeout are pulled from ``app_config.json``
    so operators on flaky LANs can widen them without touching code.
    Defaults preserve the pre-configurable behaviour.

    ════════════════════════════════════════════════════════════════════
    F-05 PRECONDITION (audit follow-up 2026-04-19):
    ════════════════════════════════════════════════════════════════════
    ``QApplication.instance()`` MUST be alive before this call so the
    QTimer can be parented to it (the parent ownership is what
    guarantees deterministic teardown when the event loop exits, even
    if a hard-exit path bypasses ``server_watchdog.stop()``).

    Production guarantee: ``main.py`` creates the QApplication at line
    ~1827 BEFORE invoking ``server_watchdog.start()`` from
    ``_setup_background()`` at line ~1690. This contract holds for the
    .exe + dev-mode entry points.

    Test/headless guarantee: when QApplication is unavailable (pure
    unit tests, CLI scripts, headless smoke checks), the lazy fallback
    creates a parentless QTimer. Such callers MUST tear down the
    watchdog explicitly via ``stop()`` because Qt has no parent-driven
    lifecycle to do it for them.

    If you are adding a NEW non-GUI entry point that calls
    ``server_watchdog.start()``, EITHER bootstrap a QApplication first
    OR commit to calling ``stop()`` in your tear-down path.
    ════════════════════════════════════════════════════════════════════
    """
    global _watchdog, _qt_timer
    if _watchdog is not None:
        return _watchdog
    # Lazy import: ``server_watchdog`` is imported at module load in
    # client-mode main(), which is before app_config.load() has been
    # called in some code paths. Defaults here match the constructor
    # defaults so a missing/corrupt config still yields the legacy
    # behaviour instead of a startup crash.
    try:
        from utils import app_config as _ac
        poll = float(_ac.get("watchdog_poll_interval_seconds", 30.0))
        probe = float(_ac.get("watchdog_probe_timeout_seconds", 5.0))
    except Exception:
        poll = 30.0
        probe = 5.0
    _watchdog = ServerWatchdog(
        api_client=api_client_module,
        poll_interval_seconds=poll,
        probe_timeout_seconds=probe,
    )
    try:
        from PyQt6.QtCore import QTimer
        from PyQt6.QtWidgets import QApplication
        # F-05: parent the timer to the QApplication so Qt destroys it
        # deterministically when the event loop exits, even if a hard-
        # exit path bypassed ``server_watchdog.stop()``. Falls back to a
        # parentless QTimer in unit tests that do not boot a QApplication.
        _qt_app = QApplication.instance()
        # F-05 R3 follow-up (audit 2026-04-19): turn the precondition
        # from documentation-only into a runtime signal. A None
        # QApplication is legitimate in unit tests (and the parentless
        # QTimer fallback is correct for them), but in any other context
        # it indicates a production caller invoked start() out of
        # ordering — silently parenting nothing means a teardown
        # surprise later. The WARNING is one-shot per start() call.
        if _qt_app is None:
            logger.warning(
                'server_watchdog.start: QApplication.instance() is None — '
                'creating an unparented QTimer. This is expected ONLY in '
                'headless/test contexts; production callers MUST initialise '
                'QApplication first AND must call server_watchdog.stop() '
                'explicitly during teardown (no parent-driven cleanup will '
                'fire). See start() docstring PRECONDITION block.'
            )
        _qt_timer = QTimer(_qt_app) if _qt_app is not None else QTimer()
        _qt_timer.timeout.connect(_watchdog.tick)
        _qt_timer.start(int(_watchdog.poll_interval_seconds * 1000))
    except Exception as exc:
        logger.warning("watchdog: QTimer unavailable, falling back to no-op: %s", exc)
    return _watchdog


def stop() -> None:
    global _watchdog, _qt_timer
    if _qt_timer is not None:
        try:
            _qt_timer.stop()
        except Exception:
            pass
    _qt_timer = None
    _watchdog = None
