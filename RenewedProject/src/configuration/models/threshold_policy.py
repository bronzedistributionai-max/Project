"""``ThresholdPolicy`` typed view consumed by Business Logic + Services & Jobs.

Per Configuration Architecture §7.1 + Blueprint §5.10 + Phase 6
``02_decisions_log.md`` D-07 (Q-PH6-01 resolution = Option-a (split)).

CRITICAL: Configuration owns the *values* (defaults, validation, persistence,
typed-object construction). Business Logic accepts this object via
``business_logic.contracts.policies.ThresholdPolicy`` Protocol — duck-typed
attribute access.

Phase 6 (Services & Jobs / ``SettingsAwarePolicyProvider``) constructs
instances by reading scalar settings from ``ConfigProvider`` and composing
``ThresholdPolicy`` + ``NotificationPolicy`` + ``DatePolicy`` into a
``DomainPolicy`` per BL Blueprint §13.1.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class ThresholdPolicy(BaseModel):
    """Numeric thresholds for deadline classification.

    Satisfies ``business_logic.contracts.policies.ThresholdPolicy`` Protocol
    structurally (duck-typed attribute access).

    Source: BL Blueprint §13.1 + Configuration Blueprint §5.10 +
    Phase 6 D-07 (Q-PH6-01 resolution).
    """

    model_config = ConfigDict(frozen=True, strict=True)

    alert_threshold_days: int = Field(
        default=30,
        ge=1,
        le=365,
        description='Days before deadline to mark WARNING (alert).',
    )
    danger_threshold_days: int = Field(
        default=7,
        ge=1,
        le=365,
        description='Days before deadline to mark DANGER.',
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
