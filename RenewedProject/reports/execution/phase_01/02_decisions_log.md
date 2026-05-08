# Phase 1 — Decisions Log

> **Purpose**: كل قَرار مُتَّخَذ في Phase 1 مع citation + reasoning.
> **القاعِدَة**: لا قَرار بدون مَصدَر صَريح أَو implicit inference مُعلَن.
> **التاريخ**: 2026-05-07.

---

## Decision Catalog

### D-01 — Sub-package layout: `cancellation/` + `progress/` MERGED into `threading/`

**Context**: The roadmap file `roadmap/phases/phase_01_cross_cutting_primitives.md` (lines 44-45) listed:
- `src/shared_primitives/cancellation/cancel_token.py`
- `src/shared_primitives/progress/progress.py`

This contradicts Cross-Cutting Implementation Blueprint §5.1 (lines 597-604) and §22.1 (lines 3276-3278) which place all three Protocols inside a single `threading/` package:
- `shared_primitives/threading/main_thread_dispatcher.py`
- `shared_primitives/threading/cancel_token.py`
- `shared_primitives/threading/progress_callback.py`

It also contradicts Architecture §22.11 (line 2181):
> «`shared_primitives/threading/` — supporting contracts (MainThreadDispatcher Protocol + CancelToken Protocol + ProgressCallback Protocol + ProgressUpdate dataclass).»

**Decision**: Phase 1 follows the canonical Blueprint §5.1 layout — `threading/` package contains all 3 Protocols (MainThreadDispatcher + CancelToken + ProgressCallback). The roadmap's `cancellation/` and `progress/` sub-package paths are an error in the roadmap.

**Source**:
- Blueprint §5.1 lines 597-604 (canonical package tree).
- Blueprint §22.1 lines 3276-3278 (compatibility migration table — confirms `threading/` paths).
- Architecture §22.11 line 2181 (authorized package layout).

**Risk**: Documentation drift — the roadmap will need a follow-up correction (recorded as finding for after Phase 1).

**Why this decision**: Blueprint and Architecture both unambiguously specify `threading/`. Contradicting the Blueprint to follow the roadmap would create implementation drift from canonical contracts. Per "كل شيء بدون دليل فهو باطل" — Blueprint+Architecture evidence outweighs the single roadmap-file deviation.

**Acceptance**: §6.1 of phase spec preserved (CancelToken Protocol + ProgressCallback Protocol both authored). Different file paths only.

---

### D-02 — Step 8 (`legacy_event_bus_adapter.py`) SKIPPED

**Context**: Blueprint §25.2 Step 8 (line 3550): «Implement compatibility adapter (`legacy_event_bus_adapter.py`)».

**Decision**: SKIP entirely.

**Source**:
- User Q-02 acceptance: «Q-02 acceptance لـ II-01 إلى II-13 implicit inferences. نعم مقبولة».
- II-07 implicit inference (recorded in `decisions/implementation_details/01_phase_00_inferences.md`): rewrite-from-scratch with no legacy code import / port / migrate.
- Phase spec (`roadmap/phases/phase_01_cross_cutting_primitives.md`) line 41: «**NOT** legacy_event_bus_adapter (II-07: rewrite-from-scratch)».

**Risk**: ZERO — no legacy `utils/event_bus.py` exists in the new project (clean slate).

**Why this decision**: There is no legacy module to adapt; creating an empty shim adds no value and adds an immediate removal-gate violation.

---

### D-03 — Step 10 (Qt concrete `QtMainThreadDispatcher`) DEFERRED to Phase 8

**Context**: Blueprint §25.2 Step 10 (line 3552): «UI compose implements concrete `QtMainThreadDispatcher` (per UI blueprint §10.5)».

**Decision**: Phase 1 implements the **Protocol** only (`threading/main_thread_dispatcher.py` — Step 9). The Qt-specific concrete is deferred to Phase 8 (UI compose entrypoint).

