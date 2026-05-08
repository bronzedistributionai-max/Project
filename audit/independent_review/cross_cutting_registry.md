# Cross-Cutting Contract Registry — Phase 3.5

> **Source**: `layers/00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md` + `layers/00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md`.
> **Method**: استخراج كل contract من الـ architecture وتَصنيفه (Governance / Design).
> **استخدامه في Phase 4**: عند مراجعة layer future، أَفحص ضد هذا الـ registry — هل layer يَستهلك contracts عبر injection؟ هل لا duplicate؟ هل لا local re-implementation؟

---

## §A — Eventing Primitive Contracts

### A.1 EventDescriptor (Protocol)

```
CC-EV-01: EventDescriptor
  - Type: shared-foundation (Protocol)
  - Owner: Eventing primitive (Horizontal)
  - Status: Governance (Manifest §4.11 — Batch 1, 2026-05-05)
  - Signature:
      name: str                           # canonical, namespaced (e.g., 'cases.added')
      version: int                        # schema version, integer
      payload_type: type                  # frozen dataclass class
      after_commit_required: bool         # mandatory post-commit?
      cross_process: bool                 # propagation needed beyond local?
      pii_redaction_required: bool        # redact specific fields before transport?
  - Expected consumers: ALL layers
  - Manifest cross-reference: §4.11
  - Behavioral guarantees:
      • Every event published has descriptor lookup (no raw strings).
      • Every cross-layer concern uses §6.1 + §6.6 registry events.
      • New events outside authorized namespaces require formal Architecture amendment.
```

### A.2 EventInstance (Protocol)

```
CC-EV-02: EventInstance
  - Type: shared-foundation
  - Owner: Eventing primitive
  - Status: Governance
  - Signature:
      descriptor: EventDescriptor
      payload: PayloadDataclass             # frozen dataclass
      event_id: str                          # uuid4, unique per published instance
      correlation_id: str | None             # links related events
      idempotency_key: str | None            # subscriber dedup key (optional)
      published_at: datetime
  - Expected consumers: publishers + subscribers
```

### A.3 EventPublisher (Protocol)

```
CC-EV-03: EventPublisher
  - Type: dispatcher (Protocol obtained via injection)
  - Owner: Eventing primitive
  - Status: Governance
  - Signature:
      def publish(event: EventInstance) → PublishResult: ...
      def publish_after_commit(
          event: EventInstance,
          commit_hook: CommitHook,
      ) → PublishHandle: ...
  - Expected consumers: Services (primary), Communication, Database, Configuration, UI (ui.* events)
  - Forbidden:
      ❌ Raw `event_bus.publish(...)` outside Eventing primitive.
      ❌ Pre-commit publish for after_commit_required=True descriptors.
      ❌ Inline event publishing without descriptor lookup.
```

### A.4 EventSubscriber (Protocol)

```
CC-EV-04: EventSubscriber
  - Type: dispatcher
  - Owner: Eventing primitive
  - Status: Governance
  - Signature:
      def subscribe(descriptor: EventDescriptor, handler: Callable[[EventInstance], None]) → Subscription: ...
      def unsubscribe(subscription: Subscription) → None: ...
      def unsubscribe_all() → None: ...
  - Expected consumers: ALL layers as needed
  - Behavioral guarantees:
      • WeakRef cleanup pattern (closed windows zombie subscribers prevented).
      • Lambdas REJECTED at subscribe time (lambdas die immediately).
      • Local-functions / bound-method-of-local-class WARN (caller must keep strong ref).
      • Failure isolation: one subscriber crash doesn't prevent others.
      • F-11 identity-based cleanup (`is`, NOT `id()`).
```

### A.5 MainThreadDispatcher (Protocol — UI adapter)

