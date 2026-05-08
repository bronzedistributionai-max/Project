# 01 — Cross-Cutting Primitives Evidence

## المصدر

`layers/00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md` — **§25 Migration Sequencing Blueprint** (lines 3525-3592).

## §25.2 Step Order (verbatim) — 33 steps (0-32)

| Step | Component / change | Depends on | Behavior change? | Source line |
|------|--------------------|------------|---------------------|----|
| 0 | Static check baseline in WARNING mode (existing forbidden patterns) | none | NO | 3542 |
| 1 | Create `shared_primitives/` package skeleton + `__init__.py` exports | Step 0 | NO | 3543 |
| 2 | Define `EventEnvelope` + payload type unions | Step 1 | NO | 3544 |
| 3 | Define `EventDefinition` + `EventRegistry` + first-impl event list (§7.4) | Step 2 | NO | 3545 |
| 4 | Define `EventPublisher` + `EventSubscriber` + `Subscription` Protocols | Step 3 | NO | 3546 |
| 5 | Implement `InProcessEventBus` (injected; non-global) | Step 4 | NO | 3547 |
| 6 | Implement `SubscriberRegistry` (WeakRef + F-004 / F-11 / EVT-02 + lambda rejection) | Step 5 | NO | 3548 |
| 7 | Implement subscriber failure isolation + slow-subscriber WARN | Step 6 | NO | 3549 |
| 8 | Implement compatibility adapter (`legacy_event_bus_adapter.py`) | Steps 5-7 | NO | 3550 |
| 9 | Define `MainThreadDispatcher` Protocol | Step 1 | NO | 3551 |
| 10 | UI compose implements concrete `QtMainThreadDispatcher` (per UI blueprint §10.5) | Step 9 + UI implementation | NO | 3552 |
| 11 | Define `CancelToken` Protocol | Step 1 | NO | 3553 |
| 12 | Define `ProgressCallback` Protocol + `ProgressUpdate` dataclass | Step 1 | NO | 3554 |
| 13 | Implement `FailureClassifier` + closed-list mapping | Step 1 | NO | 3555 |
| 14 | Implement `RetryPolicy` dataclass + `RetryExecutor` | Step 13 | NO | 3556 |
| 15 | Implement `TimeoutPolicy` + `TimeoutProvider` | Step 14 | NO | 3557 |
| 16 | Implement `CircuitBreaker` + `BreakerRegistry` | Step 13 | NO | 3558 |
| 17 | Implement `NestedRetryGuard` | Step 14 | NO | 3559 |
| 18 | Implement `CorrelationIds` + `EventIds` + `CorrelationContext` | Step 1 | NO | 3560 |
| 19 | Add Logging observer hooks | Step 7 + Logging implementation | NO | 3561 |
| 20 | Add Lifecycle bootstrap hooks | Steps 5 + 16 + Lifecycle implementation | NO | 3562 |
| 21 | Add Services integration hooks | Steps 7 + 14 + 16 + Services implementation | NO | 3563 |
| 22 | Add Communication SSE mapping contract hooks | Steps 3 + 7 + Communication implementation | NO | 3564 |
| 23 | Add UI event subscription adapter hooks | Steps 7 + 10 + UI implementation | NO | 3565 |
| 24-28 | Migrate consumers (raw event_bus → typed publisher; retries → RetryExecutor; breakers → BreakerRegistry) | (legacy migration) | YES | 3566-3570 |
| 29 | Turn static checks WARNING → ERROR | Steps 24-28 | NO | 3571 |
| 30-32 | Remove compatibility shims + final cleanup | All migration steps | YES | 3572-3574 |

## استخلاص للـ Roadmap

- **Step 0 = Phase 0** (workspace static check baseline).
- **Steps 1-18 = Phase 1** (Cross-Cutting Primitives core).
- **Step 8 N/A** (legacy adapter — rewrite-from-scratch per II-07).
- **Step 10 → Phase 8** (UI compose implements `QtMainThreadDispatcher`).
- **Steps 19-23 = integration hooks** — مُؤَجَّلَة (per II-06):
  - Step 19 → Phase 3 (Logging).
  - Step 20 → Phase 9 (Lifecycle).
  - Step 21 → Phase 6 (Services).
  - Step 22 → Phase 7 (Communication).
  - Step 23 → Phase 8 (UI).
- **Steps 24-32 N/A** (rewrite-from-scratch per II-07).

## القَرارات المَدعومَة بهذا الـ Evidence

1. **Phase 0 step 0.4 = Cross-Cutting §25.2 step 0** (static check baseline).
2. **Phase 1 = Cross-Cutting steps 1-18** (skipping step 8، deferring step 10 to Phase 8).
3. **Cross-Cutting integration hooks distributed across phases 3, 6, 7, 8, 9** (per II-06).
4. **لا compatibility shims في `src/`** (per `policies/01_legacy_code_policy.md` Rule-2 + II-07).

## تاريخ القراءَة

2026-05-07 — Read line 3525-3592 (verbatim).
