"""``NotificationPolicy`` typed view consumed by Business Logic + Services & Jobs.

Per Configuration Architecture §7.1 + Blueprint §5.10 + Phase 6
``02_decisions_log.md`` D-07 (Q-PH6-01 resolution = Option-a (split)).

CRITICAL: Configuration owns the *values* (defaults, validation, persistence,
typed-object construction). Business Logic accepts this object via
``business_logic.contracts.policies.NotificationPolicy`` Protocol — duck-typed
attribute access.

The BL Protocol shape is:

    notify_expired: bool
    repeat_notifications: bool
    generation: int

This Pydantic model adds richer fields (``enabled_globally``, ``quiet_hours_*``)
which are NOT part of the BL Protocol — BL consumes the subset it needs via
duck-typed attribute access. Services consume the richer surface for
dispatch policy decisions (quiet-hours suppression, etc.).

Phase 6 (Services & Jobs / ``SettingsAwarePolicyProvider``) constructs
instances by reading scalar settings from ``ConfigProvider``.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class NotificationPolicy(BaseModel):
    """Behavioral notification policy.

    Satisfies ``business_logic.contracts.policies.NotificationPolicy`` Protocol
    structurally (duck-typed attribute access on the subset BL needs).

    Source: BL Blueprint §13.1 + §9.7 + §9.9 + Configuration Blueprint §5.10 +
    Phase 6 D-07 (Q-PH6-01 resolution).

    BL semantics (per Blueprint §9.7 + §9.9):

    - ``notify_expired=True`` → EXPIRED cases produce notifications unlimited
      (per audit 2026-04-19 — `decide_notification` must NOT suppress
      EXPIRED via ``notified_today`` when this flag is set).
    - ``repeat_notifications=True`` → DANGER / WARNING cases re-notify even
      when ``notified_today=True``.
    """

    model_config = ConfigDict(frozen=True, strict=True)

    notify_expired: bool = Field(
        default=False,
        description=(
            'When True, EXPIRED cases are notified on every cycle unlimited '
            'per BL Blueprint §9.7 / RCG-006 / F-025.'
        ),
    )
    repeat_notifications: bool = Field(
        default=False,
        description=(
            'When True, DANGER / WARNING cases re-notify even when '
            '``notified_today=True`` per BL Blueprint §9.9.'
        ),
    )
    enabled_globally: bool = Field(
        default=True,
        description=(
            'When False, all dispatch is suppressed regardless of per-case '
            'state. Used as kill-switch by Application Services.'
        ),
    )
    quiet_hours_start: str = Field(
        default='22:00',
        description='Quiet-hours start (HH:MM 24h).',
    )
    quiet_hours_end: str = Field(
        default='07:00',
        description='Quiet-hours end (HH:MM 24h).',
    )
    generation: int = Field(
        default=0,
        ge=0,
        description=(
            'Cache generation counter for stale-detection per Configuration '
            'Blueprint §16. Application Service compares generations to '
            'invalidate cached policy bundles.'
        ),
    )
