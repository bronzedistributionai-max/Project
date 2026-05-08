"""Typed errors / warnings / consistency notes + ``ReasonCode`` enum.

Per Business Logic Implementation Blueprint §15 (lines 1629-1734).

CRITICAL design rules (per Blueprint §15.5 + §15.10):
- BL produces structured ``ReasonCode`` + i18n ``message_key`` + ``context`` payload.
- BL **never** produces user-facing pre-formatted strings (Arabic / English text).
- UI catalog (per Manifest §4.7) maps ``message_key`` → user-facing string at display time.
- Public BL functions never raise on domain failures — errors / warnings are
  typed result fields per Blueprint §17.1.

Frozen dataclasses + slots per Blueprint §4.4. ``Mapping[str, Any]`` for
``context`` is intentional (i18n interpolation values are mixed-type) and
is the reason ``business_logic.*`` mypy override sets
``disallow_any_explicit = false`` per Phase 5 D-03.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from dataclasses import field as _dc_field
from enum import Enum
from typing import Any

# ``_dc_field`` is the dataclass ``field`` factory — aliased to avoid
# the name collision with the ``DomainValidationError.field`` attribute
# (mypy treats unqualified ``field`` in the value position as the class
# attribute when the dataclass declares a field with that name).


class Severity(Enum):
    """Severity classification for domain errors / warnings.

    Per Blueprint §15.7.
    """

    BLOCKING = 'BLOCKING'
    """Operation cannot proceed — caller MUST surface to user + halt."""

    WARNING = 'WARNING'
    """Operation may proceed; user is informed (typically a fixable issue)."""

    INFORMATIONAL = 'INFORMATIONAL'
    """Operation proceeds; user is informed for awareness only."""


class ReasonCode(Enum):
    """Stable domain reason-code enum.

    Per Blueprint §15.4 + §9.6 + §10.13 + §14.6 + Phase 5 D-09.

    Each member name is a stable identifier consumers may store / log /
    catalog-key against. Values mirror names (string-equal) for ergonomic
    serialization at the Application Service boundary.

    Naming discipline:
    - SCREAMING_SNAKE_CASE.
    - Domain-rooted (e.g. ``DEADLINE_INVALID``, ``EXPIRED_NAG``).
    - Distinct from Cross-Cutting ``FailureCategory`` values (per BL Blueprint §14.0
      + Cross-Cutting §13.1) — BL operates on its own domain enum surface.
    """

    # ─── Deadline classification ───────────────────────────────────────
    NA_BY_FLAG = 'NA_BY_FLAG'
    NA_BY_MISSING_DATE = 'NA_BY_MISSING_DATE'
    EXPIRED = 'EXPIRED'

    # ─── Notification (per Blueprint §9.6) ─────────────────────────────
    EXPIRED_NAG = 'EXPIRED_NAG'
    EXPIRED_SUPPRESSED_BY_POLICY = 'EXPIRED_SUPPRESSED_BY_POLICY'
    DANGER_FIRST_NOTIFY = 'DANGER_FIRST_NOTIFY'
    DANGER_REPEAT = 'DANGER_REPEAT'
    DANGER_DEDUP_TODAY = 'DANGER_DEDUP_TODAY'
    WARNING_FIRST_NOTIFY = 'WARNING_FIRST_NOTIFY'
    WARNING_REPEAT = 'WARNING_REPEAT'
    WARNING_DEDUP_TODAY = 'WARNING_DEDUP_TODAY'
    SAFE_NOT_NOTIFIED = 'SAFE_NOT_NOTIFIED'
    NA_NOT_NOTIFIED = 'NA_NOT_NOTIFIED'
    ALREADY_DECIDED_IN_CYCLE = 'ALREADY_DECIDED_IN_CYCLE'

    # ─── Date parsing (per Blueprint §8.10 + §8.4 + Phase 5 D-09) ──────
    UNRECOGNIZED_FORMAT = 'UNRECOGNIZED_FORMAT'
    EMPTY_INPUT = 'EMPTY_INPUT'
    NA_INPUT = 'NA_INPUT'
    OUT_OF_RANGE = 'OUT_OF_RANGE'
    SUSPICIOUS_F039_MEDIAN_PRE_1970 = 'SUSPICIOUS_F039_MEDIAN_PRE_1970'
    """F-039 — column dominated by serial-shaped numbers + median year < 1970.

    BL emits this on numeric input when ``DatePolicy.excel_handling.column_confirmed_as_date``
    is ``False`` (default). Application Service surfaces a fixable warning per
    Phase 5 D-09 + ``decisions/new_findings/02_tw06_f039_ux_policy.md``.
    """

    # ─── Import validation (per Blueprint §10) ─────────────────────────
    REQUIRED_FIELD_MISSING = 'REQUIRED_FIELD_MISSING'
    DEADLINE_INVALID = 'DEADLINE_INVALID'
    DEADLINE_PARSE_FAILED = 'DEADLINE_PARSE_FAILED'
    INCONSISTENT_NA_WITH_DATE = 'INCONSISTENT_NA_WITH_DATE'
    STATUS_UNMAPPABLE = 'STATUS_UNMAPPABLE'
    STATUS_INVALID = 'STATUS_INVALID'
    USER_FIELD_TYPE_MISMATCH = 'USER_FIELD_TYPE_MISMATCH'
    USER_FIELD_OUT_OF_RANGE = 'USER_FIELD_OUT_OF_RANGE'
    DUPLICATE_KEY_CONFLICT_HINT = 'DUPLICATE_KEY_CONFLICT_HINT'
    DEFAULT_VALUE_APPLIED = 'DEFAULT_VALUE_APPLIED'
    FIELD_TRUNCATED = 'FIELD_TRUNCATED'

    # ─── Status validation (per Blueprint §12) ─────────────────────────
    STATUS_NAME_TOO_LONG = 'STATUS_NAME_TOO_LONG'
    STATUS_NAME_EMPTY = 'STATUS_NAME_EMPTY'
    STATUS_NAME_INVALID_CHARS = 'STATUS_NAME_INVALID_CHARS'
    STATUS_NAME_NULL_BYTE = 'STATUS_NAME_NULL_BYTE'
    STATUS_NAME_DUPLICATE_HINT = 'STATUS_NAME_DUPLICATE_HINT'

    # ─── Dead-letter (per Blueprint §14) ───────────────────────────────
    DEAD_LETTER_NETWORK_TIMEOUT = 'DEAD_LETTER_NETWORK_TIMEOUT'
    DEAD_LETTER_TRANSPORT_ERROR = 'DEAD_LETTER_TRANSPORT_ERROR'
    DEAD_LETTER_SERVER_REJECTED = 'DEAD_LETTER_SERVER_REJECTED'
    DEAD_LETTER_SERVER_ERROR = 'DEAD_LETTER_SERVER_ERROR'
    DEAD_LETTER_AUTH_ERROR = 'DEAD_LETTER_AUTH_ERROR'
    DEAD_LETTER_CASE_NOT_FOUND = 'DEAD_LETTER_CASE_NOT_FOUND'
    DEAD_LETTER_TOMBSTONE_RACE = 'DEAD_LETTER_TOMBSTONE_RACE'
    DEAD_LETTER_USER_CANCELLED = 'DEAD_LETTER_USER_CANCELLED'
    DEAD_LETTER_PERMANENT_ERROR = 'DEAD_LETTER_PERMANENT_ERROR'
    DEAD_LETTER_UNKNOWN = 'DEAD_LETTER_UNKNOWN'


# ────────────────────────────────────────────────────────────────────────
# Typed error / warning / consistency-warning shapes (Blueprint §15)
# ────────────────────────────────────────────────────────────────────────


#: Empty mapping factory used as a default for ``context`` fields. Returns
#: an immutable ``dict`` (via ``MappingProxyType`` semantics is overkill —
#: we rely on the ``frozen=True`` dataclass invariant + the contract that
#: callers MUST NOT mutate the dict after construction).
def _empty_context() -> Mapping[str, Any]:
    return {}


@dataclass(frozen=True, slots=True)
class DomainValidationError:
    """Blocking domain validation error.

    Per Blueprint §15.1.

    BL produces these as typed result fields. Caller (Application Service)
    decides how to surface to user.
    """

    code: ReasonCode
    field: str | None
    message_key: str
    context: Mapping[str, Any] = _dc_field(default_factory=_empty_context)
    severity: Severity = Severity.BLOCKING


@dataclass(frozen=True, slots=True)
class DomainValidationWarning:
    """Fixable / informational domain warning.

    Per Blueprint §15.2.

    ``is_fixable`` distinguishes "user can correct this" from purely
    informational notices (e.g. "default value applied").
    """

    code: ReasonCode
    field: str | None
    message_key: str
    context: Mapping[str, Any] = _dc_field(default_factory=_empty_context)
    is_fixable: bool = True
    suggested_fix: Mapping[str, Any] | None = None
    severity: Severity = Severity.WARNING


@dataclass(frozen=True, slots=True)
class ConsistencyWarning:
    """Domain inconsistency surfaced by classification rules (per CLI-07).

    Per Blueprint §15.3 + §7.6.

    BL **does not** log or deduplicate this. ``log_once_key`` is a hint
    the caller may use as a dedup key; producing the hint does NOT mean
    BL performs the dedup. BL has zero logging side-effects in the
    warning path (per Blueprint §7.6).
    """

    code: ReasonCode
    context: Mapping[str, Any] = _dc_field(default_factory=_empty_context)
    log_once_key: str | None = None


__all__ = [
    'ConsistencyWarning',
    'DomainValidationError',
    'DomainValidationWarning',
    'ReasonCode',
    'Severity',
]