**Source**:
- Blueprint §12.10 (acceptance): «`MainThreadDispatcher` Protocol committed at `shared_primitives/threading/main_thread_dispatcher.py`» — Protocol-only.
- Blueprint §25.2 Step 10 line 3552: «UI compose implements concrete» — explicitly deferred.
- Phase spec line 43: «**NOT** Qt concrete dispatcher (Phase 8 UI compose)».

**Risk**: Phase 1 acceptance §6.1 «Lifetime safety: ... main-thread marshalling» can only be tested with a `FakeMainThreadDispatcher` (synchronous, no Qt) in Phase 1; full F-01 invariant verification requires Phase 8 Qt concrete.

**Why this decision**: Cross-Cutting forbid `from PyQt6` imports inside `shared_primitives/` (Blueprint §23.1). The Protocol surface is enough for Phase 1 publishers/subscribers; Phase 8 will inject the Qt concrete at composition time.

---

### D-04 — Steps 19-23 (consumer integration hooks) DEFERRED to consumer phases

**Context**: Blueprint §25.2 Steps 19-23 are integration hooks per consumer layer (Logging / Lifecycle / Services / Communication / UI).

**Decision**: Phase 1 implements pure Cross-Cutting primitives only. Integration hooks land in their respective phases:
- Step 19 (Logging observers) → Phase 3
- Step 20 (Lifecycle bootstrap) → Phase 9
- Step 21 (Services consumer) → Phase 6
- Step 22 (Communication SSE mapping) → Phase 7
- Step 23 (UI subscription adapter) → Phase 8

**Source**: Blueprint §31.5 (lines 3972-3978) — explicit statement of cross-layer wiring deferred to those layers' implementations.

---

### D-05 — Steps 24-32 (consumer migration + shim removal) N/A in rewrite

**Context**: Blueprint §25.2 Steps 24-32 are migration steps replacing legacy patterns with new primitives.

**Decision**: SKIP entirely.

**Source**: II-07 — no legacy code exists; rewrite-from-scratch.

---

### D-06 — `shared_primitives/file_safety/` NOT CREATED

**Context**: Blueprint §5.2 (lines 635-643) + §21.3 explicitly forbid `shared_primitives/file_safety/`. File Safety = path/name validation only at `Code/utils/file_safety/` (or its src-layout equivalent).

**Decision**: Phase 1 does NOT touch File Safety. File Safety is a separate Shared Foundation contract owned at a sibling package; its implementation may land in a later phase (when the first consumer layer needs path validation).

**Source**:
- Blueprint §5.2 + §21.3 + §21.9 (canonical package location: `Code/utils/file_safety/`).
- Architecture §22.12 amendment.

**Future note**: When File Safety implementation begins, place it under `src/file_safety/` (our src-layout equivalent of `Code/utils/file_safety/`). This is OUTSIDE Phase 1 scope.

---

### D-07 — `shared_primitives/compatibility/` NOT CREATED

**Context**: Blueprint §5.1 includes `compatibility/` for migration shims.

**Decision**: SKIP entirely (no legacy code → no shims).

**Source**: II-07.

---

### D-08 — `EventNames` class authorized via Blueprint §7.4.1 (canonical strings)

**Context**: Blueprint §7.4.1 introduces a canonical `EventNames` class with 30+ string constants (e.g., `EventNames.CASES_ADDED = 'cases.added'`).

**Decision**: Implement `events/event_names.py` exporting an `EventNames` class with all closed-list constants from Blueprint §7.4.1. Internal code uses `EventNames.CASES_ADDED` (NEVER the raw string literal — would fail static check).

**Source**: Blueprint §7.4.1 + §23.1 row "Raw event-name string literal in publish/subscribe call".

---

### D-09 — `FailureCategory` enum has 16 values (NOT 7)

**Context**: RCG-001 / F-001 reconciliation: Blueprint §19.1 originally had 7-value `FailureClass`; reconciliation aligns with Architecture §13.1's 16-value `FailureCategory`.

**Decision**: Implement `reliability/failure_classifier.py` with the 16-value `FailureCategory` enum verbatim from Architecture §13.1.

**Source**: Architecture §13.1 + Blueprint §19.1 (post-reconciliation).

---

