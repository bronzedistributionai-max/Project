"""Policy provider Protocols + composite domain policy bundle (Phase 6 Step 3).

Per Services & Jobs Implementation Blueprint §28 Step 3 + Architecture §4
+ BL Blueprint §13.1 (DomainPolicy composite) + Phase 5 D-10 + Phase 6 D-07.
"""

from __future__ import annotations

from dataclasses import dataclass as _dc
from typing import Protocol, runtime_checkable

from business_logic.contracts.policies import (
    DatePolicy,
    DeadLetterPolicy,
    DedupPolicy,
    NotificationPolicy,
    StatusPolicy,
    ThresholdPolicy,
)


@_dc(frozen=True, slots=True)
class DomainPolicyBundle:
    """Composite domain policy bundle.

    Satisfies ``business_logic.contracts.policies.DomainPolicy`` Protocol
    structurally per BL Blueprint §13.1.

    Application Services request a ``DomainPolicyBundle`` from the
    ``PolicyProvider`` once per request (or cycle) and pass either the
    composite or its sub-policies down into BL functions.

    Note: the bundle is a frozen dataclass (Phase 5 D-03 representation
    framework) — BL accepts it via Protocol duck-typing without needing
    Pydantic at the boundary.
    """

    thresholds: ThresholdPolicy
    notifications: NotificationPolicy
    dates: DatePolicy
    status_policy: StatusPolicy
    dedup_policy: DedupPolicy
    dead_letter_policy: DeadLetterPolicy
    required_fields: tuple[str, ...]
    generation: int


@runtime_checkable
class PolicyProvider(Protocol):
    """Service-layer policy provider surface.

    Per Services & Jobs Architecture §4 + BL Blueprint §6.3.

    Application Services depend on this Protocol — they don't construct
    policies themselves and they don't read from ``ConfigProvider`` directly.
    Phase 9 (Lifecycle composition root) wires the concrete
    ``SettingsAwarePolicyProvider`` and injects it.
    """

    def get_threshold_policy(self, *, scope: str) -> ThresholdPolicy:
        """Return a ``ThresholdPolicy`` for the given scope."""
        ...

    def get_notification_policy(self, *, scope: str) -> NotificationPolicy:
        """Return a ``NotificationPolicy`` for the given scope."""
        ...

    def get_date_policy(self, *, scope: str) -> DatePolicy:
        """Return a ``DatePolicy`` for the given scope."""
        ...

    def get_status_policy(self, *, scope: str) -> StatusPolicy:
        """Return a ``StatusPolicy`` for the given scope."""
        ...

    def get_dedup_policy(self, *, scope: str) -> DedupPolicy:
        """Return a ``DedupPolicy`` for the given scope."""
        ...

    def get_dead_letter_policy(self, *, scope: str) -> DeadLetterPolicy:
        """Return a ``DeadLetterPolicy`` for the given scope."""
        ...

    def get_domain_policy(self, *, scope: str) -> DomainPolicyBundle:
        """Compose the full ``DomainPolicyBundle`` for the given scope."""
        ...

    def invalidate(self, *, scope: str | None) -> None:
        """Invalidate cached policies for ``scope`` (or all scopes when ``None``).

        Called on ``settings.changed`` event subscription per Configuration
        Blueprint §16 (generation-driven invalidation).
        """
        ...


__all__ = [
    'DomainPolicyBundle',
    'PolicyProvider',
]
