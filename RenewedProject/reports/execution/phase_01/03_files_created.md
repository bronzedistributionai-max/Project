# Phase 1 — Files Created

> **Purpose**: log of every file created (or substantially rewritten) in Phase 1
> with reasoning + Blueprint citation.
> **التاريخ**: 2026-05-07.

---

## Source files (`src/shared_primitives/`)

### Top-level

| File | Purpose | Source |
|------|---------|--------|
| `src/shared_primitives/__init__.py` | Public-surface re-exports of every Protocol / dataclass / enum / typed exception / factory across the 5 sub-packages. | Blueprint §3.4 + §5.1 + D-26 |

### `contracts/` (sub-package — supporting contracts per §22.11 amendment 5+6)

| File | Purpose | Source |
|------|---------|--------|
| `contracts/__init__.py` | Public exports. | §5.1 |
| `contracts/result.py` | `Result[T, E]` PEP 695 generic dataclass + `Success` + `Failure` variants. | §22.11 amendment 6 |
| `contracts/lifecycle_hooks.py` | `Startable` / `Stoppable` / `LifecycleAware` Protocols. | §22.11 amendment 6 + Lifecycle future §8.5 |
| `contracts/errors.py` | `CrossCuttingError` base + 6 typed subclasses (LambdaSubscriberRejected, LocalClassMethodSubscriberRejected, NestedRetryDetectedError, OperationCancelledError, PrimitiveAlreadyStartedError, PrimitiveNotStartedError). | §22.11 amendment 5 + §13 |

### `correlation/` (sub-package — correlation adjuncts per §22.11 amendment 4)

| File | Purpose | Source |
|------|---------|--------|
| `correlation/__init__.py` | Public exports of CorrelationContext + 4 ID generators. | §22.11 + §20 |
| `correlation/correlation_context.py` | `CorrelationContext` frozen dataclass (correlation_id + request_id + job_id + user_hash + scope). | §22.11 amendment 4 + §20 |
| `correlation/correlation_id.py` | `generate_correlation_id()` → 32-char UUID4 hex. | §20 |
| `correlation/event_id.py` | `generate_event_id()` → 32-char UUID4 hex. | §20 |
| `correlation/request_id.py` | `generate_request_id()` → 32-char UUID4 hex. | §20 |
| `correlation/job_id.py` | `generate_job_id()` → 32-char UUID4 hex. | §20 |

### `threading/` (sub-package — threading adjuncts per §22.11 amendments 1-3)

| File | Purpose | Source |
|------|---------|--------|
| `threading/__init__.py` | Public exports. | §22.11 line 2181 |
| `threading/main_thread_dispatcher.py` | `MainThreadDispatcher` Protocol + `NoOpMainThreadDispatcher`. | §22.11 amendment 1 + §12 |
| `threading/cancel_token.py` | `CancelToken` Protocol + `NoOpCancelToken`. | §22.11 amendment 2 + §13 |
| `threading/progress_callback.py` | `ProgressCallback` Protocol + `ProgressUpdate` frozen dataclass. | §22.11 amendment 3 + §14 |

### `events/` (sub-package — Eventing primitive)

| File | Purpose | Source |
|------|---------|--------|
| `events/__init__.py` | Public exports. | §5.1 |
| `events/delivery_policy.py` | `DeliveryPolicy` StrEnum (SYNC_LOCAL / MAIN_THREAD / BACKGROUND). | §6.10 + §9 |
| `events/event_envelope.py` | `EventEnvelope` frozen dataclass with 16 fields + `ENVELOPE_SCHEMA_VERSION = 1` + `ProducerLayer` / `ProcessRole` / `RedactionClassification` Literal aliases. | §6.1 |
| `events/event_names.py` | Canonical `EventNames` class with 80+ closed-list constants (per §7.4.1). | §7.4.1 |
| `events/event_registry.py` | `EventDefinition` + `EventRegistry` + `UnknownEventError` + `DuplicateEventNameError` + 9 self-published payload dataclasses + 12 Cross-Cutting self-event registrations + `get_default_registry()` lazy singleton. | §7.1 + §7.2 + §7.4.1 |
| `events/event_publisher.py` | `EventPublisher` Protocol + `CommitHook` PEP 695 type alias + `CommittedEventBypassError` + `EventPayloadShapeError`. | §8.1 + §11 |
| `events/event_subscriber.py` | `EventSubscriber` Protocol. | §8.2 |
| `events/subscription.py` | `Subscription` frozen dataclass + `SubscriberHandler` type alias. | §8.2 |
| `events/subscriber_registry.py` | `SubscriberRegistry` (WeakRef + WeakMethod cleanup) + `_SubscriberEntry` + lambda/local-class rejection. | §8.3 + §8.5 |
| `events/event_bus.py` | `InProcessEventBus` (publisher + subscriber + dispatch with failure isolation + slow-subscriber WARN + post-commit-after-commit_hook) + `create_in_process_event_bus(...)` factory. | §9 + §11 + §8.8 + §8.10 |

