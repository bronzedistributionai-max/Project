"""Business Logic layer (Layer 03) — pure deterministic domain rules.

Per BL Implementation Blueprint §22.1 steps 1-10 + Phase 5 D-01 + D-11.

Source-of-Truth:
- ``layers/03_business_logic/future/00_*.md §3`` — BL pure deterministic
  (zero I/O, zero state, zero side effects).
- ``layers/03_business_logic/future/01_*.md §22.1`` — 10 pure-function
  steps; step 11 (Application Service boundary adapters) deferred to
  Phase 6 (Services & Jobs) per Phase 5 D-01.

Sub-package layout (per Phase 5 D-11 — matches Phase 1 / 2 / 3 / 4
project convention; Blueprint §5.1's flat layout was widened to
sub-packages so each major concern owns its own folder):

```
business_logic/
├── __init__.py                  # this module — public API re-exports
├── contracts/                   # cross-cutting types (Phase 1 convention)
│   ├── clock.py                 # ClockProvider Protocol + FrozenClockProvider
│   ├── errors.py                # Severity + ReasonCode + DomainValidation* + ConsistencyWarning
│   ├── policies.py              # 7 @runtime_checkable Protocols
│   └── results.py               # 15 typed result objects + canonical Enums
├── deadlines/                   # deadline classification rule (Step 4)
│   └── deadlines.py             # CaseDeadlineInput + classify
├── dates/                       # date parsing rule (Step 5)
│   └── dates.py                 # parse_date + days_remaining + is_likely_excel_serial
├── notifications/               # notification decision rule (Step 6)
│   └── notifications.py         # NotificationDecisionInput + decide_notification
├── deduplication/               # dedup rule (Step 7)
│   └── deduplication.py         # CaseDedupInput + compute_dedup_key
├── status/                      # status validation + mapping (Step 8)
│   └── status_rules.py          # StatusValidationInput + StatusMappingInput +
│                                #   validate_status_value + map_status_for_import
├── import_pipeline/             # row validation (composite, Step 9)
│   └── import_validation.py     # ColumnMapping + ImportRowInput + validate_case_row
└── dead_letter/                 # dead-letter classification (Step 10)
    └── dead_letter_rules.py     # DeadLetterDecisionInput + classify_dead_letter
```

CRITICAL constraints (per Cross-Cutting §19.2 + Phase 5 D-04 + D-06):
- ZERO Repository imports.
- ZERO Eventing primitive imports.
- ZERO Reliability primitive imports.
- ZERO PyQt6 imports.
- Pure functions only — no state, no I/O, no side effects.
- No ``date.today()`` / ``datetime.now()`` / ``time.time()`` — current
  date is **injected** via ``ClockProvider`` per Blueprint §16.

Public API (53 names) is re-exported here so downstream consumers
(Phase 6 Application Services + tests) can ``from business_logic
import classify, parse_date, ...`` without knowing the sub-package
layout. Internal BL modules import from the sub-package paths
(``business_logic.contracts.errors`` etc.) — see Phase 5 D-11.
"""

from __future__ import annotations

# ── Cross-cutting types from contracts/ ────────────────────────────────
from business_logic.contracts import (
    ClockProvider,
    ColumnContext,
    ConsistencyWarning,
    CycleContext,
    DateParseResult,
    DatePolicy,
    DeadLetterDisposition,
    DeadLetterDispositionAction,
    DeadLetterPolicy,
    DeadlineStatus,
    DeadlineStatusResult,
    DedupKey,
    DedupPolicy,
    DomainPolicy,
    DomainValidationError,
    DomainValidationWarning,
    ExcelDateHandling,
    FailureReason,
    FrozenClockProvider,
    ImportValidationResult,
    MatchQuality,
    MonthLocale,
    NotificationCategory,
    NotificationDecision,
    NotificationPolicy,
    ReasonCode,
    Severity,
    StatusMappingResult,
    StatusOption,
    StatusPolicy,
    ThresholdPolicy,
    ValidationResult,
)

# ── Rule sub-packages — each re-exports its public API via __init__ ──
from business_logic.dates import (
    EXCEL_EPOCH_BASE_1900,
    EXCEL_EPOCH_BASE_1904,
    F039_MEDIAN_YEAR_THRESHOLD,
    days_remaining,
    is_likely_excel_serial,
    parse_date,
)
from business_logic.dead_letter import (
    DeadLetterDecisionInput,
    classify_dead_letter,
)
from business_logic.deadlines import CaseDeadlineInput, classify
from business_logic.deduplication import CaseDedupInput, compute_dedup_key
from business_logic.import_pipeline import (
    ColumnMapping,
    ImportRowInput,
    validate_case_row,
)
from business_logic.notifications import (
    NotificationDecisionInput,
    decide_notification,
)
from business_logic.status import (
    StatusMappingInput,
    StatusValidationInput,
    map_status_for_import,
    validate_status_value,
)

__all__ = [
    'EXCEL_EPOCH_BASE_1900',
    'EXCEL_EPOCH_BASE_1904',
    'F039_MEDIAN_YEAR_THRESHOLD',
    # Rule inputs (one per pure-function rule)
    'CaseDeadlineInput',
    'CaseDedupInput',
    # Cross-cutting Protocols / shapes
    'ClockProvider',
    'ColumnContext',
    'ColumnMapping',
    'ConsistencyWarning',
    'CycleContext',
    'DateParseResult',
    'DatePolicy',
    'DeadLetterDecisionInput',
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
    'ImportRowInput',
    'ImportValidationResult',
    'MatchQuality',
    'MonthLocale',
    'NotificationCategory',
    'NotificationDecision',
    'NotificationDecisionInput',
    'NotificationPolicy',
    'ReasonCode',
    'Severity',
    'StatusMappingInput',
    'StatusMappingResult',
    'StatusOption',
    'StatusPolicy',
    'StatusValidationInput',
    'ThresholdPolicy',
    'ValidationResult',
    # Pure-function rules
    'classify',
    'classify_dead_letter',
    'compute_dedup_key',
    'days_remaining',
    'decide_notification',
    'is_likely_excel_serial',
    'map_status_for_import',
    'parse_date',
    'validate_case_row',
    'validate_status_value',
]