### D-10 — 11 SCREAMING_SNAKE retry policy names (NOT lowercase.dotted)

**Context**: RCG-001 / F-002 reconciliation aligned Blueprint to Architecture §12.1 SCREAMING_SNAKE names.

**Decision**: Implement `reliability/retry_policy.py` with 11 named policies as `RetryPolicy(name='SMB_FILE_OPERATION_RETRY', ...)` etc.

**11 first-impl policies** (per Blueprint §16.4 + Architecture §12.1):
1. `SMB_FILE_OPERATION_RETRY`
2. `UPLOAD_STAGING_RETRY`
3. `ATOMIC_FILE_REPLACE_RETRY`
4. `EXPORT_WRITE_RETRY`
5. `IMPORT_FTS_RETRY`
6. `SCHEDULER_RESCHEDULE_RETRY`
7. `COMMUNICATION_REQUEST_RETRY`
8. `DEAD_LETTER_DISPATCH_RETRY`
9. `BACKUP_RETRY`
10. `DB_TRANSIENT_RETRY`
11. `NO_RETRY`

**Source**: Architecture §12.1 + Blueprint §16.4 (post-reconciliation).

---

### D-11 — 13 SCREAMING_SNAKE timeouts; BACKUP_TIMEOUT=120s preserved

**Context**: RCG-001 / F-003 reconciliation: F-015 invariant (BACKUP_TIMEOUT=120s, NOT 60s).

**Decision**: Implement `reliability/timeout_policy.py` with 13 named timeouts; `BACKUP_TIMEOUT = 120` (seconds).

**Source**: Architecture §15.2 + Blueprint §18.2 + F-015 invariant.

---

### D-12 — Dot-namespaced breaker names (cycle.notification + comm.* + secret_store.fetch conditional)

**Context**: RCG-001 / F-005 reconciliation aligned Blueprint to Architecture §14.3 dot-namespaced names.

**Decision**: Implement `reliability/breaker_registry.py` with named breakers:
- `cycle.notification` — Services & Jobs
- `comm.rpc_default` — Communication
- `comm.changes_poll` — Communication
- `comm.upload_staging` — Communication
- `comm.events_sse` — Communication
- `secret_store.fetch` — Configuration (conditional)

> `database.connection` + `external_reporter.send` deferred to layer-future amendments per Blueprint §17.3.

**Source**: Architecture §14.3 + Blueprint §17.3.

---

### D-13 — `AuthenticationError → AUTHENTICATION_FAILED + bypass_breaker=True` (Batch 10 invariant)

**Context**: RCG-001 / F-007 reconciliation: revoked token must NOT trip breaker.

**Decision**: `failure_classifier.py` includes mapping `AuthenticationError → AUTHENTICATION_FAILED`; default `bypass_breaker=True` on the `AuthenticationError`-classified retry attempts.

**Source**: Blueprint §19.3 row + Architecture §11.12 + §13.2 + Batch 10 invariant.

---

### D-14 — Audit alert canonical name = `audit_log.failure` (NOT `audit.alert_threshold_reached`)

**Context**: RCG-001 / F-006 reconciliation.

**Decision**: `EventNames.AUDIT_LOG_FAILURE = 'audit_log.failure'`. The earlier name `audit.alert_threshold_reached` is REMOVED.

**Source**: Architecture §6.1 + §6.6 + Blueprint §7.4 (post-reconciliation).

---

### D-15 — `EventEnvelope` is frozen dataclass with 16 closed-list fields

**Context**: Blueprint §6.1 specifies the EventEnvelope fields.

**Decision**: Implement `events/event_envelope.py` with frozen dataclass containing:
- `schema_version: int` (envelope-level)
- `event_name: str` (must match registry)
- `event_id: str` (UUID4 hex)
- `correlation_id: str | None`
- `causation_id: str | None`
- `timestamp_utc: str` (ISO 8601 UTC)
- `producer_layer: Literal['ui','database','business_logic','services','communication','configuration','logging','lifecycle','shared_primitives','tests']`
- `scope: str | None`
- `user_hash: str | None`
- `role: Literal['server','client','standalone'] | None`
- `payload: Mapping[str, object]`
- `delivery_policy: DeliveryPolicy` enum
- `idempotency_key: str | None`
- `redaction_classification: Literal['safe','redacted','sensitive']`
- `payload_schema_version: int`

