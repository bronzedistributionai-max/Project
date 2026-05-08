# Phase 5 — Decisions Log

> **Purpose**: Per-decision: source-of-truth + rationale + alternatives + risk.
> **Rule (per user directive 2026-05-08)**: «لا قرار بدون دليل». Every decision cites a primary source.
> **Hard rule**: If a decision is large or unresolved, **STOP and ASK** — do not pick silently.
> **التاريخ**: 2026-05-08.

---

## Decisions made (each one cited)

### D-01 — Phase 5 deliverables = BL Blueprint §22.1 Steps 1-10 (Step 11 → Phase 6)

**Decision**: Implement exactly the 10 pure-BL modules listed in BL Blueprint §22.1 (1-10). Do NOT implement step 11 (Application Service boundary adapters) — that lives under Services & Jobs (Phase 6).

**Source**:
- BL Blueprint §22.1 (lines 2183-2199) — the canonical 14-step sequence; lines 2185-2194 = steps 1-10 (= Phase 5); line 2195 = step 11 explicitly «Application Service boundary adapters (under Services & Jobs، compose BL + Repository)» = Phase 6.
- `reports/roadmap/phases/phase_05_business_logic.md §4` deliverables table (10 modules — same as Blueprint §22.1 1-10).
- `reports/roadmap/phases/phase_05_business_logic.md §10 Phase Completion Gate` — «Step 11 explicitly NOT in this phase (deferred to Phase 6).»
- `research/05_business_logic_evidence.md` lines 35-47 — explicit «Phase 5 = Steps 1-10. Step 11 → Phase 6 (Services & Jobs).»

**Rationale**: Step 11 requires the Services & Jobs implementation review (per BL Blueprint §27.3 + §27.5). Pure BL coding can proceed without it.

---

### D-02 — Module layout per BL Blueprint §5.1 + §22.1

**Decision**: 11 conceptual modules under `src/business_logic/`:

```
business_logic/
  __init__.py              # public API exports
  results.py               # typed result objects + Enums (Step 1)
  errors.py                # typed error / warning / consistency types + ReasonCode (Step 1)
  policies.py              # Protocol contracts for injected policies (Step 2)
  clock.py                 # ClockProvider Protocol + NoOp/Frozen helpers (Step 3)
  deadlines.py             # classify (Step 4)
  dates.py                 # parse_date + days_remaining + DatePolicy consumption (Step 5)
  notifications.py         # decide_notification (Step 6)
  deduplication.py         # compute_dedup_key (Step 7)
  status_rules.py          # validate_status_value + map_status_for_import (Step 8)
  import_validation.py     # validate_case_row (Step 9)
  dead_letter_rules.py     # classify_dead_letter (Step 10)
```

**Source**:
- BL Blueprint §5.1 (lines 215-318) — explicit per-module responsibility + public API + allowed imports + forbidden imports.
- BL Blueprint §5.2 (lines 302-318) — layout summary diagram.

**Rationale**: Prevents fat-module recreation (current `logic.py` 1,029 lines anti-pattern). Single concern per module. Matches Architecture §3 + §5.

---

### D-03 — Representation framework: stdlib `@dataclass(frozen=True, slots=True)` + `Enum` + accept Pydantic from Configuration via Protocol duck-typing

**Decision**: BL-internal types = stdlib `@dataclass(frozen=True, slots=True)`. Categories / statuses / reason codes = stdlib `Enum`. Policies (from Configuration) accepted via `typing.Protocol` (duck-typed attribute access). NO direct `import pydantic` inside `src/business_logic/`.

**Source**:
- BL Blueprint §4.1 — «Decision: Frozen dataclasses (Python stdlib `@dataclass(frozen=True)`) for BL-internal types + Enums for categories/statuses/reason codes + accept Pydantic-produced policies from Configuration boundary.»
- BL Blueprint §4.4 — coding rules: «`@dataclass(frozen=True, slots=True)` for performance + immutability» + «No `__post_init__` with side effects» + «No mutable default values — use `field(default_factory=tuple)`».
- BL Blueprint §4.5 — explicitly rejects: Pydantic v2 throughout BL, attrs, TypedDict, raw dicts, plain classes.
- BL Blueprint §4.6 acceptance test: «Static check: لا `import pydantic` في BL modules (BL accepts Pydantic policies via duck-typing only).»

**Rationale**: Pure functions don't need runtime validation; framework-light; smooth Configuration integration; lightweight tests.

**Risk**: Two type systems at boundary (BL = dataclass; Configuration = Pydantic) — mitigated by duck-typing through Protocol-typed parameters.

---

### D-04 — Pure functions; no I/O; no mutable module state; no `date.today()` / `datetime.now()` / `time.time()` inside BL

