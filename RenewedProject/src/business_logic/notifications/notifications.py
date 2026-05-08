"""Notification decision — pure deterministic ``decide_notification``.

Per BL Implementation Blueprint §9 (lines 862-1039) + RCG-006 / F-025.

CRITICAL design rules:

- Pure function. No I/O. No globals. ``cycle_context`` is an immutable
  ``frozenset`` snapshot — BL **does not** mutate it.
- Decision driven by typed inputs only — no system clock, no settings
  reads, no dispatch (per Blueprint §9.13).

**EXPIRED dedup model — RCG-006 / F-025 reconciliation** (Blueprint §9.7):
The phrase "no daily dedup for EXPIRED" historically meant **only the
daily ``notified_today`` row** — it does NOT mean "no dedup of any kind
for EXPIRED". Three independently-named dedup concepts:

1. **Daily-notification dedup** (``input.notified_today: bool`` from
   Repository — one calendar day per case): does NOT apply to EXPIRED
   when ``policy.notify_expired == True`` (per audit 2026-04-19
   unlimited-nag contract).
2. **Same-cycle idempotency** (``input.cycle_context.added_ids:
   frozenset[int]`` — one run of one cycle): applies uniformly to ALL
   cases including EXPIRED (per H-2 invariant).
3. **Other dedups** (UI / Communication / Eventing): outside BL.

**Canonical 5-step evaluation order** (per Blueprint §9.11):

1. SAFE / NA → SUPPRESSED.
2. EXPIRED + ``policy.notify_expired == False`` → SUPPRESSED
   (``EXPIRED_SUPPRESSED_BY_POLICY``).
3. ``case_id ∈ cycle_context.added_ids`` → SUPPRESSED
   (``ALREADY_DECIDED_IN_CYCLE``) — applies to ALL remaining states
   including EXPIRED.
4. EXPIRED + ``policy.notify_expired == True`` → URGENT (``EXPIRED_NAG``).
   ``notified_today`` is **ignored** at this branch.
5. DANGER / WARNING → daily-dedup decision per ``notified_today`` and
   ``policy.repeat_notifications``.

This evaluation order is **load-bearing** — swapping steps 2 and 3 would
re-introduce silent suppression of EXPIRED via ``notified_today``
(violation of RCG-006 / F-025).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from business_logic.contracts.errors import ReasonCode
from business_logic.contracts.policies import NotificationPolicy
from business_logic.contracts.results import (
    CycleContext,
    DeadlineStatus,
    NotificationCategory,
    NotificationDecision,
)


@dataclass(frozen=True, slots=True)
class NotificationDecisionInput:
    """Input to ``decide_notification(...)`` per Blueprint §9.2.

    All fields required (no implicit defaults).

    ``case_id`` is for cycle-dedup tracking only — NOT for rule logic
    (per Blueprint §9.2 docstring).
    """

    case_id: int
    case_status: DeadlineStatus
    notified_today: bool
    policy: NotificationPolicy
    cycle_context: CycleContext
    current_date: date


def decide_notification(input_: NotificationDecisionInput) -> NotificationDecision:
    """Decide whether + how to notify a case.

    Pure deterministic. Returns ``NotificationDecision``.

    Implements the canonical 5-step evaluation order per Blueprint §9.11
    + RCG-006 / F-025:

    1. SAFE / NA → SUPPRESSED.
    2. EXPIRED + notify_expired=False → SUPPRESSED (policy short-circuit).
    3. case_id ∈ added_ids → SUPPRESSED (cycle dedup).
    4. EXPIRED + notify_expired=True → URGENT (no daily dedup).
    5. DANGER / WARNING → daily-dedup decision via notified_today +
       repeat_notifications.
    """
    status = input_.case_status

    # Step 1 — SAFE / NA short-circuits.
    if status == DeadlineStatus.SAFE:
        return NotificationDecision(
            should_notify=False,
            category=NotificationCategory.SUPPRESSED,
            reason_code=ReasonCode.SAFE_NOT_NOTIFIED,
        )
    if status == DeadlineStatus.NA:
        return NotificationDecision(
            should_notify=False,
            category=NotificationCategory.SUPPRESSED,
            reason_code=ReasonCode.NA_NOT_NOTIFIED,
        )

    # Step 2 — EXPIRED + notify_expired=False short-circuit.
    # MUST run BEFORE the cycle-dedup check (per Blueprint §9.7
    # «§9.11 cycle-dedup short-circuit MUST be evaluated AFTER the
    # §9.7 policy.notify_expired==False short-circuit»).
    if status == DeadlineStatus.EXPIRED and not input_.policy.notify_expired:
        return NotificationDecision(
            should_notify=False,
            category=NotificationCategory.SUPPRESSED,
            reason_code=ReasonCode.EXPIRED_SUPPRESSED_BY_POLICY,
        )

    # Step 3 — Same-cycle idempotency (per Blueprint §9.11).
    # Applies uniformly to ALL remaining states (DANGER / WARNING /
    # EXPIRED-with-NOTIFY_EXPIRED). H-2 invariant.
    if input_.case_id in input_.cycle_context.added_ids:
        return NotificationDecision(
            should_notify=False,
            category=NotificationCategory.SUPPRESSED,
            reason_code=ReasonCode.ALREADY_DECIDED_IN_CYCLE,
        )

    # Step 4 — EXPIRED + notify_expired=True (audit 2026-04-19 unlimited).
    # ``notified_today`` is **ignored** here per F-025 — daily dedup does
    # NOT apply to EXPIRED-with-NOTIFY_EXPIRED.
    if status == DeadlineStatus.EXPIRED:
        return NotificationDecision(
            should_notify=True,
            category=NotificationCategory.URGENT,
            reason_code=ReasonCode.EXPIRED_NAG,
        )

    # Step 5 — DANGER / WARNING daily-dedup.
    # ``status`` is now guaranteed DANGER or WARNING.
    if status == DeadlineStatus.DANGER:
        return _decide_danger(input_)
    return _decide_warning(input_)


def _decide_danger(input_: NotificationDecisionInput) -> NotificationDecision:
    """DANGER decision branch (per Blueprint §9.9)."""
    if input_.notified_today and not input_.policy.repeat_notifications:
        return NotificationDecision(
            should_notify=False,
            category=NotificationCategory.SUPPRESSED,
            reason_code=ReasonCode.DANGER_DEDUP_TODAY,
        )
    if input_.notified_today and input_.policy.repeat_notifications:
        return NotificationDecision(
            should_notify=True,
            category=NotificationCategory.URGENT,
            reason_code=ReasonCode.DANGER_REPEAT,
        )
    return NotificationDecision(
        should_notify=True,
        category=NotificationCategory.URGENT,
        reason_code=ReasonCode.DANGER_FIRST_NOTIFY,
    )


def _decide_warning(input_: NotificationDecisionInput) -> NotificationDecision:
    """WARNING decision branch (per Blueprint §9.9)."""
    if input_.notified_today and not input_.policy.repeat_notifications:
        return NotificationDecision(
            should_notify=False,
            category=NotificationCategory.SUPPRESSED,
            reason_code=ReasonCode.WARNING_DEDUP_TODAY,
        )
    if input_.notified_today and input_.policy.repeat_notifications:
        return NotificationDecision(
            should_notify=True,
            category=NotificationCategory.NORMAL,
            reason_code=ReasonCode.WARNING_REPEAT,
        )
    return NotificationDecision(
        should_notify=True,
        category=NotificationCategory.NORMAL,
        reason_code=ReasonCode.WARNING_FIRST_NOTIFY,
    )


__all__ = ['NotificationDecisionInput', 'decide_notification']
