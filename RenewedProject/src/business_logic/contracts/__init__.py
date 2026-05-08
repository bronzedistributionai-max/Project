"""``business_logic.contracts`` — cross-cutting Protocols + typed result objects + errors.

Per BL Implementation Blueprint §5.1 + Phase 5 D-11 (sub-package layout
matching Phase 1 / 2 / 3 / 4 convention).

Sub-package modules:

- ``clock.py`` — ``ClockProvider`` Protocol + ``FrozenClockProvider`` test fixture.
- ``errors.py`` — ``Severity`` + ``ReasonCode`` enum + ``DomainValidationError``
  + ``DomainValidationWarning`` + ``ConsistencyWarning``.
- ``policies.py`` — 7 ``@runtime_checkable Protocol`` contracts
  (``ThresholdPolicy``, ``NotificationPolicy``, ``DatePolicy``,
  ``StatusPolicy``, ``DedupPolicy``, ``DeadLetterPolicy``, ``DomainPolicy``).
- ``results.py`` — typed result objects (``DeadlineStatusResult``,
  ``NotificationDecision``, ``DateParseResult``, etc.) + canonical Enums
  (``DeadlineStatus``, ``NotificationCategory``, ``MatchQuality``,
  ``FailureReason``, ``DeadLetterDispositionAction``).
"""

from __future__ import annotations

from business_logic.contracts.clock import ClockProvider, FrozenClockProvider
from business_logic.contracts.errors import (
    ConsistencyWarning,
    DomainValidationError,
    DomainValidationWarning,
    ReasonCode,
    Severity,
)
from business_logic.contracts.policies import (
    DatePolicy,
    DeadLetterPolicy,
    DedupPolicy,
    DomainPolicy,
    ExcelDateHandling,
    MonthLocale,
    NotificationPolicy,
    StatusPolicy,
    ThresholdPolicy,
)
from business_logic.contracts.results import (
    ColumnContext,
    CycleContext,
    DateParseResult,
    DeadLetterDisposition,
    DeadLetterDispositionAction,
    DeadlineStatus,
    DeadlineStatusResult,
    DedupKey,
    FailureReason,
    ImportValidationResult,
    MatchQuality,
    NotificationCategory,
    NotificationDecision,
    StatusMappingResult,
    StatusOption,
    ValidationResult,
)

__all__ = [
    'ClockProvider',
    'ColumnContext',
    'ConsistencyWarning',
    'CycleContext',
    'DateParseResult',
    'DatePolicy',
    'DeadLetterDisposition',
    'DeadLetterDispositionAction',
    'DeadLetterPolicy',
    'DeadlineStatus',
    'DeadlineStatusResult',
    'DedupKey',
    'DedupPolicy',
    'DomainPolicy',
    'DomainValidationError',
    'DomainValidationWarning',
    'ExcelDateHandling',
    'FailureReason',
    'FrozenClockProvider',
    'ImportValidationResult',
    'MatchQuality',
    'MonthLocale',
    'NotificationCategory',
    'NotificationDecision',
    'NotificationPolicy',
    'ReasonCode',
    'Severity',
    'StatusMappingResult',
    'StatusOption',
    'StatusPolicy',
    'ThresholdPolicy',
    'ValidationResult',
]
