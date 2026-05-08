# Phase 1 — Evidence Log

> **Purpose**: ما قُرِئ من Cross-Cutting docs + Manifest + Architecture Rules قبل التَنفيذ.
> **القاعِدَة**: لا قَرار بدون citation. لا تَنفيذ بدون evidence.
> **التاريخ**: 2026-05-07.

---

## 1. Source Files Read (Full or Targeted Sections)

### 1.1 Cross-Cutting Architecture (`layers/00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md`, 2343 lines)

| Section | Lines | What it contains |
|---------|-------|------------------|
| §1 Goal | 1-50 | Eventing + Reliability primitives scope; in-process scope first-impl |
| §3 Architecture Layout | 70-130 | Horizontal foundation; not a vertical layer; no PyQt/HTTP/SQL inside |
| §4 Public API surface | 140-250 | Protocols only; concretes via factory injection |
| §5 Eventing Architecture | 260-450 | Typed events; closed-list registry; main-thread marshalling; F-001/F-003/F-004/F-11/EVT-02 invariants |
| §6 Event Schema | 460-650 | EventEnvelope frozen dataclass; payload_schema_version; closed-list standard fields |
| §6.1 33-event registry | 670-820 | Domain + infrastructure events with publishers/subscribers/after-commit/cross-process |
| §6.6 Operational namespaces | 825-870 | export.* / communication.* / lifecycle.* / security.* / eventing.* / retry.* / timeout.* / etc |
| §7 Event-after-commit contract | 880-960 | publish_after_commit(event, commit_hook) API |
| §8 EventPublisher/Subscriber API | 970-1100 | publish + publish_after_commit + subscribe + WeakRef Subscription |
| §9 InProcessEventBus | 1110-1230 | Synchronous local dispatch; main-thread marshalling via MainThreadDispatcher Protocol |
| §10 Forbidden patterns (Eventing) | 1240-1350 | Raw strings + lambdas + globals + widgets publishing |
| §11 Reliability primitive overview | 1360-1450 | RetryExecutor + CircuitBreaker + TimeoutPolicy + FailureClassifier + ReliabilityContext |
| §12.1 11 SCREAMING_SNAKE retry policies | 1470-1580 | SMB_FILE_OPERATION_RETRY / UPLOAD_STAGING_RETRY / ATOMIC_FILE_REPLACE_RETRY / EXPORT_WRITE_RETRY / IMPORT_FTS_RETRY / SCHEDULER_RESCHEDULE_RETRY / COMMUNICATION_REQUEST_RETRY / DEAD_LETTER_DISPATCH_RETRY / BACKUP_RETRY / DB_TRANSIENT_RETRY / NO_RETRY |
| §13.1 16 FailureCategory values | 1620-1700 | TRANSIENT_IO / PERMANENT_IO / NETWORK_UNAVAILABLE / SHARE_UNREACHABLE / TIMEOUT / AUTHENTICATION_FAILED / AUTHORIZATION_FAILED / VALIDATION_ERROR / BUSINESS_RULE_REJECTED / DATABASE_TRANSIENT / DATABASE_CONSTRAINT / SERIALIZATION_FAILURE / DEADLOCK / CONFIGURATION_INVALID / SECRET_UNAVAILABLE / UNKNOWN |
| §13.2 AuthenticationError → bypass_breaker | 1710-1730 | Batch 10 invariant preserved |
| §14 CircuitBreaker | 1740-1850 | 3-state machine (CLOSED/OPEN/HALF_OPEN); CB-01 invariant |
| §14.3 Named breakers | 1860-1900 | cycle.notification + comm.rpc_default + comm.changes_poll + comm.upload_staging + comm.events_sse + secret_store.fetch (conditional) |
| §15 Cancellation + Progress | 1910-2010 | Cooperative; CancelToken Protocol; never forced; QThread.terminate() forbidden |
| §15.2 13 SCREAMING_SNAKE timeouts | 2020-2050 | RPC_DEFAULT_TIMEOUT / CHANGE_LOG_POLL_TIMEOUT / BACKUP_TIMEOUT (120s F-015) / etc |
| §17 Forbidden patterns (Reliability) | 2055-2080 | No ad-hoc retry loops; no module-level breaker globals; no inline classification |
| §19 Per-Layer Consumers | 2085-2095 | BL stays OUT; Services primary publisher + Reliability consumer; UI subscribes only; Communication bridges |
| §22.11 Supporting Protocol contracts amendment | 2152-2191 | MainThreadDispatcher + CancelToken + ProgressCallback + CorrelationContext + Result + lifecycle hooks authorized as adjuncts (NOT new primitives). Package layout: events/ + reliability/ + threading/ + correlation/ + contracts/ + compatibility/ |
| §22.12 File Safety amendment | 2192-2235 | File Safety = path/name validation only at `utils/file_safety/`; AtomicFileOps EXCLUDED |
| §23 Closure decisions | 2240-2343 | 32 final decisions; what's safe to start; open questions |