**Source**: Blueprint §6.1 + Architecture §6.

---

### D-16 — `Subscription` lifecycle dataclass with WeakRef-based cleanup

**Context**: Blueprint §8 + F-004 / F-11 / EVT-02 invariants.

**Decision**: Implement `events/subscription.py` with `Subscription` frozen dataclass containing:
- `subscription_id: str`
- `event_name: str`
- `subscriber_ref: weakref.ReferenceType[Callable]`  (WeakRef)
- `delivery_policy: DeliveryPolicy`
- `supported_schema_versions: frozenset[int]`
- `created_at: float` (monotonic)

`SubscriberRegistry` (Step 6) holds Subscriptions; lambda subscribers REJECTED at registration; bound-methods supported via `WeakMethod`.

**Source**: Blueprint §8 + §8.3 (lambda rejection) + EVT-02.

---

### D-17 — Lambda subscribers REJECTED at registration

**Context**: F-004 / Architecture §10 / Blueprint §8.3.

**Decision**: `EventBus.subscribe(...)` raises `LambdaSubscriberRejected` if `callable.__name__ == '<lambda>'`. Local-function subscribers receive a WARN log (per F-004) but are accepted. Bound-method-of-local-class is REJECTED (EVT-02).

**Source**: Architecture §10 + Blueprint §8.3.

---

### D-18 — `RetryPolicy` is frozen dataclass with `requires_idempotent=True` default

**Context**: Blueprint §16.1 + Architecture §11.

**Decision**: `RetryPolicy` frozen dataclass with fields:
- `name: str`
- `max_attempts: int`
- `backoff_strategy: Literal['fixed', 'exponential', 'exponential_jitter']`
- `base_delay_seconds: float`
- `max_delay_seconds: float`
- `timeout_per_attempt_name: str | None`
- `overall_budget_seconds: float | None`
- `retryable_categories: frozenset[FailureCategory]`
- `non_retryable_categories: frozenset[FailureCategory]`
- `bypass_breaker: bool = False`
- `breaker_name: str | None = None`
- `requires_idempotent: bool = True`

**Source**: Blueprint §16.1.

---

### D-19 — `CircuitBreaker` 3-state (CLOSED/OPEN/HALF_OPEN); CB-01 + dual-clock + H-3 + callbacks-outside-lock invariants

**Context**: Architecture §14 + Blueprint §17.

