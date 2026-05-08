# Phase 5 — Evidence Log

> **Purpose**: ما قُرِئ قَبل بَدء التَنفيذ. كل قَرار يَستَنِد إلى مَصدَر مُتَحَقَّق منه.
> **القاعِدَة (per user directive 2026-05-08)**: لا قَرار بدون citation. لا تَنفيذ بدون evidence.
> **التاريخ**: 2026-05-08.

---

## 0. Discovery: where the canonical source-of-truth lives

The roadmap files in `reports/roadmap/phases/` cite paths like `layers/03_business_logic/future/01_*.md`. A first-pass search inside `RenewedProject/` returned no matches — the canonical Blueprints + Architecture + Manifest live **one directory up** at:

```
C:/Users/Aliodeh/Desktop/refactor/
├── 00_cross_reference_audit.md
├── Code/                              ← legacy code (read-only per policies/01)
├── RenewedProject/                    ← the rewrite (project root)
├── audit/                             ← audit reports (final_readiness_gate.md etc.)
├── layers/                            ← THE BLUEPRINTS + ARCHITECTURE + MANIFEST
└── plan.md
```

All citations in this evidence log resolve against absolute paths under `C:/Users/Aliodeh/Desktop/refactor/layers/`, `C:/Users/Aliodeh/Desktop/refactor/audit/`, or the local `RenewedProject/` reports + src trees.

---

## 1. Roadmap (full read)

| Document | Lines Read | Findings |
|----------|-----------|----------|
| `reports/roadmap/phases/phase_05_business_logic.md` | 1-170 (full) | Phase 5 = Steps 1-10 of BL Blueprint §22.1; Step 11 → Phase 6; coding-time deps = Phase 2 only; deliverables map (10 modules); §6.1 BL purity acceptance + §6.2 domain logic behavior + §6.3 test coverage; tripwires TW-06 + TW-09; static-check rules per §9 (forbid Repository imports + event_bus + Reliability primitives + PyQt6 + utils legacy patterns); §9.2 RCG-005 / F-023 boundary discipline. |
| `reports/roadmap/02_phase_dependencies.md` | 1-313 (full) | Phase 5 coding-time deps = Phase 2 only; parallel-eligible with Phase 3 + Phase 4; Phase 5 + 6 dependency chain (Services → consumes BL functions); forbidden orderings (Pure BL functions before result models; Application Service composition before BL+Repository ready; Integration tests before unit tests; Coding before static checks; Dead-letter queue before Services queue lifecycle reviewed; Import validation before date parsing + dedup + status rules — §6 forbidden orderings). |
| `reports/roadmap/research/05_business_logic_evidence.md` | 1-60 (full) | Distillation: 14 steps verbatim from Blueprint §22.1; Phase 5 = Steps 1-10; Step 11 = Phase 6; II-04 — BL parallel-eligible with Database + Logging. |
| `reports/roadmap/research/11_implicit_inferences.md` | 1-406 (full) | All 13 implicit inferences (II-01 → II-13) accepted by user via Q-02 closure (`decisions/user_overrides/02_q02_implicit_inferences_accepted.md`). II-04 — BL parallel-eligible with Database + Logging. II-10 — Database step 9 = N/A (Path B / no legacy data). |
| `reports/roadmap/04_carry_forward_tripwires.md` | 1-192 (full) | TW-06 (F-039 1970 false-positive — UX policy decision pending per audit cross-reference §F-027) — relevant Phase 5 + Phase 6. Mitigation: «UX policy decision via `decisions/user_overrides/` أَو `decisions/new_findings/` قبل Step 5 (Date parsing). Phase 5 يَنتَظِر decision لو needed». TW-09 (anti-patterns) — relevant every phase. |
| `reports/roadmap/06_acceptance_gates.md` | 1-283 (full) | §1 Universal Quality Gates (1.1-1.9) — applicable to Phase 5; §2 per-phase gates table — Phase 5 sources `03_business_logic/future/00_*.md` § Acceptance + `01_*.md §22.2`; §4.1-§4.2 test categories + coverage targets — BL coverage ≥ 90% line per `06_acceptance_gates.md §4.2`; §5 gate failure behavior — phase does NOT complete on gate failure. |

---

## 2. Business Logic Future Architecture (`layers/03_business_logic/future/00_business_logic_future_architecture.md`, 1637 lines, full read)