```
CC-EV-05: MainThreadDispatcher
  - Type: dispatcher (UI adapter implements; Eventing defines port)
  - Owner: UI (concrete implementation) + Eventing (port definition)
  - Status: Governance (Manifest §4.11 + UI Architecture §22.11)
  - Signature:
      def dispatch_to_main_thread(callback: Callable[[], None]) → None: ...
      def is_on_main_thread() → bool: ...
      def shutdown(timeout_seconds: float) → None: ...
  - Expected consumers: UI subscribers (transparent via Eventing primitive).
  - Behavioral guarantees:
      • Thread-marshalling per F-01 audit-fix (_MainThreadMarshaller pattern).
      • Off-thread fallback warning ONCE per process (Batch 07 / Snake.md 6.12).
      • Re-entrancy safe (RLock pattern).
      • Destroyed-widget guard at delivery time.
      • Failed delivery to destroyed widget = silent skip + DEBUG log.
  - Decoupling guarantee: Eventing primitive does NOT import PyQt6. UI adapter does. لو future يُغَيِّر UI framework → only adapter changes.
```

### A.6 CommitHook (Protocol — Database side)

```
CC-EV-06: CommitHook
  - Type: shared-foundation
  - Owner: Database (transaction owner) + Eventing (consumer)
  - Status: Governance (Manifest §4.11 + Database future §10)
  - Signature (Database side):
      class TransactionContext:
          def commit_hook() → CommitHook: ...
          def register_after_commit(callback: Callable[[], None]) → None: ...
  - Expected consumers: Eventing primitive registers callbacks.
  - Behavioral guarantees:
      • COMMIT success → callback invoked.
      • ROLLBACK → callback NOT invoked.
      • Callbacks fire OUTSIDE transaction lock.
      • Callback exception → log + isolate (does NOT poison transaction).
```

---

## §B — Event Registry (33 domain/infrastructure + operational/observability namespaces)

### B.1 Domain + Cross-layer Infrastructure Events (33 in §6.1)

Categorized by namespace (see Architecture §6.1 for full table — I summarize by family):

| Namespace | Events | Publisher | After-commit? | Cross-process? |
|-----------|--------|-----------|---------------|-----------------|
| `cases.*` | added, updated, restored, soft_deleted | Services (CaseApplicationService) | YES | YES |
| `import.*` | completed, failed, cancelled | Services (ImportApplicationService) | YES (completed only) | YES |
| `notification.*` | dispatched, failed | Services (NotificationCycleService) | NO | NO (local) |
| `dead_letter.*` | added, delivered, retry_scheduled, expired, overflow | Services (DeadLetterService) | YES (added/delivered/expired) | NO |
| `cycle.*` | completed | Services (NotificationCycleService) | NO | NO |
| `midnight_reset.*` | requested | Services | NO | NO |
| `settings.*` | changed | Configuration (ConfigStore) | YES | YES |
| `token.*` | rotated | Configuration (secret_store) | YES | YES |
| `cache.*` | invalidation_requested | Configuration / Database | YES | YES |
| `heartbeat.*` | triggered | Services (MaintenanceService) | NO | NO (local) |
| `backup.*` | created, failed, fallback_used | Services (MaintenanceService) | YES (created only) | NO |
| `deletions.*` | purged | Services (MaintenanceService) | YES | NO |
| `audit_log.*` | failure | Services/Database (3-way split per Manifest §4.1) | NO | NO |
| `db.*` | health_degraded | Database, Services | NO | NO |
| `job.*` | started, completed, failed, cancelled | Services (SchedulerPort) | NO | NO |
| `circuit_breaker.*` | opened, closed, half_open | Reliability primitive | NO | NO |

### B.2 Operational/Observability Namespaces (§6.6 amendment)

| Namespace | Events | Publisher | Subscribers |
|-----------|--------|-----------|-------------|
| `export.*` | started, completed, failed, cancelled | Services (ExportApplicationService) | UI, Logging |
| `communication.connection.*` | lost, restored, cert.mismatch | Communication (ApiClient + EventStreamClient) | UI, Logging |
| `communication.non_loopback_http_attempt` | (DIAG-HTTPS) | Communication / Lifecycle install hook | Logging |
| `full_resync_requested` | (single) | Communication | UI, local change consumers |
| `db.health_restored` | (single) | Database / Services | Logging, UI |
| `audit.*` | write_failed, write_succeeded, cleanup_skipped, cleanup_completed | Database (storage side) | Logging |
| `change_log.*` | invariant_violation, delivery_failed, persistence_failed | Database (storage) + Communication (transport) | Logging |
| `retry.*` / `timeout.*` / `nested_retry.*` / `failure.classified.*` | (Reliability self-observability) | Reliability primitive | Logging |
| `dr_drill.*` | completed, failed, no_backup | Operations / Lifecycle / MaintenanceService (Manifest §4.14 OPEN) | Logging |
| `lifecycle.*` | boot/shutdown phase events | Lifecycle | Logging, UI |
| `security.*` | auth/authz/token/cert/pairing/rate_limit/path traversal/admin events | Communication / Configuration / Services | Logging |
| `eventing.*` | subscriber.failed, slow_subscriber, metrics.snapshot.failed | Eventing primitive | Logging |

