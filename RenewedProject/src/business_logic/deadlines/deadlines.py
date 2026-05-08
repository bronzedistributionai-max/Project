"""Deadline classification — pure deterministic ``classify`` function.

Per BL Implementation Blueprint §7 (lines 541-662) + Phase 5 D-04.

CRITICAL design rules (preserved from legacy ``utils/deadline_status.py``
+ BL preservation summary §1.1):

- Pure function — no I/O, no globals, no module-level mutation.
- Deterministic — same inputs → same output.
- ``current_date`` is **injected** as a parameter (per Blueprint §7.10
  + Phase 5 D-04). NEVER call ``date.today()`` from BL.
- Threshold clamp invariants (CR-4) applied **inside** ``classify``,
  idempotent (per Blueprint §7.5).
- Mandatory check ordering (per legacy ``02_deadline_classify.md §3.1``
  + BL Architecture §7.7-§7.10):

      1. ``is_na = True`` → NA (regardless of ``deadline_date``).
      2. ``deadline_date is None and not is_na`` → NA (cannot classify).
      3. ``days_remaining < 0 and not is_na`` → EXPIRED.
      4. ``0 <= days_remaining <= clamped_danger`` → DANGER (inclusive).
      5. ``clamped_danger < days_remaining <= clamped_alert`` → WARNING.
      6. ``days_remaining > clamped_alert`` → SAFE.

  Swap order = behavior breaks (legacy §4.2). The ordering is load-bearing.

- CLI-07 inconsistency detection: ``is_na = True`` AND
  ``deadline_date is not None`` produces a typed
  ``ConsistencyWarning(code='INCONSISTENT_NA_WITH_DATE')`` field on the
  result. Status is still NA (NA wins; per legacy §4.3 + BL Architecture
  §7.11). BL **does not** log or deduplicate the warning — caller
  decides (per Blueprint §7.6).

- EXPIRED has **no upper bound** by design (per legacy §5.7 + BL
  Architecture §7.7). ``-1000`` days = EXPIRED. No grace window
  (audit-pinned 2026-04-19, per BL Architecture §2.6).

- Threshold clamp (CR-4) per Blueprint §7.5 + legacy §3.3:

      1. ``alert >= 0`` (negative → 0).
      2. ``danger >= 0`` (negative → 0).
      3. ``danger < alert`` else collapse:
         - if ``alert > 0``: ``danger = alert - 1``.
         - if ``alert == 0``: ``danger = 0`` (single-day alert config).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from business_logic.contracts.errors import ConsistencyWarning, ReasonCode
from business_logic.contracts.policies import ThresholdPolicy
from business_logic.contracts.results import DeadlineStatus, DeadlineStatusResult


@dataclass(frozen=True, slots=True)
class CaseDeadlineInput:
    """Input to ``classify(...)`` per Blueprint §7.2.

    All four fields required (no implicit defaults — caller MUST supply
    every value, including ``current_date`` per Phase 5 D-04).
    """

    deadline_date: date | None
    is_na: bool
    current_date: date
    policy: ThresholdPolicy
    scope: str | None = None


def _clamp_thresholds(policy: ThresholdPolicy) -> tuple[int, int]:
    """Apply CR-4 threshold clamp invariants (per Blueprint §7.5).

    Returns ``(clamped_alert, clamped_danger)``. Idempotent: clamping a
    pre-clamped policy returns the same values.
    """
    alert = max(0, policy.alert_threshold_days)
    danger = max(0, policy.danger_threshold_days)
    if danger >= alert:
        # CR-4 collapse rule: danger MUST be < alert; collapse to alert-1
        # OR to 0 when alert is 0 (single-day alert config).
        danger = max(0, alert - 1) if alert > 0 else 0
    return alert, danger


def classify(input_: CaseDeadlineInput) -> DeadlineStatusResult:
    """Classify a case's deadline status.

    Pure deterministic per Blueprint §7. ``input_`` (with trailing
    underscore to avoid shadowing builtin) carries all values; this
    function performs zero I/O.

    Returns ``DeadlineStatusResult`` with:
      - ``status``: one of NA / EXPIRED / DANGER / WARNING / SAFE.
      - ``days_remaining``: ``int | None`` (None when NA / unparseable).
      - ``consistency_warning``: ``ConsistencyWarning | None`` (CLI-07).
    """
    # Detect CLI-07 inconsistency first so the warning rides with the
    # NA result regardless of which NA branch fires.
    consistency_warning: ConsistencyWarning | None = None
    if input_.is_na and input_.deadline_date is not None:
        consistency_warning = ConsistencyWarning(
            code=ReasonCode.INCONSISTENT_NA_WITH_DATE,
            context={
                'is_na': True,
                'deadline_date': input_.deadline_date.isoformat(),
                'current_date': input_.current_date.isoformat(),
            },
            log_once_key=f'inconsistency:{input_.deadline_date.isoformat()}',
        )

    # Step 1: is_na wins (per legacy §4.3 + Architecture §7.11).
    if input_.is_na:
        return DeadlineStatusResult(
            status=DeadlineStatus.NA,
            days_remaining=None,
            consistency_warning=consistency_warning,
        )

    # Step 2: defensive guard — None deadline (and not NA) → NA.
    if input_.deadline_date is None:
        return DeadlineStatusResult(
            status=DeadlineStatus.NA,
            days_remaining=None,
            consistency_warning=None,
        )

    days_remaining = (input_.deadline_date - input_.current_date).days

    # Step 3: EXPIRED (no upper bound; per Architecture §7.7).
    if days_remaining < 0:
        return DeadlineStatusResult(
            status=DeadlineStatus.EXPIRED,
            days_remaining=days_remaining,
            consistency_warning=None,
        )

    clamped_alert, clamped_danger = _clamp_thresholds(input_.policy)

    # Step 4: DANGER (inclusive of 0 and clamped_danger).
    if days_remaining <= clamped_danger:
        return DeadlineStatusResult(
            status=DeadlineStatus.DANGER,
            days_remaining=days_remaining,
            consistency_warning=None,
        )

    # Step 5: WARNING (clamped_danger < days <= clamped_alert).
    if days_remaining <= clamped_alert:
        return DeadlineStatusResult(
            status=DeadlineStatus.WARNING,
            days_remaining=days_remaining,
            consistency_warning=None,
        )

    # Step 6: SAFE (days > clamped_alert).
    return DeadlineStatusResult(
        status=DeadlineStatus.SAFE,
        days_remaining=days_remaining,
        consistency_warning=None,
    )


__all__ = ['CaseDeadlineInput', 'classify']