| Section | Lines | Key Finding |
|---------|-------|-------------|
| §1 Purpose | 9-37 | BL = single owner of domain rules — not orchestration / storage / UI / transport. |
| §2 Current Lessons | 39-294 | Reference modules (role models): `deadline_status.py` 139 lines pure (§2.2); `date_utils.py` 811 lines clean (§2.3); `colors.py` 194 lines DI pattern (kept as cosmetic — UI-owned in future). Anti-patterns: `logic.py` 1,029-line fat module (§2.15); domain → repository imports (§2.11); module-level globals (§2.15.3); circular cases_db ↔ logic (§2.15.5); schema awareness in BL (`notification_dead_letter` SQL — §2.15.6). 35+ historical bugs to remember (§2.16) including atomicity (F-001 / F-011 / LGC-01 / C-1) + failure recovery (F-01 / G-1 / CLI-06 / L-3 / L-4 / F-006 / H-1 / H-2) + cache correctness (M-01 / HI-1 / HI-2 / HI-3 / 2026-04-23) + validation (CR-4 / L-2 / L-5 / CLI-07) + resilience (CR-05 / F-03 / F-25 / L-7). |
| §3 Future Responsibility | 297-345 | What BL owns (18 items): Deadline classification rules; deadline status semantics + 5-state enum + canonical ordering; days-remaining pure function; notification eligibility rules + categories (URGENT/NORMAL/SUPPRESSED); EXPIRED unlimited (audit-pinned); DANGER/WARNING/SAFE/NA semantics + ordering; date normalization policy as domain rule (DD/MM/YYYY); domain validation rules; import-row validation semantics; duplicate detection semantics (3-tuple LOWER(TRIM)); status transition rules (open scope); **dead-letter domain disposition rules** (RCG-005 / F-023 — NOT a Cross-Cutting Reliability primitive); pure decision tables; rule outputs as typed result objects; domain inconsistency detection (CLI-07); threshold clamp invariants (CR-4); per-scope rule application via explicit `IdentityContext.scope` parameter. |
| §4 Out of Scope | 347-389 | What BL does NOT own: Database storage / SQL / transactions / repositories; UI rendering / dialog behavior; Communication transport; Scheduler execution; background job orchestration; notification dispatch (Services); File I/O; Excel reading/writing; Config storage; Secret storage; current user / IP / scope storage (Configuration); audit row storage (Database); Logging infrastructure. |
| §5 Ownership Decisions | 392-423 | 25-row decisions table — every concern with Owner + Consumers + Current behavior + Future decision + Risk + Acceptance criteria. Critical entries: #1 Deadline classification (BL pure — preserved); #6 Threshold values source (Configuration produces `ThresholdPolicy`); #7 Notification decision (BL pure rule + decision table); #10 Dead-letter domain disposition (BL — pure domain rule, NOT Reliability primitive); #18 Color/category mapping (NOT BL-owned — UI/Display); #25 Retry/circuit-breaker decisions (Cross-Cutting Reliability primitives, NOT BL). |
| §6 Domain Model + Rule Boundaries | 425-535 | Conceptual data shapes (no code): `CaseDeadlineInput`, `NotificationDecisionInput`, `ImportRowInput`, `RuleContext`, `DeadlineStatusResult`, `NotificationDecision`, `ImportValidationResult`, `DomainValidationError`, `DeadLetterDisposition`. Policies: `ThresholdPolicy`, `NotificationPolicy`, `DatePolicy`, `DomainPolicy` (composite). What should NOT be in domain inputs (no Repository instances, no Connection objects, no ContextVars, no settings dict, no DB row IDs without context, no UI state). |
| §7 Deadline Classification | 538-639 | Pure function `classify(input: CaseDeadlineInput) → DeadlineStatusResult`; `current_date` MUST be parameter (not `date.today()`); CR-4 clamp inside `classify` (idempotent); EXPIRED no grace window (audit-pinned); DANGER inclusive of 0; NA wins over deadline; CLI-07 inconsistency warning surfaced as typed `consistency_warning` field — NOT logged inside BL (caller may dedup). |
| §8 Notification Decision | 642-744 | Pure rule `decide_notification(input) → NotificationDecision`; categories URGENT (EXPIRED + notify_expired=True / DANGER) / NORMAL (WARNING) / SUPPRESSED; EXPIRED unlimited (per audit 2026-04-19); same-cycle idempotency via `cycle_context.added_ids: frozenset[int]` (BL does NOT mutate); 3-concept dedup (daily / same-cycle / other) per RCG-006 / F-025. |
| §9 Date Parsing + Normalization | 747-822 | Pure function `parse_date(input, policy: DatePolicy) → DateParseResult`; never raises (preserved from current `to_date`); 13 format groups (per Batch 6 / F-024); DD/MM/YYYY default; Excel epoch base **`1899-12-30`** (canonical per RCG-005 / F-019 — NOT 1900-01-01); Arabic months via `policy.locale_months`; two-digit year cutoff configurable (default 2069); F-039 median heuristic surfaces warning (not silent conversion). |
| §10 Import Validation | 825-911 | Pure function `validate_case_row(input) → ImportValidationResult`; blocking errors vs fixable warnings vs informational; calls `parse_date`, `compute_dedup_key`, `validate_status_value`; Application Service queries DB for actual duplicates (BL does NOT). |
| §11 Status + Domain Validation | 913-967 | Pure functions `validate_status_value(input) → ValidationResult` + `map_status_for_import(input) → MappingResult`; length 1-100; allowed chars (letters / digits / spaces / hyphens / Arabic chars); NULL byte rejection (F-15); case-insensitive uniqueness signal; status transitions = open question (default: no restrictions). |
| §12 Settings / Policy Consumption | 970-1039 | BL must NOT import config modules (5 forbidden patterns per §12.1); Configuration produces typed Policies; Application Service injects via `SettingsAwarePolicyProvider`; BL pure (no caching). |
| §13 Repository / Database Boundary | 1042-1144 | BL never imports Repository; Application Service composes (full code-style example in §13.5 — Repository read → BL evaluate → Repository write within transaction). |
| §14 Services & Jobs Boundary | 1146-1213 | Services owns scheduler / cycle / dispatch / queue / dead-letter persistence; BL provides decisions only. RCG-005 / F-023 — Cross-Cutting Reliability primitives are operational state machines (CLOSED/OPEN/HALF_OPEN); BL `classify_dead_letter` is a **pure domain disposition rule** (different question; stacked, not duplicated). |
| §15 UI Boundary | 1216-1259 | UI consumes typed BL outputs via Application Service; UI does NOT recalculate; UI does NOT duplicate validation; UI translates errors via i18n catalog. |
| §16 Communication Boundary | 1263-1294 | RPC endpoints expose Application Service operations (NOT raw BL); transport validates input shape only. |
| §17 Error + Failure Behavior | 1297-1325 | BL pure functions never raise; errors/warnings = typed result fields; logs WARN/ERROR (bounded dedup) for invariant violations; Application Service decides user-visible response. |
| §18 Anti-patterns Avoided | 1328-1346 | 14 anti-patterns from current explicitly listed with future avoidance pattern. |
| §19 Required Behavioral Guarantees | 1349-1370 | 18 guarantees with Future requirement + Owner + Acceptance criteria. |
| §20 Technology / Representation Decisions | 1373-1454 | Pure functions; typed immutable result objects; explicit policy inputs; CR-4 clamp; decision tables; errors as typed result fields not exceptions; ClockProvider for current date. |
| §21 Acceptance Criteria | 1457-1534 | 10 sub-sections with explicit checkboxes. |
| §22 Open Questions | 1538-1599 | 9 open questions — most non-blocking. The only Phase-5-blocker on this list is the framework choice (resolved by Blueprint §4 = frozen dataclass). |
| §23 Closure | 1562-1637 | Decisions made: 13 architecture-level decisions ready for implementation blueprint. |