### B.3 Canonical event names (resolutions)

| Past name | Canonical (future) | Source |
|-----------|---------------------|--------|
| `AUDIT_LOG_FAILURE` (uppercase macro) | `audit_log.failure` (lowercase namespaced) | RCG-001 / F-006 (Batch 1) |
| `audit.alert_threshold_reached` (Blueprint draft) | REMOVED — use `audit_log.failure` | RCG-001 |
| `case_added` (Events StrEnum string) | `cases.added` | §6.1 namespace |
| (legacy) Free-form event names | All canonical events MUST be in §6.1 + §6.6 registry | §6.7 forbidden |

---

## §C — Reliability Primitive Contracts

### C.1 RetryPolicy (frozen dataclass)

```
CC-REL-01: RetryPolicy
  - Type: shared-foundation (frozen dataclass)
  - Owner: Reliability primitive (Horizontal — Manifest §4.2)
  - Status: Governance
  - Signature:
      @dataclass(frozen=True)
      class RetryPolicy:
          name: str                                       # canonical, registry-unique
          max_attempts: int                               # total attempts INCLUDING first try
          backoff: BackoffStrategy                        # FIXED | EXPONENTIAL | EXPONENTIAL_JITTER
          base_delay_seconds: float
          max_delay_seconds: float
          timeout_per_attempt: TimeoutPolicy | None
          overall_budget_seconds: float | None            # total wall-time across all attempts
          retryable_categories: tuple[FailureCategory, ...]
          non_retryable_categories: tuple[FailureCategory, ...]
          bypass_breaker: bool = False
          breaker_name: str | None = None
          description: str = ''
  - Expected consumers: Services, Communication, file/upload/export/import operations.
  - Behavioral guarantees:
      • Default max_attempts = 3 (preserves SMB retry pattern).
      • Auth failures bypass breaker by default (Batch 10 preserved).
      • Validation/business errors NEVER retried.
      • Categories not in either list = treat as non-retryable (fail-fast).
```

### C.2 RetryExecutor (Protocol)

```
CC-REL-02: RetryExecutor
  - Type: dispatcher
  - Owner: Reliability primitive
  - Status: Governance
  - Signature:
      def execute(
          callable: Callable[[], T],
          policy: RetryPolicy,
          context: RetryContext | None = None,
      ) → RetryResult[T]: ...
  - RetryResult fields: succeeded, value, final_exception, attempts_made, total_elapsed_seconds, final_failure_category
```

### C.3 TimeoutPolicy (frozen dataclass)

```
CC-REL-03: TimeoutPolicy
  - Type: shared-foundation
  - Owner: Reliability primitive
  - Status: Governance
  - Signature:
      @dataclass(frozen=True)
      class TimeoutPolicy:
          name: str
          duration_seconds: float
          cancellation_supported: bool
          on_timeout_action: TimeoutAction         # RAISE | RETURN_PARTIAL | LOG_AND_CONTINUE
  - Expected registered policies (per BackoffStrategy):
      • BACKUP_TIMEOUT (120s).
      • SHARE_PROBE_TIMEOUT (5s).
      • STAGING_PROMOTE_TIMEOUT (10s default، clamp [1, 300]).
      • RECOVERY_PROBE_TIMEOUT (1s — F-010).
      • SHUTDOWN_TIMEOUT (10s).
      • HEARTBEAT_INTERVAL (60s).
```

### C.4 BackoffStrategy (Enum)

