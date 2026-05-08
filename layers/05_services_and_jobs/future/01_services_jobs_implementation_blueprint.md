# 01 — Services & Jobs Implementation Blueprint

> **هذا الملف ليس code، ليس tests، ليس scheduler setup، ليس event bus implementation، ليس circuit breaker implementation.**
> هو **الخُطّة النِهائية قَبل بَدء الـ coding**: يُتَرجِم architecture المُعتَمَدَة إلى قَرارات implementation مَلموسَة يَتبَعها الـ coder بدون اختِراع orchestration architecture أثناء الـ coding.

---

## 1. Purpose

`00_services_jobs_future_architecture.md` اعتُمِدَ مع 30 قَراراً معمارياً نِهائياً + scoped purge correction + cross-cutting primitives boundary.

`00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md` اعتُمِدَ مع contracts كامِلَة لِـ Eventing + Reliability primitives.

هذا الملف يَحسِم **implementation decisions** لكي:
1. يَعرِف الـ coder بالضَبط أَيّ modules / packages تَنشأ.
2. يَعرِف بالضَبط أَيّ Application Services تَوجَد + ما تَملِك + ما تُفَوِّض.
3. يَعرِف بالضَبط كَيف تُسْتَهلَك Repository / BL / Configuration / Eventing / Reliability primitives.
4. يَعرِف بالضَبط كَيف تُفتَح transactions و تُنشَر events post-commit.
5. يَعرِف بالضَبط كَيف تُعَلَّن jobs و كَيف تُسْتَهلَك policies.
6. يَعرِف بالضَبط كَيف تُعزَل dispatch من UI و كَيف تَعمَل dead-letter lifecycle.
7. يَعرِف بالضَبط أَيّ tests + static checks مَطلوبَة قَبل اعتِماد كل خُطوَة.

**ما لا يَفعَله هذا الملف**:
- ❌ لا يَكتُب Python code.
- ❌ لا يَكتُب tests.
- ❌ لا يُنشِئ classes فعلياً.
- ❌ لا يُنفِّذ scheduler / event bus / retry executor / circuit breaker.
- ❌ لا يُعَدِّل أَيّ ملف architecture مُعتَمَد.
- ❌ لا يُعَدِّل أَيّ ملف في current/ أَو future/ موجود.
- ❌ لا يُعَدِّل governance files.
- ❌ لا يُصَمِّم Lifecycle / Communication / UI / Logging / Database internals.

**هذا هو blueprint النِهائي قَبل الـ coding**.

---

## 2. Approved Architecture Inputs

### 2.1 من Services & Jobs Architecture (`00_services_jobs_future_architecture.md`)

- **Application Services under Services & Jobs** (Manifest §3.1 Vertical Owners + BL future §6).
- **Thin use-case orchestration** — composition (Repository + BL pure functions + typed Configuration policies + IdentityContext + audit + event publication). NOT rules / NOT storage / NOT UI / NOT transport / NOT lifecycle boot.
- **10 conceptual Application Services** enumerated في Architecture §6: CaseApplicationService, CaseQueryService, ImportApplicationService, NotificationCycleService, SettingsAwarePolicyProvider, MaintenanceService, DeadLetterService, FileService, UploadStagingService, ExportApplicationService.
- **SchedulerPort + JobRegistry + JobDescriptor** declarative model. APScheduler stays only as adapter implementation behind port (§7).
- **NotificationDispatcher port** (Services-owned) + **NotificationDisplayAdapter** (UI-owned) — zero PyQt6 imports في Services core (§9).
- **DeadLetterService** — Services owns lifecycle / queue. Database owns persistence. BL owns classification. Logging owns observability (§10).
- **ImportApplicationService** publishes IMPORT_COMPLETED post-commit (resolves KNOWN LIMITATION) (§11).
- **Scoped purge coordination + reconciliation**: DB-row purge atomic at Database transaction level ONLY; FileService deletes folders OUTSIDE the DB transaction under per-purge-run coordination boundary (NOT a global write_lock); mandatory reconciliation handles DB/filesystem mismatch (§14.5 — corrected per user feedback).
- **R5-4 heartbeat split** (Manifest §4.3): Services publishes `heartbeat.triggered` event; Communication subscribes; ZERO `from server import rpc_app` في Services (§20).
- **WorkerPool / CancelToken / ProgressCallback** abstraction (§22).
- **Module size discipline**: ≤ 500 lines per Service module warning، ≤ 800 lines failure.
- **Event-after-commit** mandatory (§21.5).
- **SYSTEM IdentityContext** for internal jobs (§7.5).
- **Role-restricted jobs** (CLIENT_FORBIDDEN / SERVER_ONLY / etc.) declared per JobDescriptor (§7.4).

### 2.2 من Cross-Cutting Primitives Architecture (`00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md`)

- **Eventing primitive** (Shared Foundation / Horizontal — Manifest §3.2 + §4.11). Owns: typed event registry, EventPublisher / EventSubscriber API, local dispatch, post-commit hook, cross-process boundary, subscriber lifetime, main-thread marshalling port, idempotency semantics, versioning.
- **Reliability primitive** (Shared Foundation / Horizontal — Manifest §3.2 + §4.2). Owns: RetryPolicy registry, RetryExecutor, TimeoutPolicy, BackoffStrategy, FailureClassifier, CircuitBreaker, CircuitBreakerRegistry.
- **Event Registry** (26 typed events) + **Retry Policy Registry** (11 named policies) + **TimeoutPolicy Registry** (12 named timeouts) + **FailureCategory enum** (16 categories) declared.
- **`publish_after_commit(event, commit_hook)`** API mandatory for state-changing events.
- **Auth bypass preserved**: AuthenticationError → AUTHENTICATION_FAILED → bypass_breaker=True (Batch 10).
- **Backing implementation continuity**: current `event_bus.py` + `circuit_breaker.py` MAY remain as backing implementations via adapter pattern؛ consumers go through new contracts.

### 2.3 من Database future

- Repository contracts owned by Database. Services consumes via injected interfaces.
- `atomic_import_transaction(scope, expected_generation)` context manager.
- `purge_transaction()` context manager (atomic for DB rows ONLY).
- `create_pre_import_backup(scope) → str` contract (Database owns F-38 two-layer fallback).
- `create_backup(stamp, retention)` contract (Database owns R3-5 + F-015 + F-003 + Issue 012 mechanics).
- Audit write contract via transaction context.
- `commit_hook()` exposed by transaction context for post-commit event publication.
- DeadLetterRepository for persistence.

### 2.4 من Configuration & Identity future

- Typed policies via `SettingsAwarePolicyProvider` wrapping `ConfigStore`.
- `IdentityContext` frozen dataclass passed explicitly.
- ZERO `from utils import app_config / settings_db / setting_keys / local_settings / secret_store` in Services.
- SYSTEM IdentityContext singleton constructed by Configuration; Services jobs receive at invocation.
- Policy generation awareness for stale-detection.
- Configuration owns `scope / current_user / current_ip` ContextVars (Manifest §4.12 split).

### 2.5 من Business Logic future

- BL pure functions consumed by Application Services:
  - `business_logic.deadlines.classify(input) → DeadlineStatusResult`
  - `business_logic.notifications.decide_notification(input) → NotificationDecision`
  - `business_logic.dates.parse_date(value, policy) → ParseResult`
  - `business_logic.import_validation.validate_case_row(row, mapping, policy) → ValidationResult`
  - `business_logic.deduplication.compute_dedup_key(input) → DedupKey`
  - `business_logic.status_rules.classify_status(...)`
  - `business_logic.dead_letter_rules.classify_dead_letter(input: DeadLetterDecisionInput) → DeadLetterDisposition` (canonical output type per BL Blueprint §14.4 — renamed from `DeadLetterDecision` per Batch 6 / RCG-005 / F-023)
- BL has zero state, zero I/O, zero side effects (BL future §3).
- ClockProvider Protocol defined in BL package (BL future §16).

### 2.6 Boundary clarifications confirmed

- **DB purge ≠ ACID across DB + filesystem** — Phase A (DB-row atomic transaction) + Phase B (FileService coordinated deletion) + Phase C (mandatory reconciliation). NO global write_lock.
- **F-011 staging heartbeat = KNOWN LIMITATION + tripwire** — preserved as documented constraint NOT escalated to invariant.
- **Caller-publishes IMPORT_COMPLETED = REMOVED** — ImportApplicationService publishes via `publish_after_commit`.
- **scheduler ↔ rpc_app heartbeat = REMOVED** — Manifest §4.3 split implemented via event publication.

---

## 3. Implementation Principles

### 3.1 Code-level forbidden imports / calls (CI-enforced)

| Forbidden | Why | Replacement |
|-----------|-----|-------------|
| `import sqlite3` in Services modules | Database mechanics owned by Database | Use Repository contract |
| `from modules import database` (engine) | Engine direct access bypass | Use Repository contract |
| `database.get_connection()` | Raw connection access | Transaction context manager |
| `conn.execute("...")` | Raw SQL | Repository methods |
| `BEGIN IMMEDIATE` / `COMMIT` / `ROLLBACK` strings | Transaction primitives owned by Database | `with database.X_transaction() as txn:` |
| `from utils import app_config` | Configuration owns | `policy_provider.get_X(scope)` |
| `from utils import settings_db` | Configuration owns | `policy_provider.get_X(scope)` |
| `from utils import setting_keys` | Configuration owns key namespace | Configuration contract |
| `from utils import local_settings` | Configuration owns | Configuration contract via UI adapter |
| `from utils import secret_store` | Configuration / Security owns | Identity contract |
| `from PyQt6` in Services core | UI framework dependency | UI adapter port |
| `from modules import notifier` direct | UI display | NotificationDispatcher port |
| `from modules import tray` | UI surface | event publication |
| `from server import rpc_app` | Communication transport | event publication + Communication subscribes |
| `from utils import event_bus` direct | Eventing primitive boundary | `EventPublisher` / `EventSubscriber` injected |
| `event_bus.publish('case_added', ...)` raw | Typed registry required | `publisher.publish(CASES_ADDED_EVENT)` |
| `from utils.circuit_breaker import CircuitBreaker` direct | Reliability primitive boundary | `breaker_registry.get('breaker.name')` |
| `CircuitBreaker(...)` constructor at module level | Hidden global breaker | Constructor injection from registry |
| `for attempt in range(N): try: ...; except: time.sleep(...)` | Ad-hoc retry | `executor.execute(callable, policy)` |
| `time.sleep(N)` between op + retry | Hardcoded backoff | `BackoffStrategy` in RetryPolicy |
| `date.today()` / `time.time()` for business decisions | Test isolation broken | `clock.today()` (ClockProvider) |
| `from modules.cases_db import _ALLOWED_CASE_FIELDS` private | Leaky abstraction | Repository contract |
| `_dead_letter` global / module-level set/list/dict for queue state | BL/Services boundary violation | DeadLetterService instance |
| Module-level mutable state for business concerns | Test isolation broken | Constructor injection |

### 3.2 Behavioral invariants (must hold at runtime)

- **No SQL in Services**: enforced by static check + runtime: Repository contract surface only.
- **No PyQt in Services core**: enforced by static check; UI adapters are exception (only NotificationDisplayAdapter implementation).
- **No `from server.*`**: enforced by static check.
- **No raw config/secret reads**: enforced by static check.
- **No event_bus direct calls**: enforced by static check; EventPublisher / EventSubscriber injection only.
- **No ad-hoc retry loops**: enforced by static check (grep `for attempt in range`).
- **No hidden circuit breaker globals**: enforced by static check.
- **No BL rule duplication**: enforced by code review + diff against BL function names.
- **No deadline classification in Services**: enforced by static check (grep classify-deadline patterns).
- **No notification decision logic in Services**: enforced by static check.
- **No import row validation logic in Services**: enforced by static check.
- **No dead-letter classification in Services**: enforced by static check (BL classifies).
- **No dead-letter persistence in BL**: enforced by static check (zero `INSERT INTO notification_dead_letter` in BL).
- **All state-changing events use `publish_after_commit`**: enforced by static check on descriptor `after_commit_required=True` calls.
- **All internal jobs use SYSTEM IdentityContext**: enforced by JobDescriptor declaration check.
- **Every long-running flow supports cancellation**: enforced by `supports_cancellation` field check; explicit opt-out documented.
- **Every job has overlap policy**: enforced by JobDescriptor required field.
- **Every Service module ≤ 500 lines warning, ≤ 800 lines failure**: enforced by CI lint.

### 3.3 Coding-time discipline

- **One Application Service = one use-case-cluster** (e.g., CaseApplicationService = case CRUD only, not export).
- **One method per use case** (e.g., `create_case`, `update_case` — NOT one `manage_case` method with mode parameter).
- **All dependencies constructor-injected** — zero module-level imports for business state.
- **All inputs / outputs are frozen dataclasses** — zero `dict[str, Any]` returns.
- **All exceptions are typed** (extending Service-specific base) — zero generic `Exception` raises.
- **All Sentry-worthy failures forwarded via Logging contract** — Services does NOT call Sentry directly.

### 3.4 Cross-reference discipline

- Every Service module documents which Architecture section it implements (e.g., comment header `Implements Architecture §6.3`).
- Every Repository contract usage references Database future section.
- Every BL function call references BL future section.
- Every event publish references Cross-Cutting Primitives event registry §6.1.
- Every retry / breaker / timeout consumption references registry policy by name.

---

## 4. Future Package / Module Layout Blueprint

### 4.1 Conceptual layout

```
services/
  __init__.py
  application/                 # Application Services (use-case orchestrators)
    case_service.py            # CaseApplicationService — create/update/restore/soft_delete
    case_query_service.py      # CaseQueryService — list/search/filter + BL enrichment
    import_service.py          # ImportApplicationService — analyze + commit import
    notification_cycle_service.py  # NotificationCycleService — run_cycle / reset_daily
    maintenance_service.py     # MaintenanceService — backup/cleanup/purge/optimize/disk
    export_service.py          # ExportApplicationService — Excel + iCal export
  jobs/                        # Scheduling + job lifecycle
    job_registry.py            # JobRegistry + JobDescriptor declarative entries
    scheduler_port.py          # SchedulerPort Protocol
    scheduler_adapter_apscheduler.py  # APScheduler adapter (only allowed apscheduler import)
    scheduler_adapter_in_memory.py    # In-memory test adapter
    job_runner.py              # Invocation glue: registry → executor → callable
  notifications/               # Notification dispatch orchestration
    dispatcher_port.py         # NotificationDispatcher Protocol
    request_models.py          # NotificationRequest / NotificationDispatchResult frozen DTOs
    cycle_context.py           # CycleContext immutable snapshot helper
  dead_letter/                 # Dead-letter queue lifecycle
    service.py                 # DeadLetterService class
    models.py                  # DeadLetterEntry frozen DTO
  files/                       # File operations orchestration
    file_service.py            # FileService class
    upload_staging_service.py  # UploadStagingService class
    staging_models.py          # ShareProbeResult / StagedPath / classified exception types
  export/                      # Export pipeline
    formatters/
      excel_formatter.py       # ExcelFormatter (consumes File Safety + ClockProvider)
      ical_formatter.py        # ICalFormatter
    export_models.py           # ExportInput / ExportResult DTOs
  import_pipeline/             # Import pipeline support
    parser_service.py          # ImportParser (Excel reader, zero project imports preserved)
    mapping_service.py         # Column mapping resolution (uses ColumnMetaRepository)
    progress.py                # ProgressCallback Protocol + helpers
    parsed_models.py           # ParsedFile / ParsedRow / ParsingWarning DTOs
  workers/                     # Background execution
    worker_pool.py             # WorkerPool Protocol + ThreadPoolExecutor adapter
    cancellation.py            # CancelToken Protocol + concrete implementation
    progress_models.py         # ProgressCallback Protocol + thread-safe wrappers
  policies/                    # Policy provisioning
    policy_provider.py         # SettingsAwarePolicyProvider wrapping ConfigStore
    policy_models.py           # ThresholdPolicy / NotificationPolicy / ImportPolicy / RetentionPolicy / ValidationPolicy frozen DTOs
  identity/                    # Identity context handling
    context_models.py          # IdentityContext frozen DTO + SYSTEM context constant
  results/                     # Common result / error models
    service_results.py         # SaveResult / ImportResult / CycleResult / etc. frozen DTOs
    service_errors.py          # ServiceError base + typed subclasses
  contracts/                   # Boundary Protocols Services depends on
    repositories.py            # CasesRepository / DeadLetterRepository / etc. Protocols
    database_transactions.py   # AtomicImportTransaction / PurgeTransaction Protocols
    eventing.py                # EventPublisher / EventSubscriber Protocols (re-exported from Eventing primitive)
    reliability.py             # RetryExecutor / CircuitBreakerRegistry / FailureClassifier Protocols
    audit.py                   # AuditWriter Protocol
    backup.py                  # BackupService Protocol (Database-side contract)
    clock.py                   # ClockProvider Protocol (re-exported from BL)
    file_safety.py             # File Safety Protocol (re-exported from Shared Foundation)
    notification_display.py    # NotificationDisplayAdapter Protocol (UI implements)
```

### 4.2 Per-package responsibility

#### `services/application/`
- **Responsibility**: thin use-case orchestrators. Compose Repository + BL + PolicyProvider + AuditWriter + EventPublisher. ONE Application Service per cluster.
- **Allowed imports**: `services.contracts.*`, `services.policies.*`, `services.identity.*`, `services.results.*`, `business_logic.*` (pure functions only), Reliability + Eventing contracts via `services.contracts.*`.
- **Forbidden imports**: `modules.*` direct (use Repository contracts), `utils.event_bus`, `utils.circuit_breaker`, `utils.app_config`, `utils.settings_db`, `utils.setting_keys`, `utils.local_settings`, `utils.secret_store`, `server.*`, `PyQt6.*`, `apscheduler.*`.
- **Key contracts produced**: `SaveResult`, `ImportResult`, `CycleResult`, `ExportResult`, `BackupResult`, `PurgeResult`.
- **Tests required**: per-use-case integration test (Repository read → BL evaluate → Repository write → event published); per-use-case Repository-mock test; per-use-case BL-mock test.

#### `services/jobs/`
- **Responsibility**: scheduling abstraction + job declarative registry + adapter implementations.
- **Allowed imports**: `services.contracts.*`, `services.application.*` (for callable references), `services.identity.*`. APScheduler ONLY in `scheduler_adapter_apscheduler.py`.
- **Forbidden imports**: anything else from `services.application.*` body (jobs invoke services via callable_ref string-import lookup, not direct import to keep adapter testable).
- **Key contracts**: `SchedulerPort` Protocol, `JobDescriptor` frozen DTO, `JobRegistry` class.
- **Tests required**: registry round-trip, role restriction enforcement, overlap policy enforcement, adapter swap (APScheduler ↔ in-memory).

#### `services/notifications/`
- **Responsibility**: NotificationDispatcher port definition + request/result DTOs + cycle context helper.
- **Allowed imports**: `services.contracts.*`, frozen dataclass.
- **Forbidden imports**: PyQt6 (UI adapter implements port).
- **Key contracts**: `NotificationDispatcher` Protocol, `NotificationRequest`, `NotificationDispatchResult` frozen DTOs.
- **Tests required**: dispatcher contract test (mock adapter), cycle context immutability test.

#### `services/dead_letter/`
- **Responsibility**: DeadLetterService class owning queue lifecycle. Consumes BL classification + Database persistence.
- **Allowed imports**: `services.contracts.repositories.DeadLetterRepository`, `services.contracts.eventing`, `services.contracts.clock`, `business_logic.dead_letter_rules`.
- **Forbidden imports**: raw SQL, `modules.database`, BL queue mutation logic.
- **Key contracts**: `DeadLetterService` class API (enqueue / pop_eligible / confirm_delivered / clear_all / hydrate / count / inspect).
- **Tests required**: hydrate idempotency, capacity overflow partial-fill, confirm-delivered removal, restart hydration, midnight reset clear.

#### `services/files/`
- **Responsibility**: FileService (per-case folder ops) + UploadStagingService (file staging orchestration).
- **Allowed imports**: `services.contracts.file_safety`, `services.contracts.reliability` (for SMB retry policies), `services.contracts.clock`.
- **Forbidden imports**: raw `os.path` operations bypassing File Safety, `modules.database`.
- **Key contracts**: `FileService` class, `UploadStagingService` class.
- **Tests required**: SMB retry coverage, atomic copy, path containment, orphan cleanup with age guard, F-009 grace+flag.

#### `services/export/`
- **Responsibility**: Export formatters (Excel + iCal) consuming repository data via Application Service.
- **Allowed imports**: `services.contracts.file_safety`, `services.contracts.clock`, parsing/formatting libraries (openpyxl for Excel, stdlib for iCal).
- **Forbidden imports**: direct `cases_db` / `column_meta_db` (consumed by ExportApplicationService).
- **Key contracts**: formatter classes with `write(path, data) → WriteResult` API.
- **Tests required**: round-trip with importer, formula-injection escape, RFC 5545 fold, stable iCal UID, atomic write.

#### `services/import_pipeline/`
- **Responsibility**: Excel parser + column mapping helper + progress utilities. Consumed by ImportApplicationService.
- **Allowed imports**: parser libraries (openpyxl/pandas) ONLY in `parser_service.py`; `services.contracts.repositories.ColumnMetaRepository` in `mapping_service.py`.
- **Forbidden imports**: BL imports in parser (parser preserves "ZERO project imports" role model from current excel_importer); raw SQL anywhere.
- **Key contracts**: `ImportParser` class, `MappingService` class, `ProgressCallback` Protocol.
- **Tests required**: xlsx-bomb defense, formula scrubbing, file handle release, mapping atomic snapshot, generation capture.

#### `services/workers/`
- **Responsibility**: WorkerPool abstraction + CancelToken + ProgressCallback Protocols.
- **Allowed imports**: `concurrent.futures`, threading primitives.
- **Forbidden imports**: PyQt6 (UI adapter handles UI-thread marshalling separately via Eventing).
- **Key contracts**: `WorkerPool` Protocol, `CancelToken` Protocol, `ProgressCallback` Protocol.
- **Tests required**: bounded drain on shutdown, cooperative cancellation, no force-terminate, transaction rollback on cancellation.

#### `services/policies/`
- **Responsibility**: SettingsAwarePolicyProvider wrapping ConfigStore for Services convenience.
- **Allowed imports**: `services.contracts.*` (Configuration ConfigStore via contract — NOT `from utils import app_config`), frozen dataclass.
- **Forbidden imports**: direct `utils.app_config / settings_db / setting_keys / local_settings / secret_store`.
- **Key contracts**: `SettingsAwarePolicyProvider` class with `get_X(scope) → PolicyDTO` methods.
- **Tests required**: generation freshness, policy frozen-ness, scope plumbing.

#### `services/identity/`
- **Responsibility**: IdentityContext frozen DTO + SYSTEM context singleton constant.
- **Allowed imports**: frozen dataclass.
- **Forbidden imports**: anything else.
- **Key contracts**: `IdentityContext`, `SYSTEM_CONTEXT`.
- **Tests required**: immutability, SYSTEM context fields verified.

#### `services/results/`
- **Responsibility**: typed result + error class definitions.
- **Allowed imports**: frozen dataclass.
- **Forbidden imports**: anything else.
- **Key contracts**: result DTOs (SaveResult / ImportResult / etc.) + error class hierarchy.
- **Tests required**: round-trip pickle (for cross-thread safety), error inheritance.

#### `services/contracts/`
- **Responsibility**: Protocol definitions for all boundaries Services depends on. Re-exports from primitives where applicable.
- **Allowed imports**: `typing.Protocol`, frozen dataclass, BL re-exports (ClockProvider).
- **Forbidden imports**: concrete implementation details.
- **Key contracts**: ALL Protocol definitions for Repository / Eventing / Reliability / Audit / Backup / Clock / FileSafety / NotificationDisplay / DatabaseTransactions.
- **Tests required**: Protocol structural conformance for any concrete adapter.

### 4.3 Module size enforcement

- Per-file warning: > 500 lines.
- Per-file failure: > 800 lines.
- Adjusted per-package average: ≤ 400 lines preferred for Application Services (each method ≤ 80 lines).

### 4.4 Cross-package import graph (allowed)

```
application/  → contracts/ + policies/ + identity/ + results/ + business_logic/
jobs/         → contracts/ + application/ (for callable_ref) + identity/
notifications/ → contracts/ + identity/
dead_letter/  → contracts/ + business_logic/dead_letter_rules + identity/ + results/
files/        → contracts/ + identity/
export/       → contracts/ + identity/
import_pipeline/ → contracts/ + parser libs (parser_service ONLY)
workers/      → stdlib only
policies/     → contracts/ + policies/policy_models
identity/     → frozen dataclass
results/      → frozen dataclass
contracts/    → Protocol + BL re-exports + Cross-Cutting Primitives re-exports
```

**Forbidden**: `application/` importing `jobs/` (jobs invoke application, not vice-versa). `application/` importing `notifications/dispatcher_port` directly except for type hints (use Protocol from contracts).

---

## 5. Application Services Blueprint

### 5.1 General Application Service contract

#### Construction pattern

Every Application Service follows the same constructor pattern:

```
class XApplicationService:
    def __init__(
        self,
        # Repository contracts (Database)
        x_repository: XRepository,
        ... (other repositories needed),

        # Cross-cutting primitives
        policy_provider: SettingsAwarePolicyProvider,
        clock: ClockProvider,
        event_publisher: EventPublisher,
        retry_executor: RetryExecutor,
        breaker_registry: CircuitBreakerRegistry,
        failure_classifier: FailureClassifier,

        # Other Services (composition)
        file_service: FileService | None = None,  # if file ops needed
        dispatcher: NotificationDispatcher | None = None,  # if dispatch needed
        dead_letter_service: DeadLetterService | None = None,  # if dead-letter integration

        # Audit + transactions
        audit_writer: AuditWriter,
    ): ...
```

**Construction enforced at boot** by Lifecycle composition root. Services do NOT construct each other; Lifecycle wires the graph.

#### Method signature pattern

Every public method:
- Accepts a typed input DTO + `IdentityContext`.
- Optionally accepts `cancel: CancelToken` and `progress: ProgressCallback` for long-running ops.
- Returns a typed result DTO.
- Raises typed exceptions extending `ServiceError`.

```
def use_case_method(
    self,
    input: UseCaseInput,
    context: IdentityContext,
    cancel: CancelToken | None = None,
    progress: ProgressCallback | None = None,
) → UseCaseResult: ...
```

#### Transaction pattern (canonical — Batch 8 / Batch 2 / Batch 7 alignment)

Application Service requests transaction via Database contract; AuditContext derived from explicit IdentityContext per Configuration §8a.4 + Database §6.5 / §12.1.8:

```
# Derive AuditContext from explicit IdentityContext (the ONLY canonical constructor):
audit_ctx = AuditContext.from_identity(context, operation='x.do_thing')
# audit_ctx fields: actor, actor_kind, ip, scope, correlation_id, request_id (per Configuration §6.4.2)

with self.x_repository.transaction() as txn:
    result = txn.do_thing(...)
    txn.write_audit(audit_ctx=audit_ctx, ...)   # Database receives explicit audit_ctx; missing → MissingAuditContextError
    self.event_publisher.publish_after_commit(
        event=X_DID_THING_EVENT_INSTANCE(...),
        commit_hook=txn.commit_hook(),
    )
# Transaction commits at context manager exit; event fires only on success (post-commit).
```

**Forbidden constructor paths** (per Database §12.1.8 + RCG-003 / F-013):
- ❌ `AuditContext.from_communication_context(...)` — REMOVED (no ContextVar derivation).
- ❌ `AuditContext.from_context_var(...)` — REMOVED.
- ❌ Constructing `AuditContext(actor=current_user.get(), ip=current_ip.get(), ...)` — Services must NOT read ContextVars as authority.
- ❌ `txn.write_audit(actor=context.user, ...)` field access using `user` — canonical field is `context.actor` per Configuration §6.4.1; canonical contract passes `audit_ctx=audit_ctx` explicitly.

#### Policy snapshot pattern

Application Service captures policy ONCE at start of use case:

```
policy = self.policy_provider.get_x_policy(context.scope or SYSTEM_SCOPE)
# Use `policy` throughout this method body.
# A subsequent call gets a fresh snapshot if generation changed.
```

#### IdentityContext pattern

- IdentityContext is a frozen DTO passed as method parameter.
- For internal jobs: `SYSTEM_CONTEXT` constant from `services.identity`.
- For UI/RPC entry: caller (UI form / Communication endpoint) constructs the context with real user/ip/scope.

#### Event publication pattern

| Event type | Pattern |
|------------|---------|
| State-changing (e.g., `cases.added`) | `publish_after_commit(event, commit_hook=txn.commit_hook())` inside transaction context |
| Diagnostic (e.g., `job.started`) | `publish(event)` immediate |
| Failure (e.g., `import.failed`) | `publish(event)` immediate (no commit happened) |

#### Error handling pattern

```
try:
    result = self.x_repository.do_thing(...)
except VersionConflictError:
    raise  # propagate typed; caller decides retry
except DatabaseUnavailableError as e:
    self.event_publisher.publish(DB_HEALTH_DEGRADED_EVENT(...))
    raise ServiceTemporarilyUnavailableError(...) from e
except ValidationError as e:
    raise ServiceInputInvalidError(...) from e  # NEVER retry validation
```

**Forbidden**:
- ❌ Generic `except Exception:` swallowing failures silently.
- ❌ Bare `raise` without typed wrapping at Service boundary.
- ❌ Retrying inside Application Service body (use RetryExecutor with declared policy).

#### Acceptance for general contract

- [ ] Static check: every Application Service constructor declares its dependencies (no module-level fetches).
- [ ] Static check: every public method accepts IdentityContext.
- [ ] Static check: every state-changing event uses `publish_after_commit`.
- [ ] Static check: zero generic `except Exception: pass` inside Application Service body.
- [ ] Test: dependency mock test passes for each Application Service.

### 5.2 CaseApplicationService

**Architecture reference**: §6.3.

**Replaces**: current `modules/case_service.py` (multi-Repo coupling).

#### Use cases

| Method | Purpose | Returns | Raises |
|--------|---------|---------|--------|
| `create_case(input, context) → CreateCaseResult` | Insert new case + apply file specs + log audit + publish event | `CreateCaseResult(case_id, version, file_warnings)` | `ServiceInputInvalidError`, `DatabaseUnavailableError` |
| `update_case(input, context) → UpdateCaseResult` | Update case (with OCC) + apply file specs + log audit + publish event | `UpdateCaseResult(version, file_warnings)` | `VersionConflictError`, `ServiceInputInvalidError`, `DatabaseUnavailableError` |
| `soft_delete_case(case_id, context) → DeleteResult` | Soft-delete (tombstone) + log audit + publish event | `DeleteResult` | `CaseNotFoundError`, `VersionConflictError` |
| `restore_case(case_id, context) → RestoreResult` | Restore from tombstone + log audit + publish event | `RestoreResult` | `CaseNotFoundError`, `RestoreWindowExpiredError` |

#### Dependencies (constructor-injected)

- `cases_repository: CasesRepository`
- `column_meta_repository: ColumnMetaRepository`
- `file_service: FileService`
- `policy_provider: SettingsAwarePolicyProvider`
- `clock: ClockProvider`
- `event_publisher: EventPublisher`
- `audit_writer: AuditWriter`

#### Orchestration: create_case

1. Resolve target scope (input.scope or context.scope).
2. Validate via BL: `business_logic.import_validation.validate_case_row(input, mapping=resolved, policy=policy_provider.get_validation_policy(scope))` — for CRUD, validation rules are the same single source as import row validation.
3. CLI-07 auto-clear deadline handled by BL.validate_case_row (per BL future §11) — Service does NOT re-implement.
4. Open transaction:
   ```
   with self.cases_repository.transaction(scope=target_scope) as txn:
       case_id, version = txn.insert_case(input.fields)
       # F-22 preserved: version read from inserted row by Repository
       
       file_warnings = []
       pending_updates = {}  # F-21 batched
       
       for spec in input.file_specs:
           if spec.src_path is None:
               continue  # no change
           if spec.src_path == '':
               pending_updates[spec.field_name] = None  # clear field
               continue
           copy_result = self._apply_file_spec(case_id, spec, file_warnings)
           if copy_result.filename:
               pending_updates[spec.field_name] = copy_result.filename
       
       if input.general_files:
           self._copy_general_files(case_id, input.general_files, file_warnings)
       
       if pending_updates:
           # F-21 batched: single update_case after collecting all file column updates
           version = txn.update_case(case_id, pending_updates, expected_version=version)
       
       # Canonical AuditContext derivation (Batch 12 / Batch 8 alignment per §5.1):
       audit_ctx = AuditContext.from_identity(context, operation='case.create')
       txn.write_audit(
           audit_ctx=audit_ctx,
           target_id=case_id,
           snapshot=audit_snapshot(input.fields),
       )
       
       self.event_publisher.publish_after_commit(
           event=CASES_ADDED_EVENT_INSTANCE(case_id=case_id, scope=target_scope, actor=context.actor),
           commit_hook=txn.commit_hook(),
       )
   # Transaction commits at exit. Event fires only on success.
   ```
5. **Compensating delete on Repository update failure** (CLI-14 / CAS-01 preserved):
   - If `txn.update_case` fails after files were copied (rare — usually OCC), inside the `except` block before re-raising:
     - `self.file_service.delete_orphans(copied_files)` — best-effort cleanup.
     - Append warning to file_warnings (or to typed exception).
6. Return `CreateCaseResult(case_id=case_id, version=version, file_warnings=file_warnings)`.

#### Orchestration: update_case

1. Resolve target scope.
2. Validate via BL (same as create).
3. Open transaction:
   ```
   with self.cases_repository.transaction(scope=target_scope) as txn:
       new_version = txn.update_case(input.case_id, input.fields, expected_version=input.original_version)
       # OCC enforced by Repository
       
       # Apply file specs (CR-3 chain version threading preserved)
       new_version = self._apply_file_specs_in_txn(txn, input.case_id, new_version, input.file_specs, file_warnings)
       
       if input.old_case is not None:
           # Canonical AuditContext derivation (Batch 12 / Batch 8 alignment per §5.1):
           audit_ctx = AuditContext.from_identity(context, operation='case.update')
           txn.write_audit_diff(
               audit_ctx=audit_ctx,
               target_id=input.case_id,
               old=input.old_case,
               new=input.fields,
           )
       
       self.event_publisher.publish_after_commit(
           event=CASES_UPDATED_EVENT_INSTANCE(case_id=input.case_id, scope=target_scope, actor=context.actor, version=new_version),
           commit_hook=txn.commit_hook(),
       )
   ```