---

## 3. Business Logic Implementation Blueprint (`layers/03_business_logic/future/01_business_logic_implementation_blueprint.md`, 2637 lines, full read)

| Section | Lines | Key Finding |
|---------|-------|-------------|
| §1 Purpose | 9-33 | Bridge between approved architecture and code. |
| §2 Approved Architecture Inputs | 35-60 | 13 architecture decisions inherited; 4 open architecture items closed in this blueprint (representation framework, Application Service boundary location, module layout, dead-letter ownership precise split). |
| §3 Implementation Principles | 63-142 | 16 sub-principles. The forbidden patterns are exhaustive: §3.1 no `from modules import (cases_db / history_db / column_meta_db / settings_db / status_db)`; §3.2 no SQL; §3.3 no Configuration imports; §3.4 no Database engine imports; §3.5 no `date.today()` / `datetime.now()` / `time.time()`; §3.6 no mutable module-level rule state; §3.7 no UI imports; §3.8 no Services orchestration imports; §3.9 no event_bus publishing; §3.10 no dead-letter queue storage; §3.11 no transaction handling; §3.12 no raw dicts as public domain results; §3.13 every rule deterministic; §3.14 every rule has table-driven tests; §3.15 every policy is explicit input; §3.16 every error/warning is typed. |
| §4 Recommended Representation Stack | 145-211 | **Decision: frozen dataclasses (Python stdlib `@dataclass(frozen=True, slots=True)`) for BL-internal types + Enums for categories/statuses/reason codes + accept Pydantic-produced policies from Configuration boundary via Protocol duck-typing**. NOT Pydantic v2 throughout BL. NOT attrs. NOT TypedDict. NOT raw dicts. Justified: pure functions don't need runtime validation; smooth Configuration-Pydantic integration via duck-typing; lightweight; framework-independent. |
| §5 Domain Package / Module Layout | 214-333 | 11 conceptual modules under `business_logic/` per Blueprint §5.1: `__init__.py`, `deadlines.py`, `notifications.py`, `dates.py`, `import_validation.py`, `status_rules.py`, `deduplication.py`, `dead_letter_rules.py`, `policies.py`, `results.py`, `errors.py`, `clock.py`. Per-module: responsibility + public API + allowed imports + forbidden imports + tests. Soft target ≤ 400 lines per module. |
| §6 Application Service Boundary | 336-538 | Application Services = thin orchestration under Services & Jobs (NOT a new layer). Conceptual examples: `CaseApplicationService`, `ImportApplicationService`, `NotificationCycleService`, `CaseQueryService`, `SettingsAwarePolicyProvider`. **Step 11 deferred to Phase 6** — code waits for Services & Jobs/future implementation review. Pure BL coding (Steps 1-10) can proceed immediately. |
| §7 Deadline Classification | 541-662 | `CaseDeadlineInput(deadline_date, is_na, current_date, policy, scope)` → `DeadlineStatusResult(status, days_remaining, consistency_warning)`. Canonical ordering `NA < EXPIRED < DANGER < WARNING < SAFE`. CR-4 clamp inside `classify` (idempotent). 7 status tests + CR-4 clamp test + CR-4 collapse test + CLI-07 test + determinism test + boundary tests + no `date.today()` test. |
| §8 Date Parsing | 665-859 | `parse_date(value, policy: DatePolicy) → DateParseResult(success, parsed_date, original_value, parse_reason)`. 13 format groups (RCG-005 / F-024 canonical): ISO numeric, European numeric, Two-digit year, English named months, Arabic named months, Ordinals, Excel serial (canonical base **`1899-12-30`** per RCG-005 / F-019), ISO datetime, Pandas Timestamp / NaT passthrough, Python date / datetime passthrough, Prefixed (per `policy.input_prefixes` per §8.4a / RCG-004 / F-018), Persian / Arabic-Indic digits, Mixed whitespace. F-039 median heuristic produces warning (not silent conversion). Public API never raises. |
| §9 Notification Decision | 862-1039 | `NotificationDecisionInput(case_id, case_status, notified_today, policy, cycle_context, current_date)` → `NotificationDecision(should_notify, category, reason_code)`. EXPIRED dedup model (RCG-006 / F-025): 3 independently-named concepts (daily-dedup, same-cycle idempotency, other dedups) — `notified_today` NEVER suppresses EXPIRED-with-NOTIFY_EXPIRED; `added_ids` cycle dedup applies uniformly to all cases. Canonical 5-step evaluation order. Reason codes per §9.6 enum (12 values). |
| §10 Import Validation | 1042-1172 | `ImportRowInput(row_data, column_mapping, policy, scope, current_date)` → `ImportValidationResult(is_valid, errors, warnings, normalized_row)`. Blocking errors vs fixable warnings vs informational. Calls `parse_date`, `compute_dedup_key`, `validate_status_value`, `map_status_for_import`. Repository.find_duplicates_by_key called by Application Service (NOT BL). |
| §11 Deduplication | 1175-1262 | `compute_dedup_key(input: CaseDedupInput) → DedupKey(scope, values, is_essential_complete)`. 3-tuple `(LOWER(TRIM(trademark_name)), LOWER(TRIM(app_no)), LOWER(TRIM(country)))` per current. NFC normalization (matches Database storage). Constraint match invariant (BL key matches DB partial unique index `WHERE deleted_at IS NULL`). |
| §12 Status + Domain Validation | 1265-1349 | `validate_status_value(input) → ValidationResult` + `map_status_for_import(input) → StatusMappingResult`. Length 1-100; allowed chars (letters / digits / spaces / hyphens / Arabic). MatchQuality enum (EXACT / CASE_INSENSITIVE / FUZZY / UNMATCHED). |
| §13 Policy Consumption | 1352-1438 | `ThresholdPolicy(alert_threshold_days, danger_threshold_days, generation)`; `NotificationPolicy(notify_expired, repeat_notifications, generation)`; `DatePolicy(format_priority, excel_handling, locale_months, two_digit_year_cutoff, input_prefixes, generation)`; `DomainPolicy(thresholds, notifications, dates, required_fields, dedup_fields, status_policy, generation)`. BL accepts via Protocol duck-typing (Pydantic from Configuration satisfies structurally). No BL cache. |
| §14 Dead-Letter Domain Disposition | 1442-1626 | RCG-005 / F-023 boundary: BL owns pure-function domain disposition (`classify_dead_letter`) returning `DeadLetterDisposition(action: DeadLetterDispositionAction, next_attempt_after, reason_code)`. `DeadLetterDispositionAction = RETRY_REQUESTED / GIVE_UP / LOG_ONLY`. `FailureReason` enum (10 values: NETWORK_TIMEOUT, TRANSPORT_ERROR, SERVER_REJECTED, SERVER_ERROR, AUTH_ERROR, CASE_NOT_FOUND, TOMBSTONE_RACE, USER_CANCELLED, PERMANENT_ERROR, UNKNOWN). Cross-Cutting Reliability primitives (RetryPolicy, RetryExecutor, etc.) are forbidden inside BL. Stacked-not-duplicated retry-loops. |
| §15 Error / Warning / Result Model | 1629-1734 | `DomainValidationError(code, field, message_key, context, severity=BLOCKING)`; `DomainValidationWarning(code, field, message_key, context, is_fixable, suggested_fix, severity=WARNING)`; `ConsistencyWarning(code, context, log_once_key)`; `ReasonCode` Enum (per-domain stable codes); `Severity` Enum (BLOCKING / WARNING / INFORMATIONAL). i18n message keys + context payloads (NOT pre-formatted strings). |
| §16 ClockProvider | 1737-1789 | `ClockProvider(Protocol)` with `today() → date`, `now_utc() → datetime`, `now_local() → datetime`. Defined in `business_logic/clock.py`. Implementation supplied by Lifecycle / Configuration (real clock OR test fixture). BL functions accept `current_date: date` parameter. |
| §17 Database Boundary | 1792-1929 | Forbidden imports + Application Service composes (code-style example) + computed/enriched fields flow + validation flow + OCC + generation guard + duplicate constraint + audit-with-operation flow. |
| §18 Services & Jobs Boundary | 1932-2012 | Scheduler check-cycle flow + import pipeline + cleanup/purge + retry/dead-letter. Services CAN do (5 categories) + MUST ask BL (5 categories) + MUST NOT decide (4 categories). |
| §19 UI Boundary | 2015-2073 | UI receives typed result objects + maps colors via UI-owned mapping + maps labels via i18n catalog + does NOT call BL directly. |
| §20 Communication Boundary | 2076-2124 | RPC endpoints call Application Services + transport validates shape only + no domain rule conditionals in handlers + no raw BL functions exposed. |
| §21 Testing | 2127-2178 | 25-guarantee × test-type matrix. Test categories: unit, table-driven, property-style (optional), contract, static / CI grep, integration through Application Service. Test infrastructure: FrozenClockProvider fixture, stub Repositories, Pydantic-compatible policy fixtures. |
| §22 Build Sequencing | 2181-2227 | 14 steps total; **Phase 5 = Steps 1-10**. §22.2 — why this order; §22.3 — what must NOT happen out of order. |
| §23 Forbidden Implementation Patterns | 2230-2261 | 25-pattern detection table (CI grep / static analysis / type check / code review). |
| §24 Decisions Made | 2264-2283 | 14 implementation decisions (representation stack, module layout, ASB location, deadline contract, date parsing contract, notification decision contract, import validation contract, deduplication contract, status validation contract, policy injection, dead-letter ownership, error/result model, clock approach, static enforcement, testing). |
| §25 Remaining Open Questions | 2286-2310 | 10 open questions — none blocks pure BL coding (Steps 1-10). Most defer to implementation phase. |
| §26 Review Notes Before Coding | 2313-2369 | 6 critical notes: Application Service boundary, dead-letter ownership (RCG-005 / F-023), EXPIRED behavior, no direct config/database, pure determinism, decision validity. |
| §27 Closure | 2372-2440 | Pure BL coding (Steps 1-10) can proceed; Step 11 waits for Services & Jobs implementation review. |
| Batch 6 Resolution Notes | 2443-2632 | F-018 (input_prefixes), F-019 (Excel epoch 1899-12-30), F-023 (dead-letter naming + boundary), F-024 (13-format scope), F-025 (EXPIRED dedup model). Each resolution = problem + root cause + options + chosen decision + why + files changed + cross-layer impact + verification + residual risk. |

