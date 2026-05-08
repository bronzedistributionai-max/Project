"""Typed immutable result objects + status / category enums.

Per Business Logic Implementation Blueprint §15 + §7.3 + §8.10 + §9.4 +
§10.3 + §11.3 + §12.6 + §14.4.

CRITICAL design rules (per Blueprint §4.4 + §4.5):
- All public BL function results are ``@dataclass(frozen=True, slots=True)``.
- Categories / statuses / dispositions are stdlib ``Enum``.
- Equality + hash auto-generated.
- No ``__post_init__`` with side effects.
- No mutable default values — collections via ``field(default_factory=tuple)``.

Per Blueprint §3.13 — every rule deterministic; result objects are
data carriers, NOT decision-makers (the rule logic lives in
``deadlines.py`` / ``dates.py`` / ``notifications.py`` / etc.).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from enum import Enum
from typing import Any

from business_logic.contracts.errors import (
    ConsistencyWarning,
    DomainValidationError,
    DomainValidationWarning,
    ReasonCode,
)

# ────────────────────────────────────────────────────────────────────────
# Deadline classification (Blueprint §7)
# ────────────────────────────────────────────────────────────────────────


class DeadlineStatus(Enum):
    """5-state deadline status enum.

    Per Blueprint §7.4 + BL Architecture §7.4 + BL preservation §1.1.

    Canonical ordering ``NA < EXPIRED < DANGER < WARNING < SAFE`` is
    documented in BL Architecture §2.2 — this enum's iteration order is
    the canonical order.
    """

    NA = 'NA'
    EXPIRED = 'EXPIRED'
    DANGER = 'DANGER'
    WARNING = 'WARNING'
    SAFE = 'SAFE'


@dataclass(frozen=True, slots=True)
class DeadlineStatusResult:
    """Output of ``deadlines.classify(...)``.

    Per Blueprint §7.3.
    """

    status: DeadlineStatus
    days_remaining: int | None
    consistency_warning: ConsistencyWarning | None = None


# ────────────────────────────────────────────────────────────────────────
# Notification decision (Blueprint §9)
# ────────────────────────────────────────────────────────────────────────


class NotificationCategory(Enum):
    """Notification category — drives UI dispatch (modal vs tray).

    Per Blueprint §9.5 + BL Architecture §6.2.

    - ``URGENT``: EXPIRED-with-NOTIFY_EXPIRED, DANGER.
    - ``NORMAL``: WARNING.
    - ``SUPPRESSED``: not notified (SAFE / NA / dedup'd).
    """

    URGENT = 'URGENT'
    NORMAL = 'NORMAL'
    SUPPRESSED = 'SUPPRESSED'


@dataclass(frozen=True, slots=True)
class CycleContext:
    """Same-cycle idempotency input snapshot.

    Per Blueprint §9.3 + §9.11 + RCG-006 / F-025.

    BL **does not** mutate ``added_ids`` — Application Service builds the
    ``frozenset`` and threads a fresh snapshot into each
    ``decide_notification`` call.

    This is the **same-cycle idempotency** concept (one run of one cycle,
    expires at end-of-cycle) — distinct from daily ``notified_today``
    dedup (per Blueprint §9.7 dedup-table row 1) and from UI / Communication
    / Eventing dedups (row 3).
    """

    added_ids: frozenset[int]
    cycle_id: str


@dataclass(frozen=True, slots=True)
class NotificationDecision:
    """Output of ``notifications.decide_notification(...)``.

    Per Blueprint §9.4.
    """

    should_notify: bool
    category: NotificationCategory
    reason_code: ReasonCode


# ────────────────────────────────────────────────────────────────────────
# Date parsing (Blueprint §8)
# ────────────────────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class DateParseResult:
    """Output of ``dates.parse_date(...)``.

    Per Blueprint §8.10 + §8.11.

    BL public parse API never raises on parse failure — failures are
    typed result fields (``success=False`` + ``parse_reason`` set).

    Per Phase 5 D-09 (Q-PH5-01 RESOLVED): for numeric inputs in columns
    NOT yet user-confirmed as date-typed, ``parse_date`` returns
    ``DateParseResult(success=False, parse_reason='SUSPICIOUS_F039_MEDIAN_PRE_1970', ...)``
    so the Application Service can surface a fixable warning per F-039 flow.
    """

    success: bool
    parsed_date: date | None
    original_value: str | None
    parse_reason: ReasonCode | None = None


@dataclass(frozen=True, slots=True)
class ColumnContext:
    """Column-level statistics input for ``is_likely_excel_serial``.

    Per Blueprint §8.8 + Phase 5 D-09.

    The Application Service computes these statistics from the column's
    full set of values (e.g. ``median_year`` = median of years if every
    cell were interpreted as Excel-serial). BL receives the statistics
    as input — BL does NOT compute them itself (BL is per-cell pure).
    """

    median_year: int | None
    """Median year if every cell were interpreted as Excel-serial.

    ``None`` when the column has no numeric / serial-shaped values.
    """

    serial_count: int
    """Number of cells in the column that look like Excel-serials."""

    total_count: int
    """Total non-empty cells in the column."""


# ────────────────────────────────────────────────────────────────────────
# Deduplication (Blueprint §11)
# ────────────────────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class DedupKey:
    """Canonical dedup key produced by ``deduplication.compute_dedup_key(...)``.

    Per Blueprint §11.5.

    Equality + hash are derived from ``(scope, values)`` — ``frozen=True``
    + ``slots=True`` make this safe to use as ``dict`` key / ``set`` member.

    ``is_essential_complete`` signals whether all essential dedup fields
    are non-empty: ``False`` means the key has an empty essential field
    (caller should treat it as "cannot dedup against complete keys" per
    Blueprint §11.7 NULLIF semantics).
    """

    scope: str
    values: tuple[str, ...]
    is_essential_complete: bool


# ────────────────────────────────────────────────────────────────────────
# Status validation + mapping (Blueprint §12)
# ────────────────────────────────────────────────────────────────────────


class MatchQuality(Enum):
    """Status mapping match quality.

    Per Blueprint §12.6.
    """

    EXACT = 'EXACT'
    CASE_INSENSITIVE = 'CASE_INSENSITIVE'
    FUZZY = 'FUZZY'
    UNMATCHED = 'UNMATCHED'


@dataclass(frozen=True, slots=True)
class StatusOption:
    """Status option exposed by ``status_meta`` — input to mapping rule.

    Per Blueprint §12.5.

    Application Service queries ``StatusRepository`` and converts each row
    to ``StatusOption`` before invoking ``map_status_for_import``.
    """

    status_id: int
    name: str


@dataclass(frozen=True, slots=True)
class ValidationResult:
    """Aggregate validation result — typed errors + warnings.

    Per Blueprint §10.3 (used for status validation per §12.3 too).

    ``is_valid`` is derived: ``True`` iff ``errors`` is empty. Caller MUST
    NOT bypass this invariant.
    """

    is_valid: bool
    errors: tuple[DomainValidationError, ...] = ()
    warnings: tuple[DomainValidationWarning, ...] = ()


@dataclass(frozen=True, slots=True)
class StatusMappingResult:
    """Output of ``status_rules.map_status_for_import(...)``.

    Per Blueprint §12.6.
    """

    matched_status_id: int | None
    match_quality: MatchQuality
    suggestions: tuple[StatusOption, ...] = ()


# ────────────────────────────────────────────────────────────────────────
# Import validation (Blueprint §10)
# ────────────────────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class ImportValidationResult:
    """Output of ``import_validation.validate_case_row(...)``.

    Per Blueprint §10.3.

    ``normalized_row`` is ``None`` when ``is_valid`` is ``False``
    (blocking errors prevent normalization). When ``is_valid`` is
    ``True``, ``normalized_row`` is the post-validation row ready for
    ``Repository.insert(...)``.
    """

    is_valid: bool
    errors: tuple[DomainValidationError, ...] = ()
    warnings: tuple[DomainValidationWarning, ...] = ()
    normalized_row: Mapping[str, Any] | None = None


# ────────────────────────────────────────────────────────────────────────
# Dead-letter domain disposition (Blueprint §14)
# ────────────────────────────────────────────────────────────────────────


class FailureReason(Enum):
    """Domain-shaped failure reason — input to ``classify_dead_letter``.

    Per Blueprint §14.3 + RCG-005 / F-023.

    **CRITICAL boundary (Blueprint §14.0)**: this enum is BL-domain-shaped
    and is **distinct from** Cross-Cutting ``FailureCategory`` (16
    operational categories per Cross-Cutting Architecture §13.1). The two
    enums never collide because they live in different modules and answer
    different questions:

    - ``FailureReason`` (this file): "given a domain failure, was it of a
      KIND that should be re-queued for a later cycle?"
    - ``FailureCategory`` (Cross-Cutting): "given a typed exception, what
      RetryPolicy applies and how do I execute the next attempt?"

    BL **must not** import any Cross-Cutting Reliability primitive type.
    Static check enforces this (per Blueprint §14.13).
    """

    NETWORK_TIMEOUT = 'NETWORK_TIMEOUT'
    TRANSPORT_ERROR = 'TRANSPORT_ERROR'
    SERVER_REJECTED = 'SERVER_REJECTED'
    SERVER_ERROR = 'SERVER_ERROR'
    AUTH_ERROR = 'AUTH_ERROR'
    CASE_NOT_FOUND = 'CASE_NOT_FOUND'
    TOMBSTONE_RACE = 'TOMBSTONE_RACE'
    USER_CANCELLED = 'USER_CANCELLED'
    PERMANENT_ERROR = 'PERMANENT_ERROR'
    UNKNOWN = 'UNKNOWN'


class DeadLetterDispositionAction(Enum):
    """Action enum for ``DeadLetterDisposition``.

    Per Blueprint §14.5 + RCG-005 / F-023.

    **CRITICAL naming (Blueprint §14.0 + §14.13)**: the enum is named
    ``DeadLetterDispositionAction`` (NOT ``DeadLetterAction``); the
    "RETRY" value is named ``RETRY_REQUESTED`` (NOT ``RETRY``) — these
    names make the "domain disposition, NOT Reliability primitive"
    boundary visible at the type level.

    - ``RETRY_REQUESTED``: domain says re-queue for later domain-level
      retry attempt. Operational retry execution within a single dispatch
      attempt is owned by Cross-Cutting ``RetryExecutor`` separately.
    - ``GIVE_UP``: domain says permanent — remove from queue.
    - ``LOG_ONLY``: domain says don't queue at all (e.g. tombstone race —
      not a real failure).
    """

    RETRY_REQUESTED = 'RETRY_REQUESTED'
    GIVE_UP = 'GIVE_UP'
    LOG_ONLY = 'LOG_ONLY'


@dataclass(frozen=True, slots=True)
class DeadLetterDisposition:
    """Output of ``dead_letter_rules.classify_dead_letter(...)``.

    Per Blueprint §14.4 + RCG-005 / F-023.

    The type name is ``DeadLetterDisposition`` (NOT ``DeadLetterDecision``)
    per Blueprint §14.13 naming discipline.

    ``next_attempt_after`` is a domain hint — Services & Jobs may override
    based on queue capacity / system load (per Blueprint §14.7).
    """

    action: DeadLetterDispositionAction
    next_attempt_after: timedelta | None
    reason_code: ReasonCode


__all__ = [
    'ColumnContext',
    'CycleContext',
    'DateParseResult',
    'DeadLetterDisposition',
    'DeadLetterDispositionAction',
    'DeadlineStatus',
    'DeadlineStatusResult',
    'DedupKey',
    'FailureReason',
    'ImportValidationResult',
    'MatchQuality',
    'NotificationCategory',
    'NotificationDecision',
    'StatusMappingResult',
    'StatusOption',
    'ValidationResult',
]