4. Return `UpdateCaseResult(version=new_version, file_warnings=file_warnings)`.

#### Behavioral guarantees preserved

- **DB-row authoritative**: file failure ≠ rollback; warnings populated (Architecture §6.3).
- **F-22 real version read**: from inserted row via Repository (Architecture §6.3).
- **F-21 batched file column writes**: single update_case after collecting (Architecture §6.3).
- **CR-3 chain version threading**: each file update threads version forward (Architecture §6.3).
- **CLI-07 auto-clear deadline**: handled by BL.validate_case_row (BL future §11), NOT Services.
- **CLI-14 / CAS-01 compensating delete**: orphan files removed on Repository failure (Architecture §6.3).
- **F-008 column meta fallback**: handled by Repository / BL — Service receives ready data.
- **History/event best-effort**: event uses publish_after_commit; if event delivery fails post-commit, business state stays committed (per Cross-Cutting §7.5).

#### Forbidden in CaseApplicationService

- ❌ Direct `from modules import cases_db / history_db / column_meta_db`.
- ❌ Direct `from modules import file_manager` (use FileService).
- ❌ Direct `from utils import event_bus`.
- ❌ CLI-07 auto-clear logic re-implementation.
- ❌ Status classification (BL owns).
- ❌ `for attempt in range` retry on OCC (let caller decide).
- ❌ `time.time()` / `date.today()` for business decisions.

#### Acceptance tests

- [ ] **Create case happy path**: input + context → case_id + version + zero warnings; CASES_ADDED event published after commit.
- [ ] **Create case with logo + 2 attachments**: all files copied; SINGLE update_case call (F-21).
- [ ] **Create case rollback on Repository failure**: BL validation fails → no Repository write, no event publish.
- [ ] **Update case OCC conflict**: stale version → `VersionConflictError` raised typed; no silent retry.
- [ ] **File copy fails for one attachment**: warning populated; DB row persists; CASES_ADDED published.
- [ ] **DB update fails after files copied**: compensating delete invoked; orphans removed; typed error raised.
- [ ] **CLI-07 inconsistency input** (`is_na=True + deadline_set`): BL.validate_case_row clears deadline; Service does NOT touch.
- [ ] **Static check**: zero `import cases_db` / `import history_db` / `import column_meta_db` / `event_bus.publish` / `file_manager` direct imports in case_service.py module.
- [ ] **Test mock**: BL.validate_case_row called once per use case; Repository.transaction called once per use case.

### 5.3 CaseQueryService

**Architecture reference**: §6.4.

#### Use cases

| Method | Purpose | Returns |
|--------|---------|---------|
| `list_cases(filter, context) → CaseListResult` | Query cases + enrich with BL status | `CaseListResult(cases, total, scope_metadata)` |
| `get_case_detail(case_id, context) → CaseDetail` | Single case + computed fields | `CaseDetail` |
| `search_cases(query, context) → SearchResult` | FTS-backed search + enrichment | `SearchResult` |
| `get_dashboard_summary(context) → DashboardSummary` | Aggregated counts per status | `DashboardSummary(by_status, totals, recent)` |

#### Dependencies

- `cases_repository: CasesRepository` (read-side methods only)
- `column_meta_repository: ColumnMetaRepository`
- `policy_provider: SettingsAwarePolicyProvider`
- `clock: ClockProvider`

#### Orchestration: list_cases

```
1. Resolve scope.
2. policy = self.policy_provider.get_threshold_policy(scope)
3. current_date = self.clock.today()
4. raw_rows = self.cases_repository.find(filter, scope=scope)
5. enriched = []
   for row in raw_rows:
       # BL classification per row
       status_result = business_logic.deadlines.classify(
           CaseDeadlineInput(
               is_na=row.is_na,
               deadline_date=row.deadline,
               current_date=current_date,
               policy=policy,
           )
       )
       enriched.append(CaseDTO(
           id=row.id,
           ...row fields...,
           status=status_result.status,
           days_remaining=status_result.days_remaining,
       ))
6. Return CaseListResult(cases=tuple(enriched), total=len(enriched), scope_metadata=...)
```

#### Behavioral guarantees preserved

- **Repository returns raw rows ONLY**: Manifest §6 anti-pattern "fat repository" prevented.
- **BL owns classification**: Service composes; does NOT re-implement.
- **Threshold cache freshness (M-01)**: PolicyProvider returns fresh snapshot per call.
- **Per-row scope resolution (F-006)**: scope plumbed through Repository / BL.

#### Forbidden in CaseQueryService

- ❌ Status classification logic.
- ❌ Days-remaining computation.
- ❌ Date parsing (use BL.parse_date if needed).
- ❌ Repository returning enriched DTO (Repository returns raw rows).

#### Acceptance tests

- [ ] **list_cases**: Repository.find returns raw rows; Service computes status via BL.classify per row; result DTO has status+days_remaining.
- [ ] **Empty result**: zero rows → empty CaseListResult.
- [ ] **BL classification change**: mocked BL returns different status → Service result reflects without code change.
- [ ] **Static check**: zero status classification logic in case_query_service.py.
- [ ] **Static check**: Repository contract has zero `status` / `days_remaining` computed-field methods.

### 5.4 ImportApplicationService

**Architecture reference**: §6.5 + §11.

**Replaces**: current `modules/import_writer.py` orchestration (raw SQL bypass) + caller-publishes IMPORT_COMPLETED KNOWN LIMITATION.

#### Use cases

| Method | Purpose | Returns |
|--------|---------|---------|
| `analyze_import(input, context) → ImportReport` | Parse file + validate rows + dedup lookup + return report (NO DB writes) | `ImportReport(new, duplicate, fixable_items, warnings, snapshot, generation)` |
| `commit_import(report, options, context, cancel, progress) → ImportResult` | Atomic write of analyzed report; Cancel = ROLLBACK | `ImportResult(inserted, updated, skipped, statuses_added, backup_path)` |

#### Dependencies

- `parser_service: ImportParser` (Excel reading)
- `mapping_service: MappingService` (column mapping)
- `cases_repository: CasesRepository`
- `column_meta_repository: ColumnMetaRepository`
- `database_backup_service: BackupService`
- `policy_provider: SettingsAwarePolicyProvider`
- `clock: ClockProvider`
- `event_publisher: EventPublisher`
- `audit_writer: AuditWriter`
- `failure_classifier: FailureClassifier`

#### Orchestration: analyze_import

```
1. Resolve scope.
2. import_policy = self.policy_provider.get_import_policy(scope)
3. parsed = self.parser_service.parse(input.file_path, scope=scope)
   # Parser: CLI-10 xlsx-bomb defense, F-37 formula scrubbing, F-09 file handle release
4. mapping_snapshot = self.mapping_service.snapshot(scope)
   # F-017 atomic snapshot: mapping + generation captured atomically
5. validation_policy = self.policy_provider.get_validation_policy(scope)
6. new_rows = []
   duplicate_rows = []
   fixable_items = []
   warnings = list(parsed.parsing_warnings)
   
   # BL validates each row (single source — F-005 / F-021 / F-030 preserved)
   for parsed_row in parsed.rows:
       result = business_logic.import_validation.validate_case_row(
           row=parsed_row,
           mapping=mapping_snapshot.mapping,
           policy=validation_policy,
       )
       if result.fixable_items:
           fixable_items.extend(result.fixable_items)
           continue
       if result.errors:
           warnings.extend(result.errors)
           continue
       
       dedup_key = business_logic.deduplication.compute_dedup_key(
           input=DedupInput(row=result.normalized_row, mapping=mapping_snapshot.mapping),
       )
       
       existing = self.cases_repository.find_duplicate_by_key(dedup_key, scope=scope)
       if existing:
           duplicate_rows.append((result.normalized_row, dedup_key, existing.id))
       else:
           new_rows.append((result.normalized_row, dedup_key))
   
7. Return ImportReport(
       new=tuple(new_rows),
       duplicate=tuple(duplicate_rows),
       fixable_items=tuple(fixable_items),
       warnings=tuple(warnings),
       snapshot=mapping_snapshot,
       cache_generation_at_capture=mapping_snapshot.generation,
       scope=scope,
   )
```

#### Orchestration: commit_import

```
1. Resolve scope (or use report.scope if provided).
2. F-020 reject if report.fixable_items present:
   raise ImportFailedError("fix unparseable items first", fixable=report.fixable_items)
3. F-38 pre-import backup via Database contract:
   try:
       backup_path = self.database_backup_service.create_pre_import_backup(scope)
   except BackupRequiredError as e:
       raise ImportFailedError("backup failed; import aborted", backup_path=None) from e
4. Open atomic import transaction:
   inserted = updated = skipped = statuses_added = 0
   try:
       with self.cases_repository.atomic_import_transaction(
           scope=scope,
           expected_generation=report.cache_generation_at_capture,
       ) as txn:
           # Database verifies generation; raises StaleSnapshotError if mismatch (F-017 / IMP-02)
           
           batch_size = self.policy_provider.get_import_policy(scope).batch_size
           total_rows = len(report.new) + len(report.duplicate)
           processed = 0
           
           for batch in chunks(report.new, batch_size):
               if cancel and cancel.requested:
                   raise CancellationError()  # → ROLLBACK
               b_ins, b_skip, b_stat = txn.insert_batch(batch, on_duplicate=options.on_duplicate)
               inserted += b_ins
               skipped += b_skip
               statuses_added += b_stat
               processed += len(batch)
               if progress: progress.report(processed, total_rows)
           
           for batch in chunks(report.duplicate, batch_size):
               if cancel and cancel.requested:
                   raise CancellationError()  # → ROLLBACK
               b_upd, b_skip = txn.update_batch(batch, on_duplicate=options.on_duplicate)
               # F-018 tombstone race protection enforced inside Repository (AND deleted_at IS NULL)
               updated += b_upd
               skipped += b_skip
               processed += len(batch)
               if progress: progress.report(processed, total_rows)
           
           # Canonical AuditContext derivation (Batch 8 / Batch 2 / Batch 7 alignment per §5.1):
           audit_ctx = AuditContext.from_identity(context, operation='import.commit')
           txn.write_audit(
               audit_ctx=audit_ctx,
               scope=scope,
               metadata={'inserted': inserted, 'updated': updated, 'skipped': skipped, 'backup_path': backup_path},
           )
           
           self.event_publisher.publish_after_commit(
               event=IMPORT_COMPLETED_EVENT_INSTANCE(
                   inserted=inserted, updated=updated, skipped=skipped,
                   statuses_added=statuses_added, backup_path=backup_path, scope=scope,
               ),
               commit_hook=txn.commit_hook(),
           )
       # Transaction commits at exit. Event fires only on success.
   except CancellationError:
       # ROLLBACK happened automatically; return zero counts
       return ImportResult(0, 0, 0, 0, backup_path)
   except StaleSnapshotError as e:
       raise ImportFailedError("metadata changed between analyze and commit; re-analyze required", backup_path=backup_path) from e
   except Exception as e:
       category = self.failure_classifier.classify(e)
       if category == FailureCategory.DATABASE_TRANSIENT:
           # Database-internal retry already happened; if we still see it, raise
           raise ImportFailedError(...) from e
       raise ImportFailedError(...) from e
   
5. # H-6 / IW-01: deferred column_meta updates — apply AFTER commit succeeds, even on zero-row commit
   if report.deferred_date_columns:
       for col_name in report.deferred_date_columns:
           try:
               self.column_meta_repository.update_column_type(col_name, 'date', scope=scope)
           except Exception as exc:
               # Best-effort; log via Logging contract
               pass
       self.column_meta_repository.refresh_cache(scope)
   
6. Return ImportResult(inserted, updated, skipped, statuses_added, backup_path)
```

#### Behavioral guarantees preserved

- **CR-01 atomic import**: single transaction wraps all batches (Database contract owns BEGIN/COMMIT).
- **F-38 two-layer backup**: Database contract owns mechanics.
- **F-017 / IMP-02 generation guard**: Database verifies inside transaction context.
- **F-018 tombstone race**: Repository SQL has `AND deleted_at IS NULL`.
- **F-013 frozen column order**: Repository owns.
- **F-005 scope-aware**: scope plumbed.
- **F-15 control char rejection**: BL.validate_case_row owns.
- **F-020 fixable items guard**: Service rejects before transaction.
- **ME-4 re-SELECT after INSERT OR IGNORE**: Repository owns.
- **H-6 / IW-01 deferred column_meta**: applied post-commit, even on zero-row commit.
- **Cancel = ROLLBACK + (0, 0, 0, 0, backup_path)**: preserved.
- **FTS5 trigger retry**: Repository / Database internal retry primitive.
- **IMPORT_COMPLETED published post-commit by Service**: SOLVES KNOWN LIMITATION.

#### Date parsing contract (Batch 8 / Issue C — Batch 6 / RCG-005 alignment)

ImportApplicationService delegates ALL date parsing to Business Logic via the canonical `business_logic.dates.parse_date(value, policy)` API:

- Obtain typed `DatePolicy` from `SettingsAwarePolicyProvider.get_date_policy()` once per analyze / commit operation (per BL Architecture §6.3 + BL Blueprint §13.1).
- Pass raw cell values + the typed `DatePolicy` to `business_logic.dates.parse_date(value, policy)`.
- Consume the returned `DateParseResult` (`success`, `parsed_date`, `original_value`, `parse_reason`) — never raise on parse failure (per BL Blueprint §8.10–§8.11).
- Canonical defaults flowed through Configuration's `DatePolicy` typed view (per Configuration Blueprint §5.10.1):
  - `format_priority`: 6-element ordered tuple covering DD/MM/YYYY default + ISO + named-month forms.
  - `excel_handling.epoch_base`: **`1899-12-30`** (canonical Excel 1900-date-system + Lotus-compat per BL Blueprint §8.8 / Batch 6.5 / RCG-005 / F-019). Load-bearing acceptance test: `parse_date(45000, DatePolicy.default()) → date(2023, 3, 15)`. Any active reference to `1900-01-01` as the active base is FORBIDDEN.
  - `locale_months`: tuples covering English + Arabic month names per BL Blueprint §8.7. Adding a language is a Configuration data change; NEVER a Services code change.
  - `two_digit_year_cutoff`: `2069` per BL §8.9.
  - `input_prefixes`: `("Due:", "NEW DEADLINE:", "Renewal Date:")` — case-insensitive matching is BL parser behavior; configured values are data only. Locale prefixes (e.g., `"الموعد:"`) extend the tuple via Configuration; NEVER hardcode in Services.
- **13 canonical preserved format groups** per BL Blueprint §8.4 (ISO numeric, European numeric, two-digit year, English named months, Arabic named months, ordinals, Excel serial, ISO datetime, Pandas Timestamp / NaT passthrough, Python date / datetime passthrough, prefixed input, Persian / Arabic-Indic digits, mixed whitespace) — Services must NEVER list a shorter scope as the full preserved set.
- **F-039 suspicious-serial confirmation flow**: when a column is suspected of being Excel-serial-shaped with median_year < 1970, BL surfaces a fixable warning via `DateParseResult` / column-level statistics — Application Service attaches the warning to `ImportReport.warnings` for UI / wizard handling. Services NEVER silently converts suspicious serial columns.

#### Forbidden in ImportApplicationService

- ❌ `from modules import database; conn = database.get_connection(); conn.execute("BEGIN IMMEDIATE")`.
- ❌ Raw SQL.
- ❌ `from modules.cases_db import _ALLOWED_CASE_FIELDS` private import.
- ❌ Backup mechanics inline (Database contract owns).
- ❌ Validation re-implementation (BL owns).
- ❌ Excel parsing (parser_service owns; this Service composes).
- ❌ Inline IMPORT_COMPLETED publish in caller (Service owns via publish_after_commit).
- ❌ `for attempt in range` retry (use Reliability primitive at appropriate sites).
- ❌ **Hardcoded date prefix lists** (`"Due:"`, `"NEW DEADLINE:"`, `"Renewal Date:"` etc.) as parser constants in Services modules. Defaults live in Configuration's `date.input_prefixes` SettingDefinition (Configuration Blueprint §5.10.1); Services consumes the typed `DatePolicy.input_prefixes` and passes it to BL.
- ❌ **Excel epoch base `1900-01-01`** in any active Services text — canonical base is `1899-12-30` per BL Blueprint §8.8 / Batch 6.5 / RCG-005 / F-019. Active `1900-01-01` use silently corrupts every Excel-imported deadline by 2 days.
- ❌ **Listing only 6 date formats** as the full preserved scope — canonical scope is 13 format groups per BL Blueprint §8.4 / Batch 6 / RCG-005 / F-024.
- ❌ Services-side date parsing implementations — parsing is delegated to `business_logic.dates.parse_date(value, policy)`.
- ❌ Silent conversion of suspicious serial columns — F-039 confirmation flow runs through BL warning + UI confirmation.

#### Acceptance tests

- [ ] **Full import flow**: parse → validate → backup → transaction → commit → event published.
- [ ] **1 invalid row mid-batch**: entire transaction ROLLBACK, no rows persist.
- [ ] **Backup primary fails + fallback succeeds**: import proceeds (Database internal F-38 fallback).
- [ ] **Backup primary + fallback both fail**: ImportFailedError before transaction opened.
- [ ] **Generation mismatch**: StaleSnapshotError → ROLLBACK → ImportFailedError.
- [ ] **Cancel mid-batch**: ROLLBACK + (0, 0, 0, 0, backup_path).
- [ ] **Zero rows committed but deferred date columns**: column_meta updated post-commit (IW-01).
- [ ] **IMPORT_COMPLETED**: published after commit (mock verifies post-commit hook fires after txn commit).
- [ ] **BL.validate_case_row called per row**: mock counts.
- [ ] **Static check**: zero raw SQL strings in import_service.py.
- [ ] **Static check**: zero `_ALLOWED_CASE_FIELDS` private import.
- [ ] **Static check**: zero validation rule duplicating BL functions.

### 5.5 NotificationCycleService

**Architecture reference**: §6.6 + §8.

**Replaces**: current `modules/logic.py` orchestration role (BL keeps the rules, Service owns the flow).

#### Use cases

| Method | Purpose | Returns |
|--------|---------|---------|
| `run_cycle(trigger, context) → CycleResult` | Scheduled / manual cycle | `CycleResult(notified_count, dead_letter_count, errors_count, duration_ms)` |
| `run_manual_cycle(context) → CycleResult` | UI-triggered | Same |
| `reset_daily(context) → ResetResult` | Midnight reset | `ResetResult` |
| `startup_notification(context) → StartupResult` | One-shot per-day startup notification | `StartupResult` |

#### Dependencies

- `cases_repository: CasesRepository`
- `dead_letter_service: DeadLetterService`
- `notification_dispatcher: NotificationDispatcher`
- `policy_provider: SettingsAwarePolicyProvider`
- `clock: ClockProvider`
- `event_publisher: EventPublisher`
- `breaker_registry: CircuitBreakerRegistry`
- `failure_classifier: FailureClassifier`
- `audit_writer: AuditWriter`

#### Orchestration: run_cycle

```
1. Get cycle breaker:
   breaker = self.breaker_registry.get('cycle.notification')
   was_open, is_open_after = breaker.snapshot_and_try_reset()  # H-3 atomic preserved
   if is_open_after:
       self.event_publisher.publish(CYCLE_SKIPPED_BREAKER_OPEN_EVENT)
       return CycleResult(0, 0, 0, 0)
   if was_open and not is_open_after:
       self.event_publisher.publish(CIRCUIT_BREAKER_CLOSED_EVENT(breaker_name='cycle.notification'))
   
2. Acquire cycle lock (non-blocking — F-31 lock snapshot pattern preserved at Service level):
   lock = self._cycle_lock  # snapshotted locally per F-31
   if not lock.acquire(blocking=False):
       return CycleResult(0, 0, 0, 0)  # already running, skip cleanly
   
3. start = self.clock.now()
4. try:
       try:
           threshold_policy = self.policy_provider.get_threshold_policy(SYSTEM_SCOPE)
           notification_policy = self.policy_provider.get_notification_policy(SYSTEM_SCOPE)
           current_date = self.clock.today()
           
           # Drain dead-letter eligible at cycle start (H-2 dedup against fresh candidates)
           dl_batch = self.dead_letter_service.pop_eligible(now=self.clock.now(), max_batch=DL_RETRY_BATCH_SIZE)
           dl_ids = {entry.case_id for entry in dl_batch}
           
           # Fresh eligible cases
           eligible = self.cases_repository.find_due_for_check(scope=SYSTEM_SCOPE, current_date=current_date)
           
           cycle_context = CycleContext(
               current_date=current_date,
               added_ids=set(),
               dead_letter_ids=dl_ids,
           )
           
           notified_count = 0
           dl_count = 0
           errors_count = 0
           
           # Process dead-letter batch first
           for dl_entry in dl_batch:
               case = self.cases_repository.get_by_id(dl_entry.case_id)
               if case is None or case.deleted_at is not None:
                   self.dead_letter_service.expire(dl_entry.case_id, reason='CASE_DELETED')
                   continue
               result = self._process_case(case, cycle_context, threshold_policy, notification_policy, current_date)
               if result.notified: notified_count += 1
               if result.dl_enqueued: dl_count += 1
               if result.error: errors_count += 1
               # On successful dispatch:
               if result.notified:
                   self.dead_letter_service.confirm_delivered(dl_entry.case_id)  # CLI-06 preserved
           
           # Process fresh eligible cases (skip those already in dl_batch — H-2 dedup)
           for case in eligible:
               if case.id in dl_ids:
                   continue
               result = self._process_case(case, cycle_context, threshold_policy, notification_policy, current_date)
               if result.notified: notified_count += 1
               if result.dl_enqueued: dl_count += 1
               if result.error: errors_count += 1
           
           breaker.record_success()
           duration_ms = int((self.clock.now() - start).total_seconds() * 1000)
           
           # CYCLE_COMPLETED is diagnostic (not state-changing) → publish() immediate
           self.event_publisher.publish(CYCLE_COMPLETED_EVENT(
               notified_count=notified_count,
               dead_letter_count=dl_count,
               errors_count=errors_count,
               duration_ms=duration_ms,
           ))
           
           return CycleResult(notified_count, dl_count, errors_count, duration_ms)
       except AuthenticationError:
           # Batch 10 preserved: do NOT increment breaker
           # Eventing publishes auth-related event; loop stop logic owned by listener (Communication side)
           raise
       except Exception:
           breaker.record_failure()
           raise
   finally:
       lock.release()
```

#### Per-case processing (private helper `_process_case`)

```
1. status_result = business_logic.deadlines.classify(
       CaseDeadlineInput(case=case, current_date=current_date, policy=threshold_policy)
   )
2. decision = business_logic.notifications.decide_notification(
       NotificationDecisionInput(
           case=case,
           status_result=status_result,
           policy=notification_policy,
           cycle_context=cycle_context,  # immutable snapshot — added_ids checked, NOT mutated by BL
       )
   )
3. if not decision.should_notify:
       return ProcessResult(notified=False, dl_enqueued=False, error=False)
   
4. # Mark notified BEFORE dispatch (prevents double-send on dispatch retry).
   # NOTE per Batch 8 / Issue D: BL.decide_notification (step 2 above) already applied the canonical 5-step
   # evaluation order per BL Blueprint §9.11 — SAFE/NA → policy.notify_expired==False short-circuit →
   # cycle dedup (added_ids) → EXPIRED-with-NOTIFY_EXPIRED notify (notified_today IGNORED) →
   # DANGER/WARNING daily-dedup using notified_today + repeat_notifications. Services NEVER applies
   # notified_today to EXPIRED-with-NOTIFY_EXPIRED — that is BL's domain rule, audit-pinned 2026-04-19.
   try:
       mark_result = self.cases_repository.mark_notified_batch([case.id], current_date)
       # F-011 BL atomicity owned by Repository
   except Exception as e:
       # BL canonical disposition (per BL Blueprint §14.1 / §14.4 / §14.5 / RCG-005 / F-023):
       disposition = business_logic.dead_letter_rules.classify_dead_letter(
           DeadLetterDecisionInput(case_id=case.id, failure_reason='MARK_FAILED', exception_class=type(e).__name__)
       )
       if disposition.action == DeadLetterDispositionAction.RETRY_REQUESTED:
           self.dead_letter_service.enqueue(case.id, retry_after=disposition.next_attempt_after, reason=disposition.reason_code)
           return ProcessResult(notified=False, dl_enqueued=True, error=False)
       elif disposition.action == DeadLetterDispositionAction.GIVE_UP:
           self.dead_letter_service.expire(case.id, reason=disposition.reason_code)
           return ProcessResult(notified=False, dl_enqueued=False, error=True)
       else:  # DeadLetterDispositionAction.LOG_ONLY
           # Log via Logging contract; no queue mutation.
           return ProcessResult(notified=False, dl_enqueued=False, error=False)
   
5. if not mark_result.success:
       # Race: another cycle marked it
       return ProcessResult(notified=False, dl_enqueued=False, error=False)
   
6. # Dispatch (Cross-Cutting RetryExecutor wraps operational retries within ONE attempt — per Architecture §7.9 stacked-loop pattern;
   # Services consumes the operational primitive, never re-implements it).
   request = NotificationRequest(
       cases=[CaseNotificationItem(case=case, status=status_result.status, reason=decision.reason_code)],
       request_id=uuid4().hex,
   )
   try:
       dispatch_result = self.notification_dispatcher.dispatch(request)
   except Exception as e:
       # Operational retries already exhausted (or non-retryable category up front);
       # consult BL for the DOMAIN disposition:
       disposition = business_logic.dead_letter_rules.classify_dead_letter(
           DeadLetterDecisionInput(case_id=case.id, failure_reason='DISPATCH_FAILED', exception_class=type(e).__name__)
       )
       if disposition.action == DeadLetterDispositionAction.RETRY_REQUESTED:
           self.dead_letter_service.enqueue(case.id, retry_after=disposition.next_attempt_after, reason=disposition.reason_code)
           return ProcessResult(notified=False, dl_enqueued=True, error=False)
       elif disposition.action == DeadLetterDispositionAction.GIVE_UP:
           self.dead_letter_service.expire(case.id, reason=disposition.reason_code)
           return ProcessResult(notified=False, dl_enqueued=False, error=True)
       else:  # DeadLetterDispositionAction.LOG_ONLY
           return ProcessResult(notified=False, dl_enqueued=False, error=False)
   
7. if dispatch_result.failed:
       disposition = business_logic.dead_letter_rules.classify_dead_letter(
           DeadLetterDecisionInput(case_id=case.id, failure_reason=dispatch_result.failure_category)
       )
       if disposition.action == DeadLetterDispositionAction.RETRY_REQUESTED:
           self.dead_letter_service.enqueue(case.id, retry_after=disposition.next_attempt_after, reason=disposition.reason_code)
           return ProcessResult(notified=False, dl_enqueued=True, error=False)
       elif disposition.action == DeadLetterDispositionAction.GIVE_UP:
           self.dead_letter_service.expire(case.id, reason=disposition.reason_code)
           return ProcessResult(notified=False, dl_enqueued=False, error=False)
       else:  # DeadLetterDispositionAction.LOG_ONLY
           return ProcessResult(notified=False, dl_enqueued=False, error=False)
   
8. # Success path
   cycle_context.added_ids.add(case.id)  # mutate Service-side context for next per-case eval
   self.event_publisher.publish(NOTIFICATION_DISPATCHED_EVENT(case_id=case.id))
   return ProcessResult(notified=True, dl_enqueued=False, error=False)
```

#### Orchestration: reset_daily

```
1. # Per Architecture §8.16: Service publishes trigger; Lifecycle main-thread executor handles
   self.event_publisher.publish(MIDNIGHT_RESET_REQUESTED_EVENT(
       request_id=uuid4().hex,
       scheduled_for=self.clock.today(),
   ))
   # Lifecycle main-thread subscriber invokes:
   #   - cases_repository.atomic_reset_notified()
   #   - dead_letter_service.clear_all()
   # Reset chain ordering preserved (Manifest §5)
2. Return ResetResult(...)
```

#### Behavioral guarantees preserved

- **F-31 lock snapshot pattern**: snapshot lock locally before acquire (preserved at Service level).
- **H-3 atomic snapshot_and_try_reset**: from Reliability primitive contract.
- **Batch 10 AuthenticationError bypass**: AuthenticationError NOT counted as breaker failure.
- **F-12 main-thread atomic_reset_notified**: Lifecycle main-thread executor handles (Service publishes trigger only).
- **CLI-15 explicit localzone**: cron declared in JobDescriptor with explicit localzone.
- **Per-day NOTIFY_STARTUP dedup**: latched via Configuration setting (not Service global).
- **EXPIRED unlimited**: BL.decide_notification owns rule (audit-pinned 2026-04-19).
- **DANGER/WARNING dedup**: BL.decide_notification with cycle_context.added_ids.
- **No double notification**: mark-before-dispatch + Repository atomicity.
- **No silent loss**: dead-letter on dispatch OR mark failure.
- **Event publication post-commit**: state-changing events use publish_after_commit (here CYCLE_COMPLETED is diagnostic — immediate publish is correct).

#### Forbidden in NotificationCycleService

- ❌ Notification eligibility / decision rule logic (BL owns).
- ❌ Deadline classification (BL owns).
- ❌ Dead-letter classification (BL owns).
- ❌ Direct cases_db.mark_notified_batch import (Repository contract).
- ❌ Direct dead_letter SQL (DeadLetterService).
- ❌ Direct notifier.show / QDialog (NotificationDispatcher port).
- ❌ `date.today()` (use ClockProvider).
- ❌ `from modules import logic` (current logic.py replaced).
- ❌ Module-level `breaker = CircuitBreaker(...)` (use registry).

#### Acceptance tests

- [ ] **Full cycle**: query → classify → decide → mark → dispatch → event published.
- [ ] **2 concurrent triggers**: second skips immediately (lock).
- [ ] **Breaker open**: cycle skipped; CYCLE_SKIPPED_BREAKER_OPEN event.
- [ ] **AuthenticationError**: breaker NOT incremented (Batch 10).
- [ ] **Dispatch fails**: BL.classify_dead_letter called → DeadLetterService.enqueue.
- [ ] **Mark-notified fails**: BL.classify_dead_letter called → DeadLetterService.enqueue → no dispatch attempt.
- [ ] **EXPIRED case**: notified every cycle (BL rule preserved — mock verifies decision).
- [ ] **DANGER cycle context**: same case in dl_batch + eligible → no double dispatch (H-2 dedup).
- [ ] **Cycle cancellation**: in-progress dispatch completes; no new cases processed (cooperative cancel).
- [ ] **Cross-midnight cycle**: uses cycle-start date (clock.today() captured ONCE).
- [ ] **midnight_reset event published**: Lifecycle main-thread executor invoked Repository reset.
- [ ] **Static check**: zero notification eligibility logic in notification_cycle_service.py.
- [ ] **Static check**: zero PyQt6 imports.
- [ ] **Static check**: zero direct cases_db / logic / notifier imports.

### 5.6 MaintenanceService

**Architecture reference**: §6.8 + §14 (after scoped purge correction).

#### Use cases

| Method | Purpose | Returns |
|--------|---------|---------|
| `run_auto_backup(context) → BackupResult` | WAL backup + secondary copy + retention | `BackupResult(backup_path, secondary_path, warnings)` |
| `run_history_cleanup(context) → CleanupResult` | Daily history rows cleanup | `CleanupResult(rows_removed)` |
| `run_purge_deletions(context) → PurgeResult` | Scoped purge: DB-row atomic + FileService coordinated + reconciliation | `PurgeResult(purged_count, deleted_folder_count, reconciled_count, surviving_orphan_count)` |
| `run_db_optimize(context) → OptimizeResult` | PRAGMA optimize | `OptimizeResult` |
| `run_disk_usage_check(context) → DiskCheckResult` | Disk threshold state machine | `DiskCheckResult(level, free_fraction)` |
| `run_staging_cleanup(context) → StagingCleanupResult` | Orphan staging dirs cleanup | `StagingCleanupResult(removed_count)` |
| `run_change_log_heartbeat(context) → HeartbeatResult` | Publish heartbeat trigger event | `HeartbeatResult` |

#### Dependencies

- `cases_repository: CasesRepository`
- `history_repository: HistoryRepository`
- `database_backup_service: BackupService` (Database contract owns mechanics)
- `database_optimize_service: OptimizeService`
- `file_service: FileService` (for purge folder deletion)
- `upload_staging_service: UploadStagingService`
- `disk_usage_service: DiskUsageService` (Database / Operations contract)
- `policy_provider: SettingsAwarePolicyProvider`
- `clock: ClockProvider`
- `event_publisher: EventPublisher`
- `audit_writer: AuditWriter`
- `purge_coordinator: PurgeCoordinator` (scoped lock holder, Services-internal)

#### Orchestration: run_purge_deletions (scoped purge — corrected)