---

## 4. Manifest (`layers/00_FUTURE_OWNERSHIP_MANIFEST.md`, 716 lines, BL-relevant sections read)

| Section | Lines | Finding |
|---------|-------|---------|
| §1 الغرض | 9-23 | Manifest = source of truth for ownership decisions before any layer's `future/` is written. |
| §2 القَواعِد الحاكِمَة | 27-69 | §2.1 الضَمان يَملِك قَبل الملف. §2.2 لكل invariant عابِر للطبقات owner واحد. §2.3 المالك يَملِك الـ contract + enforcement + documentation (NOT every line of code). §2.7 Shared ownership الحالي يَجِب تَفكيكه أو تَحويله إلى contract. §2.9 هذا الملف هو المَرجِع الأَعلى لقَواعِد ownership. |
| §3.1 Vertical Owners | 76-86 | Business Logic = "calculations + classification + business rules". |
| §3.2 Horizontal / Shared Foundation Owners | 89-106 | Reliability primitives + File Safety + Eventing + Security primitives + Operations / DR = horizontal categories (BL does NOT own these). |
| §4.1 history_db audit / AUDIT_LOG_FAILURE | 116-131 | 3-way split: Database storage + Logging semantics/observability + per-layer caller via contract. BL is one of the per-layer callers — **requests audit writes via Application Service contract** (BL does NOT directly write audit). Confirmed Batch 1 + 11. |
| §4.2 circuit_breaker | 134-145 | Reliability primitive (Horizontal) — BL does NOT own. Cross-Cutting Architecture §11 + §14.3 + Blueprint §17.3 canonical. Confirmed Batch 1. |
| §4.5 settings_db | 179-189 | Split: Configuration owns `SettingsDefinitionRegistry` (key namespace + DEFAULTS + ranges + ownership='local'/'shared'/'secret'); Database owns `SettingsStorageRepository` storage adapter. **BL consumes via SettingsAwarePolicyProvider injection (Phase 6)** — never imports settings_db. Confirmed Batch 6.5 + 7. |
| §4.10 notifier | 250-259 | 4-way split: Services dispatch orchestration; UI dialog rendering; **BL `_should_notify` decision** (per BL Blueprint §9.7 + §9.11); Database `mark_notified_batch` atomicity. Confirmed Batch 8. |
| §4.11 event_bus | 263-273 | Cross-Cutting Eventing primitive (Horizontal). BL does NOT publish or subscribe (per Cross-Cutting §19.2). Confirmed Batch 1. |
| §4.12 app_state ContextVars | 277-287 | Split per concern. **BL never reads ContextVars** — receives explicit `IdentityContext.scope` parameter (Configuration owns IdentityContext per Architecture §6.4 + §7.4). |
| §4.17 import pipeline | 347-357 | 5-way split confirmed Batch 6 + 8 + 12. **BL owns**: 13 date format groups + DatePolicy + Excel base 1899-12-30 + DeadLetterDisposition. `DatePolicy.input_prefixes` field added (Batch 6 / F-018). F-39 1970 false-positive preserved (per audit cross-reference §F-027 — UX policy decision pending). |
| §5 Cross-layer Invariants | 376-399 | 19 invariants — none BL-owned (BL is consumer / decision-provider). Most relevant to Phase 5: «notification eligibility (BL decides; Services dispatches)»; «duplicate detection (BL key; Database constraint enforces)»; «threshold clamp invariants (CR-4) preserved»; «deadline classification deterministic». |
| §6 Anti-patterns | 403-426 | 19 anti-patterns. Phase-5-relevant: monolithic main.py / fat repository / UI imports repositories / direct SQL outside repositories / module-level globals authoritative state / hidden comment-only contracts / hardcoded thresholds / direct UI calls from services / Service creates QDialog / F-008 marker overload (replaced by §8 prefix scheme). |
| §7.1 Technology open | 433-444 | Open: PostgreSQL vs SQLite (closed for Phase 4 — Q-01 PG only); ORM vs Core (closed for Phase 4 — A4 Core only). For BL: representation framework decided by Blueprint §4 (frozen dataclass). |
| §7.2 Layer structure closed | 448-454 | Reliability + Logging + audit + secret + path_safety + DR drill + event_bus all confirmed (BL is consumer of Reliability + Eventing — never owns them). |
| §8 Marker Naming Convention | 478-529 | BL prefix = `BL-NN`. Historical markers in `current/` not renamed. |
| §9 ترتيب future المقترح | 533-549 | Configuration & Identity / Database first → BL → Services → Communication → UI → Lifecycle → Logging. Phase 5 fits this sequence (Phase 4 = Database done; Phase 5 = BL ready). |

