# 01 — Business Logic Implementation Blueprint

> **هذا الملف = bridge بين architecture المُعتَمَدَة (`00_business_logic_future_architecture.md`) و coding patches لاحِقَة.**
> لا code هنا. لا tests. لا service classes. لا repositories. هذه آخر مَرحَلَة قَبل البَدء بالكِتابَة.

---

## 1. Purpose

`00_business_logic_future_architecture.md` اعتُمِدَ مع 9 architecture decisions (per blueprint §2). الـ ownership of domain rules محدَّدَة. الـ Application Service boundary ذُكِرَ كـ requirement لكن لم يُحَدَّد تَنفيذياً.

هذا الملف يُحَوِّل تلك architecture إلى **implementation decisions** يَتَّبِعها coding worker لاحِقاً. كل decision له:
- المُشكِلَة في current التي تَحُلّها.
- الـ guarantee في future التي تَحفَظها.
- الـ anti-pattern التي تَتَجَنَّبها.
- الـ risk التي تُدخِلها.
- الـ acceptance test الذي يُثبِت أنها تَعمَل.

**لا يُكتَب هنا**:
- Python code.
- test files.
- service classes أو repository implementations.
- decision table implementations.
- pure function bodies.

**يَلتَزِم بـ**:
- `00_business_logic_future_architecture.md` (architecture baseline).
- `00_FUTURE_OWNERSHIP_MANIFEST.md` (single-owner rule + Manifest §4).
- `00_FUTURE_ARCHITECTURE_RULES.md` (5 إِلزامية + dependency direction).
- `02_database/future/00 + 01` (Repository contracts، transaction blueprint).
- `06_configuration_and_identity/future/00 + 01` (typed Policies، SettingsDefinitionRegistry، IdentityContext).

---

## 2. Approved Architecture Inputs

من `00_business_logic_future_architecture.md`:

| Decision | المُعتَمَد | المَرجِع |
|----------|-----------|---------|
| **Pure deterministic deadline classification** | `classify(input) → DeadlineStatusResult` pure function | architecture §7 |
| **Injected current date** | ClockProvider → `current_date: date` parameter. لا `date.today()` | architecture §7.7 + §16 |
| **Injected policies** | `ThresholdPolicy / NotificationPolicy / DatePolicy / DomainPolicy` typed objects | architecture §6.3 + §12 |
| **Notification decision separate from dispatch** | BL decides، Services dispatches | architecture §8 |
| **Import validation single-source in BL** | `validate_case_row(input) → ImportValidationResult` | architecture §10 |
| **No DB imports** | لا Repository / Engine / SQL في BL | architecture §13 + §18 |
| **No config imports** | typed Policies injected. لا `app_config / settings_db / setting_keys / secret_store` | architecture §12 + §18 |
| **No UI rule ownership** | UI consumes typed results via Application Service | architecture §15 + §19 |
| **Services own orchestration** | scheduler / cycle / dispatch / queue = Services & Jobs | architecture §14 |
| **Database owns persistence** | transaction / storage / OCC / generation guard = Database | architecture §13 |
| **Dead-letter domain disposition only** (RCG-005 / F-023) | BL returns `DeadLetterDisposition` (domain disposition, NOT a Reliability primitive). queue + persistence = Services / Database. Cross-Cutting owns operational Reliability primitives separately (per §14.0). | architecture §3.1 entry 13 + §5 entries 10-11 + Cross-Cutting Architecture §11–§17 |
| **Typed immutable inputs/results/policies** | frozen typed objects | architecture §6 + §20 |
| **Application Service boundary required** | composes Repository + BL — مَكانه يُحسَم هنا | architecture §13.5 |

**Open from architecture** (مُعالَجَة في هذا الـ blueprint):
- Representation framework (Pydantic vs frozen dataclass) — **§4**.
- Application Service boundary responsibilities — **§6** (location resolved as Services & Jobs).
- Module layout — **§5**.
- Dead-letter ownership precise split — **§14**.

---

## 3. Implementation Principles

كل code patch في Business Logic layer لاحِقاً يَلتَزِم بهذه:

### 3.1 No imports from `modules/*_db.py`
- ❌ `from modules import cases_db`.
- ❌ `from modules import history_db`.
- ❌ `from modules import column_meta_db`.
- ❌ `from modules import settings_db`.
- ❌ `from modules import status_db`.

### 3.2 No SQL in BL modules
- ❌ Raw SQL strings.
- ❌ `cursor.execute(...)`.
- ❌ Any imperative DB operation.

### 3.3 No Configuration imports
- ❌ `from utils import setting_keys`.
- ❌ `from utils import app_config`.
- ❌ `from utils import local_settings`.
- ❌ `from utils import secret_store`.

### 3.4 No Database engine imports
- ❌ `from modules import database`.

### 3.5 No `date.today()` / `datetime.now()` inside BL rules
- ClockProvider injected: BL functions accept `current_date: date` parameter.
- Static check: لا direct system clock calls in BL modules.

### 3.6 No mutable module-level rule state
- ❌ Module-level dict / list / set mutated at runtime.
- ❌ Cached snapshots (e.g., `_cached_thresholds` from current).
- ❌ Globals tracking dedup state (e.g., `_INCONSISTENCY_SEEN` from current).
- Internal memoization for parsing tables (locale months) acceptable لو immutable post-init.

### 3.7 No UI imports
- ❌ `from PyQt6 import ...`.
- ❌ `from ui import ...`.

### 3.8 No Services orchestration imports
- ❌ `from modules import notifier`.
- ❌ `from modules import scheduler`.
- ❌ `from modules import import_writer`.

### 3.9 No event_bus publishing from BL
- ❌ `event_bus.publish(...)`.
- BL returns typed results to caller; Application Service handles event publication.

### 3.10 No dead-letter queue storage in BL
- ❌ Module-level set / list for dead-letter cases.
- ❌ Raw SQL writing to `notification_dead_letter` table.
- ❌ Hydration / persistence / delivery confirmation logic.
- BL returns only `DeadLetterDisposition` (renamed per RCG-005 / F-023 — see §14).

### 3.11 No transaction handling in BL
- ❌ `with engine.begin()` or equivalent.
- ❌ Commit / rollback calls.
- Application Service owns transaction boundary.

### 3.12 No raw dictionaries as public domain results
- All public BL function returns are typed objects.
- Internal helpers may use dicts، but public surface = typed.

### 3.13 Every rule deterministic unless explicitly documented
- Same inputs → same outputs.
- Deviations (e.g., dedup using cycle context) explicitly modeled in input.

### 3.14 Every rule has table-driven tests
- Decision tables tested explicitly per row.
- لا comment-only invariants (Architecture Rules §7.2).

### 3.15 Every policy is explicit input
- Policies passed as parameters، never read from globals.
- لا `Policy.default()` called inside BL — caller provides.

### 3.16 Every error / warning is typed
- لا raw strings as public errors.
- Typed `DomainValidationError / DomainValidationWarning / ConsistencyWarning`.
- i18n keys + context payloads، not pre-formatted strings.

---

## 4. Recommended Representation Stack

### 4.1 Decision

**Frozen dataclasses (Python stdlib `@dataclass(frozen=True)`) for BL-internal types + Enums for categories/statuses/reason codes + accept Pydantic-produced policies from Configuration boundary.**

**ليس**: Pydantic v2 throughout BL. ليس attrs. ليس plain TypedDict. ليس raw dicts.

### 4.2 Why this fits (مَربوط بـ evidence)

#### Pure functions don't need runtime validation
- Current `deadline_status.classify(days, is_na, thresholds)` is pure — runtime validation at every call wasted.
- Caller (Application Service) validates at boundary; BL trusts typed inputs.
- Frozen dataclasses provide immutability + type hints + IDE support without Pydantic overhead.

#### Smooth integration with Configuration's Pydantic policies
- Configuration produces `ThresholdPolicy / NotificationPolicy / DatePolicy` as Pydantic v2 models (per `06_configuration_and_identity/future/01 §4`).
- BL accepts these Pydantic objects as parameters — duck-typed via attribute access (`policy.alert_threshold_days`).
- لا re-validation needed. Configuration validated at construction.
- BL doesn't need to import Pydantic explicitly (works on any object exposing the expected attributes).

#### Avoids raw dict drift
- Current `_should_notify(case_status, notify_expired, repeat_notifications, notified_today)` accepts loose params.
- Future: typed `NotificationDecisionInput` dataclass enforces structure at type-check time.

#### Supports tests
- Frozen dataclass `__init__` requires all fields → tests construct explicitly.
- Equality + hash auto-generated → easy assertions.
- Dataclass `replace()` for variation in tests.

#### Lightweight — BL stays framework-independent
- Stdlib only. لا dependency on Pydantic.
- BL package imports only stdlib + (optionally) typing extensions.
- Test fixture lightweight.

### 4.3 Risks introduced

1. **Two type systems at boundary**: Configuration uses Pydantic, BL uses dataclass. Inconsistency potential. **Mitigation**: BL accepts Pydantic via duck-typing (attribute access). لا explicit conversion needed.
2. **Manual validation in dataclass `__post_init__`**: لو invariant needed (e.g., CR-4 clamp), must implement manually. **Mitigation**: invariants enforced في BL function logic، not in input dataclass. Input is "data carrier"، rule applies invariant.
3. **No automatic JSON serialization**: Pydantic produces auto-serialization. dataclass requires `dataclasses.asdict()` + custom encoders. **Mitigation**: BL doesn't serialize — Application Service / Communication handles transport. BL purely in-memory.
4. **Type hints not enforced at runtime**: dataclass accepts wrong types silently (without validation library). **Mitigation**: rely on caller (Application Service) enforcing type at boundary. CI mypy strict mode catches at static-time.

### 4.4 Coding rules controlling this stack

1. **All BL inputs/results/policies = frozen dataclass** OR Pydantic-produced policy from Configuration accepted via duck-typing.
2. **`@dataclass(frozen=True, slots=True)`** for performance + immutability.
3. **Enums for categories/reason codes** — `class DeadlineStatus(Enum)` etc.
4. **No `__post_init__` with side effects** — only validation invariants.
5. **No mutable default values** — use `field(default_factory=tuple)` for collections.
6. **No `@property`** with non-trivial logic — properties are domain rules، belong in BL functions، not dataclass.
7. **`asdict()` / `astuple()` only at Application Service boundary** for serialization — never inside BL rule code.

### 4.5 What this rejects

- ❌ **Pydantic v2 throughout BL**: runtime validation overhead unnecessary، dependency on framework، harder to test purity.
- ❌ **attrs**: middle ground without justification; stdlib dataclasses sufficient.
- ❌ **TypedDict**: not immutable، no equality/hash، weaker IDE support.
- ❌ **Raw dicts**: current anti-pattern (typing drift، no contract).
- ❌ **Plain classes with `__init__`**: reinvents dataclass without benefits.

### 4.6 Acceptance tests

- [ ] Static check: لا `import pydantic` في BL modules (BL accepts Pydantic policies via duck-typing only).
- [ ] Type test: `mypy --strict` passes on BL package.
- [ ] Dataclass test: BL inputs/results/policies all `@dataclass(frozen=True)`.
- [ ] Enum test: status / category / reason codes are Enums، not strings.
- [ ] Test fixture: BL types instantiable from stdlib (لا Pydantic required for BL tests).

---

## 5. Domain Package / Module Layout Blueprint

### 5.1 Conceptual modules

> **نَموذج تَوصيفي. الأَسماء قابِلَة للتَعديل في coding phase. ما يَجِب: لا "fat module" واحد.**

#### `business_logic/__init__.py`
- Exports public API (typed inputs/outputs/enums).
- لا re-export internal helpers.

#### `business_logic/deadlines.py`
- **Responsibility**: deadline classification rule.
- **Public API**: `classify(input: CaseDeadlineInput) → DeadlineStatusResult`.
- **Allowed imports**: stdlib (`datetime`, `enum`, `dataclasses`).
- **Forbidden imports**: All §3 forbidden + other BL modules except `business_logic.results`، `business_logic.policies`، `business_logic.errors`.
- **Tests**: table-driven per status (NA / EXPIRED / DANGER / WARNING / SAFE) + CR-4 clamp + CLI-07 inconsistency.

#### `business_logic/notifications.py`
- **Responsibility**: notification decision rule.
- **Public API**: `decide_notification(input: NotificationDecisionInput) → NotificationDecision`.
- **Allowed imports**: stdlib + `business_logic.deadlines` (for DeadlineStatus type) + `business_logic.results` + `business_logic.policies` + `business_logic.errors`.
- **Forbidden imports**: All §3 forbidden + notifier + scheduler + cycle orchestration.
- **Tests**: decision table per (status × notify_expired × repeat × notified_today × cycle_context).

#### `business_logic/dates.py`
- **Responsibility**: date parsing + normalization rule.
- **Public API**: `parse_date(value: str | int | None، policy: DatePolicy) → DateParseResult`، `days_remaining(deadline_date: date | None، current_date: date) → int | None`.
- **Allowed imports**: stdlib (`datetime`, `re`).
- **Forbidden imports**: All §3 forbidden + UI + Database.
- **Tests**: DD/MM/YYYY default + Arabic month + Excel serial + invalid-input + format-priority change.

#### `business_logic/import_validation.py`
- **Responsibility**: per-row import validation.
- **Public API**: `validate_case_row(input: ImportRowInput) → ImportValidationResult`.
- **Allowed imports**: stdlib + `business_logic.dates` + `business_logic.deduplication` + `business_logic.status_rules` + `business_logic.results` + `business_logic.policies` + `business_logic.errors`.
- **Forbidden imports**: All §3 forbidden + Database (لا Repository.find_duplicates calls — Application Service queries DB).
- **Tests**: blocking errors + fixable warnings + informational + normalized_row output.

#### `business_logic/status_rules.py`
- **Responsibility**: status validation + status mapping for import.
- **Public API**: `validate_status_value(input: StatusValidationInput) → ValidationResult`، `map_status_for_import(import_value: str، policy: DomainPolicy) → StatusMappingResult`.
- **Allowed imports**: stdlib + `business_logic.results` + `business_logic.errors`.
- **Forbidden imports**: All §3 forbidden + Database (no FK lookup — domain validation only).
- **Tests**: length cap + character set + case-insensitive + unknown handling.

#### `business_logic/deduplication.py`
- **Responsibility**: canonical dedup key computation rule.
- **Public API**: `compute_dedup_key(case_data: CaseDedupInput) → DedupKey`.
- **Allowed imports**: stdlib only.
- **Forbidden imports**: All §3 forbidden + Database (لا constraint checks — pure key computation).
- **Tests**: lower/trim normalization + NULLIF semantics + scope-awareness + key equality.

#### `business_logic/dead_letter_rules.py`
- **Responsibility**: domain disposition rule for dead-letter handling (NOT a Reliability primitive — per §14.0 / RCG-005 / F-023).
- **Public API**: `classify_dead_letter(input: DeadLetterDecisionInput) → DeadLetterDisposition`.
- **Allowed imports**: stdlib + `business_logic.results` + `business_logic.errors`.
- **Forbidden imports**: All §3 forbidden + Services orchestration + Database persistence + **all Cross-Cutting Reliability primitives** (`RetryPolicy`, `RetryExecutor`, `TimeoutPolicy`, `CircuitBreaker`, `BreakerRegistry`, `NestedRetryGuard`, `FailureClassifier`, `FailureCategory` — these belong to Cross-Cutting only).
- **Tests**: retry_requested / give_up / log_only disposition per failure type.

#### `business_logic/policies.py`
- **Responsibility**: define typed policy interfaces (Protocol-style or abstract dataclass).
- **Public API**: `ThresholdPolicyProto / NotificationPolicyProto / DatePolicyProto / DomainPolicyProto` — typing.Protocol classes describing expected attributes.
- **Allowed imports**: stdlib (`typing`, `enum`).
- **Forbidden imports**: All §3 forbidden + Pydantic + Configuration internals.
- **Tests**: protocol structural test (any object exposing required attrs satisfies).

#### `business_logic/results.py`
- **Responsibility**: typed result objects.
- **Public API**: `DeadlineStatusResult`، `NotificationDecision`، `ImportValidationResult`، `DateParseResult`، `DedupKey`، `StatusValidationResult`، `StatusMappingResult`، `DeadLetterDisposition` (renamed from `DeadLetterDecision` per RCG-005 / F-023).
- **Allowed imports**: stdlib + `business_logic.errors` + Enums.
- **Forbidden imports**: All §3 forbidden.
- **Tests**: equality + immutability + slots-enabled.

#### `business_logic/errors.py`
- **Responsibility**: typed error / warning / consistency types.
- **Public API**: `DomainValidationError`، `DomainValidationWarning`، `ConsistencyWarning`، `ReasonCode` enum.
- **Allowed imports**: stdlib (`enum`, `dataclasses`).
- **Forbidden imports**: All §3 forbidden.
- **Tests**: enum coverage + error code uniqueness + i18n key format.

#### `business_logic/clock.py`
- **Responsibility**: ClockProvider Protocol definition.
- **Public API**: `ClockProvider` (Protocol with `today() → date` method).
- **Allowed imports**: stdlib (`typing`, `datetime`).
- **Forbidden imports**: All §3 forbidden.
- **Notes**: BL defines Protocol. Application Service supplies implementation (real clock OR test fixture).

### 5.2 Layout summary

```
business_logic/
  __init__.py               # public API exports
  deadlines.py              # classify rule
  notifications.py          # decide_notification rule
  dates.py                  # parse_date, days_remaining
  import_validation.py      # validate_case_row
  status_rules.py           # validate_status_value, map_status_for_import
  deduplication.py          # compute_dedup_key
  dead_letter_rules.py      # classify_dead_letter
  policies.py               # Protocol definitions for injected policies
  results.py                # typed result objects
  errors.py                 # typed error/warning types + ReasonCode
  clock.py                  # ClockProvider Protocol
```

### 5.3 Forbidden patterns

- ❌ Single `business_logic/logic.py` recreating fat module (current anti-pattern).
- ❌ Cross-module circular dependencies.
- ❌ Module-level state (caches، globals).
- ❌ Submodule importing Application Service or Repository.

### 5.4 Acceptance tests

- [ ] لا module exceeds 400 lines (soft target — splits if exceeded).
- [ ] لا circular imports.
- [ ] Static check: each module's allowed imports respected.
- [ ] CI: لا `from modules.cases_db` etc. in any BL module.

---

## 6. Application Service Boundary Blueprint

> **هذا قِسم إِلزامي. Application Service boundary لا يَكون vague.**

### 6.1 Decision

**Application Services = thin orchestration functions / classes living under Services & Jobs layer (per Manifest §3.1 Vertical Owners). They are NOT Business Logic. They compose Repository calls + Business Logic evaluations + Configuration policy retrieval + audit context propagation.**

**ليس**:
- ليس Application Services طبقة جَديدَة مُسْتَقِلَّة.
- ليس Application Services part of Business Logic.
- ليس Application Services thin shells with "fat" implementations.

### 6.2 Why this fits

#### Manifest §3.1 already lists Services & Jobs as Vertical Owner
- Services & Jobs owns "composite operations (notifications، scheduling، import/export، file management)".
- Application Service = "composite operation" by definition.
- لا need for new layer.