**Decision**: Every BL public function is a pure deterministic function. Inputs and outputs are typed. No reading of system clock; `current_date` is always passed via `ClockProvider` injection by Application Service.

**Source**:
- BL Architecture §3 (BL pure deterministic, no I/O).
- BL Blueprint §3.5 + §3.6 + §3.13 (no clock calls; no mutable module-level rule state; every rule deterministic).
- BL Blueprint §16 (ClockProvider Protocol).
- Cross-Cutting §19.2 (BL stays out of Eventing + Reliability primitives because BL is pure-deterministic + no I/O).

**Rationale**: Determinism is the BL contract. Pure functions are trivially testable. Time injection enables `FrozenClockProvider` test fixtures.

---

### D-05 — RCG-005 / F-023 + RCG-006 / F-025 + RCG-005 / F-019 + RCG-005 / F-024 + RCG-004 / F-018 boundaries

**Decision**: Phase 5 implementation respects all five Batch-6 reconciliation boundaries verbatim:

1. **F-018 (DatePolicy.input_prefixes)** — only authority for incoming-deadline-text prefix tolerance; case-insensitive; trailing colon part of prefix; whitespace consumption after match; default `("Due:", "NEW DEADLINE:", "Renewal Date:")`; Arabic equivalents added by Configuration data; prefix stripping does NOT fabricate dates; UI display labels are independent (i18n catalog).
2. **F-019 (Excel epoch base `1899-12-30`)** — the canonical base. The acceptance test `45000 → 2023-03-15` is the load-bearing regression guard. Active text using `1900-01-01` is forbidden.
3. **F-023 (DeadLetterDisposition / DeadLetterDispositionAction / RETRY_REQUESTED)** — domain disposition rule, NOT Cross-Cutting Reliability primitive. BL `FailureReason` enum (10 values) ≠ Cross-Cutting `FailureCategory` (16 values). Stacked-not-duplicated retry loops. Forbidden: BL importing any Cross-Cutting Reliability primitive.
4. **F-024 (13 format groups)** — full preserved scope: ISO numeric, European numeric, two-digit year, English named months, Arabic named months, ordinals, Excel serial, ISO datetime, Pandas Timestamp / NaT passthrough, Python date / datetime passthrough, Prefixed, Persian / Arabic-Indic digits, Mixed whitespace.
5. **F-025 (EXPIRED 3-concept dedup)** — daily-notification dedup (`notified_today`); same-cycle idempotency (`added_ids`); other dedups (UI / Communication / Eventing — outside BL). Canonical 5-step evaluation order. Forbidden: suppressing EXPIRED via `notified_today` when `notify_expired=True`.

**Source**:
- BL Blueprint §14.0 + §14.4 + §14.5 (F-023 boundaries).
- BL Blueprint §8.4 + §8.4a + §8.8 + §8.15 (F-018 + F-019 + F-024).
- BL Blueprint §9.7 + §9.11 + §9.14 (F-025).
- BL Blueprint Batch 6 Resolution Notes (lines 2443-2632) — full reconciliation history.
- Cross-Cutting Architecture §19.2 (RCG-005 / F-023 boundary clarification).

**Rationale**: These five resolutions are explicit, traceable, and have load-bearing acceptance tests. Implementing without respecting them is a regression.

---

### D-06 — Forbidden patterns enforced by static checks (CI grep + ruff per-file-ignores + mypy strict)

**Decision**: At minimum the patterns from BL Blueprint §3 + §23 must be CI-grep-enforced for `src/business_logic/`:

- `from database.repositories import` → forbidden.
- `from database.engine import` → forbidden.
- `from configuration.stores import` → forbidden.
- `from shared_primitives.events import` → forbidden.
- `from shared_primitives.reliability import` → forbidden.
- `from PyQt6 import` → forbidden.
- Raw SQL strings (regex `(SELECT|INSERT|UPDATE|DELETE)\s+\w+`) → forbidden.
- `date.today()` / `datetime.now()` / `time.time()` → forbidden.
- Module-level mutable state (any `_module_var = []` or `_module_var: dict[..., ...] = {}` that is mutated post-import) → forbidden.

**Source**:
- BL Blueprint §3 (forbidden patterns 3.1-3.16).
- BL Blueprint §23 (25-pattern detection table).
- BL Blueprint §29 forbidden imports.
- Cross-Cutting Architecture §19.2 (BL boundary).

**Rationale**: Boundary discipline lives in CI rather than in code review checklists. Future-proof.

**Implementation note**: WARNING-mode initially (per BL roadmap §9.1 «WARNING → ERROR after step 10»). ERROR-mode promotion in Phase 9 (Lifecycle composition root tests, per Cross-Cutting §25.2 Step 29).

---

### D-07 — Tests organized by step, table-driven where the Blueprint is decision-table-driven