```
1. retention_policy = self.policy_provider.get_retention_policy(SYSTEM_SCOPE)
2. purged_ids = []
   delete_results = []
   reconciled_count = 0
   surviving_orphan_count = 0

   # Phase 0: Scoped purge coordination boundary (per-purge-run lock; NOT global write_lock)
   with self.purge_coordinator.purge_run_lock():
       # Phase A — DB-row purge (atomic at Database transaction level ONLY)
       try:
           with self.cases_repository.purge_transaction() as txn:
               purged_ids = txn.purge_old_deletions(retention_days=retention_policy.soft_delete_days)
               # Transaction commits at exit; DB rows are gone before Phase B starts.
       except Exception as e:
           # Phase A fail: DB ROLLBACK; do NOT proceed to Phase B
           # Log + Sentry forward + retry next tick
           raise
       
       # Phase B — Filesystem deletion (coordinated by Services, NOT inside DB transaction)
       delete_results = self.file_service.delete_case_folders(purged_ids)
       # FileService records per-case success/failure for reconciliation.
   # Lock released after Phase A + Phase B
   
3. # Phase C — Mandatory reconciliation (handles Phase A↔B gap, e.g., crash mid-flight)
   known_ids = self.cases_repository.get_all_ids_including_tombstoned()
   cleanup_result = self.file_service.cleanup_orphaned_folders(known_ids)
   reconciled_count = cleanup_result.reconciled_count
   surviving_orphan_count = cleanup_result.surviving_orphan_count
   
   if surviving_orphan_count > 0:
       # `maintenance.orphan_reconciliation_failed` event for surviving orphans
       # (canonical per Cross-Cutting §6.1 + §7.4.1 Batch 19F semantic split — Services owns publication).
       # NOT `audit_log.failure` (which is Database's BUG-06 audit-write threshold per Semantic A).
       for orphan in cleanup_result.surviving_orphans:
           self.event_publisher.publish(
               event_name=EventNames.MAINTENANCE_ORPHAN_RECONCILIATION_FAILED,
               payload=MaintenanceOrphanReconciliationFailedEvent(
                   stuck_folders=(orphan,),
                   purge_run_id=purge_run_id,
                   phase=orphan.phase,   # 'phase_a_dangling_folder' OR 'phase_b_dangling_row'
               ),
           )
   
4. # Publish DELETIONS_PURGED post-commit (after Phase A commit)
   # Note: this is published in a NEW publish() call since Phase A commit already happened above
   self.event_publisher.publish(DELETIONS_PURGED_EVENT(
       purged_ids=tuple(purged_ids),
       deleted_folder_count=sum(1 for r in delete_results if r.success),
       reconciled_count=reconciled_count,
       surviving_orphan_count=surviving_orphan_count,
   ))
5. Return PurgeResult(...)
```

> **Explicit non-goal**: this is NOT a single ACID transaction spanning DB + filesystem. Filesystem deletion happens AFTER Phase A commits. Crash between Phase A and Phase B is intentionally tolerated and recovered by Phase C reconciliation.

#### Orchestration: run_auto_backup

```
1. retention_policy = self.policy_provider.get_retention_policy(SYSTEM_SCOPE)
2. stamp = self.clock.utc_filename_stamp()  # Issue 012 UTC-safe
3. try:
       backup_result = self.database_backup_service.create_backup(
           stamp=stamp,
           retention_count=retention_policy.backup_retention_count,
       )
       # Database contract owns: R3-5 (no write_lock), F-015 (120s timeout), F-003 (explicit close), F-38 fallback
   except BackupRequiredError as e:
       self.event_publisher.publish(BACKUP_FAILED_EVENT(failure_phase='primary_and_fallback', error_class=type(e).__name__))
       self.event_publisher.publish(DB_HEALTH_DEGRADED_EVENT(reason='backup_failed', ...))
       raise
4. # R4-14 secondary backup
   try:
       secondary_path = self.database_backup_service.copy_to_secondary(backup_result.backup_path)
   except Exception as e:
       self.event_publisher.publish(DB_HEALTH_DEGRADED_EVENT(reason='secondary_backup_failed', error=str(e)))
       secondary_path = None  # don't raise — primary succeeded
5. self.event_publisher.publish(BACKUP_CREATED_EVENT(
       backup_path=backup_result.backup_path,
       secondary_path=secondary_path,
       size_bytes=backup_result.size_bytes,
   ))
6. Return BackupResult(backup_path=backup_result.backup_path, secondary_path=secondary_path, warnings=[])
```

#### Orchestration: run_change_log_heartbeat

```
1. # Manifest §4.3 split: Service publishes trigger; Communication subscribes
   self.event_publisher.publish(HEARTBEAT_TRIGGERED_EVENT(
       triggered_at=self.clock.now(),
       kind='heartbeat',
   ))
2. Return HeartbeatResult(...)
```

> **No `from server import rpc_app`**. Communication subscribes to HEARTBEAT_TRIGGERED and writes change_log row itself.

#### Behavioral guarantees preserved

- **R3-5 backup WAL contract**: Database owns; Service trusts contract.
- **F-015 / F-003 / Issue 012 / R4-14 / R7-2**: Database owns mechanics; Service provides UTC stamp via ClockProvider.
- **Patch 1 #20 + F-014 reconciliation INTENT**: scoped purge coordination + Phase A + Phase B + Phase C decomposition.
- **error.md #28 disk threshold state machine**: implemented in Service with state field + transition events.
- **F-004 background history cleanup**: WorkerPool-backed (NOT main thread).
- **R5-4 heartbeat trigger**: published as event (Manifest §4.3 split).

#### Forbidden in MaintenanceService