### 1.2 Cross-Cutting Implementation Blueprint (`layers/00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md`, 4371 lines)

| Section | Lines | What it contains |
|---------|-------|------------------|
| §3 Implementation Principles (3.1-3.20) | 300-510 | 20 sub-principles incl. "primitives ARE Protocols + frozen dataclasses + concretes via factory" |
| §4 Documentation vs Target Implementation | 540-575 | docs in `layers/`; impl in `Code/shared_primitives/` (we use `src/shared_primitives/`) |
| §5.1 Top-level package tree | 577-633 | Canonical layout: events/ + threading/ + reliability/ + correlation/ + contracts/ + compatibility/ |
| §5.2 No file_safety/ sub-package | 635-643 | File Safety NOT in shared_primitives/; AtomicFileOps EXCLUDED |
| §5.3 Per-package responsibility | 644-654 | Allowed/forbidden imports per sub-package |
| §6 Event Model Blueprint | 670-830 | EventEnvelope frozen dataclass with 16 fields including schema_version + payload_schema_version + delivery_policy + redaction_classification |
| §7 Event Registry Blueprint | 840-1050 | EventDefinition frozen dataclass + EventRegistry closed-list + 33-event canonical list |
| §7.4.1 EventNames module | 1060-1200 | Canonical class with 30+ string constants (cases.added / cases.updated / etc.) |
| §8 EventPublisher/Subscriber Protocols | 1210-1380 | EventPublisher + EventSubscriber + Subscription dataclass + WeakRef registry |
| §8.10 Slow-subscriber WARN | 1395-1410 | 100ms threshold for main-thread subscribers |
| §9 InProcessEventBus | 1420-1580 | Concrete impl with sync/main-thread/background dispatch via DeliveryPolicy enum |
| §10 Cross-Process Event Boundary | 1590-1700 | Cross-Cutting defines schemas; Communication owns SSE transport |
| §11 Post-Commit Event Discipline | 1710-1900 | register_post_commit_hook / commit_hook canonical names; TX rollback → no event |
| §12 MainThreadDispatcher Protocol | 1910-2005 | Protocol; UI compose owns Qt concrete; F-01 + F-003 preservation |
| §13 CancelToken Protocol | 2010-2110 | Cooperative; never forced; lives in `threading/cancel_token.py` |
| §14 ProgressCallback Protocol | 2117-2210 | ProgressUpdate dataclass; lives in `threading/progress_callback.py`; throttling at consumer |
| §15 Reliability Primitive overview | 2220-2340 | RetryExecutor + CircuitBreaker + TimeoutPolicy + FailureClassifier + ReliabilityContext + NestedRetryGuard |
| §16 RetryPolicy + 11 named policies | 2350-2620 | Frozen dataclass with 11 fields; closed-list named registry |
| §17 CircuitBreaker + BreakerRegistry | 2630-2820 | Per-operation registered; OPEN/CLOSED/HALF_OPEN; named breakers |
| §18 TimeoutPolicy | 2830-2920 | 13 SCREAMING_SNAKE timeouts; cancellation_supported flag |
| §19 FailureClassifier + 16 enum + ~40-entry mapping | 2930-3140 | Closed-list FailureCategory + typed-exception → category mapping |
| §20 Correlation IDs | 3145-3260 | UUID4 hex; CorrelationContext frozen dataclass; ContextVars only at boundary |
| §21 File Safety EXCLUDED from shared_primitives | 3270-3350 | path/name only at `utils/file_safety/`; AtomicFileOps NOT exists |
| §22 Compatibility Migration | 3260-3365 | N/A in our rewrite (II-07 — no legacy code) |
| §23 Static / CI Enforcement | 3368-3454 | 30+ forbidden patterns + module size + import-linter |
| §24 Testing Blueprint | 3456-3525 | Per-guarantee test matrix |
| §25.2 32-step migration sequence | 3538-3576 | Phase 1 = Steps 1-7 + 9 + 11-18 (16 steps after omitting N/A 8 + deferred 10) |
| §28 19 explicit decisions | 3722-3744 | Target package + EventEnvelope + EventRegistry + Protocols + InProcessEventBus + etc |