**Decision**: `CircuitBreaker` class with:
- 3 states: CLOSED, OPEN, HALF_OPEN
- Atomic state transitions under `threading.RLock()`
- Dual-clock: monotonic `time.monotonic()` for elapsed comparisons; wall `time.time()` for diagnostics only (Snake.md 6.18 — NTP backward step doesn't trigger half-open prematurely)
- H-3 atomic snapshot: `(state, failure_count, last_failure_monotonic)` returned together
- Callbacks invoked OUTSIDE the lock (releases lock → invokes user callback)

**Source**: Architecture §14 + Blueprint §17 + Snake.md 6.18.

---

### D-20 — `CorrelationContext` frozen dataclass; UUID4 hex IDs

**Context**: Blueprint §20 + Architecture §22.11 (correlation adjuncts).

**Decision**: Implement `correlation/correlation_context.py`:
```python
@dataclass(frozen=True)
class CorrelationContext:
    correlation_id: str  # UUID4 hex
    request_id: str | None  # UUID4 hex (Communication boundary)
    job_id: str | None  # UUID4 hex (Services WorkerPool)
    user_hash: str | None  # SHA-256 hex (Logging redaction)
    scope: str | None  # tenant scope identifier
```

ID generators (`correlation_id.py`, `event_id.py`, `request_id.py`, `job_id.py`) all return `uuid.uuid4().hex` (32 lowercase hex chars).

**Source**: Blueprint §20 + Architecture §22.11.

---

### D-21 — `FailureClassifier` returns `FailureCategory` (NOT raise); typed-exception → category mapping

**Context**: Blueprint §19.2.

**Decision**: `FailureClassifier.classify(exc: BaseException) -> FailureCategory`:
- Closed-list mapping ~40 entries (per Blueprint §19.3)
- Default: `FailureCategory.UNKNOWN` for unmapped exceptions
- Pure: no side effects, no I/O.

**Source**: Blueprint §19.2 + §19.3.

---

### D-22 — `NestedRetryGuard` uses `threading.local()` flag; emits `nested_retry.detected` event on violation

**Context**: Blueprint §15 + Architecture §11.

**Decision**: `nested_retry_guard.py` uses `threading.local()` to track outermost-retry-in-flight; if a second retry attempt starts on the same thread, publishes `EventNames.NESTED_RETRY_DETECTED` event and emits WARN log.

**Source**: Blueprint §15.13 acceptance + Architecture §11.

---

### D-23 — `EventBus.publish` is SYNCHRONOUS; `publish_after_commit` is DEFERRED until commit_hook fires

**Context**: Blueprint §9 + §11.

**Decision**: 
- `EventPublisher.publish(envelope)` → synchronous local dispatch via `InProcessEventBus._dispatch(envelope)` immediately.
- `EventPublisher.publish_after_commit(envelope, commit_hook)` → registers a commit-hook callback; envelope dispatched ONLY when commit_hook fires (Database transaction commits successfully). On rollback → no dispatch.

**Source**: Blueprint §9 + §11.

---

### D-24 — Slow-subscriber WARN at 100ms (configurable)

**Context**: Architecture §9 + Blueprint §8.10 + Open Question §29.10.

**Decision**: Default `slow_subscriber_threshold_ms = 100`. When a main-thread subscriber takes longer, publish `EventNames.EVENTING_SLOW_SUBSCRIBER` event (informational; NOT an error).

**Source**: Architecture §9 + Blueprint §8.10.

---

### D-25 — Logging integration: emit `logging` library calls for WARN; do NOT publish events

**Context**: Phase 1 has zero coupling to Logging layer (Phase 3 not yet implemented).

**Decision**: For Phase 1 internal warnings (lambda subscriber, slow subscriber, nested retry, etc.), use Python's `logging` standard library (`logger.warning(...)`). Phase 3 will add a `logging.Handler` adapter that re-publishes critical warnings as events.

**Source**: implicit — we cannot consume Logging primitives Phase 3 hasn't built yet; Python stdlib `logging` is acceptable per Architecture §22.7 (frozen dataclasses don't preclude stdlib logging).

**Risk**: Phase 3 may need to retrofit `shared_primitives/` to publish `eventing.slow_subscriber` etc. as proper events instead of stdlib log calls. This is acceptable: Phase 3 will inject a handler into Phase 1 modules.

---

### D-26 — `__init__.py` exports limited to public Protocol surface (not concrete classes)

**Context**: Blueprint §3.4 + §5.1 line 581: «Public exports only (Protocol surface; concrete classes via factories)».

**Decision**: Each `__init__.py` exports:
- Frozen dataclasses (EventEnvelope, RetryPolicy, ProgressUpdate, CorrelationContext, etc.)
- Enums (FailureCategory, DeliveryPolicy, BreakerState, etc.)
- Protocols (EventPublisher, EventSubscriber, MainThreadDispatcher, CancelToken, ProgressCallback, FailureClassifier, RetryExecutor, CircuitBreaker)
- Typed exceptions (CrossCuttingError + subclasses, LambdaSubscriberRejected, etc.)
- Factory functions (`create_in_process_event_bus(...)`, `create_breaker_registry()`, `create_retry_executor(...)`)

NEVER export concrete class names directly (per Blueprint §3.4: «consumers receive Protocol via constructor injection, NOT concrete imports»).

**Source**: Blueprint §3.4 + §5.1.

---

### D-27 — Pure stdlib only (no external deps in shared_primitives/)

