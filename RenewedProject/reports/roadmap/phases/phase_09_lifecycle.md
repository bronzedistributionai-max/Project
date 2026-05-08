# Phase 9 — Lifecycle Composition

> Source: `07_lifecycle/future/01_lifecycle_implementation_blueprint.md §29.2` — steps 0-28 (steps 29-36 N/A in rewrite).

> **CRITICAL DISTINCTION**: هذا = **Implementation Phase 9** (نَكتُب composition root). ≠ Runtime Boot Phase 9 (per `07_lifecycle/future/00_*.md §9` = Readiness TRUE). الـ composition root الذي نَكتُبه هنا يُنَفِّذ كل الـ 10 runtime boot phases (0-9) عند startup.

---

## 1. Goal

كِتابَة Lifecycle composition root + bootstrap_runner + LifecycleComponent Protocol + per-role compose functions (server/client/standalone) + ShutdownCoordinator + ReadinessGate + SignalHandler.

---

## 2. Source Citation

- **Primary**: `07_lifecycle/future/01_lifecycle_implementation_blueprint.md §29.2` (lines 4034-4076) — 37 steps total، Phase 9 = steps 0-28.
- **Architecture**: `07_lifecycle/future/00_lifecycle_future_architecture.md` — full architecture + `§9` (10 Runtime boot phases).
- **Manifest**: §4.8 (startup_manager 3-way), §4.16 (tray lifecycle).
- **Manifest closure**: `decisions/manifest_closures/04_msvcrt_closure.md`.
- **Crosswalk reconciliation**: `07_lifecycle/future/01_*.md §29.5` (current main.py 21-step boot → future Phase mapping per F-031).

---

## 3. Coding-Time Dependencies

**Phase 1-8** (composition root needs all components).

- Phase 1: Cross-Cutting Eventing + Reliability primitives.
- Phase 2: Configuration + IdentityContext + RoleProfile + SecretProvider.
- Phase 3: LoggingBootstrap + LoggerFactory.
- Phase 4: DatabaseEngine + Repositories.
- Phase 5: BL functions.
- Phase 6: Application Services + JobRegistry + SchedulerPort.
- Phase 7: Communication app factory + ApiClient.
- Phase 8: UI windows + Gateway adapters.

---

## 4. Deliverables

| Component | File | Source Step |
|-----------|------|-------------|
| Static check baseline (lifecycle-specific) | (CI rules updates) | Step 0 |
| Package skeleton + Protocol stubs | `src/lifecycle/__init__.py` + sub-packages | Step 1 |
| `Role` enum + `ProcessMode` DTOs | `src/lifecycle/models/role.py` + `process_mode.py` | Step 2 |
| `LifecycleComponent` Protocol + `StartResult` / `StopResult` | `src/lifecycle/contracts/component.py` | Step 3 |
| `LifecycleHandle` dataclass | `src/lifecycle/handle/lifecycle_handle.py` | Step 4 |
| `ComponentRegistry` + `dependency_graph` validation | `src/lifecycle/registry/component_registry.py` | Step 5 |
| Minimal phase runner (`LifecycleHandle.start` invokes phases in order) | `src/lifecycle/runner/phase_runner.py` | Step 6 |
| `LocksComponent` (single-instance + show-signal IPC) | `src/lifecycle/locks/single_instance_lock.py` + `windows_msvcrt_lock.py` + `show_signal_ipc.py` | Step 7 |
| `MinimalLoggingComponent` (Phase 1 boot adapter) | `src/lifecycle/components/minimal_logging.py` | Step 8 |
| `ConfigurationComponent` (Phase 2 boot adapter) | `src/lifecycle/components/configuration.py` | Step 9 |
| `FullLoggingComponent` (Phase 3 boot adapter) | `src/lifecycle/components/full_logging.py` | Step 10 |
| `EventingComponent` + `ReliabilityComponent` (Phase 4 boot adapters) | `src/lifecycle/components/eventing.py` + `reliability.py` | Step 11 |
| `DatabaseComponent` (Phase 5 boot adapter) | `src/lifecycle/components/database.py` | Step 12 |
| `RecoveryBeforeInitComponent` | `src/lifecycle/components/recovery.py` | Step 13 |
| `ServicesComponent` (Phase 6 boot adapter) | `src/lifecycle/components/services.py` | Step 14 |
| `CommunicationServerComponent` + `CommunicationClientConfigComponent` + `EventStreamClientComponent` (Phase 7 boot adapters) | `src/lifecycle/components/communication_*.py` | Step 15 |
| `UiServiceGatewayComponent` + `UiComponent` (Phase 7 boot adapters — UI side) | `src/lifecycle/components/ui_*.py` | Step 16 |
| `SchedulerComponent` (Phase 8 boot adapter) | `src/lifecycle/components/scheduler.py` | Step 17 |
| `ReadinessGate` + `ReadinessGateView` (Phase 9 + protected endpoints) | `src/lifecycle/readiness/readiness_gate.py` | Step 18 |
| `ShutdownCoordinator` + `DrainPolicy` + `ExitCodes` | `src/lifecycle/shutdown/*.py` | Step 19 |
| `SignalHandler` + F-018 bridge | `src/lifecycle/signals/signal_handler.py` | Step 20 |
| `FirstRunCoordinator` + `RoleChangePolicy` | `src/lifecycle/firstrun/*.py` | Step 21 |
| `RecoveryBeforeInitComponent` for standalone (UI prompt) | (extension of Step 13) | Step 22 |
| `compose_server()` | `src/lifecycle/compose/server.py` | Step 23 |
| `compose_client()` | `src/lifecycle/compose/client.py` | Step 24 |
| `compose_standalone()` | `src/lifecycle/compose/standalone.py` | Step 25 |
| Role-mode smoke tests (server / client / standalone) | `tests/lifecycle/test_smoke_*.py` | Step 26 |
| Readiness-gate tests | `tests/lifecycle/test_readiness.py` | Step 27 |
| Shutdown-order tests | `tests/lifecycle/test_shutdown.py` | Step 28 |

