# 09 — Lifecycle Evidence

## المصادر

1. `layers/07_lifecycle/future/01_lifecycle_implementation_blueprint.md` — **§29 Migration Sequencing Blueprint** (lines 4021-4076) — implementation steps.
2. `layers/07_lifecycle/future/00_lifecycle_future_architecture.md` — **§9 Phase Ordering** — runtime boot phases (10 phases).

## CRITICAL DISTINCTION

> **Runtime boot phases (Architecture §9) ≠ Implementation roadmap phases**.
>
> `00_*.md §9` describes **runtime ordering**: "كَيف يَبوت التطبيق في production".
>
> Implementation roadmap = "بأَيّ ترتيب نَكتُب الكود".
>
> الاثنين مُختَلِفان لكنهما مُتَرابِطان.

## §9 Runtime Boot Phases — 10 Phases (verbatim summary from Architecture)

| Runtime Phase | Component | Role applicability |
|---------------|-----------|---------------------|
| 0 | Process entry / runtime guard (LocksComponent + module-stage excepthook) | all |
| 1 | Minimal logging (`MinimalLoggingComponent`) | all |
| 2 | Configuration / RoleProfile / Secrets (`ConfigurationComponent` + `FirstRunComponent`) | all |
| 3 | Full Logging / Diagnostics (`FullLoggingComponent` + `SentryAdapter` + main-stage excepthook) | all |
| 4 | Cross-cutting primitives (`EventingComponent` + `ReliabilityComponent`) | all |
| 5 | Role-specific infrastructure (Server/Standalone: Recovery + Database; Client: ApiClient) | per role |
| 6 | Services / Application composition | server/standalone (client SKIPS) |
| 7 | Communication / UI startup | per role |
| 8 | Jobs / scheduler / background loops | server/standalone (client SKIPS) |
| 9 | Readiness TRUE | all |

## §9.5 Phase 4 Runtime (Cross-Cutting bootstrap) — verbatim

> «Component: `EventingComponent` + `ReliabilityComponent`.
> Output: `EventingPrimitive.start()` + `ReliabilityPrimitive.start()`; main-thread marshaller wired (Qt event loop in client/standalone; thread/asyncio in server).
> Failure behavior: fatal (foundational); rollback Phases 1-3.»

## §29.2 Implementation Steps — 37 Steps (verbatim summary)

| Step | Component | Source line |
|------|-----------|-------------|
| 0 | Build static check baseline | 4038 |
| 1 | Create `lifecycle/` package skeleton + Protocol stubs | 4039 |
| 2 | Define `Role` enum + `ProcessMode` DTOs | 4040 |
| 3 | Define `LifecycleComponent` Protocol + `StartResult` / `StopResult` | 4041 |
| 4 | Define `LifecycleHandle` dataclass | 4042 |
| 5 | Define `ComponentRegistry` + `dependency_graph` validation | 4043 |
| 6 | Implement minimal phase runner | 4044 |
| 7 | Implement `LocksComponent` (single-instance + show-signal IPC) | 4045 |
| 8 | Implement `MinimalLoggingComponent` (Phase 1 adapter) | 4046 |
| 9 | Implement `ConfigurationComponent` (Phase 2 adapter) | 4047 |
| 10 | Implement `FullLoggingComponent` (Phase 3 adapter) | 4048 |
| 11 | Implement `EventingComponent` + `ReliabilityComponent` (Phase 4) | 4049 |
| 12 | Implement `DatabaseComponent` (Phase 5) | 4050 |
| 13 | Implement `RecoveryBeforeInitComponent` | 4051 |
| 14 | Implement `ServicesComponent` (Phase 6) | 4052 |
| 15 | Implement `CommunicationServerComponent` + `CommunicationClientConfigComponent` + `EventStreamClientComponent` (Phase 7) | 4053 |
| 16 | Implement `UiServiceGatewayComponent` + `UiComponent` (Phase 7) | 4054 |
| 17 | Implement `SchedulerComponent` (Phase 8) | 4055 |
| 18 | Implement `ReadinessGate` + `ReadinessGateView` (Phase 9 + protected endpoints) | 4056 |
| 19 | Implement `ShutdownCoordinator` + `DrainPolicy` + `ExitCodes` | 4057 |
| 20 | Implement `SignalHandler` + F-018 bridge | 4058 |
| 21 | Implement `FirstRunCoordinator` + `RoleChangePolicy` | 4059 |
| 22 | Implement `RecoveryBeforeInitComponent` for standalone | 4060 |
| 23 | Implement `compose_server()` | 4061 |
| 24 | Implement `compose_client()` | 4062 |
| 25 | Implement `compose_standalone()` | 4063 |
| 26 | Add role-mode smoke tests (server / client / standalone) | 4064 |
| 27 | Add readiness-gate tests (per §28.2) | 4065 |
| 28 | Add shutdown-order tests | 4066 |
| 29-36 | Compatibility shim removal + legacy `main.py` extraction + retirement gates + delete `compatibility/` | 4067-4074 |

## §29.5 Crosswalk (F-031 reconciliation)

per `01_*.md §29.5` — Crosswalk table: current `main.py` 21-step boot → future Phase mapping.

## استخلاص للـ Roadmap

- **Implementation Phase 9 = Lifecycle composition** = **§29.2 Steps 0-28**.
- **Steps 29-36 N/A** (rewrite-from-scratch per II-11 — لا legacy `main.py` في `src/`).
- **Phase 9 (Implementation) يَأتي بَعد Phases 1-8** — composition root يَحتاج كل components.
- **Runtime boot phases 0-9** = implemented WITHIN Implementation Phase 9 composition root.
- **Runtime Phase 4 (Cross-Cutting bootstrap)** ≠ Implementation Phase 1 (Cross-Cutting code):
  - Implementation Phase 1: نَكتُب `EventingPrimitive` + `ReliabilityPrimitive` كـ classes.
  - Runtime Boot Phase 4: نَستَدعي `EventingPrimitive.start()` (الـ instance المُنشَأ في composition).

## القَرارات المَدعومَة بهذا الـ Evidence

1. **Implementation Phase 9 = Lifecycle composition root** (Steps 0-28).
2. **Runtime boot phases canonical = §9.1-§9.10** (10 phases) — موَثَّقَة في tests + ShutdownCoordinator.
3. **Server SKIPS PyQt** (per §9.7 — server zero PyQt imports).
4. **Client SKIPS Database** (per §9.5 — Client = CommunicationClientConfigComponent only).
5. **Standalone = Server + Client combined** (per §9.5 + §9.7 + §9.8).
6. **Steps 29-36 N/A** (per II-11 — rewrite-from-scratch).

## تاريخ القراءَة

2026-05-07 — Read `01_*.md §29.2` lines 4034-4076 + `00_*.md §9` (runtime).
