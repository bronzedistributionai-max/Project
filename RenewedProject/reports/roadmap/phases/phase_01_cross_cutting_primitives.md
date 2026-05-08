# Phase 1 — Cross-Cutting Primitives

> Eventing + Reliability primitives. Source: `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §25.2` steps 1-18.

---

## 1. Goal

كِتابَة Cross-Cutting horizontal primitives التي تَستَهلِكها كل verticals. هذا الـ phase = **foundation** — لا vertical layer يَستَطيع البَدء قبل اكتِماله.

---

## 2. Source Citation

- **Primary**: `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §25.2` (lines 3538-3574) — 33 steps total، Phase 1 = steps 1-18.
- **Architecture**: `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md §3-§19` (Eventing + Reliability primitive contracts).
- **Manifest**: `00_FUTURE_OWNERSHIP_MANIFEST.md §4.2` (Reliability) + `§4.11` (Eventing) + `§3.2` (Horizontal foundations).
- **Architecture Rules**: `00_FUTURE_ARCHITECTURE_RULES.md §2.2` (Horizontal foundations لا تَستَورِد من verticals).

---

## 3. Coding-Time Dependencies

**Phase 0 only**.

> Cross-Cutting يُنَفَّذ قَبل أَيّ vertical (per `00_FUTURE_ARCHITECTURE_RULES.md §2.2`). لا imports من vertical layers.

---

## 4. Deliverables

> **2026-05-07 alignment** (post Phase 1 execution): file-paths in this table are corrected to match **canonical Cross-Cutting Implementation Blueprint §5.1** (lines 577-633) + **§22.1** (lines 3276-3278) + **Architecture §22.11** (line 2181). The previous draft of this table used `cancellation/` + `progress/` as separate sub-packages and shorter file names like `envelope.py` / `registry.py` / `bus.py`; those are REMOVED in favor of the canonical layout. See `reports/execution/phase_01/02_decisions_log.md D-01` for the reasoning.

### 4.1 Canonical sub-package layout (per Blueprint §5.1)

```
src/shared_primitives/
├── __init__.py                     # Public Protocol surface re-exports
├── events/                         # Eventing primitive
├── threading/                      # Supporting Protocols (per §22.11):
│                                   #   MainThreadDispatcher + CancelToken + ProgressCallback
├── reliability/                    # Reliability primitive
├── correlation/                    # Correlation adjuncts (per §22.11)
└── contracts/                      # Result + lifecycle hooks + typed errors (per §22.11)
```

> **Excluded** from `shared_primitives/`:
> - `file_safety/` — forbidden per Blueprint §5.2 + §21.3 (lives at `Code/utils/file_safety/` separately).
> - `compatibility/` — N/A in rewrite-from-scratch per II-07 (no legacy shims).

### 4.2 Per-step deliverables (canonical paths)