---

## 5. Cross-Cutting Architecture §19 (BL Boundary Discipline)

`layers/00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md §19` lines 1800-1845, full read.

| Sub-section | Finding |
|-------------|---------|
| §19 Consumers by Layer table — Business Logic row (line 1808) | «NEITHER publishes NOR subscribes (per BL future §3 — pure deterministic, no I/O). NEITHER imports Reliability **primitives** (`RetryPolicy` / `RetryExecutor` / `TimeoutPolicy` / `CircuitBreaker` / `BreakerRegistry` / `NestedRetryGuard` / operational `FailureClassifier` / `FailureCategory`). BL functions are deterministic; primitive retry/breaker/timeout machinery is meaningless inside a pure function. **BL MAY own pure-function domain disposition rules** (e.g., `classify_dead_letter → DeadLetterDisposition` per BL Architecture §5 entry 25 + BL Blueprint §14) — these are NOT Reliability primitives; they are domain rules answering "is this *kind* of domain failure worth re-queueing" — see §19.2 for the full boundary. **Must NOT do**: Publish events (zero); subscribe to events (zero); use Reliability primitives (zero); call PolicyProvider / Repository / event_bus / circuit_breaker (zero); name a BL output type "FailureClassifier" or "RetryPolicy" (Cross-Cutting owns those names).» |
| §19.1 Cross-cutting rules | «BL is the simplest case: zero Eventing, zero Reliability primitives. Pure functions, pure determinism. (BL may own pure-function domain disposition rules — e.g., `classify_dead_letter` returning `DeadLetterDisposition` per BL Architecture §5 entry 25 + BL Blueprint §14 / RCG-005 / F-023. Domain disposition rules are NOT Reliability primitives — see §19.2.)» |
| §19.2 Why Business Logic stays out (RCG-005 / F-023 boundary clarification) | BL stays out because: BL future §3 (no DB, no config, no global state) extends naturally — no events, no operational retries. Eventing requires I/O. Reliability primitives require active state / time / retries. **What BL MAY own**: pure-function domain disposition rules + domain `FailureReason` enum (NOT Cross-Cutting `FailureCategory`). Naming discipline: `DeadLetterDisposition` (NOT `DeadLetterDecision`). Stacked-not-duplicated retry loops. **Forbidden**: BL importing any Cross-Cutting Reliability primitive (CI-grep enforced). |
| §19.4 Acceptance | Static check: zero `EventPublisher` calls in BL modules; zero `RetryExecutor.execute` calls; etc. |

