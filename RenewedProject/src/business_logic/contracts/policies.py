"""Policy Protocol contracts consumed by Business Logic functions.

Per BL Implementation Blueprint §13.1 + Phase 5 ``02_decisions_log.md`` D-10
+ Phase 6 ``02_decisions_log.md`` D-08 (read-only @property attribute pattern).

CRITICAL design rules (per Blueprint §4.1 + §13 + Cross-Cutting §19.2):

- BL **defines** Protocols here. BL **does not import** Configuration's
  Pydantic models (the Phase-2-shipped ``configuration.models.date_policy``
  is a Pydantic v2 BaseModel, but BL accepts it via duck-typed attribute
  access — Configuration's frozen Pydantic models satisfy these Protocols
  structurally).
- Protocols are ``@runtime_checkable`` so tests can use ``isinstance(obj, P)``
  to assert structural fit.
- Protocol attributes are declared as **read-only** ``@property`` accessors
  per PEP-544 read-only pattern. This is the canonical pattern that allows
  frozen dataclasses (Phase 5 D-03) and Pydantic v2 frozen models (Phase 2)
  to satisfy the Protocols under mypy strict mode (Phase 6 D-08). Settable
  attribute Protocols would be variance-incompatible with frozen impls.
- The ``ExcelDateHandling`` + ``MonthLocale`` types are imported from
  ``configuration.models.date_policy`` because they are **types**, not
  configuration values — they are the canonical type surface defined by
  Configuration & Identity (Phase 2) per Configuration Blueprint §5.10.1
  + RCG-005 / F-019. This is the **only** import from ``configuration.*``
  permitted in BL, justified as a type-only dependency.
- Phase 6 (Services & Jobs / ``SettingsAwarePolicyProvider``) is the
  layer that constructs concrete instances satisfying these Protocols.
  Phase 5 produces the Protocol surface only.

Phase 5 D-10 records the Phase-6 prerequisite tracked in
``reports/decisions/new_findings/03_phase6_configuration_extension_for_bl_policies.md``:
``NotificationPolicy`` requires ``notify_expired`` + ``repeat_notifications``
+ ``generation`` fields not yet present in Phase 2's ``NotificationConfig``
(Phase 6 D-07 resolves: split into separate ``ThresholdPolicy`` +
``NotificationPolicy`` Pydantic models).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, runtime_checkable

# Configuration's ``ExcelDateHandling`` + ``MonthLocale`` are **types**,
# not configuration values — see module docstring. They are the canonical
# Phase-2-shipped Excel + locale type surface.
from configuration.models.date_policy import ExcelDateHandling, MonthLocale

if TYPE_CHECKING:
    pass


@runtime_checkable
class ThresholdPolicy(Protocol):
    """Threshold policy contract — alert + danger thresholds + generation.

    Per BL Blueprint §13.1.

    Phase 6 D-07 resolution: ``configuration.models.threshold_policy.ThresholdPolicy``
    Pydantic v2 frozen model satisfies this Protocol structurally.
    """

    @property
    def alert_threshold_days(self) -> int: ...
    @property
    def danger_threshold_days(self) -> int: ...
    @property
    def generation(self) -> int: ...


@runtime_checkable
class NotificationPolicy(Protocol):
    """Notification policy contract — drives ``decide_notification(...)``.

    Per BL Blueprint §13.1 + §9.7 + §9.9.

    - ``notify_expired``: when ``True``, EXPIRED cases are notified
      unlimited per audit 2026-04-19 (Blueprint §9.7).
    - ``repeat_notifications``: when ``True``, DANGER / WARNING cases
      are re-notified even after ``notified_today=True`` (per §9.9).

    Phase 6 D-07 resolution: ``configuration.models.notification_policy.NotificationPolicy``
    Pydantic v2 frozen model satisfies this Protocol structurally (richer
    surface; BL only consumes the subset declared here via duck-typing).
    """

    @property
    def notify_expired(self) -> bool: ...
    @property
    def repeat_notifications(self) -> bool: ...
    @property
    def generation(self) -> int: ...


@runtime_checkable
class DatePolicy(Protocol):
    """Date parsing + Excel handling + locale + prefix policy contract.

    Per BL Blueprint §8.3 + §13.1 + RCG-004 / F-018 + RCG-005 / F-019 +
    Phase 5 ``02_decisions_log.md`` D-09.

    Phase 2 ships ``configuration.models.date_policy.DatePolicy`` Pydantic
    v2 model that **fully satisfies** this Protocol (verified by Phase 5
    evidence log §10).
    """

    @property
    def format_priority(self) -> tuple[str, ...]:
        """Ordered date-format priority for DD/MM-vs-MM/DD disambiguation."""
        ...

    @property
    def excel_handling(self) -> ExcelDateHandling:
        """Excel date system. Canonical: ``SERIAL_1900`` with epoch base
        ``date(1899, 12, 30)`` per Blueprint §8.8 / RCG-005 / F-019.
        """
        ...

    @property
    def locale_months(self) -> tuple[MonthLocale, ...]:
        """Locale-aware month tuples consumed by BL date parser (per §8.7)."""
        ...

    @property
    def two_digit_year_cutoff(self) -> int:
        """Default ``2069``: ``00..69`` -> ``20xx``; ``70..99`` -> ``19xx``
        per current legacy ``date_utils.py`` line 53.
        """
        ...

    @property
    def input_prefixes(self) -> tuple[str, ...]:
        """Case-insensitive deadline-text prefixes (per §8.4a / RCG-004 / F-018).

        Default ``('Due:', 'NEW DEADLINE:', 'Renewal Date:')`` preserves the
        legacy ``date_utils.py:75 §3.7`` behavior. Arabic equivalents added by
        Configuration data change, NOT parser code change.
        """
        ...

    @property
    def generation(self) -> int:
        """Stale-detection counter; Application Service compares to detect
        cache invalidation per Configuration Blueprint §16.
        """
        ...


@runtime_checkable
class StatusPolicy(Protocol):
    """Status validation + mapping policy contract.

    Per BL Blueprint §12.2 + §12.5.

    Phase 5 introduces this Protocol; Phase 6 wires its construction
    inside ``SettingsAwarePolicyProvider``.
    """

    @property
    def max_name_length(self) -> int:
        """Maximum status name length (default 100 per current `validate_status_name`)."""
        ...

    @property
    def allow_create_on_unmapped(self) -> bool:
        """When ``True``, unmapped status values produce a fixable warning
        suggesting status creation; when ``False``, blocking error.
        """
        ...

    @property
    def fuzzy_match_threshold(self) -> float:
        """Threshold for fuzzy match (0.0-1.0); default tuned at Application
        Service level per Phase 6 implementation.
        """
        ...


@runtime_checkable
class DedupPolicy(Protocol):
    """Deduplication policy contract — drives ``compute_dedup_key(...)``.

    Per BL Blueprint §11.4.

    The dedup field list is configurable so future field-list changes
    (e.g. adding ``mark_class``) become a Configuration data change.
    """

    @property
    def fields(self) -> tuple[str, ...]:
        """Ordered tuple of field names that compose the dedup key."""
        ...

    @property
    def essential_fields(self) -> frozenset[str]:
        """Subset of ``fields`` whose non-emptiness is required for the key
        to be considered "essentially complete" (per Blueprint §11.7
        NULLIF semantics).
        """
        ...


@runtime_checkable
class DeadLetterPolicy(Protocol):
    """Dead-letter classification policy contract — drives
    ``classify_dead_letter(...)``.

    Per BL Blueprint §14.2 + RCG-005 / F-023.

    Note this is a **domain disposition** policy — NOT a Cross-Cutting
    Reliability primitive. Cross-Cutting ``RetryPolicy`` /
    ``CircuitBreaker`` / ``BreakerRegistry`` policies are owned by
    Cross-Cutting and live in different modules (per Cross-Cutting §19.2).
    """

    @property
    def max_attempts(self) -> int:
        """Maximum domain-level re-queue attempts before ``GIVE_UP``."""
        ...

    @property
    def base_backoff_seconds(self) -> int:
        """Base backoff seconds for exponential domain hint (Services may
        override per queue capacity / load — per Blueprint §14.7).
        """
        ...


@runtime_checkable
class DomainPolicy(Protocol):
    """Composite domain policy bundle.

    Per BL Blueprint §13.1.

    Application Service constructs a ``DomainPolicy`` once per request
    (or per cycle) and passes it down — BL functions accept the composite
    OR the individual sub-policies as parameters depending on what they
    need.
    """

    @property
    def thresholds(self) -> ThresholdPolicy: ...
    @property
    def notifications(self) -> NotificationPolicy: ...
    @property
    def dates(self) -> DatePolicy: ...
    @property
    def status_policy(self) -> StatusPolicy: ...
    @property
    def dedup_policy(self) -> DedupPolicy: ...
    @property
    def dead_letter_policy(self) -> DeadLetterPolicy: ...
    @property
    def required_fields(self) -> tuple[str, ...]:
        """Per-role required fields (per BL Blueprint §10.8). Empty tuple
        means no required-field validation; Application Service derives
        from RoleProfile (Phase 2) + ColumnMeta (Phase 4).
        """
        ...

    @property
    def generation(self) -> int: ...


__all__ = [
    'DatePolicy',
    'DeadLetterPolicy',
    'DedupPolicy',
    'DomainPolicy',
    'ExcelDateHandling',
    'MonthLocale',
    'NotificationPolicy',
    'StatusPolicy',
    'ThresholdPolicy',
]