| Component | File(s) | Source Step |
|-----------|---------|-------------|
| Package skeleton | `src/shared_primitives/__init__.py` + 5 sub-package `__init__.py` | Step 1 |
| `DeliveryPolicy` enum + `EventEnvelope` frozen dataclass | `src/shared_primitives/events/delivery_policy.py` + `events/event_envelope.py` | Step 2 |
| `EventNames` constants + `EventDefinition` + `EventRegistry` | `events/event_names.py` + `events/event_registry.py` | Step 3 |
| `EventPublisher` + `EventSubscriber` Protocols + `Subscription` | `events/event_publisher.py` + `events/event_subscriber.py` + `events/subscription.py` | Step 4 |
| `InProcessEventBus` (injected, non-global) — embeds failure-isolated dispatch + slow-subscriber WARN | `events/event_bus.py` | Steps 5 + 7 |
| `SubscriberRegistry` + WeakRef + WeakMethod + lambda + EVT-02 rejection | `events/subscriber_registry.py` | Step 6 |
| **NOT** legacy_event_bus_adapter (II-07: rewrite-from-scratch) | N/A | Step 8 N/A |
| `MainThreadDispatcher` Protocol + `NoOpMainThreadDispatcher` | `src/shared_primitives/threading/main_thread_dispatcher.py` | Step 9 |
| **NOT** Qt concrete dispatcher (Phase 8 UI compose) | (Phase 8) | Step 10 → Phase 8 |
| `CancelToken` Protocol + `NoOpCancelToken` | `src/shared_primitives/threading/cancel_token.py` | Step 11 |
| `ProgressCallback` Protocol + `ProgressUpdate` dataclass | `src/shared_primitives/threading/progress_callback.py` | Step 12 |
| `FailureCategory` 16-value enum + `FailureClassifier` Protocol + `DefaultFailureClassifier` | `src/shared_primitives/reliability/failure_classifier.py` | Step 13 |
| `RetryPolicy` + 11 named policies + `RetryPolicyRegistry` + `RetryExecutor` + `RetryResult[T]` | `reliability/retry_policy.py` + `reliability/retry_executor.py` | Step 14 |
| `TimeoutPolicy` + 13 named timeouts + `TimeoutPolicyRegistry` | `reliability/timeout_policy.py` | Step 15 |
| `CircuitBreaker` + `CircuitBreakerSettings` + `CircuitBreakerSnapshot` + `BreakerRegistry` | `reliability/circuit_breaker.py` + `reliability/breaker_registry.py` | Step 16 |
| `NestedRetryGuard` (per-thread stack) | `reliability/nested_retry_guard.py` | Step 17 |
| 4 ID generators + `CorrelationContext` frozen dataclass | `correlation/correlation_id.py` + `event_id.py` + `request_id.py` + `job_id.py` + `correlation_context.py` | Step 18 |
| **`Result[T,E]` + lifecycle Protocols + cross-cutting typed errors** (per §22.11 amendment 5+6) | `contracts/result.py` + `contracts/lifecycle_hooks.py` + `contracts/errors.py` | Cross-cutting (consumed by Steps 1-18) |
| `ReliabilityContext` injection bundle | `reliability/reliability_context.py` | Cross-cutting (consumed by Phase 6+) |

> **CRITICAL**: Step 8 (legacy_event_bus_adapter) **N/A** في rewrite-from-scratch (per II-07).
> **CRITICAL**: Step 10 (Qt concrete) موَجود في Phase 8 (UI compose) — Phase 1 يَكتُب Protocol فقط (per `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md:3552`: «UI compose implements concrete `QtMainThreadDispatcher`»).

**Source**:
- File paths verbatim from `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §5.1` (lines 577-633 — top-level package tree).
- `threading/` placement per `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §22.1` (lines 3276-3278) + `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md §22.11` (line 2181 — authorized package layout).
- Step numbering from `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §25.2` table.
- `contracts/` package authorization per `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md §22.11` amendments 5 + 6.

---

## 5. Steps

تَفصيل verbatim من `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §25.2`:

| Step | Component | Citation |
|------|-----------|----------|
| 1 | Create `shared_primitives/` skeleton + `__init__.py` exports | line 3543 |
| 2 | Define `EventEnvelope` + payload type unions | line 3544 |
| 3 | Define `EventDefinition` + `EventRegistry` + first-impl event list (§7.4) | line 3545 |
| 4 | Define `EventPublisher` + `EventSubscriber` + `Subscription` Protocols | line 3546 |
| 5 | Implement `InProcessEventBus` (injected; non-global) | line 3547 |
| 6 | Implement `SubscriberRegistry` (WeakRef + F-004 / F-11 / EVT-02 + lambda rejection) | line 3548 |
| 7 | Implement subscriber failure isolation + slow-subscriber WARN | line 3549 |
| 8 | **N/A** (legacy_event_bus_adapter — rewrite-from-scratch per II-07) | line 3550 — skipped |
| 9 | Define `MainThreadDispatcher` Protocol | line 3551 |
| 10 | **DEFERRED to Phase 8** (UI compose implements `QtMainThreadDispatcher`) | line 3552 — Phase 8 |
| 11 | Define `CancelToken` Protocol | line 3553 |
| 12 | Define `ProgressCallback` Protocol + `ProgressUpdate` dataclass | line 3554 |
| 13 | Implement `FailureClassifier` + closed-list mapping | line 3555 |
| 14 | Implement `RetryPolicy` dataclass + `RetryExecutor` | line 3556 |
| 15 | Implement `TimeoutPolicy` + `TimeoutProvider` | line 3557 |
| 16 | Implement `CircuitBreaker` + `BreakerRegistry` | line 3558 |
| 17 | Implement `NestedRetryGuard` | line 3559 |
| 18 | Implement `CorrelationIds` + `EventIds` + `CorrelationContext` | line 3560 |

> **Each step = own commit + CI passing** (per `§25.3`).

---

## 6. Acceptance Criteria

### 6.1 Eventing Acceptance (per `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md §20.1`)

- [ ] Typed events: every event has registered EventDescriptor with frozen dataclass payload + `schema_version`.
- [ ] Versioned payloads: every payload class has `schema_version: int`.
- [ ] No raw string event publishing outside registry: static check greps for `event_bus.publish(...)` outside Eventing module.
- [ ] After-commit events: every descriptor with `after_commit_required=True` published only via `publish_after_commit(event, commit_hook)`.
- [ ] Subscriber exceptions isolated: tested.
- [ ] Lifetime safety: lambdas rejected at subscribe; local-functions WARN; weakref cleanup; identity-based cleanup.

### 6.2 Reliability Acceptance (per `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md §20.2`)

- [ ] No ad-hoc retry loops: static check — zero `for attempt in range(...)` patterns.
- [ ] Retry policies are registry-defined: every `executor.execute(...)` references named policy from registry.
- [ ] Validation/business errors not retried: `NO_RETRY` policy + `FailureClassifier` maps VALIDATION_ERROR / BUSINESS_RULE_REJECTED as non-retryable.
- [ ] Auth failures don't trip breaker: AuthenticationError → bypass_breaker=True by default.
- [ ] Circuit breaker state belongs to Reliability: `CircuitBreakerRegistry` owns instances; zero module-level breaker globals in consumers.
- [ ] CB-01 invariant preserved: tested.
- [ ] Dual-clock preserved (Batch 07 / Snake.md 6.18): tested.
- [ ] H-3 atomic snapshot: tested.
- [ ] Callbacks outside lock: tested.

### 6.3 Cross-Cutting Acceptance (per `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md §20.3`)

- [ ] Layer compliance: per-layer Eventing + Reliability usage matches §19 table.
- [ ] No primitive duplication: zero re-implementation of event bus / retry / breaker / timeout outside primitive modules.
- [ ] Documentation completeness.
- [ ] Manifest references: cross-layer invariants referenced explicitly.

### 6.4 Test Coverage

- [ ] core packages target ≥ 90% line + 100% branch on invariants (per `06_acceptance_gates.md §4.2`).
- [ ] Hypothesis tests للـ retry policies (backoff + jitter) + idempotency keys + failure classification (per `decisions/baseline/I21_hypothesis.md`).

---

## 7. Tripwires

| Tripwire | Mitigation in Phase 1 |
|----------|------------------------|
| **TW-02** (Reliability stale "open") | Phase 1 يُنشِئ Reliability primitive من الصِفر (Cross-Cutting §11). لا adapter wrapping legacy `utils/circuit_breaker.py`. |
| **TW-04** (Outbox deferred) | Phase 1 يُنشِئ post-commit hook contract + ERROR log on failure. **لا outbox table**. |
| **TW-08** (Manifest §7.1 open) | Phase 1 لا يَفتَح technology choices — فقط primitives من Cross-Cutting + baseline. |
| **TW-09** (anti-patterns) | Phase 1 يُنشِئ static checks في WARNING mode (per Cross-Cutting §23). |