#### Architecture Rules §2 dependency direction
```
UI / Communication → Application Service → Business Logic + Database
```
- Application Service is the boundary where rule evaluation meets data access.
- Lives below UI/Communication، above pure BL + storage.

#### Concrete boundary
- Receives: typed inputs (from UI / Communication) + IdentityContext + injected policies.
- Calls: Repository read → BL evaluate → Repository write — within transaction.
- Returns: typed results to caller.
- Owns: transaction boundary، policy injection، context propagation، audit composition.

### 6.3 Conceptual Application Services

#### `CaseApplicationService` (under Services & Jobs)
**Inputs**: 
- typed request object (`UpdateCaseRequest`، `CreateCaseRequest`، etc.).
- `IdentityContext` (per `06_configuration_and_identity/future` §8).
- `DomainPolicy` (constructed by Configuration).

**Calls to BL**:
- `business_logic.import_validation.validate_case_row(input)` for write paths.
- `business_logic.deduplication.compute_dedup_key(...)` for duplicate checks.
- `business_logic.deadlines.classify(...)` for enrichment.

**Calls to Database**:
- `Repository.transaction()` context.
- `Repository.update(case_id، version، fields، audit_ctx، transaction)`.
- `Repository.get(case_id، scope، transaction)`.

**Transaction expectation**:
- Single transaction wraps validate + write + audit.
- ROLLBACK on validation failure OR storage failure.

**Output**: typed `UpdateCaseResult` (success + new_version OR validation_errors + warnings).

#### `ImportApplicationService` (under Services & Jobs)
**Inputs**:
- file path (stage 1 reading).
- `IdentityContext`.
- `DomainPolicy` + `DatePolicy` + `ThresholdPolicy`.

**Calls to BL** (per row):
- `business_logic.dates.parse_date(...)` for date columns.
- `business_logic.import_validation.validate_case_row(...)`.
- `business_logic.deduplication.compute_dedup_key(...)`.

**Calls to Database**:
- `Repository.transaction()` (single transaction wrapping all rows، per `02_database/future` §8.1).
- `Repository.batch_insert(...)` after all-rows validated.
- `Repository.find_duplicates_by_keys(keys)` to verify against DB before insert.

**Output**: `ImportResult(rows_imported، fixable_warnings، blocking_errors)`.

#### `NotificationCycleService` (under Services & Jobs)
**Inputs**:
- `IdentityContext` (system context for scheduler-triggered cycles).
- `NotificationPolicy` + `ThresholdPolicy`.
- `current_date` (from ClockProvider).

**Calls to BL** (per case):
- `business_logic.deadlines.classify(...)` for status.
- `business_logic.notifications.decide_notification(...)` for dispatch decision.
- `business_logic.dead_letter_rules.classify_dead_letter(...)` on dispatch failure.

**Calls to Database**:
- `Repository.find_pending_cases(scope، transaction)`.
- `Repository.mark_notified_batch(case_ids، transaction)` (atomic).

**Calls to Services**:
- `notifier.dispatch(case، category)` (post-mark، on success).

**Output**: `CycleResult(notified_count، dead_letter_count، errors)`.

#### `CaseQueryService` (under Services & Jobs)
**Inputs**:
- query parameters (filter، scope).
- `IdentityContext`.
- `ThresholdPolicy` (for enrichment).

**Calls to BL** (per case):
- `business_logic.deadlines.classify(...)` for enriched display fields.

**Calls to Database**:
- `Repository.find(filter، scope، transaction)`.

**Output**: list of enriched case dicts (raw row + classified status + days_remaining).

#### `SettingsAwarePolicyProvider` (under Services & Jobs)
**Responsibility**: bridge between Configuration's typed policies and Application Service consumption. May be Configuration-owned utility OR Services-owned helper. **Decision**: Services-owned helper (Application Services consume directly).

**Inputs**:
- `IdentityContext.scope` (for per-scope policies).
- generation snapshot (for stale-detection).

**Calls to Configuration**:
- `ConfigProvider.get_threshold_policy(scope) → ThresholdPolicy`.
- `ConfigProvider.get_notification_policy(scope) → NotificationPolicy`.
- `ConfigProvider.get_date_policy() → DatePolicy`.

**Output**: composite `DomainPolicy(thresholds، notifications، dates، scope_validation_rules)`.

### 6.4 Allowed responsibilities

- ✅ Compose Repository calls + BL evaluations.
- ✅ Open / commit / rollback transactions.
- ✅ Propagate IdentityContext to Repository methods.
- ✅ Construct policy from Configuration + scope.
- ✅ Aggregate validation results across rules.
- ✅ Decide post-validation actions (write OR reject).
- ✅ Compose audit payload from IdentityContext + operation metadata.

### 6.5 Forbidden responsibilities

- ❌ Define domain rules (BL-owned).
- ❌ Write SQL (Database-owned).
- ❌ Render UI (UI-owned).
- ❌ Implement transport (Communication-owned).
- ❌ Read raw config (Configuration-owned via typed policies).
- ❌ Manage event_bus subscriptions for cross-process state (Eventing-owned).
- ❌ Decide notification rules (BL).
- ❌ Validate domain fields outside BL.

### 6.6 How UI calls Application Services

- UI form submit → `CaseApplicationService.update_case(request، identity_ctx، policy)`.
- UI receives typed result.
- UI translates errors via i18n catalog.
- لا UI imports of BL.

### 6.7 How Communication calls Application Services

- RPC endpoint `/rpc cases.update_with_validation` → calls `CaseApplicationService.update_case_via_rpc(payload، identity_ctx، policy)`.
- Communication validates transport shape only (Pydantic input model).
- Domain validation = Application Service → BL.

### 6.8 How Services & Jobs call Application Services

- Scheduler tick → `NotificationCycleService.run(scope، identity_ctx)`.
- Background job → `ImportApplicationService.process_file(file_path، identity_ctx)`.
- Other Services compose Application Services.

### 6.9 How Application Service calls Business Logic

- Direct function call: `result = business_logic.deadlines.classify(input)`.
- لا adapter / mediator / service mesh.
- BL functions imported directly: `from business_logic.deadlines import classify`.

### 6.10 How Application Service calls Database Repositories

- Per `02_database/future/01 §6 + §7`:
- `with cases_repo.transaction() as txn:`.
- `case = cases_repo.get(id، scope، transaction=txn)`.
- `cases_repo.update(id، version، fields، audit_ctx، transaction=txn)`.

### 6.11 How Application Service receives policies

- Application Service constructor accepts `policy_provider: SettingsAwarePolicyProvider`.
- Per request: `policy = policy_provider.get_domain_policy(scope=identity_ctx.scope)`.
- لا direct Configuration imports in Application Service either — uses `SettingsAwarePolicyProvider` injected at boot.

### 6.12 How Application Service receives IdentityContext

- Per `06_configuration_and_identity/future` §8.4:
- Communication middleware constructs IdentityContext from request headers.
- Application Service receives as parameter.
- Internal jobs construct via `IdentityContextProvider.system_context(scope)`.

### 6.13 Transaction ownership

- Application Service owns transaction boundary.
- Single transaction per use case (e.g., update case + audit row).
- Multi-step use cases (e.g., import) wrap all steps in single transaction.
- لا transaction passed to BL (BL is pure، no side effects).

### 6.14 Acceptance tests

- [ ] Static check: لا BL imports of Application Services.
- [ ] Static check: لا Application Service imports of UI / Communication / event_bus directly.
- [ ] Application Service test: full flow (Repository read → BL evaluate → Repository write) within transaction.
- [ ] Static check: لا config imports in Application Services (uses `SettingsAwarePolicyProvider`).

---

## 7. Deadline Classification Blueprint

### 7.1 Conceptual contract

**Function**: `classify(input: CaseDeadlineInput) → DeadlineStatusResult`.

### 7.2 Input object fields

```
CaseDeadlineInput (frozen dataclass):
  deadline_date: date | None
  is_na: bool
  current_date: date          # required, injected via Application Service
  policy: ThresholdPolicy     # injected, immutable
  scope: str | None           # for per-scope rule variation if needed
```

### 7.3 Output object fields

```
DeadlineStatusResult (frozen dataclass):
  status: DeadlineStatus
  days_remaining: int | None
  consistency_warning: ConsistencyWarning | None
```

### 7.4 Enum values

```
DeadlineStatus (Enum):
  NA = 'NA'
  EXPIRED = 'EXPIRED'
  DANGER = 'DANGER'
  WARNING = 'WARNING'
  SAFE = 'SAFE'
```

Canonical ordering preserved: `NA < EXPIRED < DANGER < WARNING < SAFE` (per current `15 §1.1`).

### 7.5 Threshold clamp behavior (CR-4)

- `policy.alert_threshold_days >= 0` (negative clamped to 0).
- `policy.danger_threshold_days >= 0` (negative clamped to 0).
- `policy.danger_threshold_days < policy.alert_threshold_days` (else collapse: `danger = alert - 1` OR `danger = 0` if alert == 0).
- Clamping applied **inside `classify`**، not by caller. لو policy already clamped، classification idempotent.

### 7.6 Consistency warnings (CLI-07)

- `is_na=True AND deadline_date is not None` → `ConsistencyWarning(code='INCONSISTENT_NA_WITH_DATE', context={...})`.
- Classification proceeds (returns NA per §7.7).
- **Business Logic does not log or deduplicate warnings itself.** It returns a typed `consistency_warning` field in `DeadlineStatusResult`.
- **Application Service or Logging layer may log once per case_id/session using its own bounded dedup mechanism** — owned and bounded by the caller، not by BL.
- BL has no logging state، no dedup state، no `_INCONSISTENCY_SEEN`-like globals، and no side effects in the warning path.
- The optional `log_once_key` field on `ConsistencyWarning` (§15.3) is a **hint** the caller may use as a dedup key; producing the hint does not mean BL performs the dedup.

### 7.7 Invalid / missing deadline behavior

- `is_na=True` → status=NA، `days_remaining=None` (regardless of `deadline_date`).
- `is_na=False AND deadline_date is None` → status=NA، `days_remaining=None` (cannot classify).
- `is_na=True AND deadline_date is not None` → status=NA + consistency_warning.

### 7.8 Days remaining calculation

```
if is_na or deadline_date is None:
    days_remaining = None
else:
    days_remaining = (deadline_date - current_date).days
```

### 7.9 Classification logic

```
if status == NA case (per §7.7): return NA
if days_remaining < 0 and not is_na: return EXPIRED
if 0 <= days_remaining <= clamped_danger: return DANGER
if clamped_danger < days_remaining <= clamped_alert: return WARNING
if days_remaining > clamped_alert: return SAFE
```

### 7.10 Current date injection

- `input.current_date` must be supplied by caller.
- Application Service obtains via injected ClockProvider.
- لا `date.today()` inside `classify` body.

### 7.11 Policy injection

- `input.policy` must be supplied by caller.
- Application Service obtains via `SettingsAwarePolicyProvider.get_threshold_policy(scope)`.
- لا config reads inside `classify` body.

### 7.12 Tests required

- [ ] **Status tests** (5 tests، one per enum):
  - NA: `is_na=True` OR `deadline=None` → NA.
  - EXPIRED: `days < 0` AND `not is_na` → EXPIRED.
  - DANGER: `0 <= days <= danger_threshold` → DANGER.
  - WARNING: `danger < days <= alert` → WARNING.
  - SAFE: `days > alert` → SAFE.
- [ ] **CR-4 clamp test**: invalid policy `(alert=10, danger=20)` → clamped `(alert=10, danger=9)`.
- [ ] **CR-4 collapse test**: invalid policy `(alert=0, danger=5)` → `(alert=0, danger=0)`.
- [ ] **CLI-07 test**: `is_na=True + deadline_date=2026-01-01` → consistency_warning.
- [ ] **Determinism test**: same inputs → same output (10 random samples).
- [ ] **Boundary tests**: `days=danger_threshold`، `days=alert_threshold`، `days=alert+1`.
- [ ] **No `date.today()` test**: classify doesn't depend on system clock (freeze + run, modify clock + run again, results identical).

### 7.13 Forbidden in classify body

- ❌ Settings reads.
- ❌ DB reads.
- ❌ `date.today()`.
- ❌ Logging as only error mechanism (logging optional، typed result is primary).
- ❌ Returning raw strings.
- ❌ Mutating input.

### 7.14 Acceptance tests

- [ ] All 8+ tests in §7.12 pass.
- [ ] Static check: `from datetime import date` only، لا `from datetime import date, today`.
- [ ] Static check: لا `import datetime` chains followed by `.now()` / `.today()` in BL.

---

## 8. Date Policy / Parsing Blueprint

### 8.1 Decision

**Date parsing remains in BL package (`business_logic/dates.py`) with `DatePolicy` injected. Date utility functions (locale tables) may live in BL as immutable internal helpers.**

**ليس**: date parsing in Shared Foundation (would require additional cross-cutting boundary). **ليس**: scattered across UI / import / logic.

### 8.2 Why this fits

- Date parsing rule = domain decision (DD/MM vs MM/DD، Excel serial heuristic، Arabic months).
- BL owns rule، Application Service injects policy، parser uses policy.
- Single source: لا date parsing logic in import_validator، record_form، cases_db، scheduler.

### 8.3 `DatePolicy` shape

```
DatePolicy (Protocol or accepts Pydantic from Configuration):
  format_priority: tuple[str, ...]
  excel_handling: ExcelDateHandling      # canonical epoch_base = date(1899, 12, 30) per §8.8 (RCG-005 / F-019)
  locale_months: tuple[MonthLocale, ...]
  two_digit_year_cutoff: int             # default 2069
  input_prefixes: tuple[str, ...]        # case-insensitive deadline-text prefixes per §8.4a (RCG-004 / F-018);
                                         # default ('Due:', 'NEW DEADLINE:', 'Renewal Date:')
  generation: int                        # for stale-detection at Application Service level
```

### 8.4 Accepted formats (canonical — RCG-005 / F-024 reconciliation)

The full preserved format scope from `current/06_date_parsing.md:23–41 §3.1` MUST be supported. The 6-format list previously documented in this section was a regression — it omitted ordinals, prefixed input, Pandas/Python passthrough, ISO datetime, Persian digits, and mixed whitespace. The canonical preserved scope is grouped below; each group is a parser-strategy obligation (the Blueprint lists groups, not every separator permutation, so the parser code is structured by strategy rather than by exhaustive string enumeration):

| # | Group | Examples | Notes |
|---|-------|----------|-------|
| 1 | **ISO numeric** (separators `-` / `/` / `.`) | `2026-03-15`, `2026/03/15`, `2026.03.15` | YYYY-MM-DD priority; passthrough when source already ISO. |
| 2 | **European numeric** (separators `/`, `-`, `.`, space) | `15/03/2026`, `15-03-2026`, `15.03.2026`, `15 03 2026` | DD/MM default per §8.6 — Arabic/European convention preserved. |
| 3 | **Two-digit year** | `15/03/26`, `15-03-99` | Cutoff per §8.9 (`policy.two_digit_year_cutoff`, default 2069: 00–69 → 20xx, 70–99 → 19xx). |
| 4 | **English named months** | `April 26, 2026`, `Apr 26 2026`, `26 April 2026`, `26 Apr 2026` | Both full and abbreviated forms; case-insensitive. |
| 5 | **Arabic named months** | `26 نيسان 2026`, `26 أبريل 2026`, `26 كانون الثاني 2026`, `ديسمبر 5 2026` | Both Levantine (نيسان) and MSA (أبريل) variants; composite names (كانون الثاني) preserved. Driven by `policy.locale_months` per §8.7 — adding a language is a Configuration update, not parser code. |
| 6 | **Ordinals** | `26th April 2026`, `April 26th, 2026`, `1st of May 2026`, `2nd Mar 2026` | English ordinal suffixes (st/nd/rd/th) stripped before format parsing. |
| 7 | **Excel serial number** (numeric, integer or float) | `45678`, `45678.0`, `45000` | Per §8.8 — canonical base **`1899-12-30`** (Excel 1900-date-system + Lotus-compat). Fractional part = time-of-day (truncated to date). |
| 8 | **ISO datetime** | `2026-03-15T00:00:00`, `2026-03-15 09:30:00` | Time component truncated to date. |
| 9 | **Pandas Timestamp / NaT** (passthrough) | `pd.Timestamp('2026-03-15')`, `pd.NaT` → `None` | Already-parsed values pass through; NaT collapses to `None` per §8.10. |
| 10 | **Python `date` / `datetime`** (passthrough) | `date(2026, 3, 15)`, `datetime(2026, 3, 15, 9, 30)` | Already-parsed values pass through; datetime truncated to date. |
| 11 | **Prefixed** | `NEW DEADLINE: April 26, 2026`, `Due: 15/03/2026`, `Renewal Date: 2026-03-15` | Per `policy.input_prefixes` per §8.4a. Prefix is stripped *before* format parsing; no other format change. |
| 12 | **Arabic-Indic / Persian digits** | `٢٦/٠٤/٢٠٢٦`, `۱٥-۰۳-۲۰۲٦` | Normalised to ASCII digits via Unicode normalisation before format parsing. |
| 13 | **Mixed whitespace** (NBSP, zero-width, tabs, RTL marker, stray commas) | `15 March 2026` (NBSP), `15‏ March 2026` (RTL), `15 March, 2026` (stray comma) | Normalised via `unicodedata.normalize` + whitespace collapse before format parsing. |

**Important boundaries (NOT part of BL parsing scope)**:
- Display formatting → UI / i18n catalog (per Manifest §4.7).
- Excel export formatting → Services & Jobs / Export pipeline.
- Database storage format → Database (ISO `YYYY-MM-DD` per `02_database/future` §12.x).
- US-style MM/DD parsing → ❌ NOT supported by default per `current/06_date_parsing.md:45 §3.2`. Override via `policy.format_priority` only — silent re-interpretation is forbidden.

**Forbidden under future**:
- ❌ shrinking the supported scope below this 13-group list (would regress import success rates for existing user data).
- ❌ adding formats not validated against current evidence (no speculative formats).
- ❌ silently changing the DD/MM default.
- ❌ silently changing the two-digit year cutoff.
- ❌ throwing exceptions for unrecognised formats — the public API returns `DateParseResult(success=False, ...)` per §8.10–§8.11.

### 8.4a Input-prefix handling (NEW — RCG-004 / F-018 reconciliation)

`policy.input_prefixes: tuple[str, ...]` is the **only** authority for incoming-deadline-text prefix tolerance. Hardcoded English-only prefix lists in parser code are FORBIDDEN.

- **Default value** (preserves `current/06_date_parsing.md:75 §3.7` behaviour): `("Due:", "NEW DEADLINE:", "Renewal Date:")`.
- **Matching is case-insensitive**.
- **The trailing colon IS part of the prefix string** (e.g., `"Due:"` not `"Due"`) — this prevents accidental stripping of the word "Due" inside a sentence-shaped value.
- **Whitespace consumption**: any whitespace (space, NBSP, tab) immediately following the matched prefix is consumed before format parsing.
- **Arabic equivalents** are added by extending the tuple — e.g., `("Due:", "NEW DEADLINE:", "Renewal Date:", "الموعد:", "الموعد النهائي:")`. Adding a language = Configuration data change, NOT parser code change.
- **Prefix stripping is purely a cleanup step**: it does NOT fabricate dates. If the substring after prefix removal cannot be parsed by any format in §8.4, `DateParseResult(success=False, ...)` is returned. An unrecognised prefix means the prefix is left intact and the value flows through ordinary format parsing — which will then fail safely.
- **Order**: prefix stripping runs **before** format parsing (group 11 in §8.4 is realised by this step, not by a separate format).
- **Display labels** (e.g., "Deadline", "Due date" shown in UI) are owned by UI / i18n catalog (Manifest §4.7) and are NOT mirrored into `policy.input_prefixes`. The two concepts are independent.