- ❌ `import sqlite3; sqlite3.connect(...).backup(...)` (Database contract owns).
- ❌ `from server import rpc_app; rpc_app.record_change(...)` (Manifest §6 anti-pattern + Manifest §4.3 split).
- ❌ `from utils import app_config` for backup paths.
- ❌ Hardcoded retention values.
- ❌ "Single global write_lock around DB + folder delete" pattern (current Patch 1 #20 NOT carried into future).
- ❌ Claiming DB + filesystem ACID atomicity.

#### Acceptance tests

- [ ] **run_auto_backup**: invokes Database.create_backup with UTC stamp; secondary copy attempted; BACKUP_CREATED event.
- [ ] **Backup primary + secondary fail**: DB_HEALTH_DEGRADED event published.
- [ ] **run_purge_deletions**: Phase A DB-row atomic; Phase B FileService deletion outside transaction; Phase C reconciliation publishes `maintenance.orphan_reconciliation_failed` (canonical per Cross-Cutting §6.1 Batch 19F split) for surviving orphans. NOT `audit_log.failure`.
- [ ] **Simulated crash between Phase A commit and Phase B completion**: next-run reconciliation cleans up orphan + publishes `maintenance.orphan_reconciliation_failed` (canonical per Cross-Cutting §6.1 Batch 19F split).
- [ ] **Concurrent purge attempts**: second blocked by per-purge-run coordination boundary (NOT global write_lock).
- [ ] **run_disk_usage_check**: state machine transitions correct; CRITICAL re-emits every tick.
- [ ] **run_change_log_heartbeat**: HEARTBEAT_TRIGGERED event published; mock Communication subscriber receives.
- [ ] **Static check**: zero `from server import rpc_app` in maintenance_service.py.
- [ ] **Static check**: zero `sqlite3.connect(...).backup(...)` direct.
- [ ] **Static check**: zero "global write_lock" pattern references.
- [ ] **Static check**: zero hardcoded retention literals.

---

## 6. Transaction and Event-After-Commit Blueprint

### 6.1 How Services obtain transaction context from Database

**Pattern**: Database contract exposes context manager methods on Repository. Services consumes:

```
with self.x_repository.transaction(scope=...) as txn:
    # Work
    ...
# COMMIT on success exit; ROLLBACK on exception
```

**Specialized contexts** for specific use cases:
- `cases_repository.transaction(scope)` — generic CRUD transaction.
- `cases_repository.atomic_import_transaction(scope, expected_generation)` — wraps generation guard + import-specific behavior (CR-01 + F-017 + F-018).
- `cases_repository.purge_transaction()` — DB-row purge atomic at transaction level ONLY (per §14.5 corrected).
- `database_backup_service.create_pre_import_backup(scope) → str` — non-transactional but composed with import transaction context.
- `database_backup_service.create_backup(stamp, retention)` — backup mechanics owned by Database.

### 6.2 How commit_hook is passed to EventPublisher

**Pattern**:
```
with self.cases_repository.transaction(scope=scope) as txn:
    case_id, version = txn.insert_case(...)
    
    self.event_publisher.publish_after_commit(
        event=CASES_ADDED_EVENT_INSTANCE(...),
        commit_hook=txn.commit_hook(),
    )
# Eventing primitive registers a callback against the commit_hook token.
# Database invokes the callback after successful COMMIT.
# On ROLLBACK, the callback is NOT invoked → event never fires.
```

**Database contract requirement** (referenced from Database future):
```
class TransactionContext(Protocol):
    def commit_hook(self) → CommitHook: ...
    def register_after_commit(self, callback: Callable[[], None]) → None: ...
```

### 6.3 Which events use publish_after_commit

| Event | Reason for after-commit |
|-------|-------------------------|
| `cases.added` | Subscribers refresh table; phantom row visible if pre-commit publish |
| `cases.updated` | Same |
| `cases.restored` | Same |
| `cases.soft_deleted` | Same |
| `import.completed` | Solves KNOWN LIMITATION; subscribers act on committed inserts |
| `dead_letter.added` | Persistence committed before subscribers see entry |
| `dead_letter.delivered` | Persistence remove committed before subscribers see removal |
| `settings.changed` | Per Configuration future §16; consumers refresh on committed change |
| `token.rotated` | Per Configuration future §11; consumers refresh on committed rotation |
| `cache.invalidation_requested` | Per Configuration future §22 |
| `backup.created` | Backup file integrity confirmed before notify |
| `deletions.purged` | Phase A commit before publish (per §14.5) |

### 6.4 Which events publish immediately

| Event | Reason for immediate publish |
|-------|------------------------------|
| `import.failed` | No commit happened |
| `import.cancelled` | No commit |
| `notification.dispatched` | Side effect, no DB state |
| `notification.failed` | No DB state |
| `dead_letter.retry_scheduled` | In-memory scheduling |
| `dead_letter.expired` | Transition is reflected in persistence remove (which is its own commit) |
| `dead_letter.overflow` | Diagnostic |
| `cycle.completed` | Diagnostic |
| `midnight_reset.requested` | Trigger event, no DB state at publish time |
| `heartbeat.triggered` | Trigger event |
| `backup.failed` | No commit |
| `audit_log.failure` | Diagnostic (Semantic A — Database BUG-06 audit-write threshold; Database publishes; included here for cross-reference, NOT published from Services contexts) |
| `maintenance.orphan_reconciliation_failed` | Diagnostic (Semantic B — Services Phase C orphan reconciliation; Services/MaintenanceService publishes; canonical per Cross-Cutting §6.1 Batch 19F semantic split) |
| `db.health_degraded` | Diagnostic |
| `job.*` (started/completed/failed/cancelled) | Diagnostic |
| `circuit_breaker.*` | Diagnostic from Reliability primitive |

### 6.5 What happens on rollback

**Database transaction context manager** auto-rolls-back on exception:
```
try:
    with txn:
        ...
        raise SomeError()
    # Never reached
except SomeError:
    # ROLLBACK already happened
    # Eventing's after-commit callback NOT invoked → event never fires (correct)
```

### 6.6 What happens if event publish fails after commit

Per Cross-Cutting Primitives §7.5:
- Database commit succeeded → business state durable.
- Event delivery failure observed but NOT a rollback condition.
- Eventing logs `EVENTING_PUBLISH_AFTER_COMMIT_FAILED` (ERROR level).
- Eventing does NOT retry by default.
- Subscriber-side observability is the recovery path.

### 6.7 No caller-publishes

**Forbidden patterns**:
- ❌ `result = service.commit_import(report); event_bus.publish('import_completed', ...)` — caller MUST NOT publish.
- ❌ Any publication of `cases.*` / `import.*` / `dead_letter.*` outside the Application Service that owns the use case.

**Required pattern**: Application Service publishes via `publish_after_commit` inside its transaction context.

### 6.8 No pre-commit state events

**Forbidden patterns**:
- ❌ Publishing CASES_ADDED before `txn.insert_case` completes.
- ❌ Publishing IMPORT_COMPLETED before COMMIT.
- ❌ Publishing DEAD_LETTER_ADDED before persistence commit.

Eventing primitive enforces via descriptor `after_commit_required=True` flag + static check + runtime `EventOrderingError`.

### 6.9 Settings.changed as consumer / dependency

**Direction**: Configuration publishes `settings.changed` (Configuration future §16). Services SUBSCRIBES to invalidate PolicyProvider cache:

```
class SettingsAwarePolicyProvider:
    def __init__(self, config_store, event_subscriber):
        ...
        self._subscriptions = [
            event_subscriber.subscribe(SETTINGS_CHANGED_DESCRIPTOR, self._on_settings_changed),
        ]
    
    def _on_settings_changed(self, event):
        # Invalidate cached policies; next get_X(scope) call returns fresh
        self._invalidate_cache(event.payload.setting_keys)
```

**No direct config_store cache invalidation from Services** — Configuration owns the change source.

### 6.10 Services does NOT implement Eventing

**Confirmed (per Cross-Cutting Primitives §22.1)**:
- Services consumes `EventPublisher` + `EventSubscriber` Protocols injected at boot.
- Services does NOT implement EventBus, descriptor registry, or marshaller.
- Backing implementation may be current `event_bus.py` wrapped via adapter (Cross-Cutting §22.8).

### 6.11 Acceptance for transaction + event-after-commit

- [ ] **Test**: simulated rollback ⇒ registered after-commit events DO NOT fire.
- [ ] **Test**: simulated commit success ⇒ events fire exactly once.
- [ ] **Test**: simulated event delivery failure post-commit ⇒ ERROR logged; business state stays committed.
- [ ] **Static check**: zero `event_publisher.publish(event)` calls for descriptors with `after_commit_required=True`.
- [ ] **Static check**: zero caller-publishes of `cases.*` / `import.*` / `dead_letter.*` events outside the owning Application Service.
- [ ] **Test**: PolicyProvider receives SETTINGS_CHANGED event ⇒ next get_X(scope) returns fresh generation.

---

## 7. Repository / Database Boundary Blueprint

### 7.1 Repository interfaces consumed (Protocols defined in `services/contracts/repositories.py`)

#### CasesRepository

```
class CasesRepository(Protocol):
    # Read methods (raw rows; NO computed fields)
    def find(self, filter, scope) → tuple[CaseRow, ...]: ...
    def find_due_for_check(self, scope, current_date) → tuple[CaseRow, ...]: ...
    def get_by_id(self, case_id, scope=None) → CaseRow | None: ...
    def find_duplicate_by_key(self, dedup_key, scope) → CaseRow | None: ...
    def get_all_ids_including_tombstoned(self) → tuple[int, ...]: ...
    
    # Write methods (transactional)
    def transaction(self, scope) → ContextManager[CasesTransactionContext]: ...
    def atomic_import_transaction(self, scope, expected_generation) → ContextManager[ImportTransactionContext]: ...
    def purge_transaction(self) → ContextManager[PurgeTransactionContext]: ...
    
    # Notification-specific
    def mark_notified_batch(self, case_ids, current_date) → MarkNotifiedResult: ...
    def atomic_reset_notified(self) → ResetResult: ...  # called by Lifecycle main-thread, NOT Service direct
```

#### CasesTransactionContext

```
class CasesTransactionContext(Protocol):
    def insert_case(self, fields) → tuple[int, int]: ...  # (case_id, version) — F-22 preserved
    def update_case(self, case_id, fields, expected_version) → int: ...  # returns new version; raises VersionConflictError
    def soft_delete_case(self, case_id, expected_version) → DeleteResult: ...
    def restore_case(self, case_id) → RestoreResult: ...
    # Canonical write_audit / write_audit_diff signatures (Batch 12 / Batch 8 / Batch 2 alignment):
    # audit_ctx carries actor, actor_kind, ip, scope, correlation_id, request_id (per Configuration §6.4.2).
    # Database fail-closes if audit_ctx is missing (MissingAuditContextError per Database §12.1.8).
    # Earlier draft signatures (operation, actor, scope, target_id, snapshot) are REMOVED.
    def write_audit(self, audit_ctx: AuditContext, target_id, snapshot) → None: ...
    def write_audit_diff(self, audit_ctx: AuditContext, target_id, old, new) → None: ...
    def commit_hook(self) → CommitHook: ...
    def register_after_commit(self, callback) → None: ...
```

#### ImportTransactionContext

```
class ImportTransactionContext(Protocol):
    def insert_batch(self, rows, on_duplicate) → tuple[int, int, int]: ...  # (inserted, skipped, statuses_added)
    def update_batch(self, rows, on_duplicate) → tuple[int, int]: ...  # (updated, skipped) — F-018 tombstone race in SQL
    # Canonical write_audit signature (Batch 12 / Batch 8 alignment):
    # audit_ctx carries actor / actor_kind / ip / scope / correlation_id / request_id (Configuration §6.4.2).
    # `scope` parameter retained per ImportApplicationService canonical use (line 814-820) for explicit metadata routing.
    # Earlier draft signature (operation, actor, scope, metadata) is REMOVED.
    def write_audit(self, audit_ctx: AuditContext, scope, metadata) → None: ...
    def commit_hook(self) → CommitHook: ...
    # Generation guard verified by Database at transaction start; raises StaleSnapshotError on mismatch
```

#### PurgeTransactionContext

```
class PurgeTransactionContext(Protocol):
    def purge_old_deletions(self, retention_days) → tuple[int, ...]: ...  # returns purged_ids
    def commit_hook(self) → CommitHook: ...
# Atomic for DB rows ONLY. Filesystem deletion NOT part of this context.
```

#### ColumnMetaRepository

```
class ColumnMetaRepository(Protocol):
    def snapshot(self, scope) → ColumnMetaSnapshot: ...  # F-017 atomic snapshot (mapping + generation)
    def get_essential_mapping_with_generation(self, scope) → tuple[Mapping, int]: ...
    def get_column_for_role_safe(self, role, scope) → str: ...  # F-008 fallback owned by Repository
    def update_column_type(self, col_name, type, scope) → None: ...  # H-6 / IW-01 deferred update
    def refresh_cache(self, scope) → None: ...
```

#### HistoryRepository

```
class HistoryRepository(Protocol):
    def cleanup_old_records(self, retention_days) → int: ...
    # log_notification + log_action moved to AuditWriter contract per Manifest §4.1 split
```

#### DeadLetterRepository

```
class DeadLetterRepository(Protocol):
    def add(self, entry: DeadLetterEntry) → None: ...
    def remove(self, case_ids) → int: ...  # CLI-06 confirmed-only removal
    def clear_all(self) → int: ...
    def list_eligible(self, now, limit) → tuple[DeadLetterEntry, ...]: ...
    def count(self) → int: ...
    def inspect_all(self) → tuple[DeadLetterEntry, ...]: ...
```

#### AuditWriter

```
class AuditWriter(Protocol):
    def write_with_operation(self, operation, actor, scope, target_id, snapshot) → None: ...
    def write_diff(self, operation, actor, scope, target_id, old, new) → None: ...
    def write_notification_action(self, case_id, action, actor) → None: ...
# Per Manifest §4.1 split: Database stores rows; Logging owns observability semantics.
```

#### BackupService (Database-owned contract)

```
class BackupService(Protocol):
    def create_backup(self, stamp, retention_count) → BackupResult: ...  # R3-5 + F-015 + F-003 + F-38 owned here
    def create_pre_import_backup(self, scope) → str: ...  # raises BackupRequiredError if both layers fail
    def copy_to_secondary(self, primary_path) → str | None: ...  # R4-14
    def cleanup_old_backups(self, retention_count) → int: ...
```

#### OptimizeService (Database-owned)

```
class OptimizeService(Protocol):
    def optimize_database(self) → OptimizeResult: ...  # PRAGMA optimize / VACUUM
```

#### DiskUsageService (Database-owned)

```
class DiskUsageService(Protocol):
    def check_disk_usage(self) → DiskUsageReport: ...  # error.md #28 thresholds
```

### 7.2 Transaction context conventions

- Always `with` block.
- Always specify scope where applicable.
- Always pass IdentityContext to Service method (Service uses for audit + scope resolution).
- Always use `commit_hook()` for after-commit event publication.
- NEVER manually `BEGIN` / `COMMIT` / `ROLLBACK`.
- NEVER nest transaction contexts (Database contract enforces; nested would be ambiguous).

### 7.3 Audit writer contract

Audit writes are part of the transaction (atomic with business operation). Per Manifest §4.1:
- Database stores audit rows.
- Logging owns observability semantics (subscribes to BOTH `audit_log.failure` event — Semantic A, Database BUG-06 audit-write threshold — AND `maintenance.orphan_reconciliation_failed` event — Semantic B, Services Phase C orphan reconciliation; canonical per Cross-Cutting §6.1 Batch 19F semantic split). Each subscription has a SEPARATE handler appropriate to its semantic.
- Services composes audit context (operation + actor + scope + snapshot) and requests via transaction.

### 7.4 Backup contract

Per §6.5 + §7.1 BackupService Protocol:
- Service requests via `database_backup_service.create_backup(stamp=clock.utc_filename_stamp(), retention=policy.backup_retention_count)`.
- Database owns mechanics (R3-5 WAL contract, F-015 timeout, F-003 close, F-38 fallback).

### 7.5 Mark-notified contract

Per §7.1 CasesRepository.mark_notified_batch:
- F-011 BL atomicity owned by Repository (all-or-nothing semantic).
- Service calls; trusts contract; never reproduces SQL.

### 7.6 Dead-letter repository contract

Per §7.1 DeadLetterRepository:
- DeadLetterService consumes; never raw SQL.
- LGC-01 serialization owned by Repository.
- CLI-06 confirmed-only removal preserved by `remove(case_ids)`.

### 7.7 Import transaction contract

Per §7.1 ImportTransactionContext:
- Generation guard verified by Database at start of transaction.
- F-018 tombstone race protection in Repository SQL.
- F-013 frozen column order in Repository.
- ME-4 re-SELECT after INSERT OR IGNORE in Repository.

### 7.8 Purge transaction contract

Per §7.1 PurgeTransactionContext:
- Atomic for DB rows ONLY.
- Filesystem deletion handled by Services through FileService OUTSIDE the transaction (per §14.5 corrected).

### 7.9 Search / list / read contracts

Per §7.1 CasesRepository.find / get_by_id / find_due_for_check:
- Returns raw rows; NO computed fields.
- Computed fields (status, days_remaining) added by Services via BL composition.

### 7.10 No SQL in Services

Forbidden:
- ❌ `import sqlite3`.
- ❌ `from modules import database; conn = database.get_connection()`.
- ❌ `conn.execute("SELECT ...")` / `conn.execute("INSERT ...")`.
- ❌ Raw connection/cursor exposure.
- ❌ `BEGIN IMMEDIATE` / `COMMIT` / `ROLLBACK` strings.

### 7.11 No `database.get_connection`

Single Database engine accessor. Repository contract is the ONLY way Services interact with persistence.

### 7.12 Acceptance for repository / database boundary

- [ ] **Static check**: zero `import sqlite3` in Services modules.
- [ ] **Static check**: zero `database.get_connection()` in Services.
- [ ] **Static check**: zero raw SQL strings in Services.
- [ ] **Static check**: zero `from modules.cases_db import _*` private imports.
- [ ] **Test**: each Application Service mocks Repository contract; verifies expected calls.
- [ ] **Test**: Repository returns raw rows; Service performs all enrichment via BL.
- [ ] **Test**: transaction context manager rollback on exception.
- [ ] **Test**: commit_hook callback invoked after successful commit (mock Database verifies).

---

## 8. Business Logic Boundary Blueprint

### 8.1 BL functions consumed by Services

**Imported as module functions** (NOT classes — BL is functional per BL future §3):

```
from business_logic.deadlines import classify
from business_logic.notifications import decide_notification
from business_logic.dates import parse_date
from business_logic.import_validation import validate_case_row
from business_logic.deduplication import compute_dedup_key
from business_logic.status_rules import classify_status  # if exposed by BL
from business_logic.dead_letter_rules import classify_dead_letter
```

### 8.2 Conceptual signatures (per BL future blueprint §7-§14)

| Function | Input | Output |
|----------|-------|--------|
| `classify(input: CaseDeadlineInput)` | `CaseDeadlineInput(is_na, deadline_date, current_date, policy)` | `DeadlineStatusResult(status, days_remaining, consistency_warning)` |
| `decide_notification(input: NotificationDecisionInput)` | `NotificationDecisionInput(case, status_result, policy, cycle_context)` | `NotificationDecision(should_notify, reason_code, dedup_key)` |
| `parse_date(value, policy: DatePolicy)` | raw string + DatePolicy | `ParseResult(success, date, error_code)` |
| `validate_case_row(row, mapping, policy: ValidationPolicy)` | parsed row + mapping + policy | `ValidationResult(normalized_row, errors, warnings, fixable_items)` |
| `compute_dedup_key(input: DedupInput)` | row + mapping | `DedupKey(scope, hash, fields)` |
| `classify_dead_letter(input: DeadLetterDecisionInput)` | failure context | `DeadLetterDisposition(action: DeadLetterDispositionAction, next_attempt_after, reason_code)` (canonical per BL Blueprint §14.4 — renamed from `DeadLetterDecision` per Batch 6 / RCG-005 / F-023) |

### 8.3 Typed inputs

Every BL function accepts a frozen dataclass input. Services constructs inputs from:
- Repository rows (raw fields).
- PolicyProvider (typed policies).
- ClockProvider (current_date / now).
- IdentityContext (NEVER passed to BL — BL is pure; Services owns audit context).

### 8.4 Typed outputs

Every BL function returns a typed result. Services interprets:
- `DeadlineStatusResult.status` → drives display + downstream classification.
- `NotificationDecision.should_notify` → drives mark + dispatch.
- `NotificationDecision.reason_code` → audit context.
- `ValidationResult.errors` / `warnings` / `fixable_items` → import wizard surface.
- `DedupKey` → Repository duplicate query.
- `DeadLetterDisposition.action` → `RETRY_REQUESTED` (Services calls `dead_letter_service.enqueue`) / `LOG_ONLY` (Services logs + no queue mutation) / `GIVE_UP` (Services calls `dead_letter_service.expire`) per BL Blueprint §14.5.

### 8.5 No duplicated rules

**Forbidden in Services**:
- ❌ Re-implementing deadline classification (use BL.classify).
- ❌ Re-implementing notification eligibility (use BL.decide_notification).
- ❌ Parsing dates inline (use BL.parse_date with DatePolicy).
- ❌ Computing dedup keys inline (use BL.compute_dedup_key).
- ❌ Re-implementing import validation (use BL.validate_case_row).
- ❌ Re-implementing dead-letter classification (use BL.classify_dead_letter).
- ❌ Status name validation (use BL.validate_status if exposed).

### 8.6 No date parsing in Services

All date parsing → BL.parse_date. Services receives `date` objects from Repository / Configuration.

### 8.7 No classification in Services

All classification → BL functions. Services orchestrates; never decides.

### 8.8 No notification decision in Services

`should_notify` decided ONLY by `BL.decide_notification`. Service uses result to drive mark + dispatch.

### 8.9 No validation in Services

All input validation → BL.validate_case_row (single-source per BL future §11). Services rejects when BL says reject; orchestrates wizard flow on fixable_items.

### 8.10 BL functions called for ImportApplicationService

Per §5.4 orchestration:
- `validate_case_row` per parsed row.
- `compute_dedup_key` per validated row.

### 8.11 BL functions called for NotificationCycleService

Per §5.5 orchestration:
- `classify` per eligible case.
- `decide_notification` per classified case.
- `classify_dead_letter` per dispatch / mark failure.

### 8.12 BL functions called for CaseQueryService

Per §5.3 orchestration:
- `classify` per row for status enrichment.

### 8.13 BL functions called for CaseApplicationService

Per §5.2 orchestration:
- `validate_case_row` for create / update validation (CLI-07 auto-clear inside BL).

### 8.14 BL functions NOT called by Services (for awareness)

Per BL future §3: BL has zero state, zero I/O, zero side effects. Services calls pure functions; never BL classes / BL globals (none exist).

### 8.15 ClockProvider injection

Per BL future §16:
- `ClockProvider` Protocol defined in BL package (`business_logic.clock`).
- Application Services receive concrete implementation via injection.
- `clock.today()` and `clock.now()` and `clock.utc_filename_stamp()` consumed.

### 8.16 Acceptance for BL boundary

- [ ] **Static check**: zero rule logic in Services that duplicates BL function names (CI tool greps for classify-deadline / decide-notification / parse-date / validate-case-row / compute-dedup-key / classify-dead-letter patterns in Services bodies).
- [ ] **Static check**: BL has zero `from modules.database` imports (BL never reads Repository).
- [ ] **Test**: each Application Service mocks BL; verifies BL called with correct typed input.
- [ ] **Test**: changing BL rule (mock returns different decision) → Service result reflects without code change.
- [ ] **Test**: BL.classify called per case in NotificationCycleService.run_cycle.
- [ ] **Test**: BL.validate_case_row called per row in ImportApplicationService.analyze_import.

---

## 9. Configuration / Policy / Identity Boundary Blueprint

### 9.1 SettingsAwarePolicyProvider

**Location**: `services/policies/policy_provider.py`.

**Construction at boot** (Lifecycle):
```
policy_provider = SettingsAwarePolicyProvider(
    config_store=config_store,  # injected from Configuration future
    event_subscriber=event_subscriber,  # to invalidate cache on settings.changed
)
```

**Public API** (per Architecture §6.7):
- `get_threshold_policy(scope) → ThresholdPolicy`
- `get_notification_policy(scope) → NotificationPolicy`
- `get_validation_policy(scope) → ValidationPolicy`
- `get_import_policy(scope) → ImportPolicy`
- `get_retention_policy(scope) → RetentionPolicy`

### 9.2 Typed policies (frozen DTOs in `services/policies/policy_models.py`)

```
@dataclass(frozen=True)
class ThresholdPolicy:
    alert_days: int
    danger_days: int
    generation: int

@dataclass(frozen=True)
class NotificationPolicy:
    notify_expired: bool
    repeat_notifications: bool
    quiet_hours_start: time | None
    quiet_hours_end: time | None
    generation: int

@dataclass(frozen=True)
class ValidationPolicy:
    date_format: str  # 'DD/MM/YYYY' (per BL future)
    deadline_required: bool
    generation: int

@dataclass(frozen=True)
class ImportPolicy:
    batch_size: int
    max_rows: int
    memory_budget_mb: int
    generation: int

@dataclass(frozen=True)
class RetentionPolicy:
    soft_delete_days: int
    history_days: int
    backup_retention_count: int
    staging_max_age_seconds: int
    generation: int
```

### 9.3 Policy generation

Each policy carries `generation: int`. Services compares for stale-detection:
- Capture generation at start of operation.
- After operation, fresh `get_X(scope)` returns new generation if Configuration changed.
- BL functions do NOT read generation (they use whatever policy is passed).

### 9.4 No raw settings reads in Services

**Forbidden**:
- ❌ `from utils import app_config` in Services modules.
- ❌ `from utils import settings_db` in Services.
- ❌ `from utils import setting_keys` in Services.
- ❌ `from utils import local_settings` in Services.
- ❌ `from utils import secret_store` in Services.

**Required**: PolicyProvider is the ONLY surface for Service config consumption.

### 9.5 IdentityContext (canonical — Batch 8 / Batch 7 alignment)

**Ownership**: `IdentityContext` is owned by Configuration & Identity (per Configuration Architecture §6.4 + §7.4 + Blueprint §8 — Batch 7 canonical). Services consumes the typed dataclass via injection; Services does NOT redeclare the type.

**Canonical shape** (re-stated from Configuration Blueprint §8.1 for cross-reference — single source of truth = Configuration):
```
IdentityContext (frozen Pydantic BaseModel — Configuration-owned):
    actor: str                  # required, sanitized, 1-256 chars (canonical name; renamed from prior `user`)
    actor_kind: ActorKind        # USER | SYSTEM | SCHEDULER | RPC_CALLER | API_TOKEN
    scope: str                   # required, validated against RoleProfile.allowed_scopes
    ip: str | None               # IPv4/IPv6 string for RPC, None for SYSTEM/local
    request_id: str              # required (RPC request id; SYSTEM jobs use 'system:<job-name>:<run-id>')
    correlation_id: str          # required (cross-process tracing id)
    role: Role
    token_id: str | None
    source: IdentitySource | None = None
```

`ActorKind` and `IdentitySource` enums are also Configuration-owned (per Configuration Blueprint §8.1).

**SYSTEM context construction** (canonical per Configuration Blueprint §8.5 — Lifecycle constructs at job invocation):
```
identity_ctx = IdentityContext(
    actor='SYSTEM',
    actor_kind=ActorKind.SCHEDULER,             # or ActorKind.SYSTEM / ActorKind.MAINTENANCE per job
    scope=resolved_scope,
    ip=None,
    request_id=f'system:{job_name}:{run_id}',
    correlation_id=f'system:{job_name}:{run_id}',
    role=current_role,
    token_id=None,
    source=IdentitySource.scheduler,             # or IdentitySource.system
)
```

`request_id` and `correlation_id` for SYSTEM jobs are deterministic strings of form `system:<job-name>:<run-id>` (per Configuration Blueprint §8.5). They satisfy the "non-empty required" validation rule and integrate into Logging correlation.

### 9.6 SYSTEM context (canonical — Batch 8 alignment)

- Used by every internal job (per Architecture §7.5).
- Lifecycle constructs identity at job invocation (per §9.5 above + Configuration Blueprint §8.5); JobRegistry passes the constructed `IdentityContext` to the callable.
- Audit rows for SYSTEM operations have `actor='SYSTEM'` and `actor_kind=ActorKind.SCHEDULER` (or `SYSTEM` / `MAINTENANCE`); the `actor_kind` field disambiguates SYSTEM-vs-USER actors in audit reports per Configuration §6.4.2 + Database §12.1.8.
- Application Services derive `AuditContext` from the explicit `IdentityContext` via `AuditContext.from_identity(identity_ctx, operation=...)` — the only canonical constructor (per Configuration §8a.4 / Database §6.5 / §12.1.8).
- ZERO scope leakage from UI session into background job.
- ZERO ContextVar reads as authority — identity flows by explicit parameter.

**Forbidden under future**:
- ❌ Services redeclaring `IdentityContext` as a Services-owned type (it is Configuration-owned).
- ❌ `IdentityContext(user=...)` — canonical field is `actor` per Configuration §6.4.1 + Batch 7.
- ❌ `audit_ctx.user` field access — canonical field is `audit_ctx.actor`.
- ❌ `AuditContext.from_communication_context(...)` / `AuditContext.from_context_var(...)` — FORBIDDEN constructors per Configuration §8a.5 / Database §12.1.8.
- ❌ Reading ContextVars (`current_user.get()` / `current_ip.get()` / `_current_scope_cv.get()`) for audit / scope / authorization in Services modules.

### 9.7 Per-scope policies

Per F-005 / F-006 preserved:
- Service resolves scope from input or context.
- PolicyProvider returns scope-specific policy.
- BL functions receive scope-resolved policy.

### 9.8 Role-restricted jobs (per Architecture §7.4)

JobDescriptor declares `role_restriction`. SchedulerPort adapter consults Configuration to determine role at boot; skips registration for jobs not allowed.

**Configuration consumed** (read-only at boot via ConfigStore contract):
- `role: 'server' | 'client' | 'standalone'`.

### 9.9 Stale policy behavior

If policy generation changes mid-operation:
- Current operation completes with snapshot.
- Next operation fetches fresh.
- NO mid-operation reload (avoids inconsistency).

### 9.10 Config change behavior

`SETTINGS_CHANGED` event subscribed by PolicyProvider:
```
def _on_settings_changed(self, event):
    keys = event.payload.setting_keys
    self._invalidate_cache(keys)
    # Next get_X(scope) call returns fresh snapshot with new generation
```

### 9.11 No active-scope hidden global

Per Architecture §16.6 + Manifest §4.12 split:
- Services NEVER calls `app_state.get_active_scope()`.
- Scope passed explicitly via IdentityContext.scope or input.scope.
- Internal jobs use `SYSTEM_CONTEXT.scope = None`.

### 9.12 Configuration cross-process propagation

Per Configuration future §22:
- `SETTINGS_CHANGED` event needs cross-process delivery (declared `cross_process=True` per Cross-Cutting §6.2).
- Until Communication/future implements transport, falls back to legacy `change_listener` polling (in client mode).
- In single-process mode, in-process propagation works immediately.

### 9.13 Acceptance for configuration boundary

- [ ] **Static check**: zero `from utils import app_config|settings_db|setting_keys|local_settings|secret_store` in Services modules.
- [ ] **Test**: PolicyProvider returns frozen dataclass with generation.
- [ ] **Test**: settings change → SETTINGS_CHANGED event → PolicyProvider invalidates cache → next call returns fresh generation.
- [ ] **Test**: every Application Service method has IdentityContext parameter.
- [ ] **Test**: internal job ⇒ audit row has actor='SYSTEM' (NOT real user).
- [ ] **Test**: scope passed explicitly per call (NOT inherited from active_scope global).
- [ ] **Static check**: zero `app_state.get_active_scope()` in Services modules.

---

## 10. SchedulerPort and JobRegistry Blueprint

### 10.1 SchedulerPort conceptual API

**Location**: `services/jobs/scheduler_port.py`.

```
class SchedulerPort(Protocol):
    def register_job(self, job: JobDescriptor) → None: ...
    def start(self) → None: ...
    def stop(self, timeout_seconds: float) → ShutdownReport: ...
    def pause_job(self, job_id) → None: ...
    def resume_job(self, job_id) → None: ...
    def trigger_now(self, job_id) → None: ...
    def list_jobs(self) → tuple[JobStatus, ...]: ...
```

### 10.2 JobRegistry structure

**Location**: `services/jobs/job_registry.py`.

```
class JobRegistry:
    def register(self, descriptor: JobDescriptor) → None: ...
    def get(self, job_id: str) → JobDescriptor: ...
    def list_all(self) → tuple[JobDescriptor, ...]: ...
    def list_for_role(self, role: str) → tuple[JobDescriptor, ...]: ...
    def load_default_jobs(self) → None: ...  # called at boot, registers initial topology
```

### 10.3 JobDescriptor fields (frozen DTO)

```
@dataclass(frozen=True)
class JobDescriptor:
    job_id: str                                 # canonical
    trigger: JobTrigger                         # IntervalTrigger / CronTrigger / OneShotTrigger
    callable_ref: str                           # importable path 'services.application.maintenance_service:run_auto_backup'
    role_restriction: RoleRestriction
    identity_source: IdentitySource             # SYSTEM | NONE
    overlap_policy: OverlapPolicy               # SKIP | QUEUE | SERIALIZE
    retry_policy_name: str                      # policy registry name
    timeout_policy_name: str | None
    misfire_grace_seconds: int = 300            # F-019 minimum
    max_instances: int = 1
    coalesce: bool = True
    supports_cancellation: bool = True
    description: str = ''

class RoleRestriction(Enum):
    ANY = 'any'
    SERVER_ONLY = 'server_only'
    STANDALONE_ONLY = 'standalone_only'
    SERVER_OR_STANDALONE = 'server_or_standalone'
    CLIENT_FORBIDDEN = 'client_forbidden'

class IdentitySource(Enum):
    SYSTEM = 'system'
    NONE = 'none'

class OverlapPolicy(Enum):
    SKIP = 'skip'
    QUEUE = 'queue'
    SERIALIZE = 'serialize'

@dataclass(frozen=True)
class IntervalTrigger:
    interval_seconds: int

@dataclass(frozen=True)
class CronTrigger:
    expression: str
    localzone: bool = True  # CLI-15 explicit localzone preserved

@dataclass(frozen=True)
class OneShotTrigger:
    fire_at: datetime
    dedup_key: str | None = None  # NOTIFY_STARTUP per-day dedup
```

### 10.4 Initial job descriptors (declarative entries — replaces scheduler.py hardcoded 9-job topology)

| job_id | Trigger | Callable | Role | Identity | Overlap | Retry policy |
|--------|---------|----------|------|----------|---------|--------------|
| `check_cycle` | IntervalTrigger(CHECK_INTERVAL min) | `services.application.notification_cycle_service:run_cycle` | SERVER_OR_STANDALONE | SYSTEM | SKIP | NO_RETRY (cycle uses internal breaker; no scheduler retry) |
| `midnight_reset` | CronTrigger('0 5 0 * * *', localzone=True) | `services.application.notification_cycle_service:reset_daily` | SERVER_OR_STANDALONE | SYSTEM | SKIP | NO_RETRY |
| `notify_startup` | OneShotTrigger(boot+30s, dedup_key='notify_startup_per_day') | `services.application.notification_cycle_service:startup_notification` | SERVER_OR_STANDALONE | SYSTEM | SKIP | NO_RETRY |
| `auto_backup` | IntervalTrigger(6h) | `services.application.maintenance_service:run_auto_backup` | SERVER_OR_STANDALONE | SYSTEM | SKIP | BACKUP_RETRY (per Cross-Cutting §12.1) |
| `db_optimize` | IntervalTrigger(7d) | `services.application.maintenance_service:run_db_optimize` | SERVER_OR_STANDALONE | SYSTEM | SKIP | NO_RETRY |
| `history_cleanup` | IntervalTrigger(24h) | `services.application.maintenance_service:run_history_cleanup` | SERVER_OR_STANDALONE | SYSTEM | SKIP | NO_RETRY |
| `purge_deletions` | IntervalTrigger(24h) | `services.application.maintenance_service:run_purge_deletions` | SERVER_OR_STANDALONE | SYSTEM | SKIP | NO_RETRY |
| `disk_usage_check` | IntervalTrigger(24h) | `services.application.maintenance_service:run_disk_usage_check` | SERVER_OR_STANDALONE | SYSTEM | SKIP | NO_RETRY |
| `change_log_heartbeat` | IntervalTrigger(5min) | `services.application.maintenance_service:run_change_log_heartbeat` | SERVER_ONLY | SYSTEM | SKIP | NO_RETRY |
| `staging_cleanup` | IntervalTrigger(24h) | `services.application.maintenance_service:run_staging_cleanup` | SERVER_OR_STANDALONE | SYSTEM | SKIP | NO_RETRY |
| `health_check` | IntervalTrigger(60min) | `services.application.maintenance_service:run_health_check` | SERVER_OR_STANDALONE | SYSTEM | SKIP | NO_RETRY |

### 10.5 SYSTEM IdentityContext propagation

JobRunner invokes:
```
def invoke_job(descriptor: JobDescriptor):
    if descriptor.identity_source == IdentitySource.SYSTEM:
        context = SYSTEM_CONTEXT
    else:
        context = None  # explicit NONE — rare
    callable_obj = import_callable(descriptor.callable_ref)
    return callable_obj(context=context)
```

### 10.6 Overlap policy enforcement

SchedulerPort adapter enforces per-job:
- `SKIP`: previous instance running → skip this trigger (preserves Batch 07 / Snake.md 6.9).
- `QUEUE`: queue trigger for after current finishes (rarely needed).
- `SERIALIZE`: serial via lock (F-31 lock snapshot pattern preserved at adapter level).

### 10.7 Retry policy

Each JobDescriptor declares `retry_policy_name` from registry. Adapter wraps invocation via Reliability primitive's `RetryExecutor.execute(...)`.

For `check_cycle`: NO_RETRY (cycle has its own breaker — different mechanism). For `auto_backup`: BACKUP_RETRY (1 attempt; next tick is implicit retry).

### 10.8 Timeout policy

Each JobDescriptor optionally declares `timeout_policy_name`. Adapter applies via Reliability TimeoutPolicy.

### 10.9 Cancellation token

Adapter constructs `CancelToken` per invocation. JobDescriptor `supports_cancellation: bool = True` default. Long-running jobs accept and check token.

On `SchedulerPort.stop()`: signal cancellation to all running jobs; wait bounded.

### 10.10 Progress reporting

JobRunner provides `ProgressCallback` for jobs that report progress (e.g., import). Default: no-op callback.

### 10.11 Job status

`SchedulerPort.list_jobs() → tuple[JobStatus, ...]` returns:
```
@dataclass(frozen=True)
class JobStatus:
    job_id: str
    next_run_time: datetime | None
    is_paused: bool
    is_running: bool
    last_result: JobLastResult | None
```

### 10.12 Manual trigger

`SchedulerPort.trigger_now(job_id)` invokes the job out-of-band with same idempotency / overlap protection.

### 10.13 Start / stop hooks for Lifecycle

Lifecycle invokes:
- Boot: `scheduler.register_job(...)` per registry entry → `scheduler.start()`.
- Shutdown: `scheduler.stop(timeout_seconds=10)`.

Per Architecture §22.4: bounded drain default 10s.

### 10.14 APScheduler adapter

**Location**: `services/jobs/scheduler_adapter_apscheduler.py`.

ONLY allowed `from apscheduler` import in Services. Wraps APScheduler BackgroundScheduler:
- F-31 lock snapshot pattern preserved at adapter level.
- F-31b refuse re-init while running.
- CLI-18 replace lock on init.
- daemon=True + max_instances=1.
- Sentry forwarding (Batch 07 / Snake.md 6.7).
- EVENT_JOB_MISSED listener with `SCHEDULER_RESCHEDULE_RETRY` policy (5 + 1/hour decay).

### 10.15 In-memory test adapter

**Location**: `services/jobs/scheduler_adapter_in_memory.py`.

For tests:
- Stores registered jobs in dict.
- `trigger_now(job_id)` invokes synchronously.
- Deterministic; no real scheduling.

### 10.16 Acceptance for scheduler / jobs

- [ ] **Static check**: zero `from apscheduler` outside `scheduler_adapter_apscheduler.py`.
- [ ] **Static check**: zero hardcoded job topology in scheduler adapter (uses JobRegistry).
- [ ] **Test**: registry round-trip — register → list → trigger → execute → result.
- [ ] **Test**: client mode boot → CLIENT_FORBIDDEN jobs not registered.
- [ ] **Test**: SYSTEM IdentityContext propagated to every job callable.
- [ ] **Test**: overlap SKIP policy enforced (concurrent triggers → second skipped).
- [ ] **Test**: cancellation token honored by every long-running job.
- [ ] **Test**: bounded drain within shutdown timeout.
- [ ] **Test**: adapter swap (APScheduler → in-memory) → all jobs invoke correctly via SchedulerPort.
- [ ] **Test**: F-31 lock snapshot preserved at adapter (re-init while running refused).
- [ ] **Test**: EVENT_JOB_MISSED → reschedule with budget + decay.

---

## 11. Worker / Cancellation / Progress Blueprint

### 11.1 WorkerPool boundary

**Location**: `services/workers/worker_pool.py`.

```
class WorkerPool(Protocol):
    def submit(self, callable, *args, **kwargs) → WorkerHandle: ...
    def shutdown(self, timeout_seconds: float, drain: bool = True) → ShutdownReport: ...
    def is_shutting_down(self) → bool: ...

class WorkerHandle(Protocol):
    def result(self, timeout: float | None = None) → object: ...
    def cancel(self) → bool: ...
    def done(self) → bool: ...
```

**Default implementation**: `ThreadPoolExecutor` adapter. UI-side may swap to QThreadPool adapter through Eventing's UI marshaller (Eventing primitive owns marshalling; UI adapter is implementation detail).

### 11.2 CancelToken

**Location**: `services/workers/cancellation.py`.

```
class CancelToken(Protocol):
    @property
    def requested(self) → bool: ...
    def request(self) → None: ...
    def reset(self) → None: ...
```

**Concrete implementation**: thread-safe boolean wrapper.

### 11.3 ProgressCallback

**Location**: `services/workers/progress_models.py`.

```
class ProgressCallback(Protocol):
    def report(self, processed: int, total: int) → None: ...
    def report_stage(self, stage: str) → None: ...
```

**Concrete implementations**:
- `NoOpProgress` (default — does nothing).
- `ListAccumulator` (collects updates for tests).
- `EventForwardingProgress` (publishes diagnostic event per update).
- UI implements its own thread-safe wrapper to marshal into UI thread (NOT in Services core).

### 11.4 JobResult

```
@dataclass(frozen=True)
class JobResult:
    job_id: str
    succeeded: bool
    duration_ms: int
    result_value: object | None
    exception_class: str | None
```

### 11.5 JobStatus

Per §10.11 (already defined).

### 11.6 Bounded drain

`WorkerPool.shutdown(timeout_seconds, drain=True)`:
1. Stop accepting new submissions.
2. Signal cancellation to all running tasks (via their CancelToken).
3. Wait up to `timeout_seconds`.
4. After timeout: log WARN per still-running task; daemon thread fallback kills on process exit.

### 11.7 Shutdown behavior

Per Architecture §22.8:
- Lifecycle invokes:
  1. `scheduler.stop(timeout_seconds=10)` — drain jobs.
  2. `worker_pool.shutdown(timeout_seconds=10)` — drain workers.
  3. `dead_letter_service.shutdown()` — flush pending in-memory persistence writes.
  4. Application Services (if needed) — Service-internal cleanup.
- Services declares "stop hooks" via Lifecycle contract; Lifecycle owns ordering.

### 11.8 No force terminate

Per Architecture §22.5 + `feedback_testing_db_shutdown.md`:
- NEVER force-terminate threads (corrupts SQLite WAL).
- Always cooperative cancellation via CancelToken.

### 11.9 Transaction rollback on cancellation

Per Architecture §22.7:
- Cancellation inside transaction context manager → exception propagates out → context manager rollbacks.
- ImportApplicationService.commit_import: cancel mid-batch → CancellationError raised → ROLLBACK → return (0, 0, 0, 0, backup_path).

### 11.10 UI progress adapter boundary

UI implements ProgressCallback that marshals updates into UI thread:
- UI's adapter is NOT in `services/workers/`.
- UI's adapter consumes Services-defined Protocol.
- Services core remains PyQt6-free.

### 11.11 Long-running job cancellation

**Import**: per §5.4 — `cancel: CancelToken` parameter; checked at every batch boundary.

**Export**: per §5 ExportApplicationService — same pattern; partial file deleted on cancel.

**Backup / cleanup**: typically not user-cancelable mid-run; Lifecycle shutdown signals via CancelToken; bounded wait.

### 11.12 Acceptance for worker / cancellation

- [ ] **Test**: WorkerPool.submit → callable runs → result available.
- [ ] **Test**: shutdown signaled mid-task → CancelToken.requested True → callable exits gracefully.
- [ ] **Test**: shutdown(timeout=N) → all tasks drain within N seconds OR WARN logged.
- [ ] **Test**: cancel during long-running import → ROLLBACK + (0,0,0,0).
- [ ] **Test**: long-running task without CancelToken parameter → static check fails OR explicit opt-out documented.
- [ ] **Static check**: zero direct `QThread` / `QTimer.singleShot` / `QMetaObject.invokeMethod` in Services core.
- [ ] **Static check**: zero `thread.daemon = False` for non-Lifecycle-managed threads.
- [ ] **Static check**: zero force-terminate calls (`thread._stop()` / `os._exit`).

---

## 12. Notification Cycle Blueprint

### 12.1 Cycle trigger

Per §5.5 + Architecture §8.1, three sources route through `NotificationCycleService.run_cycle`:
1. Scheduled (JobRegistry `check_cycle` IntervalTrigger).
2. Manual UI trigger (UI calls `service.run_manual_cycle(context)` OR scheduler.trigger_now('check_cycle')).
3. Suspend recovery (CLI-05 catch-up DATE job — preserved as one-shot scheduled trigger added by health_check job).

### 12.2 Cycle lock / overlap

- `NotificationCycleService` owns `_cycle_lock: threading.Lock` (constructor-initialized; F-31 snapshot pattern: lock reference snapshotted locally before acquire).
- Non-blocking `acquire(blocking=False)` (preserves Batch 07 / Snake.md 6.9).
- Failed acquire ⇒ skip immediately (return CycleResult(0, 0, 0, 0)).
- JobDescriptor `overlap_policy=SKIP` provides scheduler-level safety net.

### 12.3 Policy snapshot

```
threshold_policy = self.policy_provider.get_threshold_policy(SYSTEM_SCOPE)
notification_policy = self.policy_provider.get_notification_policy(SYSTEM_SCOPE)
# Captured ONCE at cycle start. Mid-cycle policy changes do NOT affect this run.
```

### 12.4 Current date injection

```
current_date = self.clock.today()
# Captured ONCE. Cross-midnight cycle uses cycle-start date (preserves CLI-08 local-today contract).
```

### 12.5 Eligible case query

```
eligible = self.cases_repository.find_due_for_check(scope=SYSTEM_SCOPE, current_date=current_date)
# Repository owns predicate (e.g., deadline within threshold + not soft-deleted).
```

### 12.6 BL classification

Per §5.5 per-case orchestration step 1:
```
status_result = business_logic.deadlines.classify(
    CaseDeadlineInput(case=case, current_date=current_date, policy=threshold_policy)
)
```

### 12.7 BL notification decision

Per §5.5 step 2:
```
decision = business_logic.notifications.decide_notification(
    NotificationDecisionInput(
        case=case,
        status_result=status_result,
        policy=notification_policy,
        cycle_context=cycle_context,
    )
)
```

### 12.8 Mark-notified ordering

**Mark BEFORE dispatch**. Per §5.5 step 4-5:
- Repository `mark_notified_batch` is atomic (F-011 BL).
- If mark succeeds → proceed to dispatch.
- If mark fails (race / DB unavailable) → BL.classify_dead_letter → enqueue.

### 12.9 Dispatch ordering

After successful mark → `notification_dispatcher.dispatch(NotificationRequest)`. NotificationDispatcher port returns `NotificationDispatchResult(success, delivered_case_ids, failed_case_ids, error)`.

### 12.10 Dead-letter handling

Per §5.5 step 6-7:
- Dispatch raises exception → BL.classify_dead_letter(failure_reason='DISPATCH_FAILED').
- Dispatch returns failed=True → BL.classify_dead_letter(failure_reason=dispatch_result.failure_category).
- BL returns `DeadLetterDisposition`; Services interprets `disposition.action`: `RETRY_REQUESTED` → `DeadLetterService.enqueue`; `GIVE_UP` → `DeadLetterService.expire`; `LOG_ONLY` → log + no queue mutation (canonical per BL Blueprint §14.5).

### 12.11 No double-send

- Mark-notified is the source of truth.
- Mark-notified atomic; only newly-marked ids attempted dispatch.
- Two concurrent cycles cannot both dispatch the same case.
- H-2 dedup: dead-letter batch ids excluded from fresh-eligible loop within same cycle.

### 12.12 EXPIRED behavior (canonical dedup model — Batch 8 / Batch 6 / RCG-006 / F-025 alignment)

Per BL Blueprint §9.7 + §9.11 (canonical 5-step evaluation order):
- BL.decide_notification owns the EXPIRED unlimited rule (audit-pinned 2026-04-19).
- NotificationCycleService does NOT special-case EXPIRED; Services NEVER applies `notified_today` to EXPIRED-with-`policy.notify_expired==True`.

**Three-concept dedup model — Services MUST distinguish**:
1. **Daily-notification dedup** (`input.notified_today: bool` — calendar-day scope) applies to DANGER / WARNING per `policy.repeat_notifications`. **Does NOT** apply to EXPIRED-with-NOTIFY_EXPIRED (audit-pinned unlimited-nag contract; `notified_today=True` MUST NOT suppress EXPIRED).
2. **Same-cycle idempotency** (`cycle_context.added_ids: frozenset[int]` — per-run scope; expires at end-of-cycle) applies UNIFORMLY to ALL cases including EXPIRED. H-2 invariant — prevents double-emission within a single cycle when dead-letter retry path and main loop both surface the same case_id.
3. **Other dedups** (UI duplicate-row prevention; dispatch retry dedup; event idempotency_key) owned outside Services notification logic.

**Decision-table contract for EXPIRED** (per BL Blueprint §9.7):
- `case_status == EXPIRED + policy.notify_expired == True + notified_today == False` → URGENT (`EXPIRED_NAG`).
- `case_status == EXPIRED + policy.notify_expired == True + notified_today == True` → STILL URGENT (`EXPIRED_NAG`); `notified_today` is **ignored** for EXPIRED-with-NOTIFY_EXPIRED. ✅
- `case_status == EXPIRED + policy.notify_expired == True + case.id ∈ cycle_context.added_ids` → SUPPRESSED (`ALREADY_DECIDED_IN_CYCLE`); same-cycle idempotency applies. ✅
- `case_status == EXPIRED + policy.notify_expired == False` → SUPPRESSED (`EXPIRED_SUPPRESSED_BY_POLICY`); `policy.notify_expired==False` short-circuits BEFORE §9.11 cycle dedup.

Tests:
- [ ] EXPIRED + `notify_expired=True` + `notified_today=False` → notified.
- [ ] EXPIRED + `notify_expired=True` + `notified_today=True` → STILL notified (regression guard for daily-dedup-bypass).
- [ ] EXPIRED + `notify_expired=True` + case.id in `added_ids` → SUPPRESSED `ALREADY_DECIDED_IN_CYCLE` (regression guard for same-cycle idempotency applying to EXPIRED).
- [ ] EXPIRED + `notify_expired=False` → SUPPRESSED `EXPIRED_SUPPRESSED_BY_POLICY` regardless of `notified_today` / `added_ids`.

### 12.13 DANGER/WARNING behavior (canonical dedup model — Batch 8 alignment)

- BL.decide_notification with `cycle_context.added_ids` snapshot + `notified_today` from Repository:
  - First DANGER/WARNING for case in cycle (case.id ∉ `added_ids` AND `notified_today=False`) → should_notify=True (URGENT for DANGER, NORMAL for WARNING).
  - Same case again in same cycle (case.id ∈ `added_ids`) → ALREADY_DECIDED_IN_CYCLE → should_notify=False (same-cycle idempotency).
  - DANGER/WARNING + `notified_today=True` + `repeat_notifications=False` → SUPPRESSED with `*_DEDUP_TODAY` reason (daily dedup applies).
  - DANGER/WARNING + `notified_today=True` + `repeat_notifications=True` → notify (REPEAT reason code).
- Service mutates `cycle_context.added_ids.add(case.id)` after successful dispatch (Service-side context, BL receives immutable snapshot per call).

**Note**: daily-dedup behavior for DANGER/WARNING is distinct from same-cycle idempotency. The two concepts are independently named in `NotificationDecisionInput` and applied in BL Blueprint §9.7 / §9.11's canonical 5-step evaluation order.

### 12.14 Dispatch success

Per §5.5 step 8:
- Add case.id to cycle_context.added_ids (Service-side mutation for next per-case eval).
- Publish `NOTIFICATION_DISPATCHED_EVENT` (immediate, diagnostic).
- Return notified=True.

### 12.15 Dispatch failure

Per §5.5 step 7:
- BL.classify_dead_letter → `DeadLetterDisposition` (canonical per BL Blueprint §14.4).
- If `disposition.action == RETRY_REQUESTED` → `DeadLetterService.enqueue` (with `disposition.next_attempt_after` hint).
- If `disposition.action == GIVE_UP` → `DeadLetterService.expire`.
- If `disposition.action == LOG_ONLY` → log + no queue mutation.

### 12.16 Mark-notified failure

Per §5.5 step 4:
- BL.classify_dead_letter → `DeadLetterDisposition` (canonical per BL Blueprint §14.4).
- If `disposition.action == RETRY_REQUESTED` → `DeadLetterService.enqueue`.
- If `disposition.action == GIVE_UP` → `DeadLetterService.expire`.
- If `disposition.action == LOG_ONLY` → log + no queue mutation.
- NO dispatch attempt regardless of disposition.

### 12.17 Eventing

Cycle publishes:
- `cycle.completed` (immediate, diagnostic) at end of run_cycle.
- `notification.dispatched` per successful dispatch.
- `notification.failed` per failure (handled internally + Logging).
- `dead_letter.added` published by DeadLetterService.enqueue (post-commit after Repository persistence).
- `midnight_reset.requested` published by reset_daily.
- `circuit_breaker.opened` / `closed` published by Reliability primitive (Service consumes events to publish).

### 12.18 Tests

- [ ] Full cycle integration test.
- [ ] 2 concurrent triggers → second skips.
- [ ] Breaker open → cycle skipped.
- [ ] AuthenticationError → breaker NOT incremented.
- [ ] Dispatch fails → dead-letter enqueued.
- [ ] Mark-notified fails → dead-letter enqueued; no dispatch.
- [ ] EXPIRED case notified every cycle (BL decision preserved).
- [ ] DANGER same case in dl_batch + eligible → no double dispatch (H-2 dedup).
- [ ] Cycle cancellation → in-progress dispatch completes.
- [ ] Cross-midnight cycle uses cycle-start date.
- [ ] midnight_reset event published; main-thread executor invokes Repository reset.

### 12.19 Forbidden in cycle

- ❌ Notification eligibility logic (BL).
- ❌ Deadline classification (BL).
- ❌ Dead-letter classification (BL).
- ❌ `from modules import logic` (replaced).
- ❌ `from modules import notifier` direct (NotificationDispatcher port).
- ❌ `from modules import cases_db` direct (CasesRepository).
- ❌ Module-level breaker global (registry).
- ❌ `date.today()` (ClockProvider).
- ❌ Direct PyQt6 imports.

---

## 13. Notification Dispatch Blueprint

### 13.1 NotificationDispatcher port

**Location**: `services/notifications/dispatcher_port.py`.

```
class NotificationDispatcher(Protocol):
    def dispatch(self, request: NotificationRequest) → NotificationDispatchResult: ...
    def cancel_all(self) → None: ...
```

### 13.2 NotificationRequest

**Location**: `services/notifications/request_models.py`.

```
@dataclass(frozen=True)
class NotificationRequest:
    cases: tuple[CaseNotificationItem, ...]
    delivery_target: DeliveryTarget         # MODAL | TRAY_BALLOON | SYSTEM_NOTIFICATION
    quiet_until: datetime | None
    request_id: str                          # idempotency key

@dataclass(frozen=True)
class CaseNotificationItem:
    case_id: int
    trademark: str                           # already scope-resolved (per F-006)
    deadline_display: str                    # already formatted
    status: DeadlineStatus
    days_remaining: int | None
    reason_code: ReasonCode

class DeliveryTarget(Enum):
    MODAL = 'modal'
    TRAY_BALLOON = 'tray_balloon'
    SYSTEM_NOTIFICATION = 'system_notification'
```

### 13.3 DispatchResult

```
@dataclass(frozen=True)
class NotificationDispatchResult:
    success: bool
    delivered_case_ids: tuple[int, ...]
    failed_case_ids: tuple[int, ...]
    error: DispatchError | None
    delivery_target_used: DeliveryTarget
    failure_category: FailureCategory | None  # for BL.classify_dead_letter
```

### 13.4 UI adapter responsibility

UI implements `NotificationDisplayAdapter` (Protocol re-exported in `services/contracts/notification_display.py`):
```
class NotificationDisplayAdapter(Protocol):
    def show_modal(self, cases) → ModalDisplayResult: ...
    def show_tray_balloon(self, title, body) → BalloonResult: ...
```

UI's concrete implementation lives in UI module (NOT Services). UI owns:
- QDialog rendering.
- Modal lifecycle (singleton, sentinel — F-001 + NTF-02 + CLI-13 preserved at adapter level).
- Main-thread enforcement (G-7 preserved at adapter).
- Tray balloon rendering.
- Per-PC opt-out check (or pass-through if Service handles).
- Action logging via injected AuditWriter (preserves "log before close" pattern).

### 13.5 Tray / modal display split

- MODAL → adapter.show_modal (UI's QDialog).
- TRAY_BALLOON → adapter.show_tray_balloon (UI's tray icon balloon).
- SYSTEM_NOTIFICATION → adapter.show_system_notification (future enhancement).

### 13.6 Main-thread boundary

- UI adapter responsible for marshalling onto UI thread.
- Services dispatcher implementation does NOT directly invoke PyQt6.
- Services dispatcher delegates to UI adapter via Protocol.

### 13.7 No PyQt in Services core

`services/notifications/` has zero PyQt6 imports. UI adapter implementation lives in UI module.

### 13.8 Delivery confirmation

`NotificationDispatchResult.delivered_case_ids` lists cases adapter confirmed displayed. NotificationCycleService treats only those as delivered.

### 13.9 Failure behavior

Per Cross-Cutting §9:
- Adapter unavailable → failure with reason=ADAPTER_UNAVAILABLE.
- Adapter raises → failure with reason=ADAPTER_EXCEPTION.
- Adapter declines (opt-out) → success with delivered_case_ids=[] + reason=OPT_OUT.

### 13.10 Integration with DeadLetterService

Per §5.5 + §10:
- Failed dispatch → BL.classify_dead_letter → DeadLetterService.enqueue.

### 13.11 Forbidden in dispatch

- ❌ `from PyQt6.QtWidgets import QDialog/QMessageBox/QWidget` in Services core.
- ❌ Direct `notifier.show` (current notifier.py replaced; goes through dispatcher).
- ❌ Direct `tray.show_balloon` (use event publication).
- ❌ Subscriber callbacks doing business decisions.

### 13.12 Acceptance for dispatch

- [ ] **Test**: dispatcher.dispatch invoked → adapter.show_modal called → result returned.
- [ ] **Test**: adapter unavailable → DispatcherService returns failure; cycle enqueues dead-letter.
- [ ] **Test**: per-PC opt-out → adapter declines; case treated as delivered (no dead-letter).
- [ ] **Test**: duplicate request_id within session → adapter rejects (idempotency).
- [ ] **Test**: action logging happens before window close (preserves current pattern at adapter level).
- [ ] **Static check**: zero PyQt6 imports in `services/notifications/` package.
- [ ] **Static check**: NotificationCycleService never imports notifier or QDialog.
- [ ] **Static check**: NotificationDispatcher Protocol has no PyQt6 in signature.

---

## 14. DeadLetterService Blueprint

### 14.1 Queue model

**In-memory bounded set** (per Architecture §6.9):
- `set[int]` keyed by case_id (preserves dedup invariant).
- Capacity from `policy.dead_letter_max` (Configuration via PolicyProvider).
- Overflow: partial fill (HI-3) — keep what fits, log overflow with count + ids.

### 14.2 Persistence interaction

Database owns `DeadLetterRepository` per §7.1. DeadLetterService consumes:
- `add(entry)` per enqueue.
- `remove(case_ids)` per confirm (CLI-06 preserved).
- `clear_all()` per midnight reset.
- `list_eligible(now, limit)` per pop_eligible call.
- `inspect_all()` per hydrate / operator inspection.

### 14.3 Hydration

```
def hydrate(self):
    if self._hydrated:
        return  # idempotent latch (current pattern preserved)
    self._hydrated = True
    entries = self.repository.inspect_all()
    with self._lock:
        for entry in entries:
            if len(self._queue) >= self._capacity:
                logger.warning('hydrate near capacity; dropping rest')
                break
            self._queue.add(entry.case_id)
```

Lifecycle invokes at boot BEFORE scheduler starts (Architecture §10.5).

### 14.4 Enqueue

```
def enqueue(self, case_id, retry_after, reason):
    with self._lock:
        if case_id in self._queue:
            return  # dedup; persistence may have it from before
        if len(self._queue) >= self._capacity:
            self.event_publisher.publish(DEAD_LETTER_OVERFLOW_EVENT(dropped_count=1, kept_count=len(self._queue)))
            return
        self._queue.add(case_id)
    
    # Persist via Repository (separate transaction per add)
    entry = DeadLetterEntry(case_id=case_id, retry_after=retry_after, reason=reason)
    try:
        with self.repository.transaction() as txn:
            txn.add(entry)
            self.event_publisher.publish_after_commit(
                event=DEAD_LETTER_ADDED_EVENT(case_id=case_id, reason=reason, retry_after=retry_after),
                commit_hook=txn.commit_hook(),
            )
    except Exception as e:
        # Persistence failed; in-memory authoritative for current process
        logger.warning('dead-letter persist add failed: %s', e)
```

### 14.5 Pop eligible

```
def pop_eligible(self, now, max_batch):
    eligible_entries = self.repository.list_eligible(now=now, limit=max_batch)
    with self._lock:
        # Re-confirm in-memory (in case clear_all happened concurrently)
        eligible_entries = [e for e in eligible_entries if e.case_id in self._queue]
    return tuple(eligible_entries)
```

### 14.6 Confirm delivered

```
def confirm_delivered(self, case_id):
    with self._lock:
        self._queue.discard(case_id)
    
    # CLI-06 preserved: only confirmed ids removed from persistence
    try:
        with self.repository.transaction() as txn:
            txn.remove([case_id])
            self.event_publisher.publish_after_commit(
                event=DEAD_LETTER_DELIVERED_EVENT(case_id=case_id, attempts=1),  # attempts tracking is best-effort
                commit_hook=txn.commit_hook(),
            )
    except Exception as e:
        # Persistence failure; entry will retry next cycle (harmless duplicate)
        logger.warning('dead-letter persist remove failed: %s', e)
```

### 14.7 Clear / reset

```
def clear_all(self):
    with self._lock:
        self._queue.clear()
    
    try:
        with self.repository.transaction() as txn:
            count = txn.clear_all()
        # No event published per cleared entry; just one diagnostic event
        self.event_publisher.publish(DEAD_LETTER_CLEARED_EVENT(count=count))
    except Exception as e:
        logger.error('dead-letter persist clear failed: %s', e)
```

### 14.8 Retry scheduling (canonical naming + Cross-Cutting boundary — Batch 8 / Batch 6 / RCG-005 / F-023 alignment)

`disposition.next_attempt_after` (BL canonical field name per BL Blueprint §14.4 — replaces prior `retry_after` naming) is a **domain hint** computed by BL.classify_dead_letter; Services may override per queue capacity / load. Service does NOT compute backoff — that's BL's domain disposition rule.

**Cross-Cutting Reliability primitive boundary** (per Architecture §7.9 + BL Blueprint §14.0):
- Cross-Cutting `RetryPolicy` / `RetryExecutor` / `TimeoutPolicy` / `CircuitBreaker` / `BreakerRegistry` / operational `FailureClassifier` handle **operational retries within ONE dispatch attempt** (transient transport retry per `RetryPolicy` with backoff per `RetryPolicy.backoff` until success or non-retryable category).
- BL `classify_dead_letter` returns the **domain disposition** (`DeadLetterDisposition` with `action` ∈ `RETRY_REQUESTED` / `GIVE_UP` / `LOG_ONLY`) — decides whether the *kind* of failure outcome is worth re-queueing for a later domain cycle.
- The two retry loops are **stacked, not duplicated**. DeadLetterService translates `disposition.action` to queue actions:
  - `RETRY_REQUESTED` → enqueue with `disposition.next_attempt_after` hint (Services may override).
  - `GIVE_UP` → expire from queue if present; do NOT re-enqueue.
  - `LOG_ONLY` → log via Logging contract; no queue mutation.

**Forbidden under future**:
- ❌ DeadLetterService computing its own backoff (BL owns `next_attempt_after`).
- ❌ DeadLetterService re-implementing `RetryPolicy` / `RetryExecutor` / `CircuitBreaker` / operational `FailureClassifier`.
- ❌ Conflating `DeadLetterDisposition` (BL domain) with `RetryPolicy` (Cross-Cutting operational primitive) — they answer different questions.

### 14.9 Capacity

`policy.dead_letter_max` from PolicyProvider. Default DEAD_LETTER_MAX (current value preserved). Configurable.

### 14.10 Overflow behavior (HI-3 preserved)

- Partial fill: insert as many as fit, log overflow with count + ids.
- NEVER drop entire batch.
- Publish `DEAD_LETTER_OVERFLOW` diagnostic event.

### 14.11 Idempotency

- Adding existing case_id: no-op (set semantic).
- Persistence may have entries from before in-memory hydration: hydrate is idempotent (latch).
- Cross-process duplicate delivery: not applicable (dead-letter is local-only event per Cross-Cutting §6.3).

### 14.12 Shutdown drain

```
def shutdown(self):
    with self._lock:
        # Stop accepting new enqueues — Service-internal flag
        self._shutting_down = True
    # Flush any pending in-memory writes to persistence (in this implementation, all writes are sync per add)
    # No background drain needed
```

### 14.13 Event publication

Events DeadLetterService publishes:
- `dead_letter.added` (post-commit after Repository.add).
- `dead_letter.delivered` (post-commit after Repository.remove).
- `dead_letter.expired` (post-commit after Repository.remove for case_id with EXPIRE classification).
- `dead_letter.overflow` (immediate, diagnostic).
- `dead_letter.retry_scheduled` (immediate, diagnostic, per pop_eligible call optional).

### 14.14 Logging observability

Logging primitive subscribes to all `dead_letter.*` events for:
- Per-event-type counters (metrics).
- Operator alerts on persistent overflow.
- Historical debugging.

### 14.15 No raw SQL

- Service uses DeadLetterRepository contract.
- Zero `from modules import database` in dead_letter/service.py.
- Zero raw SQL strings.

### 14.16 No BL queue state

- BL.classify_dead_letter is pure function returning typed decision.
- Queue state owned by Service (this file).
- Persistence owned by Database.
- Forbidden in BL: any `_dead_letter` global, any persistence calls, any queue mutation.

### 14.17 Forbidden in DeadLetterService (canonical — Batch 8 / Issue E alignment)

- ❌ Raw SQL.
- ❌ `from modules import database` direct.
- ❌ Domain disposition classification logic (BL owns `classify_dead_letter`).
- ❌ Backoff computation (BL `disposition.next_attempt_after` is the domain hint).
- ❌ Direct event_bus imports.
- ❌ **Re-implementing Cross-Cutting Reliability primitives** (`RetryPolicy` / `RetryExecutor` / `TimeoutPolicy` / `CircuitBreaker` / `BreakerRegistry` / `NestedRetryGuard` / operational `FailureClassifier`) — DeadLetterService consumes these primitives via Cross-Cutting injection; never re-defines them.
- ❌ **Defining a `FailureClassifier` class in Services** — that name belongs to Cross-Cutting `FailureClassifier(Protocol)` per Cross-Cutting Architecture §13.
- ❌ **Legacy naming** — active code MUST NOT use `DeadLetterDecision` (output type) / `DeadLetterAction` (action enum) / `ENQUEUE` / `SKIP` / `EXPIRE` (action values). Canonical names per BL Blueprint §14.4 + §14.5 are `DeadLetterDisposition` + `DeadLetterDispositionAction` + `RETRY_REQUESTED` / `GIVE_UP` / `LOG_ONLY`. Legacy names appear only in Resolution Notes / migration text.

### 14.18 Acceptance for dead-letter service (Batch 8 / Issue E strengthened)

- [ ] **Test**: enqueue beyond capacity → partial fill + overflow event.
- [ ] **Test**: pop_eligible only returns entries with `retry_after <= now`.
- [ ] **Test**: confirm_delivered removes from persistence (CLI-06 preserved).
- [ ] **Test**: hydrate on boot loads persisted entries; idempotent (second call no-op).
- [ ] **Test**: clear_all wipes in-memory + persistence.
- [ ] **Test**: process restart → queue restored from Database.
- [ ] **Test (Batch 8 / Issue E — canonical name discipline)**: Service consumes `DeadLetterDisposition` + reads `disposition.action` against `DeadLetterDispositionAction.RETRY_REQUESTED` / `GIVE_UP` / `LOG_ONLY`. Active code uses NEITHER `DeadLetterDecision` / `DeadLetterAction` / `ENQUEUE` / `SKIP` / `EXPIRE` legacy names.
- [ ] **Test (Batch 8 / Issue E — stacked retry loops)**: dispatch fails first with transient transport error → Cross-Cutting `RetryExecutor` retries operationally → after exhaustion, Application Service constructs `DeadLetterDecisionInput` with `failure_reason=TRANSPORT_ERROR` → BL returns `DeadLetterDisposition(action=RETRY_REQUESTED, ...)` → DeadLetterService.enqueue. Proves the two retry loops stack correctly without overlap.
- [ ] **Static check**: zero raw SQL in dead_letter/service.py.
- [ ] **Static check**: zero `_dead_letter` global in BL modules.
- [ ] **Static check**: zero domain-classification logic in DeadLetterService body (calls BL).
- [ ] **Static check (Batch 8 / Issue E)**: zero references to Cross-Cutting Reliability primitive types defined inside `services/dead_letter/` modules — CI grep proves Services does NOT define any of `RetryPolicy`, `RetryExecutor`, `TimeoutPolicy`, `CircuitBreaker`, `BreakerRegistry`, `NestedRetryGuard`, operational `FailureClassifier` (Services consumes via injection; never re-defines).

---

## 15. Import Pipeline Blueprint

### 15.1 Parser stage

**Location**: `services/import_pipeline/parser_service.py`.

```
class ImportParser(Protocol):
    def parse(self, file_path: str, scope: str) → ParsedFile: ...
```

**Implementation rules**:
- ZERO project imports (preserves current excel_importer role-model).
- Allowed: `pandas`, `openpyxl`, stdlib only.
- CLI-10 xlsx-bomb defense (lightweight row-count probe BEFORE pd.read_excel).
- 500 MB memory budget.
- F-37 formula scrubbing (unevaluated formulas → None + log).
- F-09 / CLI-09 file handle release (open with 'rb' context manager).
- Numpy → Python primitives via `.item()`.

**Returns**: `ParsedFile(rows, detected_columns, row_count, parsing_warnings)` frozen DTO.

### 15.2 Mapping stage

**Location**: `services/import_pipeline/mapping_service.py`.

```
class MappingService:
    def __init__(self, column_meta_repository): ...
    def snapshot(self, scope) → ColumnMetaSnapshot: ...
```

**Returns**: `ColumnMetaSnapshot(mapping, generation, captured_at)` — F-017 atomic snapshot preserved (Repository owns atomicity).

### 15.3 Validation stage

Per §8.10 + §5.4: ImportApplicationService loops over parsed rows, calls `BL.validate_case_row` per row.

### 15.4 Commit stage

Per §5.4 commit_import orchestration. Database `atomic_import_transaction` context manager owns CR-01 atomicity.

### 15.5 Progress

`ProgressCallback` per §11.3. ImportApplicationService invokes per batch.

### 15.6 Cancellation

`CancelToken` per §11.2. Checked at every batch boundary. Cancel = ROLLBACK.

### 15.7 Pre-import backup

Per §5.4 step 3. Database contract `database_backup_service.create_pre_import_backup(scope)`. F-38 owned by Database.

### 15.8 Atomic transaction

Per §5.4 step 4. Database `atomic_import_transaction(scope, expected_generation)` owns BEGIN/COMMIT.

### 15.9 Generation guard

Per §5.4 step 4. Database verifies at transaction start; raises `StaleSnapshotError` on mismatch (F-017 / IMP-02 preserved).

### 15.10 Duplicate lookup

Per §5.4 step 6 (analyze_import). `cases_repository.find_duplicate_by_key(dedup_key, scope)`. Repository owns SQL.

### 15.11 Deferred metadata

Per §5.4 step 5 (commit_import post-commit). H-6 / IW-01 preserved: apply column_meta updates AFTER commit, even on zero-row commit.

### 15.12 Warnings / errors

Per §5.4 + §11.11:
- Blocking errors (raise): generation mismatch, fixable_items present, backup failure, transaction failure.
- Warnings (collect, return in result): per-row validation warnings, formula-scrubbed values, control-char rejected status names.

### 15.13 Event-after-commit

Per §6.3 + §5.4: IMPORT_COMPLETED via `publish_after_commit`. Solves caller-publishes KNOWN LIMITATION.

### 15.14 Rollback behavior

Per §5.4 except blocks. CancellationError → ROLLBACK + (0, 0, 0, 0, backup_path). Other exceptions → ROLLBACK + ImportFailedError typed wrap.

### 15.15 Static checks for import pipeline

- [ ] Zero raw SQL in `services/import_pipeline/` and `services/application/import_service.py`.
- [ ] Zero `from modules import database` in import service.
- [ ] Zero `from modules.cases_db import _ALLOWED_CASE_FIELDS` private import.
- [ ] Zero validation rule duplicating BL function names.
- [ ] Zero caller-publishes IMPORT_COMPLETED outside ImportApplicationService.
- [ ] Zero project imports inside parser_service.py beyond stdlib + pandas + openpyxl.

### 15.16 Forbidden patterns reminder

- ❌ `import_writer.py` raw SQL pattern (`database.get_connection()` + `BEGIN IMMEDIATE`).
- ❌ Validation duplication.
- ❌ Caller-publishes IMPORT_COMPLETED.
- ❌ Partial import commit.

### 15.17 Acceptance for import pipeline

- [ ] **Test**: full import flow — parse → validate → backup → transaction → commit → event published.
- [ ] **Test**: 1 invalid row mid-batch → entire ROLLBACK + (0, 0, 0, 0).
- [ ] **Test**: backup primary fails + fallback succeeds → import proceeds.
- [ ] **Test**: backup primary + fallback both fail → ImportFailedError BEFORE transaction.
- [ ] **Test**: generation mismatch → StaleSnapshotError + ROLLBACK.
- [ ] **Test**: cancel mid-batch → ROLLBACK + (0,0,0,0).
- [ ] **Test**: zero rows committed but deferred date columns → column_meta updated (IW-01).
- [ ] **Test**: IMPORT_COMPLETED event published after commit (mock verifies post-commit hook).
- [ ] **Test**: BL.validate_case_row called per row (mock counts).
- [ ] **Static check**: zero raw SQL strings in import service.
- [ ] **Static check**: zero `_ALLOWED_CASE_FIELDS` private import.

---

## 16. Export Pipeline Blueprint

### 16.1 ExportApplicationService

**Location**: `services/application/export_service.py`.

```
class ExportApplicationService:
    def export_excel(input, context, cancel, progress) → ExportResult: ...
    def export_ical(input, context, cancel, progress) → ExportResult: ...
```

### 16.2 Query stage

```
rows = self.cases_repository.find(input.filter, scope=input.scope)
```

Repository returns raw rows.

### 16.3 BL enrichment if needed

```
enriched = []
threshold_policy = self.policy_provider.get_threshold_policy(scope)
current_date = self.clock.today()
for row in rows:
    status_result = business_logic.deadlines.classify(...)
    enriched.append(EnrichedExportRow(row=row, status=status_result.status, ...))
```

Same pattern as CaseQueryService.

### 16.4 Formatter

**Location**: `services/export/formatters/`.

- `excel_formatter.py`: `ExcelFormatter` class with `write(path, enriched_rows) → WriteResult`.
- `ical_formatter.py`: `ICalFormatter` class with `write(path, enriched_rows) → WriteResult`.

**Allowed imports**: `openpyxl` (Excel), stdlib (iCal), File Safety primitive, ClockProvider.

**Forbidden imports**: direct `cases_db` / `column_meta_db` (consumed via Application Service).

### 16.5 File write

Per §17.1 + §17.2: file write goes through File Safety primitive (atomic replace) + Reliability `ATOMIC_FILE_REPLACE_RETRY` policy.

### 16.6 File Safety

`file_safety.create_safe_path(target_dir, sanitized_filename)` + `file_safety.assert_inside(path, target_dir)` consumed.

### 16.7 Atomic replace

Per Cross-Cutting §12.1 `ATOMIC_FILE_REPLACE_RETRY` policy: tmp + os.replace + retry.

### 16.8 Progress / cancellation

Same as import: `CancelToken` + `ProgressCallback`. On cancel: partial file deleted.

### 16.9 Retry policy

`EXPORT_WRITE_RETRY` (per Cross-Cutting §12.1) — 3 attempts × EXPONENTIAL.

### 16.10 Formula injection defense

Excel formatter applies (preserved Batch 08 / Snake.md 7.24 + ASC-01 + F-014):
- Invisible-prefix normalization.
- Leading whitespace strip.
- Escape with `'` for cells starting with `=` / `+` / `-` / `@` / `\t` / `\r` / `\n`.

### 16.11 Privacy boundaries

iCal formatter strips PII at format step (preserves "no PII beyond trademark + country" invariant).

### 16.12 Event / logging behavior

```
self.event_publisher.publish(EXPORT_COMPLETED_EVENT(target_path, row_count, format))
```

Audit row written via `audit_writer.write_with_operation(operation='export.excel', ...)`.

### 16.13 Forbidden in export

- ❌ Direct `cases_db` / `column_meta_db` imports in formatter.
- ❌ Hardcoded column lists.
- ❌ Direct `os.replace` / `os.rename` without File Safety.
- ❌ PII columns in iCal output.

### 16.14 Acceptance for export

- [ ] **Test**: Excel export with mixed deadline statuses → status column populated via BL classification.
- [ ] **Test**: Excel export with formula-attempting cell → escaped.
- [ ] **Test**: iCal UID stable across exports (ICAL-01 preserved).
- [ ] **Test**: iCal output contains NO email/phone/address PII.
- [ ] **Test**: cancel mid-export → partial file removed.
- [ ] **Test**: round-trip — export then re-import → no data loss.
- [ ] **Static check**: zero direct `cases_db` imports in formatter modules.
- [ ] **Static check**: File Safety primitive used for all path operations.

---

## 17. FileService and UploadStagingService Blueprint

### 17.1 FileService

**Location**: `services/files/file_service.py`.

```
class FileService:
    def __init__(self, file_safety, retry_executor, clock): ...
    
    def copy_logo(self, case_id, src_path) → CopyResult: ...
    def copy_attachment(self, case_id, subfolder, src_path) → CopyResult: ...
    def copy_general_files(self, case_id, src_paths) → tuple[CopyResult, ...]: ...
    def delete_case_folder(self, case_id) → DeleteResult: ...
    def delete_case_folders(self, case_ids) → tuple[DeleteResult, ...]: ...  # batch for purge
    def delete_orphans(self, file_paths) → DeleteResult: ...  # compensating delete
    def get_case_folder(self, case_id) → Path: ...
    def cleanup_orphaned_folders(self, known_ids) → CleanupResult: ...  # called by reconciliation
```

#### Behavioral guarantees preserved

- **FM-01 folder cache + lock + FB-002 invalidation**: implemented inside FileService instance state (NOT module global).
- **Issue 011 case-insensitive cache key**: preserved.
- **Issue 016 SMB retry**: consumed via Reliability `SMB_FILE_OPERATION_RETRY`.
- **CLI-12 / BUG-07 / FM-02 atomic copy**: tmp + replace + retry via Reliability `ATOMIC_FILE_REPLACE_RETRY`.
- **BUG-08 path containment**: via File Safety primitive.
- **Filename sanitization**: via File Safety primitive.
- **Bounded probe (Batch 08 / Snake.md 7.21)**: `foo_1..foo_5` then uuid pattern preserved.
- **F-14 file count limit**: enforced via instance config.
- **F-028 5-min age guard**: cleanup_orphaned_folders skips folders < 5 min old.
- **ctime preference + verify folder gone**: preserved.

#### Allowed imports

- `services.contracts.file_safety`.
- `services.contracts.reliability` (RetryExecutor).
- `services.contracts.clock`.
- stdlib (Path, shutil for tmp+replace under retry).

#### Forbidden imports

- ❌ Direct `os.path` operations bypassing File Safety primitive.
- ❌ Direct DB writes (file_manager has zero DB access — role model preserved).
- ❌ Hardcoded paths (uses files_root provider via Configuration).

#### Acceptance

- [ ] **Test**: copy_logo with locked target → retry succeeds via Reliability (Issue 016 preserved).
- [ ] **Test**: delete_case_folder → folder removed + cache invalidated (FB-002).
- [ ] **Test**: cleanup_orphaned_folders skips folders < 5 min old (F-028).
- [ ] **Static check**: File Safety primitive used for all path operations.
- [ ] **Static check**: zero direct `os.path` operations bypassing File Safety.

### 17.2 UploadStagingService

**Location**: `services/files/upload_staging_service.py`.

```
class StagingState(Enum):
    """Per Architecture §13.19 active-upload deletion-race correctness invariant."""
    PENDING    = 'pending'      # mkdir done, no payload write yet
    ACTIVE     = 'active'       # payload write in progress; heartbeat thread alive
    COMMITTING = 'committing'   # payload complete; awaiting promote-to-target rename
    COMPLETED  = 'completed'    # rename succeeded; staging entry retired
    ORPHANED   = 'orphaned'     # eligible for cleanup (subject to hard-timeout floor)


@dataclass(frozen=True)
class StagingConfig:
    """Per Architecture §13.19 — operator-tunable thresholds."""
    max_upload_duration_seconds: int = 3600   # 1h hard-timeout floor (CORRECTNESS layer 2)
    heartbeat_threshold_seconds: int = 60     # heartbeat fast-path (MITIGATION per Manifest §4.9)
    heartbeat_interval_seconds: int = 15      # how often heartbeat thread bumps marker mtime


class UploadStagingService:
    def __init__(
        self,
        file_safety,
        share_config_provider,
        retry_executor,
        clock,
        staging_config: StagingConfig,   # Configuration-supplied per §13.19
    ): ...

    def stage_for_upload(self, local_path, progress=None) → StagedPath: ...
    def cleanup_staged(self, staged_path, timeout=5.0) → CleanupResult: ...
    def cleanup_staged_async(self, staged_path, timeout=5.0) → None: ...
    def cleanup_orphans(self) → CleanupResult: ...   # NO per-call parameter; threshold from self._staging_config.max_upload_duration_seconds per §13.19
    def probe_share_access(self, unc_root, timeout=5.0) → ShareProbeResult: ...
    def is_already_staged(self, path) → bool: ...

    # Per §13.19 active-upload deletion-race correctness invariant — state-file API:
    def read_state(self, folder: Path) → StagingState: ...
    def transition_state(self, folder: Path, new_state: StagingState) → None: ...
```

#### Active-upload deletion-race correctness invariant (Architecture §13.19 / Batch 19E / FC-0003)

This blueprint section is the implementation-side companion of Architecture §13.19. The IMPLEMENTER's contract is the 3-gate cleanup decision rule — NOT heartbeat alone.

**State-file lifecycle (canonical pattern)**:

```python
# stage_for_upload — state transitions per §13.19.3:
def stage_for_upload(self, local_path, progress=None) -> StagedPath:
    folder = self._make_inprogress_folder()        # mkdir .inprogress_<uuid>/
    self.transition_state(folder, StagingState.PENDING)   # ① state file written atomically BEFORE first byte
    try:
        self.transition_state(folder, StagingState.ACTIVE)         # ② before first payload write
        heartbeat = self._start_heartbeat_thread(folder)            # MITIGATION layer (Manifest §4.9)
        self._copy_payload(local_path, folder, progress)
        self.transition_state(folder, StagingState.COMMITTING)      # ③ before promote-to-target
        target = self._promote_to_target(folder)
        self.transition_state(target, StagingState.COMPLETED)       # ④ after rename succeeds
        heartbeat.stop()
        return StagedPath(target)
    except Exception:
        self.transition_state(folder, StagingState.ORPHANED)         # ⑤ rollback path
        heartbeat.stop()
        raise
```

**`transition_state` atomic implementation** (canonical):

```python
def transition_state(self, folder: Path, new_state: StagingState) -> None:
    """Atomic state-file write per §13.19.3.

    Writes to `<uuid>.state.tmp` then `os.replace`s to `<uuid>.state`.
    Concurrent reader observes either old state OR new state, NEVER partial.
    """
    state_path = folder / '.state'
    tmp_path = folder / '.state.tmp'
    self._file_safety.assert_inside(state_path, folder)
    self._file_safety.assert_inside(tmp_path, folder)
    tmp_path.write_text(new_state.value, encoding='utf-8')
    os.replace(tmp_path, state_path)   # atomic per OS contract
```

**`is_reclaim_eligible` decision rule (canonical implementation per §13.19.3)**:

```python
def is_reclaim_eligible(self, folder: Path, *, now: float) -> tuple[bool, str]:
    """Returns (reclaimable, reason) per §13.19 3-layer defense.

    The implementer MUST encode this exact decision tree.
    Static check (§13.19.5): all three gates MUST appear in this code path.
    """
    state = self.read_state(folder)                    # ORPHANED if missing or unreadable
    folder_age = now - folder.stat().st_mtime
    heartbeat_age = now - self._read_heartbeat_mtime(folder, default=folder.stat().st_mtime)

    # Layer 1: state-file gate (CORRECTNESS — §13.19 layer 1)
    if state != StagingState.ORPHANED:
        return False, f'state_active:{state.value}'

    # Layer 2: hard-timeout floor (CORRECTNESS — §13.19 layer 2)
    if folder_age < self._staging_config.max_upload_duration_seconds:
        return False, 'hard_timeout_floor'

    # Layer 3: heartbeat fast-path (MITIGATION — Manifest §4.9 / §13.19 layer 3)
    if heartbeat_age < self._staging_config.heartbeat_threshold_seconds:
        return False, 'heartbeat_active'

    return True, 'reclaim_eligible'
```

**`cleanup_orphans` body** consumes `is_reclaim_eligible` for every folder; emits `staging.cleanup.skipped` (with reason) or `staging.cleanup.completed` per outcome.

#### Behavioral guarantees preserved (per Architecture §13)

- **Phase 4 atomic quarantine**: `.inprogress_<uuid>/` → marker → rename pattern preserved.
- **F-011 heartbeat-protected lock marker**: KNOWN LIMITATION + tripwire preserved as **fast-path MITIGATION** per Manifest §4.9. Heartbeat now operates as Layer 3 of §13.19's 3-layer defense; the **correctness invariant** (Layers 1 + 2) holds independently of heartbeat. (Pre-Batch-19E framing of "heartbeat = mitigation, NOT correctness invariant" is preserved exactly; what Batch 19E adds is the explicit correctness invariant via state file + hard timeout.)
- **F-009 wall-clock + grace + flag**: preserved at adapter level.
- **UPLD-02 SMB retry**: consumed via Reliability `UPLOAD_STAGING_RETRY`.
- **F-010 bounded recovery probe (1s)**: via Reliability `SHARE_RECOVERY_PROBE_TIMEOUT`.
- **2026-04-23 stat-based existence**: preserved.
- **Two-phase probe + classified exceptions**: ShareUnreachable / NotFound / SubfolderMissing / ProbeHang / UNCAuth preserved.
- **Filename sanitization + path containment**: via File Safety primitive.
- **F-013 _run_with_timeout**: via Reliability `CLEANUP_STAGED_TIMEOUT`.
- **Async cleanup pool**: WorkerPool-backed.
- **winerror-first classification**: preserved with non-English fallback tripwire.
- **§13.19 active-upload deletion-race correctness invariant** (Batch 19E / FC-0003): cleanup_orphans CANNOT delete an active upload regardless of heartbeat liveness; enforced by state-file gate (Layer 1) + hard-timeout floor (Layer 2).

#### Communication boundary

Communication's `api_client` consumes UploadStagingService via injected port (NOT direct utils import).

#### Allowed imports

- `services.contracts.file_safety`.
- `services.contracts.reliability`.
- `services.contracts.clock`.
- `services.contracts.workers` (WorkerPool for async cleanup).
- `services.contracts.staging_config` (per §13.19 — Configuration-supplied thresholds).

#### Forbidden imports

- ❌ Direct `os.rename` without atomic helper.
- ❌ Direct `os.path` operations bypassing File Safety.
- ❌ Hardcoded share paths (uses share_config provider via Configuration).
- ❌ Direct Communication transport imports.
- ❌ Hardcoded `MAX_UPLOAD_DURATION` / `HEARTBEAT_THRESHOLD` / `HEARTBEAT_INTERVAL` (must be read from `staging_config` per §13.19).
- ❌ `cleanup_orphans(max_age_seconds=...)` per-call parameter override — no such parameter exists in the canonical signature; threshold comes exclusively from `self._staging_config.max_upload_duration_seconds`. Adding this parameter would let callers bypass Configuration-tunable enforcement and create exactly the ambiguity Batch 19E (post-review tightening) is preventing.

#### F-011 heartbeat treatment (post-Batch-19E framing)

Per Architecture §13.4 + §13.19 + Manifest §4.9 + `feedback_tripwire_over_speculative_machinery.md`:
- Preserved as **fast-path mitigation NOT correctness invariant** (Manifest §4.9 governance unchanged).
- Documented as KNOWN LIMITATION + tripwire.
- ANY alternative uploader MUST inherit heartbeat OR replace with stronger mechanism (for fast-path observability).
- The **active-upload deletion-race correctness invariant** is enforced by §13.19's state-file (Layer 1) + hard-timeout (Layer 2) — independent of heartbeat. Heartbeat is observability sugar (Layer 3 fast-path), not safety primitive.
- Heartbeat-thread failure degrades fast-path orphan-detection (cleanup waits up to `MAX_UPLOAD_DURATION` instead of `HEARTBEAT_THRESHOLD`); does NOT cause active-upload deletion.

#### Acceptance

- [ ] **Test**: stage_for_upload during cleanup_orphans → heartbeat fast-path protects active upload (F-011 preserved as mitigation per Manifest §4.9).
- [ ] **Test (§13.19 race-prevention, Layer 1 + 3)**: stage_for_upload writes 1MB payload over slow injected SMB (10KB/s effective; 100s upload). Inject heartbeat-thread crash at t=30s. Trigger cleanup_orphans at t=65s. **Expected**: folder NOT deleted; `is_reclaim_eligible` returns `(False, 'state_active:active')`.
- [ ] **Test (§13.19 race-prevention, Layer 2 hard-timeout)**: corrupt state file (write garbage). Trigger cleanup_orphans within `MAX_UPLOAD_DURATION` of folder mtime. **Expected**: folder NOT deleted; `is_reclaim_eligible` returns `(False, 'hard_timeout_floor')`.
- [ ] **Test (§13.19 recovery)**: simulate post-crash state — folder exists, no state file. After `MAX_UPLOAD_DURATION` elapses, cleanup_orphans runs. **Expected**: folder IS deleted; `is_reclaim_eligible` returns `(True, 'reclaim_eligible')`.
- [ ] **Test (§13.19 atomic state transitions)**: concurrent reader during state-file write observes either old state OR new state, NEVER partial.
- [ ] **Test (§13.19 AI-coder regression)**: synthetic broken implementation that reclaims based ONLY on heartbeat staleness (skipping state file + hard-timeout) FAILS the §13.19 race-prevention test. This test exists to catch regressions where the implementer "simplifies" cleanup to heartbeat-only.
- [ ] **Test**: SMB transient failure → retry succeeds within Reliability `UPLOAD_STAGING_RETRY` (3 attempts).
- [ ] **Test**: probe with unreachable share → ShareUnreachableError raised, NOT silent.
- [ ] **Test**: cleanup_staged on unreachable share → timeout enforced via Reliability TimeoutPolicy.
- [ ] **Static check**: zero direct `os.path` / `shutil` operations bypassing File Safety.
- [ ] **Static check**: Communication imports UploadStagingService via Services-exported port (NOT direct utils import).
- [ ] **Static check (§13.19.5)**: `is_reclaim_eligible` AST contains a state-file read AND a `max_upload_duration_seconds` comparison AND a `heartbeat_threshold_seconds` comparison. Missing any of the three gates fails the build.
- [ ] **Static check**: `MAX_UPLOAD_DURATION` is read from Configuration (`staging.max_upload_duration_seconds` config key); NOT hardcoded.
- [ ] **Static check (post-review tightening)**: `UploadStagingService.cleanup_orphans` signature has zero parameters besides `self` (no `max_age_seconds`, no `max_upload_duration_seconds`, no per-call override). Threshold MUST be sourced from `self._staging_config.max_upload_duration_seconds`. CI grep + AST guard on the method definition + every call site (e.g., `MaintenanceService.run_staging_cleanup` → `cleanup_orphans()` with no args).

---

## 18. MaintenanceService Blueprint

Already detailed in §5.6 (full orchestration including scoped purge correction). This section provides the implementation summary.

### 18.1 Auto backup

Per §5.6 + §6.3:
- `database_backup_service.create_backup(stamp, retention)` — Database owns mechanics.
- Secondary copy via `database_backup_service.copy_to_secondary(...)`.
- BACKUP_CREATED event published immediate (event marks "backup created"; the underlying file is the durable artifact).

### 18.2 Pre-import backup request

Per §5.4 + §7.4:
- ImportApplicationService requests via `database_backup_service.create_pre_import_backup(scope)`.
- MaintenanceService NOT involved (pre-import is import-specific concern).

### 18.3 DB optimize

```
def run_db_optimize(self, context):
    self.database_optimize_service.optimize_database()
    self.event_publisher.publish(DB_OPTIMIZED_EVENT(...))
```

### 18.4 History cleanup

```
def run_history_cleanup(self, context):
    retention = self.policy_provider.get_retention_policy(SYSTEM_SCOPE)
    rows_removed = self.history_repository.cleanup_old_records(retention.history_days)
    self.event_publisher.publish(HISTORY_CLEANED_EVENT(rows_removed=rows_removed))
```

### 18.5 Purge deletions

Per §5.6 (scoped purge with Phase A + Phase B + Phase C). FULLY DETAILED there.

**Critical reminders**:
- Phase A: DB-row purge atomic ONLY at Database transaction level.
- Phase B: FileService deletion OUTSIDE the DB transaction.
- Per-purge-run coordination lock (NOT global write_lock).
- Phase C: mandatory reconciliation publishes `maintenance.orphan_reconciliation_failed` (canonical per Cross-Cutting §6.1 + §7.4.1 EventNames — `EventNames.MAINTENANCE_ORPHAN_RECONCILIATION_FAILED`; Batch 19F semantic split) for surviving orphans. NOT `audit_log.failure` (which is Database's BUG-06 Semantic A).
- NOT a single ACID transaction across DB + filesystem.

### 18.6 Disk usage check

```
def run_disk_usage_check(self, context):
    report = self.disk_usage_service.check_disk_usage()
    new_level = self._compute_level(report.free_fraction)  # 'ok' | 'warn' | 'critical' per error.md #28
    if new_level != self._last_level or new_level == 'critical':
        # CRITICAL re-emits every tick
        self.event_publisher.publish(DB_HEALTH_DEGRADED_EVENT(
            reason=f'disk_{new_level}',
            free_bytes=report.free_bytes,
            total_bytes=report.total_bytes,
            free_fraction=report.free_fraction,
            path=report.path,
        ))
    self._last_level = new_level
```

### 18.7 Staging cleanup

```
def run_staging_cleanup(self, context):
    # No per-call max-age parameter (per §13.19 Configuration-tunable enforcement);
    # threshold sourced exclusively from staging_config.max_upload_duration_seconds.
    # Lifecycle composition root has already mapped RetentionPolicy.staging_max_age_seconds
    # → StagingConfig.max_upload_duration_seconds at UploadStagingService construction.
    result = self.upload_staging_service.cleanup_orphans()
    if result.removed_count > 0:
        # Diagnostic event
        ...
```

### 18.8 Heartbeat trigger

Per §5.6 + §6.4 + Manifest §4.3 split:
- `self.event_publisher.publish(HEARTBEAT_TRIGGERED_EVENT(...))`.
- Communication subscribes; writes change_log row.
- ZERO `from server import rpc_app` in Service.

### 18.9 Forbidden in MaintenanceService

Per §5.6 — restated:
- ❌ `import sqlite3; sqlite3.connect(...).backup(...)` direct.
- ❌ `from server import rpc_app; rpc_app.record_change(...)` direct.
- ❌ `from utils import app_config` for backup paths.
- ❌ Hardcoded retention values.
- ❌ "Single global write_lock around DB + folder delete" pattern.
- ❌ Claiming DB + filesystem ACID atomicity.

### 18.10 Acceptance

Already in §5.6 acceptance list.

---

## 19. Reliability Consumption Blueprint

### 19.1 Retry policy per operation

| Service operation | Retry policy (registry name from Cross-Cutting §12.1) |
|-------------------|--------------------------------------------------------|
| FileService SMB ops (copy_logo / copy_attachment / delete_case_folder) | `SMB_FILE_OPERATION_RETRY` |
| UploadStagingService stage_for_upload (marker write + atomic rename) | `UPLOAD_STAGING_RETRY` |
| FileService atomic file copy (tmp + replace) | `ATOMIC_FILE_REPLACE_RETRY` |
| ExportApplicationService formatter writes | `EXPORT_WRITE_RETRY` |
| ImportApplicationService inside Database atomic_import_transaction (FTS rebuild) | `IMPORT_FTS_RETRY` |
| SchedulerPort adapter EVENT_JOB_MISSED listener | `SCHEDULER_RESCHEDULE_RETRY` |
| Communication outbound RPC (consumed by Communication, NOT Services) | `COMMUNICATION_REQUEST_RETRY` |
| DeadLetterService dispatch retry per cycle | `DEAD_LETTER_DISPATCH_RETRY` (single attempt; dead-letter mechanism IS the retry) |
| MaintenanceService.run_auto_backup | `BACKUP_RETRY` (1 attempt; next tick = implicit retry) |
| Repository internal serialization / deadlock retry | `DB_TRANSIENT_RETRY` (Database-internal, NOT Services-direct) |
| BL.validate_case_row / classify / decide_notification | `NO_RETRY` (deterministic — never retried) |
| ImportApplicationService row validation | `NO_RETRY` (validation is deterministic) |

### 19.2 Timeout policy per operation

| Service operation | Timeout policy (registry name from Cross-Cutting §15.2) |
|-------------------|----------------------------------------------------------|
| MaintenanceService.run_auto_backup | `BACKUP_TIMEOUT` (120s, preserves F-015) |
| UploadStagingService.probe_share_access | `SHARE_PROBE_TIMEOUT` (5s) |
| UploadStagingService recovery probe | `SHARE_RECOVERY_PROBE_TIMEOUT` (1s, preserves F-010) |
| UploadStagingService atomic rename | `STAGING_PROMOTE_TIMEOUT` (10s, with F-009 grace flag) |
| UploadStagingService.cleanup_staged | `CLEANUP_STAGED_TIMEOUT` (5s, preserves F-013) |
| Communication change_log poll (consumed by Communication) | `CHANGE_LOG_POLL_TIMEOUT` (30s) |
| SchedulerPort.stop drain | `JOB_SHUTDOWN_TIMEOUT` (10s, preserves current 10s) |
| WorkerPool.shutdown drain | `WORKER_POOL_DRAIN_TIMEOUT` (10s) |
| ImportApplicationService.commit_import overall | `IMPORT_OVERALL_TIMEOUT` (None — user-cancelable) |
| ExportApplicationService overall | `EXPORT_OVERALL_TIMEOUT` (None — user-cancelable) |
| secret_store fetch (consumed by PolicyProvider if applicable) | `SECRET_FETCH_TIMEOUT` (5s) |

### 19.3 Circuit breaker per operation

| Operation | Breaker name (registry from Cross-Cutting §14.3) |
|-----------|---------------------------------------------------|
| NotificationCycleService.run_cycle | `cycle.notification` |
| Communication outbound RPC default (consumed by Communication) | `comm.rpc_default` |
| Communication change_log polling (consumed by Communication) | `comm.changes_poll` |
| Communication upload staging RPC (consumed by Communication) | `comm.upload_staging` |
| secret_store fetch (consumed by PolicyProvider if applicable) | `secret_store.fetch` |

### 19.4 No ad-hoc retry loops

Per Cross-Cutting §17.1:
- ❌ `for attempt in range(N): try: ...; except: time.sleep(...)` in any Service.
- ❌ Hardcoded sleep + retry inline.
- ✅ `executor.execute(callable, policy=NAMED_POLICY)`.

### 19.5 No hidden breaker globals

Per Cross-Cutting §17.6:
- ❌ `breaker = CircuitBreaker(...)` at module level in any Service.
- ❌ `from utils.circuit_breaker import CircuitBreaker` direct in consumers.
- ✅ `breaker = self.breaker_registry.get('breaker.name')` via injected registry.

### 19.6 Failure classification

Per Cross-Cutting §13:
- `FailureClassifier.classify(exception)` → typed `FailureCategory`.
- Service's RetryPolicy declares retryable + non-retryable categories.
- Default registrations include AuthenticationError → AUTHENTICATION_FAILED → bypass_breaker.

### 19.7 Retry exhaustion behavior

Per Cross-Cutting §16.3:
- `RetryBudgetExhaustedError(final_exception, attempts_made, elapsed)` raised.
- Service catches; logs ERROR; surfaces typed Service-level error to caller.

### 19.8 Retry storm prevention

Per Cross-Cutting §16.2:
- `EXPONENTIAL_JITTER` for SMB + Communication policies.
- `overall_budget_seconds` caps per-call total.
- Circuit breaker as meta-protection.
- `SCHEDULER_RESCHEDULE_RETRY` budget + decay (Batch 07 / Snake.md 6.17 preserved).

### 19.9 Reliability is NOT implemented in Services

Per Cross-Cutting §22.1:
- Reliability primitive is a separate Shared Foundation Horizontal owner.
- Services consumes injected contracts (`RetryExecutor`, `CircuitBreakerRegistry`, `FailureClassifier`).
- Services may use existing `utils/circuit_breaker.py` as backing implementation via adapter pattern (Cross-Cutting §22.8).

### 19.10 Acceptance for Reliability consumption

- [ ] **Static check**: zero `for attempt in range(...)` retry patterns in Services modules.
- [ ] **Static check**: zero `time.sleep(` between exception and retry in Services.
- [ ] **Static check**: zero module-level `breaker = CircuitBreaker(` in Services.
- [ ] **Static check**: zero `from utils.circuit_breaker import` in Services consumers (use registry).
- [ ] **Test**: SMB transient error → retry per `SMB_FILE_OPERATION_RETRY`.
- [ ] **Test**: AuthenticationError → bypass_breaker; raises immediately.
- [ ] **Test**: ValidationError → no retry, no breaker count.
- [ ] **Test**: cycle breaker opens after threshold; cycle skips immediately when open.

---

## 20. Eventing Consumption Blueprint

### 20.1 EventPublisher injection

Every Application Service constructor receives `event_publisher: EventPublisher` (Protocol from `services/contracts/eventing.py`).

### 20.2 publish vs publish_after_commit

Per §6.3 + §6.4 + Cross-Cutting §7:
- State-changing events (after_commit_required=True descriptors) → `publish_after_commit(event, commit_hook)`.
- Diagnostic events (after_commit_required=False) → `publish(event)` immediate.

### 20.3 Event descriptor usage

ALL events use typed `EventDescriptor` from Cross-Cutting Primitives Event Registry (§6.1).

```
from services.contracts.eventing import EventPublisher, CASES_ADDED_DESCRIPTOR

event = CASES_ADDED_DESCRIPTOR.create_instance(
    payload=CaseAddedPayload(case_id=case_id, scope=scope, actor=context.actor, schema_version=1),  # canonical field per Configuration §6.4.1 (NOT `context.user`)
    correlation_id=context.correlation_id,  # canonical correlation per Configuration §6.4.1 (NOT `context.request_id` directly — use correlation_id field)
)
self.event_publisher.publish_after_commit(event, commit_hook=txn.commit_hook())
```

### 20.4 correlation_id

Set by Service to `context.request_id` (passed through from UI / RPC). Groups related events from one logical operation.

### 20.5 idempotency_key

Optional payload field. Used by cross-process subscribers (e.g., Communication transport) for dedup.

### 20.6 No raw event strings

- ❌ `event_bus.publish('case_added', {'case_id': 42})`.
- ❌ String literal event names anywhere in Services.
- ✅ `event_publisher.publish(CASES_ADDED_EVENT_INSTANCE(...))`.

### 20.7 Subscriber behavior in Services

If Service subscribes (e.g., PolicyProvider subscribes to SETTINGS_CHANGED):
- Use `EventSubscriber.subscribe(descriptor, handler, owner=self)`.
- Handler raises → Eventing isolates (other subscribers still notified).
- Handler does long work → submit to WorkerPool, return fast.

### 20.8 Event-after-commit tests

- [ ] simulated rollback ⇒ registered events DO NOT fire.
- [ ] simulated commit ⇒ events fire exactly once.
- [ ] simulated post-commit publish failure ⇒ ERROR logged; business state stays committed.

### 20.9 No direct event_bus imports

- ❌ `from utils import event_bus` in Services modules.
- ❌ `event_bus.publish(...)` direct calls.
- ❌ `event_bus.subscribe(...)` direct calls.

### 20.10 Services use cases mapped to events (cross-reference)

| Service use case | Event published | Pattern |
|------------------|----------------|---------|
| CaseApplicationService.create_case | `cases.added` | publish_after_commit |
| CaseApplicationService.update_case | `cases.updated` | publish_after_commit |
| CaseApplicationService.soft_delete_case | `cases.soft_deleted` | publish_after_commit |
| CaseApplicationService.restore_case | `cases.restored` | publish_after_commit |
| ImportApplicationService.commit_import | `import.completed` | publish_after_commit (resolves KNOWN LIMITATION) |
| ImportApplicationService.commit_import (failure) | `import.failed` | publish (immediate, no commit) |
| ImportApplicationService.commit_import (cancel) | `import.cancelled` | publish (immediate) |
| NotificationCycleService.run_cycle (per case) | `notification.dispatched` | publish (immediate, diagnostic) |
| NotificationCycleService.run_cycle (failure per case) | `notification.failed` | publish |
| DeadLetterService.enqueue | `dead_letter.added` | publish_after_commit |
| DeadLetterService.confirm_delivered | `dead_letter.delivered` | publish_after_commit |
| DeadLetterService.expire | `dead_letter.expired` | publish_after_commit |
| DeadLetterService overflow | `dead_letter.overflow` | publish (diagnostic) |
| NotificationCycleService.run_cycle (end) | `cycle.completed` | publish (diagnostic) |
| NotificationCycleService.reset_daily | `midnight_reset.requested` | publish (trigger event) |
| MaintenanceService.run_change_log_heartbeat | `heartbeat.triggered` | publish (trigger event; resolves Manifest §4.3 split) |
| MaintenanceService.run_auto_backup (success) | `backup.created` | publish (immediate) |
| MaintenanceService.run_auto_backup (fail) | `backup.failed` | publish (immediate) |
| MaintenanceService.run_purge_deletions | `deletions.purged` | publish (immediate, after Phase A commit + Phase B + Phase C) |
| MaintenanceService.run_disk_usage_check (transition / critical) | `db.health_degraded` | publish |
| MaintenanceService reconciliation surviving orphan | `maintenance.orphan_reconciliation_failed` | publish (canonical per Cross-Cutting §6.1 + §7.4.1 Batch 19F semantic split — `EventNames.MAINTENANCE_ORPHAN_RECONCILIATION_FAILED`; replaces the previous overload of `audit_log.failure` for Services orphan-reconciliation contexts) |
| Job adapter per job invocation | `job.started` / `job.completed` / `job.failed` / `job.cancelled` | publish |

### 20.11 Acceptance for Eventing consumption

- [ ] **Static check**: zero `from utils import event_bus` in Services modules.
- [ ] **Static check**: zero raw `event_bus.publish('` string literals.
- [ ] **Static check**: every state-changing event uses publish_after_commit.
- [ ] **Test**: Service mock EventPublisher; verify publish_after_commit called with correct descriptor + payload.
- [ ] **Test**: rollback path → publish_after_commit callback NOT invoked.
- [ ] **Test**: commit path → publish_after_commit callback invoked exactly once.

---

## 21. Communication Boundary Blueprint

### 21.1 Communication calls Application Services

Per Architecture §6.13:
- RPC endpoints in Communication layer:
  1. Authenticate.
  2. Build IdentityContext (Communication composes user/ip/scope).
  3. Deserialize input.
  4. Call Application Service.
  5. Serialize output.

### 21.2 Services do NOT import server / rpc_app

Per Architecture §20.3 + Manifest §6:
- ❌ `from server import rpc_app` in any Service.
- ❌ `rpc_app.*` calls.
- ❌ HTTP / RPC mechanics.

### 21.3 IdentityContext from Communication

Per §9.5 + Configuration future §11:
- Communication constructs IdentityContext with real user/ip/scope.
- Services receives as method parameter.

### 21.4 Long-running job request / status boundary

For long-running ops (import, export, backup):
- Communication endpoint submits via Application Service; receives result synchronously OR via job_id (if async).
- Sync pattern (current default): Communication waits for Application Service to return.
- Async pattern (future enhancement): Communication submits via WorkerPool; returns job_id; client polls separate status endpoint.

**Open Question §31.6**: dedicated long-running async job status API — left for Communication/future.

### 21.5 Upload staging boundary

Per §17.2 + Architecture §13.12:
- Communication's api_client imports UploadStagingService via Services-exported port (NOT direct `utils.upload_staging` import).
- Communication owns transport; Services owns staging orchestration.

### 21.6 Cross-process events blocked pending Communication/future

Per Cross-Cutting §8 + §21.3:
- Cross-process delivery transport (HTTP polling / SSE / WebSocket / outbox) = Communication/future.
- In-process events work immediately.
- Until Communication/future designs cross-process eventing, falls back to legacy `change_listener` polling.

### 21.7 No _RemoteModule

Per Manifest §6 sys.modules monkey-patch removal anti-pattern:
- Services do NOT depend on Communication mutating module references.
- API contract via Application Services only.

### 21.8 Acceptance for Communication boundary

- [ ] **Static check**: zero `from server` imports in Services modules.
- [ ] **Static check**: zero `rpc_app.*` calls in Services.
- [ ] **Test**: RPC endpoint delegates to Application Service (mock verifies).
- [ ] **Test**: Communication subscriber receives Service events → emits change_log row.
- [ ] **Test**: heartbeat job publishes event → Communication subscriber records (verifies Manifest §4.3 split).

---

## 22. UI Boundary Blueprint

### 22.1 UI calls Application Services

Per Architecture §6.12 + §19:
- record_form → CaseApplicationService.create_case / update_case.
- cases_table → CaseQueryService.list_cases.
- import_wizard → ImportApplicationService.analyze_import / commit_import.
- export_action → ExportApplicationService.export_excel / export_ical.
- manual_check → NotificationCycleService.run_manual_cycle.

### 22.2 UI receives typed results

Per Architecture §19.2:
- Services return typed result DTOs (SaveResult / CaseListResult / ImportResult / ExportResult / CycleResult).
- UI displays.

### 22.3 UI subscribes to events

UI subscribes via injected `EventSubscriber`:
- `cases.added` / `cases.updated` → table refresh.
- `import.completed` / `import.failed` → wizard finish dialog.
- `cycle.completed` / `notification.dispatched` → status indicator.
- `circuit_breaker.opened` / `closed` → status icon change.
- `db.health_degraded` → alert banner.
- `backup.created` → toast notification.

### 22.4 UI owns display

Per Architecture §19.3:
- UI implements `NotificationDisplayAdapter` (per §13.4).
- UI marshals to UI thread internally.
- UI's adapters live in UI module (NOT Services).

### 22.5 NotificationDisplayAdapter

Per §13.4: UI implements Protocol from `services/contracts/notification_display.py`.

### 22.6 Progress adapter

Per §11.10:
- UI provides ProgressCallback that marshals updates into UI thread.
- UI's implementation NOT in Services core.

### 22.7 Cancellation requests

Per §11.2 + §11.11:
- UI provides CancelToken to long-running Services.
- UI signals cancellation via `cancel_token.request()` on user click.

### 22.8 No PyQt in Services core

Per Architecture §19.4 + §10.1 of architecture:
- Zero `from PyQt6` imports in Services modules other than UI adapter implementations.

### 22.9 No UI direct BL/DB imports

Per Architecture §19.1:
- UI does NOT import: cases_db, history_db, column_meta_db, logic, event_bus direct, settings_db direct.
- UI calls Application Services only.

### 22.10 Acceptance for UI boundary

- [ ] **Static check**: zero `from PyQt6` imports in Services modules (other than UI adapter implementation that lives in UI module).
- [ ] **Static check**: zero direct `notifier.show` calls outside UI adapter.
- [ ] **Static check**: zero `tray.show_balloon` calls in Services (use event publication).
- [ ] **Test**: UI cancel request → Service exits gracefully + ROLLBACK if applicable.
- [ ] **Test**: Service progress → UI receives updates (via callback).

---

## 23. Logging / Diagnostics Boundary Blueprint

### 23.1 Services emits events / log requests

- Services publishes typed events (per §20.10) — Logging subscribes for observability.
- Services calls Logging contract (NOT Sentry direct) for ERROR-level failures.
- Services does NOT format log messages or choose sinks.

### 23.2 Logging owns formatting / sinks / diagnostics

- Per Logging future (TBD): Logging owns log line formatting, sinks (file/Sentry/syslog), diagnostic payload schema.
- Services emits structured data; Logging formats.

### 23.3 Services does NOT own Logging infrastructure

- ❌ `from utils.logger import setup_logging` in Services.
- ❌ `from utils import sentry_setup` direct in Services (Logging contract handles forwarding).
- ❌ Direct `logger.info(...)` / `logger.error(...)` patterns inline (use injected Logger contract).

### 23.4 Audit vs events distinction

Per Manifest §4.1 + §6.3:
- **Audit** is permanent forensic record stored by Database (atomic with business operation).
- **Events** are transient observability + UI refresh triggers.
- Audit ≠ events; Logging subscribes to events for log lines + metrics, but audit is separate Database concern.

### 23.5 Metrics required from Services

Logging primitive subscribes to Service events to compute:
- Cycle duration p95/p99 (from CYCLE_COMPLETED).
- Notifications dispatched per hour (from NOTIFICATION_DISPATCHED).
- Dead-letter queue depth (from DEAD_LETTER_ADDED / DELIVERED / EXPIRED).
- Backup success rate (from BACKUP_CREATED / BACKUP_FAILED).
- Job duration distribution (from JOB_COMPLETED).
- Job failure rate (from JOB_FAILED).
- Reliability retry exhaustion rate (from RETRY_EXHAUSTED — published by Reliability primitive).

### 23.6 Job health events

Per Cross-Cutting §11.15:
- `JOB_STARTED` / `JOB_COMPLETED` / `JOB_FAILED` / `JOB_CANCELLED` per job invocation.
- Logging captures for observability.

### 23.7 Subscriber failure events

Per Cross-Cutting §5.13 + §9:
- `EVENTING_SUBSCRIBER_FAILED` published by Eventing primitive on subscriber exception.
- Logging captures + WARN log + Sentry forward.

### 23.8 Acceptance for Logging boundary

- [ ] **Static check**: zero `from utils.logger import setup_logging` in Services.
- [ ] **Static check**: zero `from utils import sentry_setup` direct in Services.
- [ ] **Test**: Logging primitive subscribes to all Service events; metrics counters increment correctly.
- [ ] **Test**: cycle.completed event published → Logging metric counter increments.

---

## 24. Lifecycle Boundary Blueprint

### 24.1 What Services needs from Lifecycle

Lifecycle composition root constructs and wires the dependency graph at boot:
1. Construct ConfigStore (Configuration future).
2. Construct EventPublisher / EventSubscriber (Eventing primitive).
3. Construct RetryExecutor / CircuitBreakerRegistry / FailureClassifier (Reliability primitive).
4. Construct ClockProvider (BL contract).
5. Construct File Safety primitive (Shared Foundation).
6. Construct Database connection / Repository instances.
7. Construct AuditWriter (Database contract).
8. Construct PolicyProvider (Services helper, wraps ConfigStore).
9. Construct WorkerPool.
10. Construct FileService, UploadStagingService.
11. Construct DeadLetterService → invoke `dead_letter_service.hydrate()` BEFORE scheduler.
12. Construct NotificationDispatcher (Services side; UI provides adapter).
13. Construct CaseApplicationService, CaseQueryService, ImportApplicationService, NotificationCycleService, MaintenanceService, ExportApplicationService.
14. Construct JobRegistry → load default job descriptors.
15. Construct SchedulerPort (APScheduler adapter); register jobs from registry.
16. Subscribe Logging to events.
17. Subscribe UI to events (UI module owns subscription wiring).
18. Subscribe Communication to cross-process events (Communication side).
19. Start scheduler.

### 24.2 Boot order dependencies

Critical orderings:
- **PolicyProvider before any Application Service** (Services need it injected).
- **EventPublisher before any Application Service** (Services need it injected).
- **Repository instances before Application Services** (Services need them injected).
- **DeadLetterService.hydrate() BEFORE scheduler.start()** (so first cycle sees persisted entries).
- **Subscribers wired BEFORE first event** (so initial events not lost).
- **Scheduler.start() LAST** (so all dependencies ready before jobs fire).

### 24.3 Start hooks

Services exposes initialization hooks via Lifecycle contract:
- `dead_letter_service.hydrate()` — boot-time load.
- `scheduler.register_job(descriptor)` per job descriptor.
- `scheduler.start()` — final start.

Services does NOT own boot ordering — Lifecycle composes.

### 24.4 Stop hooks

Services exposes stop hooks via Lifecycle contract:
- `scheduler.stop(timeout_seconds=10)`.
- `worker_pool.shutdown(timeout_seconds=10)`.
- `dead_letter_service.shutdown()`.
- Application Services may have specific cleanup (rare).

Services does NOT own shutdown ordering — Lifecycle composes.

### 24.5 Hydrate DeadLetterService

Lifecycle invokes `dead_letter_service.hydrate()` AFTER Database is initialized but BEFORE scheduler starts. Ensures first cycle sees persisted dead-letter entries.

### 24.6 Start scheduler

Lifecycle invokes `scheduler.start()` LAST in boot sequence.

### 24.7 Stop scheduler

Lifecycle invokes `scheduler.stop(timeout_seconds=10)` FIRST in shutdown sequence (before worker_pool.shutdown — jobs running in workers must complete or cancel before pool drains).

### 24.8 Drain WorkerPool

After scheduler stops accepting new jobs, Lifecycle invokes `worker_pool.shutdown(timeout_seconds=10, drain=True)`.

### 24.9 No final boot order design here

Per process rule §14: Lifecycle/future owns final boot/shutdown order design. This file declares Services dependencies; Lifecycle/future composes.

### 24.10 Acceptance for Lifecycle boundary

- [ ] Services declares all required dependencies in module documentation.
- [ ] Services declares start_hooks + stop_hooks list.
- [ ] DeadLetterService.hydrate() is idempotent (Lifecycle may call multiple times safely).
- [ ] Scheduler.stop(timeout_seconds=10) drains within bound.
- [ ] WorkerPool.shutdown(timeout_seconds=10, drain=True) drains within bound.

---

## 25. Error / Failure / Recovery Blueprint

| Failure | Services behavior | Owner | Retry policy | Transaction behavior | Event / logging | User-visible? |
|---------|-------------------|-------|--------------|----------------------|-----------------|---------------|
| **Scheduler job failure (generic)** | SchedulerPort adapter catches; logs; forwards to Sentry via Logging | Services + Reliability | Per JobDescriptor.retry_policy_name (often NO_RETRY) | N/A (next tick = implicit retry for most maintenance) | JOB_FAILED event | NO (unless breaker opens) |
| **Check cycle failure (generic)** | NotificationCycleService catches; breaker.record_failure; releases lock | Services + Reliability | NO_RETRY (cycle has its own breaker) | N/A | CIRCUIT_BREAKER_OPENED if threshold hit | NO (unless breaker opens; UI status changes) |
| **AuthenticationError in cycle** | Catch; do NOT increment breaker (Batch 10) | Services | bypass_breaker=True | N/A | Auth-specific event | YES (UI prompts re-auth) |
| **Notification dispatch failure** | BL.classify_dead_letter → DeadLetterService.enqueue | Services + BL | DEAD_LETTER_DISPATCH_RETRY (next eligible cycle) | N/A | DEAD_LETTER_ADDED post-commit | NO (silent retry) |
| **Mark-notified failure** | BL.classify_dead_letter → DeadLetterService.enqueue + skip dispatch | Services + BL + Database | DEAD_LETTER_DISPATCH_RETRY | Per Repository (atomic) | DEAD_LETTER_ADDED post-commit | NO |
| **Dead-letter persistence failure** | Log WARN + in-memory continues (best-effort persistence) | Services + Database | N/A (in-memory authoritative) | Per add: separate transaction | Internal log only | NO |
| **Dead-letter overflow** | Partial fill + WARN log + DEAD_LETTER_OVERFLOW event | Services | N/A | N/A | DEAD_LETTER_OVERFLOW event | NO (operator concern) |
| **Import validation failure (per row)** | Append to ValidationResult.errors / warnings; processing continues | Services + BL | NO_RETRY (validation deterministic) | N/A | None per-row; aggregated in result | YES (UI issue inspector) |
| **Import: fixable_items present** | Reject before transaction (F-020) | Services | NO_RETRY | N/A (no transaction yet) | IMPORT_FAILED event | YES (UI prompts user to fix) |
| **Import transaction failure** | ROLLBACK + ImportFailedError raised + backup_path included | Services + Database | NO_RETRY (user re-analyzes after fix) | ROLLBACK | IMPORT_FAILED event (immediate) | YES (user sees error + backup path) |
| **Import generation mismatch** | StaleSnapshotError → ImportFailedError → user re-analyzes | Services + Database | NO_RETRY | ROLLBACK | IMPORT_FAILED with reason=STALE_SNAPSHOT | YES |
| **Pre-import backup primary fails** | Database fallback (F-38) → returns backup_path | Database | Internal F-38 fallback | N/A (no DB transaction yet) | BACKUP_FALLBACK_USED event | NO (transparent to user) |
| **Pre-import backup primary + fallback fail** | BackupRequiredError → ImportFailedError → import aborts BEFORE transaction | Database raises; Services aborts | NO_RETRY | N/A (no transaction opened) | DB_HEALTH_DEGRADED event | YES (user prompted for free disk) |
| **File staging failure** | Raise classified exception (ShareUnreachable / NotFound / etc.) | Services | Per Reliability `UPLOAD_STAGING_RETRY` | N/A | Internal log + classified exception | YES (UI shows tailored remediation) |
| **File copy failure (CaseApplicationService)** | Append warning to SaveResult.file_warnings; continue (DB-row authoritative) | Services | Per Reliability `SMB_FILE_OPERATION_RETRY` | DB row commits before files | Internal log | YES (warnings displayed) |
| **File copy fail + DB update fail (compensating)** | CLI-14/CAS-01 compensating delete via FileService.delete_orphans | Services + FileService | NO | DB row reverted (Repository transaction) | Internal log | YES (typed error) |
| **Export write failure** | Raise + delete partial file | Services | EXPORT_WRITE_RETRY | Partial file deleted | Internal log + EXPORT_FAILED event | YES (error dialog) |
| **Backup failure (auto_backup)** | Log + Sentry forward + DB_HEALTH_DEGRADED on secondary copy fail; next tick retries | Services + Database | BACKUP_RETRY (1 attempt; next tick = implicit retry) | N/A | BACKUP_FAILED + DB_HEALTH_DEGRADED events | NO (unless health degraded) |
| **Purge: DB success + file delete failure (Phase B partial)** | FileService records per-case failure; Phase C reconciliation surfaces; `maintenance.orphan_reconciliation_failed` (canonical per Cross-Cutting §6.1 Batch 19F split) for stuck folders | Services + FileService | NO direct (Phase C reconciliation handles next run too) | Phase A committed; Phase B partial | `maintenance.orphan_reconciliation_failed` per stuck folder; `deletions.purged` with surviving_orphan_count > 0 | NO (operator concern) |
| **Purge: DB purge failure (Phase A)** | ROLLBACK; do NOT proceed to Phase B; log + Sentry; retry next tick | Services + Database | Implicit (next tick) | ROLLBACK Phase A | Internal log + Sentry | NO |
| **Purge: file delete success + DB purge fails later** | Cannot happen: Phase A commits first; if Phase A fails, Phase B never starts | N/A (impossible by design) | N/A | N/A | N/A | N/A |
| **Policy retrieval failure (PolicyProvider)** | Use last-known-good cached policy + WARN; retry next call | Services PolicyProvider | Implicit (next call) | N/A | Internal log | NO |
| **IdentityContext missing** | Raise IdentityRequiredError; reject operation | Services | NO | N/A (no operation started) | Internal log | YES (Communication returns 401) |
| **Database unavailable** | Raise DatabaseUnavailableError → caller decides | Services + Database | Per Reliability (Database internal) | N/A | DB_HEALTH_DEGRADED event | YES (UI shows degraded) |
| **Communication disconnected (client mode)** | Job not registered (CLIENT_FORBIDDEN); UI shows disconnected state | Communication + UI | N/A | N/A | CommunicationDisconnected event | YES |
| **Eventing unavailable** | Best-effort: log + continue (event publication is observability, not state) | Services + Eventing | NO (event lost) | N/A | Internal log | NO |
| **Reliability policy missing** | KeyError raised at startup OR at first use; fail fast | Services + Reliability | N/A | N/A | Boot failure | YES (boot fails) |
| **Cancellation request mid-job** | Cooperative cancellation at next boundary + ROLLBACK if applicable | Services + WorkerPool | NO (user-initiated) | ROLLBACK if transaction open | Job-specific event | YES |
| **Shutdown mid-job** | Cooperative cancellation + bounded drain; log if exceeded timeout | Services + WorkerPool + Lifecycle | NO (process exiting) | ROLLBACK if transaction open | Internal log | NO (process exiting) |

### 25.1 Failure isolation principle

A failure in one Application Service operation MUST NOT cascade to unrelated operations. Each operation is isolated; each job is isolated; each event subscriber is isolated.

### 25.2 No silent partial failures

Per Architecture §23.3 + Manifest §6:
- Surface as warning in result DTO (file_warnings, validation warnings).
- Publish events per context (canonical names per Cross-Cutting §6.1 + §7.4.1 EventNames):
  - `dead_letter.added` — dead-letter queue add (Services).
  - `maintenance.orphan_reconciliation_failed` — Services Phase C orphan reconciliation alert (Batch 19F Semantic B).
  - `db.health_degraded` — Database health degradation (Database).
  - Note: `audit_log.failure` (Semantic A — Database BUG-06 audit-write threshold) is **NOT** published from Services contexts; that is Database-internal.
- Raise typed exception (ImportFailedError, BackupRequiredError, etc.).
- NEVER silently log-and-forget.

### 25.3 Sentry forwarding

Every uncaught exception in Services forwarded to Sentry via Logging contract (Batch 07 / Snake.md 6.7 preserved at adapter / Logging level).

---

## 26. Testing Blueprint

| Guarantee | Test Type | What it proves | Required before coding? |
|-----------|-----------|----------------|-------------------------|
| **No SQL in Services** | Static / CI grep | Architectural boundary enforced | YES |
| **No PyQt in Services core** | Static / CI grep | UI boundary enforced | YES |
| **No `from server.rpc_app` in Services** | Static / CI grep | Communication boundary enforced | YES |
| **No raw config imports in Services** | Static / CI grep | Configuration boundary enforced | YES |
| **No `event_bus` direct imports in Services** | Static / CI grep | Eventing primitive boundary enforced | YES |
| **No ad-hoc retries in Services** | Static / CI grep | Reliability primitive boundary enforced | YES |
| **No CircuitBreaker(...) module globals in Services** | Static / CI grep | Reliability primitive boundary enforced | YES |
| **No `_dead_letter` global in BL** | Static / CI grep | Dead-letter ownership boundary | YES |
| **No `database.get_connection()` in Services** | Static / CI grep | Database boundary enforced | YES |
| **Application Service thin orchestration** | Code review + complexity metric | Decomposition discipline | YES |
| **CaseApplicationService.create_case full flow** | Integration | Repository read → BL evaluate → Repository write → event published | YES |
| **CaseApplicationService.update_case OCC** | Integration | VersionConflictError raised typed; no silent retry | YES |
| **CaseApplicationService compensating delete** | Integration | DB update fails after copy → orphans deleted | YES |
| **CaseQueryService enrichment** | Integration | Repository returns raw rows; Service computes status via BL | YES |
| **Import atomic rollback** | Integration | 1 invalid row mid-batch → entire ROLLBACK | YES |
| **Pre-import backup failure aborts** | Integration | Both layers fail → ImportFailedError BEFORE transaction | YES |
| **Generation guard mismatch aborts** | Integration | Metadata change → StaleSnapshotError | YES |
| **import.completed after commit only** | Integration + mock | Mock verifies post-commit hook fires after txn commit | YES |
| **import.completed not pre-commit** | Integration | Simulated rollback → event NOT fired | YES |
| **NotificationCycle no overlap** | Concurrency | 2 concurrent triggers → second skips | YES |
| **Mark-notified/dispatch failure → dead-letter** | Integration + mock | BL.classify_dead_letter called → DeadLetterService.enqueue | YES |
| **EXPIRED behavior preserved through BL** | Integration + mock | EXPIRED case notified every cycle (BL decision preserved) | YES |
| **DeadLetterService.hydrate idempotent** | Unit | Second call no-op | YES |
| **DeadLetterService.confirm_delivered (CLI-06)** | Integration | Removes from persistence ONLY after confirmation | YES |
| **DeadLetterService restart hydration** | Integration | Process restart → entries restored from Database | YES |
| **DeadLetterService overflow partial-fill** | Unit | HI-3 preserved: partial fill, log overflow | YES |
| **Scheduler role restrictions** | Integration | Client mode boot → CLIENT_FORBIDDEN jobs not registered | YES |
| **Scheduler adapter swap** | Contract | APScheduler ↔ in-memory adapter → all jobs work | YES |
| **WorkerPool bounded drain** | Concurrency | shutdown(timeout=N) → workers drain within N | YES |
| **CancelToken rollback** | Integration | cancel mid-import → ROLLBACK + (0,0,0,0) | YES |
| **Purge DB-row atomic + filesystem coordinated** | Integration | Phase A atomic; Phase B coordinated; Phase C reconciliation | YES |
| **Purge crash between Phase A and Phase B** | Failure-injection | Next-run reconciliation cleans up orphan + publishes `maintenance.orphan_reconciliation_failed` (canonical per Cross-Cutting §6.1 Batch 19F split — NOT `audit_log.failure`) | YES |
| **UploadStaging path traversal blocked** | Unit | Traversal attempt → File Safety primitive rejects | YES |
| **UploadStaging F-011 heartbeat preserves active upload** | Concurrency | Cleanup_orphans during active upload → heartbeat protects (KNOWN LIMITATION preserved) | YES |
| **Reliability policy used (not ad-hoc retry)** | Static / CI grep + integration | RetryExecutor invoked with named policy | YES |
| **EventPublisher used (not raw event_bus)** | Static / CI grep + integration | publisher.publish_after_commit invoked correctly | YES |
| **R5-4 heartbeat split** | Integration | heartbeat.triggered event published → Communication subscriber records change_log row | YES |
| **PolicyProvider generation freshness** | Integration | settings change → SETTINGS_CHANGED event → next get_X returns fresh generation | YES |
| **F-31 lock snapshot preserved (cycle + scheduler)** | Concurrency | Re-init while running → no lock-instance mismatch | YES |
| **CB-01 invariant preserved** | Concurrency | Concurrent record_failure + try_reset → invariant holds | YES (Reliability primitive test) |
| **Auth bypass preserved (Batch 10)** | Integration | AuthenticationError → breaker count NOT incremented | YES |
| **Sentry forwarding** | Integration + mock | Uncaught exception → Sentry.capture_exception called via Logging contract | YES |

### 26.1 Test categories defined

- **Unit**: pure function / class behavior in isolation. Mock all dependencies.
- **Integration**: Application Service end-to-end with mocked Repository / BL OR real ephemeral test instances.
- **Contract**: verifies Protocol conformance for adapters (e.g., SchedulerPort APScheduler vs in-memory both satisfy contract).
- **Static / CI grep**: ruff/grep CI checks for forbidden patterns.
- **Failure-injection**: simulated failure modes (network down, disk full, transaction rollback, mid-flight crash).
- **Concurrency**: multi-thread scenarios (cycle overlap, breaker state under contention, F-31 lock pattern).
- **Shutdown / cancellation**: bounded drain, cooperative cancellation, transaction rollback on cancel.

### 26.2 Test infrastructure required

- **In-memory Repository fakes** (per Database future test patterns).
- **Mock EventPublisher / EventSubscriber** (records published events for assertion).
- **Mock RetryExecutor** (records calls; configurable success / failure).
- **Mock CircuitBreakerRegistry** (configurable state).
- **In-memory SchedulerPort adapter** (synchronous trigger_now for deterministic tests).
- **TestClockProvider** (time freezing + advancement).
- **TestPolicyProvider** (configurable policies + generation mutation).

### 26.3 Test order recommendation

1. Static / CI checks first (cheapest, fastest, prevent boundary violations).
2. Unit tests for each Application Service (orchestration logic).
3. Contract tests for adapters (Protocol conformance).
4. Integration tests with mocks (full flow).
5. Failure-injection tests (rollback, crash recovery).
6. Concurrency tests (overlap, locks, races).
7. Shutdown / cancellation tests.
8. End-to-end tests with real Database (smaller subset, slower).

---

## 27. Static / CI Enforcement Blueprint

### 27.1 Forbidden patterns (CI greps fail build)

| Pattern | Where | Reason |
|---------|-------|--------|
| `from PyQt6` | Services modules (except UI adapter implementations in UI module) | UI boundary |
| `from server` | Services modules | Communication boundary |
| `rpc_app.` | Services modules | Communication boundary |
| `from utils import event_bus` | Services modules | Eventing primitive boundary |
| `event_bus.publish('` | Services modules | Use EventPublisher with descriptor |
| `event_bus.subscribe(` | Services modules | Use EventSubscriber |
| `from utils import app_config` | Services modules | Configuration boundary |
| `from utils import settings_db` | Services modules | Configuration boundary |
| `from utils import setting_keys` | Services modules | Configuration boundary |
| `from utils import local_settings` | Services modules | Configuration boundary |
| `from utils import secret_store` | Services modules | Configuration / Security boundary |
| `database.get_connection()` | Services modules | Database boundary |
| `conn.execute(` | Services modules | Database boundary |
| Raw SQL strings (`SELECT ` / `INSERT ` / `UPDATE ` / `DELETE FROM `) | Services modules | Database boundary |
| `BEGIN IMMEDIATE` / `BEGIN EXCLUSIVE` | Services modules | Transaction primitive owned by Database |
| `for attempt in range(` | Services modules (Reliability primitive exception) | Reliability primitive boundary |
| `time.sleep(` near retry patterns | Services modules | Reliability primitive boundary |
| `date.today()` / `time.time()` for business decisions | Services modules | ClockProvider injection |
| `CircuitBreaker(` constructor | Services modules | Reliability primitive boundary |
| `from utils.circuit_breaker import` | Services modules | Reliability primitive boundary |
| `_dead_letter` module-level | BL modules + Services modules outside DeadLetterService | Dead-letter ownership |
| `from modules.cases_db import _` | Services modules | Repository contract boundary |
| `import sqlite3` | Services modules | Database boundary |
| `sqlite3.connect(` | Services modules | Database boundary |
| `from apscheduler` | Services modules outside `scheduler_adapter_apscheduler.py` | Scheduler abstraction |
| `os.path.join` for case folders | Services modules outside FileService internals | File Safety primitive |
| `notifier.show(` direct | Services modules | NotificationDispatcher port |
| `tray.show_balloon(` | Services modules | Event publication |

### 27.2 Module size enforcement

- Per-file warning: > 500 lines (CI WARN).
- Per-file failure: > 800 lines (CI FAIL).

### 27.3 Boundary import enforcement

CI tool (e.g., custom Python AST checker OR `import-linter`):
- Verifies `services/application/` modules do NOT import `services/jobs/`.
- Verifies `services/workers/` does NOT import `services/application/`.
- Verifies `services/contracts/` is import-only at boundary (no concrete impl).

### 27.4 BL rule duplication detection

CI tool greps Services bodies for code patterns matching BL function names:
- Patterns suggesting deadline classification logic in Services → fail.
- Patterns suggesting notification eligibility logic → fail.
- Patterns suggesting date parsing → fail.
- Patterns suggesting dedup key construction → fail.

### 27.5 Event-after-commit enforcement

CI tool checks: every `event_publisher.publish(...)` call for descriptor with `after_commit_required=True` must be wrapped in `publish_after_commit` instead. AST-based check.

### 27.6 Acceptance for static / CI enforcement

- [ ] All forbidden patterns covered by ruff custom rules OR `import-linter` config OR custom AST checker.
- [ ] CI fails build on any forbidden pattern.
- [ ] CI greps run BEFORE pytest (fail fast on boundary violations).

---

## 28. Build Sequencing for Later Coding

> **هذا تَتابُع منطقي، ليس قائمة tasks. كل خُطوَة تَعتمد على ما قبلها.**

### Step 1: Service result / error models

**File**: `services/results/service_results.py` + `service_errors.py`.

**Why first**: every Service signature consumes these. Unblocks all subsequent steps.

**Dependencies**: stdlib (frozen dataclass + Enum).

**Proven before next step**: 
- All result DTOs are frozen.
- All errors extend `ServiceError`.
- Round-trip pickle test (cross-thread safety).

### Step 2: Identity + Policy + Contracts foundation

**Files**: `services/identity/context_models.py`, `services/policies/policy_models.py`, `services/contracts/*`.

**Why next**: every Application Service depends on IdentityContext + PolicyProvider Protocol + Repository Protocols.

**Dependencies**: Step 1.

**Proven**: 
- IdentityContext immutable.
- SYSTEM_CONTEXT singleton verified.
- All Protocols defined as `typing.Protocol`.
- Policy DTOs frozen with generation field.

### Step 3: PolicyProvider adapter

**File**: `services/policies/policy_provider.py`.

**Why next**: Application Services depend on PolicyProvider injection. Must wrap Configuration ConfigStore via contract.

**Dependencies**: Steps 1-2 + Configuration future ConfigStore Protocol.

**Proven**:
- PolicyProvider returns frozen policies.
- SETTINGS_CHANGED subscription invalidates cache.
- Generation freshness test.

### Step 4: Worker / Cancellation / Progress primitives

**Files**: `services/workers/*`.

**Why next**: many Application Services accept CancelToken + ProgressCallback.

**Dependencies**: stdlib + concurrent.futures.

**Proven**:
- CancelToken thread-safe.
- ProgressCallback Protocol implementations work.
- WorkerPool bounded drain test.

### Step 5: FileService

**File**: `services/files/file_service.py`.

**Why next**: CaseApplicationService depends on FileService.

**Dependencies**: Steps 1-4 + File Safety primitive + Reliability primitive.

**Proven**:
- SMB retry via Reliability `SMB_FILE_OPERATION_RETRY`.
- Atomic copy via `ATOMIC_FILE_REPLACE_RETRY`.
- Path containment via File Safety.
- Cache invalidation (FB-002).

### Step 6: CaseApplicationService

**File**: `services/application/case_service.py`.

**Why now**: foundational Application Service; replaces current `case_service.py` violations.

**Dependencies**: Steps 1-5 + Repository contracts (mocked initially) + BL.validate_case_row + Eventing.

**Proven**:
- Create / update / restore / soft-delete flows.
- F-21 batched updates.
- F-22 real version read.
- CR-3 chain version threading.
- CLI-14 / CAS-01 compensating delete.
- CASES_ADDED / UPDATED published post-commit.

### Step 7: CaseQueryService

**File**: `services/application/case_query_service.py`.

**Why now**: simpler than Case CRUD; isolated read path.

**Dependencies**: Steps 1-3 + Repository contracts + BL.classify.

**Proven**:
- Repository returns raw rows; Service enriches via BL.
- No status logic in Service body.

### Step 8: ImportApplicationService + import_pipeline support

**Files**: `services/application/import_service.py` + `services/import_pipeline/*`.

**Why now**: unblocks import migration; resolves caller-publishes IMPORT_COMPLETED KNOWN LIMITATION.

**Dependencies**: Steps 1-7 + Database atomic_import_transaction contract + BackupService contract + BL.validate_case_row + BL.compute_dedup_key.

**Proven**:
- CR-01 atomic import.
- Cancel = ROLLBACK.
- IMPORT_COMPLETED published post-commit.
- Generation guard.
- F-38 backup integration.

### Step 9: NotificationDispatcher port + UI adapter contract

**Files**: `services/notifications/dispatcher_port.py` + `services/contracts/notification_display.py`.

**Why now**: NotificationCycleService needs dispatcher.

**Dependencies**: Steps 1-2.

**Proven**:
- Protocol definitions complete.
- Default mock dispatcher for tests works.

### Step 10: DeadLetterService

**File**: `services/dead_letter/service.py`.

**Why now**: NotificationCycleService depends on it. Resolves BL `_dead_letter` violation.

**Dependencies**: Steps 1-3 + DeadLetterRepository contract + BL.classify_dead_letter.

**Proven**:
- Hydrate idempotency.
- Capacity overflow partial-fill (HI-3).
- Confirm-delivered removal (CLI-06).
- Restart hydration.
- Midnight reset clear.

### Step 11: NotificationCycleService

**File**: `services/application/notification_cycle_service.py`.

**Why now**: orchestrates cycle replacing logic.run_check_cycle.

**Dependencies**: Steps 1-10 + Repository.mark_notified_batch + BL.classify + BL.decide_notification + CircuitBreakerRegistry.

**Proven**:
- Full cycle integration test.
- 2 concurrent triggers → second skips.
- Dispatch fails → dead-letter enqueued.
- Mark-notified fails → dead-letter enqueued.
- EXPIRED case notified every cycle.
- AuthenticationError → breaker NOT incremented.

### Step 12: JobRegistry + JobDescriptor

**Files**: `services/jobs/job_registry.py`.

**Why now**: scheduler adapter consumes registry.

**Dependencies**: Step 1.

**Proven**:
- Declarative job registration.
- Default jobs loaded.
- Role filtering.

### Step 13: SchedulerPort + in-memory adapter

**Files**: `services/jobs/scheduler_port.py` + `services/jobs/scheduler_adapter_in_memory.py`.

**Why now**: in-memory adapter enables testing without APScheduler.

**Dependencies**: Steps 1, 4, 12.

**Proven**:
- Port Protocol defined.
- In-memory adapter satisfies contract.
- Adapter-swap test passes.

### Step 14: APScheduler adapter

**File**: `services/jobs/scheduler_adapter_apscheduler.py`.

**Why now**: production scheduling backing.

**Dependencies**: Step 13.

**Proven**:
- F-31 lock snapshot preserved.
- F-31b refuse re-init.
- Sentry forwarding.
- EVENT_JOB_MISSED reschedule with budget + decay.
- Adapter satisfies SchedulerPort contract.

### Step 15: MaintenanceService

**File**: `services/application/maintenance_service.py`.

**Why now**: replaces scheduler.py inline implementations.

**Dependencies**: Steps 1-14 + BackupService + DiskUsageService + OptimizeService + HistoryRepository + FileService + UploadStagingService.

**Proven**:
- Auto backup integration.
- Purge: Phase A + Phase B + Phase C (corrected scoped purge).
- Heartbeat trigger via event (Manifest §4.3 split).
- Disk threshold state machine.

### Step 16: UploadStagingService

**File**: `services/files/upload_staging_service.py`.

**Why now**: shared with Communication; can be developed before Communication migration.

**Dependencies**: Steps 1-4 + File Safety + Reliability + WorkerPool.

**Proven**:
- Phase 4 atomic quarantine.
- F-011 heartbeat as KNOWN LIMITATION + tripwire.
- F-009 grace + flag.
- Classified probe exceptions.
- Path traversal blocked.

### Step 17: ExportApplicationService

**File**: `services/application/export_service.py` + `services/export/formatters/*`.

**Why now**: independent of cycle; can be added late.

**Dependencies**: Steps 1-7 + File Safety + Reliability + ClockProvider.

**Proven**:
- Excel formula injection escape.
- iCal stable UID.
- Round-trip with importer.
- Cancel mid-export deletes partial file.

### Step 18: Static checks + CI integration

**Files**: ruff config + custom AST checker + import-linter config.

**Why now**: catches all forbidden patterns from §27.

**Dependencies**: All previous steps (so checks have something to verify).

**Proven**:
- Every forbidden pattern caught by static check.
- CI fails build on violation.

### Step 19: Full integration tests

**Why last**: requires all components in place.

**Dependencies**: All steps.

**Proven**:
- End-to-end Application Service flows.
- Failure-injection scenarios.
- Concurrency scenarios.
- Shutdown / cancellation scenarios.

### Step 20: Migration cutover

**Why**: replace current `case_service.py` / `notifier.py` / `import_writer.py` / `scheduler.py` callsites.

**Dependencies**: All previous steps + parity tests.

**Proven**:
- Parity test: old and new behavior identical for documented use cases.
- Static checks pass.
- All Application Service tests pass.

---

## 29. Forbidden Implementation Patterns

> **هذه ليست تَوصيات. هذه قَواعِد إِلزامية يَفشَل البِناء عند انتِهاكها.**

### 29.1 Services writing SQL

- ❌ `import sqlite3`.
- ❌ `conn.execute("SELECT ...")`.
- ❌ Raw SQL strings anywhere.

### 29.2 Services opening DB connections

- ❌ `database.get_connection()`.
- ❌ `sqlite3.connect(...)`.
- ❌ Raw connection / cursor exposure.

### 29.3 Services importing Database engine

- ❌ `from modules import database` (engine).
- ❌ `from modules.database import optimize_database` (use OptimizeService contract).

### 29.4 Services importing UI / PyQt

- ❌ `from PyQt6 import ...` in Services core.
- ❌ `from PyQt6.QtWidgets import QDialog | QMessageBox | QWidget`.
- ❌ `from modules import notifier` direct (use NotificationDispatcher port).
- ❌ `from modules import tray` (use event publication).

### 29.5 Services importing rpc_app

- ❌ `from server import rpc_app`.
- ❌ `rpc_app.record_change(...)`.
- ❌ `rpc_app.*` calls.

### 29.6 Services publishing raw events

- ❌ `from utils import event_bus`.
- ❌ `event_bus.publish('case_added', {...})`.
- ❌ `event_bus.subscribe('settings_changed', handler)`.
- ❌ Raw string event names.

### 29.7 Services publishing state events before commit

- ❌ Publishing `cases.added` BEFORE `txn.insert_case` completes.
- ❌ Publishing `import.completed` BEFORE COMMIT.
- ❌ Publishing `dead_letter.added` BEFORE persistence commit.
- ❌ Publishing any after_commit_required=True event via `publish(...)` instead of `publish_after_commit(...)`.

### 29.8 Services implementing retry loops

- ❌ `for attempt in range(3): try: ...; except: time.sleep(...)`.
- ❌ Hardcoded `time.sleep(0.5)` between operation and retry.
- ❌ Inline `if isinstance(e, AuthenticationError): bypass` classification.

### 29.9 Services constructing circuit breakers directly

- ❌ `breaker = CircuitBreaker(max_failures=5, reset_after_seconds=300, ...)` at module level.
- ❌ `from utils.circuit_breaker import CircuitBreaker` direct in consumer.
- ✅ `breaker = breaker_registry.get('breaker.name')` via injected registry.

### 29.10 Services reading raw config

- ❌ `from utils import app_config; app_config.get(...)`.
- ❌ `from utils import settings_db; settings_db.get_int(...)`.
- ❌ `from utils import setting_keys; setting_keys.SystemKeys.X`.
- ❌ `from utils import local_settings`.

### 29.11 Services reading secrets

- ❌ `from utils import secret_store; secret_store.get_token()`.
- ✅ Identity contract from Configuration future provides.

### 29.12 Services owning BL rules

- ❌ Re-implementing deadline classification (use `business_logic.deadlines.classify`).
- ❌ Re-implementing notification eligibility (use `business_logic.notifications.decide_notification`).
- ❌ Date parsing inline (use `business_logic.dates.parse_date`).
- ❌ Dead-letter classification (use `business_logic.dead_letter_rules.classify_dead_letter`).
- ❌ Validation rule (use `business_logic.import_validation.validate_case_row`).

### 29.13 Services owning DB transaction mechanics

- ❌ `BEGIN IMMEDIATE` / `COMMIT` / `ROLLBACK` strings.
- ❌ Manual transaction control.
- ✅ `with x_repository.transaction() as txn:` context manager.

### 29.14 Services owning UI display

- ❌ `QDialog().show()`.
- ❌ `tray.show_balloon(...)`.
- ✅ `event_publisher.publish(...)` and UI subscribes.

### 29.15 Services owning Communication transport

- ❌ HTTP / RPC client / server mechanics.
- ❌ Token verification.
- ❌ change_log writes.
- ✅ Communication subscribes to events; consumes via Application Services.

### 29.16 Services using global active scope

- ❌ `from utils import app_state; app_state.get_active_scope()`.
- ✅ `context.scope` from IdentityContext parameter.

### 29.17 Services storing dead-letter in BL or global module

- ❌ `_dead_letter: set[int] = set()` module-level in BL or Services outside DeadLetterService.
- ❌ Raw SQL writing to `notification_dead_letter` table.
- ✅ DeadLetterService class instance state + DeadLetterRepository contract.

### 29.18 Services using global mutable queues without owner

- ❌ Module-level mutable queue / list / dict for business state.
- ✅ Constructor injection; instance state.

### 29.19 Services assuming DB + filesystem atomicity

- ❌ "Atomic purge: DB + folder under one lock".
- ❌ Wrapping FileService deletion inside Database transaction context.
- ❌ Single global write_lock pattern around DB + filesystem.
- ✅ Phase A (DB-row atomic) + Phase B (FileService coordinated outside transaction) + Phase C (mandatory reconciliation).

### 29.20 Services implementing Eventing or Reliability internally

- ❌ Building event bus inside Services.
- ❌ Building retry executor inside Services.
- ❌ Building circuit breaker inside Services.
- ✅ Consume injected primitives from Cross-Cutting Primitives architecture.

---

## 30. Decisions Made in This Blueprint

| Decision | Choice | Why | Risk | Acceptance test |
|----------|--------|-----|------|-----------------|
| **Module layout** | 11-package conceptual structure under `services/` (application / jobs / notifications / dead_letter / files / export / import_pipeline / workers / policies / identity / results / contracts) | Each package has single concern; max ~4 modules per package | Module sprawl if too granular | §4 acceptance: cross-package import graph respected |
| **Application Service style** | Thin classes with constructor injection | Constructor injection enables test mockability + dependency clarity | Constructor parameter explosion if too many deps | Each Service ≤ 8 constructor parameters; test mock test passes |
| **CaseApplicationService** | One Service per use-case-cluster (CRUD as one cluster) | Replaces multi-Repo coupling in current `case_service.py`; preserves DB-row authoritative + F-21 + F-22 + CR-3 + CLI-14/CAS-01 | Service grows fat | Per §5.2 acceptance + module size discipline ≤ 500 lines |
| **CaseQueryService** | Separate read-side Service composing Repository + BL.classify | Separates read from CRUD; enables independent test path | Cross-Service coordination complexity | Per §5.3 acceptance |
| **ImportApplicationService** | Single Application Service composing parser + BL validation + Database transaction + post-commit IMPORT_COMPLETED | Resolves caller-publishes KNOWN LIMITATION; preserves CR-01 + F-38 + F-017 + F-018 + H-6 + IW-01 | Orchestration logic complexity | Per §5.4 acceptance + §15 |
| **NotificationCycleService** | Single Application Service composing BL.classify + BL.decide_notification + Repository.mark_notified_batch + NotificationDispatcher port + DeadLetterService | Replaces logic.run_check_cycle orchestration; preserves F-11 BL atomicity + EXPIRED + DANGER/WARNING dedup + H-2 dedup | Cycle complexity | Per §5.5 acceptance + §12 |
| **NotificationDispatcher port + UI adapter** | Services owns port; UI implements adapter; zero PyQt6 in Services core | Resolves Manifest §4.10 4-way split; preserves F-001 sentinel + NTF-02 + CLI-13 + G-7 + R3-6 + F-006 + LO-7 + BaseWindow tripwire (all at adapter level) | Adapter contract drift if poorly defined | Per §13 acceptance |
| **DeadLetterService** | Services owns queue lifecycle; Database owns persistence; BL owns classification; Logging owns observability | Resolves BL `_dead_letter` violation; preserves bounded queue + capacity + dedup + CLI-06 confirmed-removal + restart hydration | Cross-layer coordination | Per §14 acceptance |
| **FileService** | Services owns file ops; File Safety primitive consumed | Replaces direct file_manager imports; preserves FM-01 + FB-002 + Issue 016 + CLI-12 + BUG-08 + filename sanitization | Path safety drift | Per §17.1 acceptance |
| **UploadStagingService** | Services owns staging orchestration; Communication consumes via port | Resolves Manifest §4.9 shared ownership; preserves Phase 4 quarantine + F-011 KNOWN LIMITATION + F-009 + UPLD-02 + classified exceptions | Boundary precision needs Communication/future | Per §17.2 acceptance + open question §31.7 |
| **MaintenanceService** | Single Service for all maintenance use cases; per-use-case method | Replaces scheduler.py inline implementations; preserves R3-5 + F-015 + F-003 + Issue 012 + R4-14 + scoped purge correction (Phase A + B + C) + error.md #28 + Manifest §4.3 heartbeat split | Service grows fat | Per §5.6 + §18 acceptance |
| **SchedulerPort** | Port abstraction; APScheduler is one adapter; in-memory test adapter | Resolves Manifest §7.1 APScheduler dependency openness; enables adapter swap testing | APScheduler still default backing | Per §10.16 acceptance |
| **JobRegistry** | Declarative JobDescriptor registry loaded at boot | Replaces hardcoded 9-job topology in scheduler.start() | Registry over-engineering if too generic | Per §10.16 acceptance |
| **WorkerPool / Cancellation** | ThreadPoolExecutor adapter behind WorkerPool Protocol; CancelToken Protocol | Standard library; well-tested; cooperative cancellation only (no force-terminate per WAL safety) | UI-thread marshalling stays in UI adapter | Per §11.12 acceptance |
| **Eventing consumption** | Inject EventPublisher + EventSubscriber; use publish_after_commit for state-changing events | Cross-Cutting primitive owns implementation; Services consumes contracts only | Backing implementation transition (current event_bus.py wrapped via adapter) | Per §20.11 acceptance |
| **Reliability consumption** | Inject RetryExecutor + CircuitBreakerRegistry + FailureClassifier; named policies from registry | Cross-Cutting primitive owns implementation; Services consumes contracts only; preserves CB-01 + dual-clock + Batch 10 + H-3 at primitive level | Reliability primitive implementation may stage current circuit_breaker.py via adapter | Per §19.10 acceptance |
| **DB boundary** | Repository contracts only; transaction context managers; commit_hook for events | Architecture §17 + Database future | Contract surface needs Database future stable | Per §7.12 acceptance |
| **BL boundary** | Pure function consumption; typed inputs / outputs; no rule duplication | BL future §3 + §6 | Static check enforces no duplication | Per §8.16 acceptance |
| **Config boundary** | PolicyProvider wraps ConfigStore; typed policies with generation; no raw config reads | Configuration future §6 + §16 | PolicyProvider must keep cache fresh on SETTINGS_CHANGED | Per §9.13 acceptance |
| **UI boundary** | UI calls Application Services; subscribes to events; implements adapters; zero PyQt in Services core | Architecture §6.12 + §19 | UI adapter contract drift | Per §22.10 acceptance |
| **Communication boundary** | Communication calls Application Services; consumes UploadStagingService via port; subscribes to cross-process events; zero from server in Services | Architecture §6.13 + §20 | Cross-process eventing waits Communication/future | Per §21.8 acceptance |
| **Lifecycle dependency** | Services declares dependencies + start/stop hooks; Lifecycle composes ordering | Architecture §22 + §24 + Lifecycle/future ownership | Boot order finalized by Lifecycle/future | Per §24.10 acceptance |
| **DB + filesystem purge** | Phase A (DB-row atomic transaction) + Phase B (FileService coordinated outside transaction) + Phase C (mandatory reconciliation); per-purge-run coordination lock NOT global write_lock | Filesystem cannot participate in DB transaction; corrected per user feedback | Phase A↔B gap intentionally tolerated; recovered by Phase C | Per §18.5 + Architecture §14.5 acceptance |

---

## 31. Remaining Open Questions

> **فقط أَسئلَة غير قابِلَة للحَسم بأَدِلَّة current/ + approved future. كل سؤال = why-not-decidable + ما يَحسِمه + هل يَحجُب coding + المالِك.**

### 31.1 Whether APScheduler remains final adapter

**Why not decidable now**:
- Per Cross-Cutting §28.1 — same Open Question.
- APScheduler works for current 9-job topology.
- Migration cost vs benefit unknown.

**What resolves**: APScheduler maintenance status survey + production telemetry.

**Blocks coding?**: NO — SchedulerPort abstraction works regardless. APScheduler adapter implementation can ship initially.

**Owner**: Services & Jobs decision; reviewed against Reliability primitive design.

### 31.2 Exact Eventing implementation details

**Why not decidable now**:
- Cross-Cutting Primitives architecture defines contracts; implementation blueprint deferred (Cross-Cutting §21.7 Open Question).
- Services Blueprint needs only the contracts (Protocols), NOT the implementation.

**What resolves**: Eventing primitive Implementation Blueprint (separate task).

**Blocks Services coding?**: NO — Services can use current `event_bus.py` wrapped via adapter (Cross-Cutting §22.8) until Eventing primitive Implementation Blueprint is approved.

**Owner**: Eventing primitive (Horizontal); Services consumes.

### 31.3 Cross-process event delivery

**Why not decidable now**:
- Per Cross-Cutting §28.3 — Communication/future owns transport mechanism decision.
- HTTP polling vs SSE vs WebSocket vs outbox NOT yet decided.

**What resolves**: Communication/future architecture document.

**Blocks Services coding?**: NO for in-process; YES for cross-process delivery beyond legacy `change_listener` polling.

**Owner**: Communication/future primarily; Services declares `cross_process` flag per descriptor.

### 31.4 Reliability primitive implementation details

**Why not decidable now**:
- Same as §31.2 — Cross-Cutting defines contracts; implementation blueprint deferred.

**What resolves**: Reliability primitive Implementation Blueprint (separate task).

**Blocks Services coding?**: NO — Services can use current `circuit_breaker.py` + thin retry adapter until Reliability primitive Implementation Blueprint is approved.

**Owner**: Reliability primitive (Horizontal); Services consumes.

### 31.5 Final UI NotificationDisplayAdapter location

**Why not decidable now**:
- Per Cross-Cutting §28.5 — UI/future not yet designed.
- Adapter location (UI module / shared package / Services-defined Protocol consumed by UI) is implementation detail.

**Recommended direction (per §13.4)**: UI implements NotificationDisplayAdapter; Services owns NotificationDispatcher port + Protocol definition.

**Blocks Services coding?**: NO — Services defines Protocol; UI implements when UI/future is designed. Mock dispatcher used in Services tests.

**Owner**: shared (Services defines port; UI implements adapter); coordinated with UI/future.

### 31.6 Long-running job status API

**Why not decidable now**:
- Per Cross-Cutting §28.6 — Communication/future architecture for long-running operations not yet designed.
- Sync vs async vs streaming patterns open.

**What resolves**: Communication/future architecture.

**Blocks Services coding?**: NO — first implementation can stay synchronous with progress callback.

**Owner**: Communication/future design; Services adapts.

### 31.7 Upload staging final boundary split

**Why not decidable now**:
- Per Architecture §28.4 — Manifest §4.9 marks shared between Services + Communication + File Safety as "يَحتاج تأكيد".
- Communication/future + File Safety/future input needed.

**What resolves**: Communication/future + File Safety/future.

**Blocks Services coding?**: PARTIAL — UploadStagingService can be implemented under Services initially with boundary refinements after Communication/future.

**Owner**: shared decision; coordinated.

### 31.8 Lifecycle boot order finalization

**Why not decidable now**:
- Per process rule §14: Lifecycle/future owns final boot/shutdown order design.
- Services declares dependencies + hooks; Lifecycle composes.

**What resolves**: Lifecycle/future architecture document.

**Blocks Services coding?**: NO — Services defines dependencies + hooks; Lifecycle/future composes ordering when designed.

**Owner**: Lifecycle/future.

---

## 32. Review Notes Before Coding

### 32.1 Do not implement Eventing / Reliability inside Services

Cross-Cutting Primitives architecture is approved. Services consumes injected contracts ONLY:
- `EventPublisher` / `EventSubscriber` for events.
- `RetryExecutor` / `CircuitBreakerRegistry` / `FailureClassifier` for reliability.

NEVER:
- Build event bus inside Services.
- Build retry executor inside Services.
- Build circuit breaker inside Services.

Backing implementation may wrap current `event_bus.py` / `circuit_breaker.py` via adapter pattern (Cross-Cutting §22.8) — but consumers go through new contracts.

### 32.2 Application Services must stay thin

If a Service grows into a rule-owner (BL logic creeps in) OR a god-service (orchestrating unrelated concerns), STOP and re-review.

Module size discipline:
- ≤ 500 lines warning.
- ≤ 800 lines failure.

Per-use-case method discipline:
- ≤ 80 lines per public method.
- If longer: extract private helpers; consider splitting Service into two.

### 32.3 No direct cross-layer calls

NEVER reintroduce:
- Service → UI direct calls (use NotificationDispatcher port + events).
- Service → Communication direct calls (use events; Communication subscribes).
- Service → raw DB (use Repository contract).
- Service → raw Config (use PolicyProvider).
- Service → raw event bus (use EventPublisher).

### 32.4 Event-after-commit is non-negotiable

State-changing events MUST use `publish_after_commit`. Static check enforces. Runtime `EventOrderingError` catches violations.

This includes:
- `cases.added` / `cases.updated` / `cases.restored` / `cases.soft_deleted`.
- `import.completed`.
- `dead_letter.added` / `dead_letter.delivered`.
- `settings.changed` (Configuration's job, not Services).
- `token.rotated` (Configuration's job).
- `cache.invalidation_requested` (Configuration's job).
- `backup.created`.
- `deletions.purged` (after Phase A commit).

### 32.5 DB / filesystem purge is NOT ACID

DB purge atomicity applies ONLY to DB rows (Phase A inside Database transaction). Filesystem deletion is coordinated by Services through FileService OUTSIDE the DB transaction (Phase B). Mandatory reconciliation handles Phase A↔B gap (Phase C).

NEVER:
- Wrap FileService deletion inside Database transaction context.
- Use single global write_lock pattern around DB + filesystem.
- Claim "atomic purge: DB + folder under one lock".

### 32.6 Cross-process behavior is NOT solved here

Communication/future owns cross-process transport for events declared `cross_process=True` per descriptor.

Until Communication/future is designed:
- In-process eventing works immediately.
- Cross-process delivery falls back to legacy `change_listener` polling (in client mode).

NEVER assume cross-process delivery is guaranteed or low-latency before Communication/future.

### 32.7 Lifecycle ordering is NOT solved here

Services declares:
- Dependencies (constructor parameters).
- Start hooks (e.g., `dead_letter_service.hydrate()`, `scheduler.start()`).
- Stop hooks (e.g., `scheduler.stop(timeout=10)`, `worker_pool.shutdown(timeout=10)`).

Lifecycle/future composes the ordering. Do NOT hardcode boot sequence in Services.

### 32.8 BL decisions remain approved

NEVER move BL rules back into Services. The BL future blueprint defined:
- Pure functions.
- Frozen dataclass inputs / outputs.
- ClockProvider injected.
- Policy injected.
- Zero state.
- Zero I/O.

Services orchestrates; never re-implements BL rules.

### 32.9 Backing implementation continuity is acceptable

Per Cross-Cutting §22.8: current `event_bus.py` / `circuit_breaker.py` MAY remain as backing implementations for new Eventing / Reliability primitives initially.

This is acceptable IF:
- Consumers go through new primitive contracts (NOT direct legacy imports).
- Primitives wrap legacy modules via adapter.
- Future migration replaces backing implementation transparently.

Avoids big-bang rewrite while enforcing new boundaries.

### 32.10 Marker convention

New Services markers use `SVC-NN` prefix (per Manifest §8). Historical markers in current/ NOT modified.

### 32.11 No PyQt6 in Services core (final)

Zero PyQt6 imports in `services/application/`, `services/jobs/`, `services/notifications/`, `services/dead_letter/`, `services/files/`, `services/export/`, `services/import_pipeline/`, `services/workers/`, `services/policies/`, `services/identity/`, `services/results/`, `services/contracts/`.

UI adapter implementations (e.g., NotificationDisplayAdapter implementation, ProgressCallback UI marshaller) live in UI module — NOT Services.

### 32.12 No new layer / folder

Per process rule §11: this Blueprint may organize Services internally but does NOT create a new vertical layer or top-level folder beyond `services/`.

---

## 33. Closure

### 33.1 Status

This blueprint is **ready for review**.

### 33.2 What is ready for coding after approval

**Local / single-process Services implementation can begin immediately**:
- ✅ Service result / error models (§28 step 1).
- ✅ Identity + Policy + Contracts foundation (§28 step 2).
- ✅ PolicyProvider adapter (§28 step 3).
- ✅ Worker / Cancellation / Progress primitives (§28 step 4).
- ✅ FileService (§28 step 5).
- ✅ CaseApplicationService (§28 step 6).
- ✅ CaseQueryService (§28 step 7).
- ✅ ImportApplicationService + import_pipeline support (§28 step 8) — solves caller-publishes IMPORT_COMPLETED KNOWN LIMITATION.
- ✅ NotificationDispatcher port + UI adapter contract (§28 step 9).
- ✅ DeadLetterService (§28 step 10) — extracts BL `_dead_letter` violation.
- ✅ NotificationCycleService (§28 step 11) — replaces logic.run_check_cycle orchestration.
- ✅ JobRegistry + JobDescriptor (§28 step 12).
- ✅ SchedulerPort + in-memory adapter (§28 step 13).
- ✅ APScheduler adapter (§28 step 14) — preserves F-31 + F-31b + Sentry forwarding + reschedule budget.
- ✅ MaintenanceService (§28 step 15) — implements scoped purge correction.
- ✅ UploadStagingService (§28 step 16).
- ✅ ExportApplicationService (§28 step 17).
- ✅ Static checks + CI integration (§28 step 18).
- ✅ Full integration tests (§28 step 19).
- ✅ Migration cutover (§28 step 20).

### 33.3 What remains blocked

**Blocked pending Communication/future**:
- Cross-process event delivery beyond legacy `change_listener` polling.
- Multi-client `cases.*` propagation real-time push.
- Token rotation propagation across processes.
- Cross-process cache invalidation (Configuration future §22).
- Long-running async job status API.
- Final UploadStaging boundary refinement.

**Pending Cross-Cutting Eventing primitive code-level implementation** (contracts canonical per Cross-Cutting Architecture §5–§9 + Implementation Blueprint §6 + §7.4):
- Final code-level implementation of Eventing primitive. Services consumes via injected `EventPublisher` / `EventSubscriber`. Transitional adapter wrapping current `event_bus.py` is acceptable until Cross-Cutting code is in place.

**Pending Cross-Cutting Reliability primitive code-level implementation** (contracts canonical per Cross-Cutting Architecture §11 + Implementation Blueprint §17.3 — owner confirmed by Manifest §4.2 Batch 1):
- Final code-level implementation of Reliability primitive. Services consumes via injected `RetryExecutor` / `CircuitBreakerRegistry`. Transitional adapter wrapping current `circuit_breaker.py` is acceptable until Cross-Cutting code is in place.

**Blocked pending UI/future**:
- Final NotificationDisplayAdapter location (Services can define Protocol; UI implements when ready).

**Blocked pending Lifecycle/future**:
- Final boot/shutdown ordering composition (Services declares dependencies + hooks; Lifecycle composes).

**Resolved by Batch 19B (FC-0002 — corrected scope)**:
- File Safety contract is canonical at `Code/utils/file_safety/contract.FileSafetyContract` per Cross-Cutting Implementation Blueprint §21.8 + Architecture §22.12 amendment. **Path/name validation only** — Services consumes via constructor-injected `FileSafetyContract` (`sanitize_user_filename` + `assert_inside` / `assert_inside_any` + `create_safe_path` + `safe_join` + `is_safe_subfolder_name`). **No atomic-write methods on the contract.** Atomic write / copy / move / orphan cleanup / upload staging workflow / export workflow are Services-owned (orchestrated by FileService / UploadStagingService / ExportApplicationService); retry policy from Reliability primitive (`SMB_FILE_OPERATION_RETRY` / `UPLOAD_STAGING_RETRY` / `EXPORT_WRITE_RETRY` per Cross-Cutting §16.4). Current `utils/path_safety.py` adapted as compatibility shim during §21.10 migration; retires once all Services path-validation consumers migrate.

### 33.4 What must be decided by other layers

- **Communication/future**: cross-process transport mechanism + long-running async job status API + final UploadStaging boundary.
- **Eventing primitive future**: implementation details (cross-process delivery transport, outbox decision, async path).
- **Reliability primitive future**: implementation details (custom scheduler vs APScheduler retention).
- **UI/future**: NotificationDisplayAdapter location + UI subscribers wiring.
- **Lifecycle/future**: boot/shutdown ordering.
- **Logging/future**: metrics granularity + sinks + diagnostic payload schema.
- ~~**File Safety primitive future**: Protocol details.~~ **Resolved Batch 19B**: canonical `FileSafetyContract` Protocol at Cross-Cutting Implementation Blueprint §21.8; Services consumes via constructor injection.

### 33.5 Services coding can start for local / single-process behavior after approval

YES — per §33.2 list. All Application Services + JobRegistry + SchedulerPort + adapters + tests can be built using:
- Approved Cross-Cutting Primitives contracts (consumed via injection; adapters wrap current implementations).
- Approved Database / Configuration / BL contracts.
- Mock adapters for not-yet-designed integrations (UI adapter, Communication transport).

### 33.6 What must wait for Communication / Eventing / Lifecycle

- **Communication**: cross-process event delivery features.
- **Eventing primitive**: durability features beyond best-effort post-commit publish.
- **Lifecycle**: final boot/shutdown ordering (current Lifecycle code can wire Services dependencies in interim).

### 33.7 الخاتمَة الرَسمية

> **هذا الملف هو الـ blueprint النِهائي قَبل بَدء coding طبقة Services & Jobs.**
> **يَحوي قَرارات implementation مَلموسَة لكل Application Service + JobRegistry + SchedulerPort + DeadLetterService + NotificationDispatcher + FileService + UploadStagingService + ExportApplicationService + MaintenanceService.**
> **يَحوي boundaries صَريحَة مع كل طبقة مُجاوِرة (Database / BL / Configuration / UI / Communication / Logging / Lifecycle / Eventing primitive / Reliability primitive).**
> **يَحوي 20 step build sequencing + ~50 acceptance test + ~30 static check + 33 forbidden pattern + 22 architectural decision.**

**هذا الملف لا يَفتَح coding. يَنتَظِر اعتِماد المُستَخدِم الصَريح قَبل بَدء أَيّ implementation step.**

عند الاعتماد، coding يَبدَأ حَسَب §28 sequencing بدون اختِراع orchestration architecture أَثناء الـ coding.

---

## Batch 8 Services & Jobs Follow-up Resolution Notes

These notes document the reconciliation of Services & Jobs follow-ups created by earlier resolved batches (Batch 2 / Batch 3 / Batch 6 / Batch 6.1 / Batch 7). Each subsection explains what was inconsistent or stale, why, the chosen canonical decision, the exact files / sections changed, and verification. No code, no tests, no `current/` reports, no Business Logic / Database / Communication / Configuration / Lifecycle / Cross-Cutting / UI / Logging future files modified.

### Application Services Location Resolution

**Problem**: Earlier Services documents already declared "Application Services live under Services & Jobs" in Architecture §6.1, but downstream sections + open-questions tables and BL Blueprint §6 / §25 / §27 had stale wording suggesting the location was "to be reviewed" or "soft-blocked pending Services review". Batch 6.1 closed the BL side; this batch confirms the Services side carries no remaining open-question wording.

**Root cause**: Architecture §6.1 was authored as "final" but cross-references in older sections (and in BL future) used softer language. When Batch 6.1 resolved the BL-side phrasing, the Services side was not retroactively re-scanned.

**Options considered**:
1. Leave Services Architecture §6.1 as-is + treat the soft-block phrasing in BL Blueprint §6 / §25 / §27 as the authority. **Rejected** — Batch 6.1 already closed the BL phrasing; this batch verifies Services agrees.
2. **Confirm Services Architecture §6.1 + §6.13 + §6.14 + §6.15 + Blueprint §5.1 already declare Application Services under Services & Jobs as final, with remaining review items limited to package/class naming, composition, and integration sequencing.** **Chosen.** No new Architecture text needed — only confirmation in Resolution Notes that the existing wording is canonical.
3. Move Application Services to a new top-level layer. **Rejected** — would reopen Manifest §3.1 + Batch 6.1 closure.

**Chosen decision**: Application Services live under Services & Jobs as final. They are thin orchestration; they are NOT Business Logic; they are NOT a new top-level layer. They compose Repository reads / writes + BL pure rules + Configuration policy retrieval + AuditContext derivation + transaction boundaries + post-commit event publication. Remaining Services review may refine package names, class/function names, composition details, integration sequencing, and service-boundary granularity — but the location is closed.

**Files / sections changed**:
- (No new edits in Services future for this issue — Architecture §6.1 + §6.13 + §6.14 + §6.15 + Blueprint §5.1 already canonical. This Resolution Note serves as explicit confirmation that no stale "open" wording remains in Services future for the Application Service location question.)

**Cross-layer impact**:
- **Business Logic**: Batch 6.1 already closed the BL-side phrasing pointing at Services as the home. No further BL future edits needed.
- **Other layers**: no impact.

**Verification**: grep for `Application Service location\|Application Services location\|soft block\|new layer` against `05_services_and_jobs/future/` shows no active "open" wording — only canonical "live under Services & Jobs" declarations and the Resolution Note text itself.

**Residual risk**: none.

---

### IdentityContext / AuditContext Propagation Resolution

**Problem**: Services Architecture §6.3 + Blueprint §5.1 + §5.4 used legacy field names (`actor=context.user`) for audit-row writes, and Blueprint §9.5 redeclared `IdentityContext` as a Services-owned type with a `user` field. Batch 7 established the canonical shape (per Configuration §6.4 + §7.4 + Database §6.5 + §12.1.8): `IdentityContext` is Configuration-owned with fields `actor` / `actor_kind` / `scope` / `ip` / `request_id` / `correlation_id` / `role` / `token_id` / `source`; `AuditContext` is the 6-field subset derived via `AuditContext.from_identity(identity_ctx, operation=...)` — the only canonical constructor. ContextVars are NOT future authority. Services code samples were drifting from these decisions.

**Root cause**: Services future was authored before Batch 2 (Database AuditContext explicit-parameter resolution) + Batch 7 (Configuration field-shape canonical alignment). The legacy `user`-field naming + Services-owned IdentityContext type predate these resolutions; deferred for Batch 8 closure.

**Options considered**:
1. Rename Services-side `IdentityContext` definition + redeclare `AuditContext` in Services. **Rejected** — Configuration owns the typed dataclasses per Manifest §4.12. Services consumes via injection; never redeclares.
2. **Defer the type to Configuration as canonical owner; Services Blueprint §9.5 cross-references Configuration §8.1 + §8a.1 verbatim; Services code samples use canonical field names (`actor`, `actor_kind`, `correlation_id`, `request_id`); AuditContext derivation uses `AuditContext.from_identity(identity_ctx, operation=...)`; ContextVars are NOT authority.** **Chosen.** Aligns with Manifest single-owner rule + Configuration ownership; preserves consumer-side code sample readability.
3. Keep Services-side IdentityContext with `user` field + add adapter to Configuration's canonical type. **Rejected** — adds a translation layer with no architectural reason; field-name drift would persist.

**Chosen decision**: `IdentityContext` and `AuditContext` are Configuration-owned per Manifest §4.12. Services consumes the typed dataclasses via injection. Services code samples use canonical field names: `actor` (NOT `user`), `actor_kind`, `scope`, `ip`, `request_id`, `correlation_id`. `AuditContext.from_identity(identity_ctx, operation=...)` is the only canonical AuditContext constructor; `from_communication_context()` and `from_context_var()` are FORBIDDEN (per Configuration §8a.5 + Database §12.1.8). ContextVars are NOT future authority for Services — allowed only as Communication migration shims + Logging-correlation reads.

**Files / sections changed**:
- `00_services_jobs_future_architecture.md` §6.2 — full rewrite with explicit canonical AuditContext derivation pattern + forbidden ContextVar reads + forbidden `IdentityContext(user=...)` usage + forbidden `audit_ctx.user` field access.
- `00_services_jobs_future_architecture.md` §6.3 (CaseApplicationService orchestration) — `actor=context.user` replaced with canonical `audit_ctx = AuditContext.from_identity(context, operation='case.create')` + `txn.write_audit(audit_ctx=audit_ctx, ...)`.
- `00_services_jobs_future_architecture.md` §7.5 (SYSTEM IdentityContext) — full rewrite with canonical 9-field IdentityContext shape + canonical SYSTEM-construction example using `actor='SYSTEM'` + `actor_kind=ActorKind.SCHEDULER` + deterministic `request_id` / `correlation_id`.
- `01_services_jobs_implementation_blueprint.md` §5.1 (Transaction pattern) — full rewrite with canonical `audit_ctx = AuditContext.from_identity(context, operation='x.do_thing')` derivation + explicit forbidden constructor paths.
- `01_services_jobs_implementation_blueprint.md` §5.4 (ImportApplicationService orchestration) — `actor=context.user` replaced with canonical `audit_ctx` derivation.
- `01_services_jobs_implementation_blueprint.md` §9.5 — full rewrite: `IdentityContext` is Configuration-owned (canonical 9-field shape cross-referenced from Configuration Blueprint §8.1); SYSTEM context construction uses canonical `actor='SYSTEM'` + `actor_kind=ActorKind.SCHEDULER` + deterministic `request_id` / `correlation_id`; `SYSTEM_CONTEXT` redeclaration removed; legacy `user` field replaced with `actor`.
- `01_services_jobs_implementation_blueprint.md` §9.6 — strengthened with canonical `actor` / `actor_kind` field naming + explicit forbidden constructor paths.

**Cross-layer impact**:
- **Configuration & Identity**: zero impact — Configuration is the canonical owner; Services now correctly references the Configuration-owned types instead of redeclaring them.
- **Database**: zero impact — Database Blueprint §6.5 + §12.1.8 already declare `audit_ctx: AuditContext` as the required parameter; Services now correctly derives and passes it.
- **Communication**: Communication Blueprint route middleware that constructs `IdentityContext(user=..., ...)` needs the renamed-field migration to `IdentityContext(actor=..., actor_kind=ActorKind.USER, correlation_id=..., ...)` — tracked as out-of-scope follow-up for a future Communication batch.
- **Lifecycle**: Lifecycle Blueprint SYSTEM-identity construction code paths now have the canonical example to mirror — tracked as out-of-scope follow-up for a future Lifecycle batch.
- **BL / UI / Logging / Cross-Cutting**: no impact.

**Verification**: grep for `IdentityContext(user=\|user='SYSTEM'\|audit_ctx\.user` shows zero active references in Services future (only Resolution Notes / forbidden-pattern callouts). grep for `AuditContext\.from_identity` shows canonical usage in §5.1 + §5.4 + §6.2. grep for `from_communication_context\|from_context_var` shows zero active matches (only forbidden-pattern statements). grep for `actor_kind\|correlation_id\|request_id` shows canonical alignment with Configuration §6.4 + Database §12.1.8.

**Residual risk**: none for Services future. Communication + Lifecycle alignment tracked as out-of-scope follow-ups.

---

### Import DatePolicy Alignment Resolution

**Problem**: Batch 6 (RCG-005 / F-018, F-019, F-024) established the canonical Business Logic date policy: Excel serial epoch base = `1899-12-30`, 13 canonical preserved format groups, `DatePolicy.input_prefixes` registered as policy-owned. Batch 7 registered `date.input_prefixes` in Configuration. Services Architecture §6.5 (ImportApplicationService) + Blueprint §5.4 + §15 had stale or vague wording — no explicit Excel-base reference, no explicit format-scope declaration, no explicit DatePolicy delegation pattern, no forbidden-list against hardcoded prefixes / `1900-01-01` / 6-format scope.

**Root cause**: Services future was authored before Batch 6 + Batch 7 resolutions. The DatePolicy delegation was implicit ("validation_policy obtained from policy_provider") rather than explicit ("date parsing delegated to BL with canonical Excel base 1899-12-30 and 13 preserved format groups").

**Options considered**:
1. Leave Services future implicit + rely on BL future as the canonical reference. **Rejected** — Services owns import orchestration; its document must explicitly state the contract it consumes from BL to prevent silent drift.
2. **Strengthen Services Architecture §6.5 + Blueprint §5.4 with explicit DatePolicy delegation pattern + forbidden-outcomes list naming `1900-01-01` / hardcoded prefixes / 6-format scope as REGRESSIONS.** **Chosen.** Aligns with Batch 6 forbidden-outcomes discipline; makes the canonical contract testable at the Services boundary.
3. Move date parsing into Services. **Rejected** — would reopen Batch 6 / RCG-005 / F-024 closure.

**Chosen decision**: ImportApplicationService delegates ALL date parsing to `business_logic.dates.parse_date(value, policy)` where `policy` is the typed `DatePolicy` obtained from `SettingsAwarePolicyProvider.get_date_policy()`. Canonical Excel base = `1899-12-30` (load-bearing test: `parse_date(45000, DatePolicy.default()) → date(2023, 3, 15)`). Canonical scope = 13 format groups per BL Blueprint §8.4. Hardcoded prefix lists in Services parser code are FORBIDDEN — defaults flow through Configuration's `date.input_prefixes`. F-039 suspicious-serial confirmation runs through BL warning + UI confirmation; Services NEVER silently converts.

**Files / sections changed**:
- `00_services_jobs_future_architecture.md` §6.5 (ImportApplicationService) — Behavioral guarantees + Forbidden lists strengthened with explicit "Date parsing delegated entirely to Business Logic" paragraph + forbidden-outcomes list (no hardcoded prefixes, no `1900-01-01`, no 6-format scope, no Services-side parsing, no silent suspicious-serial conversion).
- `01_services_jobs_implementation_blueprint.md` §5.4 (ImportApplicationService) — new "Date parsing contract" subsection covering DatePolicy fields, canonical defaults, 13 format groups, F-039 confirmation flow + Forbidden list strengthened.

**Cross-layer impact**:
- **Business Logic**: zero impact — BL Architecture §6.3 + Blueprint §13.1 + §8.4 + §8.4a + §8.8 already declare the canonical DatePolicy + parsing contract.
- **Configuration & Identity**: zero impact — Configuration Blueprint §5.10.1 already registers `date.input_prefixes` + the rest of `DatePolicy.*` keys.
- **Database / Communication / UI / Lifecycle / Cross-Cutting / Logging**: no impact.

**Verification**: grep for `1899-12-30\|45000\|2023-03-15\|13 canonical\|input_prefixes` shows canonical usage in Services Architecture §6.5 + Blueprint §5.4. grep for `1900-01-01\|6 formats` shows zero active first-implementation references — only forbidden-pattern callouts.

**Residual risk**: none.

---

### NotificationCycle EXPIRED / Dedup Resolution

**Problem**: Batch 6 (RCG-006 / F-025) established the canonical EXPIRED dedup model: EXPIRED with NOTIFY_EXPIRED=True is NOT suppressed by daily `notified_today`; same-cycle idempotency (`added_ids`) applies UNIFORMLY to all cases including EXPIRED; daily dedup and same-cycle idempotency are independently named concepts. Services Architecture §8.11 + Blueprint §12.12 + §12.13 had thin wording ("EXPIRED unlimited preserved" / "BL.decide_notification owns the rule") without the explicit three-concept dedup model + forbidden-outcomes list.

**Root cause**: Services future was authored before Batch 6 / RCG-006 / F-025 resolution. The "EXPIRED unlimited" rule was preserved by reference but the canonical 3-concept dedup distinction was not yet defined; deferred for Batch 8 closure.

**Options considered**:
1. Leave Services thin + rely on BL future. **Rejected** — Services owns the cycle orchestration; the dedup distinction must be testable at the Services boundary.
2. **Strengthen Services Architecture §6.6 + §8.11 + Blueprint §12.12 + §12.13 with the canonical three-concept dedup model + forbidden-outcomes list + decision-table contract.** **Chosen.** Aligns with Batch 6 / BL Blueprint §9.7 + §9.11 verbatim; makes regression testable.
3. Re-implement the dedup logic in Services. **Rejected** — would reopen Batch 6 BL ownership.

**Chosen decision**: Three-concept dedup model: (1) **Daily-notification dedup** (`notified_today` — calendar day) applies to DANGER/WARNING per `policy.repeat_notifications`; does NOT apply to EXPIRED-with-NOTIFY_EXPIRED. (2) **Same-cycle idempotency** (`cycle_context.added_ids` — per-run; expires at end-of-cycle) applies UNIFORMLY to all cases including EXPIRED (H-2 invariant). (3) **Other dedups** (UI / Communication / Eventing) are owned outside Services notification logic. Services NEVER applies `notified_today` to EXPIRED-with-NOTIFY_EXPIRED — that is BL's audit-pinned rule.

**Files / sections changed**:
- `00_services_jobs_future_architecture.md` §6.6 (NotificationCycleService run_cycle pattern) — orchestration step 6 strengthened with explicit canonical 5-step BL evaluation order reference + "EXPIRED with NOTIFY_EXPIRED=True is NOT suppressed by `notified_today`" inline note.
- `00_services_jobs_future_architecture.md` §6.6 (Behavioral guarantees) — three-concept dedup table added with explicit applies-to-EXPIRED column.
- `00_services_jobs_future_architecture.md` §8.11 (EXPIRED unlimited preserved) — full rewrite with 3-concept dedup model + forbidden-outcomes list + canonical cross-references to BL Blueprint §9.7 + §9.11.
- `01_services_jobs_implementation_blueprint.md` §5.5 step 4 (Mark notified) — explicit Batch 8 NOTE comment cross-referencing BL Blueprint §9.11 canonical 5-step evaluation order.
- `01_services_jobs_implementation_blueprint.md` §12.12 (EXPIRED behavior) — full rewrite with 3-concept dedup model + decision-table contract for EXPIRED + regression-guard tests.
- `01_services_jobs_implementation_blueprint.md` §12.13 (DANGER/WARNING behavior) — strengthened with canonical 4-row decision table + explicit "daily-dedup is distinct from same-cycle idempotency" note.

**Cross-layer impact**:
- **Business Logic**: zero impact — BL Blueprint §9.7 + §9.11 already declare the canonical 3-concept dedup model + 5-step evaluation order.
- **Other layers**: no impact.

**Verification**: grep for `EXPIRED\|notified_today\|added_ids\|same-cycle\|NOTIFY_EXPIRED` shows canonical usage in Services Architecture §6.6 + §8.11 + Blueprint §12.12 + §12.13. The 3-concept distinction is explicit; "dedup all cases" wording without exclusion does NOT appear in active text.

**Residual risk**: none.

---

### DeadLetterDisposition / Reliability Boundary Resolution

**Problem**: Batch 6 (RCG-005 / F-023) renamed BL output type `DeadLetterDecision → DeadLetterDisposition`; renamed action enum `DeadLetterAction → DeadLetterDispositionAction`; renamed action values `RETRY → RETRY_REQUESTED` (plus `GIVE_UP` / `LOG_ONLY`). Cross-Cutting owns operational Reliability primitives (`RetryPolicy`, `RetryExecutor`, `TimeoutPolicy`, `CircuitBreaker`, `BreakerRegistry`, operational `FailureClassifier`) per Cross-Cutting Architecture §11–§17 + Manifest §4.2. Services future was using the legacy names + had ambiguous boundary wording.

**Root cause**: Services future was authored before Batch 6 / RCG-005 / F-023 resolution. The legacy names were carryovers from current implementation; deferred for Batch 8 closure.

**Options considered**:
1. Leave Services with legacy names + rely on BL future as the authority. **Rejected** — Services consumes BL output; type-name drift between Services and BL would force a translation layer with no architectural reason.
2. **Rename Services-side references to BL canonical names; clarify Cross-Cutting Reliability primitive ownership; add stacked-retry-loop pattern documentation.** **Chosen.** Aligns with Batch 6 verbatim; makes Cross-Cutting / BL / Services boundary visible at the type level.
3. Move dead-letter classification into Cross-Cutting. **Rejected** — would reopen Batch 6 / RCG-005 / F-023 closure (BL pure-function domain disposition is distinct from Cross-Cutting operational Reliability primitive).

**Chosen decision**: Services consumes BL canonical types + Cross-Cutting canonical primitives + applies the canonical stacked-retry-loop pattern. Type-naming discipline: `DeadLetterDisposition` (NOT `DeadLetterDecision`); `DeadLetterDispositionAction` (NOT `DeadLetterAction`); action values `RETRY_REQUESTED` / `GIVE_UP` / `LOG_ONLY` (NOT `ENQUEUE` / `SKIP` / `EXPIRE`). Cross-Cutting `RetryPolicy` / `RetryExecutor` / `TimeoutPolicy` / `CircuitBreaker` / `BreakerRegistry` / operational `FailureClassifier` are consumed via injection; Services NEVER re-implements them. Services NEVER defines a `FailureClassifier` class. Stacked retry loops: Cross-Cutting handles operational retries within ONE dispatch attempt; BL `DeadLetterDisposition` decides domain-level re-queueing across cycles.

**Files / sections changed**:
- `00_services_jobs_future_architecture.md` §6.6 (NotificationCycleService run_cycle) — `DeadLetterDecision → DeadLetterDisposition`; `DeadLetterAction → DeadLetterDispositionAction`; action values aligned to `RETRY_REQUESTED` / `GIVE_UP` / `LOG_ONLY`.
- `00_services_jobs_future_architecture.md` §7.9 (Retry / backoff via Reliability primitive) — full rewrite with explicit Cross-Cutting boundary, list of primitives Services consumes (does NOT redefine), stacked-retry-loop pattern, forbidden-list (Services re-implementing primitives, defining `FailureClassifier`, calling BL output "Reliability classification").
- `00_services_jobs_future_architecture.md` §10.1 (Ownership split) — full rewrite with explicit "domain disposition rule (BL — NOT Reliability primitive)" + "operational retry primitives (Cross-Cutting)" rows + Services / Database / Logging / Lifecycle ownership clarity.
- `00_services_jobs_future_architecture.md` §10.2 (BL classification I/O) — `DeadLetterDecision → DeadLetterDisposition`; `DeadLetterAction → DeadLetterDispositionAction`; canonical-naming-discipline forbidden-list; canonical service-consumption pattern; stacked-retry-loop pattern.
- `00_services_jobs_future_architecture.md` §10.16 (Acceptance) — strengthened with Batch 8 / Issue E canonical-name-discipline test + stacked-retry-loop test + static check for zero Cross-Cutting primitive types defined in Services dead-letter modules + canonical-naming static check.
- `01_services_jobs_implementation_blueprint.md` §5.5 step 4 / step 6 / step 7 (NotificationCycleService per-case processing) — `dl_decision` renamed to `disposition` throughout; action checks against `DeadLetterDispositionAction.RETRY_REQUESTED` / `GIVE_UP` / `LOG_ONLY` (with `expire` added for `GIVE_UP` action); `dl_decision.retry_after → disposition.next_attempt_after`; explicit Cross-Cutting `RetryExecutor` reference in dispatch step.
- `01_services_jobs_implementation_blueprint.md` §14.8 (Retry scheduling) — full rewrite with canonical `disposition.next_attempt_after` naming + Cross-Cutting Reliability primitive boundary + stacked-retry-loop pattern + forbidden-list.
- `01_services_jobs_implementation_blueprint.md` §14.17 (Forbidden in DeadLetterService) — strengthened with explicit Cross-Cutting Reliability primitive non-reimplementation rule + canonical-naming-discipline forbidden-list (legacy `DeadLetterDecision` / `DeadLetterAction` / `ENQUEUE` / `SKIP` / `EXPIRE` forbidden).
- `01_services_jobs_implementation_blueprint.md` §14.18 (Acceptance) — strengthened with Batch 8 / Issue E canonical-name-discipline test + stacked-retry-loop test + static check for zero Cross-Cutting primitive types defined in `services/dead_letter/` modules.

**Cross-layer impact**:
- **Business Logic**: zero impact — BL Blueprint §14.0 + §14.1 + §14.4 + §14.5 already declare canonical `DeadLetterDisposition` + `DeadLetterDispositionAction` + canonical action values + stacked-retry-loop pattern.
- **Cross-Cutting Primitives**: zero impact — Cross-Cutting Architecture §11–§17 + Blueprint §16–§19 already declare canonical Reliability primitives.
- **Other layers**: no impact.

**Verification**: grep for `DeadLetterDisposition\|DeadLetterDispositionAction\|RETRY_REQUESTED\|GIVE_UP\|LOG_ONLY` shows canonical usage in Services Architecture §6.6 + §10.1 + §10.2 + §10.16 + Blueprint §5.5 + §14.x. grep for `DeadLetterDecision\|DeadLetterAction\|ENQUEUE\|^\s*SKIP\b\|^\s*EXPIRE\b` shows zero active first-implementation matches (only Resolution Notes / forbidden-pattern callouts). grep for `RetryPolicy\|RetryExecutor\|CircuitBreaker\|FailureClassifier` against Services future shows references only as Cross-Cutting consumers (never Services-defined).

**Residual risk**: none.

---

### Post-Commit Side-Effect Discipline Resolution

**Problem**: Batch 8 / Issue F flagged the need to ensure Services future explicitly declares post-commit ordering for committed-state events (especially: Services must publish state-changing events ONLY after Database commit; BL must NOT publish events; Database may expose post-commit hook but does NOT own business event meaning; notification dispatch order = mark-before-dispatch + post-commit publish). Services Blueprint §6 (Transaction and Event-After-Commit Blueprint) already covered most of this canonically; however, the audit follow-up wanted explicit confirmation that NotificationCycleService + DeadLetterService + ImportApplicationService all preserve the discipline.

**Root cause**: Services future was largely correct on this — Blueprint §6 declares the canonical patterns + §6.3 + §6.4 list which events publish post-commit vs immediate + §6.7 + §6.8 forbid caller-publishes / pre-commit state events. Audit follow-up wanted explicit cross-references in the per-service sections.

**Options considered**:
1. Leave §6 as the canonical reference + rely on inline event publishing patterns in §5.4 / §5.5 / §14.x. **Chosen** — §6 already canonical; per-service sections already use `publish_after_commit` / `publish` correctly per the §6.3 / §6.4 tables.
2. Rewrite §6. **Rejected** — already correct.
3. Add Batch 8 cross-references in §5.4 / §5.5 / §14.x. **Partial — already added** as part of the other Resolution Notes (Issue E DeadLetter blueprint mentions `publish_after_commit`; Issue D NotificationCycle mentions post-commit / immediate per §6.3 / §6.4).

**Chosen decision**: Services Blueprint §6 is canonical for post-commit discipline; per-service sections (§5.4 / §5.5 / §14.x) already use `publish_after_commit` for state-changing events + immediate `publish` for diagnostic events per the §6.3 / §6.4 tables. The discipline preserved by Batch 8:
- Database owns transaction boundaries + commit-hook mechanism (per Database §11.x — `register_post_commit_hook(callback)` + `tx.commit_hook` property — Batch 2 / RCG-003 / F-012 canonical).
- Cross-Cutting owns `EventPublisher` + `EventEnvelope` + `EventRegistry`.
- Services calls `event_publisher.publish_after_commit(event, commit_hook=txn.commit_hook())` inside the transaction context for state-changing events (per §6.3 table: `cases.added`, `cases.updated`, `import.completed`, `dead_letter.added`, etc.).
- Services calls `event_publisher.publish(event)` immediate for diagnostic events (per §6.4 table: `cycle.completed`, `notification.dispatched`, `import.failed`, etc.).
- BL publishes ZERO events.
- Database does NOT decide business event semantics.
- UI / Communication are NOT called directly inside DB transactions.
- Notification dispatch order: mark-notified BEFORE dispatch (Repository atomicity per F-011 BL); on dispatch failure, BL `classify_dead_letter` decides domain disposition; DeadLetterService.enqueue persists with post-commit `dead_letter.added` event.
- Dead-letter removal-after-confirmed-delivery: persistence remove inside transaction + `dead_letter.delivered` post-commit event (CLI-06 preserved).

**Files / sections changed**:
- (No new edits in Services future for this issue — §6 + §5.4 + §5.5 + §14.x already canonical. This Resolution Note serves as explicit confirmation that post-commit discipline is preserved.)

**Cross-layer impact**:
- **Database**: zero impact — Batch 2 already declared the canonical commit-hook contract.
- **Cross-Cutting**: zero impact — `EventPublisher.publish_after_commit` is canonical per Cross-Cutting Blueprint §22.x.
- **Other layers**: no impact.

**Verification**: grep for `publish_after_commit\|after commit\|before commit\|post-commit` shows Blueprint §6 declares canonical patterns; §5.4 uses `publish_after_commit` for `IMPORT_COMPLETED_EVENT`; §14.4 / §14.6 use `publish_after_commit` for `dead_letter.added` / `dead_letter.delivered`; §5.5 uses immediate `publish` for `CYCLE_COMPLETED_EVENT` (diagnostic per §6.4). Forbidden patterns "caller-publishes" + "pre-commit state events" are explicitly listed in §6.7 + §6.8.

**Residual risk**: none.

---

**End of Batch 8 Services & Jobs Follow-up Resolution Notes.**
