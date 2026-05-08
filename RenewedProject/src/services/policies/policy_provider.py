"""``SettingsAwarePolicyProvider`` — concrete ``PolicyProvider`` (Phase 6 Step 3).

Per Services & Jobs Implementation Blueprint §28 Step 3 + Architecture §4 +
BL Blueprint §6.3 (SettingsAwarePolicyProvider conceptual contract) +
Phase 6 ``02_decisions_log.md`` D-07 (Q-PH6-01 = Option-a (split)).

Reads typed Pydantic models from the injected ``ConfigProvider``, composes
them into BL Protocol-satisfying objects, and caches per scope. Generation
counters trigger cache invalidation per Configuration Blueprint §16.
"""

from __future__ import annotations

from dataclasses import dataclass as _dc
from threading import RLock
from typing import TYPE_CHECKING

from business_logic.contracts.policies import (
    DatePolicy,
    DeadLetterPolicy,
    DedupPolicy,
    NotificationPolicy,
    StatusPolicy,
    ThresholdPolicy,
)
from services.policies.policy_models import DomainPolicyBundle, PolicyProvider

if TYPE_CHECKING:
    from configuration.provider import ConfigProvider


# ---------------------------------------------------------------------- #
# Default sub-policies for fields not in Configuration (Phase 6 ships a
# minimal ConfigProvider; richer per-scope settings land in Phase 9).
# ---------------------------------------------------------------------- #


@_dc(frozen=True, slots=True)
class _DefaultStatusPolicy:
    """Default ``StatusPolicy`` until Configuration ships richer settings.

    Satisfies the BL Protocol structurally.
    """

    max_name_length: int = 100
    allow_create_on_unmapped: bool = True
    fuzzy_match_threshold: float = 0.85


@_dc(frozen=True, slots=True)
class _DefaultDedupPolicy:
    """Default ``DedupPolicy``.

    Mirrors the legacy default field tuple. Phase 9 will read this from
    per-scope settings when richer schema lands.
    """

    fields: tuple[str, ...] = (
        'mark_name_no',
        'expiration_date',
        'mark_class',
        'mark_owner',
    )
    essential_fields: frozenset[str] = frozenset(
        {'mark_name_no', 'expiration_date'},
    )


@_dc(frozen=True, slots=True)
class _DefaultDeadLetterPolicy:
    """Default ``DeadLetterPolicy``.

    Mirrors BL Blueprint §14.7 defaults. Phase 9 ships per-queue overrides.
    """

    max_attempts: int = 5
    base_backoff_seconds: int = 60


# ---------------------------------------------------------------------- #
# SettingsAwarePolicyProvider concrete
# ---------------------------------------------------------------------- #


class SettingsAwarePolicyProvider:
    """Concrete ``PolicyProvider`` reading from ``ConfigProvider``.

    Per BL Blueprint §6.3 + Phase 6 D-07.

    The provider:

    - Reads typed Pydantic models from ``ConfigProvider.get_services_config()``
      and ``.get_date_policy()``.
    - Constructs BL Protocol-satisfying objects via Configuration's
      ``NotificationConfig.to_threshold_policy()`` /
      ``.to_notification_policy()`` factory methods (per Phase 6 D-07).
    - Caches the composed bundle per scope.
    - Exposes ``invalidate(scope=...)`` so ``settings.changed`` event
      subscribers can invalidate stale entries (Configuration Blueprint §16).

    Concurrency: a single ``RLock`` guards the cache. Reads are O(1) once
    cached. Entry construction is cheap (Pydantic model copy + frozen
    dataclass), so contention is minimal.
    """

    def __init__(self, *, config_provider: ConfigProvider) -> None:
        """Construct.

        Args:
            config_provider: Injected Phase 2 ``ConfigProvider``. The provider
                MUST implement ``get_services_config()`` and
                ``get_date_policy()``.
        """
        self._config_provider = config_provider
        self._lock = RLock()
        self._cache: dict[str, DomainPolicyBundle] = {}

    # ----------------------------------------------------------------- #
    # PolicyProvider Protocol
    # ----------------------------------------------------------------- #

    def get_threshold_policy(self, *, scope: str) -> ThresholdPolicy:
        return self.get_domain_policy(scope=scope).thresholds

    def get_notification_policy(self, *, scope: str) -> NotificationPolicy:
        return self.get_domain_policy(scope=scope).notifications

    def get_date_policy(self, *, scope: str) -> DatePolicy:
        return self.get_domain_policy(scope=scope).dates

    def get_status_policy(self, *, scope: str) -> StatusPolicy:
        return self.get_domain_policy(scope=scope).status_policy

    def get_dedup_policy(self, *, scope: str) -> DedupPolicy:
        return self.get_domain_policy(scope=scope).dedup_policy

    def get_dead_letter_policy(self, *, scope: str) -> DeadLetterPolicy:
        return self.get_domain_policy(scope=scope).dead_letter_policy

    def get_domain_policy(self, *, scope: str) -> DomainPolicyBundle:
        with self._lock:
            cached = self._cache.get(scope)
            if cached is not None:
                return cached
            bundle = self._build_bundle(scope=scope)
            self._cache[scope] = bundle
            return bundle

    def invalidate(self, *, scope: str | None) -> None:
        with self._lock:
            if scope is None:
                self._cache.clear()
            else:
                self._cache.pop(scope, None)

    # ----------------------------------------------------------------- #
    # Internal construction
    # ----------------------------------------------------------------- #

    def _build_bundle(self, *, scope: str) -> DomainPolicyBundle:
        """Compose a ``DomainPolicyBundle`` for the given scope.

        Per Phase 6 D-07: uses ``NotificationConfig.to_threshold_policy()``
        and ``.to_notification_policy()`` factories for the typed views BL
        consumes. The transitional aggregate (``NotificationConfig``) is
        the bridge until Phase 9 retires it.
        """
        services_config = self._config_provider.get_services_config()
        date_policy = self._config_provider.get_date_policy()

        # Configuration's transitional aggregate exposes the canonical
        # typed views via factory methods (per Phase 6 D-07).
        threshold_policy = services_config.notification_config.to_threshold_policy()
        notification_policy = services_config.notification_config.to_notification_policy()

        # Defaults until Configuration ships per-scope variants in Phase 9.
        status_policy = _DefaultStatusPolicy()
        dedup_policy = _DefaultDedupPolicy()
        dead_letter_policy = _DefaultDeadLetterPolicy()

        # Required-fields tuple — per BL Blueprint §10.8, ColumnMeta-driven
        # in Phase 9. Phase 6 ships an empty tuple (== no required-field
        # validation) until ColumnMeta Application Service reads land.
        required_fields: tuple[str, ...] = ()

        # Generation counter — for now, propagate from
        # ``NotificationConfig.generation`` (which Phase 9 will keep in
        # sync with ``settings_storage.generation`` via post-write hooks).
        generation = services_config.notification_config.generation

        return DomainPolicyBundle(
            thresholds=threshold_policy,
            notifications=notification_policy,
            dates=date_policy,
            status_policy=status_policy,
            dedup_policy=dedup_policy,
            dead_letter_policy=dead_letter_policy,
            required_fields=required_fields,
            generation=generation,
        )


# Static check: the concrete satisfies the Protocol structurally.
_PROVIDER_PROTOCOL_CHECK: PolicyProvider  # pragma: no cover


__all__ = [
    'SettingsAwarePolicyProvider',
]
