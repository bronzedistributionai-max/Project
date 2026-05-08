"""``CircuitBreaker`` + 3-state machine + ``CircuitBreakerSnapshot``.

Per `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md §14`
+ `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §17`.

CRITICAL invariants:
- CB-01: state transitions atomic; ``failure_count`` + ``last_failure_time``
  read together under the same lock acquisition.
- Dual-clock (Snake.md 6.18 / Batch 07): use ``time.monotonic()`` for
  elapsed comparisons; ``time.time()`` only for diagnostics. NTP backward
  step doesn't trigger half-open prematurely.
- H-3 atomic snapshot: the ``CircuitBreakerSnapshot`` returned by
  ``snapshot()`` is consistent (state + failure_count + last_failure_monotonic
  read inside one lock).
- Callbacks invoked OUTSIDE the lock — releases lock → invokes user callback.

State machine:
- CLOSED: failures < threshold; pass through.
- OPEN: failures >= threshold; raise ``CircuitOpenError`` immediately.
  After ``recovery_timeout_seconds`` elapsed → HALF_OPEN.
- HALF_OPEN: single (or ``half_open_probe_count``) probe permitted.
  Probe success(es) → CLOSED. Probe failure → back to OPEN.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Literal, TypeVar

from shared_primitives.contracts.errors import CrossCuttingError
from shared_primitives.events.event_names import EventNames

if TYPE_CHECKING:
    from shared_primitives.events.event_publisher import EventPublisher

_LOGGER = logging.getLogger('shared_primitives.reliability.circuit_breaker')

_T = TypeVar('_T')


class BreakerState(StrEnum):
    """Circuit breaker state.

    Source: ``00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md §14``.
    """

    CLOSED = 'CLOSED'
    OPEN = 'OPEN'
    HALF_OPEN = 'HALF_OPEN'


class CircuitOpenError(CrossCuttingError):
    """Raised when a CircuitBreaker in OPEN state rejects a call.

    The breaker rejects without invoking the underlying operation. After
    ``recovery_timeout_seconds`` elapsed since the breaker opened, the next
    invocation triggers a HALF_OPEN probe.

    Source: ``00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §17``.
    """


@dataclass(frozen=True, slots=True)
class CircuitBreakerSettings:
    """Tunable settings for a ``CircuitBreaker``.

    Defaults per Blueprint §17.4.
    """

    failure_threshold: int = 5
    recovery_timeout_seconds: float = 30.0
    half_open_probe_count: int = 1


@dataclass(frozen=True, slots=True)
class CircuitBreakerSnapshot:
    """Atomic snapshot of breaker state (H-3 invariant).

    Read consistently under the breaker lock, then returned outside the lock.
    """

    name: str
    state: BreakerState
    consecutive_failures: int
    half_open_successes: int
    opened_at_monotonic: float | None
    opened_at_wall: float | None  # Diagnostic only — NEVER used for elapsed math.


class CircuitBreaker:
    """Per-operation circuit breaker.

    Source: ``00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §17.1``.
    """

    def __init__(
        self,
        name: str,
        settings: CircuitBreakerSettings | None = None,
        event_publisher: EventPublisher | None = None,
    ) -> None:
        if not name:
            raise ValueError('CircuitBreaker requires a non-empty name')
        self._name = name
        self._settings = settings if settings is not None else CircuitBreakerSettings()
        self._publisher = event_publisher

        # Lock guards every read/write of the state fields below.
        self._lock = threading.RLock()
        self._state: BreakerState = BreakerState.CLOSED
        self._consecutive_failures: int = 0
        self._half_open_successes: int = 0
        self._opened_at_monotonic: float | None = None
        self._opened_at_wall: float | None = None
        # Pending callbacks to invoke OUTSIDE the lock after a transition.
        # Each entry: (event_name, payload_kwargs).

    # ----------------------------------------------------------------- #
    # Public API
    # ----------------------------------------------------------------- #

    @property
    def name(self) -> str:
        return self._name

    def execute(self, operation: Callable[[], _T]) -> _T:
        """Run ``operation`` under the breaker.

        Raises:
            CircuitOpenError: breaker is OPEN and recovery has not elapsed.
            Anything raised by ``operation``: propagated after counters update.
        """
        # ---- 1. Pre-check: enforce OPEN / HALF_OPEN policy ----
        pending_events = self._enter_attempt()

        # Invoke any pending state-transition events OUTSIDE the lock.
        for event_name, payload in pending_events:
            self._safe_publish(event_name, payload)

        # ---- 2. Run operation (outside lock) ----
        try:
            result = operation()
        except Exception:
            # ---- 3a. Record failure ----
            transition_events = self._record_failure()
            for event_name, payload in transition_events:
                self._safe_publish(event_name, payload)
            raise
        else:
            # ---- 3b. Record success ----
            transition_events = self._record_success()
            for event_name, payload in transition_events:
                self._safe_publish(event_name, payload)
            return result

    def state(self) -> BreakerState:
        """Return current state (informational)."""
        with self._lock:
            return self._state

    def snapshot(self) -> CircuitBreakerSnapshot:
        """Return an H-3 atomic snapshot."""
        with self._lock:
            return CircuitBreakerSnapshot(
                name=self._name,
                state=self._state,
                consecutive_failures=self._consecutive_failures,
                half_open_successes=self._half_open_successes,
                opened_at_monotonic=self._opened_at_monotonic,
                opened_at_wall=self._opened_at_wall,
            )

    def reset(self) -> None:
        """Manual reset (operator). Forces CLOSED + clears counters.

        Per Blueprint §17.6: emits an admin-action breadcrumb in the log
        plus a state-changed event.
        """
        with self._lock:
            prior = self._state
            self._state = BreakerState.CLOSED
            self._consecutive_failures = 0
            self._half_open_successes = 0
            self._opened_at_monotonic = None
            self._opened_at_wall = None

        _LOGGER.info(
            'circuit_breaker.manual_reset name=%s prior_state=%s',
            self._name,
            prior.value,
        )
        self._safe_publish(
            EventNames.CIRCUIT_BREAKER_CLOSED,
            {'name': self._name},
        )

    # ----------------------------------------------------------------- #
    # Internal state-machine transitions
    # ----------------------------------------------------------------- #

    def _enter_attempt(self) -> list[tuple[str, dict[str, object]]]:
        """Pre-check before invoking the operation.

        Raises ``CircuitOpenError`` when in OPEN with un-elapsed recovery.
        Returns a list of (event_name, payload) tuples to publish OUTSIDE
        the lock.
        """
        events: list[tuple[str, dict[str, object]]] = []
        with self._lock:
            if self._state is BreakerState.CLOSED:
                return events

            if self._state is BreakerState.OPEN:
                # Check elapsed since opened (monotonic).
                opened_at = self._opened_at_monotonic
                if opened_at is None:
                    # Defensive: should be set on transition to OPEN.
                    pass
                else:
                    elapsed = time.monotonic() - opened_at
                    if elapsed >= self._settings.recovery_timeout_seconds:
                        # Transition OPEN → HALF_OPEN.
                        self._state = BreakerState.HALF_OPEN
                        self._half_open_successes = 0
                        events.append(
                            (
                                EventNames.CIRCUIT_BREAKER_HALF_OPEN,
                                {'name': self._name},
                            )
                        )
                        return events
                # Still OPEN — reject.
                raise CircuitOpenError(f'circuit breaker {self._name!r} is OPEN')

            # HALF_OPEN — allow the probe through.
            return events

    def _record_failure(self) -> list[tuple[str, dict[str, object]]]:
        events: list[tuple[str, dict[str, object]]] = []
        with self._lock:
            if self._state is BreakerState.HALF_OPEN:
                # Probe failure → back to OPEN, reset opened_at timer.
                self._state = BreakerState.OPEN
                self._opened_at_monotonic = time.monotonic()
                self._opened_at_wall = time.time()
                self._half_open_successes = 0
                events.append(
                    (
                        EventNames.CIRCUIT_BREAKER_OPENED,
                        {
                            'name': self._name,
                            'prior_state': BreakerState.HALF_OPEN.value,
                            'failure_count': self._consecutive_failures,
                            'threshold': self._settings.failure_threshold,
                        },
                    )
                )
                return events

            # CLOSED — bump counter; check threshold.
            self._consecutive_failures += 1
            if self._consecutive_failures >= self._settings.failure_threshold:
                prior_state = self._state
                self._state = BreakerState.OPEN
                self._opened_at_monotonic = time.monotonic()
                self._opened_at_wall = time.time()
                events.append(
                    (
                        EventNames.CIRCUIT_BREAKER_OPENED,
                        {
                            'name': self._name,
                            'prior_state': prior_state.value,
                            'failure_count': self._consecutive_failures,
                            'threshold': self._settings.failure_threshold,
                        },
                    )
                )
            return events

    def _record_success(self) -> list[tuple[str, dict[str, object]]]:
        events: list[tuple[str, dict[str, object]]] = []
        with self._lock:
            if self._state is BreakerState.HALF_OPEN:
                self._half_open_successes += 1
                if self._half_open_successes >= self._settings.half_open_probe_count:
                    # Probes complete — close the breaker.
                    self._state = BreakerState.CLOSED
                    self._consecutive_failures = 0
                    self._half_open_successes = 0
                    self._opened_at_monotonic = None
                    self._opened_at_wall = None
                    events.append(
                        (
                            EventNames.CIRCUIT_BREAKER_CLOSED,
                            {'name': self._name},
                        )
                    )
                return events

            if self._state is BreakerState.CLOSED:
                # Reset consecutive-failure counter on any success.
                if self._consecutive_failures != 0:
                    self._consecutive_failures = 0
                return events

            # OPEN should never see a success path (operation rejected before
            # invocation) — defensive no-op.
            return events

    # ----------------------------------------------------------------- #
    # Event publishing helper (callbacks-outside-lock invariant)
    # ----------------------------------------------------------------- #

    def _safe_publish(
        self,
        event_name: Literal[
            'circuit_breaker.opened',
            'circuit_breaker.closed',
            'circuit_breaker.half_open',
        ]
        | str,
        payload: dict[str, object],
    ) -> None:
        """Publish a breaker state event if a publisher is wired.

        Always logs (so even without a publisher the transition is observable).
        Failures are swallowed to keep the breaker resilient — operational
        events MUST NEVER affect the breaker's primary flow.
        """
        _LOGGER.info('%s name=%s payload=%s', event_name, self._name, payload)
        if self._publisher is None:
            return
        try:
            self._publisher.publish(event_name=event_name, payload=payload)
        except Exception:
            _LOGGER.exception(
                'circuit_breaker.event_publish_failed name=%s event=%s',
                self._name,
                event_name,
            )