---

## 6. BL Current Preservation Summary (`layers/03_business_logic/current/15_business_logic_current_preservation_summary.md`, 547 lines, full read)

This is the **canonical** preservation summary for everything BL must preserve from the legacy `Code/` modules. The file is described as «هذا الملف هو أهم ملف لكاتب future/».

| Section | Finding |
|---------|---------|
| §0 Cross-Layer Guarantees | 6 guarantees that are NOT BL-only: Lock ordering F-001 (cross-cutting); All-or-nothing F-011 (Repository); Threshold cache shared M-01 (Repository ↔ Domain); Dead-letter persistence schema v22 (Engine); Reset chain ordering (Repository + BL); `notify_expired` toggle (Settings + BL). |
| §1 Invariants that must transfer behaviorally | 12 sub-sections (1.1-1.12): Pure classify (CR-4 + CLI-07); Notification cycle (no double notification, F-001 lock ordering, F-011 atomicity, midnight crossing F-03, SCH-01 idempotent, tombstones excluded); Dead-letter (in-memory + persisted + bounded + LGC-01 + CLI-06 + H-1 + F-006); Threshold cache (M-01 + 2026-04-23 generation + 3-attempt retry + L-4 back-off + HI-2 + L-2); EXPIRED unlimited (audit 2026-04-19, no grace window); DD/MM/YYYY policy; Time conventions 3-tier; Defensive date parsing (12+ formats, never raises, F-039 heuristic); Color cache cosmetic exception; Single source for normalization (M-02); Logger discipline (L-2 / ME-9 / HI-1 / L-5 / G-5); Cross-layer contracts pinned by tests (F-011 / L-7). |
| §2 Observable Contract | 11-row table: classify(...), run_check_cycle(...), `_should_notify` decision table, threshold cache transparent, dead-letter survives restart, to_date / clean_deadline / days_remaining, get_row_color (UI-owned in future), cycle skips on recoverable error, midnight reset atomic. |
| §3 Anti-patterns to refactor | 10 patterns: Domain ← Repository imports / fat module / raw SQL in BL / module-level globals / hidden cross-layer contracts / circular cases_db ↔ logic / schema awareness in BL / no type-safety / hardcoded configs / coarse cycle granularity. |
| §4 Trade-offs locked-in (cannot be re-negotiated) | EXPIRED unlimited (audit 2026-04-19); Partial-retry rejected (L-6 — all-or-nothing); DD/MM/YYYY (Arabic/European convention, silent); Color cache no generation probe (cosmetic exception); Schedule-driven cycle; Persist failures swallowed at debug. |
| §5 Historical bugs (35+ markers) | F-001 lock ordering / F-011 mark_notified atomicity / LGC-01 persist serialization / C-1 rollback / F-01 G-1 dead-letter / CLI-06 drain pattern / L-3 snapshot restoration / L-4 back-off / F-006 re-add / H-1 reset post-commit / H-2 added_ids / M-01 shared cache / HI-1 traceback / HI-2 sync hooks / HI-3 partial-fill / 2026-04-23 generation / CR-4 clamp / L-2 once-per-refresh / L-5 unknown enum / CLI-07 inconsistency / CR-05 skip cycle / F-03 midnight / F-25 repeat mode / L-7 role change / Batch 03 3-tier UTC / Batch 07 dead-letter v22 / LO-1 DEAD_LETTER_MAX / ME-3 thresholds defaults / ME-9 event_bus debug / M-02 CF-02 normalize_deadline_field / F-039 date detection. |
| §6 Acid Test for future | 11-section × 60+ check items — every test must pass for the future design. |
| §7 Closure | Pure-logic + cycle orchestration + caching + dead-letter + date utilities + time conventions + cross-cutting all documented; gaps acknowledged; 25 guarantees (A: BL-owned + B: Cross-layer + C: anti-patterns) listed. |

