"""Circuit Breaker with Half-Open — protects the check cycle from repeated failures.

Prevents infinite retries of failing operations via three states:
    - CLOSED: normal state — operations run.
    - OPEN: after max_failures consecutive errors — operations are skipped.
    - HALF-OPEN: after the timeout expires — allows one retry attempt.

Usage:
    breaker = CircuitBreaker(max_failures=5, reset_after_seconds=300)
    breaker.try_reset()       # first: has enough time passed?
    if breaker.is_open:       # second: is it still open?
        return
    try:
        do_work()
        breaker.record_success()
    except Exception:
        breaker.record_failure()
"""

import logging
import threading
import time
from typing import Callable

logger = logging.getLogger(__name__)


class CircuitBreaker:
    """Circuit Breaker with Half-Open — allows one retry attempt after the timeout expires.

    Used in scheduler.py to protect the check cycle. When errors accumulate:
        1. Circuit opens → on_open() is called (e.g. to change the tray icon).
        2. After timeout → try_reset() allows one attempt → on_half_open().
        3. Success → record_success() returns the circuit to CLOSED.
        4. Failure → record_failure() restarts the count.

    Thread safety: all state mutations are protected by a threading.Lock
    to prevent race conditions if called from multiple threads.
    """

    def __init__(self, max_failures: int = 5,
                 reset_after_seconds: int = 300,
                 on_open: Callable[[], None] | None = None,
                 on_half_open: Callable[[], None] | None = None) -> None:
        """
        Args:
            max_failures: number of consecutive errors before opening the circuit.
            reset_after_seconds: wait duration (in seconds) before allowing a Half-Open attempt.
            on_open: callback called once when transitioning to OPEN.
            on_half_open: callback called when transitioning to HALF-OPEN.
        """
        self._lock = threading.Lock()
        self._count: int = 0
        self._max: int = max_failures
        self._reset_after: int = reset_after_seconds
        self._on_open: Callable[[], None] | None = on_open
        self._on_half_open: Callable[[], None] | None = on_half_open
        self._opened_at: float | None = None
        # Batch 07 / Snake.md 6.18: wall-clock companion to
        # ``_opened_at``. Some Windows VMs (Hyper-V with frozen time)
        # and older platforms halt ``time.monotonic()`` during
        # suspend; the breaker would then never transition to
        # half-open even though minutes of real time passed. We
        # record ``time.time()`` alongside and pick whichever clock
        # shows the larger elapsed value — the max of two estimates
        # errs on the side of recovery, not on the side of staying
        # open forever.
        self._opened_at_wall: float | None = None

    def record_failure(self) -> None:
        """Records an operation failure and increments the counter.

        When the maximum is reached (first time only):
            - Records the open time using time.monotonic().
            - Calls on_open() if defined (outside the lock to avoid deadlock).

        CB-01 FIX (2026-04-17): re-establishes the state invariant
        ``count >= max ⇔ opened_at is not None`` on every failure
        record. In the original code this was already correct in
        isolation, but a future refactor that clears opened_at without
        clearing count (or vice versa) could leave the breaker
        permanently open without a timestamp — ``try_reset`` needs
        opened_at to compute elapsed, so a lost timestamp traps the
        breaker in the OPEN state forever. The enforcement is idempotent
        so the common "already open, counting further failures" path
        pays no extra cost.
        """
        fire_on_open = False
        with self._lock:
            self._count += 1
            if self._count >= self._max and self._opened_at is None:
                self._opened_at = time.monotonic()
                self._opened_at_wall = time.time()
                fire_on_open = True
            self._assert_invariant_locked()
        if fire_on_open and self._on_open:
            try:
                self._on_open()
            except Exception:
                logger.error('CircuitBreaker on_open callback failed', exc_info=True)

    def _assert_invariant_locked(self) -> None:
        """CB-01 FIX (2026-04-17): guard the core state-machine invariant
        ``count >= max ⇔ opened_at is not None``. If a future edit or an
        external mutation ever puts the breaker in the forbidden
        ``count >= max AND opened_at is None`` state, we re-stamp
        ``opened_at`` with NOW so ``try_reset`` still has a basis to
        compute elapsed against. The alternative (raise) would blow up
        the caller for a state it did not cause; silent repair preserves
        availability while emitting a WARNING so the issue is visible
        in logs.
        Must be called while holding ``self._lock``.
        """
        if self._count >= self._max and self._opened_at is None:
            logger.warning(
                'CircuitBreaker: invariant violated (count=%d >= max=%d '
                'but opened_at is None) — re-stamping NOW so the '
                'half-open timer has a basis.',
                self._count, self._max,
            )
            self._opened_at = time.monotonic()
            self._opened_at_wall = time.time()

    def record_success(self) -> None:
        """Records an operation success — full reset of the counter and open time.

        Called after a successful operation whether in CLOSED state or after HALF-OPEN.
        """
        with self._lock:
            self._count = 0
            self._opened_at = None
            self._opened_at_wall = None

    def reset(self) -> None:
        """Hard-reset state to CLOSED with zero failures.

        F-31b fix (2026-04-19): semantically distinct from
        ``record_success()``. ``record_success()`` carries the
        connotation "the last operation completed successfully"; this
        method makes no such claim — it just clears state.

        Use cases:
            * scheduler.init() after stop()/init() cycle: a previous OPEN
              state would otherwise block the fresh scheduler's first
              tick for up to ``reset_after_seconds``, even though there
              is no operational continuity between lifecycles.
            * test setup / teardown.

        Idempotent. Thread-safe.
        """
        with self._lock:
            self._count = 0
            self._opened_at = None
            self._opened_at_wall = None

    def try_reset(self) -> bool:
        """Attempts a Half-Open transition — must always be called before is_open.

        If the circuit is open and the timeout has expired:
            - Resets the counter to 0 and open time to None.
            - Calls on_half_open() if defined (outside the lock to avoid deadlock).
            - Returns True (circuit is now closed — retry is allowed).

        Returns False in any other case.

        ⚠️ Call order in scheduler.py is mandatory:
            breaker.try_reset()   # first
            if breaker.is_open:   # second
                return

        Returns:
            True if transitioned to Half-Open (full reset), False otherwise.
        """
        fire_half_open = False
        with self._lock:
            if self._count >= self._max and self._opened_at is not None:
                if self._reset_elapsed_locked():
                    self._count = self._max - 1  # allow exactly one retry attempt
                    self._opened_at = None
                    self._opened_at_wall = None
                    fire_half_open = True
            # CB-01 FIX (2026-04-17): if the transition above left us
            # below ``max`` but a *concurrent* record_failure bumped us
            # back to ``max`` before this method finished, the invariant
            # demands opened_at be re-stamped. The check is idempotent
            # in the common case (count < max or opened_at already set).
            self._assert_invariant_locked()
        if fire_half_open and self._on_half_open:
            try:
                self._on_half_open()
            except Exception:
                logger.error('CircuitBreaker on_half_open callback failed', exc_info=True)
        return fire_half_open

    def _reset_elapsed_locked(self) -> bool:
        """Batch 07 / Snake.md 6.18: True when EITHER the monotonic or
        wall-clock delta exceeds ``_reset_after``.

        Using ``max`` of both estimates means the breaker transitions
        to half-open as soon as the earlier of the two clocks reports
        the timeout — robust against VMs where ``time.monotonic()``
        stops during suspend AND against NTP-adjusted wall clocks.

        Must be called while holding ``self._lock``.
        """
        mono_elapsed = 0.0
        wall_elapsed = 0.0
        if self._opened_at is not None:
            mono_elapsed = time.monotonic() - self._opened_at
        if self._opened_at_wall is not None:
            # ``time.time()`` can jump backwards on NTP correction; a
            # negative delta is treated as zero so we never latch the
            # breaker open longer because of a backward step.
            wall_elapsed = max(0.0, time.time() - self._opened_at_wall)
        return max(mono_elapsed, wall_elapsed) > self._reset_after

    def snapshot_and_try_reset(self) -> tuple[bool, bool]:
        """Atomic: read is_open, attempt half-open transition, read is_open again.

        H-3: eliminates the TOCTOU window where another thread's record_failure()
        between `was_open = is_open` and `try_reset()` could leave the scheduler
        seeing an inconsistent (was_open=False, is_open=True) view and never
        publish the CIRCUIT_BREAKER_CLOSED recovery event. All three reads happen
        inside the same lock acquisition path.

        Returns:
            (was_open_before, is_open_after)
        """
        fire_half_open = False
        with self._lock:
            was_open_before = self._count >= self._max
            if self._count >= self._max and self._opened_at is not None:
                if self._reset_elapsed_locked():
                    self._count = self._max - 1
                    self._opened_at = None
                    self._opened_at_wall = None
                    fire_half_open = True
            # CB-01 FIX (2026-04-17): same invariant enforcement as
            # ``try_reset``.
            self._assert_invariant_locked()
            is_open_after = self._count >= self._max
        if fire_half_open and self._on_half_open:
            try:
                self._on_half_open()
            except Exception:
                logger.error('CircuitBreaker on_half_open callback failed', exc_info=True)
        return was_open_before, is_open_after

    @property
    def is_open(self) -> bool:
        """True if the circuit is open (error count >= maximum).

        ⚠️ Read-only — does not modify any state or check the time.
        Transition to Half-Open happens exclusively via try_reset().
        """
        with self._lock:
            return self._count >= self._max