```
CC-REL-04: BackoffStrategy
  - Type: shared-foundation
  - Owner: Reliability primitive
  - Status: Governance
  - Variants:
      FIXED: every retry waits base_delay_seconds.
      EXPONENTIAL: delay = base_delay * 2^(attempt-1), capped at max_delay.
      EXPONENTIAL_JITTER: same as EXPONENTIAL + uniform random jitter [0, base_delay].
  - Forbidden: linear / decorrelated jitter strategies (NOT in v1).
```

### C.5 FailureClassifier (Protocol)

```
CC-REL-05: FailureClassifier
  - Type: shared-foundation (Protocol)
  - Owner: Reliability primitive
  - Status: Governance
  - Signature:
      def classify(exception: Exception) → FailureCategory: ...
      def register(exception_type: type[Exception], category: FailureCategory) → None: ...
  - Default registrations:
      AuthenticationError → AUTHENTICATION_FAILED (bypass_breaker)
      PermissionError → TRANSIENT_IO
      OSError (winerror in known-transient set) → TRANSIENT_IO
      OSError (other) → PERMANENT_IO
      TimeoutError → TIMEOUT
      ShareUnreachableError → SHARE_UNREACHABLE
      ShareNotFoundError → PERMANENT_IO
      UNCAuthenticationError → AUTHENTICATION_FAILED
      sqlite3.OperationalError (FTS5 trigger) → DATABASE_TRANSIENT
      sqlite3.OperationalError (database is locked) → DATABASE_TRANSIENT
      sqlite3.IntegrityError → DATABASE_CONSTRAINT
      ValidationError (BL) → VALIDATION_ERROR (NEVER retried)
      BusinessRuleError (BL) → BUSINESS_RULE_REJECTED (NEVER retried)
      Everything else → UNKNOWN
```

### C.6 CircuitBreaker (Protocol)

```
CC-REL-06: CircuitBreaker
  - Type: state machine (Protocol)
  - Owner: Reliability primitive
  - Status: Governance (Manifest §4.2)
  - States: CLOSED → OPEN → HALF_OPEN → CLOSED
  - Behavioral guarantees:
      • CB-01 invariant: count >= max ⇔ opened_at is not None.
      • Dual-clock: monotonic + wall (max() of estimates) for VM suspend resilience.
      • NTP backward step clamp: max(0, time.time() - opened_at_wall).
      • H-3 atomic snapshot_and_try_reset (returns (was_open, is_open_after)).
      • Callbacks fire OUTSIDE lock.
      • F-31b distinct reset() from record_success.
      • _assert_invariant_locked: idempotent re-stamp.
  - Configurable per breaker:
      • max_failures (default 5)
      • reset_after_seconds (default 300)
```

### C.7 CircuitBreakerRegistry (Protocol)

```
CC-REL-07: CircuitBreakerRegistry
  - Type: registry
  - Owner: Reliability primitive
  - Status: Governance
  - Signature:
      def get(name: str) → CircuitBreaker      # raises KeyError if not registered
      def register(name: str, breaker: CircuitBreaker) → None
      def list_states() → dict[str, CircuitBreakerState]   # for observability
  - Named breakers (Manifest §4.2 confirmed):
      • cycle.notification
      • comm.rpc_default
      • comm.changes_poll
      • comm.upload_staging
      • secret_store.fetch
  - Forbidden:
      ❌ `breaker = CircuitBreaker(...)` as module-level global outside Reliability primitive.
      ❌ Direct instantiation in Service code.
      ✅ Inject CircuitBreakerRegistry; obtain via `registry.get('cycle.notification')`.
```

---

## §D — Other Cross-Cutting Primitives

### D.1 FileSafety (path_safety primitives)