### 1.3 Manifest (`layers/00_FUTURE_OWNERSHIP_MANIFEST.md`)

Read: §3.2 (Horizontal foundations), §4.2 (Reliability), §4.11 (Eventing), §5 (Cross-layer invariants), §6 (Anti-patterns), §8 (Marker conventions: EVT-NN + REL-NN).

### 1.4 Architecture Rules (`layers/00_FUTURE_ARCHITECTURE_RULES.md`)

Read: §2.2 (Horizontal foundations don't import from verticals), §7.1 (No module-level globals), §10 (Anti-pattern enforcement).

---

## 2. Key Invariants Captured (with exact citation)

### 2.1 Eventing Invariants

| ID | Invariant | Source |
|----|-----------|--------|
| F-001 | EventEnvelope is frozen dataclass with closed-list standard fields | Architecture §6 + Blueprint §6.1 |
| F-003 | Event subscribers run on Qt main thread for UI subscribers (via MainThreadDispatcher) | Architecture §5 + Blueprint §9 + §12 |
| F-004 | Subscriptions use WeakRef; lambda subscribers REJECTED at registration | Architecture §10 + Blueprint §8.3 |
| F-006 | Audit alert canonical event = `audit_log.failure` (NOT `audit.alert_threshold_reached`) | Blueprint F-006 resolution |
| F-009 | Supporting Protocols (MainThreadDispatcher / CancelToken / ProgressCallback / etc.) live INSIDE shared_primitives/ as adjuncts | Architecture §22.11 amendment |
| F-11 | Subscriber identity used for unsubscribe; bound-method-of-local-class rejected (EVT-02) | Architecture §10 + Blueprint §8.3 |
| EVT-02 | Bound-method-of-local-class subscriber → REJECTED at registration | Blueprint §8.3 |
| Post-commit | `is_committed_state` flag enforced; AST + runtime guard on `publish_after_commit` | Architecture §7 + Blueprint §11.12 |
| 33 events | Closed-list event registry; new events require Architecture amendment | Architecture §6.1 + §6.6 |
| Slow subscriber | 100ms WARN threshold for main-thread subscribers | Architecture §9 + Blueprint §8.10 |

### 2.2 Reliability Invariants

| ID | Invariant | Source |
|----|-----------|--------|
| F-001-REL | 16-value FailureCategory enum (NOT 7-value FailureClass) | Blueprint §19.1 + RCG-001 F-001 resolution |
| F-002-REL | 11 SCREAMING_SNAKE retry policy names (NOT lowercase.dotted) | Blueprint §16.4 + RCG-001 F-002 resolution |
| F-003-REL | 13 SCREAMING_SNAKE timeout policies; BACKUP_TIMEOUT=120s preserved (F-015 invariant) | Blueprint §18.2 + RCG-001 F-003 resolution |
| F-005-REL | Dot-namespaced breaker names (cycle.notification + comm.* + secret_store.fetch) | Blueprint §17.3 + RCG-001 F-005 resolution |
| F-007-REL | AuthenticationError → AUTHENTICATION_FAILED + `bypass_breaker=True` (Batch 10 invariant) | Blueprint §19.3 + RCG-001 F-007 resolution |
| CB-01 | CircuitBreaker state transitions atomic; failure_count + last_failure_time read together | Architecture §14 |
| Dual-clock | NTP backward step doesn't trigger half-open prematurely (Batch 07 / Snake.md 6.18) | Architecture §14 |
| H-3 | Atomic snapshot of breaker state (returned tuple is consistent) | Architecture §14 |
| Callbacks outside lock | Breaker on_open/on_close callbacks invoked OUTSIDE the state lock | Architecture §14 |
| NO_RETRY | Validation/business errors not retried; `NO_RETRY` policy + non-retryable categories | Architecture §11 + Blueprint §16.4 |
| No nested retries | Static check forbids retry-inside-retry; NestedRetryGuard tripwire | Architecture §11 + Blueprint §15 |
| `requires_idempotent` | RetryPolicy default `requires_idempotent=True`; opt-out per call | Blueprint §16.1 |

### 2.3 Threading + Cancellation Invariants

| ID | Invariant | Source |
|----|-----------|--------|
| Cooperative cancel | `QThread.terminate()` FORBIDDEN; workers check `CancelToken.is_cancelled()` at safe checkpoints | Architecture §15 + Blueprint §13 + Snake.md 5.7 |
| Main-thread explicit | UI implements concrete Qt dispatcher; primitives Protocol-only | Architecture §22.11 + Blueprint §12 |
| ProgressUpdate typed | `ProgressUpdate` dataclass; raw `dict[str, Any]` callbacks REJECTED | Blueprint §14 + §23.1 |
| Boolean flags forbidden | `self._cancelled = bool` patterns rejected; CancelToken Protocol mandatory | Blueprint §22.1 + §23.1 |

### 2.4 Correlation Invariants

| ID | Invariant | Source |
|----|-----------|--------|
| UUID4 hex | correlation_id + event_id = `uuid4().hex` (32-char lowercase) | Blueprint §20 |
| Explicit propagation | `CorrelationContext` parameter passed explicitly; ContextVars only at Communication boundary middleware + Logging adapter | Architecture §22.11 + Blueprint §20 |
| Frozen dataclass | `CorrelationContext` is frozen dataclass with closed-list fields | Blueprint §20 |

---

## 3. Canonical Sub-Package Layout (per Blueprint §5.1)

```
src/shared_primitives/
├── __init__.py                     # Public exports (Protocol surface)
├── events/
│   ├── __init__.py
│   ├── event_envelope.py           # EventEnvelope frozen dataclass
│   ├── event_types.py              # Closed-list event_name + payload schema unions
│   ├── event_schema.py             # Schema validation utilities
│   ├── event_registry.py           # Closed-list registry of 33+ approved events
│   ├── event_publisher.py          # EventPublisher Protocol
│   ├── event_subscriber.py         # EventSubscriber Protocol + Subscription handle
│   ├── event_bus.py                # InProcessEventBus implementation (injected)
│   ├── event_ids.py                # Event ID generator (UUID4 hex)
│   ├── subscription.py             # Subscription lifecycle dataclass
│   ├── subscriber_registry.py      # WeakRef-based registry (F-004 / F-11 / EVT-02)
│   ├── delivery_policy.py          # Sync vs main-thread vs background dispatch
│   ├── post_commit_events.py       # Post-commit hook integration
│   └── event_names.py              # Canonical EventNames class (per §7.4.1)
├── threading/
│   ├── __init__.py
│   ├── main_thread_dispatcher.py   # MainThreadDispatcher Protocol (per §12)
│   ├── cancel_token.py             # CancelToken Protocol (per §13)
│   ├── progress_callback.py        # ProgressCallback Protocol + ProgressUpdate dataclass (per §14)
│   └── worker_context.py           # WorkerContext dataclass (correlation_ids + cancel_token)
├── reliability/
│   ├── __init__.py
│   ├── failure_classifier.py       # FailureClassifier Protocol + FailureCategory enum (16 values)
│   ├── retry_policy.py             # RetryPolicy frozen dataclass + 11 named policies registry
│   ├── retry_executor.py           # RetryExecutor concrete
│   ├── timeout_policy.py           # TimeoutPolicy frozen dataclass + 13 named timeouts
│   ├── circuit_breaker.py          # CircuitBreaker concrete + state machine
│   ├── breaker_registry.py         # BreakerRegistry — closed-list registration
│   ├── reliability_context.py      # ReliabilityContext bundle
│   └── nested_retry_guard.py       # Tripwire to detect retry-inside-retry
├── correlation/
│   ├── __init__.py
│   ├── correlation_id.py           # correlation_id generator
│   ├── request_id.py               # request_id generator
│   ├── event_id.py                 # event_id generator
│   ├── job_id.py                   # job_id generator
│   └── correlation_context.py      # CorrelationContext frozen dataclass
└── contracts/
    ├── __init__.py
    ├── result.py                   # Generic Result[T, E] dataclass
    ├── errors.py                   # Cross-cutting typed exception base classes
    ├── lifecycle_hooks.py          # start() / stop() Protocols
    └── typed_protocols.py          # Re-exports of all primitive Protocols
```

> **NOT INCLUDED**: `shared_primitives/file_safety/` (per Blueprint §5.2 + §21.3) and `shared_primitives/compatibility/` (per II-07 — rewrite-from-scratch).

---

## 4. Files Touched in Phase 0 That Phase 1 Builds On

| Phase 0 File | Phase 1 Use |
|--------------|-------------|
| `pyproject.toml` | Already has python_requires=">=3.13,<3.14"; mypy strict on shared_primitives + business_logic + database; pytest discovery |
| `src/shared_primitives/__init__.py` | Will be expanded with public Protocol exports |
| `.pre-commit-config.yaml` | Already runs ruff + ruff-format + mypy on shared_primitives |
| `tests/__init__.py` | Empty; Phase 1 will add `tests/unit/shared_primitives/` |
| `tests/_strategies/__init__.py` | Empty; Phase 1 will add Hypothesis strategies for IDs / payloads |

---

## 5. What Phase 1 Will NOT Do

### 5.1 Excluded by Blueprint amendment
- `shared_primitives/file_safety/` — forbidden per Blueprint §5.2 + §21.3
- `AtomicFileOps` Protocol — EXCLUDED entirely per Blueprint §21.5

### 5.2 Excluded by user decision Q-02 / II-07
- `shared_primitives/compatibility/` — N/A (rewrite-from-scratch, no legacy)
- `legacy_event_bus_adapter.py` — N/A (Step 8 of §25.2 skipped)
- `legacy_circuit_breaker_adapter.py` — N/A
- All Step 24-32 migration steps — N/A (no legacy to migrate)

### 5.3 Deferred to later phases
- Step 10 (Qt concrete `QtMainThreadDispatcher`) — Phase 8 (UI compose) per Blueprint §12.10
- Step 19 (Logging observer hooks) — Phase 3 (Logging)
- Step 20 (Lifecycle bootstrap hooks) — Phase 9 (Lifecycle)
- Step 21 (Services consumer hooks) — Phase 6 (Services & Jobs)
- Step 22 (Communication SSE mapping) — Phase 7 (Communication)
- Step 23 (UI subscription adapter hooks) — Phase 8 (UI)

---

## 6. Coding-Time Dependencies Verified

| Phase 1 needs | Phase from | Status |
|---------------|------------|---------|
| Python 3.13 | Phase 0 | ✅ Installed (3.13.13) |
| pyproject.toml with all 25 baseline pins | Phase 0 | ✅ Validated `pip install -e .[dev]` |
| ruff + ruff-format + mypy strict + pytest + pre-commit | Phase 0 | ✅ All run green on empty src/ |
| Empty package skeleton (10 packages) | Phase 0 | ✅ All `__init__.py` present |
| docker-compose.test.yml PostgreSQL 16 | Phase 0 | ✅ Connection test passed (NOT needed for Phase 1 — Phase 4) |
| CI workflow | Phase 0 | ✅ ci.yml present (will run on first push) |

> Phase 1 has zero coding-time dependencies on verticals (per Architecture Rules §2.2). All primitives are Protocol contracts + pure stdlib + dataclasses; UI/Communication/Database concretes implement the Protocols later.

---

## 7. Dependencies on Phase 1 (informational)

Phase 1 deliverables consumed by:
- **Phase 2 (Configuration)**: typed Policy Protocols + EventPublisher (publishes `settings.changed`)
- **Phase 3 (Logging)**: subscribes to retry/breaker/eventing operational events; consumes CorrelationContext
- **Phase 4 (Database)**: publishes `cases.added` / `cases.updated` / etc. via post-commit hook; consumes CancelToken
- **Phase 5 (Business Logic)**: ZERO consumption (BL is pure deterministic per Architecture §19)
- **Phase 6 (Services & Jobs)**: primary publisher; consumes RetryExecutor + CircuitBreaker + CancelToken + ProgressCallback
- **Phase 7 (Communication)**: subscribes for SSE bridging; consumes RetryExecutor + named breakers (`comm.*`)
- **Phase 8 (UI)**: subscribes via Gateway-injected publisher; implements concrete Qt MainThreadDispatcher
- **Phase 9 (Lifecycle)**: invokes start()/stop() on Eventing + Reliability; constructs InProcessEventBus + BreakerRegistry

---

> **التاريخ**: 2026-05-07.
> **القاعِدَة**: كل قَرار في `02_decisions_log.md` يُشير إلى evidence في هذا الملف.
