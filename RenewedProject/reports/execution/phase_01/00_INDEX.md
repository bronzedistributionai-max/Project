# Phase 1 — Cross-Cutting Primitives — Index

> **Status**: 🟡 IN PROGRESS (started 2026-05-07).
> **Source**: `roadmap/phases/phase_01_cross_cutting_primitives.md` + Cross-Cutting Architecture/Blueprint full read.
> **Goal**: Implement Cross-Cutting Primitives (Eventing + Reliability + supporting Protocol contracts) per Cross-Cutting Implementation Blueprint §25.2 Steps 1-18.

---

## القاعِدَة الذَهَبية

> **كل شيء بدون دليل فهو باطل**.
> **كل قَرار = file:line citation أَو implicit inference مُعلَن**.
> **لا تَخمين. لا اعتِماد على الذاكرة.**

---

## Files in this Phase Folder

| File | Purpose |
|------|---------|
| `00_INDEX.md` | فهرس phase (هذا الملف). |
| `01_evidence_log.md` | ما قُرِئ من Cross-Cutting Architecture + Blueprint + Manifest + Architecture Rules قبل التَنفيذ. |
| `02_decisions_log.md` | كل قَرار اتَّخَذتُه مع citation + reasoning. |
| `03_files_created.md` | log لكل ملف أُنشِئَ مع reasoning + citations. |
| `99_completion.md` | تقرير الإنجاز النهائي (10-section template). |

---

## Steps Map (per Cross-Cutting Blueprint §25.2)

| Blueprint Step | Phase 1 task | الحالة | Citation |
|----------------|---------------|---------|----------|
| 1 | shared_primitives/ skeleton + __init__.py exports | ⏳ | line 3543 |
| 2 | EventEnvelope + payload type unions | ⏳ | line 3544 |
| 3 | EventDefinition + EventRegistry + first-impl event list | ⏳ | line 3545 |
| 4 | EventPublisher + EventSubscriber + Subscription Protocols | ⏳ | line 3546 |
| 5 | InProcessEventBus | ⏳ | line 3547 |
| 6 | SubscriberRegistry (WeakRef + F-004/F-11/EVT-02 + lambda rejection) | ⏳ | line 3548 |
| 7 | Subscriber failure isolation + slow-subscriber WARN | ⏳ | line 3549 |
| ~~8~~ | ~~legacy_event_bus_adapter.py~~ | ❌ N/A (II-07: rewrite-from-scratch — no legacy compatibility) | — |
| 9 | MainThreadDispatcher Protocol | ⏳ | line 3551 |
| ~~10~~ | ~~UI Qt concrete dispatcher~~ | ⏭️ Phase 8 (UI) | — |
| 11 | CancelToken Protocol | ⏳ | line 3553 |
| 12 | ProgressCallback Protocol + ProgressUpdate | ⏳ | line 3554 |
| 13 | FailureClassifier + closed-list mapping | ⏳ | line 3555 |
| 14 | RetryPolicy + RetryExecutor | ⏳ | line 3556 |
| 15 | TimeoutPolicy + TimeoutProvider | ⏳ | line 3557 |
| 16 | CircuitBreaker + BreakerRegistry | ⏳ | line 3558 |
| 17 | NestedRetryGuard | ⏳ | line 3559 |
| 18 | CorrelationIds + EventIds + CorrelationContext | ⏳ | line 3560 |
| ~~19-23~~ | ~~Logging/Lifecycle/Services/Communication/UI integration hooks~~ | ⏭️ Later phases | — |
| ~~24-32~~ | ~~Migration steps (consumer migration + shim removal)~~ | ❌ N/A (rewrite — no migration) | — |

---

## Excluded from Phase 1 (per Architecture amendments)

- **`shared_primitives/file_safety/`** — explicitly forbidden per Blueprint §21.3. File Safety (path/name validation only) lives at `Code/utils/file_safety/` per Blueprint §21.9 (or equivalent under our `src/file_safety/` per our adapted layout). Phase 1 deliberately does NOT touch File Safety.
- **`shared_primitives/compatibility/`** — N/A per II-07 (rewrite from scratch; no legacy code, no shims).
- **AtomicFileOps** — EXCLUDED per Blueprint §21.5 (atomic write owned by each owning service + Reliability primitive — NOT centralized).

---

> **التاريخ**: 2026-05-07.
> **Phase**: 1 / 10.
> **التَنفيذ**: Executor (post Q-02 user approval + Phase 0 completion clean).