```
CC-FS-01: FileSafety primitives
  - Type: shared-foundation (utility module)
  - Owner: Shared Foundation / File Safety (Horizontal) — Manifest §4.6 IMPLICIT (يحتاج تأكيد)
  - Status: Claim — Implicit
  - Surface (preserved from current path_safety):
      def assert_inside(path: Path, root: Path) → Path     # PathEscapeError
      def sanitize_user_filename(name: str) → str           # UnsafeFilenameError
      def is_safe_subfolder_name(name: str) → bool
  - Behavioral guarantees:
      • PATH-01 collapse + UNC normalize.
      • M6 NFC normalization.
      • Windows reserved name blocking (CON, PRN, AUX, NUL, COM1-9, LPT1-9).
      • Trailing dots/spaces strip.
      • NUL byte / control char rejection.
      • NTFS ADS colon rejection.
      • Length cap (200).
      • Documented non-defense (symlinked root + operator ACL).
  - Expected consumers: Services (file_manager، upload_staging، import pipeline)، Configuration (paths validation).
```

### D.2 SecretProvider (Protocol)

```
CC-SEC-01: SecretProvider
  - Type: shared-foundation (Protocol owned by Configuration)
  - Owner: Configuration & Identity (per Manifest §4.4 Governance, Batch 7)
  - Status: Governance
  - Signature: (per Configuration future §6 — exact shape pending Configuration future review)
      get_secret(name: str) → str
      rotate_secret(name: str) → RotationHandle
  - Behavioral guarantees (preserved from current secret_store):
      • 3-tier encryption (DPAPI / Fernet / plaintext+WARN).
      • Plaintext PROHIBITED for required secrets.
      • F-004 entropy lock invariant.
      • F-27 per-install entropy (32-byte file).
      • F-027 cache-integrity check (SHA-256).
      • SS-01 LOCAL_MACHINE scope justified.
      • Self-describing prefixes (dpapi:، fernet:).
      • Legacy DPAPI envelope compat (forward migration على save).
      • Post-write entropy verification.
  - Expected consumers: Communication (token verification)، Configuration (app_config encrypts/decrypts)، Lifecycle (boot reads/writes token).
```

### D.3 IdentityContext + AuditContext (frozen dataclasses)

```
CC-ID-01: IdentityContext
  - Type: shared-foundation (frozen dataclass)
  - Owner: Configuration & Identity (per Manifest §4.12 Governance, Batches 7+8+10+12)
  - Status: Governance
  - Signature (per Configuration §6.4 + §7.4):
      @dataclass(frozen=True)
      class IdentityContext:
          actor: str               # NOT 'user' — field renaming enforced (Batch 7)
          actor_kind: str
          scope: str
          ip: str
          request_id: str
          correlation_id: str
          source: str
  - Behavioral guarantees:
      • Constructed at request boundary (Communication writes — Batch 10).
      • NOT consumed via ContextVar reads in deeper layers (FORBIDDEN per Configuration §6.4.4).
      • Database consumes explicit AuditContext parameter, NOT ContextVar (per Database §12.1.8 + Blueprint §6.5).

CC-ID-02: AuditContext
  - Type: shared-foundation (frozen dataclass)
  - Owner: Configuration & Identity (constructed via IdentityContext)
  - Status: Governance
  - Signature:
      @dataclass(frozen=True)
      class AuditContext:
          identity: IdentityContext
          operation: str
          @classmethod
          def from_identity(cls, identity: IdentityContext, operation: str) → AuditContext: ...
  - Expected pattern (per import pipeline §4.17):
      audit_ctx = AuditContext.from_identity(context, operation='import.commit')
      txn.write_audit(audit_ctx=audit_ctx, ...)
```

### D.4 ReadinessGate + LifecycleHandle (Protocol)

```
CC-LC-01: ReadinessGate
  - Type: state Protocol
  - Owner: Lifecycle (per Manifest §4.13 Governance, Batches 3+11)
  - Status: Governance
  - Signature (per Lifecycle architecture):
      class ReadinessGate(Protocol):
          @property
          def state() → ReadinessState     # STARTING | READY | STOPPING | NOT_READY
          def transition(target_state: ReadinessState) → None: ...

CC-LC-02: LifecycleHandle (Protocol)
  - Type: dispatcher Protocol
  - Owner: Lifecycle
  - Status: Governance
  - Signature:
      class LifecycleHandle(Protocol):
          @property
          def readiness() → ReadinessGate
          def request_shutdown() → None
  - Wire codes (canonical):
      SERVER_STARTING / SERVER_STOPPING / SERVER_NOT_READY
  - Replaced bare "NOT_READY" string.
  - 4-class route classification:
      PUBLIC_HEALTH / DIAGNOSTIC_CONDITIONAL / PROTECTED_BUSINESS / LEGACY_COMPATIBILITY
```

