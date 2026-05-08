"""Dead-letter domain disposition rule — pure function.

Per BL Implementation Blueprint §14 (lines 1442-1626) + RCG-005 / F-023.

CRITICAL boundary (per Blueprint §14.0 + Cross-Cutting §19.2):

This module owns a **pure-function domain disposition rule**. It is
**NOT** a Cross-Cutting Reliability primitive. The two responsibilities
are non-overlapping:

| Concern | Owner | What it does |
|---|---|---|
| Operational Reliability primitives (`RetryPolicy`, `RetryExecutor`, `TimeoutPolicy`, `CircuitBreaker`, `BreakerRegistry`, `NestedRetryGuard`, operational `FailureClassifier` / `FailureCategory`) | **Cross-Cutting Primitives** | Decides operationally whether-and-when to retry. **Active operational state.** |
| **Domain dead-letter disposition** — `classify_dead_letter(input) → DeadLetterDisposition` (this module) | **Business Logic** | Decides domain-wise whether a domain failure outcome is worth retrying at all. **Pure function. No state. No execution.** |

Naming discipline (per Blueprint §14.13 — STATIC-CHECK enforced):

- Output type is named ``DeadLetterDisposition`` (NOT ``DeadLetterDecision``).
- Action enum is ``DeadLetterDispositionAction`` (NOT ``DeadLetterAction``).
- Action values include ``RETRY_REQUESTED`` (NOT ``RETRY``).
- BL ``FailureReason`` enum (domain-shaped) is **distinct** from
  Cross-Cutting ``FailureCategory`` (16 operational categories).
- Zero imports of any Cross-Cutting Reliability primitive in this
  module — CI grep enforces (per Blueprint §14.13).

Classification rules (per Blueprint §14.6 table):

| FailureReason | attempt_count vs max | action | next_attempt_after |
|---|---|---|---|
| NETWORK_TIMEOUT | < max | RETRY_REQUESTED | exponential backoff |
| NETWORK_TIMEOUT | >= max | GIVE_UP | None |
| TRANSPORT_ERROR | < max | RETRY_REQUESTED | exponential backoff |
| TRANSPORT_ERROR | >= max | GIVE_UP | None |
| SERVER_REJECTED (4xx non-auth) | any | GIVE_UP | None (permanent) |
| SERVER_ERROR (5xx) | < max | RETRY_REQUESTED | longer backoff |
| SERVER_ERROR (5xx) | >= max | GIVE_UP | None |
| AUTH_ERROR | any | GIVE_UP | None (config issue) |
| CASE_NOT_FOUND | any | GIVE_UP | None |
| TOMBSTONE_RACE | any | LOG_ONLY | None (not error) |
| USER_CANCELLED | any | LOG_ONLY | None |
| PERMANENT_ERROR | any | GIVE_UP | None |
| UNKNOWN | < max | RETRY_REQUESTED | conservative backoff |
| UNKNOWN | >= max | GIVE_UP | None |
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from business_logic.contracts.errors import ReasonCode
from business_logic.contracts.policies import DeadLetterPolicy
from business_logic.contracts.results import (
    DeadLetterDisposition,
    DeadLetterDispositionAction,
    FailureReason,
)


@dataclass(frozen=True, slots=True)
class DeadLetterDecisionInput:
    """Input to ``classify_dead_letter(...)`` per Blueprint §14.2.

    The dataclass name keeps the legacy "Decision" word **only** at the
    INPUT side (the input is a "we observed a domain failure decision
    point"). The OUTPUT is unambiguously named ``DeadLetterDisposition``
    per Blueprint §14.4 + §14.13 — that's where the boundary discipline
    lives.

    ``last_failure_at`` is a ``datetime`` (Application Service obtains
    via injected ``ClockProvider.now_utc()``); BL itself does NOT call
    the system clock.
    """

    case_id: int
    failure_reason: FailureReason
    attempt_count: int
    last_failure_at: datetime
    current_date: date
    policy: DeadLetterPolicy


def _exponential_backoff(
    attempt_count: int,
    *,
    base_seconds: int,
    multiplier: float = 1.0,
) -> timedelta:
    """Compute exponential backoff hint per Blueprint §14.7.

    The Application Service / Services & Jobs may override based on
    queue capacity / system load — this is a **domain hint**, not a
    binding directive.
    """
    # Cap at 24 hours to avoid pathological hint values.
    seconds = min(base_seconds * (2**attempt_count) * multiplier, 86400.0)
    return timedelta(seconds=seconds)


# ─── Reason → ReasonCode mapping (per Blueprint §14.6) ─────────────────


_REASON_TO_CODE: dict[FailureReason, ReasonCode] = {
    FailureReason.NETWORK_TIMEOUT: ReasonCode.DEAD_LETTER_NETWORK_TIMEOUT,
    FailureReason.TRANSPORT_ERROR: ReasonCode.DEAD_LETTER_TRANSPORT_ERROR,
    FailureReason.SERVER_REJECTED: ReasonCode.DEAD_LETTER_SERVER_REJECTED,
    FailureReason.SERVER_ERROR: ReasonCode.DEAD_LETTER_SERVER_ERROR,
    FailureReason.AUTH_ERROR: ReasonCode.DEAD_LETTER_AUTH_ERROR,
    FailureReason.CASE_NOT_FOUND: ReasonCode.DEAD_LETTER_CASE_NOT_FOUND,
    FailureReason.TOMBSTONE_RACE: ReasonCode.DEAD_LETTER_TOMBSTONE_RACE,
    FailureReason.USER_CANCELLED: ReasonCode.DEAD_LETTER_USER_CANCELLED,
    FailureReason.PERMANENT_ERROR: ReasonCode.DEAD_LETTER_PERMANENT_ERROR,
    FailureReason.UNKNOWN: ReasonCode.DEAD_LETTER_UNKNOWN,
}


# Reasons that always GIVE_UP regardless of attempt_count (per §14.6).
_ALWAYS_GIVE_UP: frozenset[FailureReason] = frozenset(
    {
        FailureReason.SERVER_REJECTED,
        FailureReason.AUTH_ERROR,
        FailureReason.CASE_NOT_FOUND,
        FailureReason.PERMANENT_ERROR,
    }
)


# Reasons that always LOG_ONLY regardless of attempt_count (per §14.6).
_ALWAYS_LOG_ONLY: frozenset[FailureReason] = frozenset(
    {
        FailureReason.TOMBSTONE_RACE,
        FailureReason.USER_CANCELLED,
    }
)


def classify_dead_letter(input_: DeadLetterDecisionInput) -> DeadLetterDisposition:
    """Classify a domain failure outcome's disposition.

    Pure deterministic per Blueprint §14. Returns a
    ``DeadLetterDisposition`` (RCG-005 / F-023 naming):

    - ``RETRY_REQUESTED``: domain says re-queue for later cycle.
    - ``GIVE_UP``: domain says permanent — drop from queue + audit.
    - ``LOG_ONLY``: domain says don't queue (e.g. tombstone race).

    The ``next_attempt_after`` is a domain hint — Services & Jobs may
    override based on queue capacity / load (per Blueprint §14.7).
    """
    reason = input_.failure_reason
    reason_code = _REASON_TO_CODE.get(reason, ReasonCode.DEAD_LETTER_UNKNOWN)

    # Always GIVE_UP categories (auth / not-found / 4xx / permanent).
    if reason in _ALWAYS_GIVE_UP:
        return DeadLetterDisposition(
            action=DeadLetterDispositionAction.GIVE_UP,
            next_attempt_after=None,
            reason_code=reason_code,
        )

    # Always LOG_ONLY categories (tombstone race / user cancel).
    if reason in _ALWAYS_LOG_ONLY:
        return DeadLetterDisposition(
            action=DeadLetterDispositionAction.LOG_ONLY,
            next_attempt_after=None,
            reason_code=reason_code,
        )

    # Retry-eligible categories (NETWORK_TIMEOUT / TRANSPORT_ERROR /
    # SERVER_ERROR / UNKNOWN). Check attempt count.
    if input_.attempt_count >= input_.policy.max_attempts:
        return DeadLetterDisposition(
            action=DeadLetterDispositionAction.GIVE_UP,
            next_attempt_after=None,
            reason_code=reason_code,
        )

    # Compute domain hint backoff. SERVER_ERROR uses a longer multiplier
    # per Blueprint §14.6 ("longer backoff") — the legacy guidance is
    # "5xx server errors warrant slower retry to avoid thundering herd".
    multiplier = 2.0 if reason == FailureReason.SERVER_ERROR else 1.0
    next_attempt = _exponential_backoff(
        input_.attempt_count,
        base_seconds=input_.policy.base_backoff_seconds,
        multiplier=multiplier,
    )

    return DeadLetterDisposition(
        action=DeadLetterDispositionAction.RETRY_REQUESTED,
        next_attempt_after=next_attempt,
        reason_code=reason_code,
    )


__all__ = ['DeadLetterDecisionInput', 'classify_dead_letter']