---

## 7. BL Current Module Reference Reads

| File | Lines | Findings |
|------|-------|----------|
| `layers/03_business_logic/current/02_deadline_classify.md` | 189 (full) | Pure function `classify(days, is_na, danger_threshold, alert_threshold) → DeadlineStatus`. 5-state enum (NA / EXPIRED / DANGER / WARNING / SAFE). Mandatory check ordering (1. NA on `is_na=True`; 2. NA on `days is None`; 3. EXPIRED on `days < 0`; 4. DANGER on `days <= danger_threshold`; 5. WARNING on `days <= alert_threshold`; 6. SAFE otherwise). CR-4 clamp. CLI-07 inconsistency dedup bounded at 1000 entries. Pure stdlib (enum + logging only). enum names = ColorKeys constants (UI-owned coupling). |
| `layers/03_business_logic/current/06_date_parsing.md` | 249 (full) | `to_date(value) → date | None` defensive (never raises). 12+ formats: ISO + European numeric + Two-digit year + English named months + Arabic named months + Ordinals + Excel serial (base **`1899-12-30`** confirmed at line 13, 35, 61) + ISO datetime + Pandas Timestamp/NaT + Python date/datetime + Prefixed (`"NEW DEADLINE:"`, `"Due:"`, `"Renewal Date:"` per §3.7 line 75) + Arabic-Indic / Persian digits + Mixed whitespace. DD/MM/YYYY ambiguity policy (line 45 §3.2 — never silent flip to MM/DD). Two-digit year cutoff 00-69 → 20xx, 70-99 → 19xx (1970/2069 boundary). F-039 median heuristic for Excel-serial detection (median_year < 1970 = suspicious). Public API: to_date, clean_deadline, days_remaining, validate_deadline_value, normalize_deadline_field. |

---

## 8. TW-06 (F-039 1970 False-Positive) Audit Detail

`audit/final_readiness_gate.md §5.1 + §6.5` lines 218 + 296.

The audit explicitly says: **«F-039 1970 false-positive (Import pipeline) — Future enhancement — UX policy decision pending per audit cross-reference §F-027. Not pre-roadmap blocker.»**

The Phase 5 roadmap §7 echoes this: **«TW-06 (F-039 1970 false-positive) — UX policy decision via `decisions/user_overrides/` أَو `decisions/new_findings/` قبل Step 5 (Date parsing). Phase 5 يَنتَظِر decision لو needed.»**

Status: **NOT YET RESOLVED** as of 2026-05-08. No entry under `reports/decisions/user_overrides/` or `reports/decisions/new_findings/` resolves it. **This is a user-decision blocker for Step 5 of Phase 5** — surfaced in `02_decisions_log.md §Open Questions` as **Q-PH5-01**.