### D.5 SettingsDefinitionRegistry + SettingsStorageRepository

```
CC-CFG-01: SettingsDefinitionRegistry
  - Type: registry
  - Owner: Configuration & Identity (per Manifest §4.5 Governance)
  - Status: Governance
  - Signature (per Configuration §6 entry 3):
      class SettingsDefinitionRegistry:
          def define(key: str, default: Any, type: type, ranges: tuple, ownership: str = 'shared') → None
          def get_definition(key: str) → SettingDefinition
          def all_definitions() → tuple[SettingDefinition, ...]
  - ownership variants: 'local' | 'shared' | 'secret'
  - SettingDefinition fields: key, default, type, ranges, ownership, description.
  - Replaces ME-3 manual sync with single source of truth.

CC-DB-01: SettingsStorageRepository
  - Type: repository
  - Owner: Database (per Manifest §4.5 Governance)
  - Status: Governance
  - Signature (per Database §7.4):
      def get(key: str) → Any
      def set(key: str, value: Any, txn: TransactionContext) → None
      def get_generation() → int
      def register_post_commit_hook(hook: Callable) → None
  - Validates against SettingsDefinitionRegistry on write (replaces ME-3 manual sync).
```

### D.6 NotificationDispatcher (Protocol)

```
CC-UI-01: NotificationDispatcher
  - Type: dispatcher Protocol
  - Owner: UI (concrete adapter) per Manifest §4.10 Governance
  - Status: Governance
  - Signature (per Services Architecture §6.6):
      class NotificationDispatcher(Protocol):
          def dispatch(case_dto: CaseNotificationDto) → DispatchHandle
  - Replaces direct PyQt6 import in notifier (Manifest §6 anti-pattern).
  - Behavioral guarantees:
      • Singleton sentinel preserved (single active dialog).
      • Main-thread dispatch.
      • Per-PC opt-out (R3-6).
      • Per-row scope resolution (F-006).
      • Action logging قَبل close.
```

### D.7 UploadStagingService (Service Port)

```
CC-SVC-01: UploadStagingService
  - Type: service (concrete owned by Services)
  - Owner: Services & Jobs (per Manifest §4.9 Governance, Batch 8)
  - Status: Governance
  - Behavioral guarantees:
      • Atomic staging (quarantine pattern .inprogress_<uuid>).
      • Heartbeat-protected lock marker (mitigation, NOT invariant — F-011 KNOWN LIMITATION VISIBLE).
      • cleanup_orphans on startup.
      • Classified failures (non-English Windows defended).
      • probe_share_access preflight.
```

### D.8 HttpsTraceContract (Protocol)

```
CC-LOG-01: HttpsTraceContract
  - Type: tracer Protocol
  - Owner: Logging & Diagnostics (per Manifest §4.15 Governance, Batch 14)
  - Status: Governance
  - Lifecycle + Communication adapters install hooks.
  - Single Protocol consumed by both.
  - Removal condition + automated CI gate `diag_https_removal_gate` declared.
  - 3 rules: WARNING + ERROR-build-fails + quarterly review.
  - Retirement marker pattern: `DIAG-HTTPS-RETIRED-<date>`.
```

---

## §E — Marker Naming Convention (Manifest §8)

> **Future markers بـ prefix per-layer + numeric. Historical markers في current/ لا تُعَدَّل.**

| Prefix | Layer | Status |
|--------|-------|--------|
| `DB-NN` | Database | Governance (in use) |
| `UI-NN` | UI | Governance |
| `LOG-NN` | Logging & Diagnostics | Governance |
| `BL-NN` | Business Logic | Governance |
| `SVC-NN` | Services & Jobs | Governance |
| `COM-NN` | Communication | Governance |
| `CFG-NN` | Configuration & Identity | Governance |
| `LIFE-NN` | Lifecycle | Governance |
| `CC-NN` | Cross-Cutting Shared Foundation | Governance |

---

## §F — Forbidden Patterns (Architecturally enforced)