> **Steps 29-36 N/A** (rewrite-from-scratch — لا legacy `main.py` في `src/`):
> - Step 29 (compatibility shim removal-gate-check CI rules) — لا shims.
> - Step 30 (Begin extracting legacy `main.py` behind `compatibility/main_compat.py`) — لا legacy main.py في `src/`.
> - Step 31 (Retire daemon-thread uvicorn) — لا legacy.
> - Step 32 (Retire `_RemoteModule` + sys.modules monkey-patch) — لا legacy.
> - Step 33 (Retire tray-coupled scheduler) — لا legacy.
> - Step 34 (Retire client QTimer daily reset) — لا legacy.
> - Step 35 (Retire MAIN-11 + `TRADEM_LATE_WIZARD_RESTART_ENV`) — لا legacy.
> - Step 36 (Final cleanup — delete `lifecycle/compatibility/`) — لا compatibility folder في `src/`.

---

## 5. Steps

per `07_lifecycle/future/01_*.md §29.2`:

| Step | Component | Citation |
|------|-----------|----------|
| 0 | Build static check baseline | line 4038 |
| 1 | Create `lifecycle/` package skeleton | line 4039 |
| 2 | Define `Role` enum + `ProcessMode` DTOs | line 4040 |
| 3 | Define `LifecycleComponent` Protocol + StartResult / StopResult | line 4041 |
| 4 | Define `LifecycleHandle` dataclass | line 4042 |
| 5 | Define `ComponentRegistry` + dependency_graph validation | line 4043 |
| 6 | Implement minimal phase runner | line 4044 |
| 7 | Implement `LocksComponent` (single-instance + show-signal IPC) | line 4045 |
| 8 | Implement `MinimalLoggingComponent` (Phase 1 adapter) | line 4046 |
| 9 | Implement `ConfigurationComponent` (Phase 2 adapter) | line 4047 |
| 10 | Implement `FullLoggingComponent` (Phase 3 adapter) | line 4048 |
| 11 | Implement `EventingComponent` + `ReliabilityComponent` (Phase 4) | line 4049 |
| 12 | Implement `DatabaseComponent` (Phase 5) | line 4050 |
| 13 | Implement `RecoveryBeforeInitComponent` | line 4051 |
| 14 | Implement `ServicesComponent` (Phase 6) | line 4052 |
| 15 | Implement `CommunicationServerComponent` + `CommunicationClientConfigComponent` + `EventStreamClientComponent` (Phase 7) | line 4053 |
| 16 | Implement `UiServiceGatewayComponent` + `UiComponent` (Phase 7) | line 4054 |
| 17 | Implement `SchedulerComponent` (Phase 8) | line 4055 |
| 18 | Implement `ReadinessGate` + `ReadinessGateView` (Phase 9 + protected endpoints) | line 4056 |
| 19 | Implement `ShutdownCoordinator` + `DrainPolicy` + `ExitCodes` | line 4057 |
| 20 | Implement `SignalHandler` + F-018 bridge | line 4058 |
| 21 | Implement `FirstRunCoordinator` + `RoleChangePolicy` | line 4059 |
| 22 | Implement `RecoveryBeforeInitComponent` for standalone (UI prompt) | line 4060 |
| 23 | Implement `compose_server()` | line 4061 |
| 24 | Implement `compose_client()` | line 4062 |
| 25 | Implement `compose_standalone()` | line 4063 |
| 26 | Add role-mode smoke tests | line 4064 |
| 27 | Add readiness-gate tests | line 4065 |
| 28 | Add shutdown-order tests | line 4066 |

> **Steps 29-36 N/A** in rewrite-from-scratch.

---

## 6. Acceptance Criteria

per `07_lifecycle/future/00_*.md §9` per-runtime-phase acceptance + `01_*.md §29.4`:

### 6.1 Runtime Boot Phases (10 phases — implemented within Implementation Phase 9)

per `07_lifecycle/future/00_*.md §9.1-§9.10`:

- [ ] **Runtime Phase 0**: Process entry / runtime guard (LocksComponent + module-stage excepthook) — all roles.
- [ ] **Runtime Phase 1**: Minimal logging (`MinimalLoggingComponent`) — all roles.
- [ ] **Runtime Phase 2**: Configuration / RoleProfile / Secrets — all roles.
- [ ] **Runtime Phase 3**: Full Logging / Diagnostics + Sentry + main-stage excepthook — all roles.
- [ ] **Runtime Phase 4**: Cross-cutting primitives (`EventingComponent` + `ReliabilityComponent`) — all roles.
- [ ] **Runtime Phase 5**: Role-specific infrastructure (server/standalone: Recovery + Database; client: ApiClient).
- [ ] **Runtime Phase 6**: Services / Application composition — server/standalone (client SKIPS).
- [ ] **Runtime Phase 7**: Communication / UI startup — per role.
- [ ] **Runtime Phase 8**: Jobs / scheduler / background loops — server/standalone (client SKIPS).
- [ ] **Runtime Phase 9**: Readiness TRUE — all roles.

### 6.2 Per-Role Compose

- [ ] `compose_server()` implements full server topology (Steps 7-12, 14, 15, 17, 18, 19, 20).
- [ ] `compose_client()` implements client topology (Steps 7-11, 15 client-side, 16, 18, 19, 20). **Client SKIPS Database** (per Lifecycle §9.5).
- [ ] `compose_standalone()` implements full topology (Steps 7-14, 16, 17, 18, 19, 20). **Server SKIPS PyQt** (per Lifecycle §9.7).

### 6.3 Cross-Layer Invariants (Manifest §5)

- [ ] **single-instance lifecycle**: msvcrt.locking + show-signal IPC + stale-lock takeover (per Manifest §5).
- [ ] **graceful shutdown**: should_exit + drain + write_lock probe + force_exit (R5-6).
- [ ] **Logging fail-loud**: `LoggingSetupError → MessageBoxW → sys.exit(1)` (per Manifest §5).
- [ ] **startup_manager 3-way split**: Lifecycle owns OS Registry write/read; Configuration owns preference; UI owns toggle (per Manifest §4.8).

### 6.4 Crosswalk (per `§29.5`)

- [ ] Crosswalk table linking current `main.py` 21-step boot → future Phase mapping (F-031 reconciliation per `§29.5`).

### 6.5 Test Coverage

- [ ] Smoke tests per role (server / client / standalone) (Step 26).
- [ ] Readiness-gate tests (Step 27).
- [ ] Shutdown-order tests (Step 28).

---

## 7. Tripwires

| Tripwire | Mitigation in Phase 9 |
|----------|------------------------|
| **TW-09** (anti-patterns) | Static checks: forbid Windows Service implementation (`pywin32` / `win32serviceutil`) per `§29.2`. forbid daemon-thread uvicorn fallback. forbid late-wizard restart pattern (MAIN-11 retired). |

---

## 8. Risks

| Risk | Mitigation in Phase 9 |
|------|------------------------|
| **R-10** (Test coverage) | Steps 26-28 = comprehensive composition + readiness + shutdown tests. |

---

## 9. Static Checks / CI

### 9.1 New Static Checks

per `07_lifecycle/future/01_*.md §29.2 step 0`:

- Forbid Windows Service patterns (`pywin32` / `win32serviceutil` outside Lifecycle locks).
- Forbid daemon-thread uvicorn (server runs as separate process).
- Forbid `_RemoteModule` + sys.modules monkey-patch.
- Forbid module-level `_app` / `_logger_initialized` / `_enabled` / `_init_error` globals.
- Forbid late-wizard restart workaround (MAIN-11).
- Forbid tray-coupled scheduler (scheduler emits events, UI tray subscribes).

### 9.2 Manifest Closure Compliance

- msvcrt single-instance lock يَلتَزِم بـ `decisions/manifest_closures/04_msvcrt_closure.md`.

---

## 10. Phase Completion Gate

- [ ] §6 Acceptance Criteria كلها ✅.
- [ ] Universal Quality Gates §1.1-1.9.
- [ ] phase report مَكتوب في `reports/execution/phase_09_lifecycle_completion.md`.
- [ ] Cross-Cutting §25.2 Step 20 (Lifecycle bootstrap hooks) accounted for.
- [ ] Logging §30.2 Step 20 (Wire Lifecycle to invoke `LoggingBootstrap.start()` first) accounted for.
- [ ] Crosswalk table (§29.5 F-031) documented.

---

> **التاريخ**: 2026-05-07.
> **الحالة**: Phase 9 spec مَكتوبَة. تَنفيذ بَعد Phase 8 completion.