**Context**: Blueprint §5.3 per-package allowed imports list.

**Decision**: `shared_primitives/` uses pure Python stdlib only:
- `dataclasses`, `enum`, `typing`, `weakref`, `threading`, `queue`, `time`, `uuid`, `secrets`, `logging`, `contextlib`

Forbidden imports verified by Phase 0 ruff config + import-linter (to be added in §23 static checks). NO PyQt6, fastapi, sqlalchemy, pydantic, httpx, etc.

**Source**: Blueprint §5.3.

---

### D-28 — Tests collocated under `tests/unit/shared_primitives/<sub_package>/`

**Context**: Blueprint §24.1.

**Decision**: Test layout:
```
tests/
├── unit/
│   └── shared_primitives/
│       ├── events/
│       ├── threading/
│       ├── reliability/
│       ├── correlation/
│       └── contracts/
└── _strategies/
    └── shared_primitives.py  # Hypothesis strategies for IDs / payloads
```

**Source**: Blueprint §24.1.

---

### D-29 — Hypothesis property tests for: ID generators (UUID4 format), retry backoff calculation (jitter range), failure classification (round-trip), date parsing

**Context**: `decisions/baseline/I21_hypothesis.md` + Blueprint §24.

**Decision**: Phase 1 includes Hypothesis tests for:
- `correlation_id.generate()` → matches `^[0-9a-f]{32}$` regex (32 lowercase hex chars)
- `event_id.generate()` → same
- `RetryPolicy.calculate_delay(attempt, strategy='exponential_jitter')` → within `[base, base*2^attempt]` bounds
- `FailureClassifier.classify(exc)` → roundtrip: `classify(typed_exc) ∈ {expected_categories}` for all ~40 exception types

**Source**: Blueprint §24.2 + I21 baseline.

---

### D-30 — `mypy strict` already enabled for `shared_primitives` in pyproject.toml; no additional config

**Context**: Phase 0 created pyproject.toml with `mypy --strict` for `shared_primitives + business_logic + database`.

**Decision**: No new mypy config. Phase 1 code adheres to strict typing: explicit `Optional`, no `Any`, no untyped def, etc.

**Source**: Phase 0 `pyproject.toml` + I23 baseline.

---

### D-31 — Roadmap file `phase_01_cross_cutting_primitives.md` aligned with canonical Blueprint §5.1 (post-execution follow-up)

**Context**: D-01 above identified that the roadmap file used divergent file paths (`cancellation/` + `progress/` as separate sub-packages, plus shorter file names like `envelope.py` / `registry.py` / `bus.py`). Phase 1 implementation followed canonical Blueprint §5.1 verbatim and recorded the deviation as a follow-up.

**Decision (2026-05-07, post execution)**: rewrite Section 4 (Deliverables) + Section 9 (Static Checks) + Section 10 (Completion Gate) of `roadmap/phases/phase_01_cross_cutting_primitives.md` so the roadmap matches:

1. Canonical sub-package layout per Blueprint §5.1 lines 577-633:
   - `events/event_envelope.py` (NOT `envelope.py`).
   - `events/event_names.py` + `events/event_registry.py` (split, NOT combined).
   - `events/event_publisher.py` + `events/event_subscriber.py` + `events/subscription.py` (3 files, NOT one `protocols.py`).
   - `events/event_bus.py` (NOT `bus.py`).
   - `events/subscriber_registry.py` (NOT `subscribers.py`).
   - `events/delivery_policy.py` (was missing entirely).
   - `threading/cancel_token.py` (NOT `cancellation/cancel_token.py`).
   - `threading/progress_callback.py` (NOT `progress/progress.py`).
   - `reliability/failure_classifier.py` (NOT `classifier.py`).
   - `reliability/retry_policy.py` + `reliability/retry_executor.py` (split, NOT combined `retry.py`).
   - `reliability/timeout_policy.py` (NOT `timeout.py`).
   - `reliability/circuit_breaker.py` + `reliability/breaker_registry.py` (split, NOT combined `breaker.py`).
   - `reliability/nested_retry_guard.py` (NOT `nested_guard.py`).
   - `correlation/correlation_id.py` + `event_id.py` + `request_id.py` + `job_id.py` + `correlation_context.py` (5 files, NOT one `correlation.py`).
   - `contracts/result.py` + `contracts/lifecycle_hooks.py` + `contracts/errors.py` (was missing entirely).
   - `reliability/reliability_context.py` (was missing entirely).