---

## 8. Risks

| Risk | Mitigation in Phase 1 |
|------|------------------------|
| **R-12** (dependency upgrade) | baseline pins exact (per Phase 0). |

---

## 9. Static Checks / CI

### 9.1 New Static Checks (deferred to phase الـ relevant per Blueprint §25.2 Step 0)

per `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §23` (Static Checks Configuration):

- Forbid raw event-name string literals at publisher / subscriber call sites (closed allow-list = `event_names.py` only per Blueprint §7.4.1 + §3.3).
- Forbid `event_bus.publish('` raw-string calls (per Blueprint §23.1).
- Forbid `breaker = CircuitBreaker(` at module level — must register via `BreakerRegistry.register(...)` (per Blueprint §17.11).
- Forbid `for attempt in range(` retry patterns in consumers (only allowed inside `RetryExecutor._run`) (per Blueprint §16.7 + §27.4).
- Forbid `time.sleep(N)` between exception + retry call (per Blueprint §27.4).
- Forbid `from PyQt6` in `shared_primitives/` (per Blueprint §23.1).
- Forbid `from fastapi` / `uvicorn` in `shared_primitives/` (per Blueprint §23.1).
- Forbid raw SQL strings in `shared_primitives/` (per Blueprint §23.1).
- Forbid `globals()[...] =` mutation (per Architecture Rules §7.1 + Blueprint §23.1).

**Source**: `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md §10.13 + §17.13` (forbidden patterns acceptance) + `IMPLEMENTATION_BLUEPRINT §23.1` (30+ forbidden patterns) + `Phase 0 §0.4` baseline (already shipped in WARNING mode).

> **Note (post-execution 2026-05-07)**: Phase 1 enforces these by code review + ruff per-file-ignores justified in `pyproject.toml`. ERROR-mode promotion of the AST/grep checks is owned by **Phase 9 (Lifecycle)** per Blueprint §25.2 Step 29 — Phase 1 ships the primitives so the consumer phases can adopt them; Phase 9 turns the WARN gates ERROR.

### 9.2 Forbidden Imports

- ❌ `from PyQt6` في `shared_primitives/` — UI implements Qt adapter في Phase 8.
- ❌ `from fastapi` / `uvicorn` في `shared_primitives/` — Communication owns transport.
- ❌ SQL / Repository imports — Database owns persistence.
- ❌ BL function calls — Application Service composition only.
- ❌ Layer vertical imports — Cross-Cutting is a Horizontal foundation per Architecture Rules §2.2.

**Source**: `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §5.3` (per-package allowed/forbidden imports table).

---

## 10. Phase Completion Gate

- [x] §6.1-6.4 Acceptance Criteria كلها ✅.
- [x] Universal Quality Gates §1.1-1.9 (per `06_acceptance_gates.md`).
- [x] phase report مَكتوب في `reports/execution/phase_01/99_completion.md` (canonical path per `reports/execution/00_INDEX.md` Phase File Structure).
- [x] لم يُلمَس `Code/` legacy.
- [x] static check ERROR-mode promotion **deferred to Phase 9** (Lifecycle) per §9.1 note above — Phase 1 ships primitives + Phase 0 ships WARNING-mode baseline; Phase 9 turns the gates ERROR after consumer phases adopt the typed primitives.

---

> **التاريخ**: 2026-05-07 (spec written) → 2026-05-07 (execution complete; alignment with canonical Blueprint §5.1 applied).
> **الحالة**: 🟢 **COMPLETED CLEAN** (post Phase 0 completion + Q-02 user approval). See `reports/execution/phase_01/99_completion.md` for the 10-section completion report.