### 8.5 Format priority

- `policy.format_priority` = ordered tuple of format identifiers.
- Default: `('DD/MM/YYYY', 'DD-MM-YYYY', 'YYYY-MM-DD', 'DD MMM YYYY', 'DD MMMM YYYY', 'EXCEL_SERIAL')`.
- Configurable via Configuration (e.g., reverse priority for MM/DD locales).

### 8.6 DD/MM default

- `02/03/2026` → 2 March (NOT March 2).
- Silent (no warning to user — locale-aware audience).
- Override via `policy.format_priority`.

### 8.7 Arabic month handling

- `policy.locale_months` = tuple of `MonthLocale(month_index، names)` — e.g., `MonthLocale(4, ('April', 'أبريل', 'نيسان'))`.
- Parser matches case-insensitively against all names.
- Adding language = Configuration update، not code change.

### 8.8 Excel serial handling (canonical — RCG-005 / F-019 reconciliation)

- **Canonical Excel serial epoch base = `1899-12-30`** (per `current/06_date_parsing.md:13, 35, 61` + `current/_drafts/08_date_utils.md:109`). This preserves Microsoft Excel's documented 1900-date-system behaviour, including the historical Lotus-1-2-3-compat leap-year quirk: Excel treats `1900-02-29` as a valid date even though 1900 was not a leap year. The `1899-12-30` base — when added to the integer serial value — produces the same date that Excel itself displays for that serial.
- **Conversion shape** (description, not code): `parse_date(value, policy)` for an integer or float `value` representing an Excel serial returns `policy.excel_handling.epoch_base + timedelta(days=int(value))`, where `policy.excel_handling.epoch_base` defaults to `date(1899, 12, 30)`. Date-arithmetic only — NO local-timezone `datetime` math, NO `time.gmtime`-based conversions, NO POSIX epoch involvement.
- **Canonical example**: serial `45000` → `1899-12-30 + 45000 days` → `2023-03-15`. This example is the load-bearing acceptance test (§8.15) — any future change of the base breaks the test.
- **Boundary serial values**:
  - serial `1` → `1899-12-31` (the "first day" Excel itself shows).
  - serial `60` → `1900-02-29` (Excel's historical Lotus-compat ghost date — preserved for byte-equivalence with Excel display; users do not enter this manually but Excel-saved cells may contain it).
  - serial `61` → `1900-03-01`.
- **Fractional part** (e.g., `45000.5`) = time-of-day; truncated to date for deadline storage (deadline is a `date`, not a `datetime`).
- **Negative serials** (before `1899-12-30`): out-of-range; return `DateParseResult(success=False, parse_reason='UNRECOGNIZED_FORMAT')` per §8.10.
- **Numeric-looking-but-not-a-date values**: the parser MUST NOT silently convert an arbitrary numeric value to a date unless column context indicates the column is a date column (per F-039 heuristic + Application Service column-context input). A bare integer in a non-date column is NOT an Excel serial.
- **F-039 median heuristic**: **rule** = `is_likely_excel_serial(value، column_context) → bool`. Heuristic input: column-level statistics (median, count of serial-shaped values). Result: BL classifies "likely serial" but **does NOT** decide user prompt — Application Service surfaces fixable warning. Suspicious column (median_year < 1970) triggers F-039 confirmation flow, NOT silent conversion.
- **Forbidden**:
  - ❌ active text claiming the base is `1900-01-01` — that base produces results 2 days off Excel's own display. Active references to `1900-01-01` in this Blueprint or in BL Architecture are a regression (RCG-005 / F-019); only historical/rejected mentions in Resolution Notes are permitted.
  - ❌ converting Excel serials via local-timezone `datetime` math (would shift by one day depending on host clock).
  - ❌ silent conversion of suspicious serial columns without the F-039 confirmation flow.

### 8.9 Two-digit year cutoff

- `policy.two_digit_year_cutoff` (default 2069).
- `25` → `2025`، `75` → `1975` (per default).
- Adjustable via Configuration policy.

### 8.10 Invalid date result

```
DateParseResult (frozen dataclass):
  success: bool
  parsed_date: date | None
  original_value: str | None
  parse_reason: str | None  # error code if failure
```

- `success=True`: `parsed_date` set.
- `success=False`: `parsed_date=None`، `parse_reason` set (e.g., `'UNRECOGNIZED_FORMAT'`).
- Never raises (invariant from current `to_date(value)` pattern).

### 8.11 No exceptions for normal parse failure

- Public API never raises on parse failure.
- Exception reserved for invariant violations (e.g., DatePolicy malformed — should be caught at Configuration construction).

### 8.12 Separation between parse / display / storage

- **Parse / normalize** (BL) → `date` object.
- **Display** (UI) → format date for user via i18n.
- **Storage** (Database) → ISO format `YYYY-MM-DD` (PostgreSQL native).
- Excel export (Services) → user-friendly format.

### 8.13 Current date provider contract

- Per §16: `ClockProvider` Protocol.
- Application Service obtains current date via injected ClockProvider.
- BL `days_remaining(deadline، current_date)` accepts `current_date` parameter.

### 8.14 UI / import use same parser without duplicating rules

- UI form date input → Application Service → BL.parse_date.
- Import row date column → Application Service → BL.parse_date.
- Single source: BL.parse_date is the only public date parsing API.

### 8.15 Tests required (canonical — RCG-005 / F-019 + RCG-005 / F-024 + RCG-004 / F-018 coverage)

Per-format-group tests (§8.4):
- [ ] **Group 1 — ISO numeric**: `2026-03-15`, `2026/03/15`, `2026.03.15` → all `date(2026, 3, 15)`.
- [ ] **Group 2 — European numeric (DD/MM default)**: `15/03/2026`, `15-03-2026`, `15.03.2026`, `15 03 2026` → all `date(2026, 3, 15)`.
- [ ] **Group 3 — Two-digit year**: `15/03/26` → `date(2026, 3, 15)`; `15/03/99` → `date(1999, 3, 15)`; cutoff boundary tested at `policy.two_digit_year_cutoff` ± 1.
- [ ] **Group 4 — English named months**: `April 26, 2026`, `Apr 26 2026`, `26 April 2026` → all `date(2026, 4, 26)`.
- [ ] **Group 5 — Arabic named months**: `26 نيسان 2026` → `date(2026, 4, 26)`; `26 أبريل 2026` → `date(2026, 4, 26)`; `26 كانون الثاني 2026` → `date(2026, 1, 26)`.
- [ ] **Group 6 — Ordinals**: `26th April 2026`, `April 26th, 2026`, `1st of May 2026` → correct dates with ordinal suffixes stripped.
- [ ] **Group 7 — Excel serial CANONICAL TEST**: `parse_date(45000, DatePolicy.default()) → date(2023, 3, 15)`. **This test fails if the epoch base ever drifts from `1899-12-30`** — the test is the regression guard for F-019.
- [ ] **Group 7 — Excel serial boundary tests**: serial `1` → `date(1899, 12, 31)`; serial `61` → `date(1900, 3, 1)`.
- [ ] **Group 7 — Excel serial fractional**: `45000.5` → `date(2023, 3, 15)` (fraction truncated).
- [ ] **Group 7 — Excel serial negative**: `-1` → `DateParseResult(success=False, ...)`.
- [ ] **Group 7 — Excel serial non-date column**: bare integer in non-date column does NOT silently convert.
- [ ] **Group 7 — F-039 suspicious column**: column with median_year < 1970 → `is_likely_excel_serial` flags warning; Application Service surfaces F-039 confirmation flow (NOT silent conversion).
- [ ] **Group 8 — ISO datetime**: `2026-03-15T00:00:00`, `2026-03-15 09:30:00` → `date(2026, 3, 15)` (time truncated).
- [ ] **Group 9 — Pandas Timestamp / NaT**: `pd.Timestamp('2026-03-15')` → `date(2026, 3, 15)`; `pd.NaT` → `DateParseResult(success=False, parsed_date=None, parse_reason='NA')` collapsed to `None`-equivalent.
- [ ] **Group 10 — Python date / datetime passthrough**: `date(2026, 3, 15)` → `date(2026, 3, 15)`; `datetime(2026, 3, 15, 9, 30)` → `date(2026, 3, 15)`.
- [ ] **Group 11 — Prefixed (F-018 coverage)**: `Due: 15/03/2026`, `NEW DEADLINE: April 26, 2026`, `Renewal Date: 2026-03-15` → correct dates with prefix stripped.
- [ ] **Group 11 — Prefix case-insensitivity**: `due: 15/03/2026` and `DUE: 15/03/2026` → same result.
- [ ] **Group 11 — Unknown prefix**: `Random Label: 15/03/2026` → prefix NOT in `policy.input_prefixes` → no stripping → format parser sees `Random Label: 15/03/2026` as garbage → `DateParseResult(success=False, ...)` (does NOT silently fabricate a date).
- [ ] **Group 11 — Custom prefix policy**: extending `policy.input_prefixes` with `("الموعد:",)` → `الموعد: 15/03/2026` parses correctly without parser-code change.
- [ ] **Group 11 — Prefix not in display catalog**: `policy.input_prefixes` and UI / i18n display labels are independent (changing one does NOT affect the other).
- [ ] **Group 12 — Persian / Arabic-Indic digits**: `٢٦/٠٤/٢٠٢٦` → `date(2026, 4, 26)`.
- [ ] **Group 13 — Mixed whitespace**: `15 March 2026` (NBSP) → `date(2026, 3, 15)`; `15‏ March 2026` (RTL marker) → `date(2026, 3, 15)`; `15 March, 2026` (stray comma) → `date(2026, 3, 15)`.

Behavioural / invariant tests:
- [ ] **DD/MM default test** (Acid Test from current §6.7): `02/03/2026` → `date(2026, 3, 2)` NOT `date(2026, 2, 3)`.
- [ ] **Format priority change test**: switching `policy.format_priority` to MM/DD-first → `02/03/2026` → `date(2026, 2, 3)` (silent override allowed only via policy, never by parser).
- [ ] **Invalid input test**: `'garbage'` → `DateParseResult(success=False, parse_reason='UNRECOGNIZED_FORMAT')`.
- [ ] **Empty string test**: `''` → `DateParseResult(success=False, ...)` with `original_value=''`.
- [ ] **None input test**: `None` → `DateParseResult(success=False, ...)`.
- [ ] **No exceptions invariant**: no input value (including malformed, null, NaT, non-string) raises an exception from the public `parse_date` API (per §8.11).
- [ ] **No display logic in BL** (static check): `business_logic/dates.py` does NOT import any UI display module; date display strings are NOT generated inside BL.
- [ ] **No DD/MM-vs-MM/DD silent flip**: changing host locale at runtime does NOT change parsing behaviour — only `policy.format_priority` does.

### 8.16 Acceptance tests

- [ ] All §8.15 tests pass.
- [ ] Static check: لا duplicate date parsing logic outside `business_logic/dates.py`.
- [ ] Application Service test: import row date parsed via BL.parse_date.

---

## 9. Notification Decision Blueprint

### 9.1 Conceptual contract

**Function**: `decide_notification(input: NotificationDecisionInput) → NotificationDecision`.

### 9.2 Input object

```
NotificationDecisionInput (frozen dataclass):
  case_id: int                       # for cycle dedup tracking only
  case_status: DeadlineStatus
  notified_today: bool
  policy: NotificationPolicy
  cycle_context: CycleContext        # immutable snapshot
  current_date: date                 # injected
```

### 9.3 CycleContext

```
CycleContext (frozen dataclass):
  added_ids: frozenset[int]          # case_ids already decided this cycle
  cycle_id: str                      # for traceability
```

- Immutable. BL does not mutate.
- Application Service builds, passes to BL.

### 9.4 Output object

```
NotificationDecision (frozen dataclass):
  should_notify: bool
  category: NotificationCategory
  reason_code: ReasonCode
```

### 9.5 NotificationCategory enum

```
NotificationCategory (Enum):
  URGENT = 'URGENT'         # EXPIRED + notify_expired=True, DANGER
  NORMAL = 'NORMAL'         # WARNING
  SUPPRESSED = 'SUPPRESSED' # not notified
```

### 9.6 Reason codes (subset)

```
ReasonCode (Enum):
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
```

### 9.7 EXPIRED behavior (canonical — RCG-006 / F-025 reconciliation)

**Decision rules**:
- `case_status == EXPIRED + policy.notify_expired == True` → `(should_notify=True، category=URGENT، reason=EXPIRED_NAG)`.
- `case_status == EXPIRED + policy.notify_expired == False` → `(should_notify=False، category=SUPPRESSED، reason=EXPIRED_SUPPRESSED_BY_POLICY)`.
- لا grace window.

**Dedup model — three independently-named concepts** (this distinction is the F-025 fix; conflating these three was the contradiction). The phrase "No daily dedup for EXPIRED" historically meant **only the daily `notified_today` row from Repository** — it does NOT mean "no dedup of any kind for EXPIRED":

| Dedup concept | Where applied | Applies to EXPIRED? | Source |
|---------------|---------------|---------------------|--------|
| **Daily-notification dedup** | `input.notified_today: bool` from Repository (one calendar day per case) | **NO** — EXPIRED with `policy.notify_expired == True` is unlimited per audit 2026-04-19. `notified_today=True` MUST NOT suppress EXPIRED. | This §9.7 |
| **Same-cycle idempotency** | `input.cycle_context.added_ids: frozenset[int]` (one run of one notification cycle) | **YES — uniformly applies to all cases including EXPIRED** (H-2 invariant — prevents double-emission within one cycle when dead-letter retry path and main loop both surface the same case_id). This is NOT a daily dedup; it expires at end-of-cycle. | §9.11 |
| **Other dedups** | UI duplicate-row prevention; dispatch retry dedup; event idempotency_key | NOT a Business Logic decision — owned by UI / Communication / Cross-Cutting Eventing. | UI / Comm / Cross-Cutting future |

**Decision-table contract**:
- `case_status == EXPIRED + policy.notify_expired == True + notified_today == True` → STILL notify (URGENT, `EXPIRED_NAG`). `notified_today` is **ignored** for EXPIRED-with-NOTIFY_EXPIRED. ✅
- `case_status == EXPIRED + policy.notify_expired == True + case_id ∈ cycle_context.added_ids` → SUPPRESSED (`ALREADY_DECIDED_IN_CYCLE`) per §9.11 — same-cycle idempotency applies. ✅
- The §9.11 cycle-dedup short-circuit MUST be evaluated AFTER the §9.7 `policy.notify_expired == False` short-circuit (so a policy-disabled EXPIRED is `EXPIRED_SUPPRESSED_BY_POLICY`, not `ALREADY_DECIDED_IN_CYCLE`) AND BEFORE the daily-dedup decision branch for DANGER / WARNING.
- DANGER / WARNING continue to be subject to `notified_today` per `policy.repeat_notifications` (§9.9 unchanged).
- SAFE / NA never notify (§9.6 reason codes `SAFE_NOT_NOTIFIED` / `NA_NOT_NOTIFIED`).

**Forbidden under future** (RCG-006 / F-025 forbidden outcomes):
- ❌ Suppressing EXPIRED because `notified_today == True` when `policy.notify_expired == True`.
- ❌ Wording that says "dedup all cases" without explicitly excluding EXPIRED from daily-dedup OR explicitly distinguishing daily-dedup from cycle-dedup.
- ❌ Conflating `notified_today` (daily) with `added_ids` (per-run) in any decision branch.
- ❌ Losing the `policy.notify_expired == False` short-circuit (which is the only intended user-facing way to silence EXPIRED — the audit-pinned design from `current/15 §1.5`).

### 9.8 NOTIFY_EXPIRED policy interpretation

- Boolean from `NotificationPolicy.notify_expired`.
- BL reads via `input.policy.notify_expired`.
- Toggling switches behavior next decision call.

### 9.9 DANGER / WARNING repeat behavior

- `case_status in {DANGER, WARNING}`:
  - `notified_today == True + policy.repeat_notifications == False` → `SUPPRESSED + reason=*_DEDUP_TODAY`.
  - `notified_today == False` → notify (URGENT for DANGER، NORMAL for WARNING).
  - `notified_today == True + policy.repeat_notifications == True` → notify (REPEAT reason code).

### 9.10 notified_today input

- BL receives snapshot from Repository (Application Service queries).
- BL does NOT mutate notified_today.
- Mark-notified persistence = Repository (per `02_database/future` §7.1).

### 9.11 Cycle dedup input — same-cycle idempotency (RCG-006 / F-025 reconciliation)

- BL checks `input.case_id in input.cycle_context.added_ids`.
- If yes → `(should_notify=False، SUPPRESSED، ALREADY_DECIDED_IN_CYCLE)`.
- BL does NOT mutate `added_ids` — Application Service updates after each decision.

**This is same-cycle idempotency, NOT daily dedup**. It applies uniformly to **all cases including EXPIRED** (H-2 invariant). It is NOT in tension with §9.7's "No daily dedup for EXPIRED" — those are two different concepts:
- §9.7's "no daily dedup for EXPIRED" → `input.notified_today` MUST NOT suppress EXPIRED-with-NOTIFY_EXPIRED. This is a per-day Repository state.
- §9.11's `added_ids` cycle dedup → prevents double-emission of the same case_id within ONE run of ONE cycle (e.g., the same case appearing on both the dead-letter retry list and the main candidate list). This is a per-run in-memory set that expires at end-of-cycle.

**Evaluation order** (canonical for the `decide_notification` decision tree):
1. SAFE / NA → SUPPRESSED (`SAFE_NOT_NOTIFIED` / `NA_NOT_NOTIFIED`).
2. EXPIRED + `policy.notify_expired == False` → SUPPRESSED (`EXPIRED_SUPPRESSED_BY_POLICY`) per §9.7.
3. **§9.11 cycle dedup**: `case_id ∈ cycle_context.added_ids` → SUPPRESSED (`ALREADY_DECIDED_IN_CYCLE`) — applies to ALL remaining states including EXPIRED.
4. EXPIRED + `policy.notify_expired == True` → URGENT (`EXPIRED_NAG`) — `notified_today` is ignored at this branch.
5. DANGER / WARNING → daily-dedup decision per §9.9 using `notified_today` and `policy.repeat_notifications`.

### 9.12 No dispatch in BL

- BL returns NotificationDecision.
- Application Service / NotificationCycleService:
  - If `should_notify=True`:
    - Repository.mark_notified (atomic، F-011).
    - Notifier.dispatch (Services).
    - On dispatch failure: BL.classify_dead_letter → Services queue.

### 9.13 No persistence in BL

- لا Repository calls in BL.
- لا event_bus.publish in BL.
- Decision returned, caller persists.

### 9.14 Tests required

EXPIRED dedup distinction (RCG-006 / F-025 regression guards):
- [ ] **EXPIRED + notify_expired=True + notified_today=False**: URGENT (`EXPIRED_NAG`).
- [ ] **EXPIRED + notify_expired=True + notified_today=True**: STILL URGENT (`EXPIRED_NAG`) — `notified_today` MUST NOT suppress EXPIRED. Daily-dedup bypass for EXPIRED is the audit-pinned 2026-04-19 unlimited-nag contract.
- [ ] **EXPIRED + notify_expired=True + notified_today=True + case_id ∈ cycle_context.added_ids**: SUPPRESSED (`ALREADY_DECIDED_IN_CYCLE`) — same-cycle idempotency applies to EXPIRED too. This proves §9.11 cycle dedup is independent of §9.7 daily-dedup bypass.
- [ ] **EXPIRED + notify_expired=False**: SUPPRESSED (`EXPIRED_SUPPRESSED_BY_POLICY`) regardless of `notified_today` or `added_ids`.

DANGER / WARNING dedup behaviour:
- [ ] **DANGER + notified_today=False**: URGENT.
- [ ] **DANGER + notified_today=True + repeat=False**: SUPPRESSED.
- [ ] **DANGER + notified_today=True + repeat=True**: URGENT (REPEAT reason).
- [ ] **WARNING + notified_today=False**: NORMAL.
- [ ] **WARNING + notified_today=True + repeat=False**: SUPPRESSED.

SAFE / NA:
- [ ] **SAFE**: SUPPRESSED (`SAFE_NOT_NOTIFIED`).
- [ ] **NA**: SUPPRESSED (`NA_NOT_NOTIFIED`).

Cycle / decision invariants:
- [ ] **Cycle dedup uniform**: same case_id twice in cycle → `ALREADY_DECIDED_IN_CYCLE` for any case_status (DANGER / WARNING / EXPIRED with notify_expired=True).
- [ ] **Cycle dedup short-circuits before daily-dedup branch**: DANGER + notified_today=False + case_id ∈ added_ids → `ALREADY_DECIDED_IN_CYCLE` (NOT URGENT).
- [ ] **Evaluation-order regression guard**: EXPIRED + notify_expired=False + case_id ∈ added_ids → `EXPIRED_SUPPRESSED_BY_POLICY` (NOT `ALREADY_DECIDED_IN_CYCLE`) — proves §9.7 policy short-circuit precedes §9.11 cycle dedup.
- [ ] **Decision determinism**: same input → same output.
- [ ] **No dispatch test**: BL has no `notifier` import (CI grep).
- [ ] **No persistence test**: BL has no Repository import (CI grep).

### 9.15 Acceptance tests

- [ ] All §9.14 tests pass.
- [ ] Static check: لا `from modules import notifier` in BL.
- [ ] Static check: لا `event_bus.publish` in BL.
- [ ] Decision table coverage: all (status × notify_expired × repeat × notified_today × in_cycle) combinations tested.

---

## 10. Import Validation Blueprint

### 10.1 Conceptual contract

**Function**: `validate_case_row(input: ImportRowInput) → ImportValidationResult`.

### 10.2 Input

```
ImportRowInput (frozen dataclass):
  row_data: Mapping[str, Any]        # raw row from Excel parsed column → value
  column_mapping: ColumnMapping       # maps column_meta keys to row_data keys
  policy: DomainPolicy                # composite policy
  scope: str                          # target workspace
  current_date: date                  # injected
```

### 10.3 Output

```
ImportValidationResult (frozen dataclass):
  is_valid: bool
  errors: tuple[DomainValidationError, ...]   # blocking
  warnings: tuple[DomainValidationWarning, ...] # fixable + informational
  normalized_row: Mapping[str, Any] | None    # post-normalization, None if blocking
```

### 10.4 Blocking errors

- Required field missing (per `policy.required_fields`).
- Deadline parse failure with no fallback.
- Status reference unmappable + not creatable.
- JSONB user_field type mismatch (per column_meta + policy).
- Out-of-range value (e.g., negative threshold).

### 10.5 Fixable warnings

- `is_na=True + deadline_date set` → consistency warning، suggested fix.
- Suspicious Excel serial date → user confirmation needed.
- Format ambiguity (e.g., `02/03/2026` could be Mar 2 or Feb 3).
- Unmappable status (suggest manual mapping).

### 10.6 Informational warnings

- Default value applied (e.g., empty country → policy default).
- Field truncated (e.g., name > max_length truncated).

### 10.7 Normalized row output

- Post-validation، contains:
  - Normalized dates (date objects).
  - Trimmed strings.
  - Default values applied.
  - Type coercions complete.
- Ready for Repository.insert (storage doesn't re-normalize).

### 10.8 Required fields

- `policy.required_fields` = tuple of field names (from RoleProfile.required_settings analog for cases).
- Missing → `DomainValidationError(code='REQUIRED_FIELD_MISSING'، field=name)`.

### 10.9 Deadline / date validation

- Calls `business_logic.dates.parse_date(value، policy.date_policy)`.
- `success=False` → blocking error OR fixable warning (per policy.deadline_required_for_role).
- `is_na=True + deadline set` → fixable warning (CLI-07).

### 10.10 Status mapping validation

- Calls `business_logic.status_rules.map_status_for_import(import_value، policy)`.
- Mappable → set status_id in normalized_row.
- Unmappable → fixable warning with suggestions.

### 10.11 Dynamic field validation

- Per `02_database/future` §10:
- `policy.column_meta` defines user_fields schema per scope.
- BL validates JSONB shape:
  - Type matches column_meta.data_type.
  - Range satisfies validation_rules.
- Mismatch → blocking OR fixable per severity.

### 10.12 Duplicate semantic key

- BL computes `business_logic.deduplication.compute_dedup_key(row، scope) → DedupKey`.
- BL does NOT query DB — Application Service queries Repository.find_duplicates_by_key.
- Application Service surfaces "potential duplicate" as fixable warning.

### 10.13 Domain error codes

- Enum `ReasonCode` with stable codes (e.g., `'IMPORT_REQUIRED_FIELD_MISSING'`).
- لا hardcoded strings.
- UI catalogs map codes to user-facing messages (i18n).

### 10.14 Tests required

- [ ] Required field missing → blocking error.
- [ ] Deadline parse failure → blocking OR fixable per policy.
- [ ] is_na + deadline set → fixable warning.
- [ ] Excel serial heuristic → fixable warning.
- [ ] Status mapping unmappable → fixable warning.
- [ ] Dynamic field type mismatch → blocking error.
- [ ] Out-of-range numeric → blocking error.
- [ ] Truncation → informational warning.
- [ ] Normalized row equality test (same input + policy → same normalized output).
- [ ] All-or-nothing test: row with errors AND warnings → errors block، warnings preserved.

### 10.15 Separation summary

| Concern | Owner |
|---------|-------|
| Per-row domain validation | Business Logic |
| Pipeline orchestration (read → validate → write) | Services & Jobs (ImportApplicationService) |
| Database transaction / atomicity | Database (Repository.transaction) |
| Database uniqueness enforcement | Database (constraint) |
| UI import wizard display | UI |
| Error i18n translation | UI / messages catalog |

### 10.16 Prevent duplication

- ❌ لا validation logic in `cases_db._validate_case_fields` (current pattern eliminated).
- ❌ لا validation logic in `record_form._validate_fields` (UI calls Application Service which calls BL).
- ❌ لا validation logic in `import_validator` outside BL contract.
- ❌ لا validation logic in `import_writer` outside BL contract.

### 10.17 Acceptance tests

- [ ] All §10.14 tests pass.
- [ ] Static check: لا duplicate validation logic in non-BL modules (CI grep for known field validation patterns).
- [ ] Application Service test: import pipeline calls BL.validate_case_row per row.
- [ ] Single-source test: same row + same policy → same ValidationResult anywhere it's called.

---

## 11. Deduplication / Duplicate Semantics Blueprint

### 11.1 Decision

**Pure BL canonical key function + Database constraint enforcement.** Split per architecture §5 entries 14-15.

### 11.2 Canonical key fields

- `(LOWER(TRIM(trademark_name)), LOWER(TRIM(app_no)), LOWER(TRIM(country)))` per current.
- Configurable via `policy.dedup_fields` for future field list changes.

### 11.3 Conceptual contract

**Function**: `compute_dedup_key(input: CaseDedupInput) → DedupKey`.

### 11.4 Input

```
CaseDedupInput (frozen dataclass):
  case_data: Mapping[str, Any]
  scope: str
  policy: DedupPolicy   # field list + normalization rules
```

### 11.5 Output

```
DedupKey (frozen dataclass):
  scope: str
  values: tuple[str, ...]   # normalized field values
  is_essential_complete: bool  # True if all essential fields non-empty
```

`__eq__` and `__hash__` based on `(scope, values)`.

### 11.6 Lower / trim normalization

- Each field: `value.strip().lower()`.
- Unicode normalization: NFC (matches Database storage).
- Whitespace collapse internal: optional per policy.

### 11.7 NULLIF / empty semantics

- Empty essential field → key includes empty string.
- `is_essential_complete=False` → BL signals "cannot dedup against complete keys".
- Database matches partial unique index `WHERE deleted_at IS NULL` per `02_database/future` §5.

### 11.8 Scope awareness

- DedupKey scoped per workspace (per current pattern).
- Cross-scope duplicates allowed (separate workspaces).

### 11.9 Relationship to Database unique index

- Database constraint enforces uniqueness on `(scope، LOWER(TRIM(trademark_name))، LOWER(TRIM(app_no))، LOWER(TRIM(country)))` partial index.
- BL canonical key matches by construction.
- Drift = bug → CI test verifies.

### 11.10 How import validation uses

- `import_validation.validate_case_row` calls `compute_dedup_key`.
- Result included in ImportValidationResult.
- Application Service queries Repository.find_duplicates_by_key(keys) for actual conflicts.
- Application Service surfaces conflicts as fixable warnings.

### 11.11 How Application Service queries DB

```
# Application Service composes:
keys = [bl.compute_dedup_key(row, scope, policy) for row in rows]
existing = repo.find_duplicates_by_key(keys, scope, transaction=txn)
# Surface to user: rows with matching keys = potential duplicates
```

### 11.12 Tests required

- [ ] Lower/trim test: `'  Mark X  '` and `'mark x'` produce same key.
- [ ] NFC test: composed and decomposed Arabic produce same key.
- [ ] Empty field test: `is_essential_complete=False` correctly set.
- [ ] Scope-aware test: same fields different scope → different keys (`__eq__` False).
- [ ] Constraint match test: BL key matches Database constraint normalization.

### 11.13 Acceptance tests

- [ ] All §11.12 tests pass.
- [ ] Static check: لا dedup logic outside `business_logic/deduplication.py`.
- [ ] Database integration test: BL key matches DB constraint.

---

## 12. Status and Domain Validation Blueprint

### 12.1 Status validation contract

**Function**: `validate_status_value(input: StatusValidationInput) → ValidationResult`.

### 12.2 Input

```
StatusValidationInput (frozen dataclass):
  status_data: Mapping[str, Any]   # name, color, sort_order
  scope: str
  policy: StatusPolicy             # length cap, allowed chars, etc.
```

### 12.3 Validation rules

- Name length: 1-100 (per current).
- Allowed chars: letters، digits، spaces، hyphens، Arabic chars (per current `validate_status_name`).
- NULL bytes / control chars rejected (F-15).
- Case-insensitive uniqueness (DB enforces، BL signals canonical form).

### 12.4 Status mapping from import

**Function**: `map_status_for_import(input: StatusMappingInput) → StatusMappingResult`.

### 12.5 Mapping input

```
StatusMappingInput (frozen dataclass):
  import_value: str                # user-supplied status text from Excel
  available_statuses: tuple[StatusOption, ...]  # from Repository (via Application Service)
  scope: str
  policy: StatusPolicy
```

### 12.6 Mapping output

```
StatusMappingResult (frozen dataclass):
  matched_status_id: int | None
  match_quality: MatchQuality      # EXACT, CASE_INSENSITIVE, FUZZY, UNMATCHED
  suggestions: tuple[StatusOption, ...]  # for fixable warning
```

### 12.7 Unknown status behavior

- `match_quality == UNMATCHED` + `policy.allow_create_on_unmapped == True` → fixable warning suggesting create.
- `match_quality == UNMATCHED` + `policy.allow_create_on_unmapped == False` → blocking error.
- L-5 unknown enum fail-safe: caller may default to NA / undefined.

### 12.8 Allowed transitions

- **Initial scope**: لا transition restrictions. لا workflow.
- Future: لو workflow added، BL provides `validate_transition(from_status, to_status, scope) → bool`. (open question §25).

### 12.9 Relationship to Database FK

- Status existence = Database FK (`cases.status_id REFERENCES status_meta.id`).
- BL validates name format، Database enforces reference integrity.
- Mismatch (BL says valid، Database FK says invalid) = bug — fail loud at Application Service.

### 12.10 Relationship to UI display

- UI displays status name from Repository read.
- UI translates errors via i18n catalog (per Manifest §4.7).
- BL produces typed validation results، not user-facing strings.

### 12.11 Tests required

- [ ] Length cap test (101 chars → blocking).
- [ ] Allowed chars test (special unicode allowed by policy).
- [ ] NULL byte rejection test.
- [ ] Case-insensitive uniqueness signal test.
- [ ] Status mapping exact match test.
- [ ] Status mapping case-insensitive match test.
- [ ] Status mapping fuzzy match test (with policy threshold).
- [ ] Status mapping unmatched + suggestions test.

### 12.12 Acceptance tests

- [ ] All §12.11 tests pass.
- [ ] Static check: لا status validation logic outside `business_logic/status_rules.py`.

---

## 13. Policy Consumption Blueprint

### 13.1 Policy types

```
ThresholdPolicy (Protocol):
  alert_threshold_days: int
  danger_threshold_days: int
  generation: int

NotificationPolicy (Protocol):
  notify_expired: bool
  repeat_notifications: bool
  generation: int

DatePolicy (Protocol):
  format_priority: tuple[str, ...]
  excel_handling: ExcelDateHandling     # canonical epoch_base = date(1899, 12, 30) per §8.8 (RCG-005 / F-019)
  locale_months: tuple[MonthLocale, ...]
  two_digit_year_cutoff: int
  input_prefixes: tuple[str, ...]       # case-insensitive deadline-text prefixes per §8.4a (RCG-004 / F-018);
                                        # default ('Due:', 'NEW DEADLINE:', 'Renewal Date:'); Arabic equivalents added by Configuration data
  generation: int

DomainPolicy (Composite):
  thresholds: ThresholdPolicy
  notifications: NotificationPolicy
  dates: DatePolicy
  required_fields: tuple[str, ...]
  dedup_fields: tuple[str, ...]
  status_policy: StatusPolicy
  generation: int
```

### 13.2 Generation field

- Each policy includes `generation: int`.
- Application Service captures snapshot، compares for stale-detection.
- BL doesn't track generation — receives latest snapshot per call.

### 13.3 Immutable policy snapshot

- Configuration produces frozen Pydantic model OR frozen dataclass.
- BL accepts via Protocol-typed parameter (duck-typed attribute access).
- لا mutation post-construction.

### 13.4 No BL cache

- BL does NOT cache policies across calls.
- Each function call receives fresh policy parameter.
- Caching = Application Service / Configuration responsibility (per `06_configuration_and_identity/future` §16).

### 13.5 Application Service / PolicyProvider

- `SettingsAwarePolicyProvider` (Services & Jobs / Configuration helper):
  - `get_threshold_policy(scope) → ThresholdPolicy`.
  - `get_notification_policy(scope) → NotificationPolicy`.
  - `get_date_policy() → DatePolicy`.
  - `get_domain_policy(scope) → DomainPolicy` (composite).
- Application Service obtains via injection at boot.
- Per request: PolicyProvider returns latest policies (with current generation).

### 13.6 What happens when policy generation changes

- Application Service captures snapshot at start of operation.
- During operation: BL evaluations consistent with snapshot.
- Post-operation: Application Service queries fresh generation for next call.
- Generation guard at Database level (per `02_database/future` §8.5) ensures atomicity.

### 13.7 No reads from forbidden modules

Static checks (CI grep on BL modules):
- ❌ `from utils import setting_keys`.
- ❌ `from modules import settings_db`.
- ❌ `from utils import app_config`.
- ❌ raw config dictionaries.

### 13.8 Tests required

- [ ] Policy injection test: BL function with policy A produces result A، policy B produces result B.
- [ ] Generation independence test: BL doesn't read `policy.generation` for rule logic (only Application Service uses).
- [ ] No global cache test: BL function called twice with different policies → independent results.
- [ ] Static check: لا config imports in BL.

### 13.9 Acceptance tests

- [ ] All §13.8 tests pass.
- [ ] Application Service test: PolicyProvider returns fresh snapshot per call.

---

## 14. Dead-Letter Domain Disposition Blueprint (RCG-005 / F-023 reconciliation)

> **هذا قِسم إِلزامي. Ownership precise.**

### 14.0 Boundary against Cross-Cutting Reliability primitives (canonical — RCG-005 / F-023)

This section defines a **pure domain disposition rule**. It is **NOT a Cross-Cutting Reliability primitive**. The two responsibilities are non-overlapping:

| Concern | Owner | What it does |
|---------|-------|--------------|
| **Operational Reliability primitives** — `RetryPolicy`, `RetryExecutor`, `TimeoutPolicy`, `CircuitBreaker`, `BreakerRegistry`, operational `FailureClassifier` / `FailureCategory` (16 categories), backoff execution, breaker state machine (CLOSED / OPEN / HALF_OPEN), nested-retry guard, timeout enforcement | **Cross-Cutting Primitives** (per Cross-Cutting Architecture §11–§17 + §19; per Manifest §4.2) | Decides *operationally* whether-and-when to retry: schedules attempts, enforces backoff, opens / closes breakers, applies timeouts. **Active operational state**. |
| **Domain dead-letter disposition** — `classify_dead_letter(input) → DeadLetterDisposition` (this §14) | **Business Logic** (this layer) | Decides *domain-wise* whether a domain failure outcome (e.g., `CASE_NOT_FOUND`, `TOMBSTONE_RACE`, `AUTH_ERROR`, `NETWORK_TIMEOUT`) is worth retrying at all from the *domain*'s perspective. **Pure function. No state. No side effects. No execution.** |

**Why both layers exist without overlap**:
- Cross-Cutting Reliability answers: *"given a typed exception, what RetryPolicy applies and how do I execute the next attempt?"*
- BL `classify_dead_letter` answers: *"given a domain failure (a `FailureReason` describing what happened to a notification dispatch), is this kind of failure something the domain says is worth retrying — or is it permanent / a no-op / already-resolved?"*

**Naming discipline (forbidden under future)**:
- ❌ Calling this section "Reliability classification rule" — it is a **domain disposition rule**.
- ❌ Naming the output type `FailureClassifier` — that name belongs to Cross-Cutting `FailureClassifier(Protocol)` per Cross-Cutting Architecture §13.
- ❌ Naming the output type `RetryPolicy` — that name belongs to Cross-Cutting `RetryPolicy` per Cross-Cutting Architecture §11.
- ❌ Importing any Cross-Cutting Reliability primitive into `business_logic/` modules. CI-grep enforced (per §29 forbidden imports).
- ❌ BL implementing a `RetryExecutor`, `CircuitBreaker`, `BreakerRegistry`, or `TimeoutPolicy`. These are Cross-Cutting primitives only.
- ❌ Cross-Cutting documenting domain dead-letter semantics — those are domain rules and stay in BL §14.
- ❌ The two enums colliding: BL `FailureReason` (per §14.3 below — domain-shaped: `CASE_NOT_FOUND`, `TOMBSTONE_RACE`, etc.) vs Cross-Cutting `FailureCategory` (per Cross-Cutting Architecture §13.1 — operational-shaped: `TRANSIENT_IO`, `PERMANENT_IO`, `AUTHENTICATION_FAILED`, etc.) MUST stay distinct enums in distinct modules.

**How Services & Jobs uses both layers together** (consumer pattern):
1. NotificationDispatch attempts to deliver a notification.
2. Dispatch fails with a typed exception.
3. Cross-Cutting `FailureClassifier.classify(exception) → FailureCategory` — operational classification.
4. Cross-Cutting `RetryExecutor` (using a registered `RetryPolicy`) decides whether and how to attempt the call again at the *transport / IO* level. This is the operational retry loop.
5. After Cross-Cutting Reliability has exhausted its operational retries (or classified as non-retryable up front), the failure becomes a *domain* event: a notification could not be delivered.
6. Application Service constructs a BL `DeadLetterDecisionInput` with a domain-shaped `FailureReason` (mapped from the exception class — NOT from `FailureCategory`).
7. BL `classify_dead_letter(input) → DeadLetterDisposition` returns the domain disposition: `RETRY_REQUESTED` (queue for later domain-level retry), `GIVE_UP` (permanently dead), or `LOG_ONLY` (e.g., tombstone race — not a real failure).
8. Application Service / DeadLetterQueueService persists / removes / logs accordingly. Same-cycle idempotency (§9.11) applies on the next cycle.

The two retry loops are **stacked, not duplicated**: Cross-Cutting Reliability handles *operational* retries (within one dispatch attempt). BL `DeadLetterDisposition` decides *domain-level* re-queueing (across cycles).

### 14.1 BL-owned: domain disposition rule ONLY

**Function**: `classify_dead_letter(input: DeadLetterDecisionInput) → DeadLetterDisposition`.

The output type is named **`DeadLetterDisposition`** (renamed from `DeadLetterDecision` per RCG-005 / F-023 — "decision" was ambiguous with Cross-Cutting Reliability decisions; "disposition" makes the domain-rule nature explicit).

### 14.2 Input

```
DeadLetterDecisionInput (frozen dataclass):
  case_id: int                    # for tracking only
  failure_reason: FailureReason   # domain-shaped enum (NOT Cross-Cutting FailureCategory)
  attempt_count: int              # current retry attempt count
  last_failure_at: datetime       # for cooldown computation
  current_date: date              # injected
  policy: DeadLetterPolicy        # max_attempts, cooldown, etc.
```

### 14.3 FailureReason enum

```
FailureReason (Enum):
  NETWORK_TIMEOUT = 'NETWORK_TIMEOUT'
  TRANSPORT_ERROR = 'TRANSPORT_ERROR'
  SERVER_REJECTED = 'SERVER_REJECTED'  # 4xx
  SERVER_ERROR = 'SERVER_ERROR'        # 5xx
  AUTH_ERROR = 'AUTH_ERROR'             # 401/403
  CASE_NOT_FOUND = 'CASE_NOT_FOUND'
  TOMBSTONE_RACE = 'TOMBSTONE_RACE'
  USER_CANCELLED = 'USER_CANCELLED'
  PERMANENT_ERROR = 'PERMANENT_ERROR'
  UNKNOWN = 'UNKNOWN'
```

### 14.4 Output (renamed per RCG-005 / F-023)

```
DeadLetterDisposition (frozen dataclass):
  action: DeadLetterDispositionAction
  next_attempt_after: timedelta | None    # domain hint only — Services may override per queue capacity / load
  reason_code: ReasonCode
```

The type is **`DeadLetterDisposition`** (not `DeadLetterDecision`) and its `.action` field is **`DeadLetterDispositionAction`** (not `DeadLetterAction`) per the RCG-005 / F-023 naming discipline — both names make the "domain disposition, not Reliability primitive" boundary visible at the type level. Existing references in this Blueprint (e.g., earlier §2 inputs, §5 layer-table entries) that say "DeadLetterDecision" are historical and are reconciled by this section.

### 14.5 DeadLetterDispositionAction enum (renamed per RCG-005 / F-023)

```
DeadLetterDispositionAction (Enum):
  RETRY_REQUESTED = 'RETRY_REQUESTED'   # domain says: re-queue for later domain-level retry attempt
  GIVE_UP = 'GIVE_UP'                   # domain says: remove from queue, this is permanent
  LOG_ONLY = 'LOG_ONLY'                 # domain says: don't queue at all (e.g., tombstone race — not a real failure)
```

`RETRY_REQUESTED` (renamed from `RETRY` per RCG-005 / F-023) makes explicit that BL is **requesting** domain-level re-queueing; the actual *operational* retry execution is owned by Cross-Cutting `RetryExecutor` within a single dispatch attempt (per §14.0). The two retry loops do not collide.

### 14.6 Classification rules (action values are `DeadLetterDispositionAction` per §14.5)

| failure_reason | attempt_count vs max | action | next_attempt |
|----------------|----------------------|--------|--------------|
| NETWORK_TIMEOUT | < max_attempts | RETRY_REQUESTED | exponential backoff (domain hint) |
| NETWORK_TIMEOUT | >= max_attempts | GIVE_UP | None |
| TRANSPORT_ERROR | < max_attempts | RETRY_REQUESTED | exponential backoff (domain hint) |
| TRANSPORT_ERROR | >= max_attempts | GIVE_UP | None |
| SERVER_REJECTED (4xx non-auth) | any | GIVE_UP | None (permanent) |
| SERVER_ERROR (5xx) | < max_attempts | RETRY_REQUESTED | longer backoff (domain hint) |
| AUTH_ERROR | any | GIVE_UP | None (config issue, surface to operator) |
| CASE_NOT_FOUND | any | GIVE_UP | None |
| TOMBSTONE_RACE | any | LOG_ONLY | None (case deleted concurrently، not error) |
| USER_CANCELLED | any | LOG_ONLY | None |
| PERMANENT_ERROR | any | GIVE_UP | None |
| UNKNOWN | < max_attempts | RETRY_REQUESTED | conservative backoff (domain hint) |

### 14.7 Optional `next_attempt_after`

- Domain-owned suggestion (e.g., exponential backoff based on attempt_count).
- Services may override based on queue capacity, system load.
- BL provides hint، Services orchestrates timing.

### 14.8 What BL must NOT store

❌ **Forbidden**:
- Module-level set / list / dict for dead-letter queue.
- Persisted `notification_dead_letter` table awareness.
- Hydration on boot logic.
- Delivery confirmation removal (CLI-06 from current).
- Retry scheduler.
- Queue capacity management (DEAD_LETTER_MAX from current).
- Persistence locks (LGC-01 from current).
- Raw SQL.
- Database connection.

### 14.9 Services & Jobs owns lifecycle / queue orchestration

**Services & Jobs / DeadLetterQueueService**:
- Receives BL's `DeadLetterDisposition` (renamed per §14.4 / RCG-005 / F-023).
- If `RETRY_REQUESTED`: enqueues with `next_attempt_after` (Services may override the BL hint per queue capacity / load).
- If `GIVE_UP`: removes from queue + audit.
- If `LOG_ONLY`: emits log entry only.
- Hydrates queue on boot from Database.
- Schedules retry via scheduler.
- Manages capacity (drops oldest if queue full per HI-3).

### 14.10 Database owns persistence / storage contract

**Per `02_database/future` §7.4-style**:
- `DeadLetterStorageRepository` (or similar):
  - `add_entry(case_id، metadata، transaction)`.
  - `remove_entry(case_id، transaction)`.
  - `find_eligible_for_retry(current_time، transaction)`.
  - `count() → int`.
- Storage adapter only — لا BL logic in Repository.

### 14.11 Logging owns observability

- BL classification → log entry via shared logger.
- Logging owns retention + alert policy (per Manifest §4.1).
- Logging may publish events (queue depth alerts، repeated failures).

### 14.12 Tests required

- [ ] All `(failure_reason × attempt_count)` combinations from §14.6 tested.
- [ ] Exponential backoff calculation test.
- [ ] Auth error always GIVE_UP test.
- [ ] Tombstone race always LOG_ONLY test.
- [ ] Pure function test: same input → same output.

### 14.13 Static checks (RCG-005 / F-023 boundary checks added)

- [ ] Static check: لا `_dead_letter` global in BL.
- [ ] Static check: لا raw SQL in BL.
- [ ] Static check: لا queue mutation in BL (لا `set.add()`، `list.append()` for dead-letter state in BL modules).
- [ ] Static check: `BL.classify_dead_letter` returns only typed `DeadLetterDisposition` — لا side effects.
- [ ] **Static check (RCG-005 / F-023)**: zero references to Cross-Cutting Reliability primitive types in `business_logic/` modules — CI grep proves none of the following symbols appear: `RetryPolicy`, `RetryExecutor`, `TimeoutPolicy`, `CircuitBreaker`, `BreakerRegistry`, `NestedRetryGuard`. (BL does NOT own these primitives.)
- [ ] **Static check (RCG-005 / F-023)**: BL does NOT import or reference Cross-Cutting `FailureClassifier` or `FailureCategory`. The BL `FailureReason` enum (§14.3) is a domain-shaped enum living in BL; it is distinct from Cross-Cutting `FailureCategory` (16 operational categories per Cross-Cutting Architecture §13.1).
- [ ] **Static check (RCG-005 / F-023)**: no string in `business_logic/` actively says "Reliability classification" or "Reliability primitive" except inside `## Batch 6 ... Resolution Notes` historical sections.
- [ ] **Static check (RCG-005 / F-023)**: the output type name is `DeadLetterDisposition` (NOT `DeadLetterDecision`); the action enum name is `DeadLetterDispositionAction` (NOT `DeadLetterAction`); the action value names include `RETRY_REQUESTED` (NOT `RETRY`).

### 14.14 Acceptance criteria

- [ ] لا `_dead_letter` global in BL.
- [ ] لا raw SQL in BL.
- [ ] لا queue mutation in BL.
- [ ] BL returns only typed `DeadLetterDisposition`.
- [ ] All §14.12 tests pass.
- [ ] **Cross-layer consumer test (Services & Jobs side)**: a unit test where a notification dispatch fails first with a transient transport error → Cross-Cutting `RetryExecutor` retries operationally → after exhaustion, Application Service constructs `DeadLetterDecisionInput` with `failure_reason=TRANSPORT_ERROR` → BL returns `DeadLetterDisposition(action=RETRY_REQUESTED, ...)` → DeadLetterQueueService re-queues. Proves the two retry loops stack correctly without overlap (RCG-005 / F-023).
- [ ] **Cross-layer consumer test (Services & Jobs side)**: dispatch fails with `AUTH_ERROR` → Cross-Cutting `RetryExecutor` (configured with `bypass_breaker=True` for `AUTHENTICATION_FAILED`) does NOT retry operationally → Application Service constructs `DeadLetterDecisionInput` with `failure_reason=AUTH_ERROR` → BL returns `DeadLetterDisposition(action=GIVE_UP, ...)` → audit row + operator surface. Proves AUTH_ERROR is `GIVE_UP` at the domain level even though the operational layer also short-circuits (different reasons, same outcome).

---

## 15. Error / Warning / Result Model Blueprint

### 15.1 DomainValidationError

```
DomainValidationError (frozen dataclass):
  code: ReasonCode               # stable enum code
  field: str | None              # affected field
  message_key: str               # i18n catalog key
  context: Mapping[str, Any]     # for i18n interpolation
  severity: Severity = BLOCKING  # default
```

### 15.2 DomainValidationWarning

```
DomainValidationWarning (frozen dataclass):
  code: ReasonCode
  field: str | None
  message_key: str
  context: Mapping[str, Any]
  is_fixable: bool
  suggested_fix: Mapping[str, Any] | None
  severity: Severity = WARNING
```

### 15.3 ConsistencyWarning

```
ConsistencyWarning (frozen dataclass):
  code: ReasonCode               # e.g., 'INCONSISTENT_NA_WITH_DATE'
  context: Mapping[str, Any]
  log_once_key: str | None       # for caller dedup (NOT BL global)
```

### 15.4 ReasonCode enum

```
ReasonCode (Enum):
  # Deadline classification
  NA_BY_FLAG = 'NA_BY_FLAG'
  NA_BY_MISSING_DATE = 'NA_BY_MISSING_DATE'
  EXPIRED = 'EXPIRED'
  # Notification
  EXPIRED_NAG = 'EXPIRED_NAG'
  EXPIRED_SUPPRESSED_BY_POLICY = 'EXPIRED_SUPPRESSED_BY_POLICY'
  DANGER_FIRST_NOTIFY = 'DANGER_FIRST_NOTIFY'
  ...
  # Validation
  REQUIRED_FIELD_MISSING = 'REQUIRED_FIELD_MISSING'
  DEADLINE_INVALID = 'DEADLINE_INVALID'
  STATUS_UNMAPPABLE = 'STATUS_UNMAPPABLE'
  ...
  # Consistency
  INCONSISTENT_NA_WITH_DATE = 'INCONSISTENT_NA_WITH_DATE'
  ...
  # Dead-letter
  PERMANENT_AUTH_ERROR = 'PERMANENT_AUTH_ERROR'
  ...
```

### 15.5 i18n message key vs user-facing string

- BL produces `message_key` (e.g., `'error.deadline_invalid'`).
- UI looks up message via i18n catalog.
- Context payload provides interpolation values (e.g., `{'value': '32/13/2026'}`).
- لا pre-formatted user-facing strings in BL.

### 15.6 Context payload

- Mapping of field name → value for i18n interpolation.
- Keys stable (used in i18n templates).
- Values may include sensitive data — Application Service / Logging redacts before display.

### 15.7 Severity enum

```
Severity (Enum):
  BLOCKING = 'BLOCKING'           # operation cannot proceed
  WARNING = 'WARNING'             # operation proceeds with warning
  INFORMATIONAL = 'INFORMATIONAL' # for user awareness only
```

### 15.8 Blocking / fixable / informational classification

- BL decides via business rule (e.g., required field missing = BLOCKING).
- Application Service may override (rare، logged) — e.g., admin override for special cases.
- UI displays per severity.

### 15.9 No raw strings as public errors

- All public BL errors use typed structures.
- Internal logs may use formatted strings.

### 15.10 No UI messages in BL

- لا `'يجب ملء حقل العنوان'` (Arabic user-facing) in BL.
- UI catalog owns Arabic / English / future locale strings.

### 15.11 Tests required

- [ ] Error code enum coverage (each code instantiable).
- [ ] Severity classification test.
- [ ] Context payload preservation test.
- [ ] No raw strings test (CI grep for hardcoded Arabic in BL).

---

## 16. Clock / Current Date Provider Blueprint

### 16.1 ClockProvider concept

```
ClockProvider (Protocol):
  def today() -> date: ...
  def now_utc() -> datetime: ...     # for audit / event timestamps
  def now_local() -> datetime: ...   # for display
```

### 16.2 Owner

- ClockProvider Protocol defined in `business_logic/clock.py`.
- Implementation provided by Lifecycle / Configuration (real clock OR test fixture).
- Application Service injected with ClockProvider instance.

### 16.3 Application Service injection

- Application Service constructor accepts `clock: ClockProvider`.
- Per call: `current_date = clock.today()`.
- Passes to BL functions as parameter.

### 16.4 Test fixtures

- `FrozenClockProvider(date(2026, 4, 15))` — returns fixed date.
- Tests construct fixture، pass to Application Service.
- BL tests don't need ClockProvider (current_date passed directly as parameter).

### 16.5 BL never calls system clock

- Static check: لا `date.today()` in BL modules.
- Static check: لا `datetime.now()` in BL modules.
- Static check: لا `time.time()` in BL modules.

### 16.6 Why ClockProvider Protocol in BL

- Application Service needs to know the contract.
- BL defines what "current date" means (date object, no time component).
- Application Service implements OR uses Lifecycle-provided implementation.

### 16.7 Tests required

- [ ] Static check: لا `date.today()` / `datetime.now()` / `time.time()` in BL modules.
- [ ] FrozenClockProvider test fixture works for all BL tests.
- [ ] BL function determinism: same `current_date` parameter → same output regardless of system clock.

### 16.8 Acceptance criteria

- [ ] BL package free of system clock calls (CI grep).
- [ ] All Application Services accept ClockProvider via injection.
- [ ] Tests use FrozenClockProvider for determinism.

---

## 17. Database Boundary Blueprint

### 17.1 Forbidden imports in BL

CI grep enforced:
- ❌ `from modules import cases_db`.
- ❌ `from modules import history_db`.
- ❌ `from modules import column_meta_db`.
- ❌ `from modules import settings_db`.
- ❌ `from modules import status_db`.
- ❌ `from modules import database`.
- ❌ Any SQL strings (regex `(SELECT|INSERT|UPDATE|DELETE)\s+\w+` in BL files).

### 17.2 Application Service composes Repository + BL

```
# Application Service pattern:
def update_case_with_validation(self, request, identity_ctx):
    policy = self.policy_provider.get_domain_policy(scope=identity_ctx.scope)
    
    with self.cases_repo.transaction() as txn:
        # Read current state
        case = self.cases_repo.get(request.case_id, scope=identity_ctx.scope, transaction=txn)
        
        # BL evaluation
        validation_result = business_logic.import_validation.validate_case_row(
            ImportRowInput(
                row_data=request.fields,
                column_mapping=request.column_mapping,
                policy=policy,
                scope=identity_ctx.scope,
                current_date=self.clock.today(),
            )
        )
        
        if not validation_result.is_valid:
            return UpdateCaseResult(errors=validation_result.errors)
        
        # Repository write within same transaction
        new_version = self.cases_repo.update(
            case.id, case.version, validation_result.normalized_row,
            audit_ctx=identity_ctx, transaction=txn,
        )
        
        return UpdateCaseResult(success=True, new_version=new_version)
```

### 17.3 Computed / enriched fields flow

- Application Service `CaseQueryService.list_with_status`:
  ```
  cases = repo.find(filter, scope, transaction)
  enriched = [
      EnrichedCase(
          case=case,
          status_result=business_logic.deadlines.classify(
              CaseDeadlineInput(
                  deadline_date=case.deadline,
                  is_na=case.exp_date_is_na,
                  current_date=clock.today(),
                  policy=threshold_policy,
              )
          ),
      )
      for case in cases
  ]
  return enriched
  ```
- لا `_build_enriched_cases` in Repository (current anti-pattern eliminated).

### 17.4 Validation flow before Repository write

1. Application Service receives request.
2. Policy provider supplies typed policy.
3. BL.validate_case_row evaluates.
4. If valid: Application Service calls Repository.update.
5. If invalid: Application Service returns errors to caller.

### 17.5 OCC flow

- Per `02_database/future` §8.4:
- Application Service reads case (with version) → calls BL → calls Repository.update(... version=X).
- BL receives `version` value as part of input (for computed dedup keys), but NOT for OCC logic — OCC is Repository concern.
- Repository raises `OptimisticLockError` if version mismatch.
- Application Service handles retry / surface to UI.

### 17.6 Generation guard flow

- Per `02_database/future` §8.5:
- Application Service captures `column_meta_version` snapshot pre-validation.
- Calls BL.validate_case_row with policy snapshot.
- Calls Repository.verify_generation(scope، snapshot، transaction) before commit.
- Mismatch → ROLLBACK + raise.

### 17.7 Duplicate constraint flow

- BL.compute_dedup_key produces canonical key.
- Application Service queries Repository.find_duplicates_by_key(keys، transaction).
- Application Service surfaces "potential duplicate" as warning OR error.
- Database storage layer enforces uniqueness at write time (constraint).
- Mismatch (BL says no duplicate، Database raises constraint) = bug — fail loud.

### 17.8 Audit-with-operation flow

- Per `02_database/future` §9:
- Application Service constructs `AuditPayload` from IdentityContext + operation metadata.
- Repository.update accepts `audit_ctx` parameter.
- Repository writes audit row in same transaction.
- BL never directly handles audit.

### 17.9 What Repository must NOT compute

- ❌ Deadline classification (BL).
- ❌ Notification decision (BL).
- ❌ Domain validation beyond storage constraints (BL).
- ❌ Threshold reads (Configuration).
- ❌ Computed fields (`_build_enriched_cases` pattern eliminated).

### 17.10 What Repository CAN enforce

- ✅ Storage constraints (NOT NULL، CHECK، FK).
- ✅ Uniqueness (partial index).
- ✅ OCC version check.
- ✅ Tombstone-aware reads.

### 17.11 Tests required

- [ ] Static check: لا Repository imports in BL.
- [ ] Static check: لا SQL in BL.
- [ ] Application Service test: Read → BL → Write within transaction.
- [ ] Computed field test: `CaseQueryService` returns enriched cases via BL، not Repository.
- [ ] OCC test: Repository raises OptimisticLockError، Application Service handles.

### 17.12 Acceptance criteria

- [ ] All §17.11 tests pass.
- [ ] Static checks enforced.

---

## 18. Services & Jobs Boundary Blueprint

### 18.1 Scheduler check-cycle flow

```
Scheduler tick → NotificationCycleService.run(scope, identity_ctx):
  1. Acquire write_lock equivalent (per Database/future, transaction isolation).
  2. Capture cycle context (cycle_id, current_date).
  3. Read pending cases (Repository).
  4. For each case:
       a. classify(CaseDeadlineInput) → status_result.
       b. decide_notification(NotificationDecisionInput) → decision.
       c. If should_notify:
            - Repository.mark_notified_batch (atomic).
            - notifier.dispatch.
            - On dispatch failure:
                - classify_dead_letter → decision.
                - DeadLetterQueueService.enqueue (Services).
       d. Update added_ids in cycle_context.
  5. Return CycleResult.
```

### 18.2 Notification cycle flow

- Per §18.1.
- BL provides decisions، Services orchestrates.

### 18.3 Import pipeline flow

- Per `02_database/future` §10 + this blueprint §10:
- ImportApplicationService:
  1. Stage 1: Services / excel_importer reads file.
  2. Stage 2: per row → BL.validate_case_row.
  3. Stage 3: if all rows valid → Repository.batch_insert (atomic).
  4. Surface aggregated warnings + errors to UI.

### 18.4 Cleanup / purge flow

- Services scheduler triggers cleanup job.
- BL.compute_purge_eligibility(case، RetentionPolicy) → bool.
- Application Service calls Repository.purge_tombstones.

### 18.5 Retry / dead-letter flow

- Per §14:
- BL classifies → Services queues via DeadLetterQueueService.
- Services scheduler triggers retry per next_attempt_after.
- On retry: Application Service retries operation، BL re-classifies if fails.

### 18.6 What Services CAN do

- ✅ Schedule jobs.
- ✅ Orchestrate Application Services.
- ✅ Maintain queue state.
- ✅ Dispatch notifications via notifier.
- ✅ Coordinate with Eventing for cross-process state.
- ✅ Handle reliability primitives (circuit breaker، retry timing).

### 18.7 What Services MUST ask BL

- ❌ Decision rules: Services calls BL.decide_notification, not invents.
- ❌ Validation: Services calls BL.validate_case_row, not invents.
- ❌ Classification: Services calls BL.classify, not duplicates.
- ❌ Date parsing: Services calls BL.parse_date, not duplicates.
- ❌ Dedup: Services calls BL.compute_dedup_key, not invents.

### 18.8 What Services MUST NOT decide

- ❌ Notification eligibility (BL).
- ❌ Status semantics (BL).
- ❌ Validation rules (BL).
- ❌ Dead-letter classification (BL).

### 18.9 Tests required

- [ ] Static check: لا duplicate notification rules in Services modules.
- [ ] Static check: لا validation logic in Services beyond BL contract calls.
- [ ] Application Service test: cycle composes Services + BL + Database correctly.
- [ ] Cycle dedup test: same case_id twice in cycle → SUPPRESSED (BL enforces، Services respects).

---

## 19. UI Boundary Blueprint

### 19.1 UI receives typed result objects

- Application Service returns typed results (`UpdateCaseResult`، `EnrichedCase`، `ImportResult`).
- UI imports result types — لا BL function imports.

### 19.2 UI displays statuses / categories

- UI reads `enriched_case.status_result.status` (DeadlineStatus enum).
- UI maps to color via UI-owned mapping.
- UI maps to label via i18n catalog.

### 19.3 UI maps colors

- UI / Display owns visual mapping per status (per architecture §5 entry 18).
- BL provides status semantics (DANGER، EXPIRED).
- UI maps to color (red、 yellow، etc.).

### 19.4 UI submits input to Application Service

- Form submit → Application Service (e.g., `case_app_service.update_case(request، identity_ctx)`).
- لا BL function calls from UI handlers.

### 19.5 UI does not call BL directly

Static checks:
- ❌ `from business_logic.deadlines import classify` in UI modules.
- ❌ `from business_logic.import_validation import validate_case_row` in UI.
- ❌ `from business_logic.notifications import decide_notification` in UI.

### 19.6 UI does not duplicate validation

Static checks:
- ❌ `if len(value) > 100:` style validation in UI form code (use BL via Application Service).
- ❌ Hardcoded threshold checks in UI.

### 19.7 UI receives validation result

- Application Service returns ValidationResult (errors + warnings).
- UI translates via i18n catalog، displays per severity.

### 19.8 UI owns display / i18n

- Color mapping = UI.
- Status label translation = UI / i18n catalog.
- Error message localization = UI / i18n catalog.

### 19.9 Tests required

- [ ] Static check: لا BL imports in UI modules.
- [ ] Static check: لا `classify_deadline` / `validate_case_row` calls in UI.
- [ ] Static check: لا duplicate validation constants in UI.
- [ ] UI integration test: form validation receives errors from Application Service.

### 19.10 Acceptance criteria

- [ ] All §19.9 tests pass.
- [ ] Static checks enforced via CI grep.

---

## 20. Communication Boundary Blueprint

### 20.1 RPC endpoints call Application Services

```
@app.post('/rpc/cases.update_with_validation')
async def update_case(request, authorization):
    identity_ctx = communication.middleware.build_identity_context(request)
    payload = parse_pydantic_request_model(request.body)
    result = case_app_service.update_case(payload, identity_ctx)
    return rpc_types.encode(result)
```

### 20.2 Communication validates transport shape only

- Pydantic input model validates payload structure (e.g., field types، required keys).
- لا domain rule validation in transport layer.
- لا threshold checks in RPC handlers.

### 20.3 Domain validation remains BL via Application Service

- Application Service calls BL.validate_case_row.
- Errors returned to Communication.
- Communication encodes for RPC response.

### 20.4 No domain rule conditionals in RPC handlers

Static checks:
- ❌ `if status == 'EXPIRED': ...` in RPC handlers.
- ❌ `if days_remaining < 0: ...` in RPC handlers.
- ❌ `if value > threshold: ...` in RPC handlers.

### 20.5 No raw BL functions exposed as RPC endpoints

- لا `@app.post('/rpc/classify_deadline')` directly calling BL.
- All endpoints call Application Services.

### 20.6 Static checks

- [ ] لا `from business_logic` imports in `server/rpc_app.py`.
- [ ] لا notification decision logic in RPC handlers.
- [ ] لا validation logic in RPC handlers (transport-shape Pydantic only).

### 20.7 Acceptance criteria

- [ ] Static checks enforced.
- [ ] RPC endpoint integration test: full flow Communication → Application Service → BL → Database.

---

## 21. Testing Blueprint

| Guarantee | Test Type | What it proves | Required before coding? |
|-----------|-----------|----------------|-------------------------|
| Deadline classification deterministic | Unit + table-driven | Same inputs → same output across all combinations | ✅ Yes |
| Injected current date | Unit + property-style | Classification independent of system clock | ✅ Yes |
| CR-4 clamp | Unit + table-driven | Invalid policy → clamped behavior | ✅ Yes |
| CLI-07 inconsistency warning | Unit | `is_na=True + deadline=set` → consistency warning surfaced | ✅ Yes |
| EXPIRED unlimited | Unit + integration | EXPIRED + notify_expired=True → URGENT regardless of notified_today | ✅ Yes |
| DANGER/WARNING repeat behavior | Unit + table-driven | Decision per (notified_today × repeat_notifications) | ✅ Yes |
| No double notification per cycle | Integration | Same case_id twice → ALREADY_DECIDED_IN_CYCLE | ✅ Yes |
| No dispatch in BL | Static (CI grep) | لا `from modules import notifier` in BL | ✅ Yes |
| No persistence in BL | Static (CI grep) | لا Repository imports + لا SQL in BL | ✅ Yes |
| DD/MM parsing | Unit | Default DD/MM/YYYY priority | ✅ Yes |
| Arabic month parsing | Unit | نيسان → April | ✅ Yes |
| Excel serial parsing | Unit | 45000 → date | ✅ Yes |
| Invalid date returns result not exception | Unit | Garbage input → DateParseResult(success=False) | ✅ Yes |
| Import validation blocking error | Unit | Required field missing → blocking | ✅ Yes |
| Import validation fixable warning | Unit | is_na + deadline → fixable | ✅ Yes |
| Dedup canonical key | Unit | Lower/trim normalization preserved | ✅ Yes |
| Status validation | Unit | Length + char set + NULL byte rejection | ✅ Yes |
| No repository imports | Static (CI grep) | لا Database imports in BL | ✅ Yes |
| No config imports | Static (CI grep) | لا `setting_keys` / `app_config` / `settings_db` in BL | ✅ Yes |
| No UI imports | Static (CI grep) | لا `from PyQt6` / `from ui` in BL | ✅ Yes |
| No hidden globals | Static + Unit | لا module-level mutable state | ✅ Yes |
| No dead-letter queue in BL | Static (CI grep) | لا `_dead_letter` global، لا queue mutation | ✅ Yes |
| Constraint match (BL ↔ DB) | Integration | BL canonical key matches DB unique index | ✅ Yes |
| Application Service composes correctly | Integration | Read → BL → Write within transaction | ✅ Yes |
| ClockProvider injection | Unit | FrozenClock test fixture works | ✅ Yes |

### 21.1 Test categories

- **Unit**: pure function tests، per-rule tests.
- **Table-driven**: decision table coverage (notification، classification).
- **Property-style** (optional): randomized inputs verify invariants (e.g., `classify` always returns valid enum).
- **Contract**: Application Service contract tests، Protocol satisfaction.
- **Static / CI grep**: forbidden imports، duplicated logic patterns.
- **Integration through Application Service**: full flow Repository + BL + Configuration policies.

### 21.2 Test infrastructure prerequisites

- FrozenClockProvider fixture.
- Stub Repositories (in-memory) for Application Service tests.
- Pydantic-compatible policy fixtures (BL accepts via Protocol duck-typing).
- pytest fixture: `domain_policy(thresholds, notifications, dates)` factory.

### 21.3 Test ownership

- BL team owns BL pure function tests + decision table coverage.
- Application Services team (Services & Jobs) owns Application Service composition tests.
- Database team owns Repository contract tests (separate per `02_database/future`).

---

## 22. Build Sequencing for Later Coding

### 22.1 Order

1. **Domain enums and result models** (`business_logic/results.py` + `errors.py` + status/category/reason enums).
2. **Policy Protocol contracts** (`business_logic/policies.py`).
3. **ClockProvider boundary** (`business_logic/clock.py`).
4. **Deadline classification** (`business_logic/deadlines.py`).
5. **Date parsing and DatePolicy** (`business_logic/dates.py`).
6. **Notification decision** (`business_logic/notifications.py`).
7. **Deduplication rules** (`business_logic/deduplication.py`).
8. **Status validation** (`business_logic/status_rules.py`).
9. **Import validation** (`business_logic/import_validation.py` — depends on dates، deduplication، status_rules).
10. **Dead-letter decision** (`business_logic/dead_letter_rules.py`).
11. **Application Service boundary adapters** (under Services & Jobs، compose BL + Repository).
12. **Static checks** (CI grep rules، import linter config).
13. **Table-driven tests** (BL pure function coverage).
14. **Integration tests** (Application Services with Database + Configuration).

### 22.2 Why this order

| Step | Depends on | Must be proven before next |
|------|-----------|----------------------------|
| 1 | None | Result models + enums typed and immutable. |
| 2 | 1 | Policy Protocols satisfy Configuration's Pydantic models structurally. |
| 3 | 1 | ClockProvider Protocol stable. |
| 4 | 1, 2, 3 | Classification deterministic + clamp + CLI-07. |
| 5 | 1, 2 | Date parsing pure + policy-driven. |
| 6 | 1, 2, 4 | Notification decision deterministic + cycle dedup. |
| 7 | 1, 2 | Canonical key matches Database constraint. |
| 8 | 1, 2 | Status validation rules pinned. |
| 9 | 1, 2, 5, 7, 8 | Import validation single-source covering all current rules. |
| 10 | 1, 2 | Dead-letter classification typed + no queue state. |
| 11 | All BL + Repository contracts + Configuration policies | Application Service composition tested. |
| 12 | 1-11 | Static checks enforce all forbidden patterns. |
| 13 | 1-11 | Table-driven tests cover all decision combinations. |
| 14 | 11, 12 | Integration tests pass end-to-end. |

### 22.3 What must NOT happen out of order

- ❌ Pure BL functions before result models defined.
- ❌ Application Service composition before BL + Repository contracts ready.
- ❌ Integration tests before unit tests pass.
- ❌ Coding before static checks enforced (regression risk).
- ❌ Dead-letter queue orchestration before Services & Jobs queue lifecycle contract is reviewed.
- ❌ Import validation before date parsing + deduplication + status rules.

---

## 23. Forbidden Implementation Patterns

| Forbidden | Detection |
|-----------|-----------|
| `from modules import cases_db` in BL | CI grep |
| `from modules import settings_db` in BL | CI grep |
| `from modules import database` in BL | CI grep |
| `from utils import setting_keys` in BL | CI grep |
| `from utils import app_config` in BL | CI grep |
| `from utils import secret_store` in BL | CI grep |
| `from utils import local_settings` in BL | CI grep |
| `date.today()` inside BL rules | CI grep |
| `datetime.now()` inside BL rules | CI grep |
| `time.time()` inside BL rules | CI grep |
| Mutable module globals for rule state | Static analysis (AST scan) |
| `_cached_thresholds` in BL | CI grep |
| `_dead_letter` in BL | CI grep |
| SQL strings in BL | CI grep regex `(SELECT|INSERT|UPDATE|DELETE)\s+\w+` |
| `from modules import notifier` in BL | CI grep |
| `from modules import scheduler` in BL | CI grep |
| `event_bus.publish` in BL | CI grep |
| `from PyQt6` in BL | CI grep |
| `from ui` in BL | CI grep |
| Raw dict public results | Type check via mypy strict |
| Raw string error outputs | Type check (errors must be DomainValidationError) |
| Comments / markers instead of tests | Code review checklist |
| Services duplicating decision logic | CI grep for known notification rule patterns in Services |
| UI duplicating validation | CI grep for known field validation patterns in UI |
| Communication exposing raw BL functions | CI grep for `business_logic.*` in `server/rpc_app.py` |
| Application Service writing SQL | CI grep for raw SQL in Application Service modules |
| Application Service deciding domain rules | Code review (no `if status == 'EXPIRED'` in Application Service) |

---

## 24. Decisions Made in This Blueprint

| Decision | Choice | Why | Risk | Acceptance test |
|----------|--------|-----|------|-----------------|
| **Representation stack** | Frozen dataclasses + Enums for BL-internal types، Pydantic-produced policies accepted via Protocol duck-typing | Lightweight + framework-light + no validation overhead + smooth Configuration integration | Two type systems at boundary — mitigated by duck-typing | mypy strict + dataclass + enum tests pass |
| **Module layout** | 11 conceptual modules under `business_logic/` package (deadlines, notifications, dates, import_validation, status_rules, deduplication، dead_letter_rules، policies، results، errors، clock) | Prevents fat module recreation. Single concern per module. | New module split discipline | Module size + circular import test |
| **Application Service boundary** | Thin orchestration under Services & Jobs (per Manifest §3.1). Composes Repository + BL + Configuration. Conceptual examples: CaseApplicationService، ImportApplicationService، NotificationCycleService، CaseQueryService | لا new layer. Manifest already lists Services & Jobs. Architecture Rules dependency direction matches. | Services & Jobs implementation-detail review still needed for exact composition، naming، service boundaries، and integration sequencing | Static check + composition test |
| **Deadline classification contract** | `classify(input: CaseDeadlineInput) → DeadlineStatusResult` pure function | Preserves current pure pattern + injected date + injected policy + CR-4 clamp + CLI-07 inconsistency | Stricter input typing | All §7.12 tests pass |
| **Date parsing contract** | `parse_date(value، policy) → DateParseResult` pure + DatePolicy injected | DD/MM default + Arabic month + Excel serial preserved + configurable | Locale expansion via DatePolicy | All §8.15 tests pass |
| **Notification decision contract** | `decide_notification(input) → NotificationDecision` pure + cycle context immutable snapshot | EXPIRED unlimited + DANGER/WARNING dedup + cycle dedup preserved | Strict input/output types | All §9.14 tests pass |
| **Import validation contract** | `validate_case_row(input) → ImportValidationResult` single-source | Eliminates 4-source duplication (cases_db + record_form + import_validator + import_writer) | Refactor scope wide | Single-source CI grep + §10.14 tests |
| **Deduplication contract** | `compute_dedup_key(input) → DedupKey` pure + Database enforces uniqueness | Constraint match by construction | Schema migration if rules change | Constraint match integration test |
| **Status validation contract** | `validate_status_value(input) → ValidationResult` + `map_status_for_import(input) → StatusMappingResult` | Single-source validation + mapping rules | Status policy specification | §12.11 tests pass |
| **Policy injection** | Application Service injects via `SettingsAwarePolicyProvider`. BL accepts via Protocol duck-typing. | لا config imports in BL. لا BL caches. Generation handled at Application Service level. | Two-step injection (Configuration → Provider → Application Service → BL) | لا config imports in BL (CI grep) |
| **Dead-letter domain disposition ownership** | BL owns domain disposition rule ONLY (`classify_dead_letter`). Services & Jobs owns queue lifecycle. Database owns persistence. Logging owns observability. | Eliminates current `_dead_letter` global + raw SQL in BL | Coordination across 3+ layers | لا queue state in BL (CI grep) |
| **Error / result model** | Frozen dataclasses with typed enums + i18n message keys + context payloads | Single error pattern across BL. UI translates via catalog. | i18n catalog ownership clarity (UI per Manifest §4.7) | لا hardcoded user-facing strings in BL |
| **Clock / current date approach** | ClockProvider Protocol in BL، Application Service injects، BL functions accept `current_date` parameter | لا hidden system clock in BL | Application Service must inject everywhere | لا `date.today()` in BL (CI grep) |
| **Static enforcement approach** | CI grep rules + import linter + mypy strict | Pre-merge enforcement of all forbidden patterns | CI investment | All §23 forbidden patterns enforced |
| **Testing approach** | Unit + table-driven + contract + static + integration + property-style optional | Coverage of architecture §13 + decision table coverage | Test infrastructure cost | All §21 tests pass |

---

## 25. Remaining Open Questions

| Question | Why not decidable now | What evidence resolves it | Blocks coding? | Owner |
|----------|----------------------|---------------------------|----------------|-------|
| **Application Service implementation-detail review** | Location is resolved by §6.1: Application Services live under Services & Jobs; they are not Business Logic and not a new independent layer. Remaining review is exact composition، naming، service boundaries، and integration sequencing inside Services & Jobs. | Services & Jobs/future implementation-detail review. | No for pure BL coding. Application Service composition coding waits only for Services & Jobs implementation-detail review, not for a location decision. | Services & Jobs team. |
| **Date parsing module location** | Per §8.1: in BL package. But could live in Shared Foundation (per Manifest §3.2) with BL-owned policy. | Shared Foundation horizontal owner design. | No (default = BL package، can refactor later). | Shared Foundation primitive design. |
| **Color / category mapping** | Per architecture §5 entry 18: UI/Display owns. Edge case: printed reports may need shared mapping. | UI/future review. | No (default = UI/Display owns). | UI team. |
| **Dead-letter next_attempt timing** | BL provides hint (exponential backoff). Services may override. Whether BL "owns" timing or "suggests" only. | Services & Jobs/future review. | No (default = BL hints، Services overrides). | Services & Jobs team. |
| **Status transitions** | Initial scope = no transitions. If future workflow added، BL needs transition rules. | Product / workflow requirement. | No (default = open transitions). | Product. |
| **Pydantic vs frozen dataclass for BL types** | Decision in §4 = frozen dataclass. May reconsider if Pydantic v2 brings benefits to BL. | Implementation phase trial. | No (architecture-level OK، dataclass chosen). | Implementation team. |
| **Decision table representation** | match/case (Python 3.10+) vs dict-driven vs rule engine. | Implementation phase. | No (architecture-level OK). | Implementation team. |
| **Per-scope rule variation** | Some rules may differ per workspace. Scope-aware policies vs scope-aware rules. | Product / per-scope feature requirements. | No (default = scope-agnostic، scope-aware via Configuration policies). | Product + Configuration team. |
| **ClockProvider implementation** | Singleton vs per-injection. Cross-thread safety. | Implementation phase. | No (architecture-level OK). | Implementation team. |
| **Validation framework reuse** | BL validation may share rules with Configuration validation (e.g., range checks). Code reuse vs separation. | Implementation experience. | No (default = separate per-layer). | Implementation team. |

### 25.1 Lazy open questions explicitly rejected

- ❌ "Should BL import repositories?" — decided No (§3.1، §17).
- ❌ "Should BL read settings?" — decided No (§3.3، §13).
- ❌ "Should UI duplicate validation?" — decided No (§19).
- ❌ "Should colors be Business-owned?" — decided No (architecture §5 entry 18).
- ❌ "Should we add a grace window for EXPIRED?" — decided No (audit-pinned، architecture §7.7).
- ❌ "Should `_dead_letter` queue live in BL?" — decided No (§14).
- ❌ "Should BL cache thresholds?" — decided No (§13.4).

---

## 26. Review Notes Before Coding

> **هذه ملاحظات مُراجَعَة قَصيرَة مَكتوبَة قَبل الانتِقال للطبقة التالية. يَجِب أن يَقرأها أَيّ coding worker قَبل بَدء التَنفيذ. لا يَجوز تَجاوُزها أَو تَخفيفها.**

### Note 1 — Application Service boundary note

- Application Service location is **resolved** by §6.1: thin orchestration under Services & Jobs, not Business Logic and not a new independent layer.
- Before coding the Application Service composition layer, Services & Jobs must still review exact composition، naming، service boundaries، and integration sequencing.
- لا يَجوز للـ UI، Communication، Services calling BL inconsistently — كلاهما يَجِب يَمُرّ عبر Application Service.
- في حال السُرعَة: يُمكِن البَدء بـ pure BL modules (steps 1-10 من §22)، ثم Application Service composition (step 11) بَعد Services & Jobs/future implementation-detail review.

### Note 2 — Dead-letter ownership note (RCG-005 / F-023 boundary)

- BL **يَملِك فقط** the **domain disposition rule** (`classify_dead_letter` returns typed `DeadLetterDisposition`). This is **NOT** a Cross-Cutting Reliability primitive — per §14.0.
- BL **لا يَملِك** queue، persistence، hydration، retry scheduling، delivery confirmation، capacity management، queue locks، أَو raw SQL.
- BL **لا يَملِك** any Cross-Cutting Reliability primitive (`RetryPolicy`, `RetryExecutor`, `TimeoutPolicy`, `CircuitBreaker`, `BreakerRegistry`, operational `FailureClassifier` / `FailureCategory`). Those live in Cross-Cutting Primitives only — per Cross-Cutting Architecture §11–§17.
- لا يَجوز recreation لـ `_dead_letter` global داخل BL تحت أَيّ ظَرف.
- أَيّ pressure to add queue state in BL = signal أن Services & Jobs / DeadLetterQueueService contract is missing — يَجِب stop coding + escalate.
- أَيّ pressure to add Cross-Cutting Reliability primitives داخل BL = signal أن the Application Service consumer pattern is missing — يَجِب stop coding + escalate.

### Note 3 — EXPIRED behavior note

- EXPIRED unlimited behavior **audit-pinned** (audit 2026-04-19 + architecture §7.7 + §8.13).
- لا يَجوز add grace window أَو daily dedup للـ EXPIRED أثناء التَنفيذ.
- أَيّ change requires future architecture amendment with explicit user approval — لا يَتم في coding phase.
- 3 explicit user actions to silence EXPIRED (preserved): turn off `notify_expired`، disable monitoring، delete case.

### Note 4 — No direct config / database note

- BL **يَجِب أن يَبقى pure**.
- أَيّ pressure to import settings (`setting_keys`، `app_config`، `settings_db`، `secret_store`، `local_settings`) أَو repositories (`cases_db`، `history_db`، إلخ) داخل BL = signal أن:
  - الـ `SettingsAwarePolicyProvider` / Application Service contract غير-مُعَرَّف بشكل صَحيح، OR
  - الـ Application Service composition pattern مَفقود.
- في كلا الحالتَين: **stop coding + escalate** للـ Architecture / Configuration / Services teams.
- لا يَجوز "temporary import" أَو "just for now" — هذه patterns تَبقى للأَبد.

### Note 5 — Pure determinism note

- BL functions **يَجِب أن تَكون pure deterministic**.
- لا يَجوز:
  - `date.today()` / `datetime.now()` / `time.time()` داخل BL.
  - module-level mutable state (caches، dedup sets، global counters).
  - hidden side effects (logging may be acceptable لو it's information only، not control flow).
- ClockProvider Protocol injected for current date.
- Tests use FrozenClockProvider for determinism.

### Note 6 — Decision validity note

- 6 قَرارات مَحفوظَة nominally من architecture (لا يَجوز تَخفيفها):
  1. Pure functions for deterministic rules.
  2. Typed immutable result objects + Policy objects.
  3. ClockProvider injection (NOT `date.today()`).
  4. لا Repository / Configuration / UI / Services imports in BL.
  5. Single source of truth for validation (BL.validate_case_row).
  6. Dead-letter persistence ≠ BL.
- لو coding worker يَكتَشِف عائق سُلوكي يَجعَل تَنفيذ القَرار صَعباً، **يُوَقِّف التَنفيذ + يَطلُب re-review** على architecture / blueprint level. **لا يَخفِف القَرار صامِتاً**.

---

## 27. Closure

### 27.1 Status

`01_business_logic_implementation_blueprint.md` = جاهز للمُراجَعَة.

الملف:
- ✅ يَتَّخِذ implementation decisions strong مع justification.
- ✅ يَلتَزِم بـ architecture مُعتَمَدَة + Manifest + Architecture Rules + Database/future + Configuration/future.
- ✅ يَفصِل بين guarantee و implementation لكل decision.
- ✅ كل decision له risk + acceptance test.
- ✅ open questions كُلّها مع reason + resolution path + ownership.
- ✅ Application Service boundary clarified (Services & Jobs، per Manifest §3.1).
- ✅ Dead-letter ownership precise (BL owns classification only).

### 27.2 Decisions ready for coding after approval

**Pure BL coding can proceed immediately after approval**:

- §5 module layout (11 conceptual modules).
- §7 deadline classification (`classify`).
- §8 date parsing (`parse_date`، DatePolicy).
- §9 notification decision (`decide_notification`).
- §10 import validation (`validate_case_row` — single source).
- §11 deduplication (`compute_dedup_key`).
- §12 status rules (`validate_status_value`، `map_status_for_import`).
- §13 policy consumption (Protocol-based).
- §14 dead-letter classification (`classify_dead_letter` — classification only).
- §15 error / result models (typed immutable).
- §16 ClockProvider Protocol.
- §22 build sequencing (steps 1-10 = pure BL).

**Static enforcement rules** (§23) ready for coding worker.

### 27.3 What waits for Services & Jobs implementation-detail review

- **Application Service composition** (§6 + §22 step 11): location is resolved as Services & Jobs; coding waits only for exact composition، naming، service boundaries، and integration sequencing review.
- **Integration tests with Database + Configuration** (§22 step 14): waits for Application Service composition step.
- **Cross-process state synchronization**: depends on Eventing primitive design (per Configuration/future §16).

These do NOT block initial pure BL coding (steps 1-10).

### 27.4 Other layers to consult before implementation

- **Services & Jobs/future** (Application Service composition، cycle orchestration، dispatch، dead-letter queue، PolicyProvider).
- **UI/future** (display of decisions، form validation flow، color mapping، i18n catalog).
- **Configuration & Identity/future** (Policy production، generation contract — already approved).
- **Database/future** (Repository contract، constraint match — already approved).
- **Eventing primitive design** (cross-process state، not blocking BL initial coding).

### 27.5 Code can start

**Pure BL modules (§22 steps 1-10) can be coded immediately after approval.** 

**Application Service boundary (§22 step 11) requires Services & Jobs/future implementation-detail review first.** Coding worker may proceed with pure BL; composition layer waits for exact composition، naming، service boundaries، and integration sequencing.

### 27.6 Confirmation

- ✅ no application code modified.
- ✅ no `current/` reports modified.
- ✅ no `02_database/future` files modified.
- ✅ no `06_configuration_and_identity/future` files modified.
- ✅ no governance files modified.
- ✅ exactly one file created: `layers/03_business_logic/future/01_business_logic_implementation_blueprint.md`.
- ✅ no tests written.
- ✅ no service classes implemented.
- ✅ no Python code written.

---

## Batch 6 Business Logic Dates / Notification Resolution Notes

These notes document the reconciliation of audit findings F-018, F-019, F-023, F-024, F-025 (per `00_cross_reference_audit.md` §3 + Batch 6 instruction). Each note is the canonical decision history; if downstream coding has questions about dates / notification dedup / domain disposition vs operational reliability, the answer is here.

### F-018 Resolution

**Problem**: Hardcoded English-only deadline-text prefix patterns (`"Due:"`, `"NEW DEADLINE:"`, `"Renewal Date:"` per `current/06_date_parsing.md:75 §3.7`) were preserved into future documentation as a "weakness to remove" (BL Architecture §2.15 entry 8) but no `DatePolicy` field was added to model them. The future would have re-implemented the same hardcoded English-only regex unless this drift was closed before coding. The `current/11_known_issues_active.md:21–25` tripwire said "if support reports wrong-prefix frequency, add configurable prefix list" — Batch 6 closes that future-work item now.

**Root cause**: `DatePolicy` (BL Architecture §6.3 + Blueprint §13.1) had fields for format priority, Excel handling, locale months, and two-digit year cutoff — but not for input prefixes. The tripwire-style "remove this weakness" wording in §2.15 was insufficient to drive a concrete contract change.

**Options considered**:
1. **Add `DatePolicy.input_prefixes: tuple[str, ...]`** with default preserving current behaviour. **Chosen.** Matches the existing DatePolicy shape; Configuration data change to add a language; testable as a black-box parser concern.
2. Move prefix tolerance into UI / i18n catalog. **Rejected** — prefixes are an *input parsing* concern (what the user wrote in Excel), not a *display* concern (what the UI shows). UI / i18n owns display labels; BL owns input parsing.
3. Remove prefix tolerance entirely + require users to clean their data. **Rejected** — the current parser tolerated these prefixes for years; removing tolerance is a regression in import success rate.

**Chosen decision**: Add `DatePolicy.input_prefixes: tuple[str, ...]` (case-insensitive matching, trailing colon part of the prefix string, whitespace consumption after match, no fabrication of dates from unknown prefixes). Default value preserves current behaviour: `("Due:", "NEW DEADLINE:", "Renewal Date:")`. Arabic equivalents added by Configuration data change, NOT parser code change.

**Why this decision**: makes the contract explicit + testable + locale-extensible. Prefix tolerance is now a Configuration concern rather than buried in parser regex. Adding `"الموعد:"` is a one-line settings change instead of a parser code change. Closes the tripwire from `current/11 §2.3` proactively.

**Files / sections changed**:
- `00_business_logic_future_architecture.md` §2.3 — added "Hardcoded prefixes" line referencing future replacement via DatePolicy.
- `00_business_logic_future_architecture.md` §2.15 — entry 8 expanded with explicit Resolution direction (moved from "remove" to "configurable via DatePolicy.input_prefixes").
- `00_business_logic_future_architecture.md` §6.3 — `DatePolicy` shape extended with `input_prefixes` field (case-insensitivity, trailing colon, locale extension rules, prefix-stripping discipline).
- `01_business_logic_implementation_blueprint.md` §8.3 + §13.1 — `DatePolicy` Protocol extended with `input_prefixes` field.
- `01_business_logic_implementation_blueprint.md` §8.4 group 11 + §8.4a — full prefix-handling rule documented (matching, default value, locale extension, no-fabrication discipline, UI label boundary).
- `01_business_logic_implementation_blueprint.md` §8.15 — group 11 acceptance tests added (case-insensitive match, unknown prefix → no fabrication, custom prefix policy).

**Cross-layer impact**:
- **Configuration & Identity**: must produce `DatePolicy` with the new `input_prefixes` field. SettingsDefinitionRegistry adds a corresponding setting key. Existing `DatePolicy` consumers continue to work (Protocol-typed access).
- **Services & Jobs**: import pipeline + record-form actions consume the same `DatePolicy` via Application Service — no change.
- **UI**: i18n catalog continues to own display labels; no dependency on `DatePolicy.input_prefixes`. No UI change.
- **Database / Communication / Logging / Lifecycle**: no impact.

**Verification**: grep for `input_prefixes` confirms presence in BL Architecture §6.3 and BL Blueprint §8.3 + §8.4 + §8.4a + §13.1; grep for `Due:` and `NEW DEADLINE:` confirms they only appear as default values, examples, or test inputs (NOT as hardcoded parser constants).

**Residual risk**: Configuration future amendment may be needed to register the new setting key + default value. Tracked as follow-up dependency for Configuration future batch — out-of-scope for Batch 6.

---

### F-019 Resolution

**Problem**: BL Blueprint §8.5 / §8.8 said the Excel serial epoch base was `1900-01-01`, while `current/06_date_parsing.md:13, 35, 61` and `current/_drafts/08_date_utils.md:109` both established the canonical base as `1899-12-30` (Microsoft Excel + Lotus-compat). The Blueprint's own acceptance test `45000 → 2023-03-15` (line 774 in the original) is correct ONLY under the `1899-12-30` base — under `1900-01-01` the result drifts by 2 days. Implementing under the literal Blueprint would silently corrupt every Excel-imported deadline by 2 days.

**Root cause**: Author confusion between the conceptual "1900-date system" name and the actual epoch reference date. Excel's "1900-date system" uses `1899-12-30` as the day-zero anchor (because Excel treats `1900-02-29` as a valid date for Lotus-1-2-3 byte-equivalence — adding 1 to the day count produces `1899-12-31` as the "first day"). The name "1900" is shorthand for the date system, not for the epoch.

**Options considered**:
1. **Use `1899-12-30` as the canonical base** + preserve Excel 1900-date-system + Lotus-compat behaviour. **Chosen.** Matches current canonical, current draft, and the test on line 774.
2. Use `1900-01-01` and accept a 2-day drift as a deliberate change. **Rejected** — would silently corrupt every Excel-imported deadline; no user-facing benefit; cannot be reconciled with existing data.
3. Use `1900-01-01` for "modern" Excel dates and `1899-12-30` for legacy. **Rejected** — Microsoft Excel itself uses one base; bifurcating the rule creates new bugs without solving any.

**Chosen decision**: Canonical Excel serial epoch base = **`1899-12-30`**. The example `45000 → 2023-03-15` is preserved as the load-bearing acceptance test. Conversion uses date-arithmetic only (`epoch_base + timedelta(days=int(value))`); no local-timezone `datetime` math; no POSIX epoch involvement. Boundary serials documented (serial 1 → 1899-12-31; serial 60 → 1900-02-29 ghost; serial 61 → 1900-03-01). Active future text using `1900-01-01` as the base is forbidden.

**Why this decision**: only base that produces results matching Excel's own display; only base that satisfies the existing acceptance test on line 774; matches every current-evidence source; no data corruption.

**Files / sections changed**:
- `00_business_logic_future_architecture.md` §2.3 — added explicit "Canonical Excel serial epoch base = `1899-12-30`" line referencing current evidence + test on line 774.
- `00_business_logic_future_architecture.md` §9.4 — clarified canonical base + forbidden `1900-01-01` active-text rule.
- `01_business_logic_implementation_blueprint.md` §8.8 — full rewrite: canonical base + conversion shape + boundary serials + fractional handling + negative-serial behaviour + non-date-column non-conversion + F-039 heuristic + forbidden patterns.
- `01_business_logic_implementation_blueprint.md` §8.15 — strengthened tests (serial 45000 → 2023-03-15 explicitly named as F-019 regression guard; boundary tests for serials 1, 60, 61; fractional truncation; negative serial; non-date-column non-conversion; F-039 confirmation flow).

**Cross-layer impact**:
- **Services & Jobs / Import Application Service**: must construct `DatePolicy` with `excel_handling.epoch_base = date(1899, 12, 30)` — Configuration default already matches. No code change in Services beyond using the canonical default.
- **Configuration & Identity**: SettingsDefinitionRegistry's `DatePolicy` default must encode `epoch_base = date(1899, 12, 30)`. Default already matches current production; no migration needed.
- **Database / UI / Communication / Logging / Lifecycle**: no impact.

**Verification**: grep for `1899-12-30` shows it active in BL Architecture §2.3 + §9.4 + Blueprint §8.8 + §8.15. grep for `1900-01-01` shows it now appears only inside Resolution Notes / forbidden-pattern callouts (no active conversion text uses it). grep for `45000.*2023-03-15` confirms the acceptance-test alignment.

**Residual risk**: none. The fix is purely textual — no code yet exists.

---

### F-023 Resolution

**Problem**: Cross-Cutting Architecture §19 declared "BL is the simplest case: zero Eventing, zero Reliability" while BL Architecture §5 entry 25 + BL Blueprint §14 assigned a `RETRY` / `GIVE_UP` / `LOG_ONLY` classification rule to BL via `classify_dead_letter` returning `DeadLetterDecision`. The two future documents disagreed on whether BL has Reliability concerns — a coding worker reading both files could not tell whether to implement BL `classify_dead_letter` (BL says yes) or strip it out (Cross-Cutting says zero Reliability).

**Root cause**: terminology overlap. "Retry / circuit-breaker decisions" is a phrase that could mean (a) the *operational* state machine that decides when to actually attempt the next call (CLOSED / OPEN / HALF_OPEN, backoff timers, breaker registry — which IS Cross-Cutting Reliability) OR (b) the *domain* rule that decides whether a *kind* of failure outcome is worth re-queueing for a later cycle (which is a pure-function domain rule, NOT a Reliability primitive). The two future documents used the same phrase for two different responsibilities.

**Options considered**:
1. **Move all retry classification into Cross-Cutting** + delete BL §14. **Rejected** — would force domain-shaped failure reasons (`CASE_NOT_FOUND`, `TOMBSTONE_RACE`, `USER_CANCELLED`) into Cross-Cutting `FailureCategory` (16 operational categories). Pollutes the operational classifier with domain semantics; loses the "domain says permanent" vs "operational says transient" distinction. Cross-Cutting Blueprint already references `BL.classify_dead_letter` (lines 1172, 2029) — would need broader edits.
2. **Keep BL §14 + give it a name that does not collide with Cross-Cutting** + clarify both layers explicitly state the boundary. **Chosen.** Renames "decision" → "disposition", "RETRY" → "RETRY_REQUESTED" so the type system + naming make the boundary visible. Both layers add explicit boundary text.
3. Hybrid — BL provides a "hint" Cross-Cutting consumes and converts to RetryPolicy. **Rejected** — adds an inter-layer indirection without clarifying ownership; coding worker still has to learn two layers' contracts to implement either.

**Chosen decision**: Cross-Cutting owns operational Reliability primitives (RetryPolicy, RetryExecutor, TimeoutPolicy, CircuitBreaker, BreakerRegistry, NestedRetryGuard, operational FailureClassifier / FailureCategory). BL owns a pure-function **domain disposition rule** named `classify_dead_letter` returning `DeadLetterDisposition` with action `DeadLetterDispositionAction.RETRY_REQUESTED / GIVE_UP / LOG_ONLY`. The two retry loops are stacked, not duplicated: Cross-Cutting handles operational retries within one dispatch attempt; BL decides whether the *kind* of failure is worth re-queueing across cycles. Names are distinct: BL `FailureReason` (domain enum) vs Cross-Cutting `FailureCategory` (operational enum); BL `DeadLetterDisposition` (domain output) vs no Cross-Cutting equivalent. CI-grep static checks enforce that BL imports zero Cross-Cutting Reliability primitive types.

**Why this decision**: preserves both layers' purity (BL stays pure-function-only; Cross-Cutting stays primitive-only); makes the boundary visible at the type level (no shared name collision); aligns with how Services & Jobs already consumes both (operational retry first via Cross-Cutting; on exhaustion, domain disposition via BL); minimises edit surface — no need to reopen RCG-001.

**Files / sections changed**:
- `00_business_logic_future_architecture.md` §3.1 entry 13 — renamed "should retry" wording to "domain disposition rules" with explicit "NOT a Cross-Cutting Reliability primitive" note.
- `00_business_logic_future_architecture.md` §4.4 — clarified Cross-Cutting Reliability primitives ownership boundary.
- `00_business_logic_future_architecture.md` §5 entry 10 — renamed "Dead-letter classification" to "Dead-letter domain disposition" with full boundary cell + `DeadLetterDisposition` output type + CI-grep static check.
- `00_business_logic_future_architecture.md` §5 entry 25 — full rewrite distinguishing Cross-Cutting Reliability primitives (operational state machines) from BL domain disposition rule (pure function); explicit list of forbidden BL imports; how Services consumes both layers without overlap.
- `00_business_logic_future_architecture.md` §6.2 — renamed `DeadLetterDecision` to `DeadLetterDisposition` + canonical action values.
- `00_business_logic_future_architecture.md` §14.6 + §14.7 — clarified domain disposition rule + Cross-Cutting Reliability primitives boundary; explained stacked-not-duplicated retry-loop pattern.
- `01_business_logic_implementation_blueprint.md` §2 architecture-input table — entry "Dead-letter domain disposition only" with explicit boundary reference.
- `01_business_logic_implementation_blueprint.md` §3.10 — renamed return type to `DeadLetterDisposition`.
- `01_business_logic_implementation_blueprint.md` §5 module layout — `dead_letter_rules.py` API renamed; forbidden imports list extended with all Cross-Cutting Reliability primitives.
- `01_business_logic_implementation_blueprint.md` §14 — section title renamed to "Dead-Letter Domain Disposition Blueprint"; new §14.0 with full Cross-Cutting / BL boundary table + naming discipline + Services consumer pattern.
- `01_business_logic_implementation_blueprint.md` §14.1 — output renamed to `DeadLetterDisposition`.
- `01_business_logic_implementation_blueprint.md` §14.4 + §14.5 — output struct renamed `DeadLetterDecision` → `DeadLetterDisposition`; action enum renamed `DeadLetterAction` → `DeadLetterDispositionAction`; values renamed `RETRY` → `RETRY_REQUESTED`.
- `01_business_logic_implementation_blueprint.md` §14.6 — classification table action values updated to `RETRY_REQUESTED`.
- `01_business_logic_implementation_blueprint.md` §14.9 — Services consumer description updated to use new names.
- `01_business_logic_implementation_blueprint.md` §14.13 — added 4 new static checks enforcing the Cross-Cutting / BL boundary.
- `01_business_logic_implementation_blueprint.md` §14.14 — added 2 cross-layer acceptance tests proving the stacked-retry-loop pattern.
- `01_business_logic_implementation_blueprint.md` Note 2 — dead-letter ownership note expanded with explicit Cross-Cutting Reliability primitive non-ownership rule + escalation contract.
- `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md` §19 BL row — narrow extension noting BL MAY own pure-function domain disposition rules + naming discipline (no `FailureClassifier` / `RetryPolicy` collision); does NOT reopen RCG-001.
- `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md` §19.1 — narrow note distinguishing Reliability primitives (Cross-Cutting only) from domain disposition rules (BL).
- `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md` §19.2 — narrow extension explaining what BL MAY own under this boundary + naming discipline + forbidden patterns; preserves the "BL stays out of Reliability primitives" rule verbatim.

**Cross-layer impact**:
- **Services & Jobs**: NotificationCycleService / DeadLetterQueueService consumer-pattern documented in BL Blueprint §14.0 + cross-layer acceptance tests in §14.14. Services future does not need amendment for Batch 6 — the consumer pattern is described by BL and Cross-Cutting; Services can proceed.
- **Cross-Cutting Primitives**: narrow extension to §19 only (does NOT reopen RCG-001). Reliability primitives (RetryPolicy, RetryExecutor, TimeoutPolicy, CircuitBreaker, BreakerRegistry, NestedRetryGuard, operational FailureClassifier / FailureCategory) remain Cross-Cutting-owned with no name collision risk against BL.
- **Cross-Cutting Blueprint** (`00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md`): existing references to `BL.classify_dead_letter` (lines 1172, 2029) align with the new boundary. NOT modified in Batch 6 — the existing wording is consistent with the F-023 resolution.
- **Database / UI / Communication / Logging / Lifecycle**: no impact.

**Verification**: grep for `DeadLetterDisposition` shows it active in BL Architecture §6.2 + §14.6 + Blueprint §14.4 + §5 module layout + §3.10. grep for `DeadLetterDecision` confirms it remains only in Resolution Notes + Cross-Cutting Blueprint legacy reference (acceptable). grep for `RETRY_REQUESTED` shows it active in §14.5 + §14.6 + tests. grep for `RetryPolicy|RetryExecutor|CircuitBreaker` against `business_logic/future/` shows no active claim of BL ownership; all references are either Resolution Notes or boundary-prohibition callouts.

**Residual risk**:
1. Cross-Cutting Blueprint legacy reference at `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md` lines 1172 + 2029 still uses `BL.classify_dead_letter retry classification` wording (referencing the old name `DeadLetterDecision` indirectly). This is consistent with the resolved boundary (Cross-Cutting acknowledges BL has classify_dead_letter; the type rename is internal to BL). A future consistency pass may align Cross-Cutting Blueprint to the renamed types — out-of-scope for Batch 6 since it does not change the boundary, only the type names.
2. None of these residuals affect the F-023 closure.

---

### F-024 Resolution

**Problem**: BL Blueprint §8.4 listed only 6 accepted date formats (DD/MM/YYYY, DD-MM-YYYY, YYYY-MM-DD, DD MMM YYYY, DD MMMM YYYY, Excel serial) while `current/06_date_parsing.md:23–41 §3.1` enumerated 12+ format families including ordinals, prefixed input, ISO datetime, Pandas Timestamp passthrough, Python date/datetime passthrough, Persian / Arabic-Indic digits, and mixed whitespace. A coding worker following only the Blueprint would produce a regression — currently-supported user-imported date cells would fail to parse under future.

**Root cause**: §8.4 was authored as a high-level group summary but read as an exhaustive list. The accompanying §8.7 (Arabic months) + §8.8 (Excel serial) + §8.9 (two-digit year cutoff) implied the rest, but the document never made the full preserved scope explicit. The Acid Test §6.7 in `current/15_business_logic_current_preservation_summary.md:354–358` only required "Arabic + English months preserved" — insufficient regression cover for ordinals / prefixes / Persian digits.

**Options considered**:
1. **Expand §8.4 to enumerate all current-supported format groups + add per-group acceptance tests in §8.15.** **Chosen.** Closes the documentation gap without inventing new formats.
2. List every exact accepted string + permutation. **Rejected** — listing every separator × month-name × ordinal × digit-set permutation produces an unreadable list and tightly couples documentation to implementation; group-level documentation is the right granularity.
3. Defer to a Services-side import test suite. **Rejected** — date parsing is a BL contract; Services consumes it. The contract belongs in BL Blueprint.

**Chosen decision**: §8.4 rewritten as a 13-group table covering ISO numeric, European numeric, two-digit year, English named months, Arabic named months, ordinals, Excel serial, ISO datetime, Pandas Timestamp / NaT passthrough, Python date / datetime passthrough, prefixed input, Persian / Arabic-Indic digits, and mixed whitespace. Each group is a parser-strategy obligation. §8.15 expanded with per-group acceptance tests + invariant tests (DD/MM default Acid Test, no-exceptions invariant, no display logic in BL, locale-flip-via-policy-only). DD/MM default preserved per `current/06_date_parsing.md:45 §3.2`; US-style MM/DD remains unsupported except via `policy.format_priority` override; two-digit year cutoff preserved at default 2069. Display formatting + Excel export formatting + Database storage format remain owned outside BL.

**Why this decision**: (a) closes the regression — all 12+ current-supported families are now explicit; (b) testable — every group has at least one acceptance test; (c) extensible — adding a locale to `policy.locale_months` extends Group 5 without changing the parser code; (d) preserves clear ownership boundaries — display, export, storage stay in their owning layers.

**Files / sections changed**:
- `00_business_logic_future_architecture.md` §2.3 — added "12+ formats supported (full preserved scope enumerated in Blueprint §8.4 per RCG-005 / F-024 resolution)".
- `01_business_logic_implementation_blueprint.md` §8.4 — full rewrite as 13-group canonical table + boundary clarifications (display / export / storage outside BL) + forbidden-outcomes list (no scope shrinkage, no speculative formats, no silent DD/MM flip, no exceptions for unrecognised input).
- `01_business_logic_implementation_blueprint.md` §8.4a — new section detailing prefix handling per F-018 (the prefix group is Group 11 in §8.4; the rule lives in §8.4a).
- `01_business_logic_implementation_blueprint.md` §8.15 — expanded acceptance tests covering all 13 groups + invariant tests.

**Cross-layer impact**:
- **Services & Jobs / Import Application Service**: import wizard tests must include all 13 groups. Existing wizard already accepts these formats in current — no behavioural change, only test surface expansion.
- **UI / Record Form**: form-level date-input validation continues to call BL `parse_date` — same API. No UI change.
- **Configuration & Identity**: `DatePolicy` defaults preserved (`format_priority`, `locale_months`, `two_digit_year_cutoff`). No new defaults needed beyond the F-018 `input_prefixes` field.
- **Database / Communication / Logging / Lifecycle**: no impact.

**Verification**: grep for `DD/MM` confirms DD/MM default preserved (§8.4 group 2 + §8.6 + acid test + tests). grep for `45000` confirms Excel serial test alignment with §8.8 base. grep for `Arabic` + `Persian` + `NBSP` confirms group 5 + group 12 + group 13 explicit coverage. grep for `passthrough` confirms groups 9 + 10. grep for `DateParseResult` confirms invalid-input fail-safe path (§8.10–§8.11) — no exceptions thrown for normal parse failure.

**Residual risk**: none for documentation. Implementation must follow §8.4 + §8.15 to avoid regression — a CI test suite per §8.15 is the regression guard. Test-suite implementation is downstream coding work, not Batch 6.

---

### F-025 Resolution

**Problem**: BL Blueprint §9.7 said "No daily dedup for EXPIRED" while §9.11 cycle dedup applied to all cases including EXPIRED. An implementer reading §9.7 alone could write the EXPIRED short-circuit BEFORE §9.11 cycle dedup, producing duplicate EXPIRED notifications within one cycle (violating H-2 invariant). An implementer reading §9.11 alone could apply daily `notified_today` dedup to EXPIRED, producing the silent-suppression bug that audit 2026-04-19 explicitly forbade ("nag every day until I act").

**Root cause**: ambiguous use of the word "dedup". The blueprint conflated three distinct dedup concepts under the single term:
1. **Daily-notification dedup** (`notified_today=True` from Repository — one calendar day per case).
2. **Same-cycle idempotency** (`added_ids` set — one run of one cycle).
3. **Other dedups** (UI duplicate-row, dispatch retry, event idempotency_key — owned outside BL).
None of the three were named separately, so "no daily dedup for EXPIRED" read as "no dedup of any kind for EXPIRED", which contradicted the explicit `added_ids` rule in §9.11.

**Options considered**:
1. **Name the three dedup concepts separately + give explicit decision-tree evaluation order**. **Chosen.** Removes ambiguity by lexical separation; preserves audit 2026-04-19 unlimited-nag invariant + H-2 same-cycle invariant simultaneously.
2. Drop §9.11 cycle dedup for EXPIRED to make "no dedup at all for EXPIRED" literally true. **Rejected** — would re-introduce the H-2 bug (case_id surfaces in main loop AND dead-letter retry within one cycle → double dispatch).
3. Drop the "no daily dedup for EXPIRED" rule. **Rejected** — would re-introduce silent suppression of EXPIRED via `notified_today=True`; violates audit 2026-04-19 unlimited-nag contract.

**Chosen decision**: §9.7 expanded with an explicit 3-row dedup table naming each concept + a decision-table contract showing exact behaviour under combinations of `notify_expired`, `notified_today`, and `added_ids`. §9.11 retitled "Cycle dedup input — same-cycle idempotency" with explicit cross-reference to §9.7 explaining the two are independent concepts. Canonical evaluation order documented (5 steps): SAFE/NA → policy.notify_expired==False short-circuit → §9.11 cycle dedup → EXPIRED-with-NOTIFY_EXPIRED notify → DANGER/WARNING daily-dedup branch. BL Architecture §2.6 expanded with the same 3-concept dedup model.

**Why this decision**: makes the contract testable at the boundary level (each row of the dedup table is a regression guard); preserves both invariants (audit 2026-04-19 + H-2); makes the implementation evaluation-order error-resistant (the decision tree has a single canonical order, and the regression guards verify it).

**Files / sections changed**:
- `00_business_logic_future_architecture.md` §2.6 — expanded EXPIRED behaviour section with the 3-concept dedup model + H-2 invariant cross-reference.
- `01_business_logic_implementation_blueprint.md` §9.7 — full rewrite with 3-row dedup table, decision-table contract, forbidden-outcomes list (suppressing EXPIRED via notified_today, conflating daily/cycle dedup, losing notify_expired==False short-circuit).
- `01_business_logic_implementation_blueprint.md` §9.11 — retitled with explicit "same-cycle idempotency" framing + cross-reference to §9.7 + canonical 5-step evaluation order.
- `01_business_logic_implementation_blueprint.md` §9.14 — strengthened tests: EXPIRED + notify_expired=True + notified_today=True (still URGENT); EXPIRED + notify_expired=True + case_id ∈ added_ids (SUPPRESSED ALREADY_DECIDED_IN_CYCLE); evaluation-order regression guards.

**Cross-layer impact**:
- **Services & Jobs / NotificationCycleService**: must construct `cycle_context.added_ids` per the 5-step evaluation order described in §9.11. Existing implementation already does this — no behavioural change.
- **Database / Repository**: must continue to surface `notified_today` accurately and to reset it daily (per `current/13_strengths.md:143` midnight reset). No change.
- **UI**: no impact (consumes BL decisions; does not own dedup logic).
- **Communication / Logging / Lifecycle / Configuration / Cross-Cutting**: no impact.

**Verification**: grep for `notified_today` confirms presence with explicit "applies to DANGER/WARNING" + "EXPIRED bypass" semantics. grep for `added_ids` confirms presence as same-cycle idempotency (independent concept). grep for `EXPIRED_NAG` + `EXPIRED_SUPPRESSED_BY_POLICY` + `ALREADY_DECIDED_IN_CYCLE` confirms reason codes exist for each branch. grep for `dedup all cases` confirms zero active matches in BL future.

**Residual risk**: none. The fix is purely textual; §9.7 + §9.11 + §9.14 + §2.6 form a coherent rule. Implementation correctness is enforced by §9.14 regression-guard tests.

---

> **`03_business_logic/future/01_business_logic_implementation_blueprint.md`** = bridge between architecture and coding. القَرارات strong، الـ justifications مَربوطَة بـ evidence، الـ guarantees مَحفوظَة، الـ anti-patterns مُحَدَّدَة، الـ Application Service boundary clarified، الـ dead-letter ownership precise.
>
> **يَنتَظِر اعتِماد المُستَخدِم قَبل بَدء أَيّ implementation step.**