The decision needed: when the parser detects a column dominated by serial-shaped numbers whose median year < 1970 (suggests Excel-serial misinterpretation of small ints), what is the UX surface? Options the Blueprint already implies (via §8.8): (a) silently convert with logged warning; (b) return `DateParseResult` with a `consistency_warning` field for the Application Service to surface as a fixable warning to the user (the Blueprint's clear preference per §8.8 «F-039 confirmation flow, NOT silent conversion»); (c) reject the column entirely as blocking error.

The Blueprint already chooses **(b)** semantically — see §8.8 «F-039 median heuristic: result: BL classifies "likely serial" but does NOT decide user prompt — Application Service surfaces fixable warning». But the user's UX policy still needs to be confirmed (e.g., is it always a fixable warning? does it auto-confirm above some confidence threshold? does the user see one prompt per column or per row?). This nuance is what TW-06 is asking about.

---

## 9. Phase 1-4 carry-overs into Phase 5

| Phase | Carry-over (relevant to Phase 5) |
|-------|----------------------------------|
| Phase 1 (Cross-Cutting Primitives) | Typed errors framework (`CrossCuttingError` etc. — BL errors inherit). EventNames closed-list (BL does NOT publish/subscribe — but BL types must NOT collide with EventNames patterns). Reliability primitives — **BL must NOT import these** (per Cross-Cutting §19.2). |
| Phase 2 (Configuration & Identity) | `DatePolicy` shipped at `src/configuration/models/date_policy.py` with all required fields (`format_priority`, `excel_handling`, `locale_months`, `two_digit_year_cutoff`, `input_prefixes`, `generation`). `IdentityContext` + `AuditContext` shipped (BL accepts `IdentityContext.scope` as parameter; never reads ContextVars). **Pydantic v2** is the Configuration framework. |
| Phase 3 (Logging & Diagnostics) | NO direct Phase 5 dep at coding time. Logging subscribes to events; BL doesn't publish. Wiring at Phase 9. |
| Phase 4 (Database) | Repository contracts shipped. `case_id_snapshot` in `history_log` (audit survives hard delete — but BL doesn't directly handle audit). pg_trgm for search (BL does NOT own search). **Q-01 (no legacy data) closed** — BL Phase 5 does not need to migrate anything from legacy SQLite. |

---

## 10. Phase 2 Configuration — what's available vs what BL Blueprint expects

| Type | Phase 2 ships | BL Blueprint §13.1 expects | Gap |
|------|---------------|----------------------------|-----|
| `DatePolicy` | ✅ `src/configuration/models/date_policy.py` — `format_priority`, `excel_handling`, `locale_months`, `two_digit_year_cutoff`, `input_prefixes` (default `('Due:', 'NEW DEADLINE:', 'Renewal Date:')`), `generation`. | Same fields. | **None.** Full match. BL accepts via `DatePolicy` Protocol (duck-typing). |
| `ThresholdPolicy` | ❌ Not shipped as a separate type. Fields `alert_threshold_days` + `danger_threshold_days` exist inside `NotificationConfig` (`src/configuration/models/services_config.py`), bundled with notification settings. **Missing** field: `generation`. | `ThresholdPolicy(alert_threshold_days, danger_threshold_days, generation)` — separate typed object. | **Gap**: BL Blueprint expects `ThresholdPolicy` as a separate Pydantic-frozen type. Phase 2 has the values but bundled. |
| `NotificationPolicy` | ⚠️ `NotificationConfig` (`src/configuration/models/services_config.py`) has `enabled_globally`, `quiet_hours_start`, `quiet_hours_end`, `alert_threshold_days`, `danger_threshold_days`. **Missing** fields: `notify_expired`, `repeat_notifications`, `generation`. | `NotificationPolicy(notify_expired, repeat_notifications, generation)`. | **Gap**: BL Blueprint expects `notify_expired` + `repeat_notifications` + `generation` — Phase 2 doesn't have these. |
| `DomainPolicy` (composite) | ❌ Not shipped (this is the BL-side composite per §13.1). | `DomainPolicy(thresholds, notifications, dates, required_fields, dedup_fields, status_policy, generation)`. | **Composite is BL-side**; Configuration produces the parts. |

**Surfaced as Q-PH5-02 in `02_decisions_log.md §Open Questions`.**

---

## 11. What's recoverable + what isn't

**Recoverable (within Phase 5 scope, no user input needed)**:
- All BL Architecture §1-§23 decisions (full read).
- All BL Blueprint §1-§27 decisions including §22 Build Sequencing + §23 Forbidden Patterns + §24 Decisions Made + §26 Review Notes + Batch 6 Resolution Notes.
- All Manifest §1-§9 ownership decisions.
- All Cross-Cutting §19.2 boundary discipline.
- All BL preservation summary §1-§7 invariants from legacy current/.
- All Phase 1-4 carry-overs.

**Not recoverable without user input** (surfaced as Open Questions):
- Q-PH5-01 — TW-06 UX policy for F-039 (Phase 5 roadmap §7 explicit blocker before Step 5).
- Q-PH5-02 — ThresholdPolicy / NotificationPolicy field gap in Phase 2 (decision needed: extend Configuration now, or define BL-side Protocols + defer Configuration extension to Phase 6 SettingsAwarePolicyProvider work).

---

> **التاريخ**: 2026-05-08.
> **الحالة**: 🟢 Evidence base complete — 11 reads + Phase 1-4 carry-over confirmation.
> **Next step**: User resolves Q-PH5-01 + Q-PH5-02 in `02_decisions_log.md §Open Questions` before code is written.