### `reliability/` (sub-package — Reliability primitive)

| File | Purpose | Source |
|------|---------|--------|
| `reliability/__init__.py` | Public exports. | §5.1 |
| `reliability/failure_classifier.py` | `FailureCategory` 16-value enum + `FailureClassifier` Protocol + `DefaultFailureClassifier` concrete with ~40 typed-exception → category mappings + Windows winerror transient set + sqlite3 transient substring set. | §19.1 + §19.3 + RCG-001 F-001 + F-007 |
| `reliability/retry_policy.py` | `RetryPolicy` frozen dataclass + 11 named first-impl policies (SCREAMING_SNAKE) + `RetryPolicyRegistry` + `BackoffStrategy` PEP 695 type alias + `UnknownRetryPolicyError` + `get_default_retry_policy_registry()` lazy singleton. | §16.1 + §16.4 + RCG-001 F-002 + F-008 |
| `reliability/timeout_policy.py` | `TimeoutPolicy` frozen dataclass + 13 named first-impl timeouts (SCREAMING_SNAKE; BACKUP_TIMEOUT=120s F-015 preserved) + `TimeoutPolicyRegistry` + `OnTimeoutAction` PEP 695 type alias + `UnknownTimeoutPolicyError` + `get_default_timeout_policy_registry()` lazy singleton. | §18.1 + §18.2 + RCG-001 F-003 |
| `reliability/circuit_breaker.py` | `CircuitBreaker` 3-state machine (CLOSED/OPEN/HALF_OPEN) + `BreakerState` StrEnum + `CircuitBreakerSettings` + `CircuitBreakerSnapshot` (H-3 atomic) + `CircuitOpenError`. CB-01 + dual-clock + callbacks-outside-lock invariants preserved. | §17.1 + Architecture §14 + Snake.md 6.18 |
| `reliability/breaker_registry.py` | `BreakerRegistry` closed-list + `register_named()` convenience + `BreakerNotRegisteredError` + `DuplicateBreakerNameError` + `DEFAULT_BREAKER_NAMES` (5 first-impl breakers). | §17.2 + §17.3 + RCG-001 F-005 |
| `reliability/retry_executor.py` | `RetryExecutor` (retry / backoff / cancel / timeout / classification) + `RetryAttempt` + `RetryResult[TValue]` PEP 695 generic + `RetryExhaustedError` + `RetryBudgetExhaustedError`. Per-attempt cancel_token polling + bounded-slice sleep. Emits retry.attempt / retry.exhausted / retry.budget.exhausted / failure.classified.{transient,permanent}. | §16.2 |
| `reliability/nested_retry_guard.py` | `NestedRetryGuard` thread-local stack + `guard()` context manager + `create_nested_retry_guard()` factory. Emits `nested_retry.detected` event on outer-in-flight detection. | §15 + §16.5 |
| `reliability/reliability_context.py` | `ReliabilityContext` frozen-dataclass injection bundle (executor + 3 registries + classifier + nested guard). | §15.1 |

---

## Test files (`tests/unit/shared_primitives/`)