من Cross-Cutting §10:

### F.1 Service → UI direct calls
- ❌ `from modules import tray; tray.show_balloon(...)` in any Service.
- ❌ `from modules import notifier; notifier.show(...)` outside Eventing-mediated dispatch.
- ❌ `from PyQt6.QtWidgets import QDialog/QMessageBox` in Services core.
- ✅ Service publishes typed event ⇒ UI subscribes ⇒ UI decides display.

### F.2 Service → Communication direct calls
- ❌ `from server import rpc_app; rpc_app.record_change(...)` in any Service.
- ❌ `from server import rpc_app` import in any Service file.
- ✅ Service publishes `heartbeat.triggered` event ⇒ Communication subscribes ⇒ Communication writes change_log row.

### F.3 Random `event_bus.publish` outside EventPublisher
- ❌ `from utils import event_bus; event_bus.publish('case_added', {...})`.
- ❌ Direct `event_bus.subscribe(string_name, handler)` outside Eventing API.
- ✅ Inject `EventPublisher` and `EventSubscriber` via constructor.

### F.4 Caller-publishes before commit
- ❌ Calling `publisher.publish(IMPORT_COMPLETED_EVENT)` before commit.
- ❌ Publishing CASE_ADDED in case_service before file copy completes.
- ✅ `publisher.publish_after_commit(event, commit_hook=txn.commit_hook())`.

### F.5 Raw string event names
- ❌ `'cases.added'` as bare string in publish call sites.
- ❌ `Events.CASE_ADDED` as raw string constant without descriptor.
- ✅ `CASES_ADDED_DESCRIPTOR` with typed payload class.

### F.6 Unversioned event payloads
- ❌ Payload class without `schema_version: int` field.
- ❌ Adding/renaming fields without bumping `schema_version`.

### F.7 Event payloads containing secrets
- ❌ `TokenRotatedPayload(new_token=...)`.
- ❌ Cleartext credit card / financial / health identifiers.
- ✅ Opaque rotation_id + actor.

### F.8 Subscribers mutating Database directly
- ❌ UI subscriber calling `cases_db.update_case(...)` directly.
- ❌ Logging subscriber writing to `cases` table.
- ✅ Subscriber delegates to Application Service.

### F.9 6 anti-patterns Reliability
- ❌ Ad-hoc retry loops in consumers.
- ❌ Hardcoded breaker module globals.
- ❌ Retry policy NOT registered by name.
- ❌ FailureClassifier returning untyped category.
- ❌ Auth failures tripping breaker by default.
- ❌ TimeoutPolicy without registry.

---

## §G — Acceptance Criteria for Phase 4 Use

### G.1 Eventing Compliance Checklist (per layer future)
- [ ] Zero `event_bus.publish` outside Eventing-exposed API.
- [ ] Zero raw string event names outside §6.1 + §6.6 registry.
- [ ] Every state-changing event published post-commit.
- [ ] Subscriber failure isolated.
- [ ] Payload classes have `schema_version: int` field.
- [ ] No PII/secret in payload (descriptor declares `pii_redaction_required` if needed).
- [ ] MainThreadDispatcher abstraction used (no direct PyQt6 import in Eventing).

### G.2 Reliability Compliance Checklist (per layer future)
- [ ] Zero ad-hoc retry loops in consumer code.
- [ ] Zero hardcoded breaker module globals.
- [ ] Every retry policy registered by name.
- [ ] FailureClassifier returns typed category.
- [ ] Auth failures don't trip breaker by default.
- [ ] TimeoutPolicy registered by name.
- [ ] CircuitBreakerRegistry consumed via injection.

### G.3 Cross-Cutting × Verticals Integration (Phase 6)
- [ ] Each vertical future doc references this registry by ID (CC-EV-01, CC-REL-01, etc.).
- [ ] No vertical re-implements a primitive.
- [ ] No vertical defines a duplicate event outside §6.1 + §6.6.
- [ ] Cross-Cutting primitive does NOT import from vertical (RULES §2.2).

---

> **Phase 3.5 — cross_cutting_registry deliverable مَكتوب.**
> **بدء Phase 4 — Per-layer future adversarial review.**