2. Correct dispatcher placement: failure-isolated dispatch + slow-subscriber WARN live INSIDE `event_bus.py` (per Blueprint §9.1 pseudocode), NOT in a separate `dispatcher.py`. Steps 5 + 7 collapse into one file.

3. Static checks Section 9.1 cleaned up:
   - Removed dead `(TODO: utils/ doesn't exist في src/)` note.
   - Replaced with comprehensive list of 9 forbidden patterns per Blueprint §23.1.
   - Added explicit deferral note: ERROR-mode promotion of static checks lives in **Phase 9 (Lifecycle)** per Blueprint §25.2 Step 29 (Phase 1 ships primitives + ruff per-file-ignores justify intentional patterns).

4. Section 10 completion-report path corrected: `reports/execution/phase_01/99_completion.md` (NOT `phase_01_cross_cutting_primitives_completion.md` — the canonical sub-folder structure is set by `reports/execution/00_INDEX.md`).

5. Section 10 status checked off + footer marked `🟢 COMPLETED CLEAN`.

**Source**:
- `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §5.1` (lines 577-633) — canonical package tree.
- `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §22.1` (lines 3276-3278) — `threading/` placement of all 3 supporting Protocols.
- `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md §22.11` (line 2181) — authorized package layout.
- `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md §22.11` amendments 5 + 6 — `contracts/` package authorization.
- `reports/execution/phase_01/03_files_created.md` — actual built files.

**Cross-references updated**:
- `reports/roadmap/phases/00_INDEX.md` — Phase 1 row marked 🟢 COMPLETED + status column added.
- `reports/execution/00_INDEX.md` — Phase 1 row marked 🟢 COMPLETED CLEAN (already done at end of execution).

**Risk**: zero — the source code already follows the canonical Blueprint paths (verified by `tests/unit/shared_primitives/` 134 passing tests + smoke import returning 57 public symbols). The roadmap file was a downstream document with stale paths; aligning it does NOT change any built artefact.

**Why post-execution rather than pre-execution**: D-01 explicitly stated «Blueprint+Architecture evidence outweighs the single roadmap-file deviation» — Phase 1 followed Blueprint and recorded the deviation. Updating the roadmap before Phase 1 finished risked introducing a circular dependency (roadmap describes what code should look like; code follows Blueprint; updating roadmap mid-execution would obscure the Blueprint-vs-roadmap distinction). Post-execution alignment with explicit history of the correction is the cleanest record.

---

## Decisions NOT Made (Open Questions Deferred)

Per Blueprint §29:

| Open Question | Reason for deferral |
|---------------|---------------------|
| §29.1 Final target package name (`shared_primitives/` vs `shared/` vs `core/`) | First-impl uses `shared_primitives/`; rename later possible (mechanical) |
| §29.2 Strict vs best-effort subscriber ordering | First-impl: registration order (FIFO) |
| §29.3 Outbox pattern | First-impl: post-commit hook only; outbox if production shows event loss |
| §29.4 Reliability vs Logging metrics | First-impl: event subscriber pattern |
| §29.5 Exact retry defaults | Defaults from Blueprint §16.4; Configuration tunable |
| §29.6 Exact circuit breaker thresholds | Defaults from Blueprint §17.4; Configuration tunable |
| §29.7 Exact timeout values | Defaults from Blueprint §18.2; Configuration tunable |
| §29.10 Slow-subscriber threshold tuning | First-impl: 100ms default |
| §29.11 Lambda rejection vs warn policy | First-impl: REJECT in production code; allow in tests via test-only API |

---

> **التاريخ**: 2026-05-07.
> **القاعِدَة**: لا قَرار بدون evidence. لا evidence بدون file:line citation.