| File | Coverage | Test count |
|------|----------|------------|
| `tests/unit/shared_primitives/contracts/test_contracts.py` | Result + Success + Failure + lifecycle Protocols + 6 typed exceptions inherit from CrossCuttingError. | 13 |
| `tests/unit/shared_primitives/correlation/test_correlation.py` | All 4 ID generators return 32-char lowercase hex; uniqueness; CorrelationContext immutable + minimal/full construction. Hypothesis-driven UUID4 hex strategy. | 9 |
| `tests/unit/shared_primitives/threading/test_threading.py` | NoOp dispatcher + token Protocol satisfaction; ProgressUpdate frozen + indeterminate; custom CancelToken + ProgressCallback Protocol satisfaction. | 14 |
| `tests/unit/shared_primitives/events/test_event_envelope.py` | EventEnvelope construction + frozen + payload mapping + role optional + ENVELOPE_SCHEMA_VERSION=1. | 5 |
| `tests/unit/shared_primitives/events/test_event_registry.py` | Register/get/has/all + UnknownEventError + DuplicateEventNameError + default registry pre-population (eventing observability + reliability + circuit breaker events) + `audit_log.failure` canonical name (F-006) + Batch 19F semantic split + singleton. | 11 |
| `tests/unit/shared_primitives/events/test_event_bus.py` | Subscribe + sync dispatch + registration order + UnknownEventError on subscribe + lambda rejection (F-004) + local-class rejection (EVT-02) + owner required + failure isolation + observability events on subscriber crash + closed-bus drop + idempotent release + slow-subscriber WARN. | 11 |
| `tests/unit/shared_primitives/reliability/test_failure_classifier.py` | 16-value enum count + canonical names + Hypothesis lowercase value + DefaultFailureClassifier Protocol + UNKNOWN default + OperationCancelledError → UNKNOWN + KeyboardInterrupt → UNKNOWN + TimeoutError → TIMEOUT + PermissionError → TRANSIENT_IO + OSError winerror routing + AuthenticationError → AUTHENTICATION_FAILED (F-007) + AuthorizationDeniedError → AUTHORIZATION_FAILED + ValidationError → VALIDATION_ERROR + register_type_mapping. | 16 |
| `tests/unit/shared_primitives/reliability/test_retry_policy.py` | 11 named policies count + SCREAMING_SNAKE format + canonical name set + SMB_FILE_OPERATION_RETRY Issue 016 pattern + BACKUP_RETRY 120s F-015 + NO_RETRY all-categories non-retryable + COMMUNICATION_REQUEST_RETRY breaker_name + DB_TRANSIENT_RETRY categories + frozen + requires_idempotent default + RetryPolicyRegistry register/get/duplicate/default-singleton. | 15 |
| `tests/unit/shared_primitives/reliability/test_timeout_policy.py` | 13 timeouts count + BACKUP_TIMEOUT=120s + SCREAMING_SNAKE format + canonical names + import/export user-cancelable + change_log_poll_timeout=30s + frozen + registry register/get/duplicate/default-singleton. | 12 |
| `tests/unit/shared_primitives/reliability/test_circuit_breaker.py` | Starts CLOSED + opens after threshold + OPEN raises CircuitOpenError + OPEN→HALF_OPEN after recovery + HALF_OPEN success → CLOSED + HALF_OPEN failure → OPEN + consecutive_failures reset on success + H-3 atomic snapshot + manual reset + non-empty name + BreakerRegistry register_named + duplicate + unknown + snapshot-all. | 13 |
| `tests/unit/shared_primitives/reliability/test_retry_executor.py` | Success first attempt + retry → success on attempt 2 + non-retryable raises immediately + max attempts → RetryExhaustedError + cancel before first attempt + NoOp token + overall budget exhausted → RetryBudgetExhaustedError + unknown category default raise + nested_retry_guard interaction. | 9 |
| `tests/unit/shared_primitives/reliability/test_nested_retry_guard.py` | Factory + starts inactive + active within context + nested invocation detected + pop on exception + per-thread isolation. | 6 |
| `tests/_strategies/shared_primitives.py` | Hypothesis strategies for UUID4 hex / correlation / event / request / job IDs / FailureCategory / retry-policy-name. | (helper module) |

**Total Phase 1 tests**: **134 tests, 100% passing** (1.07s wall-clock).

---

## Configuration changes

| File | Change | Reason |
|------|--------|--------|
| `pyproject.toml` (lint config) | Added per-file-ignores for `src/shared_primitives/**/*.py`: RUF022, N818, S101, S105, S311, C901. Added S311 to tests ignore list. | Phase 1 02_decisions_log.md D-26: typed-error names + grouped __all__ + defensive asserts + event-name strings + retry jitter + state-machine complexity are intentional design choices. |

---

## Files NOT Touched in Phase 1 (per Phase spec + Blueprint amendments)

- `src/shared_primitives/file_safety/` — does NOT exist (forbidden per Blueprint §5.2 + §21.3).
- `src/shared_primitives/compatibility/` — does NOT exist (II-07: rewrite-from-scratch, no legacy shims).
- `src/business_logic/` — Phase 5 owns; remains skeleton-only (`__init__.py`).
- `src/database/` / `src/configuration/` / `src/services/` / `src/communication/` / `src/ui/` / `src/lifecycle/` / `src/logging_diagnostics/` / `src/file_safety/` — later phases.
- Phase 0 baseline files (`pyproject.toml` deps, `.pre-commit-config.yaml`, `docker-compose.test.yml`, etc.) — only the ruff lint per-file-ignores section was extended.

---

## File counts

| Category | Count |
|----------|-------|
| Source files (`src/shared_primitives/`) | 33 (`.py`) |
| Test files (`tests/unit/shared_primitives/` + `tests/_strategies/`) | 18 (`.py`, includes `__init__.py`) |
| Phase 1 reports (`reports/execution/phase_01/`) | 5 (this file + 00_INDEX + 01_evidence_log + 02_decisions_log + 99_completion) |
| Configuration deltas | 1 (`pyproject.toml` ruff section) |
| **Total Phase 1 deliverable** | **57 files** |

---

> **التاريخ**: 2026-05-07.
> **القاعِدَة**: لا ملف بدون citation.