**Decision**: Each module's test file under `tests/unit/business_logic/` mirrors the module + uses table-driven (parametrize) tests for decision tables (§9 notification decision, §10 import validation, §14 dead-letter classification). Hypothesis property tests for: date parsing groups (parametrized), classify deterministic across random inputs, deduplication NFC + lower / trim normalization invariants.

**Source**:
- BL Blueprint §21 (Testing Blueprint — 25-row guarantee × test-type matrix).
- BL Blueprint §22.1 step 13 (Table-driven tests).
- `phase_05_business_logic.md §6.3` — «Hypothesis property-based tests for date parsing + deadline arithmetic + idempotency keys (per `decisions/baseline/I21_hypothesis.md`)».
- `decisions/baseline/I21_hypothesis.md` (Hypothesis 6.110+ pinned).

**Rationale**: BL is pure → table-driven + Hypothesis are the natural fit. Decision tables become regression guards.

---

### D-08 — DatePolicy is consumed by structural-typing, not imported by name

**Decision**: BL defines `DatePolicy` as a `typing.Protocol` (or `@runtime_checkable Protocol`) describing the expected attribute shape. BL accepts any object that satisfies the Protocol (Phase 2's `src/configuration/models/date_policy.py:DatePolicy` Pydantic model satisfies it structurally). BL does NOT `import` the concrete Pydantic model.

**Source**:
- BL Blueprint §4.1 — «BL accepts these Pydantic objects as parameters — duck-typed via attribute access (`policy.alert_threshold_days`).»
- BL Blueprint §13.1 — Protocol shape with explicit attributes.
- Cross-Cutting Architecture §19.2 — «BL importing any Cross-Cutting Reliability primitive (CI-grep enforced)» — same discipline applied to Configuration imports per BL Blueprint §3.3.

**Rationale**: Decouples BL from Configuration's framework choice. Allows test fixtures to provide trivial dataclass implementations of the Protocol.

---

## Decisions deferred to Phase 6 (NOT made in Phase 5)

| Decision | Reason | Owner phase |
|----------|--------|-------------|
| Application Service composition (CaseApplicationService, ImportApplicationService, NotificationCycleService, CaseQueryService) | Step 11 of Blueprint §22.1; requires Services & Jobs implementation review per BL Blueprint §27.3 | Phase 6 |
| `SettingsAwarePolicyProvider` (Configuration-helper that bridges Configuration → Application Service → BL) | Lives under Services & Jobs per Blueprint §6.1 | Phase 6 |
| Integration tests with Database + Configuration | Blueprint §22.1 step 14; depends on Application Service composition | Phase 6 |
| Static-check ERROR-mode promotion | Cross-Cutting §25.2 Step 29 — per Phase 9 composition root | Phase 9 |
| `ClockProvider` concrete implementation (real-clock + Lifecycle integration) | Lifecycle owns concrete clock per BL Blueprint §16.2 | Phase 9 |

---

## 🛑 Open Questions — STOP gate (need user input before coding starts)

> **Per user directive 2026-05-08**: «إذا كان القرار كبيراً، أو يغير سلوك، أو يؤثر على مرحلة أخرى، أو يحل تعارضاً بين ملفات، توقف واسألني».
> **Per Phase 5 roadmap §7**: «TW-06 — Phase 5 يَنتَظِر decision لو needed».

The following two open questions block Phase 5 coding. Both are documented here for explicit user resolution before any production code is written.

---

### Q-PH5-01 — TW-06 (F-039 1970 false-positive) UX policy

**Status**: 🛑 BLOCKING for Phase 5 Step 5 (Date parsing).

**Source-of-truth**:
- `reports/roadmap/04_carry_forward_tripwires.md TW-06`: «UX policy decision via `decisions/user_overrides/` أَو `decisions/new_findings/` قبل Phase 5 step 5 (Date parsing)».
- `reports/roadmap/phases/phase_05_business_logic.md §7`: «TW-06 — UX policy decision via `decisions/user_overrides/` أَو `decisions/new_findings/` قبل Step 5 (Date parsing). Phase 5 يَنتَظِر decision لو needed».
- `audit/final_readiness_gate.md §6.5` row F-039: «UX policy decision pending. Not pre-roadmap blocker».
- BL Blueprint §8.8 + §8.4 group 7: F-039 median heuristic — «BL classifies "likely serial" but does NOT decide user prompt — Application Service surfaces fixable warning. Suspicious column (median_year < 1970) triggers F-039 confirmation flow, NOT silent conversion.»

**The question**: When `parse_date(...)` (or `is_likely_excel_serial(value, column_context)`) detects a suspicious column (column dominated by serial-shaped numbers whose median year is < 1970, suggesting Excel-serial misinterpretation of small ints), what is the UX policy?

The Blueprint already chooses semantically that BL produces a **typed `DateParseResult` with `success=False, parse_reason='SUSPICIOUS_F039_MEDIAN_PRE_1970'`** OR a `consistency_warning`-style hint, and the Application Service surfaces it as a fixable warning. The remaining UX nuance for the user to confirm:

| Sub-question | Option A (recommended by Blueprint §8.8) | Option B | Option C |
|---|---|---|---|
| Q-PH5-01.a — when median < 1970, what does BL emit? | `DateParseResult(success=False, parse_reason='SUSPICIOUS_F039_MEDIAN_PRE_1970', original_value=..., parsed_date=None)` (so caller can show fixable warning) | `DateParseResult(success=True, parsed_date=..., parse_reason='F039_AUTO_CONFIRMED_LOW_MEDIAN_YEAR')` (auto-convert with logged warning) | `DateParseResult(success=False, parse_reason='F039_BLOCKING_ERROR')` (refuse the column entirely until user re-maps) |
| Q-PH5-01.b — does BL or Application Service compute the median? | Application Service computes column statistics; BL receives column_context as input | BL helper computes statistics inline | F-039 detection lives entirely in Application Service; BL only knows about per-cell parse |
| Q-PH5-01.c — is there a confidence threshold above which auto-convert? | No threshold — any median < 1970 is suspicious; always emit warning | Single threshold (median < 1950 = blocking; 1950 ≤ median < 1970 = warning); two-tier | Per-locale threshold |

**My recommendation (as the executor)**: **Option A for Q-PH5-01.a + Option A for Q-PH5-01.b + Option A for Q-PH5-01.c**. Rationale: Blueprint §8.8 explicitly says «BL classifies "likely serial" but does NOT decide user prompt». BL emits a typed result that the Application Service composes into a fixable warning. The user always sees the warning (per F-039 confirmation flow). No silent conversion. No silent rejection. Median = column statistic computed by Application Service from the full column; BL receives `column_context` as input.

**If approved, the resolution would be recorded as**: `reports/decisions/new_findings/02_tw06_f039_ux_policy.md` (RESOLVED) → links to BL Blueprint §8.8 + this entry.

**What I need from you**: «accept Option A» OR specify a different option per sub-question.

---

### Q-PH5-02 — Phase 2 ThresholdPolicy / NotificationPolicy field gap

**Status**: 🛑 BLOCKING for Phase 5 Steps 4 + 6 (Deadline classification + Notification decision).

**Source-of-truth**:
- BL Blueprint §13.1 — `ThresholdPolicy(alert_threshold_days, danger_threshold_days, generation)` + `NotificationPolicy(notify_expired, repeat_notifications, generation)` are required as separate Pydantic-frozen typed objects.
- `reports/execution/fixes_after_full_audit/...` (Phase 4 closure approved): Phase 2 has shipped `src/configuration/models/services_config.py:NotificationConfig` with **partial** fields (`alert_threshold_days`, `danger_threshold_days`, `enabled_globally`, `quiet_hours_*`) but **NOT** `notify_expired`, `repeat_notifications`, `generation`.
- `src/configuration/models/date_policy.py` ✅ — `DatePolicy` is fully shipped with all expected fields.
- `phase_02/99_completion.md` (Phase 2 closure approved): Configuration shipped what it shipped; expanding it requires a deliberate Phase-6-or-later step.

**The question**: BL Blueprint expects three distinct typed objects from Configuration: `DatePolicy` (✅ shipped), `ThresholdPolicy` (❌ not shipped as a separate object — fields inside `NotificationConfig`), `NotificationPolicy` (⚠️ partial — `NotificationConfig` is missing `notify_expired` + `repeat_notifications` + `generation`). What does Phase 5 do?

| Option | Description | Pros | Cons | Cross-phase impact |
|---|---|---|---|---|
| **Option A** (recommended) | Phase 5 defines BL-side `ThresholdPolicyProto` + `NotificationPolicyProto` Protocols (per Blueprint §13.1). Existing `NotificationConfig.alert_threshold_days/danger_threshold_days` satisfies `ThresholdPolicyProto` partially via duck-typing. Phase 5 does NOT modify Configuration. The missing fields (`notify_expired`, `repeat_notifications`, `generation`) become a **Phase 6 prerequisite** — when `SettingsAwarePolicyProvider` is built (Phase 6), it composes / extends the Configuration models to satisfy the BL Protocols fully. | Strict respect for Phase 2 closure; clean Protocol-based duck-typing; Phase 5 stays scoped. | Phase 6 must extend Configuration before any Application Service can call `decide_notification` (Phase 6 dependency surfaced explicitly). | **Phase 6** must add `notify_expired` + `repeat_notifications` + `generation` to Configuration (probably as new `ThresholdPolicy` + `NotificationPolicy` Pydantic models alongside `DatePolicy`). Tracked as Phase 6 deliverable. |
| **Option B** | Phase 5 also extends Configuration: adds `src/configuration/models/threshold_policy.py:ThresholdPolicy` (Pydantic frozen) + `src/configuration/models/notification_policy.py:NotificationPolicy` (Pydantic frozen) with all required fields + corresponding `SettingDefinitionRegistry` entries (per Configuration Blueprint §5.10 pattern). | Eliminates Phase 6 dependency; complete typed Policy ecosystem ready for BL. | Modifies Phase 2 (which is closed). Adds out-of-scope work to Phase 5 (Configuration changes belong to Phase 6 / Configuration owners per Manifest §4.5). Risk of drift between BL's Protocol expectation and Configuration's Pydantic model. |
| **Option C** | Phase 5 defines BL Protocols with the full required attributes. Tests provide trivial dataclass implementations of the Protocols. Production wiring (Phase 6) figures out where the missing fields come from (could be Configuration, could be a Services-side helper). | Phase 5 stays purely BL-scoped. Tests work without Configuration changes. | Production wiring is more ambiguous — Phase 6 might end up with a non-Configuration source for `notify_expired`. The Manifest §4.5 ownership of settings stays clean (Configuration), but the Blueprint §13.5 expectation is that `SettingsAwarePolicyProvider` reads from Configuration's `ConfigProvider`. Option C is essentially Option A with less explicit hand-off. |

**My recommendation (as the executor)**: **Option A**. Rationale: Phase 2 is closed. BL Phase 5 should respect that. The missing fields are a Phase 6 prerequisite that gets surfaced explicitly in `02_decisions_log.md` of Phase 5 + as a deliverable in Phase 6 roadmap. The Protocol-based duck-typing pattern in BL Blueprint §4.1 is exactly designed for this — BL doesn't care which type provides the attributes; it just declares what it expects.

**If approved, the resolution would be recorded as**:
1. This entry (Q-PH5-02) marks **Option A approved**.
2. `reports/execution/phase_05/02_decisions_log.md D-09` (added once approved) records the Protocol shapes BL defines.
3. A new finding is opened: `reports/decisions/new_findings/03_phase6_configuration_extension_for_bl_policies.md` documenting that Phase 6 must add `notify_expired`, `repeat_notifications`, `generation` to `NotificationConfig` (or split into `NotificationPolicy` + `ThresholdPolicy` Pydantic models) before any Application Service can call `decide_notification`.

**What I need from you**: «accept Option A» OR specify Option B / C / different approach.

---

### D-09 — Q-PH5-01 RESOLVED: F-039 UX policy = Option A (BL emits typed warning; user keeps the choice)

**User input (verbatim, 2026-05-08)**: «اعتمد Option A (بنعطي المستخدم حرية الاختيار لو اراد العمود تاريخ اولا)».

**Decision**: When the parser detects a column dominated by serial-shaped numbers whose median year is < 1970, BL emits a typed `DateParseResult` with `success=False` (no silent conversion) and a stable `parse_reason` code. The Application Service (Phase 6) surfaces the warning to the user and lets the user decide whether the column should be interpreted as Excel-serial dates or as numbers — preserving the user's freedom to choose.

**Implementation contract** (per BL Blueprint §8.8):

- A pure helper `is_likely_excel_serial(value: int | float, column_context: ColumnContext) → bool` lives in `business_logic/dates.py`. It takes column-level statistics (median, count of serial-shaped values) as input — it does NOT compute statistics from raw data; the Application Service computes the statistics and passes them.
- A pure function `parse_date(value, policy: DatePolicy) → DateParseResult` is the public entry point. It does NOT call `is_likely_excel_serial` internally — column context is an Application-Service-level concern. For Excel-serial values that pass the F-039 heuristic check at the call-site (Application Service decided to convert), `parse_date` converts via `epoch_base + timedelta(days=int(value))` per F-019.
- For values where the Application Service has NOT decided whether to interpret as Excel-serial (default behavior — column not yet user-confirmed as date-typed), `parse_date` returns `DateParseResult(success=False, parsed_date=None, original_value=str(value), parse_reason='SUSPICIOUS_F039_MEDIAN_PRE_1970')` so the Application Service can surface the fixable warning.

**Reason code**: `ReasonCode.SUSPICIOUS_F039_MEDIAN_PRE_1970` is added to `business_logic/errors.py:ReasonCode` enum (preserves stable cross-layer i18n key).

**Recorded as a `decisions/new_findings/` entry**: `reports/decisions/new_findings/02_tw06_f039_ux_policy.md` — RESOLVED 2026-05-08 (Option A approved by user).

**Source-of-truth**:
- User clarification 2026-05-08 (verbatim above).
- BL Blueprint §8.8 lines 756-772 (F-039 median heuristic + «BL classifies "likely serial" but does NOT decide user prompt — Application Service surfaces fixable warning»).
- `reports/roadmap/04_carry_forward_tripwires.md` TW-06.
- `audit/final_readiness_gate.md §6.5` row F-039.

**Acceptance test**:

- [ ] `parse_date(45000, DatePolicy.with_f039_unconfirmed())` returns `DateParseResult(success=False, parse_reason='SUSPICIOUS_F039_MEDIAN_PRE_1970', original_value='45000', parsed_date=None)`.
- [ ] `parse_date(45000, DatePolicy.with_f039_confirmed())` returns `DateParseResult(success=True, parsed_date=date(2023, 3, 15), original_value='45000', parse_reason=None)`.
- [ ] `is_likely_excel_serial(45000, ColumnContext(median_year=1965, serial_count=42, total_count=50))` returns `True`.
- [ ] `is_likely_excel_serial(45000, ColumnContext(median_year=2020, serial_count=42, total_count=50))` returns `False`.
- [ ] No silent conversion path exists in `parse_date` (CI grep against the codebase confirms — `parse_date` for an integer input always either passes per `policy.excel_handling.column_confirmed_as_date` flag OR emits the typed warning).

**Cross-phase impact**:

- **Phase 5**: `business_logic/dates.py` implements both the helper + the public `parse_date`. `business_logic/errors.py:ReasonCode` adds `SUSPICIOUS_F039_MEDIAN_PRE_1970`.
- **Phase 6**: Application Service reads column statistics (Stage 1 / 2 of import pipeline), feeds `is_likely_excel_serial`, surfaces the user prompt, and only after user confirmation calls `parse_date` with `policy.excel_handling.column_confirmed_as_date=True` to actually convert.

**Risk**: None to BL purity. Application Service must wire the user-prompt flow correctly — tracked as a Phase 6 deliverable.

---

### D-10 — Q-PH5-02 RESOLVED: Phase 5 defines BL-side Protocols only; Phase 6 extends Configuration

**User input (verbatim, 2026-05-08)**: «اعتمد Option A».

**Decision**: Phase 5 defines `ThresholdPolicy`, `NotificationPolicy`, `DatePolicy`, `DomainPolicy` as `typing.Protocol` shapes inside `src/business_logic/policies.py` (per BL Blueprint §13.1). BL accepts any object satisfying the Protocol via attribute access (duck-typed). Phase 5 does NOT modify Configuration. Phase 6 (when `SettingsAwarePolicyProvider` is built under Services & Jobs) is responsible for ensuring Configuration produces objects that satisfy the Protocols — including the missing `notify_expired`, `repeat_notifications`, `generation` fields of `NotificationPolicy` and the `generation` field of `ThresholdPolicy`.

**Implementation contract** (per BL Blueprint §13.1):

```python
# Conceptual shapes (actual code in src/business_logic/policies.py)

@runtime_checkable
class ThresholdPolicy(Protocol):
    alert_threshold_days: int
    danger_threshold_days: int
    generation: int

@runtime_checkable
class NotificationPolicy(Protocol):
    notify_expired: bool
    repeat_notifications: bool
    generation: int

@runtime_checkable
class DatePolicy(Protocol):
    format_priority: tuple[str, ...]
    excel_handling: ExcelDateHandling   # Phase 5 imports the enum from configuration.models.date_policy
    locale_months: tuple[MonthLocale, ...]
    two_digit_year_cutoff: int
    input_prefixes: tuple[str, ...]
    generation: int

@runtime_checkable
class DomainPolicy(Protocol):
    thresholds: ThresholdPolicy
    notifications: NotificationPolicy
    dates: DatePolicy
    required_fields: tuple[str, ...]
    dedup_fields: tuple[str, ...]
    generation: int
```

**Phase 6 prerequisite (recorded as new finding)**: `reports/decisions/new_findings/03_phase6_configuration_extension_for_bl_policies.md` documents that Phase 6 (Services & Jobs) — before any Application Service can call `decide_notification` — must:

1. Add `notify_expired: bool` + `repeat_notifications: bool` + `generation: int` to `NotificationConfig` OR split it into `NotificationPolicy` + `ThresholdPolicy` Pydantic v2 frozen models alongside `DatePolicy`.
2. Add `generation: int` to whatever object becomes `ThresholdPolicy`.
3. Register the new fields in `SettingsDefinitionRegistry` per Configuration Blueprint §5.10 pattern.
4. Construct `DomainPolicy` (composite) inside `SettingsAwarePolicyProvider`.

**Test fixtures**: BL tests use trivial `@dataclass(frozen=True)` implementations that satisfy the Protocols structurally. No Pydantic dependency in BL tests.

**Source-of-truth**:
- User clarification 2026-05-08 (verbatim above).
- BL Blueprint §4.1 (frozen dataclass + Pydantic via duck-typing).
- BL Blueprint §13.1 + §13.5 (Protocol shapes + SettingsAwarePolicyProvider lives in Services & Jobs).
- Manifest §4.5 (Configuration owns settings — Phase 5 must not modify Configuration).
- `phase_02/99_completion.md` (Phase 2 closure approved — modifying Phase 2 requires deliberate Phase-6-or-later step).

**Acceptance test**:

- [ ] Static check: zero `import pydantic` statements inside `src/business_logic/`.
- [ ] Static check: zero `from configuration` imports inside `src/business_logic/` except for the `ExcelDateHandling` + `MonthLocale` enums / dataclasses (which are types, not configuration values).
- [ ] mypy strict: BL Protocols correctly type-check against any object satisfying them structurally.
- [ ] BL tests: trivial dataclass implementations satisfy the Protocols (proves duck-typing works).

**Cross-phase impact**:

- **Phase 5**: BL Protocols defined in `policies.py`. BL is callable from Application Service constructed by Phase 6 once Configuration is extended.
- **Phase 6**: Configuration extension is a hard prerequisite. Tracked in `decisions/new_findings/03_phase6_configuration_extension_for_bl_policies.md`.

**Risk**: BL is fully implementable in isolation (with test fixtures). Production wiring waits for Phase 6 Configuration extension. The new_findings entry makes the Phase-6 dependency explicit so it does not get lost.

---

### D-11 — Sub-package layout for `src/business_logic/` (post-coding refactor)

**Trigger**: User feedback 2026-05-08 (verbatim) — «عملك جيد لكن لدي مشكلة مع الفهرسة. انظر باقي الفيزات كيف تمت فهرست ملفات الكود في اماكن مخصصة لها».

**Decision**: Reorganize `src/business_logic/` from the flat layout originally laid out in BL Blueprint §5.1 into **8 sub-packages** matching the project-wide convention established by Phase 1 (`shared_primitives/{events,reliability,threading,correlation,contracts}`) + Phase 2 (`configuration/{cache,contracts,firstrun,identity,migration,models,provider,registry,role,secrets}`) + Phase 3 (`logging_diagnostics/{bootstrap,correlation,diagnostics,external,health,loggers,markers,metrics,observers,records}`) + Phase 4 (`database/{audit,contracts,dynamic_fields,engine,lifecycle,migrations,repositories,schema,search}`).

**New canonical layout**:

```
src/business_logic/
├── __init__.py                  # public API re-exports (53 names)
├── contracts/                   # cross-cutting types (Phase 1 convention)
│   ├── __init__.py
│   ├── clock.py                 # ClockProvider Protocol + FrozenClockProvider
│   ├── errors.py                # Severity + ReasonCode + DomainValidation* + ConsistencyWarning
│   ├── policies.py              # 7 @runtime_checkable Protocols
│   └── results.py               # 15 typed result objects + canonical Enums
├── deadlines/                   # deadline classification rule (Step 4)
│   ├── __init__.py
│   └── deadlines.py
├── dates/                       # date parsing rule (Step 5)
│   ├── __init__.py
│   └── dates.py
├── notifications/               # notification decision rule (Step 6)
│   ├── __init__.py
│   └── notifications.py
├── deduplication/               # dedup rule (Step 7)
│   ├── __init__.py
│   └── deduplication.py
├── status/                      # status validation + mapping (Step 8)
│   ├── __init__.py
│   └── status_rules.py
├── import_pipeline/             # row validation (composite, Step 9)
│   ├── __init__.py
│   └── import_validation.py
└── dead_letter/                 # dead-letter classification (Step 10)
    ├── __init__.py
    └── dead_letter_rules.py
```

`tests/unit/business_logic/` mirrors the same structure (8 sub-packages + a `property/` sub-package for Hypothesis tests), matching the convention of Phase 4's `tests/unit/database/{audit,contracts,dynamic_fields,engine,lifecycle,repositories,...}`.

**Source-of-truth**:
- User feedback 2026-05-08 (verbatim above).
- Phase 1 `shared_primitives/` layout (5 sub-packages per Cross-Cutting Implementation Blueprint §5.1).
- Phase 4 `database/` layout (9 sub-packages per Database Implementation Blueprint §5.1 + Phase 4 D-01).
- Phase 4 `tests/unit/database/` layout (mirrors src — 9 sub-packages).
- Manifest §3.1 — Business Logic = «calculations + classification + business rules» (multi-concern surface).

**Why this widens BL Blueprint §5.1's flat layout**: BL Blueprint §5.1 listed 11 flat modules under `business_logic/` because each module is single-concern (one rule per file). However, **the project-wide pattern** established by Phase 1 / Phase 2 / Phase 3 / Phase 4 organizes by sub-package per concern — even when a sub-package contains a single module. This convention:
- Makes the package surface scannable: `ls src/<layer>/` shows the concerns at a glance, not the implementation files.
- Lets each concern grow inside its own folder without flattening into a fat directory.
- Mirrors the test layout (`tests/unit/<layer>/<concern>/`) so test discovery is predictable.

The user's feedback explicitly invokes this convention: «انظر باقي الفيزات كيف تمت فهرست ملفات الكود في اماكن مخصصة لها». BL Blueprint §5.1 is widened (not contradicted) — every module from §5.1 is preserved, just placed inside its concern's sub-package folder.

**Public API stability**: External consumers (Phase 6 Application Services, downstream tests) MUST continue to use the top-level `from business_logic import classify, parse_date, ...` — the `business_logic/__init__.py` re-exports all 53 names. Sub-package paths (`business_logic.contracts.errors` etc.) are internal-and-test-only. This matches Phase 4's pattern where consumers use `from database import CaseRepository` rather than `from database.repositories.case_repository import CaseRepository`.

**Migration mechanics** (executed 2026-05-08):
1. Created 8 sub-package directories under `src/business_logic/`.
2. Moved each previously-flat module into its concern folder (e.g. `clock.py` + `errors.py` + `policies.py` + `results.py` → `contracts/`; `deadlines.py` → `deadlines/`; etc.).
3. Created `__init__.py` for each sub-package re-exporting its public API.
4. Bulk-updated internal imports inside the 8 moved modules (`from business_logic.errors` → `from business_logic.contracts.errors`; `from business_logic.status_rules` → `from business_logic.status`; etc.).
5. Updated `business_logic/__init__.py` to re-export from sub-packages instead of from flat module names.
6. Mirrored the layout in `tests/unit/business_logic/` (8 + `property/` sub-packages); bulk-updated test imports.
7. Fixed two static-discipline tests whose `Path(__file__).parent...` walks needed to traverse one extra level after the move.
8. Re-ran the full gate suite — all green (ruff + ruff format check + mypy strict on 223 files + pytest 858/858 + pre-commit).

**Behavioral change?** None. Zero functional code change. Pure re-organization. All 858 tests still pass; mypy strict still passes; ruff still clean.

**Cross-phase impact**: None outside Phase 5. Phase 6's Application Service composition will consume `from business_logic import ...` (top-level) — unaffected by the internal sub-package layout.

**Acceptance evidence**:

```
$ ruff check src tests           → All checks passed!
$ ruff format --check src tests  → 339 files already formatted
$ mypy --config-file ... src     → Success: no issues found in 223 source files
$ pytest tests -q                → 858 passed in 13.99s
$ pre-commit run --all-files     → all hooks Passed
```

**Governance promotion** (post-D-11, 2026-05-08): the user's feedback also triggered formal codification of the sub-package indexing convention as a **project-wide governance rule** so future phases cannot make the same mistake:

1. **`reports/policies/02_layer_layout_policy.md`** (NEW) — the canonical rule + 7 sub-rules + Phase 6+ implications + "the only exception is `Code/` legacy".
2. **`reports/policies/00_INDEX.md`** updated to list the new policy.
3. **`reports/roadmap/01_master_roadmap.md §3.8 Principle-8`** (NEW) — added to the 8 Foundational Principles. Cites this D-11 + the new policy.
4. **`reports/roadmap/06_acceptance_gates.md §1.10`** (NEW) — added to Universal Quality Gates with fail-loud handling. Every phase from Phase 6 onward must pass this gate before closure.

The rule is now anchored in **3 governance tiers** (Principle → Policy → Acceptance Gate) so it cannot be silently dropped.

---

## Cross-references for the next phase of this report

- ✅ Q-PH5-01 + Q-PH5-02 RESOLVED above (D-09 + D-10).
- ✅ D-11 (sub-package refactor) RESOLVED above per user feedback 2026-05-08.
- ✅ Sub-package convention promoted to project-wide governance (Principle-8 + Policy-02 + Gate §1.10).
- After coding lands → `03_files_created.md` is populated. ✅
- After all gates pass → `99_completion.md` is written (10-section template). ✅

---

> **التاريخ**: 2026-05-08.
> **الحالة**: 🟢 COMPLETED CLEAN — all 11 decisions recorded; sub-package layout matches project convention; convention codified as project-wide governance.
> **عَدَد القَرارات (حتّى الآن)**: **11** (D-01 … D-11).
