# 00 — Lifecycle Future Architecture

> **هذا الملف ليس implementation. ليس Database design. ليس Communication design. ليس UI design. ليس Services design. ليس Logging design. ليس Configuration design. ليس refactor plan تَفصيلي.**
>
> هَدَفه الوَحيد: **حسم Lifecycle ownership + composition root + process role orchestration + boot order + shutdown order + readiness gating + startup failure handling + role-specific component wiring + compatibility-shim removal gates + acceptance criteria** قَبل أَيّ implementation step.

---

## 1. Purpose

### 1.1 What this file is

This file defines the **future architecture** for the Lifecycle layer (`07_lifecycle`). Lifecycle is the **composition root** + **runtime role orchestrator** for the Trademark Monitor application. It wires the approved layer contracts (Database, Configuration & Identity, Business Logic, Services & Jobs, Communication, UI, Logging & Diagnostics, Cross-Cutting Primitives) into running processes, controls boot / shutdown order, gates readiness, handles startup failure, and prevents the legacy 3,014-line `main.py` god-composition pattern from returning.

### 1.2 What `current/` revealed

Per `current/16_lifecycle_current_preservation_summary.md` + the 15 detail reports, the current Lifecycle surface:

- **`main.py` (3,014 lines)** — single monolithic file orchestrating a manual 21-step boot sequence + 13-step shutdown sequence + signal handling + single-instance lock + role resolution + first-run wizard + daily reset + UI dialog imports + Sentry init + DIAG-HTTPS tracer + SHOW-SPY tracer + `_BackupWorker` QThread + recovery flow + `_RootWindow` custom QMainWindow inline + `_app` ~25 module-level globals.
- **`server/launcher.py` (869 lines)** — shared Lifecycle ↔ Communication ownership; in-process uvicorn daemon thread launch (target architecture forbids); F-06 PID lock; F-002 startup validation (5 s); R5-6 graceful drain + SRV-08 cleanup ordering + LCH-02 thread join check + LCH-03 release WARNING + F-26 plaintext refusal + SRV-TLS-RACE actual_bind_host + R6-13 init_error → 503 on /health + F-046 unsubscribe before pid release.
- **`modules/tray.py` (524 lines)** — UI primary, Lifecycle secondary; HI-6 TypedDict callbacks + TRY-01 7-step pre-hide cleanup + F-07 R3 balloon throttle + Patch 1 #19 optional welcome_wizard.
- **`utils/startup_manager.py` (212 lines)** — Configuration & Identity primary (per Manifest §4.4); OS startup integration (Registry).
- **Three runtime modes** — standalone, server, client — currently selected by single `main.py` via `_resolve_role()` two-phase detection (module-load `_install_rpc_proxies_if_client` at lines 83-258 + main-level `_resolve_role()` at lines 339-546).
- **`_RemoteModule` + `sys.modules` monkey-patch (M-14)** — installed at module-load before UI imports; defensive `isinstance(cases_db, _RemoteModule)` post-check; MAIN-11 late-wizard restart workaround with `TRADEM_LATE_WIZARD_RESTART_ENV` loop guard.
- **Single-instance lock** — Windows-only `msvcrt.locking(LK_NBLCK)` on `BASE_DIR/TrademarkMonitor.lock` with `%TEMP%` fallback (MAIN-01); show-signal IPC via `BASE_DIR/show.signal`; MAIN-04 stale-lock takeover via `_is_process_alive(existing_pid)`.
- **Signal handling** — SIGINT + SIGTERM (Batch 04) + SIGBREAK (Windows-only); F-018 500 ms QTimer bridge for Qt-blocking-Python-signal issue; `_request_shutdown` sets flag, `check_queue` (1000 ms) consumes on main thread.
- **Daily reset** — F-12 main-thread invariant; backoff `[60, 120, 240, 600]`; MAIN-08 give-up sentinel after 15 failures; F-022 reset on calendar day; PERF-01 bounded drain 50/200; subscribed `MIDNIGHT_RESET_REQUESTED`; published `DAILY_RESET_OK` / `DAILY_RESET_FAILED`.
- **22 boundary violations** documented (V-01..V-22) with severity ratings.
- **50+ load-bearing invariants** — MAIN-NN, F-NN, R-NN, LCH-NN, SRV-NN, TRY-NN, HI-NN, G-NN, H-NN, CR-NN, CF-NN, PERF-NN, Batch NN, Patch N #M, M-NN, P2 F-NN.
- **10 KNOWN LIMITATIONs** (LCH-LIM-01..10) + 10 tripwires (TW-01..10) + 14 documentation/testing gaps.

This file translates those facts into an architectural shape that **separates ownership** without losing any of the load-bearing behaviors.

### 1.3 What this file decides

1. **Composition root** — Lifecycle is the wiring layer; it does NOT own layer internals (§4 + §5).
2. **Runtime topology** — server / client / standalone are runtime modes, NOT one layer's ownership (§2).
3. **Three role-specific composition functions** — `compose_server()`, `compose_client()`, `compose_standalone()` — explicit, NOT a magic DI container (§28).
4. **Boot phases** — 10 phases from process entry to readiness=true (§8).
5. **Server is headless by default** — no PyQt / tray / MainWindow / QMessageBox dependency for server correctness (§9).
6. **Client never starts Database** — no DB credentials, no scheduler jobs, no mutating local services (§10).
7. **Standalone keeps boundaries** — same service contracts as server in one process (§11).
8. **Logging bootstraps in two stages** — minimal fallback logging before Configuration loads + full structured logging after Configuration loads (§13).
9. **No daemon-thread uvicorn** as target — server runs as independent process / Windows service / console (§9.4 + §25).
10. **No `_RemoteModule` / `sys.modules` mutation** as target — UiServiceGateway with explicit ClientGateway / StandaloneGateway implementations (§24).
11. **No tray-coupled scheduler** — scheduler emits typed events; tray subscribes via approved Eventing adapter (§20.5).
12. **Reverse-order shutdown** — stop accepting work, stop jobs, drain workers boundedly, close DB, flush logs (§22).
13. **Readiness false until fully ready** — health does not lie (§21).
14. **Compatibility shims have removal gates** — `_RemoteModule`, legacy `/rpc`, `/changes` fallback, daemon-thread uvicorn, tray-coupled scheduler, QTimer daily reset on client (§24).
15. **Single-instance enforcement** — Lifecycle owns; Manifest §5 row "single-instance lifecycle" preserved with msvcrt.locking + MAIN-04 + cross-platform path under §31 open question (§26).
16. **OS startup integration** — Manifest §4.4 split: Lifecycle owns Registry write/read; Configuration stores preference; UI provides toggle (§4.x + §25).
17. **First-run wizard timing** — Lifecycle decides when wizard runs; UI presents; Configuration persists; Communication handles pairing (§12).
18. **Static / CI enforcement** — server has zero PyQt imports; client has zero Database imports; scheduler has zero tray / UI / rpc_app imports; no `_RemoteModule` outside compatibility; no uvicorn daemon thread inside desktop UI (§29).

### 1.4 What this file does NOT do

- ❌ Does NOT write Python code.
- ❌ Does NOT modify `current/` reports.
- ❌ Does NOT modify any other approved `future/` file.
- ❌ Does NOT modify governance files.
- ❌ Does NOT redesign Database / Communication / UI / Services & Jobs / Configuration / BL / Logging internals.
- ❌ Does NOT decide HTTP routing (Communication owns).
- ❌ Does NOT decide audit row schema (Database owns).
- ❌ Does NOT decide retry / circuit breaker behavior (Cross-Cutting Reliability owns).
- ❌ Does NOT pick external reporting tools.
- ❌ Does NOT pick Windows Service vs console server packaging — open question §31.
- ❌ Does NOT decide DR drill final executor — confirmed by Batch 16 as Services & Jobs / MaintenanceService per Manifest §4.14. Lifecycle owns ONLY wiring/start/stop of scheduled maintenance jobs.
- ❌ Does NOT decide cross-platform support timing — open question §31.

### 1.5 Audience

- Reviewers verifying ownership splits proposed by Manifest §4.4 (OS startup), §4.13 (diag/metrics/health), §4.14 (DR drill), §4.15 (DIAG-HTTPS), §4.16 (tray), §5 row "single-instance lifecycle", §5 row "graceful shutdown", §6 anti-pattern row "monolithic main.py 3,015 سطر" / "logging/diagnostics داخل Lifecycle main.py" / "late-wizard restart workaround MAIN-11".
- The future Lifecycle Implementation Blueprint author (next step after approval).
- Cross-layer reviewers (Database, Configuration, Communication, Services, UI, BL, Logging) verifying their layers consume the Lifecycle composition contracts correctly.

### 1.6 Approval gate

This file is a **proposal**. It MUST NOT be acted on (no code written, no files moved, no tests added, no `main.py` changes) until the user explicitly approves via the chat interface. See §33 Closure.

### 1.7 Mandatory cross-references

This file consumes the following approved governance and future contracts and MUST NOT redefine them:

| Approved file | Consumed for |
|---------------|--------------|
| `00_NAVIGATION_GUIDE.md` | Layer navigation + cross-reference rules |
| `00_INITIAL_LAYER_MAP.md` | Lifecycle is layer 7; closed-by-default scope |
| `00_current_quality_review.md` | Current weaknesses + risks |
| `00_FUTURE_OWNERSHIP_MANIFEST.md` | §4.4 OS startup, §4.13 readiness/init_error setter, §4.14 DR drill, §4.15 DIAG-HTTPS install, §4.16 tray shutdown contract, §5 single-instance + graceful shutdown invariants, §6 monolithic main.py + Lifecycle-flavored Logging anti-patterns, §8 marker conventions |
| `00_FUTURE_ARCHITECTURE_RULES.md` | Forbidden direct calls + dependency direction + Closed by Default + Globals/Comment-only Contracts rule |
| `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md` | Eventing primitive (§5–§7) + Reliability primitive (§11–§17) + main-thread marshaller + CancelToken / ProgressCallback (§22) — Lifecycle consumes via DI; never re-implements |
| `02_database/future/*` | DatabaseConfig + Engine bootstrap + read-only diagnostic views + recovery / restore contracts |
| `06_configuration_and_identity/future/*` | RoleProfile + ConfigStore + SecretProvider + IdentityContext + typed settings views |
| `03_business_logic/future/*` | BL is pure deterministic; Lifecycle never calls BL — only wires Application Services that compose BL |
| `05_services_and_jobs/future/*` | Application Service surface + WorkerPool + Scheduler + DeadLetterService + CancelToken / ProgressCallback contracts |
| `04_communication/future/*` | HTTP/SSE transport + ApiClient + EventStreamClient + auth + pairing + cert pinning + `/health` / `/metrics` / `/diagnostic` route exposure (Communication's responsibility); Lifecycle owns START / STOP timing |
| `01_ui/future/*` | UiServiceGateway + ClientGateway + StandaloneGateway + UI bootstrap (Logging defines `LoggingBootstrap`; Lifecycle invokes); first-run wizard presentation |
| `08_logging_and_diagnostics/future/*` | LoggingBootstrap.start() / .stop() + InitState (atomic init_error) + ExcepthookInstaller + ExternalReporter (SentryAdapter) + diagnostic_id at error boundary |

---

## 2. Core Definitions

> **هذا قِسم إِلزامي.** الفَرق بين Lifecycle / composition root / process role / runtime topology / boot phase / readiness / liveness / startup failure / graceful shutdown / forced termination / compatibility shim / optional operational UI = أَساس القَرار في كل قِسم لاحِق.

### 2.1 Lifecycle

The layer responsible for **process orchestration** — entry point, role-specific composition root, boot ordering, shutdown ordering, dependency wiring, readiness gating, startup failure handling. Lifecycle does NOT own the internal behavior of any layer it composes; it owns **when** components start and stop.

### 2.2 Composition root

The single point in the process where typed contracts of all layers are **wired together** into concrete instances. Per role (server / client / standalone), there is exactly **one** composition root function (§28). The composition root:
- Reads typed Configuration views.
- Constructs Database / Eventing / Reliability / Services / Communication / UI / Logging components in dependency order.
- Injects them via constructor parameters (NOT service locator).
- Returns a `LifecycleHandle` that owns start / stop semantics for the constructed graph.

### 2.3 Process role

The runtime mode of a single process. Closed-list:
- `'server'` — headless HTTP/SSE application server hosting Database + Application Services + Scheduler + Communication server (HTTP/SSE transport per Communication future). Legacy `/rpc` is a compatibility shim only (per §24.2), NOT the target architecture.
- `'client'` — desktop UI consuming a remote `'server'` via Communication's ApiClient + EventStream.
- `'standalone'` — single-process desktop app combining server-side components + UI in one process.

Role is owned by Configuration & Identity (RoleProfile per Configuration future + Manifest §5 row "3-role schema R4-13"); Lifecycle **resolves** the role at boot and **dispatches** to the corresponding composition root.

### 2.4 Runtime topology

The deployment shape across one or more processes:
- **Single-process desktop**: `standalone` role, one process.
- **Distributed**: one `server` process + one or more `client` processes.

Runtime topology is NOT a single layer's ownership; it is the **emergent shape** of running roles. Lifecycle ensures each role-specific process boots correctly given its role.

### 2.5 Server mode

A process role where:
- The process is **headless by default** (no MainWindow, no PyQt dependency required for correctness).
- Database runtime is started.
- Communication server (HTTP + SSE + `/health` + `/metrics` + `/diagnostic`) is started.
- Scheduler / WorkerPool is started.
- Application Services are constructed and bound to Communication routes.
- No `_RemoteModule`, no `sys.modules` mutation, no daemon-thread uvicorn-inside-desktop pattern.
- Optional operational UI / tray (per §9.5) MAY exist as a separate concern but MUST NOT be required for server correctness.

### 2.6 Client mode

A process role where:
- The process renders the full desktop UI (PyQt6) — server is unreachable without it.
- Communication client (ApiClient + EventStreamClient) is started.
- Local Configuration (per-machine theme, pairing token, cert fingerprint) is loaded; server URL is consumed.
- **Database runtime is NOT started** — no DB credentials, no PostgreSQL connection, no schema check, no scheduler jobs, no Application Services that mutate state.
- UI consumes `UiServiceGateway` Protocol with `ClientGateway` concrete implementation (per UI future §7.2).

### 2.7 Standalone mode

A process role where:
- Server-side components AND UI run in one process.
- UI consumes `UiServiceGateway` with `StandaloneGateway` concrete implementation (per UI future §7.3).
- Local Database runtime is started.
- Scheduler / WorkerPool started for local jobs only.
- No Communication server (HTTP/SSE) needed; UI calls Application Services directly through the Gateway.
- No `_RemoteModule`, no `sys.modules` mutation, no UI → Repository direct imports — same boundary contracts as distributed server / client.

### 2.8 Boot phase

A discrete ordered step in the process startup sequence (per §8 — 10 phases for first-impl). Each phase has:
- A single dependency direction (depends only on prior phases).
- A single failure-handling policy (raise typed startup exception OR log + continue per declared severity).
- A measurable acceptance criterion (component constructed + reachable / health-checkable).

### 2.9 Readiness

A boolean state indicating "this process is ready to accept new work" (per Logging future §13.2). Readiness is FALSE during boot phases, becomes TRUE only after **all required components for the role** are healthy, becomes FALSE again at shutdown start.

Communication's `/health` route maps overall status to HTTP 200 (OK / DEGRADED) or 503 (UNHEALTHY / STARTING / STOPPING) per Logging future §13.7. Lifecycle drives the state transitions; Logging's `HealthAssessor` reports them.

### 2.10 Liveness

A boolean state indicating "the process is alive (no deadlock, no hang)". Liveness is independent of dependency health; used by external supervisors (Windows Service Manager, container orchestrator) to decide restart.

### 2.11 Startup failure

Any condition during boot phases that prevents the process from becoming ready. Categorized:
- **Fatal** — process MUST exit with non-zero code (`LoggingSetupError`, `DataDirectoryError`, `ConfigurationCorruptError`, `RoleResolutionError`, `DatabaseUnavailableError` in server mode).
- **Recoverable** — process MAY proceed in degraded mode (e.g., External Reporting init failed, retry later).
- **Recoverable-with-restart** — process MUST restart with environment hint (e.g., MAIN-11-style late-wizard role change — eliminated in target via §24).

### 2.12 Graceful shutdown

An ordered sequence of stop operations that:
1. Stops accepting new work (Communication stops accepting requests; UI hides modals; readiness FALSE).
2. Drains in-flight work boundedly (worker drain with timeout per Services & Jobs §22).
3. Stops scheduled jobs.
4. Closes Database connections AFTER workers drained.
5. Flushes Logging sinks + External Reporter LAST (so shutdown errors are captured).
6. Releases process resources (single-instance lock, file locks).
7. Exits with appropriate exit code.

### 2.13 Forced termination

A process termination via OS signal (SIGKILL on POSIX, `TerminateProcess` on Windows) or unhandled crash. Lifecycle MUST NOT request forced termination as a normal shutdown path; the platform may force-kill if graceful timeout exceeded, but Lifecycle's responsibility is bounded drain (per Services & Jobs §22.4 + Cross-Cutting Primitives §22.5 — never `QThread.terminate()`).

### 2.14 Compatibility shim

A migration-only adapter that preserves existing behavior while a new contract migrates in. Each shim has:
- A clear boundary (ONE module / package).
- A removal gate (condition under which the shim retires).
- CI enforcement that no new code depends on the shim.

For Lifecycle: `_RemoteModule` + `sys.modules` monkey-patch, legacy `/rpc`, `/changes` long-poll fallback, daemon-thread uvicorn launch inside desktop, tray-coupled scheduler, MAIN-11 `TRADEM_LATE_WIZARD_RESTART_ENV` workaround — all are shims with removal gates per §24.

### 2.15 Optional operational UI

A non-required UI/tray surface that MAY exist on a server process for operator convenience (server status indicator, connected client list, log tail). It MUST NOT be required for server correctness; the server MUST boot and serve requests successfully without it. Per §9.5.

### 2.16 Mandatory boundary statements

- **Server / client / standalone is runtime topology**, NOT one layer's ownership. Each layer owns its contract; Lifecycle owns when components start per role.
- **Lifecycle coordinates**, it does NOT own layer internals.
- **Server is headless by default.** Optional operational UI is separate.
- **Standalone uses same boundaries in one process.** No UI → DB shortcut, no BL bypass, no `_RemoteModule`.

---

## 3. Current Lessons

> **مَصدَر**: `current/16` preservation summary + `current/01-15` detail reports + code spot-checks at the cited line numbers. Per Architecture Rules §5 — read `current/` first; code consulted only to verify ownership/architecture decisions.

### 3.1 Strengths to preserve

#### 3.1.1 Single-instance lifecycle (Manifest §5)
- **F-06 OS lock authoritative** (`server/launcher.py:510`) — `msvcrt.locking(LK_NBLCK)` advisory + PID content. Preserved at server launcher contract (§9.4 + §26).
- **MAIN-04 stale-lock takeover** (`main.py:671`) — `_is_process_alive(existing_pid)` check before taking over. Preserved at single-instance contract (§26.4).
- **MAIN-13 atexit safety net** (`main.py:2334-2348`) — fires on every `sys.exit()` path. Preserved at lock-release contract (§22.10 + §26.5).
- **MAIN-01 BASE_DIR + %TEMP% fallback** (`main.py:723`) — handles read-only install paths. Preserved at lock-path resolution contract (§26.3).
- **MAIN-05 stale show-signal cleanup** (`main.py`) — second-instance signal IPC across same machine. Preserved at single-instance IPC contract (§26.7).
- **MAIN-14 catch-any-exception** (`main.py`) — lock acquire failures don't crash the process. Preserved at lock-acquire contract (§26.5).
- **MAIN-03 PID write before truncate** (`main.py`) — empty-file race avoided. Preserved at PID-write contract (§26.5).
- **MAIN-07 force-remove lock file** (`main.py:2334-2348`) — release ensures filesystem cleanup. Preserved at release contract (§26.5).

#### 3.1.2 Graceful shutdown (Manifest §5)
- **H-01 `_shutting_down` one-way latch** (`main.py:1515-1530`, never reset to False — F-02 INVARIANT). Preserved at shutdown-state contract (§22.3).
- **G-10 import worker stop ordering** (`main.py:1575-1595`, 10 s timeout) — workers stop+wait BEFORE database close. Preserved at shutdown order contract (§22.6).
- **R5-6 graceful drain** (`server/launcher.py:784-795`) — `should_exit=True` + monitor `connections_count` + `force_exit=True` after timeout. Preserved at server shutdown contract (§22.4).
- **SRV-08 cleanup ordering** (`server/launcher.py:856-864`) — drain → unsubscribe → release. Preserved at server shutdown contract (§22.4).
- **F-046 unsubscribe before release** (`server/launcher.py:856`) — change_log subscriber retired before pid lock. Preserved (§22.4).
- **LCH-02 thread join check** (`server/launcher.py:830-841`, 2 s timeout + WARNING). Preserved at server thread-cleanup contract (§22.4).
- **LCH-03 release failure WARNING** (`server/launcher.py:302-311`). Preserved (§22.4).
- **TRY-01 tray cleanup pre-hide** (7-step in `modules/tray.py:407-443`): `blockSignals(True) → setContextMenu(None) → removePostedEvents → processEvents → blockSignals(False) → hide() → _tray = None`. Preserved at tray shutdown contract (§19 + §22.7).
- **CF-1 change_listener cooperative stop** (2 s timeout). Preserved at client shutdown contract (§22.5).
- **F-008 api_client signal shutdown** + **F-006/R2-7 drain write_lock pre-DB-close**. Preserved (§22).
- **P2 F-11 `try_acquire(timeout=30)`** instead of `acquire()` — shutdown not blocked indefinitely. Preserved (§22.4).
- **MAIN-10 null window pre-cleanup** (`main.py:1651-1666`) — double-cleanup avoided. Preserved at UI shutdown contract (§22.7).
- **F-021 backup worker TOCTOU fix** (`main.py:1632-1649`) — capture worker_ref BEFORE check. Preserved (§22.7).
- **M-20 wait for backup worker** (5 s on shutdown). Preserved (§22.7).

#### 3.1.3 Boot ordering invariants
- **R6-13 DB init error visibility** — server up but DB init failed → 503 on /health. Preserved at server readiness contract (§15.7 + §21.5).
- **R9-4 fail loud on invalid role** — sys.exit(1) + critical dialog. Preserved at role-resolution contract (§12.6).
- **R3-4 first-run wizard flow** + **MAIN-12 honor wizard cancel** + **MAIN-11 late-wizard restart** (workaround retired in target — §24). Preserved as wizard contract (§12).
- **R4-13 3-role schema** (Configuration). Preserved cross-reference (§12.2).
- **R5-5 server clock sanity** check before scheduler.start. Preserved at scheduler boot contract (§20.4).
- **MAIN-02 fail-closed on config corrupt** — silent client→standalone demotion eliminated. Preserved at config-bootstrap contract (§14.4).
- **MAIN-15 QTimer parent** — Qt cleanup ordering. Preserved at UI shutdown contract (§22.7).
- **MAIN-16 role change detection** — Welcome wizard role change triggers restart prompt. Preserved at role-change contract (§12.10).

#### 3.1.4 Daily reset (F-12 main-thread)
- **F-12 `cases_db.atomic_reset_notified()` main-thread** (`main.py:1077-1196`). Preserved as Cross-Cutting + main-thread executor invariant; **but Lifecycle does NOT own daily reset orchestration in target** — this concern moves to Services & Jobs (per §20.6 + Manifest implicit; current `main.py:1077-1196` violates layering V-09).
- **F-022 backoff reset on new day** + **MAIN-08 give-up sentinel after 15 failures** + **PERF-01 bounded drain 50/200**. Behaviors preserved at Services & Jobs orchestration contract; Lifecycle no longer owns these.
- **Batch 03 / Snake.md 6.3 MIDNIGHT_RESET_REQUESTED event flow**. Preserved at Cross-Cutting Eventing primitive consumption (§16).

#### 3.1.5 Signal handling
- **F-018 Python signal bridge timer** (`main.py:2962-2971`, 500 ms no-op QTimer) — defeats Qt event loop blocking Python signal delivery on Windows. Preserved at UI client / standalone signal contract (§4.x + §22.1).
- **Batch 04 SIGTERM** + Windows SIGBREAK support. Preserved at signal-registration contract (§22.1).
- **Tripwire**: signal handlers MUST NOT call `_quit_app()` directly — preserved at handler contract (§22.1).
- **F-019 excepthook + Sentry forwarding** — moved to Logging (per Logging future §15); Lifecycle invokes installer.
- **F-020 atexit best-effort**, **F-021 atexit ordering**. Preserved at lock-release atexit (§22.10).

#### 3.1.6 Server launcher
- **F-002 server startup validation** (`server/launcher.py:705-749`, 5 s wait + worker_exc + thread.is_alive). Preserved at server startup contract — but in target, server is NOT a daemon thread (§9.4 + §18.4).
- **F-26 plaintext refusal** (`server/launcher.py:599-644`) — `tls_required=True` + non-loopback host without cert → ConfigError. Preserved at server boot precondition (§18.5).
- **SRV-TLS-RACE actual_bind_host** (`server/launcher.py:569,579-597`) — TLS auto-gen with correct hostname. Preserved at TLS-config contract (§18.5).
- **F-046 + SRV-08** ordering. Preserved.
- **CR-04 wrap setup stages** — fail one → fail all. Preserved at boot transactional rollback (§23.4).

#### 3.1.7 Recovery flow
- **Recovery-before-init** — DB empty + backup present → restore offer BEFORE `database.initialize()`. Preserved at server / standalone Database boot contract (§15.4).

#### 3.1.8 Sentry early init
- **R9-4 Sentry early init** — installed before any code that may raise. Preserved at Logging bootstrap order (§13.4).

### 3.2 Weaknesses to remove

#### 3.2.1 Architectural (HIGH severity)
- **`main.py` 3,014-line monolith** — Manifest §6 anti-pattern row "monolithic main.py 3,015 سطر". Future: split into role-specific composition functions + extracted concerns (§28).
- **Manual 21-step boot ordering** — V-19 brittleness; no DAG; ordering hidden in side effects. Future: declarative boot phases (§8) + per-component `LifecycleComponent` Protocol with explicit dependencies (§28).
- **Manual 13-step shutdown ordering** — same brittleness; no reverse-graph computation. Future: shutdown computed as reverse of declared start dependencies (§22).
- **`_app` ~25 module-level globals** — V-16 + LCH-LIM-07. Future: encapsulated as private state on `LifecycleHandle` (§28.5).
- **Direct UI imports** (MainWindow, FirstRunDialog, SettingsWindow, DetailWindow, dialog_service, theme) from `main.py` — V-02 + V-22. Future: UI bootstrap delegated to UI's composition entrypoint; Lifecycle invokes only `compose_ui(handle, gateway)` per UI future §10.5.
- **Direct service imports** (scheduler, tray, notifier, api_client, launcher, change_listener, server_watchdog) — V-09 + V-13 + V-14. Future: Services & Jobs composition entrypoint owns these.
- **`_RootWindow` defined inside main.py** — V-03. Future: UI's `compose_ui()` constructs root window per UI future.

#### 3.2.2 Compatibility / legacy patterns (HIGH)
- **`sys.modules` monkey-patch (M-14) + `_RemoteModule` proxy** — Manifest §6 anti-pattern. Future: removed from target architecture per Communication §11.2 + UI §31.3 + this §24. Compatibility shim with removal gate.
- **Late-wizard restart (MAIN-11) workaround** — `TRADEM_LATE_WIZARD_RESTART_ENV` env loop guard. Manifest §6 anti-pattern row. Root cause: sys.modules monkey-patch. Future: eliminated by replacing `_RemoteModule` with explicit Gateway per §24.
- **Desktop daemon-thread uvicorn launch** (`server/launcher.py:687-703`) — V-06. Future: server runs as independent process (Windows Service / console / launcher subprocess) — see §9.4 + §25 + open question §31.

#### 3.2.3 Logging / Sentry / tracers in `main.py`
- **Sentry init + DIAG-HTTPS tracer + SHOW-SPY tracer + `_global_excepthook` + `LoggingSetupError` MessageBox handler** all in main.py — Manifest §6 anti-pattern row "logging/diagnostics داخل Lifecycle main.py". Future: Logging owns semantics + adapters; Lifecycle just invokes `LoggingBootstrap.start()` + `ExcepthookInstaller.install_main_stage()` per Logging future §17.4.

#### 3.2.4 UI / tray dependency leakage
- **Server depending on PyQt / tray** — server cannot boot without Qt because `main.py` is the single entry. V-02 + V-08. Future: dedicated `compose_server()` headless entry point with zero PyQt imports (§9.4).
- **Tray-coupled scheduler** — scheduler emits balloon directly (current via `QMetaObject.invokeMethod`); current pattern keeps tray as runtime peer of scheduler. Future: scheduler emits typed events; tray subscribes via UI's Eventing adapter (§20.5).
- **FirstRunDialog owning runtime logic** — wizard sets role and triggers process restart. V-04. Future: wizard returns typed result; Lifecycle decides restart per §12.7.

#### 3.2.5 Daily reset orchestration in `main.py`
- **`main.py` owns `_daily_reset` + backoff state + give-up sentinel + drain queue** — V-09. Future: Services & Jobs owns the daily reset job; Lifecycle starts the scheduler in server / standalone mode only; reset happens on scheduler-driven event (§20.6).

#### 3.2.6 Hidden cross-layer contracts
- **F-12 (main-thread atomic_reset)** + **R5-4 (heartbeat)** + **R7-1 (ContextVar per request)** + **lock ordering invariants** — V-20. Future: explicit contracts in Cross-Cutting Primitives + Services & Jobs / Communication futures; Lifecycle cites Manifest entries (§4 + §6).
- **`_is_client_mode()` scattered** (`main.py`) — V-17. Future: role propagation via constructor injection of `RoleProfile`; never global function (§28).

#### 3.2.7 Hardcoded magic numbers
- 500 ms F-018 timer, 5 s server startup wait, 300 s tray balloon throttle, [60, 120, 240, 600] backoff, 30 s write_lock drain, 10 s import worker, 2 s change_listener — V-21. Future: configurable via Configuration's typed settings (§14.5).

#### 3.2.8 Test coverage gaps
- No integration test for full boot, shutdown, signal delivery — V-22 + GAP-08..14. Future: per-phase + per-role smoke tests + signal-injection tests + shutdown-timing tests (§30).

### 3.3 Historical incidents (preserved as lessons)

| Marker | What failed | What was fixed | Future preservation |
|--------|-------------|----------------|---------------------|
| MAIN-01 | BASE_DIR not writable on PyInstaller frozen | Fallback to `%TEMP%/TrademarkMonitor.lock` | §26.3 lock-path resolution contract |
| MAIN-02 | Silent client → standalone demotion when config exists but corrupt | Fail-closed critical dialog + `sys.exit(1)` | §14.4 config-bootstrap contract |
| MAIN-03 | Empty-file race on PID truncate-then-write | Write before truncate | §26.5 PID-write contract |
| MAIN-04 | Stale lock left after crash → second instance refused forever | PID alive check + takeover | §26.4 stale-lock takeover contract |
| MAIN-05 | Stale show-signal triggered window unnecessarily on startup | Delete on boot | §26.7 show-signal cleanup |
| MAIN-07 | Lock file remained after release | Force-remove via `os.remove` | §26.5 release contract |
| MAIN-08 | Infinite retry loop on persistent DB corruption (pre-give-up) | Give-up sentinel after 15 failures | Services & Jobs §x daily reset contract (no longer Lifecycle's concern) |
| MAIN-10 | Double-cleanup in finally block on shutdown | Null window ref before cleanup | §22.7 UI shutdown contract |
| MAIN-11 | Late-wizard role=client AFTER module-load loaded standalone modules | Process restart with env loop guard | §24.1 — eliminated in target by Gateway pattern |
| MAIN-12 | Silent client default after wizard cancel | Standalone fallback | §12.6 first-run cancel handling |
| MAIN-13 | Lock leak on signal-induced exit | atexit registration | §22.10 atexit safety net |
| MAIN-14 | Lock acquire crash on permission denied | Catch ANY exception | §26.5 lock-acquire contract |
| MAIN-15 | Timers destroyed out-of-order with Qt | Parent to root / qt_app | §22.7 UI shutdown contract |
| MAIN-16 | Welcome-wizard role change without restart prompt | MAIN-16 detection | §12.10 role-change detection contract |
| F-001 audit | `_daily_reset` counters reset on every entry → infinite retries | Only reset on new day or success | Services & Jobs daily reset state-machine contract |
| F-002 / F-003 | Silent boot failure on logging or directory error | Fail-loud native dialog + `sys.exit(1)` | §13.5 fatal-handler dispatch + §14.4 config bootstrap |
| F-006 / R2-7 | `write_lock` not drained pre-DB-close | Drain probe added | §22.4 server shutdown drain |
| F-008 | api_client retry loop stuck | `signal_shutdown` | §22.5 client shutdown |
| F-009 | Re-read config after wizard | `app_config.invalidate_cache()` | §12.5 wizard outcome contract |
| F-012 | Atomic backup .tmp + os.replace | Preserved at Database future | Cross-reference; not Lifecycle's concern |
| F-018 | SIGINT not delivered under Qt event loop on Windows | 500 ms QTimer bridge | §22.1 signal handling contract |
| F-021 | Backup worker TOCTOU on shutdown | Capture worker_ref BEFORE check | §22.7 UI shutdown contract |
| F-022 | Backoff state accumulated forever | Reset on calendar day boundary | Services & Jobs daily reset state |
| F-026 / F-26 | Token over plaintext non-loopback | `tls_required=True` default | §18.5 server boot precondition |
| F-046 | Stale change_log subscribers after restart | Unsubscribe before pid release | §22.4 server shutdown |
| R5-6 | In-flight requests killed on shutdown | Graceful drain | §22.4 |
| R6-13 | DB broken silently | 503 on /health + init_error setter | §15.7 + §21.5 |
| SRV-08 | PID lock released before unsubscribe | Cleanup ordering reversed | §22.4 |
| SRV-TLS-RACE | TLS auto-gen with wrong hostname | actual_bind_host explicit | §18.5 |
| LCH-02 | Zombie uvicorn threads not detected | join timeout=2.0 + WARNING | §22.4 |
| LCH-03 | Filesystem release failure invisible | DEBUG → WARNING promotion | §22.4 |
| TRY-01 | Ghost tray icons on Windows shutdown | 7-step pre-hide cleanup | §22.7 tray shutdown contract |
| G-10 | DB writes during close_all | Workers stop+wait before close | §22.6 shutdown order |
| H-01 | Re-entrant shutdown crashed | One-way latch | §22.3 shutdown state contract |
| PERF-01 / F-015 | UI freeze on full notification queue | Drain bound 50/200 | Services & Jobs (no longer Lifecycle's concern) |
| CR-04 | Half-init on partial setup failure | Wrap each stage; fail one → fail all | §23.4 transactional boot rollback |
| P2 F-11 | Shutdown blocked indefinitely on write_lock | `try_acquire(timeout=30)` | §22.4 |
| CF-1 | change_listener didn't honor stop | Cooperative 2 s timeout | §22.5 client shutdown |
| Batch 03 | Midnight reset not triggered after suspend / resume | MIDNIGHT_RESET_REQUESTED event | Cross-Cutting Eventing consumption (§16) |
| Batch 04 | Process manager kill not graceful | SIGTERM handler | §22.1 signal handling |
| Batch 06 | write_lock probe not in drain path | Added | §22.4 |
| Batch 09 | closeEvent quit instead of minimize-to-tray + QPainter unreleased | Fix | §22.7 UI shutdown + UI future §X |
| Issue 012 | Backup filename DST-unsafe | UTC stamp | Database / MaintenanceService concern |
| Patch 1 #19 | Re-open first-run wizard from tray | Optional `welcome_wizard` callback | §12.9 + §19.4 (UI's responsibility post-migration) |
| M-14 | api_client real vs stub | sys.modules monkey-patch (compatibility shim) | §24.1 — removed in target via Gateway pattern |
| M-20 | Backup worker not waited | Wait 5 s on shutdown | §22.7 |

### 3.4 Cross-layer entanglements (current state)

Per `current/11_invariants_and_contracts.md` cross-layer table:

- **F-12 (main-thread daily reset)** — cross-cutting + main thread executor; Services & Jobs orchestrates.
- **R5-4 (heartbeat)** — scheduler + rpc_app; NOT Lifecycle.
- **R5-6 (graceful drain)** — main.py + launcher.
- **SRV-08 (cleanup ordering)** — launcher.
- **G-10 (import slot stop)** — main.py + scheduler.
- **R6-13 (DB init error visibility)** — main.py + launcher.py + database + rpc_app.
- **F-26 (tls_required)** — app_config + launcher.
- **F-006 + F-008 + CF-1 (client cleanup)** — main.py + api_client + change_listener.

Future architecture re-homes these to single-owner contracts per Manifest §2 (Single-Owner Rule) — see §6 ownership matrix.

### 3.5 Summary of preservation

The future architecture preserves **every load-bearing behavior** in §3.1 + §3.3 by re-homing them into typed contracts under explicit single-owner ownership (§4 + §6) while removing the boundary violations in §3.2 by relocating implementations behind the appropriate layer's contract:

- 21-step boot → 10 declarative phases per role (§8) + role-specific composition functions (§28).
- 13-step shutdown → reverse-order computed graph + bounded drain per layer (§22).
- `_app` globals → encapsulated `LifecycleHandle` private state (§28.5).
- `_RemoteModule` + sys.modules → eliminated by UiServiceGateway pattern (UI future §7); compatibility shim with removal gate (§24).
- Daemon-thread uvicorn → server runs as separate process (§9.4 + §25); compatibility shim with removal gate (§24).
- Tray-coupled scheduler → scheduler emits typed events; UI tray subscribes (§20.5).
- Daily reset in main.py → Services & Jobs daily reset job; Lifecycle starts scheduler only (§20.6).
- Sentry / DIAG-HTTPS / SHOW-SPY in main.py → Logging owns semantics; Lifecycle invokes adapters (§13).
- Late-wizard MAIN-11 → eliminated by Gateway pattern (§12.8 + §24.1).

---

## 4. Future Responsibility

> **Per Architecture Rules §4.1 + §2.3 + Manifest §3 (layer 7 closed-by-default scope) + Manifest §5 row "single-instance lifecycle" + §5 row "graceful shutdown":** Lifecycle owns process orchestration + composition root + boot/shutdown ordering + readiness gating + startup failure handling + role-specific component wiring + compatibility-shim lifecycle. It **wires layer contracts together**; it does NOT own their internal behavior.

Lifecycle owns the following concerns in the future architecture.

### 4.1 Process entrypoints

Per role:
- **Server entrypoint** (`compose_server()`): a separate Python module / executable that boots the headless server process. NO PyQt import path.
- **Client entrypoint** (`compose_client()`): a separate Python module / executable that boots the desktop client. Imports PyQt.
- **Standalone entrypoint** (`compose_standalone()`): a separate Python module / executable that boots the combined process. Imports PyQt.

Each entrypoint is a thin file (`main_server.py`, `main_client.py`, `main_standalone.py` — naming TBD per implementation blueprint) that delegates immediately to a role-specific composition function.

The legacy single `main.py` with role-resolved branching is retired in the target via the migration sequence (§24).

### 4.2 Role-specific composition roots

Three explicit functions:
```
compose_server(config) -> LifecycleHandle
compose_client(config) -> LifecycleHandle
compose_standalone(config) -> LifecycleHandle
```

Each:
- Reads typed Configuration views.
- Constructs Database / Eventing / Reliability / Services / Communication / UI / Logging components in dependency order.
- Wires them via constructor injection (NOT service locator).
- Returns a `LifecycleHandle` with `start()` / `stop()` / health-state methods.

### 4.3 Boot phase ordering

Per §8: 10 phases enforced by `LifecycleHandle.start()`:
- Phase 0: Process entry / environment guard.
- Phase 1: Minimal logging.
- Phase 2: Configuration / RoleProfile / Secrets.
- Phase 3: Full logging / diagnostics.
- Phase 4: Cross-cutting primitives (Eventing / Reliability).
- Phase 5: Role-specific infrastructure (Database / file storage / cert).
- Phase 6: Services / Application composition.
- Phase 7: Communication / UI startup.
- Phase 8: Jobs / scheduler / background loops.
- Phase 9: Readiness=true.

Each phase declared in code; CI verifies declared dependencies match invocation order.

### 4.4 Shutdown phase ordering

Per §22: reverse of boot order, with bounded drain per layer:
1. Set readiness=false.
2. Stop accepting new work (Communication stops accepting requests; UI hides modals).
3. Stop scheduler / jobs.
4. Drain workers boundedly (Services & Jobs §22 CancelToken).
5. Stop event subscriptions.
6. Stop Communication server / client.
7. Close Database pool AFTER workers drained.
8. Flush Logging sinks + External Reporter LAST.
9. Release single-instance lock + file locks.
10. Exit with appropriate code.

### 4.5 Dependency injection / wiring

Lifecycle constructs all cross-layer dependencies and injects them via constructor parameters. NO global service locator. NO `_app` globals. NO `sys.modules` mutation. See §28.

### 4.6 Readiness / liveness state handoff

Lifecycle drives readiness state transitions:
- Readiness=false at boot start.
- Readiness=true after Phase 9 completes for the role.
- Readiness=false at shutdown start.
- Init-error setter (per Manifest §4.13) writes to Logging-owned `InitState` adapter (Logging future §13.4); HealthAssessor reads atomically (F-044 preserved).

Liveness is independent: process-alive heartbeat (see §21).

### 4.7 Startup failure policy

Per §23. Lifecycle:
- Catches typed startup exceptions (`LoggingSetupError`, `ConfigurationCorruptError`, `RoleResolutionError`, `DatabaseUnavailableError`, `CertificateMismatchError`, `PortBindFailureError`, etc.).
- Dispatches to OS-native fatal handler if Logging not yet up; otherwise emits CRITICAL log + `init_error` setter.
- Rolls back partial-init components in reverse order (transactional boot per §23.4).
- Exits with appropriate code.

### 4.8 Graceful shutdown policy

Per §22. Lifecycle:
- Receives signals (SIGINT / SIGTERM / SIGBREAK on Windows).
- Sets readiness=false.
- Invokes per-component `stop()` in reverse start order.
- Bounds drain per Services & Jobs §22.4 (default 30 s; per-component override).
- Flushes logs LAST.
- Returns appropriate exit code.

### 4.9 Component lifecycle registry

Per §28: each composable layer / sub-component registers as `LifecycleComponent` Protocol with:
- `name: str`.
- `start_dependencies: tuple[str, ...]`.
- `start(handle) -> StartResult`.
- `stop(handle, timeout_seconds) -> StopResult`.
- `role_applicability: tuple[Role, ...]`.
- `health_contribution: HealthCheck | None`.

`LifecycleHandle` orchestrates start in topological order, stop in reverse.

### 4.10 Single-instance enforcement

Per Manifest §5 row "single-instance lifecycle" + §26:
- Lifecycle owns the single-instance lock (msvcrt.locking on Windows; cross-platform pending §31 open question).
- Lifecycle owns show-signal IPC for second-instance window-bring-to-front.
- Lifecycle owns stale-lock takeover (MAIN-04).

Server processes have a separate PID lock (per §26.6) — also Lifecycle-owned (currently shared with Communication's launcher; future moves to Lifecycle-owned per §6 ownership matrix).

### 4.11 First-run / role-change orchestration timing

Per §12. Lifecycle:
- Checks if Configuration is missing → triggers first-run wizard (UI presents).
- Receives wizard outcome (typed result).
- Persists role / token / cert via Configuration's SecretProvider.
- Decides whether process restart is required for role change.

UI owns wizard rendering; Configuration owns persistence; Communication owns pairing transport. Lifecycle owns timing.

### 4.12 Server / headless runtime contract

Per §9 + Manifest §5 row "logging fail-loud" / "graceful shutdown":
- Server boots without PyQt imports (server entrypoint enforces).
- Server's `compose_server()` constructs only server-applicable components.
- Server can run as Windows Service / console / supervisor child (per §25).

### 4.13 Client runtime contract

Per §10:
- Client boots WITHOUT Database runtime, scheduler, or Application Services that mutate state.
- Client constructs UiServiceGateway with ClientGateway concrete implementation.
- Client connects to Communication server via ApiClient + EventStreamClient.

### 4.14 Standalone runtime contract

Per §11:
- Standalone boots with same boundary contracts as distributed (UI → UiServiceGateway → Application Services → Database) — no UI → DB shortcut.
- Standalone uses StandaloneGateway concrete implementation.

### 4.15 Compatibility shim lifecycle / removal gates

Per §24. Lifecycle owns the lifecycle (start / stop) of approved compatibility shims:
- `_RemoteModule` + sys.modules monkey-patch (removal gate: all UI screens use Gateway).
- Legacy `/rpc` endpoint (removal gate: all clients on ApiClient typed methods).
- `/changes` long-poll fallback (removal gate: all clients on EventStreamClient SSE).
- Daemon-thread uvicorn launch (removal gate: server runs as separate process).
- Tray-coupled scheduler direct calls (removal gate: scheduler emits events; UI tray subscribes).
- MAIN-11 late-wizard restart (removal gate: Gateway pattern eliminates the underlying issue).

CI enforces no new code depends on shims.

### 4.16 Service / process packaging expectations

Per §25. Lifecycle defines requirements:
- Frozen executable (PyInstaller) behavior.
- Working directory / log directory / data directory per role.
- Process exit codes.
- Service supervisor expectations.

Final packaging choice (Windows Service vs console server vs both) is open question §31.

### 4.17 Fatal startup reporting handoff

Per §13.5 + Logging future §15:
- Logging owns excepthook + diagnostic_id assignment + structured log emission.
- Lifecycle invokes `ExcepthookInstaller.install_module_stage()` at process entry (Phase 0) and `install_main_stage()` after Phase 3.
- Pre-Logging fatal failures (Phase 0–1) routed to OS-native fatal handler dispatch (typed `FatalHandler` Protocol — see §13.5).

### 4.18 OS startup integration (Manifest §4.4 split)

- Configuration stores user preference (`auto_start_enabled`).
- Lifecycle owns OS implementation (Windows Registry write / read, macOS LaunchAgent, Linux systemd user unit per platform).
- UI provides settings toggle (delegates to Configuration).

Lifecycle reads preference at boot for diagnostic purposes; applies/un-applies registry entries when preference toggles via Configuration `settings.changed` event subscription.

### 4.19 DIAG-HTTPS tracer install hooks (Manifest §4.15)

Per Manifest §4.15: Logging owns semantics; Lifecycle (process-wide) + Communication ApiClient adapter own installation hooks.

Lifecycle's install hook: invokes `HttpsTraceLogger.log_violation` from the urllib3 monkey-patch (single sentinel `_GLOBAL_HTTP_TRACE`); per §24.10.

### 4.20 Single-source `_app`-equivalent state

Per architecture §3.2.4: `_app` globals are eliminated. Each `LifecycleHandle` instance encapsulates per-role runtime state as private attributes; never module-level globals.

### 4.21 Acceptance criteria for Lifecycle responsibility

Lifecycle ownership is verified by:
- Static check: server entrypoint imports zero PyQt modules (§29.4).
- Static check: client entrypoint imports zero Database modules (§29.4).
- Test: each role's composition function returns a `LifecycleHandle` that boots all required components (§30).
- Test: shutdown reverses start order; bounded drain per component (§30).
- Test: readiness false until Phase 9 complete; false again at shutdown start (§30).
- Test: signal handling sets shutdown flag; main thread processes; graceful drain occurs (§30).

---

## 5. Out of Scope

> **Per Architecture Rules §2.3:** Lifecycle is composition root + orchestrator. Closed-by-default per Manifest §3 layer 7.

Lifecycle does NOT own the following concerns.

### 5.1 Business Logic rules

- ❌ Deadline classification, notification eligibility, dedup key construction, validation, parsing — owned by Business Logic.
- ❌ Application Service orchestration internals — owned by Services & Jobs.
- ❌ Any domain decision.

Lifecycle wires Application Services together but does NOT call them or interpret their results.

### 5.2 Database internals

- ❌ Schema, migrations execution, connection pool internals, transaction mechanics — owned by Database.
- ❌ Audit row schema, change_log persistence, retention purge — owned by Database.
- ❌ Backup creation, restore execution mechanics — owned by Database / MaintenanceService.

Lifecycle invokes `DatabaseEngine.start()` / `.stop()` per Database future contract; does NOT execute SQL or define schema.

### 5.3 Communication transport

- ❌ HTTP routing, FastAPI route definitions, SSE producer / consumer — owned by Communication.
- ❌ TLS handshake, cert pinning, pairing protocol — owned by Communication.
- ❌ Authentication / authorization decisions — owned by Communication / Identity.
- ❌ ApiClient / EventStreamClient internal logic — owned by Communication.

Lifecycle invokes `CommunicationServer.start()` / `CommunicationClient.start()` per Communication future contract; does NOT define routes or middleware.

### 5.4 UI rendering

- ❌ Window construction, widget rendering, layout, dialog wiring — owned by UI.
- ❌ Theme / QSS / visual identity — owned by UI.
- ❌ User-facing error display, locale translation — owned by UI.
- ❌ MainWindow / RecordForm / ImportWindow / SettingsWindow / FirstRunDialog rendering — owned by UI.

Lifecycle invokes UI's `compose_ui()` entrypoint per UI future §10.5; UI constructs its own windows.

### 5.5 Logging semantics

- ❌ Log record schema, redaction rules, structured field taxonomy, sink registry — owned by Logging.
- ❌ Diagnostic collector implementations, diagnostic bundle assembly — owned by Logging.
- ❌ Health assessor model, metrics registry, OpenMetrics rendering — owned by Logging.
- ❌ External reporting (Sentry) adapter logic, redaction-before-send — owned by Logging.

Lifecycle invokes `LoggingBootstrap.start()` / `.stop()` per Logging future §17.4; provides typed config; does NOT define log shape.

### 5.6 Configuration storage / secrets

- ❌ Config file format, ConfigStore internals, generation counter — owned by Configuration.
- ❌ Secret persistence, encryption, salt generation — owned by Configuration's SecretProvider.
- ❌ RoleProfile semantics, profile validation — owned by Configuration.

Lifecycle invokes `ConfigStore.load()` per Configuration future; reads typed views; does NOT read raw `app_config.json` / `settings_db.json` / `secret_store.json`.

### 5.7 Services / Application Service orchestration

- ❌ CaseApplicationService / ImportApplicationService / NotificationCycleService internal orchestration — owned by Services & Jobs.
- ❌ WorkerPool internals, job dispatching, dead-letter logic — owned by Services & Jobs.
- ❌ Daily reset state machine, backoff logic, give-up sentinel — owned by Services & Jobs (moved from current `main.py:1077-1196` per §3.2.5).

Lifecycle constructs Application Service instances with their dependencies; starts/stops the scheduler; does NOT participate in orchestration.

### 5.8 Scheduler job definitions

- ❌ Job definitions (notification cycle, backup creation, cleanup, dead-letter retry, daily reset) — owned by Services & Jobs.
- ❌ Job timing / cadence — owned by Services & Jobs.

Lifecycle starts / stops the SchedulerPort but does NOT define which jobs run.

### 5.9 Eventing / Reliability primitive implementation

- ❌ Eventing primitive implementation (publisher / subscriber / main-thread marshaller / event_id / idempotency) — owned by Cross-Cutting Primitives.
- ❌ Reliability primitive implementation (retry / circuit breaker / timeout / failure classifier) — owned by Cross-Cutting Primitives.

Lifecycle invokes their bootstrap contracts; does NOT implement.

### 5.10 Audit / change_log persistence

- ❌ Audit row write, history_log table, tombstone-survival, per-changed-field rows — owned by Database.
- ❌ change_log row write, ring buffer, sequence generation — owned by Database (storage) + Communication (orchestration).

Lifecycle never writes audit or change_log rows.

### 5.11 Retry / circuit breaker behavior

- ❌ Retry loops, backoff timing, retry budget — owned by Cross-Cutting Reliability.
- ❌ Circuit breaker state machine — owned by Cross-Cutting Reliability.

Lifecycle's boot retries (e.g., DB connection retry on transient failure) follow the Reliability primitive's contract; never custom retry loops.

### 5.12 Notification eligibility / display

- ❌ Notification decision (BL.decide_notification) — owned by Business Logic.
- ❌ Notification dispatch orchestration — owned by Services & Jobs.
- ❌ Notification display rendering (modal / tray balloon) — owned by UI.

Lifecycle starts the dispatcher in server / standalone; does NOT decide.

### 5.13 Import / export logic

- ❌ Import validation, atomic transaction boundary, generation guard, formula injection prevention — owned by BL + Services & Jobs + Database.
- ❌ Export file formatting (Excel, iCal) — owned by Services & Jobs.

Lifecycle starts the ImportApplicationService / ExportApplicationService; does NOT participate in import/export.

### 5.14 DR drill execution

- ❌ DR drill execution logic — owned by **Services & Jobs / MaintenanceService** per Manifest §4.14 (confirmed by Batch 16).

Lifecycle owns **wiring/start/stop of scheduled maintenance jobs** + **Task Scheduler entry registration**. Lifecycle does NOT execute the drill — execution body lives in MaintenanceService. Database owns backup/restore/checkpoint verification primitives (consumed by MaintenanceService). Logging owns verification reporting only (Logging future §24). Configuration owns DR drill settings + schedule. Standalone Task Scheduler entry-point script may invoke MaintenanceService directly as legitimate process boundary.

### 5.15 OS-platform-specific UI integration

- ❌ Windows tray icon rendering — owned by UI (per Manifest §4.16).
- ❌ macOS dock integration — TBD per UI future.
- ❌ Notification system integration — owned by UI / Services per Manifest §4.10 split.

Lifecycle owns tray shutdown contract (when tray.stop() runs); does NOT render.

### 5.16 Locale / i18n

- ❌ Translation catalogs, locale switching — owned by UI / Configuration per Manifest §4.7.

Lifecycle's diagnostic logs are emitted in English; user-visible messages are translated by UI.

---

## 6. Ownership Matrix

> **Per Architecture Rules §6 + Manifest §2 (Single-Owner Rule):** This matrix enforces single-owner for every shared invariant. Where Manifest §4 documents a split, the matrix shows both owners with clear partition — no shared invariant without a named owner per partition.

### 6.1 Per-concern ownership

| Concern | Final owner | Lifecycle role | Not owned by Lifecycle | Acceptance criteria |
|---------|-------------|----------------|------------------------|---------------------|
| **Role resolution** | **Configuration & Identity** (per Manifest §5 row "3-role schema R4-13") | Reads typed `RoleProfile` view at boot; dispatches to role-specific composition function | Role storage, profile validation | Static check: `RoleProfile.role` consumed via Configuration view; no inline role parsing in Lifecycle |
| **Config loading** | **Configuration & Identity** | Invokes `ConfigStore.load()` at Phase 2; reads typed views | Config schema, generation counter, file format | Static check: zero `app_config.json` raw reads in Lifecycle |
| **Secret loading** | **Configuration & Identity (SecretProvider)** | Invokes SecretProvider at Phase 2 / 5; consumes typed secret views | Secret persistence, encryption, salt generation | Static check: zero `secret_store` raw reads in Lifecycle; zero plaintext secrets in Lifecycle code |
| **Logging bootstrap** | **Logging & Diagnostics** (per Logging future §17.4) | Invokes `LoggingBootstrap.start()` at Phase 1 (minimal) and Phase 3 (full); invokes `.stop()` at shutdown LAST | Log schema, redaction, sinks, structured adapter | Test: bootstrap.start() invoked at Phase 1 + 3; stop() invoked LAST in shutdown |
| **Database startup** | **Database** (per Database future) | Invokes `DatabaseEngine.start(config)` at Phase 5 in server / standalone; never in client | Schema, migrations, connection pool, transactions | Static check: zero `database.X(...)` direct calls outside Lifecycle's boot dispatcher in server / standalone; zero in client |
| **Schema guard** | **Database** | Invokes Database's `verify_schema_compatibility()` at Phase 5 | Schema definition, migration tool execution | Test: schema mismatch → fatal startup; recovery flow per §15.6 |
| **Eventing startup** | **Cross-Cutting Primitives** | Invokes `EventingPrimitive.start()` at Phase 4 | Pub/sub mechanism, main-thread marshaller, event_id | Test: Eventing started before any Service that publishes/subscribes |
| **Reliability startup** | **Cross-Cutting Primitives** | Invokes `ReliabilityPrimitive.start()` at Phase 4 | Retry / breaker / timeout state machines | Test: Reliability started before any Service that uses it |
| **Services composition** | **Services & Jobs** (per Services future §6) | Constructs Application Service instances with injected dependencies at Phase 6 | Use-case orchestration, post-commit events, dead-letter logic | Static check: Application Services constructed via DI in `compose_*()` only |
| **Scheduler startup** | **Services & Jobs** | Invokes `SchedulerPort.start()` at Phase 8 in server / standalone only | Job definitions, cadence, overlap policy, daily reset state machine | Static check: scheduler.start() never invoked in client mode; test verifies |
| **Communication server startup** | **Communication** (per Communication future) | Invokes `CommunicationServer.start(config, services)` at Phase 7 in server / standalone (where applicable) | HTTP routes, SSE producer, auth, TLS handshake | Static check: server route registration zero in Lifecycle; CommunicationServer.start() invoked |
| **Communication client startup** | **Communication** | Invokes `CommunicationClient.start(config)` at Phase 7 in client mode | ApiClient internals, EventStreamClient, retry policy | Static check: client mode invokes ApiClient + EventStreamClient via Communication entrypoint |
| **UI startup** | **UI** (per UI future §10.5) | Invokes `compose_ui(handle, gateway)` at Phase 7 in client / standalone; never in server | Window rendering, widget layout, dialog wiring | Static check: server entrypoint zero PyQt imports; client / standalone invokes compose_ui |
| **First-run wizard timing** | **Lifecycle** (timing) + **UI** (presentation) + **Configuration** (persistence) | Detects missing config at Phase 2; invokes UI wizard; persists outcome | Wizard rendering, persistence storage | Test: first-run triggered when config missing; user cancel → safe default per §12.6 |
| **Health / readiness state setter** | **Logging** (model + InitState — per Manifest §4.13 split) | Invokes `InitState.set(...)` per phase transitions; readiness false→true at Phase 9 | Health response payload schema, /health endpoint exposure | Test: F-044 atomic init_error preserved; R6-13 init_error → 503 preserved |
| **Shutdown / drain** | **Lifecycle** (orchestration) + **Services & Jobs** (G-10 stop ordering — Manifest §5) + **Communication** (R5-6 graceful drain — Manifest §5) | Invokes per-component `stop()` in reverse order; bounded drain | Per-component shutdown semantics | Test: 13-step shutdown invariants preserved; bounded drain; no force-kill |
| **Fatal startup failure** | **Lifecycle** (dispatch) + **Logging** (record) | Catches typed startup exceptions; invokes OS-native fatal handler if Logging not yet up; `init_error` setter; rollback partial init | Logging emit, OS dialog rendering | Test: `LoggingSetupError` → MessageBoxW + sys.exit(1); `ConfigurationCorruptError` → fatal handler |
| **Windows Service / console / desktop mode** | **Lifecycle** (per §25) | Defines per-role process shape | Specific OS service framework chosen | Open question §31 — final packaging |
| **Compatibility shims** | **Lifecycle** (lifecycle + removal gates) | Owns shim start / stop; CI enforces no new code depends | Specific shim's internal logic (defined in originating layer) | Static check per §24 + §29 |
| **Single-instance / server PID lock** | **Lifecycle** (per Manifest §5 row "single-instance lifecycle") | Owns msvcrt.locking / cross-platform lock; show-signal IPC; stale-lock takeover | OS-specific lock primitive details | Test: F-06 + MAIN-04 + MAIN-13 + MAIN-01 preserved |
| **Operational UI / tray** | **UI** (per Manifest §4.16) + **Lifecycle** (shutdown contract) | Invokes `tray.stop()` at shutdown Phase; does NOT render | Tray icon, menu, balloon | Static check: server can boot without tray; tray as separate concern in client / standalone |
| **OS startup integration** | **Lifecycle** (OS integration) + **Configuration** (preference) + **UI** (toggle) — Manifest §4.4 | Reads preference; applies/un-applies registry entries on `settings.changed` event | Preference storage, UI toggle rendering | Test: registry entry created when preference enabled; removed when disabled |
| **DIAG-HTTPS tracer installation** | **Lifecycle** (process-wide hook) + **Communication** (ApiClient hook) — Manifest §4.15 | Invokes Logging's `HttpsTraceLogger.log_violation` from monkey-patch | Tracer semantics + cleanup condition (Logging owned) | Static check: single sentinel; Logging contract invoked |
| **DR drill execution** | **Services & Jobs / MaintenanceService** (per Manifest §4.14 — confirmed by Batch 16) | Lifecycle owns ONLY wiring/start/stop of scheduled maintenance jobs + Task Scheduler entry registration | Drill execution mechanics, orchestration, scheduling integration, result classification | Test: Lifecycle starts MaintenanceService; does not execute drill itself |
| **Daily reset orchestration** | **Services & Jobs** (moved from current `main.py`) | Starts scheduler in server / standalone; never owns reset state machine | Reset state machine, backoff, give-up sentinel, drain | Static check: zero `_daily_reset` orchestration code in Lifecycle |
| **Signal handling** | **Lifecycle** | Registers SIGINT / SIGTERM / SIGBREAK; sets shutdown flag; F-018 bridge in client / standalone | OS signal mechanics | Test: signal → shutdown flag → main thread drain; F-018 preserved |
| **excepthook installer** | **Logging** (per Logging future §15) | Invokes `ExcepthookInstaller.install_module_stage()` at Phase 0 + `install_main_stage()` after Phase 3 | Excepthook handler logic, classifier, diagnostic_id assignment | Static check: zero direct `sys.excepthook = ...` outside Logging adapter |
| **Sentry / external reporting init** | **Logging** (per Logging future §16) | Invokes `SentryAdapter.initialize()` at Phase 3 | SDK init, scrubber, salt | Static check: zero `sentry_sdk.init(...)` outside Logging adapter |

### 6.2 Cross-layer invariants Lifecycle participates in

Per Manifest §5:

| Manifest invariant | Lifecycle's participation |
|---------------------|---------------------------|
| **single-instance lifecycle** | Lifecycle owns lock + show-signal IPC + stale-lock takeover (§26) |
| **graceful shutdown** | Lifecycle orchestrates 13-step shutdown; Services owns G-10 stop ordering; Communication owns R5-6 drain (§22) |
| **logging fail-loud** | Lifecycle invokes `LoggingBootstrap.start()`; on `LoggingSetupError`, invokes OS fatal handler + `sys.exit(1)` (§13.5) |
| **Sentry early init** | Lifecycle invokes Sentry init at Phase 3 after Configuration (R9-4 preserved); pre-Phase-3 fatal failures use minimal logging (§13.4) |
| **Recovery before init** | Lifecycle invokes Database recovery flow before `database.initialize()` in server / standalone (§15.4) |
| **F-12 main-thread daily reset** | Daily reset moves to Services & Jobs; Lifecycle starts scheduler only (§3.2.5) |
| **R5-4 heartbeat** | Scheduler / Communication; Lifecycle starts both (§4.3) |
| **R5-5 server clock sanity** | Lifecycle invokes Configuration's clock sanity check before scheduler.start in server / standalone (§20.4) |
| **R5-6 graceful drain** | Communication's `CommunicationServer.stop()` performs drain; Lifecycle invokes (§22.4) |
| **R6-13 DB init error visibility** | Lifecycle catches `DatabaseUnavailableError` at Phase 5; sets `InitState.set('db init error: ...')`; Logging's HealthAssessor reports (§15.7 + §21.5) |
| **R9-4 fail loud invalid role** | Lifecycle catches `RoleResolutionError` at Phase 2; fatal handler + `sys.exit(1)` (§12.6) |
| **G-10 import slot stop ordering** | Lifecycle invokes Services & Jobs `WorkerPool.stop(timeout=10s)` BEFORE Database close (§22.6) |
| **SRV-08 cleanup ordering** | Lifecycle invokes Communication's server `stop()` which performs drain → unsubscribe → release; Lifecycle does NOT participate in internal ordering (§22.4) |
| **F-046 unsubscribe before release** | Communication's `stop()` invariant; Lifecycle invokes (§22.4) |
| **MAIN-13 atexit** | Lifecycle registers atexit lock-release at Phase 0 (§22.10) |
| **F-018 Python signal bridge** | Lifecycle constructs the 500 ms QTimer in client / standalone composition (§22.1) |
| **MAIN-04 stale-lock takeover** | Lifecycle's lock-acquire path (§26.4) |
| **MAIN-15 QTimer parent** | Lifecycle's UI shutdown invocation parents timers to root (§22.7) |
| **MAIN-16 role change detection** | Lifecycle detects role change via Configuration's `settings.changed` event; prompts restart per §12.10 |

### 6.3 Single-owner enforcement

Per Manifest §2:
- Each row in §6.1 has exactly **one** Final Owner.
- Where Manifest §4 documented a split (§4.4 OS startup, §4.13 readiness, §4.16 tray), the matrix shows both owners with clear partition.
- All Manifest §4 entries are now confirmed (18/18 confirmed post-Batch 16/16.1). §4.14 DR drill = Services & Jobs / MaintenanceService.
- Lifecycle never claims authority over rows assigned to other layers; it holds **orchestration timing** authority only.

### 6.4 Acceptance for ownership matrix

- [ ] Per row: a static check or test that proves the boundary.
- [ ] Per cross-layer invariant: a Manifest §5 reference present in the implementation blueprint.
- [ ] No row has shared ownership without an explicit partition.
- [ ] Open rows (§6.1 DR drill, single-instance cross-platform) cite §31 open question.

---

## 7. Dependency Direction / Startup Graph

> **هذا قِسم إِلزامي.** Per Architecture Rules §2.1 + §2.3 (vertical chain + horizontal foundations + Lifecycle/Logging cross-cutting): the dependency graph determines startup order. Lifecycle is the consumer of every other layer's bootstrap contract; no layer depends on Lifecycle internals.

### 7.1 Dependency direction principles

1. **Configuration must be available before role-specific components.** Database / Communication / Services / UI all consume typed Configuration views.
2. **Minimal fatal logging may start before full Configuration**, but full Logging consumes Configuration (per Logging future §17.4).
3. **Database starts only in server / standalone.** Client mode never connects to PostgreSQL (per Communication §6.1 + UI §6.1).
4. **Communication server starts only after Application Services are constructible** (per Services & Jobs §6 + Communication future).
5. **Communication client starts only in client mode.**
6. **UI starts only in client / standalone.** Server mode boots without UI.
7. **Scheduler / server jobs start only in server / standalone where allowed** (per Services & Jobs).
8. **Eventing / Reliability primitives start before any Service that publishes / consumes them** (per Cross-Cutting Primitives §5).
9. **Readiness is FALSE until critical components are ready.**
10. **Shutdown reverses startup order.**

### 7.2 Startup graph (target)

```
[Process Entry]
  ↓
[Phase 0: Minimal Runtime Guard]
  • CLI/env parse
  • Frozen-build detection
  • Working directory set
  • Single-instance lock (msvcrt.locking)
  • atexit lock-release registered (MAIN-13)
  • Module-stage excepthook installed (Logging contract)
  ↓
[Phase 1: Minimal Logging]
  • LoggingBootstrap.start_minimal()
    — fallback stderr + minimal file sink
    — fail-loud on LoggingSetupError
    — fatal handler dispatch (OS-native MessageBoxW)
  • Pre-Configuration startup failures captured here
  ↓
[Phase 2: Configuration / RoleProfile / Secrets]
  • ConfigStore.load() — typed views
  • RoleProfile.role resolved
  • SecretProvider.load() — typed secret views
  • If config missing → first-run wizard trigger (UI presents in client/standalone; server has explicit pre-config init in pre-deployment per §12)
  • Validation: corrupt config → ConfigurationCorruptError → fatal
  • Validation: invalid role → RoleResolutionError → fatal (R9-4)
  ↓
[Phase 3: Full Logging / Diagnostics]
  • LoggingBootstrap.upgrade(config) — full structured JSONL sinks per Logging future §17
  • InitState adapter constructed (atomic init_error per F-044)
  • ExcepthookInstaller.install_main_stage() — full handler with classifier + diagnostic_id + Sentry forwarding
  • SentryAdapter.initialize() if enabled (R9-4 — early init)
  • DiagnosticCollector registry populated
  • HttpsTraceLogger installation hook (process-wide; Manifest §4.15)
  ↓
[Phase 4: Cross-Cutting Primitives]
  • EventingPrimitive.start() — pub/sub + main-thread marshaller (in client/standalone)
  • ReliabilityPrimitive.start() — retry + circuit breaker registries
  • CorrelationContext provider attached
  ↓
[Phase 5: Role-Specific Infrastructure]
  • SERVER / STANDALONE:
    — Recovery flow check: DB empty + backup present → restore offer
    — DatabaseEngine.start(config) — connection pool + schema guard + WAL mode
    — DB ready → InitState.set(None)
    — DB failed → InitState.set('db init error: ...') → 503 on /health (R6-13)
    — File storage paths (LOCALAPPDATA / shared SMB per F-012) verified
    — TLS cert pinning verified (server) / cert fingerprint loaded (client)
  • CLIENT:
    — ApiClient.configure(server_url, token, cert_fingerprint, ...)
    — Server health probe (5 s timeout; version match check)
    — On server unreachable: fatal + sys.exit(1) per current behavior; future MAY allow degraded mode
  ↓
[Phase 6: Services / Application Composition]
  • SERVER / STANDALONE:
    — Repositories constructed with DatabaseEngine
    — BL contracts (pure deterministic; no init)
    — Application Services constructed: CaseApplicationService, ImportApplicationService, ExportApplicationService, NotificationCycleService, MaintenanceService, DeadLetterService, UploadStagingService
    — NotificationDispatcher port wired (per Services & Jobs §9)
    — WorkerPool constructed
    — JobRegistry populated (job definitions registered by Services & Jobs)
  • CLIENT: skipped (Application Services run server-side)
  ↓
[Phase 7: Communication / UI Startup]
  • SERVER:
    — CommunicationServer.start(config, services) — HTTP + SSE + auth + TLS
    — F-26 plaintext refusal: non-loopback bind without cert → fatal
    — F-002 startup validation: server bound + ready within 5 s
    — LAN discovery responder started
  • CLIENT:
    — EventStreamClient.start() — SSE subscription
    — server_watchdog started (defensive; may retire post-migration)
    — UiServiceGateway constructed (ClientGateway concrete)
    — UI compose_ui(handle, gateway) — MainWindow shown
  • STANDALONE:
    — UiServiceGateway constructed (StandaloneGateway concrete)
    — UI compose_ui(handle, gateway) — MainWindow shown
  ↓
[Phase 8: Jobs / Scheduler / Background Loops]
  • SERVER / STANDALONE:
    — R5-5 server clock sanity check
    — SchedulerPort.start() — registered jobs begin scheduling
    — Daily reset job (per Services & Jobs) starts ticking
    — Backup / cleanup / dead-letter retry jobs registered
  • CLIENT: skipped (no scheduler in client)
  ↓
[Phase 9: Readiness TRUE]
  • InitState.read() returns (False, None) — no init error
  • All registered HealthChecks evaluate to OK / DEGRADED
  • Lifecycle sets readiness=true → /health returns 200
```

### 7.3 Forbidden cross-dependencies

Per Architecture Rules §3:
- ❌ Logging depending on Configuration during Phase 1 (minimal Logging is stderr + file with default LOGS_DIR fallback per Logging future §17.4).
- ❌ Database depending on Logging during Phase 5 (Database accepts injected logger; never imports `utils.logger`).
- ❌ Communication depending on UI in any phase.
- ❌ UI depending on Database directly (UI uses UiServiceGateway).
- ❌ Services depending on Communication routes (Services exposes Application Service surface; Communication binds to it).
- ❌ Lifecycle depending on Layer X internals (Lifecycle imports only typed bootstrap contracts).

### 7.4 Acceptance for dependency direction

- [ ] Static check: each phase's invocations match declared dependencies.
- [ ] Static check: server entrypoint imports zero PyQt modules (§29.4).
- [ ] Static check: client entrypoint imports zero `database.*` startup paths (§29.4).
- [ ] Test: phases invoked in order; out-of-order detected by `LifecycleHandle.start()` invariant check.
- [ ] Test: shutdown reverses start order via reverse-graph computation.

---

## 8. Boot Phases

> **هذا قِسم إِلزامي.** Per §7 graph: 10 phases ordered by dependency. Each phase has clear entry conditions, exit conditions, failure-handling policy, and acceptance criteria.

### 8.1 Phase 0 — Process entry / environment guard

**Entry condition**: process started by OS / supervisor / user.

**Actions**:
1. Parse CLI arguments (per `sys.argv`) — role override flags (e.g., `--role=server`), debug flags, working directory override.
2. Detect frozen build (`getattr(sys, 'frozen', False)` + `sys._MEIPASS` presence).
3. Resolve working directory + LOGS_DIR / DATA_DIR / BACKUPS_DIR per platform + frozen state (consume Configuration's path resolution contract).
4. Acquire single-instance lock (per §26): `msvcrt.locking(LK_NBLCK)` on `BASE_DIR/TrademarkMonitor.lock` (Windows; cross-platform pending §31).
5. Register atexit lock-release (MAIN-13).
6. Install module-stage excepthook (Logging future §15.6 — minimal handler that logs CRITICAL via stderr fallback before sinks up).
7. Detect restart loop (e.g., env var `TRADEM_LATE_WIZARD_RESTART_ENV` would indicate previous run failed; abort + fatal). **In target architecture this restart-loop guard is retired** with `_RemoteModule` removal per §24.

**Exit conditions**:
- Single-instance lock acquired OR second-instance show-signal sent + exit gracefully.
- atexit registered.
- Module-stage excepthook installed.

**Failure handling**:
- Lock acquire failure (lock held by alive PID) → write show-signal to existing instance + exit gracefully (no error).
- Lock acquire failure with stale PID → MAIN-04 takeover.
- Permission denied / OS error → MAIN-14 catch-any-exception → fatal handler dispatch via stderr (no Logging yet) + `sys.exit(1)`.
- DataDirectoryError → fatal handler dispatch + `sys.exit(1)` (F-002).

**Acceptance**:
- [ ] Lock acquired or second-instance window-bring-to-front works.
- [ ] Stale-lock takeover (MAIN-04) preserved.
- [ ] atexit handler fires on every `sys.exit()` path (MAIN-13).
- [ ] DataDirectoryError → native fatal dialog (Windows MessageBoxW; future cross-platform via `FatalHandler` Protocol).

### 8.2 Phase 1 — Minimal logging

**Entry condition**: Phase 0 complete; LOGS_DIR resolved.

**Actions**:
1. Invoke `LoggingBootstrap.start_minimal(logs_dir)` — Logging future §17.4 contract.
2. Minimal sinks: stderr + `app_jsonl` with default rotation policy (5 MB × 3).
3. RPC channel logger NOT yet attached (no Communication yet).
4. External Reporter (Sentry) NOT yet initialized (no Configuration yet).
5. Verify at-least-one-observable sink (LOG-INV-04).
6. Latch `_initialized` private state (MAIN-12 / Snake.md 7.18).

**Exit conditions**:
- At least one observable sink attached.
- Logger reachable via `LoggingBootstrap.get_logger(name)`.

**Failure handling**:
- LoggingSetupError → fatal handler dispatch (Windows MessageBoxW) + lock-release + `sys.exit(1)` (F-002 / F-003 + LOG-INV-03 + LOG-INV-11).
- Any other exception during minimal start → wrapped as LoggingSetupError + same handling.

**Acceptance**:
- [ ] LOG-INV-01 idempotent.
- [ ] LOG-INV-03 fail-loud preserved.
- [ ] LOG-INV-04 at-least-one-observable preserved.
- [ ] Pre-Configuration startup failures captured in `app_jsonl`.

### 8.3 Phase 2 — Configuration / RoleProfile / Secrets

**Entry condition**: Phase 1 complete; minimal Logging up.

**Actions**:
1. Invoke `ConfigStore.load()` per Configuration future §6.
2. Resolve `RoleProfile.role` (closed-list: 'server' / 'client' / 'standalone').
3. If config missing → first-run wizard trigger (per §12):
   - Server: pre-deployment configuration assumed; missing config → fatal (server has no UI to wizard).
   - Client / Standalone: invoke UI's first-run flow (per §12); persist outcome.
4. Invoke `SecretProvider.load()` for typed secret views.
5. Validate config:
   - Corrupt config → `ConfigurationCorruptError` → fatal.
   - Invalid role → `RoleResolutionError` → fatal (R9-4).
   - Missing required secret (e.g., server token in server mode) → typed startup error → fatal.
6. Cache typed views for downstream phases.

**Exit conditions**:
- `RoleProfile.role` resolved.
- Configuration views available for downstream consumption.
- Secrets loaded for current role.

**Failure handling**:
- ConfigurationCorruptError → CRITICAL log + InitState.set(redacted reason) + fatal handler + `sys.exit(1)` (MAIN-02).
- RoleResolutionError → CRITICAL log + fatal + `sys.exit(1)` (R9-4).
- First-run wizard cancelled by user → safe default per §12.6 (standalone fallback, MAIN-12 preserved).
- Late-wizard role change → in target, NO restart needed (Gateway pattern) — see §24.1.

**Acceptance**:
- [ ] R4-13 3-role schema enforced.
- [ ] MAIN-02 fail-closed on corrupt config preserved.
- [ ] R9-4 fail loud on invalid role preserved.
- [ ] MAIN-12 wizard cancel → standalone fallback preserved.

### 8.4 Phase 3 — Full Logging / Diagnostics

**Entry condition**: Phase 2 complete; Configuration loaded.

**Actions**:
1. Invoke `LoggingBootstrap.upgrade(logging_config)` — full sinks (`app_jsonl`, `rpc_jsonl`, `console_human` if applicable, `external_reporter` if opt-in) per Logging future §17.4.
2. Construct `InitState` adapter (atomic init_error per F-044).
3. Invoke `ExcepthookInstaller.install_main_stage()` — full handler with classifier + diagnostic_id + Sentry forwarding (Logging future §15.1).
4. Invoke `SentryAdapter.initialize()` if `error_reporting_enabled=true` AND `sentry_dsn` non-empty AND Redactor available (fail-closed per Logging future §16.13). R9-4 preserved (early init).
5. Populate `DiagnosticCollector` registry — per-layer collectors registered (Logging future §11.3).
6. Install `HttpsTraceLogger` process-wide hook via Logging contract (Manifest §4.15).
7. Mark Logging as fully bootstrapped.

**Exit conditions**:
- Full structured logger reachable.
- InitState constructed.
- Excepthook upgraded.
- Sentry initialized (if enabled).

**Failure handling**:
- Full Logging upgrade failure → log WARNING via minimal logger (already up) + continue (degraded but not fatal).
- Sentry init failure → `SentryInitOutcome.failed(...)` recorded; `_enabled=False`; continue.
- Excepthook install failure → log ERROR + continue (module-stage handler still active).

**Acceptance**:
- [ ] LoggingBootstrap fully up.
- [ ] InitState atomic preserved (F-044).
- [ ] R9-4 Sentry early init preserved.
- [ ] HttpsTraceLogger installed (Manifest §4.15).

### 8.5 Phase 4 — Cross-cutting primitives

**Entry condition**: Phase 3 complete; full Logging up.

**Actions**:
1. Invoke `EventingPrimitive.start()` per Cross-Cutting Primitives §5.
   - In client / standalone: main-thread marshaller wired to Qt event loop (per Cross-Cutting §5.5).
   - In server: marshaller wired to event loop / thread executor (no Qt).
2. Invoke `ReliabilityPrimitive.start()` per Cross-Cutting §11.
   - Retry policies registered (per-operation).
   - Circuit breaker state machines initialized.
   - Timeout enforcement attached.
3. Construct `CorrelationProvider` (Logging future §9.4 boundary adapter).

**Exit conditions**:
- EventPublisher / EventSubscriber factories available.
- Reliability primitives available for Service injection.
- CorrelationContext provider attached.

**Failure handling**:
- Eventing start failure → CRITICAL log + InitState.set + fatal (Eventing is foundational).
- Reliability start failure → CRITICAL log + fatal.

**Acceptance**:
- [ ] Eventing primitive started before any Service that publishes / subscribes.
- [ ] Reliability primitive started before any Service that uses retry / breaker.
- [ ] Main-thread marshaller wired correctly per role.

### 8.6 Phase 5 — Role-specific infrastructure

**Entry condition**: Phase 4 complete.

**Actions** per role:

#### Server / Standalone
1. Recovery flow check (per §15.4): if DB empty + backup present → restore offer (UI in standalone; CLI prompt in server pre-deployment).
2. Invoke `DatabaseEngine.start(database_config)` per Database future.
3. On success: `InitState.set(None)`.
4. On failure: `InitState.set('db init error: <redacted>')` → R6-13 → 503 on /health (server) or fatal (standalone where UI cannot proceed).
5. Verify shared file paths (F-012 SMB invariant in server / standalone).
6. Verify TLS cert (server only): cert files exist, fingerprint matches stored (cert pinning).

#### Client
1. Construct ApiClient (Communication future §10) with: server URL, token, cert_fingerprint.
2. Health probe with 5 s timeout + version match check.
3. On server unreachable / version mismatch / cert mismatch → fatal + `sys.exit(1)`.

**Exit conditions**:
- Server / standalone: DB pool open, recovery resolved, TLS cert valid.
- Client: ApiClient configured, server reachable, version matches.

**Failure handling**:
- Server DB unavailable → InitState.set + readiness=false; server CAN bind (subsequent requests get 503); operator can retry or reconfigure.
- Standalone DB unavailable → fatal (UI cannot proceed without DB).
- Client server unreachable → fatal + `sys.exit(1)` per current behavior; future MAY allow degraded read-only mode (open question §31).
- Client cert mismatch → CertificateMismatchError → fatal + UI shows fail-closed dialog (per UI §19.6).

**Acceptance**:
- [ ] Recovery-before-init preserved.
- [ ] R6-13 init_error → 503 preserved.
- [ ] F-012 SMB invariant preserved.
- [ ] F-26 plaintext refusal preserved (server).
- [ ] SRV-TLS-RACE actual_bind_host preserved (server).

### 8.7 Phase 6 — Services / Application composition

**Entry condition**: Phase 5 complete (server / standalone) OR Phase 5 complete (client — no DB).

**Actions** (server / standalone only; client skips):
1. Construct Repositories with `DatabaseEngine`.
2. Construct BL contracts (pure deterministic; no init needed).
3. Construct Application Services with injected Repository + BL + Eventing + Reliability:
   - `CaseApplicationService`.
   - `ImportApplicationService`.
   - `ExportApplicationService`.
   - `NotificationCycleService`.
   - `MaintenanceService`.
   - `DeadLetterService`.
   - `UploadStagingService`.
   - `HistoryQueryService`.
   - `StatusApplicationService`.
   - `SettingsApplicationService`.
4. Construct `NotificationDispatcher` port (Services & Jobs §9).
5. Construct `WorkerPool` (Services & Jobs §22).
6. Populate `JobRegistry` with registered job definitions.

**Exit conditions**:
- Application Services constructed and ready to invoke.
- WorkerPool ready (not yet processing jobs).

**Failure handling**:
- Service construction failure → CRITICAL log + rollback (close DB pool) + fatal.

**Acceptance**:
- [ ] Application Services constructed via DI; no globals.
- [ ] WorkerPool ready before scheduler starts.
- [ ] Client mode skips this phase entirely.

### 8.8 Phase 7 — Communication / UI startup

**Entry condition**: Phase 6 complete.

**Actions** per role:

#### Server
1. Invoke `CommunicationServer.start(config, application_services)` per Communication future.
2. Communication binds HTTP/SSE port; F-002 startup validation (5 s wait + worker_exc check).
3. F-26 plaintext refusal: non-loopback host without cert → fatal (already verified Phase 5; Communication enforces too).
4. SRV-TLS-RACE: actual_bind_host explicit (already resolved Phase 5).
5. On port bind failure → `PortBindFailureError` → fatal.
6. LAN discovery responder started (Communication owns).

#### Client
1. Invoke `EventStreamClient.start()` per Communication future §19.
2. server_watchdog started (defensive; compatibility shim per §24).
3. Construct `UiServiceGateway` with `ClientGateway` concrete (per UI future §7.2).
4. Invoke UI's `compose_ui(handle, gateway, identity_context_factory)` per UI future §10.5.
5. UI constructs and shows MainWindow.

#### Standalone
1. Construct `UiServiceGateway` with `StandaloneGateway` concrete (per UI future §7.3).
2. Invoke UI's `compose_ui(handle, gateway, identity_context_factory)`.
3. UI constructs and shows MainWindow.
4. (No Communication server; UI calls Application Services directly via Gateway.)

**Exit conditions**:
- Server: HTTP/SSE serving (returns 503 until Phase 9).
- Client: ApiClient + EventStreamClient + UI showing MainWindow.
- Standalone: UI showing MainWindow.

**Failure handling**:
- Server port bind failure → fatal + InitState.set + rollback.
- Client UI start failure → fatal + sys.exit(1).
- Client EventStreamClient fail → degrade gracefully (per Communication future §15 — full_resync on reconnect).

**Acceptance**:
- [ ] Server bound and serving 503 until Phase 9.
- [ ] Client UI MainWindow visible.
- [ ] Standalone UI MainWindow visible.
- [ ] Server zero PyQt imports at runtime.

### 8.9 Phase 8 — Jobs / scheduler / background loops

**Entry condition**: Phase 7 complete; Application Services + Communication ready.

**Actions** (server / standalone only):
1. R5-5 server clock sanity check (per Configuration's clock-sanity contract).
2. Invoke `SchedulerPort.start()` per Services & Jobs.
3. Registered jobs begin scheduling:
   - Daily reset job (replaces current `main.py:1077-1196` orchestration; per Services & Jobs).
   - Notification cycle job.
   - Backup creation job.
   - Cleanup / retention purge.
   - Dead-letter retry.

**Exit conditions**:
- Scheduler running.
- Job registry active.

**Failure handling**:
- Scheduler start failure → CRITICAL log + InitState.set + readiness=false (server can degrade; standalone may fatal — TBD per Services & Jobs).
- R5-5 clock sanity failure → fatal (per current behavior).

**Acceptance**:
- [ ] R5-5 server clock sanity preserved.
- [ ] Scheduler started in server / standalone only; never in client.

### 8.10 Phase 9 — Readiness TRUE

**Entry condition**: Phases 0–8 complete.

**Actions**:
1. Verify InitState.read() == (False, None).
2. Run all registered HealthChecks; verify overall not UNHEALTHY.
3. Set Lifecycle readiness=true.
4. Logging's `HealthAssessor` reports OK (via /health route in server).
5. Server: HTTP `/health` returns 200; clients can connect.
6. Client: UI ready to accept user actions.
7. Standalone: UI ready.

**Exit conditions**:
- Readiness=true.
- /health returns 200.

**Failure handling**:
- Any HealthCheck UNHEALTHY → readiness stays false; /health returns 503; investigate.

**Acceptance**:
- [ ] /health returns 200 only after all phases complete.
- [ ] InitState atomic read preserved (F-044).

### 8.11 Phase ordering enforcement

Per §28: `LifecycleHandle.start()` validates phase invocation order via the declared `LifecycleComponent.start_dependencies` topology. Out-of-order invocation → CRITICAL log + abort.

### 8.12 Acceptance for boot phases

- [ ] Each phase's actions documented in implementation blueprint.
- [ ] Each phase's failure handling tested.
- [ ] Phase order enforced via component dependency declarations.
- [ ] Per-role phase subset (client skips Phase 5 server-side / Phase 6 / Phase 8).

### 8.13 Crosswalk: current `main.py` 21-step boot → future Phase mapping (F-031 reconciliation)

> **Cross-reference**: per F-031 (audit cross-reference §F-031 + audit_summary §B1) — the row-by-row mapping from the current 21-step `main.py` boot sequence (per `current/02_main_entry_point.md` §3) to the 10-Phase future model lives in **Blueprint §29.5** ("Crosswalk: current `main.py` 21-step boot → future Phase mapping"). Architecture §8 declares the 10 phases; Blueprint §29.5 documents the per-step mapping + Q1–Q5 caveats + reverse-mapping check.
>
> **Why this lives in Blueprint, not Architecture**: the per-step mapping is implementation-level migration sequencing (Component-level decisions about when each current code block lands in the future Phase model). Architecture §8 stays at the Phase level; Blueprint §29.5 details the migration translation.
>
> **Acceptance**: see Blueprint §29.5.3.

---

## 9. Server Mode Architecture

> **هذا قِسم إِلزامي. Server is headless by default.** Per Manifest §6 + §5 row "logging fail-loud" / "graceful shutdown" + §4.13 readiness setter.

### 9.1 Server invariants

- Server runs **headless** by default. No MainWindow. No PyQt dependency required for correctness. No tray dependency. No QMessageBox. No `_RemoteModule`. No `sys.modules` mutation.
- Server is the **single owner** of Database runtime in distributed deployment.
- Server is the **single owner** of Application Services that mutate state.
- Server is the **single owner** of scheduler / WorkerPool / dead-letter retry.
- Server is the **single owner** of Communication HTTP/SSE endpoint exposure.
- Server publishes events to clients via Communication / Eventing (per Cross-Cutting + Communication §14).
- Server exposes `/health`, `/ready`, `/metrics`, `/diagnostic` endpoints (Communication owns routes; Logging owns payloads per Manifest §4.13).

### 9.2 Server entrypoint

```
# main_server.py (target — name TBD per implementation blueprint)

def main():
    config = LoggingBootstrapConfig.for_server()
    handle = compose_server(config)
    try:
        handle.start()
    except StartupError as e:
        # Server has no UI; fatal handler logs CRITICAL + exits.
        sys.exit(handle.exit_code_for_error(e))
    handle.wait_for_shutdown_signal()  # SIGINT / SIGTERM / SIGBREAK
    handle.stop()
    sys.exit(handle.exit_code_for_shutdown())

if __name__ == '__main__':
    main()
```

The entrypoint:
- Imports zero PyQt modules (CI-enforced per §29.4).
- Imports zero UI modules.
- Imports `compose_server()` from a shared composition module.

### 9.3 Server boot sequence

Per §8 phases, server-applicable subset:
1. **Phase 0**: Process entry; single-instance lock (server PID lock per §26.6); atexit; module-stage excepthook.
2. **Phase 1**: Minimal logging.
3. **Phase 2**: Configuration loaded; role validated as 'server'; secrets loaded (server token, cert paths).
4. **Phase 3**: Full Logging; InitState; full excepthook; SentryAdapter.initialize() if enabled; HttpsTraceLogger installed.
5. **Phase 4**: Eventing + Reliability primitives.
6. **Phase 5**: Recovery flow check + DatabaseEngine.start + TLS cert verification + F-012 SMB.
7. **Phase 6**: Repositories + BL + Application Services + WorkerPool + JobRegistry.
8. **Phase 7**: CommunicationServer.start (HTTP + SSE + auth + TLS); F-002 5 s startup validation; LAN discovery responder.
9. **Phase 8**: R5-5 clock sanity + SchedulerPort.start + jobs registered.
10. **Phase 9**: Readiness=true; /health returns 200.

### 9.4 No daemon-thread uvicorn (target architecture)

**Decision (final)**: Server runs as an **independent OS process** (Windows Service, console process under supervisor, or systemd service on Linux per future cross-platform §31). Server does NOT run as a uvicorn thread inside a desktop UI process.

**Rationale**:
- Current `server/launcher.py:687-703` launches uvicorn inside a `daemon=True` Python thread inside `main.py`'s desktop process. This violates "server is headless" because the same process renders UI.
- Daemon-thread uvicorn cannot be killed cleanly; LCH-02 thread join check exists because the thread may zombie.
- Distinct PID lock + Communication ownership of route exposure require a separate process.

**Migration**: Compatibility shim per §24.4 — daemon-thread launch retired; standalone-mode in-process server replaced by direct StandaloneGateway (no HTTP loopback required); distributed server runs as separate process.

**Rejected alternatives**:
- ❌ Keep daemon-thread for "convenience" — violates headless invariant.
- ❌ Multi-threaded uvicorn inside desktop process — same coupling.

### 9.5 Optional operational UI on server

Per Manifest §4.16 + this §2.15:
- Server MAY have an **optional operational UI / tray** (status icon, log tail, server health summary).
- This UI is a **separate concern**: implemented as a separate process (e.g., admin desktop app) that connects to the server via approved Communication routes.
- The server core MUST boot and serve correctly without this UI.
- Scheduling / job management / orchestration MUST NOT depend on the operational UI being present.

### 9.6 Server shutdown sequence

Per §22:
1. Receive SIGINT / SIGTERM.
2. Set readiness=false.
3. Communication server stops accepting new requests (R5-6 graceful drain).
4. Drain in-flight requests (bounded; default 30 s).
5. Stop scheduler (Services & Jobs `SchedulerPort.stop`); WorkerPool drain (G-10; default 10 s for import worker; CancelToken cooperative).
6. Communication server force-exit if drain timeout exceeded; LAN discovery responder stopped.
7. Database close pool AFTER workers drained (G-10).
8. SRV-08 cleanup ordering: drain → unsubscribe (F-046) → close → release.
9. Flush logs + External Reporter LAST.
10. Release server PID lock (LCH-03 WARNING on failure).
11. Exit with appropriate code.

### 9.7 Server-only components

- DatabaseEngine.
- Application Services.
- WorkerPool.
- SchedulerPort + JobRegistry.
- CommunicationServer (HTTP + SSE).
- LAN discovery responder.
- TLS cert / cert pinning (server side).
- DR drill executor — **NOT a Lifecycle responsibility**. DR drill execution = Services & Jobs / MaintenanceService per Manifest §4.14 (confirmed Batch 16). Lifecycle owns ONLY wiring/start/stop of scheduled maintenance jobs.

### 9.8 Server forbidden imports

- ❌ `from PyQt6 import ...` anywhere in `main_server.py` or `compose_server()` import graph.
- ❌ `from ui.windows import ...`.
- ❌ `from modules import tray`.
- ❌ `from modules.notifier import ...` (if notifier is UI-side; per Manifest §4.10).
- ❌ `_RemoteModule` import / instantiation.
- ❌ Direct `business_logic.X(...)` calls in composition (BL composed by Application Service).

### 9.9 Acceptance for server mode

- [ ] Server boots without PyQt installed (test: `pip uninstall PyQt6` then run `main_server.py` — boots successfully).
- [ ] Server `/health` returns 200 only after Phase 9 complete.
- [ ] Server `/health` returns 503 with reason if DB init fails (R6-13).
- [ ] Server F-002 startup validation preserved (5 s).
- [ ] Server F-26 plaintext refusal preserved.
- [ ] Server SRV-TLS-RACE actual_bind_host preserved.
- [ ] Server shutdown SRV-08 + R5-6 + LCH-02 + F-046 preserved.
- [ ] Server R5-5 clock sanity preserved.
- [ ] Static check: zero PyQt imports in server entrypoint + composition graph (§29.4).

---

## 10. Client Mode Architecture

> **Per Manifest §6 + UI future §6.1 + Communication future §6:** Client never starts Database; never holds DB credentials; never runs server-owned scheduler jobs.

### 10.1 Client invariants

- Client renders the **full desktop UI** (PyQt6).
- Client connects to a remote server via Communication's ApiClient (HTTP + SSE).
- Client **NEVER** starts Database runtime.
- Client **NEVER** holds DB credentials.
- Client **NEVER** runs scheduler jobs that mutate state.
- Client **NEVER** instantiates Application Services that mutate state directly (mutating ops go through ApiClient).
- Client UI consumes `UiServiceGateway` Protocol with `ClientGateway` concrete (per UI future §7.2).
- Client uses no `_RemoteModule` (eliminated per §24.1).

### 10.2 Client entrypoint

```
# main_client.py (target — name TBD per implementation blueprint)

def main():
    config = LoggingBootstrapConfig.for_client()
    handle = compose_client(config)
    try:
        handle.start()
    except StartupError as e:
        # Client has UI; fatal handler shows native dialog before sys.exit.
        handle.show_fatal_dialog(e)
        sys.exit(handle.exit_code_for_error(e))
    handle.wait_for_qt_exec()  # qt_app.exec()
    handle.stop()
    sys.exit(handle.exit_code_for_shutdown())

if __name__ == '__main__':
    main()
```

### 10.3 Client boot sequence

Per §8 phases, client-applicable subset:
1. **Phase 0**: Process entry; single-instance lock; atexit; module-stage excepthook; F-018 QTimer bridge prepared.
2. **Phase 1**: Minimal logging.
3. **Phase 2**: Configuration loaded; role validated as 'client'; secrets loaded (server URL, token, cert fingerprint); first-run wizard if config missing (per §12).
4. **Phase 3**: Full Logging; InitState; full excepthook; SentryAdapter.initialize().
5. **Phase 4**: Eventing + Reliability primitives; main-thread marshaller wired to Qt event loop.
6. **Phase 5 (client-specific)**: ApiClient.configure(server_url, token, fingerprint); health probe (5 s timeout + version match); on failure → fatal.
7. **Phase 6**: SKIPPED (no Application Services constructed locally).
8. **Phase 7**:
   - EventStreamClient.start() (SSE subscription).
   - server_watchdog started (defensive; compatibility shim §24.x).
   - UiServiceGateway constructed with ClientGateway.
   - UI compose_ui invoked; MainWindow shown.
9. **Phase 8**: SKIPPED (no scheduler).
10. **Phase 9**: Readiness=true; UI ready for user actions.

### 10.4 Local config / server URL / token / cert loading

Per Configuration future §6:
- `RoleProfile.role == 'client'`.
- `server_url`: stored per-machine in Configuration (read at Phase 2).
- `token`: stored encrypted via SecretProvider; loaded at Phase 2.
- `cert_fingerprint`: stored per-machine (cert pinning per Communication §11.5).
- Per-machine theme + UI preferences loaded by UI from Configuration.

### 10.5 ClientGateway construction

Per UI future §7.2 + §10.5:
```
client_gateway = ClientGateway(
    api_client=api_client,                       # Communication-owned
    event_stream_client=event_stream_client,     # Communication-owned
    local_event_subscriber=event_subscriber,     # Cross-Cutting Eventing
    progress_marshaller_factory=progress_marshaller_factory,
    config_store_view=config_store_view,         # Configuration view
)
```

UI consumes `client_gateway` only — never `api_client` or `event_stream_client` directly.

### 10.6 Server unavailable handling

Per §23.7 + UI §22:
- ApiClient health probe at Phase 5 fails → `CommunicationUnavailableError`.
- Lifecycle: CRITICAL log + InitState.set + shows fatal dialog "Server unreachable" + sys.exit(1).
- **Future option (§31)**: degraded read-only mode with cached state — open question.

### 10.7 Token expired

Per Communication §11:
- ApiClient detects 401 + refresh exhausted → `AuthenticationError`.
- During boot Phase 5: fatal + UI shows re-auth prompt → user re-pairs (which restarts client per §12.10) or sys.exit(1).
- During runtime: UI shows re-auth prompt (per UI §22.4); event stream loop stops.

### 10.8 Cert mismatch

Per Communication §11.5 + UI §19.6:
- ApiClient detects cert fingerprint mismatch → `CertificateMismatchError`.
- During boot: fatal-closed dialog "Server cert changed; verify trust" + sys.exit(1).
- NO auto-trust.
- User must verify with admin and re-pair via FirstRunDialog flow (§12).

### 10.9 Pairing required

Per Communication §22:
- If config missing OR pairing not yet completed: first-run wizard (per §12) presents pairing screen.
- User pastes invite URI / scans QR / enters server URL.
- Communication's `pair_with_server(invite_uri)` verifies HMAC + CRC + expiry + rate-limit + cert fingerprint.
- Configuration persists token + fingerprint via SecretProvider.

### 10.10 No offline writes initially

Per UI §19.16 + Communication §21.7:
- All mutations require server.
- Fail-closed for mutations when disconnected.
- UI displays clear "Offline; mutations disabled" indicator (UI §22.11).
- No mutation queue.

### 10.11 Client shutdown sequence

Per §22:
1. User triggers quit (window close → minimize-to-tray policy per UI; explicit Quit menu).
2. Confirm import-active dialog (preserved from current main.py:1518).
3. Set H-01 latch.
4. F-008 `api_client.signal_shutdown()`.
5. CF-1 `change_listener.stop(timeout=2.0)`.
6. Stop UI event subscriptions.
7. Stop QTimers (F-018 bridge, etc.).
8. Backup worker wait (F-021 + M-20).
9. UI shutdown: null window pre-cleanup (MAIN-10) + window.cleanup() + tray.stop() (TRY-01).
10. Flush logs.
11. Release single-instance lock.
12. qt_app.quit() + sys.exit(exit_code).

### 10.13 Client-only components

- ApiClient (Communication client).
- EventStreamClient (Communication SSE).
- UiServiceGateway with ClientGateway.
- UI MainWindow + screens.
- Tray (UI surface).
- F-018 bridge timer.

### 10.14 Client forbidden imports

- ❌ `database.X` startup imports (no DB connection).
- ❌ `services.scheduler.start()` (no scheduler).
- ❌ `services.maintenance.X` (server-only).
- ❌ `_RemoteModule` import / instantiation.
- ❌ Direct `BL.X(...)` calls.

### 10.15 Acceptance for client mode

- [ ] Client boots without DB credentials in environment.
- [ ] Test: `psql` connection attempted from client process — fails (DB driver not even imported).
- [ ] Test: Client boot Phase 5 health probe — server reachable + version match → continue; mismatch → fatal.
- [ ] Test: Client cert mismatch → fail-closed; no auto-trust.
- [ ] Test: Client mutation while disconnected → fail-closed; no offline queue.
- [ ] Test: F-008 + CF-1 client cleanup preserved on shutdown.
- [ ] Static check: client entrypoint + composition graph zero `database.*` startup imports.

---

## 11. Standalone Mode Architecture

> **Per UI future §6.2 + §11.x + Manifest §4.13 standalone preserves boundaries.** Standalone is the legacy single-process desktop app; same boundary contracts as distributed.

### 11.1 Standalone invariants

- Same boundary contracts as distributed (UI → UiServiceGateway → Application Services → Database).
- UI consumes `UiServiceGateway` with `StandaloneGateway` concrete (per UI future §7.3).
- Local Application Services run in-process.
- Local DatabaseEngine runs in-process.
- Local jobs run in-process via WorkerPool / SchedulerPort.
- NO Communication HTTP/SSE server (UI calls Application Services directly via Gateway).
- NO `_RemoteModule`, NO `sys.modules` mutation, NO UI → Repository direct imports.
- Same UI screen code path as distributed (Gateway swap; per UI future §6.4).

### 11.2 Standalone entrypoint

```
# main_standalone.py (target — name TBD per implementation blueprint)

def main():
    config = LoggingBootstrapConfig.for_standalone()
    handle = compose_standalone(config)
    try:
        handle.start()
    except StartupError as e:
        handle.show_fatal_dialog(e)
        sys.exit(handle.exit_code_for_error(e))
    handle.wait_for_qt_exec()
    handle.stop()
    sys.exit(handle.exit_code_for_shutdown())

if __name__ == '__main__':
    main()
```

### 11.3 Standalone boot sequence

Per §8 phases, standalone-applicable subset:
1. **Phase 0**: Process entry; single-instance lock; atexit; module-stage excepthook.
2. **Phase 1**: Minimal logging.
3. **Phase 2**: Configuration loaded; role validated as 'standalone'; secrets loaded; first-run wizard if config missing.
4. **Phase 3**: Full Logging; InitState; full excepthook; SentryAdapter.
5. **Phase 4**: Eventing + Reliability primitives; main-thread marshaller wired to Qt.
6. **Phase 5**: Recovery flow check + DatabaseEngine.start() + F-012 SMB validation (if shared paths used).
7. **Phase 6**: Repositories + BL + Application Services + WorkerPool + JobRegistry.
8. **Phase 7**:
   - UiServiceGateway constructed with StandaloneGateway concrete.
   - UI compose_ui invoked; MainWindow shown.
   - (No Communication server; no SSE.)
9. **Phase 8**: R5-5 clock sanity + SchedulerPort.start (local jobs only).
10. **Phase 9**: Readiness=true.

### 11.4 StandaloneGateway construction

Per UI future §7.3:
```
standalone_gateway = StandaloneGateway(
    case_application_service=case_app_service,
    case_query_service=case_query_service,
    import_application_service=import_app_service,
    export_application_service=export_app_service,
    notification_cycle_service=notification_cycle_service,
    notification_delivery_service=notification_delivery_service,
    maintenance_service=maintenance_service,
    dead_letter_service=dead_letter_service,
    upload_staging_service=upload_staging_service,
    history_query_service=history_query_service,
    status_application_service=status_application_service,
    settings_application_service=settings_application_service,
    job_status_service=job_status_service,
    local_event_subscriber=event_subscriber,
    progress_marshaller_factory=progress_marshaller_factory,
    connection_status=ConnectionStatusProvider.standalone(),
)
```

UI consumes `standalone_gateway` only — never Application Services directly.

### 11.5 Standalone is not excuse to break layering

- ❌ NO UI → DB direct imports.
- ❌ NO UI → BL direct imports (BL composed by Application Services).
- ❌ NO `_RemoteModule` for "convenience".
- ❌ NO scheduler shortcuts that bypass Application Services.

### 11.6 Standalone single-instance

- Same lock as client (per §26).
- Server PID lock (§26.6) NOT applicable (no server process).

### 11.7 Standalone shutdown sequence

Per §22:
1. User triggers quit.
2. Confirm import-active.
3. Set H-01 latch.
4. Stop UI event subscriptions.
5. Stop QTimers.
6. Backup worker wait.
7. UI shutdown: null window pre-cleanup + window.cleanup() + tray.stop().
8. Stop scheduler (G-10 import worker stop with timeout).
9. WorkerPool drain.
10. Database close pool AFTER workers drained.
11. Flush logs.
12. Release single-instance lock.
13. qt_app.quit() + sys.exit(exit_code).

### 11.8 Standalone-only components

- All server-side components (DatabaseEngine, Application Services, WorkerPool, SchedulerPort).
- All client-side UI components.
- StandaloneGateway.
- F-018 QTimer bridge.
- NO HTTP/SSE server.
- NO ApiClient.

### 11.9 Standalone forbidden imports

- ❌ UI files importing Repository / Database directly (UI future §29.1).
- ❌ UI files importing BL directly.
- ❌ `_RemoteModule` import.

### 11.10 Acceptance for standalone mode

- [ ] Test: standalone boot phases match server / client subset (no Communication server; UI present).
- [ ] Static check: UI imports zero Repository / database / BL modules.
- [ ] Test: same UI screen tests pass against StandaloneGateway as ClientGateway-with-fakes.
- [ ] Test: standalone scheduler runs local daily reset job; client mode never does.
- [ ] Test: F-018 + F-008 + CF-1 + G-10 preserved on shutdown.

---

## 12. Role Resolution / First-Run / Setup Architecture

> **Per Manifest §5 row "3-role schema R4-13" + §4.4 OS startup integration split + §4.16 tray + Communication future §22 pairing + UI future §18.** Role resolved by Configuration; first-run UI presented by UI; pairing transport by Communication; Lifecycle owns timing.

### 12.1 Role resolution sequence

Per §8 Phase 2:
1. Lifecycle invokes `ConfigStore.load()` per Configuration future §6.
2. If `RoleProfile.role` is present and valid (in closed-list 'server' / 'client' / 'standalone'): Lifecycle dispatches to corresponding composition function.
3. If `RoleProfile.role` is missing OR config file missing: Lifecycle determines first-run flow per §12.4.
4. If `RoleProfile.role` is invalid (not in closed-list): `RoleResolutionError` → fatal (R9-4).

### 12.2 Configuration owns role storage

Per Manifest §5 row "3-role schema R4-13":
- Role stored in Configuration's `app_config.json` under `role` field.
- Validated against closed-list at load time per Configuration future.
- Lifecycle reads typed `RoleProfile` view; never raw JSON.

### 12.3 No two-phase role detection in target

Current `main.py` has two-phase detection (module-load `_install_rpc_proxies_if_client` at lines 83-258 + main-level `_resolve_role()` at lines 339-546). This is driven by the `_RemoteModule` requirement that proxies be installed BEFORE UI imports.

**Target**: single role resolution at Phase 2. UiServiceGateway pattern eliminates the `_RemoteModule` requirement (per UI §7 + §24.1). Role can be resolved at one point because no module monkey-patching is needed.

### 12.4 First-run trigger

Per §8 Phase 2:
- **Server pre-deployment**: server config is provisioned by operator before first server run (CLI tool / installer / config file). Server has no UI to present a wizard. If config is missing in server mode → fatal + clear error message + sys.exit(1).
- **Client / Standalone**: missing config or `role=None` → invoke UI's first-run wizard (per UI §18).

### 12.5 First-run wizard timing (Lifecycle owns)

Per UI §18.10:
- Lifecycle invokes wizard only at Phase 2 if config missing.
- Wizard is modal; main composition pauses until result.
- UI returns typed `FirstRunResult`:
  - `(role='standalone', config=...)`: Lifecycle persists via Configuration; resumes Phase 2 with new config.
  - `(role='client', server_url=..., token=..., fingerprint=...)`: Lifecycle persists via Configuration + SecretProvider; resumes Phase 2.
  - `(role='server', config=...)`: typically not used in client/standalone process; if requested, instructs user to install / run server separately.
  - `Cancelled`: standalone fallback (MAIN-12 preserved); persist `role='standalone'` minimal config; resume Phase 2.

### 12.6 First-run cancellation

Per MAIN-12 preserved:
- User cancel → standalone fallback.
- Lifecycle persists minimal standalone config (no server URL / token).
- Boot continues as standalone.

### 12.7 Late-wizard role change handling (target: NO restart)

Per §3.2.2 + §24.1:
- **Current**: late-wizard role=client AFTER module-load proxies installed for standalone → MAIN-11 process restart with `TRADEM_LATE_WIZARD_RESTART_ENV` env loop guard.
- **Target**: Gateway pattern + no `sys.modules` monkey-patch eliminates the underlying issue. Wizard outcome is applied by reconfiguring components in place (or, for first-run, no components yet exist).
- **Migration**: MAIN-11 retired per §24.1.

### 12.8 Pairing / discovery integration

Per Communication §22:
- Communication owns pairing protocol (HMAC + CRC + expiry + rate-limit + cert pinning).
- UI presents pairing wizard step (per UI §18.5 + §19.8).
- Configuration persists token + fingerprint via SecretProvider.
- Lifecycle invokes Communication's `pair_with_server(invite_uri)` via Gateway (UI gateway delegates).

### 12.9 LAN discovery

Per Communication future:
- Server: LAN discovery responder started in Phase 7.
- Client: LAN discovery requester invoked from FirstRunDialog (UI gateway delegates).
- Lifecycle owns when responder starts/stops on server side; UI owns when requester runs on client side.

### 12.10 Role change after first run

Per MAIN-16 detection:
- If user re-opens FirstRunDialog (e.g., from Settings → Re-run Setup) and changes role:
  - Configuration's `settings.changed` event published.
  - Lifecycle subscribes; on `RoleProfile.role` change, prompts user to restart application.
  - User confirms restart → graceful shutdown → process restart with new role.
  - Restart mechanism: `QProcess.startDetached(sys.executable, sys.argv)` + `os._exit(0)` after current process drains (or platform equivalent).

In target architecture, role change is a clean restart (not the env-guarded loop hack). The restart preserves existing data and configuration; only the role profile changes.

### 12.11 First-run wizard re-openable from tray

Per Patch 1 #19 preserved:
- UI tray menu MAY include "Run Setup Wizard" action.
- Wizard invocation goes through UI's `compose_ui` flow; Lifecycle reacts to outcome via `settings.changed` event.

### 12.12 Forbidden in role / first-run

- ❌ Lifecycle reading raw `app_config.json` (use Configuration view).
- ❌ Lifecycle persisting role / token / cert directly (use Configuration / SecretProvider).
- ❌ Lifecycle inventing role categories beyond closed-list.
- ❌ UI deciding role transition without wizard outcome confirmation.
- ❌ Communication exposing pairing protocol details to Lifecycle (Lifecycle invokes Gateway).
- ❌ `TRADEM_LATE_WIZARD_RESTART_ENV` env var presence check in target (retired per §24.1).

### 12.13 Acceptance for role / first-run

- [ ] R3-4 first-run wizard flow preserved.
- [ ] R4-13 3-role schema preserved.
- [ ] R9-4 fail loud on invalid role preserved.
- [ ] MAIN-02 fail-closed on corrupt config preserved.
- [ ] MAIN-12 wizard cancel → standalone fallback preserved.
- [ ] MAIN-11 late-wizard restart RETIRED (§24.1) — Gateway pattern eliminates need.
- [ ] MAIN-16 role change → restart prompt preserved (clean restart, no env loop guard).
- [ ] F-009 re-read config after wizard preserved.
- [ ] Test: missing config in server mode → fatal + clear message.
- [ ] Test: missing config in client/standalone → wizard presented.
- [ ] Test: wizard cancel → standalone fallback.
- [ ] Test: pairing succeeds → token + fingerprint stored via SecretProvider.

---

## 13. Logging Bootstrap / Fatal Startup Handling

> **Per Logging future §17.4 + Manifest §5 row "logging fail-loud" + §6 anti-pattern row "logging/diagnostics داخل Lifecycle main.py".** Logging owns semantics; Lifecycle invokes bootstrap at the correct phase.

### 13.1 Two-stage logging bootstrap

Per §8.2 Phase 1 (minimal) + §8.4 Phase 3 (full):
- **Phase 1 (minimal)**: `LoggingBootstrap.start_minimal(logs_dir)` — captures pre-Configuration startup failures.
- **Phase 3 (full)**: `LoggingBootstrap.upgrade(logging_config)` — full structured JSONL sinks, RPC channel, external reporting.

Lifecycle invokes both; Logging owns implementation per Logging future §17.

### 13.2 Why two stages

- Minimal logging needs to be available BEFORE Configuration loads (Phase 2) — to capture Configuration load failures.
- Full logging needs Configuration values (LOGS_DIR per role, retention policy, Sentry DSN, log level).
- A two-stage bootstrap satisfies both without circular dependency.

### 13.3 Minimal sinks

Per Logging future §17.4 + LOG-INV-04:
- Default: stderr StreamHandler + `app_jsonl` file sink with default rotation policy (5 MB × 3 backups) at fallback LOGS_DIR (`BASE_DIR/logs/` or platform default).
- LOG-INV-04 at-least-one-observable enforced: if both sinks fail, `LoggingSetupError` raised.

### 13.4 Full sinks (after Configuration)

Per Logging future §17:
- `app_jsonl` rotated per Configuration policy.
- `rpc_jsonl` for RPC channel (server / standalone).
- `console_human` if stderr attached + Configuration enables.
- `external_reporter` (Sentry) if `error_reporting_enabled=true` AND DSN non-empty AND Redactor available.

### 13.5 Fatal startup handler dispatch

Per Logging future §15.5 + Manifest §5 row "logging fail-loud" + F-002 / F-003:

```
class FatalStartupHandler(Protocol):
    """Platform-specific OS-native fatal handler.

    Used when Logging is not yet up (Phase 0–1) OR when logging itself failed.
    Lifecycle owns dispatch; platform implementations (Windows MessageBoxW,
    macOS NSAlert, Linux zenity) live in OS adapter modules per §25.
    """

    def show_fatal_dialog(self, title: str, message: str, exit_code: int) -> None: ...
```

Lifecycle's fatal handler dispatch:
1. `LoggingSetupError` at Phase 1: invoke OS-native dialog + release lock + sys.exit(1).
2. `ConfigurationCorruptError` at Phase 2: invoke OS-native dialog + release lock + sys.exit(1).
3. `RoleResolutionError` at Phase 2: invoke OS-native dialog + release lock + sys.exit(1).
4. Database / Communication startup errors at Phase 5–7: full Logging up; CRITICAL log + InitState.set + dialog if UI applicable + sys.exit(1).

### 13.6 UI vs headless fatal reporting

- **Server**: no UI. Fatal reports via stderr + log file + (if Logging up) external reporter. Native MessageBoxW (Windows) for pre-Logging fatal IF the server is a Windows desktop process; for service mode, write to event log or stderr only.
- **Client / Standalone**: UI present. Fatal reports via OS-native dialog (MessageBoxW on Windows pre-QApplication) OR Qt-native QMessageBox post-QApplication.

### 13.7 Server service fatal reporting

Per §25 Windows Service / console deployment:
- Service mode: stderr → captured by service supervisor; event log entry written.
- Console mode: stderr + log file.
- No GUI dialog blocking service startup (CI fails build if `MessageBoxW` invoked from `compose_server()` graph).

### 13.8 Diagnostic_id for startup errors

Per Logging future §15.10 + UI §26.5:
- Each captured startup exception assigned a `diagnostic_id` (UUID hex, 8-16 chars).
- Logged with full context (exception type, redacted traceback, phase, role).
- Surfaced in fatal dialog so user can quote to support.

### 13.9 Health init_error handoff

Per Logging future §13.7 + R6-13 + F-044:
- On startup failure that is **recoverable** (e.g., DB unavailable in server mode): Lifecycle invokes `InitState.set(redacted_reason)`.
- HealthAssessor reads atomically; reports UNHEALTHY.
- /health returns 503 with reason.
- /rpc returns 503 (R6-13 preserved).
- Operator can restart / reconfigure; no force-exit.

For **fatal** failures (logging setup, config corrupt, role invalid, port bind fail): immediate exit; no init_error setter (process dies).

### 13.10 Flush on failure

Per Logging future §17.10:
- On fatal exit path: Lifecycle invokes `LoggingBootstrap.flush_on_shutdown(timeout=5s)` BEFORE `sys.exit(1)`.
- External reporter flushed synchronously to ensure crash details reported (per Logging §15.6).

### 13.11 Forbidden in logging bootstrap dispatch

- ❌ Lifecycle implementing log redaction or sink construction (Logging owns).
- ❌ Lifecycle initializing Sentry directly (`sentry_sdk.init(...)`) — must go through `SentryAdapter` per Logging future §16.
- ❌ Lifecycle defining log record schema.
- ❌ Lifecycle hardcoding sink paths (Configuration provides via typed view).
- ❌ Sentry init at module import (must be in Phase 3).

### 13.12 Acceptance for logging bootstrap

- [ ] LOG-INV-01..11 preserved per Logging future §9.16.
- [ ] R9-4 Sentry early init (Phase 3) preserved.
- [ ] F-002 / F-003 fail-loud preserved.
- [ ] Test: minimal stage captures Phase 1 failures.
- [ ] Test: full stage upgraded after Phase 2.
- [ ] Test: pre-Logging fatal → OS-native dialog (no log emit).
- [ ] Test: post-Logging fatal → CRITICAL log + InitState + dialog (if UI) + flush + exit.
- [ ] Test: diagnostic_id present on startup error logs.

---

## 14. Configuration / Secret Bootstrap

> **Per Configuration future §6 + Manifest §5 row "config atomic update":** Configuration owns storage; Lifecycle consumes typed views.

### 14.1 ConfigStore.load() invocation

Per §8.3 Phase 2:
- Lifecycle invokes `ConfigStore.load()` per Configuration future §6.
- Returns typed views: `RoleProfile`, `DatabaseConfig`, `CommunicationConfig`, `LoggingConfig`, `UiConfig`, `SecretConfig`.
- Atomic load: read-merge-write under single lock per Manifest §5.

### 14.2 Local / shared / secret split

Per Configuration future §6 + UI §16.4:
- **Local** (per-machine): theme, font size, window geometry, log level, sentry user salt.
- **Shared** (DB-backed, server-side): thresholds, retention policies, admin settings.
- **Secret** (SecretProvider): tokens, cert fingerprints, DB password, salts.

Lifecycle consumes all three via typed views; never reads raw files.

### 14.3 RoleProfile validation

Per Configuration future §11 + R4-13:
- `RoleProfile.role` ∈ closed-list {'server', 'client', 'standalone'}.
- Validation at load time; invalid role → `RoleResolutionError`.

### 14.4 Config corruption handling

Per MAIN-02 preserved:
- Corrupt config (JSON parse error / schema validation fail) → `ConfigurationCorruptError`.
- Lifecycle dispatches fatal handler + `sys.exit(1)`.
- No silent client→standalone demotion.
- User must repair config manually OR delete to trigger first-run wizard.

### 14.5 Configurable hardcoded constants

Per §3.2.7: hardcoded magic numbers move to Configuration:
- `signal_bridge_interval_ms` (currently 500 ms F-018).
- `server_startup_wait_seconds` (currently 5 s F-002).
- `tray_balloon_throttle_seconds` (currently 300 s F-07 R3).
- `daily_reset_backoff_seconds_list` (currently `[60, 120, 240, 600]` — but daily reset orchestration moves to Services & Jobs).
- `write_lock_drain_timeout_seconds` (currently 30 s P2 F-11).
- `import_worker_stop_timeout_seconds` (currently 10 s G-10).
- `change_listener_stop_timeout_seconds` (currently 2 s CF-1).
- `backup_worker_wait_timeout_seconds` (currently 5 s M-20).

Defaults preserved; Configuration provides typed views; Lifecycle consumes.

### 14.6 Secret bootstrap flow

Per Configuration future + SecretProvider:
1. Lifecycle invokes `SecretProvider.load()` at Phase 2.
2. Server: `server_token` (bearer auth) loaded.
3. Client: `client_token` + `cert_fingerprint` loaded.
4. SecretProvider provides typed accessors; never returns raw plaintext to log.

### 14.7 Missing / invalid secret behavior

- Server missing `server_token` (or invalid format) → `SecretLoadError` → fatal.
- Client missing `client_token` OR `cert_fingerprint` → first-run wizard required → if cancelled → standalone fallback OR fatal (depending on cancel handling).

### 14.8 Token / cert handling at Lifecycle

Per Communication §17:
- Lifecycle passes typed `SecretConfig` view to ApiClient (client) or CommunicationServer (server).
- Lifecycle never logs token / cert plaintext (Logging Redactor enforces).
- Token / cert rotation triggers `settings.changed` event; Lifecycle subscribes; reconfigures Communication clients.

### 14.9 Config migration checks

Per Configuration future §16 (generation counter):
- On Phase 2: check config version; if newer than process supports → fatal.
- If older: invoke Configuration's migration tool (per Configuration future); never inline migration in Lifecycle.

### 14.10 Forbidden in configuration bootstrap

- ❌ `from utils import app_config / settings_db / setting_keys / local_settings / secret_store` raw imports.
- ❌ `os.environ.get(...)` directly in `compose_*()` (use Configuration's typed env-source view).
- ❌ Inline migration logic.
- ❌ Persisting config / secrets directly (delegate to Configuration).
- ❌ Reading raw JSON files.
- ❌ `getpass.getuser()` directly (use IdentityContext factory).

### 14.11 Acceptance for configuration bootstrap

- [ ] Static check: zero raw config imports in `07_lifecycle/`.
- [ ] Static check: zero `os.environ.get(...)` in composition graph (except via approved env-source adapter).
- [ ] Test: corrupt config → fatal (MAIN-02 preserved).
- [ ] Test: invalid role → fatal (R9-4 preserved).
- [ ] Test: missing required secret → typed error → fatal.
- [ ] Test: hardcoded constants moved to Configuration; defaults preserved.

---

## 15. Database Startup / Shutdown

> **Per Database future + Manifest §5 row "graceful shutdown" + R6-13 + Recovery-before-init.** Database owns engine internals; Lifecycle owns when start/stop happens.

### 15.1 Database start invocation

Per §8.6 Phase 5 (server / standalone only; client never):
- Lifecycle invokes `DatabaseEngine.start(database_config)` per Database future contract.
- DatabaseConfig injected: connection string, pool size, journal mode, schema version, backup paths.

### 15.2 Server / standalone only

- Server: DatabaseEngine starts at Phase 5; available for Application Services (Phase 6) and Communication routes (Phase 7).
- Standalone: same.
- Client: SKIPPED. No `DatabaseEngine`, no DB driver imported, no connection attempt.

### 15.3 Connection pool open

Per Database future:
- Pool size from DatabaseConfig.
- Initial connection probe at start; failure raises typed `DatabaseUnavailableError`.

### 15.4 Recovery flow

Per Recovery-before-init invariant:
1. Phase 5 first action: invoke Database's `check_recovery_needed()`.
2. If DB empty AND backup present:
   - Server pre-deployment: operator-driven; CLI tool invokes restore explicitly.
   - Standalone: UI prompt (per UI future); user accepts → `database.restore_from_backup(path)` invoked.
3. After recovery: proceed with `DatabaseEngine.start(...)`.

### 15.5 Schema guard

Per Database future:
- After connection pool open, invoke `DatabaseEngine.verify_schema_compatibility()`.
- Compares running schema version vs application's expected version.
- Mismatch → `SchemaMismatchError` → fatal (no auto-migration at app startup; per Manifest §6 anti-pattern).

### 15.6 Migrations

Per Database future + Manifest §6 anti-pattern (no migrations at startup):
- Migrations are NOT executed at app startup.
- Migration tool is a separate executable / CLI invoked manually OR by deployment automation per Database future contract.
- Lifecycle's role: VERIFY schema compatibility; FAIL fast if incompatible.

### 15.7 R6-13 init error visibility

Per F-044 atomic init_error + Logging future §13.7:
- Server: `DatabaseUnavailableError` at Phase 5 → `InitState.set('db init error: <redacted>')`.
- Lifecycle does NOT exit; server proceeds to Phase 6/7 to bind ports (so /rpc returns 503 + /health returns 503 with reason).
- Operator can restart / reconfigure.
- Standalone: `DatabaseUnavailableError` → fatal (no point continuing without DB; UI cannot proceed).
- Client: never starts DB → never sees this error.

### 15.8 No client DB startup

Per UI future §6.1 + Communication future §6:
- Client's `compose_client()` import graph contains zero `database.X` startup calls.
- CI-enforced.

### 15.9 Database shutdown sequence

Per §8.6 + §22:
1. Workers drained (G-10): WorkerPool.stop with timeout; in-flight DB writes complete.
2. Communication server stops accepting new requests (R5-6).
3. After workers + requests drained: `DatabaseEngine.close()`.
4. Database close: pool exhausted, connections released, WAL checkpoint TRUNCATE per Database future.

### 15.10 Backup / restore execution

Per Manifest §5 row "atomic import" + Database future:
- Backup creation: scheduled job (Services & Jobs MaintenanceService).
- Backup verification: separate read-only process (DR drill — owner = Services & Jobs / MaintenanceService per Manifest §4.14 confirmed Batch 16; standalone Task Scheduler entry-point script may invoke MaintenanceService directly as legitimate process boundary).
- Restore execution: invoked by Lifecycle at recovery flow OR by Database's restore tool.

### 15.11 No ad-hoc SQL in Lifecycle

- ❌ No raw SQL strings in `07_lifecycle/`.
- ❌ No `cursor.execute(...)` calls.
- ❌ No direct `database.X(...)` mutating calls in composition.

### 15.12 Forbidden in database lifecycle

- ❌ Client mode importing `database.*` startup paths.
- ❌ Lifecycle executing migrations at app startup.
- ❌ Lifecycle holding DB credentials in client mode.
- ❌ Lifecycle issuing raw SQL.

### 15.13 Acceptance for database startup / shutdown

- [ ] Test: client mode boots without `database.*` imports (CI grep).
- [ ] Test: server mode DB unavailable → InitState.set + 503 on /health (R6-13 preserved).
- [ ] Test: standalone mode DB unavailable → fatal.
- [ ] Test: schema mismatch → fatal (no auto-migration).
- [ ] Test: recovery-before-init preserved.
- [ ] Test: shutdown order — workers drained BEFORE DB close (G-10 preserved).

---

## 16. Eventing / Reliability Startup

> **Per Cross-Cutting Primitives §5–§7 (Eventing) + §11–§17 (Reliability).** Cross-Cutting Primitives owns implementation; Lifecycle invokes bootstrap.

### 16.1 EventingPrimitive.start()

Per Cross-Cutting Primitives §5 + §6:
- Lifecycle invokes at Phase 4.
- Primitive constructs:
  - `EventPublisher` factory.
  - `EventSubscriber` factory.
  - Main-thread marshaller (in client / standalone wired to Qt event loop; in server wired to thread executor or asyncio loop).
  - Event ID generator (per §5.11 idempotency).
  - Event descriptor registry (typed event names).
- Primitive provides typed factories for downstream layers via constructor injection.

### 16.2 ReliabilityPrimitive.start()

Per Cross-Cutting Primitives §11–§17:
- Lifecycle invokes at Phase 4.
- Primitive constructs:
  - Retry policy registry.
  - Circuit breaker state machines (per registered breaker name).
  - Timeout enforcement.
  - Failure classifier.
  - Retry budget tracker.

### 16.3 Subscriber registry

Per Cross-Cutting + Logging future §19:
- Logging's `EventSubscriberRegistry` registers operational event subscribers at Phase 4 (immediately after Eventing primitive starts).
- UI's event subscribers register at Phase 7 (after UI compose).
- Services' event subscribers register at Phase 6 (after Application Services constructed).

### 16.4 Reliability policy registry

- Each Application Service / Communication / Database operation that needs retry / breaker registers its policy at Phase 6 (server / standalone) or Phase 7 (client).
- Policies typed per operation (e.g., `RetryPolicy(max_attempts=3, backoff_strategy=...)`).

### 16.5 Dependency injection

Per §28:
- Eventing + Reliability primitives constructed at Phase 4.
- Components that consume them receive references via constructor injection (NOT global access).
- E.g., `CaseApplicationService(repository=..., bl=..., event_publisher=event_publisher, reliability=reliability)`.

### 16.6 Shutdown behavior

Per §22:
- Eventing primitive stops AFTER Application Services / Communication / UI have unsubscribed and stopped publishing.
- Reliability primitive stops near end (no specific drain needed; in-flight operations cancelled cooperatively).

### 16.7 No ad-hoc construction in Lifecycle

- ❌ Lifecycle constructing its own event bus.
- ❌ Lifecycle constructing its own retry loop.
- ❌ Lifecycle constructing its own circuit breaker state machine.

Cross-Cutting Primitives owns implementation; Lifecycle is a consumer.

### 16.8 Acceptance for eventing / reliability bootstrap

- [ ] Eventing primitive started before any subscriber registers.
- [ ] Reliability primitive started before any operation uses retry / breaker.
- [ ] Static check: zero ad-hoc retry loops in Lifecycle composition.
- [ ] Static check: zero ad-hoc event bus construction in Lifecycle.
- [ ] Test: subscriber dispatch on main thread (in client / standalone).

---

## 17. Services / Application Composition

> **Per Services & Jobs future §6.** Services owns Application Service surface and use-case orchestration; Lifecycle constructs and wires.

### 17.1 Phase 6 actions (server / standalone)

Per §8.7:
1. Construct Repositories with `DatabaseEngine`.
2. Construct BL contracts (pure deterministic; no init).
3. Construct Application Services with injected:
   - Repository.
   - BL contracts.
   - EventPublisher (Cross-Cutting).
   - ReliabilityPrimitive (Cross-Cutting).
   - PolicyProvider (Configuration).
   - IdentityContext factory.
4. Construct `NotificationDispatcher` port (per Services & Jobs §9 — split between BL eligibility, Services orchestration, UI / Communication transport, per Manifest §4.10).
5. Construct `WorkerPool` (Services & Jobs §22).
6. Populate `JobRegistry` with registered job definitions:
   - NotificationCycleService.run_cycle.
   - MaintenanceService.run_backup.
   - MaintenanceService.run_cleanup.
   - DeadLetterService.retry_pending.
   - DailyResetService.run_reset (replaces current `main.py:1077-1196` orchestration).

### 17.2 Application Services list (initial)

Per Services & Jobs future §6:
- `CaseApplicationService` — case CRUD + soft delete + restore.
- `CaseQueryService` — read-only case queries with BL enrichment.
- `ImportApplicationService` — analyze + commit + rollback.
- `ExportApplicationService` — Excel + iCal.
- `NotificationCycleService` — eligibility + dispatch + mark-notified.
- `NotificationDeliveryService` — delivery confirmation (standalone) / coordinator (client/server).
- `MaintenanceService` — backup + cleanup + retention purge + (DR drill if assigned per §31).
- `DeadLetterService` — dead-letter queue lifecycle.
- `UploadStagingService` — file upload staging (per Communication §17 + Services §11.x).
- `HistoryQueryService` — read-only history queries.
- `StatusApplicationService` — status CRUD + FK protection.
- `SettingsApplicationService` — settings update (admin-only).
- `JobStatusService` — job status / cancel.

### 17.3 NotificationDispatcher composition

Per Manifest §4.10 4-way split:
- BL: `decide_notification` decides eligibility.
- Services & Jobs: `NotificationCycleService` orchestrates; `NotificationDispatcher` port dispatches.
- UI: `NotificationDisplayAdapter` implements port (UI side).
- Communication: in client/server mode, server publishes display event; client UI subscribes.

Lifecycle wires:
- `NotificationDispatcher` port + concrete implementation per topology (in-process for standalone; event-emitter for server-side cross-process per UI §14.8.B).

### 17.4 WorkerPool construction

Per Services & Jobs §22:
- WorkerPool size from Configuration.
- CancelToken / ProgressCallback contracts.
- Bounded job concurrency.
- Per-job kind statistics.

### 17.5 JobRegistry

Per Services & Jobs:
- Closed list of registered job definitions.
- Each definition: `name`, `cadence` (cron-like or interval), `concurrency`, `cancel_policy`, `retry_policy`.
- Lifecycle does NOT decide job timings — Services & Jobs owns.

### 17.6 Dependency injection direction

Per §28:
- Application Services receive Repositories + BL + Eventing + Reliability via constructor.
- Services do NOT instantiate Repositories themselves.
- Services do NOT call Cross-Cutting Primitives directly (always via injected reference).

### 17.7 Lifecycle wires; Services owns orchestration

Per Manifest §3 layer 5:
- Lifecycle's role: construct Application Service instances with their dependencies.
- Services' role: orchestrate use cases (validate → compose BL → call Repository → publish event).
- Lifecycle does NOT call Application Services at runtime; Communication / UI do.

### 17.8 Forbidden in services composition

- ❌ Lifecycle calling Application Services directly at runtime.
- ❌ Lifecycle implementing Application Service logic.
- ❌ Application Services constructed via global / module-level instances.
- ❌ Services constructed before Eventing / Reliability primitives ready.

### 17.9 Acceptance for services composition

- [ ] Each Application Service constructed via DI in `compose_*()` only.
- [ ] WorkerPool ready before scheduler starts (Phase 6 before Phase 8).
- [ ] Client mode skips Phase 6 entirely.
- [ ] Test: server / standalone construct full service graph; client constructs zero local Application Services.
- [ ] Test: NotificationDispatcher topology-correct per Manifest §4.10.

---

## 18. Communication Startup / Shutdown

> **Per Communication future §10–§22 + Manifest §5 row "graceful shutdown" + R5-6 + SRV-08 + F-26 + F-002.** Communication owns transport / routes / SSE; Lifecycle owns when start/stop happens.

### 18.1 CommunicationServer.start() — server / standalone

Per §8.8 Phase 7 (server) — note: standalone does NOT start CommunicationServer (UI uses StandaloneGateway directly).

Server actions:
1. Lifecycle invokes `CommunicationServer.start(config, services)` — Communication future contract.
2. Communication binds HTTP / SSE port; constructs FastAPI app; mounts routes for Application Services + payload builders from Logging.
3. F-002 startup validation: 5 s wait for server bound; capture worker_exc; check thread.is_alive (or async equivalent); fail if not started.
4. F-26 plaintext refusal: non-loopback host without cert → fatal.
5. SRV-TLS-RACE: actual_bind_host explicit.
6. R6-13 init_error: if Database failed at Phase 5, /rpc returns 503 + /health returns 503 with reason.
7. Communication starts LAN discovery responder.

### 18.2 No daemon-thread uvicorn (target)

Per §9.4 + §24.4:
- Server runs as separate process.
- Standalone has no Communication HTTP server (no uvicorn instance at all).
- Daemon-thread launch in current `server/launcher.py:687-703` is compatibility shim with removal gate per §24.4.

### 18.3 Communication client startup

Per §8.8 Phase 7 (client only):
1. Construct ApiClient with server URL + token + cert fingerprint.
2. Health probe (5 s timeout + version match).
3. Construct EventStreamClient (SSE subscription).
4. Construct server_watchdog (defensive; compatibility shim).

### 18.4 Communication readiness

- Server bound but pre-Phase-9 → /health returns 503 (STARTING).
- Server bound + Phase 9 → /health returns 200 (OK).
- Communication owns route status code mapping per Logging future §13.6.
- **Protected endpoints (business / mutating / Application Service routes) MUST be readiness-gated by Communication's route handlers**: requests received before Phase 9 readiness=true return 503 NOT_READY / SERVER_STARTING. See §21.3.1 for the closed-list of allowed-during-STARTING vs disallowed-during-STARTING endpoints.

### 18.5 TLS / cert startup

Per Communication future §11.5:
- Server: TLS cert verified at Phase 5 (cert files present); Communication owns handshake at Phase 7.
- Client: cert fingerprint loaded at Phase 2; Communication's ApiClient pinning enforces at every request.

### 18.6 Legacy /rpc shim lifecycle

Per Communication future §11.2:
- Legacy `/rpc` endpoint (used by `_RemoteModule` in current architecture).
- Lifecycle: `/rpc` is a Communication-defined route; Lifecycle starts it as part of `CommunicationServer.start()` if compatibility flag enabled.
- Removal gate per §24.2: when all clients on ApiClient typed methods, `/rpc` retires.

### 18.7 /changes long-poll fallback

Per Communication future §15:
- Legacy `/changes` long-poll endpoint for clients without SSE.
- Lifecycle: same as `/rpc` — Communication-defined; Lifecycle starts as part of CommunicationServer.start() if compatibility flag enabled.
- Removal gate per §24.3: when all clients use EventStreamClient SSE, `/changes` retires.

### 18.8 Communication server shutdown

Per §22.4 + R5-6 + SRV-08 + F-046 + LCH-02 + LCH-03:
1. `CommunicationServer.stop(grace_period=30s)`:
   a. R5-6 graceful drain: should_exit + monitor connections_count + force_exit after timeout.
   b. write_lock probe (Batch 06).
   c. F-046 unsubscribe change_log subscriber.
   d. Stop LAN discovery responder.
   e. Thread join (LCH-02 — 2 s timeout + WARNING if alive).
   f. Release server PID lock (SRV-08 + LCH-03 WARNING).

### 18.9 Communication client shutdown

Per §22.5 + F-008 + CF-1:
1. `ApiClient.signal_shutdown()` (F-008).
2. `EventStreamClient.stop(timeout=2s)` (CF-1).
3. server_watchdog stop.

### 18.10 Communication owns routes

Per Manifest §4.13 split:
- Communication owns `/health` / `/metrics` / `/diagnostic` route exposure.
- Lifecycle does NOT define routes.
- Lifecycle invokes Communication's start; Communication mounts routes from Logging-owned payload builders + Services' Application Service surface.

### 18.11 Forbidden in communication startup / shutdown

- ❌ Lifecycle defining FastAPI routes.
- ❌ Lifecycle implementing SSE transport.
- ❌ Lifecycle launching uvicorn directly.
- ❌ Lifecycle implementing TLS handshake.
- ❌ Lifecycle implementing pairing protocol.
- ❌ Lifecycle bypassing F-002 startup validation.
- ❌ Server using daemon-thread uvicorn as target architecture.

### 18.12 Acceptance for communication startup / shutdown

- [ ] Server F-002 startup validation preserved.
- [ ] Server F-26 plaintext refusal preserved.
- [ ] Server SRV-TLS-RACE actual_bind_host preserved.
- [ ] Server SRV-08 cleanup ordering preserved.
- [ ] Server R5-6 graceful drain preserved.
- [ ] Server F-046 unsubscribe before release preserved.
- [ ] Server LCH-02 + LCH-03 preserved.
- [ ] Client F-008 + CF-1 preserved.
- [ ] Test: server runs as separate process (no daemon thread inside desktop UI).
- [ ] Static check: zero `from fastapi import` / `@app.get` / `uvicorn.Server` in Lifecycle modules (Communication owns).

---

## 19. UI Startup / Shutdown

> **Per UI future §6 + §10.5 + Manifest §4.16 tray.** UI owns rendering; Lifecycle owns when start/stop happens.

### 19.1 UI start invocation

Per §8.8 Phase 7 (client / standalone only; never server):
- Lifecycle invokes UI's composition entrypoint:
  ```
  ui_handle = compose_ui(
      lifecycle_handle=handle,
      gateway=ui_service_gateway,           # ClientGateway or StandaloneGateway
      identity_context_factory=identity_context_factory,
      event_subscriber_factory=event_subscriber_factory,
      logging_bootstrap=logging_bootstrap,
      dialog_service=dialog_service_factory,
  )
  ```
- UI constructs MainWindow + screens + tray internally.

### 19.2 First-run UI flow

Per §12 + UI §18:
- If config missing at Phase 2: Lifecycle invokes UI's `compose_first_run_only(handle, gateway_for_pairing)`.
- UI presents wizard; returns typed `FirstRunResult`.
- Lifecycle persists outcome via Configuration.
- Resume Phase 2 with new config.

### 19.3 MainWindow startup after Gateway ready

- UI compose_ui constructs MainWindow only after Gateway (ClientGateway / StandaloneGateway) is ready.
- MainWindow displayed → user can interact.

### 19.4 EventStream subscription startup

- UI subscribes to typed events via Gateway (`gateway.subscribe_events(descriptors=..., owner=window)`).
- Subscriptions auto-cleanup on window close per UI §20.10.

### 19.5 Main-thread marshalling

Per Cross-Cutting Primitives §5.5 + UI §21.7:
- All UI updates triggered by background events MUST be marshalled to main thread.
- Eventing primitive's main-thread adapter wired to Qt event loop at Phase 4.
- UI subscribers automatically marshalled.

### 19.6 UI shutdown sequence

Per §22.7 + UI §22:
1. User triggers quit (window close → minimize-to-tray policy per Batch 09; explicit Quit menu).
2. Confirm import-active dialog (preserved from current).
3. Set H-01 latch.
4. UI subscriptions unsubscribe (BaseWindow auto-cleanup per UI §20.10).
5. Close child windows.
6. Drain / cancel UI progress operations (CancelToken cooperative).
7. Null window pre-cleanup (MAIN-10): `_app.main_window = None` BEFORE `window.cleanup()`.
8. window.cleanup() → C++ destruction (WA_DeleteOnClose).
9. tray.stop() — TRY-01 7-step pre-hide cleanup (preserved from current `modules/tray.py:407-443`).

### 19.7 No server PyQt dependency

Per §9.4:
- Server's `compose_server()` does NOT invoke `compose_ui(...)`.
- Server's import graph contains zero PyQt modules (CI-enforced per §29.4).

### 19.8 Tray UI shutdown contract

Per Manifest §4.16 split + UI future:
- UI owns tray rendering.
- Lifecycle owns when `tray.stop()` runs (Phase ↑ during shutdown — after main window cleanup; preserved current ordering).
- TRY-01 7-step cleanup preserved.

### 19.9 No tray-coupled scheduler (target)

Per §3.2.4 + §20.5:
- Scheduler emits typed events.
- UI tray subscribes via injected EventSubscriber.
- No direct `scheduler → tray.show_balloon` coupling (compatibility shim §24.5).

### 19.10 Forbidden in UI startup / shutdown

- ❌ Server invoking `compose_ui(...)`.
- ❌ Server importing PyQt6.
- ❌ UI start before Gateway ready.
- ❌ Tray cleanup bypassing TRY-01 ordering.
- ❌ MainWindow construction outside `compose_ui()`.

### 19.11 Acceptance for UI startup / shutdown

- [ ] Test: server boot does NOT invoke compose_ui.
- [ ] Test: client / standalone boot invokes compose_ui after Gateway ready.
- [ ] Test: UI shutdown — TRY-01 + MAIN-10 + WA_DeleteOnClose preserved.
- [ ] Test: UI subscriptions auto-cleanup on window close.
- [ ] Static check: server zero PyQt imports.

---

## 20. Scheduler / Jobs Lifecycle

> **Per Services & Jobs future §6.6 + §22 + Manifest §6 anti-pattern row "tray-coupled scheduler".** Services & Jobs owns scheduler internals; Lifecycle owns when start/stop happens.

### 20.1 SchedulerPort.start() invocation

Per §8.9 Phase 8 (server / standalone only; never client):
- Lifecycle invokes `SchedulerPort.start()` per Services & Jobs.

### 20.2 Server / standalone only

- Server: scheduler runs server-side jobs (notification cycle, backup, cleanup, dead-letter retry, daily reset).
- Standalone: scheduler runs same jobs locally.
- Client: SCHEDULER NOT STARTED. Scheduler.start() never invoked.

### 20.3 Client forbidden mutating jobs

Per UI future §6.1:
- Client never holds DB credentials.
- Client never runs jobs that mutate state.
- Client may run UI-internal background tasks (e.g., subscribe to events) but these are NOT scheduler jobs.

### 20.4 Scheduler boot prerequisites

Per current R5-5 preserved:
- R5-5 server clock sanity check before scheduler.start (Configuration's clock-sanity contract).
- Scheduler.start() requires:
  - Eventing primitive ready (Phase 4).
  - Database ready (Phase 5).
  - Application Services ready (Phase 6).
  - Communication ready (Phase 7).
- Hence Phase 8 ordering.

### 20.5 No tray-coupled scheduler (target)

Per §3.2.4 + Manifest §6 anti-pattern + §24.5:
- Current: scheduler calls `tray.show_balloon(...)` cross-thread via `QMetaObject.invokeMethod(QueuedConnection)`.
- Target: scheduler emits typed event; UI tray subscribes via Gateway.
- Compatibility shim with removal gate per §24.5.

### 20.6 Daily reset moves to Services & Jobs

Per §3.2.5 + V-09:
- Current: `main.py:1077-1196` orchestrates daily reset (backoff, give-up sentinel, drain queue, F-12 main-thread).
- Target: Services & Jobs owns daily reset state machine and orchestration.
- Lifecycle: starts scheduler in server / standalone; daily reset job runs as part of scheduler.
- F-12 main-thread invariant preserved at Services & Jobs job execution + Cross-Cutting main-thread marshaller.
- F-022 backoff reset on new day, MAIN-08 give-up sentinel, PERF-01 bounded drain — all preserved at Services & Jobs.

### 20.7 Scheduler shutdown

Per §22.6 + G-10:
1. `SchedulerPort.stop(timeout=10s)`:
   a. Stop accepting new tick events.
   b. Cancel in-flight jobs cooperatively (CancelToken).
   c. WorkerPool drain (G-10 import worker stop preserved at 10 s default).
   d. Flush any in-flight events to Communication / Eventing.
2. WorkerPool drain ensures DB writes complete BEFORE Database close (Phase 12 of shutdown order per §22).

### 20.8 No `QThread.terminate()`

Per UI future §21.6 + Cross-Cutting Primitives §22.5 + Snake.md 5.7:
- Cooperative cancellation only.
- Bounded drain with timeout; if exceeded, log WARN and proceed (workers become daemon threads).
- Never `QThread.terminate()` (corrupts SQLite WAL).

### 20.9 No scheduler import of tray / UI / rpc_app

Per Manifest §6 anti-pattern + V-22:
- Static check: scheduler files import zero `tray`, zero `ui.*`, zero `rpc_app`.
- Scheduler emits typed events to consumers.

### 20.10 No client-side daily reset QTimer

Per §3.2.4:
- Current `main.py:check_queue` runs at 1000 ms in client mode and may trigger reset via flag.
- Target: client never schedules daily reset (server owns); client check_queue retires (no longer needed for reset).

### 20.11 Forbidden in scheduler / jobs lifecycle

- ❌ Lifecycle defining job timings.
- ❌ Lifecycle implementing job logic.
- ❌ Lifecycle calling scheduler.start() in client mode.
- ❌ Scheduler importing tray / UI / rpc_app (per §29).
- ❌ `QThread.terminate()` on scheduler shutdown.

### 20.12 Acceptance for scheduler / jobs lifecycle

- [ ] Test: client mode scheduler.start() never invoked.
- [ ] Test: server / standalone scheduler boots after Phase 7.
- [ ] Test: R5-5 clock sanity preserved.
- [ ] Test: G-10 import worker stop ordering preserved.
- [ ] Test: scheduler shutdown bounded drain (no force-kill).
- [ ] Static check: scheduler zero tray / UI / rpc_app imports.
- [ ] Test: daily reset orchestration moved to Services & Jobs (no `_daily_reset` code in Lifecycle).

---

## 21. Health / Readiness / Liveness Integration

> **Per Logging future §13 + Manifest §4.13 split + R6-13 + F-044.** Logging owns model + payload schema; Communication exposes endpoint; Lifecycle drives state transitions.

### 21.1 Readiness state machine

Lifecycle drives:
- Phase 0 start: readiness=false.
- Phase 9 complete: readiness=true.
- Shutdown start: readiness=false.

### 21.2 Communication endpoint binding

- `/health` route: Communication owns route + auth + transport (per Logging future §25).
- HealthAssessor (Logging-owned) computes status per registered HealthChecks.
- HTTP status codes: 200 if OK / DEGRADED; 503 if UNHEALTHY / STARTING / STOPPING (per Logging §13.6).

### 21.3 Bind-before-ready vs bind-after-ready (decision)

**Decision (final)**: Server **binds early** (Phase 7) but `/health` returns 503 (STARTING) until Phase 9 complete. `/rpc` returns 503 if init_error set (R6-13).

**Rationale**:
- Allows external supervisors (Windows Service Manager) to detect process is alive before Phase 9.
- Allows clients to retry on 503 with backoff (vs connection refused).
- Preserves R6-13 init_error visibility.

**Rejected alternative**: Bind only after Phase 9 — supervisor would think process hung; client would see connection refused.

### 21.3.1 Readiness gate for protected endpoints (mandatory)

> **Mandatory clarification.** Binding-before-ready (§21.3) means the HTTP listener accepts connections at Phase 7. **However**, before Phase 9 readiness=true, **all business / mutating / Application Service endpoints MUST be readiness-gated** by Communication's route handlers and return 503 SERVER_STARTING (canonical wire code per the envelope in §21.3.1 below + Communication Architecture §23.11 + Communication Blueprint §24a). Only health / observability endpoints are allowed during STARTING.

> **RCG-003 / F-011 reconciliation note**: Communication Architecture §23.11 + Communication Blueprint §24a now formally declare the route-handler enforcement of this directive — canonical `ReadinessGateMiddleware` + closed-list route classification (PUBLIC_HEALTH / DIAGNOSTIC_CONDITIONAL / PROTECTED_BUSINESS / LEGACY_COMPATIBILITY) + canonical wire codes (`SERVER_STARTING` / `SERVER_STOPPING` / `SERVER_NOT_READY`). The earlier wire-code wording "NOT_READY" in this section refers to the same condition; the three canonical codes above replace the bare "NOT_READY" form. Where this section says "503 NOT_READY", read it as "503 with canonical wire code per §21.3.1 envelope" (`SERVER_STARTING` during STARTING, `SERVER_STOPPING` during STOPPING, `SERVER_NOT_READY` when init_error is active per F-044 / R6-13).

#### Allowed during STARTING (Phase 7 → Phase 9)

| Endpoint | Allowed | Notes |
|----------|---------|-------|
| `GET /health` | ✅ Yes | Returns 503 STARTING with reason; required so supervisors detect process is alive |
| `GET /ready` | ✅ Yes | Returns 503 NOT_READY (subset of /health per Logging future §13.2) |
| `GET /metrics` | ⚠ Conditional | Allowed only if explicitly enabled via Configuration AND auth-gated (per Logging future §25.3 + METR-INV-05); MAY be disabled during STARTING per operator policy |
| `GET /diagnostic` | ⚠ Conditional | Allowed only if explicitly enabled AND auth-gated (per Logging future §25.3); MAY be disabled during STARTING |

#### Not allowed during STARTING — return 503 NOT_READY

The following endpoints (and any that invoke an Application Service that mutates state OR depends on full role-specific readiness) MUST return 503 NOT_READY before Phase 9:

| Endpoint family | Reason gated |
|-----------------|--------------|
| `POST /api/v1/cases` (create) | Mutating Application Service |
| `PATCH /api/v1/cases/{id}` (update) | Mutating |
| `DELETE /api/v1/cases/{id}` (soft delete) | Mutating |
| `POST /api/v1/cases/{id}/restore` | Mutating |
| `GET /api/v1/cases` / `search` (list / read) | Depends on Application Services + DB readiness (Phase 5–7) |
| `POST /api/v1/import/analyze` | Depends on Application Services + Database readiness |
| `POST /api/v1/import/commit` | Mutating + long-running job |
| `POST /api/v1/export/excel` / `/ical` | Depends on Application Services |
| `POST /api/v1/cycle/run` (manual notification cycle) | Mutating + scheduler readiness (Phase 8) |
| `POST /api/v1/jobs/{id}/cancel` | Depends on WorkerPool readiness |
| `GET /api/v1/jobs/{id}` (job status) | Depends on JobStatusService readiness |
| `POST /api/v1/files/upload` | Depends on UploadStagingService readiness |
| `GET /api/v1/files/download` | Depends on FileService readiness |
| `GET /api/v1/history` (audit list) | Depends on HistoryQueryService readiness |
| `POST /api/v1/statuses` / `DELETE /api/v1/statuses/{id}` | Mutating |
| `PATCH /api/v1/settings` (admin settings update) | Mutating + admin |
| `POST /api/v1/dead_letter/{id}/retry` | Mutating + admin |
| `POST /api/v1/pair` (pairing) | Depends on Communication pairing module readiness |
| Legacy `/rpc` (compatibility shim per §24.2) | Returns 503 if init_error set (R6-13) AND 503 NOT_READY before Phase 9 |
| SSE `/events` (event stream subscribe) | Depends on Eventing primitive (Phase 4) + Application Services (Phase 6); allowed only after Phase 9 |

#### Wire-error envelope for 503 NOT_READY

Per UI future §22.7 + Communication future §20.1:
- HTTP status: `503 Service Unavailable`.
- `Retry-After` header: a sane default (e.g., 5 seconds; configurable via Configuration).
- Body: typed wire-error envelope `{ "error": { "code": "SERVER_STARTING", "message": "<safe message>", "diagnostic_id": "<id>", "retry_after_seconds": 5 } }`.
- Logging records `event_name='lifecycle.readiness_gate.rejected'` at INFO with the requested route + correlation_id (no body).

#### Source of readiness state

Communication's route handlers read the readiness state from the Logging-owned `HealthAssessor` / Lifecycle-owned `LifecycleHandle.readiness` (single source per F-044 atomic). Communication does NOT maintain its own readiness flag.

#### After Phase 9 readiness=true

- Same endpoint is allowed if auth / permissions / role checks pass (per Communication future §11 + §20.1).
- The readiness gate is removed at the route handler level (handler proceeds with normal auth + business flow).
- Once Phase 9 transitions readiness=true, no further readiness-gate rejections occur unless shutdown begins (per §21.9).

#### Forbidden in readiness gating

- ❌ Communication route handlers maintaining their own readiness flag (single source: Lifecycle `readiness` via `HealthAssessor`).
- ❌ Mutating endpoint proceeding before Phase 9 (security / data-corruption risk).
- ❌ SSE stream accepting subscriptions before Phase 9 (Eventing primitive may not be ready).
- ❌ 503 NOT_READY response leaking init_error reason for non-health endpoints (only /health / /ready expose reason).

### 21.4 Component health checks per role

Per §13.5 of this file + Logging future §13.4:
- Each registered HealthCheck contributes to overall.
- Per-role component subset registered at Phase 7 / 8.
- Server has DB engine + scheduler + dead-letter checks.
- Client has communication.connection + cert + sse_stream checks.

### 21.5 R6-13 init_error visibility (preserved)

Per Logging future §13.7 + F-044:
- `InitState` adapter atomic read/write.
- Lifecycle's setter at Phase 5 on DB failure.
- HealthAssessor reads atomically.
- /health response includes redacted reason.
- /rpc returns 503 if init_error present.

### 21.6 Liveness

Per Logging future §13.2 + §2.10:
- Independent process-alive heartbeat.
- Used by Windows Service Manager / supervisor for restart decisions.
- Returns 200 even when DEGRADED / UNHEALTHY (only failure modes: process hang / crash → no response).

### 21.7 UI displays health if applicable

Per UI future §22.14 + §13.10:
- UI's connection status indicator subscribes to RPC_DISABLED / RPC_ENABLED events.
- UI's banner subscribes to circuit_breaker.opened / db.health.degraded events.
- UI does NOT poll /health (events drive display per UI §20.5).

### 21.8 Server up but DB failed = not ready / unhealthy

Per R6-13 + §15.7:
- Server boots Phase 7 (Communication bound), but if Phase 5 failed → InitState set → /health 503.
- Operator can fix DB and signal restart via `Lifecycle.retry_phase(5)` (open question §31 — whether to support in-process retry vs require process restart).

### 21.9 Shutdown phase health

Per §22:
- Shutdown start: readiness=false → /health returns 503 (STOPPING).
- Drain in progress: /health 503.
- Process exit: connection refused (process gone).

### 21.10 Forbidden in health / readiness

- ❌ Lifecycle implementing /health route.
- ❌ Lifecycle defining HealthResponse payload.
- ❌ Lifecycle reporting readiness=true before all required components ready.
- ❌ Multiple `_init_error` lock instances (single InitState adapter per Logging §13.7).

### 21.11 Acceptance for health / readiness

- [ ] HEALTH-INV-01 atomic init_error preserved (F-044).
- [ ] HEALTH-INV-02 init_error → /rpc 503 preserved (R6-13).
- [ ] Test: readiness=false at boot; true at Phase 9; false at shutdown start.
- [ ] Test: /health returns 200 only after Phase 9.
- [ ] Test: server bind at Phase 7 returns 503 STARTING until Phase 9.
- [ ] Test: DB init failure → InitState.set + /health 503 with reason.

#### Per §21.3.1 readiness gate

- [ ] Test: server bound at Phase 7 — TCP listener accepts connections — but `LifecycleHandle.readiness == False`.
- [ ] Test: /health returns 503 STARTING during Phase 7 → Phase 9 with reason field populated.
- [ ] Test: business endpoint (e.g., `POST /api/v1/cases`) returns 503 NOT_READY before Phase 9 with `error.code='SERVER_STARTING'` + `Retry-After` header + diagnostic_id.
- [ ] Test: SSE `/events` rejects subscribe with 503 NOT_READY before Phase 9.
- [ ] Test: legacy `/rpc` shim returns 503 NOT_READY before Phase 9 (in addition to R6-13 init_error 503).
- [ ] Test: after Phase 9, same business endpoint is allowed if auth / permissions pass (route handler proceeds normally).
- [ ] Test: readiness transitions to false at shutdown start → business endpoints return 503 STOPPING again.
- [ ] Static / contract check: every Communication route handler for a protected endpoint consults the readiness gate (single source — `HealthAssessor` / `LifecycleHandle.readiness`); no route handler maintains its own readiness flag.
- [ ] Static check: zero mutating endpoints proceeding when `readiness == False` (AST + integration test).
- [ ] Test: 503 NOT_READY response from a non-health endpoint does NOT leak init_error reason (only /health / /ready expose reason).

---

## 22. Shutdown Architecture

> **هذا قِسم إِلزامي.** Per Manifest §5 row "graceful shutdown" + R5-6 + SRV-08 + G-10 + LCH-02 + LCH-03 + F-008 + CF-1 + F-046 + F-021 + M-20 + TRY-01 + MAIN-13 + H-01 + MAIN-10 + MAIN-15 + Batch 09 + P2 F-11.

### 22.1 Signal handling

Per current preserved + Batch 04:
- **SIGINT** (Ctrl+C): registered at Phase 0.
- **SIGTERM**: registered at Phase 0 (Batch 04).
- **SIGBREAK** (Windows-only): registered if `hasattr(signal, 'SIGBREAK')`.

Handler `_request_shutdown(signum, frame)`:
- Logs `event_name='lifecycle.signal.received'` at INFO.
- Sets shutdown flag.
- Returns immediately — does NOT call `quit()` directly (tripwire — modal dialog deadlock / write_lock deadlock).

Main thread processes flag:
- Server: signal handler → asyncio loop wake → graceful shutdown.
- Client / Standalone: F-018 500 ms QTimer bridge → `check_queue` consumes flag → `quit_app()` invoked.

### 22.2 atexit safety net (preserved)

Per MAIN-13 + F-020 + F-021:
- atexit handler registered at Phase 0: `_release_single_instance_lock`.
- Best-effort: never raises.
- NOT fired on `os._exit()` / SIGKILL (LCH-LIM-01) — mitigated by MAIN-04 stale-lock takeover.

### 22.3 H-01 one-way latch (preserved)

Per `main.py:1515-1530` + F-02:
- `_shutting_down` flag set TRUE on shutdown start; never reset.
- Re-entrant shutdown calls return immediately.
- In target: encapsulated as private state on `LifecycleHandle` (per §28.5).

### 22.4 Server shutdown sequence

Per current 13-step + R5-6 + SRV-08:
1. Signal received → set shutdown flag.
2. Lifecycle invokes `LifecycleHandle.stop(timeout=30s)`.
3. Set readiness=false (HealthAssessor reports STOPPING).
4. CommunicationServer.stop():
   a. R5-6 graceful drain: should_exit + monitor connections_count.
   b. write_lock probe (Batch 06 + F-006/R2-7).
   c. force_exit after timeout.
   d. Stop LAN discovery responder.
5. SchedulerPort.stop(timeout=10s):
   a. Stop tick events.
   b. Cancel in-flight jobs cooperatively.
   c. WorkerPool drain.
6. WorkerPool.stop(timeout=10s) — G-10 import worker stop ordering.
7. F-046 unsubscribe change_log subscriber.
8. DatabaseEngine.close() — pool exhausted, WAL checkpoint.
9. Eventing primitive stop.
10. Reliability primitive stop.
11. LoggingBootstrap.stop(timeout=5s) — flush sinks + external reporter LAST.
12. Server PID lock release (LCH-03 WARNING on failure).
13. Single-instance lock release (atexit fallback).
14. sys.exit(exit_code).

LCH-02 thread join check: 2 s timeout + WARNING if uvicorn thread alive.

### 22.5 Client shutdown sequence

Per current 13-step + F-008 + CF-1:
1. User triggers quit (window close → minimize-to-tray policy per Batch 09; explicit Quit menu).
2. Confirm import-active dialog.
3. Set H-01 latch.
4. F-008 `api_client.signal_shutdown()`.
5. CF-1 `change_listener.stop(timeout=2s)` / `EventStreamClient.stop(timeout=2s)`.
6. server_watchdog.stop().
7. UI subscriptions unsubscribe (BaseWindow auto-cleanup).
8. Stop QTimers (F-018 bridge, check_queue, etc.) — MAIN-15 parent ordering.
9. Backup worker wait (F-021 + M-20, 5 s).
10. UI shutdown — null window pre-cleanup (MAIN-10) + window.cleanup() + tray.stop() (TRY-01).
11. LoggingBootstrap.stop() — flush logs + external reporter.
12. Single-instance lock release.
13. qt_app.quit() + sys.exit(exit_code).

### 22.6 Standalone shutdown sequence

Per §11.7:
1. User triggers quit.
2. Confirm import-active.
3. Set H-01 latch.
4. UI subscriptions unsubscribe.
5. Stop QTimers (F-018, etc.).
6. Backup worker wait.
7. UI shutdown — TRY-01 + MAIN-10 + window.cleanup().
8. SchedulerPort.stop(timeout=10s) — G-10 import worker stop.
9. WorkerPool.stop(timeout=10s).
10. DatabaseEngine.close() AFTER workers drained.
11. Eventing primitive stop.
12. Reliability primitive stop.
13. LoggingBootstrap.stop() — flush logs.
14. Single-instance lock release.
15. qt_app.quit() + sys.exit(exit_code).

### 22.7 UI shutdown details

Per UI future + current preserved:
- Batch 09: window close → minimize-to-tray (NOT quit).
- Explicit Quit menu → confirms import-active → calls handle.stop().
- MAIN-15 QTimer parent: timers parented to root for Qt cleanup ordering.
- MAIN-10 null window pre-cleanup: `_app.main_window = None` BEFORE `window.cleanup()` — avoids double-cleanup.
- F-021 backup worker TOCTOU: capture worker_ref BEFORE check.
- M-20 wait for backup worker (5 s).
- TRY-01 tray pre-hide 7-step (preserved per `modules/tray.py:407-443`).

### 22.8 Bounded drain timeouts

Per current + Configuration future:
- WorkerPool drain: 10 s default (G-10).
- write_lock drain: 30 s default (P2 F-11).
- Communication graceful drain: 30 s default (R5-6).
- change_listener stop: 2 s default (CF-1).
- Backup worker wait: 5 s default (M-20).
- Logging flush: 5 s default.
- Per-component override allowed via Configuration.

If drain exceeds timeout: log WARN; proceed; resources MAY remain (e.g., worker threads become daemon and die with process).

### 22.9 No force-kill if data safety risk

Per §2.13 + Snake.md 5.7:
- Workers cancelled cooperatively (CancelToken).
- Bounded drain with timeout.
- After timeout: log WARN; allow process exit (workers die as daemons).
- NEVER `QThread.terminate()` (corrupts SQLite WAL).
- NEVER `os._exit()` from normal shutdown path (atexit not fired).

### 22.10 atexit lock release (preserved)

Per MAIN-13:
- `_release_single_instance_lock` registered at Phase 0.
- Fires on every `sys.exit()` path.
- Releases lock + force-removes file (MAIN-07).
- Best-effort: never raises (MAIN-14 catch-any-exception).

### 22.11 Fatal shutdown errors

Per Logging future:
- If shutdown step itself raises: log ERROR via Logging structured adapter (sinks still up at this phase).
- Continue with remaining steps (do NOT abort shutdown).
- Final flush attempts to capture error in logs + external reporter.

### 22.12 Exit codes

Per Lifecycle future + current:
- 0: normal shutdown.
- 1: fatal startup error (LoggingSetupError, ConfigurationCorruptError, RoleResolutionError, DatabaseUnavailableError standalone, CertificateMismatchError, etc.).
- 2: shutdown timeout (drain exceeded; WARNING).
- 3+: reserved for future.

### 22.13 Forbidden in shutdown

- ❌ `QThread.terminate()`.
- ❌ `os._exit()` from normal shutdown path.
- ❌ Skipping component stops (each registered component MUST receive stop call).
- ❌ Closing Database before workers drained.
- ❌ Flushing logs before final shutdown errors logged.
- ❌ Releasing PID lock before unsubscribe (SRV-08).
- ❌ Out-of-order shutdown (must reverse start order).

### 22.14 Acceptance for shutdown

- [ ] H-01 one-way latch preserved.
- [ ] G-10 import worker stop ordering preserved.
- [ ] R5-6 graceful drain preserved (server).
- [ ] SRV-08 cleanup ordering preserved (server).
- [ ] LCH-02 thread join check preserved (server).
- [ ] F-046 unsubscribe before release preserved (server).
- [ ] F-008 + CF-1 client cleanup preserved.
- [ ] TRY-01 tray cleanup preserved.
- [ ] MAIN-10 null window pre-cleanup preserved.
- [ ] MAIN-13 atexit safety net preserved.
- [ ] No `QThread.terminate()` static check.
- [ ] Test: signal received → graceful shutdown → exit code 0.
- [ ] Test: shutdown timeout → WARN log → exit code 2.

---

## 23. Startup Failure / Recovery Architecture

> **Per CR-04 wrap setup stages + R6-13 + F-002 + F-003 + MAIN-02 + R9-4 + F-009 + LoggingSetupError handling.** Each phase has typed failure handling with transactional rollback.

### 23.1 Failure categories

Per §2.11:
- **Fatal**: LoggingSetupError, ConfigurationCorruptError, RoleResolutionError, missing required secret, server PortBindFailureError, server CertificateError, client server-unreachable / version-mismatch / cert-mismatch, schema mismatch, standalone DB unavailable.
- **Recoverable in-place**: server DB unavailable (InitState set; can retry / restart manually), External Reporting init failed (Sentry disabled but app continues).
- **Recoverable-with-restart**: role change after first-run (clean restart per §12.10).

### 23.2 Per-phase failure handling

| Phase | Component | Fatal failures | Recoverable | Action |
|-------|-----------|----------------|-------------|--------|
| 0 | Single-instance lock | None (second-instance window-bring-to-front is success) | DataDirectoryError, LockPermissionError | Fatal handler + sys.exit(1) |
| 1 | Minimal logging | LoggingSetupError | None | OS-native fatal dialog + sys.exit(1) |
| 2 | Configuration / RoleProfile | ConfigurationCorruptError, RoleResolutionError, missing required secret | First-run wizard cancelled (→ standalone fallback) | Fatal handler OR wizard fallback |
| 3 | Full Logging | None typically | Sentry init failed (continue with Sentry disabled) | Continue with degraded External Reporter |
| 4 | Eventing / Reliability | EventingInitError, ReliabilityInitError | None | Fatal (foundational) |
| 5 | DB / TLS / paths | Server: DB unavailable (RECOVERABLE); Standalone: DB unavailable (FATAL); Server: TLS cert missing (FATAL); Client: server unreachable / cert mismatch (FATAL) | Server DB unavailable: InitState.set, /health 503 | Server: continue with InitState; Standalone / Client: fatal |
| 6 | Services composition | ServiceConstructionError | None | Fatal + rollback Phase 5 |
| 7 | Communication / UI | PortBindFailureError, UI compose error | EventStreamClient init failure (continue degraded) | Fatal + rollback prior phases |
| 8 | Scheduler | R5-5 clock failure, scheduler.start error | None | Fatal + rollback |
| 9 | Readiness | None | None | Should always succeed |

### 23.3 Token / cert invalid

Per Communication §11 + §11.5:
- Server with invalid token: ConfigurationCorruptError → fatal.
- Client with invalid token: 401 → AuthenticationError at Phase 5 health probe → fatal + UI re-pair prompt.
- Client cert fingerprint mismatch: CertificateMismatchError → fatal-closed.

### 23.4 Transactional rollback

Per CR-04 wrap setup stages:
- Each phase wrapped in try/except.
- On phase failure: rollback (stop) prior phases in reverse order.
- Stops are best-effort (component may not be fully constructed).
- Final exit code reflects failure category.

Implementation: `LifecycleHandle.start()` invokes phase functions in order; on exception, invokes registered `on_rollback` callbacks in reverse.

### 23.5 First-run cancelled

Per MAIN-12 preserved + §12.6:
- User cancels first-run wizard at Phase 2.
- Lifecycle: `RoleProfile.role = 'standalone'` minimal config persisted; resume Phase 2 with new config.
- No fatal exit.

### 23.6 Server unavailable for client

Per §10.6:
- Phase 5 health probe fails → CommunicationUnavailableError → fatal + UI dialog "Server unreachable" + sys.exit(1).
- Future option (§31): degraded mode with cached state — open question.

### 23.7 Scheduler start failure

Per current R5-5:
- Server clock sanity fail → fatal.
- Scheduler internal init fail → fatal + rollback Phase 7.

### 23.8 Eventing / Reliability failure

- EventingInitError or ReliabilityInitError at Phase 4 → fatal + rollback Phase 3 (LoggingBootstrap.stop).

### 23.9 UI startup failure

- UI compose error at Phase 7 (client / standalone) → fatal + rollback prior phases.

### 23.10 Diagnostic_id for startup errors

Per Logging future §15.10 + §13.8:
- Each captured startup exception assigned a `diagnostic_id`.
- Logged with full context.
- Surfaced in fatal dialog.

### 23.11 Forbidden in startup failure handling

- ❌ Silent swallowing of startup failures.
- ❌ Continuing after fatal failure (e.g., proceeding to Phase 6 after Phase 5 fatal).
- ❌ Exit code 0 on startup failure.
- ❌ Skipping rollback steps.

### 23.12 Acceptance for startup failure

- [ ] Test: each fatal failure category produces correct exit code + log + dialog.
- [ ] Test: rollback on phase failure stops prior phases in reverse.
- [ ] Test: Server DB unavailable → InitState set, server proceeds, /health 503.
- [ ] Test: Standalone DB unavailable → fatal.
- [ ] Test: Client server unreachable → fatal.
- [ ] Test: First-run cancel → standalone fallback.
- [ ] Test: diagnostic_id present on startup error logs.

---

## 24. Compatibility Shim Lifecycle

> **Per Manifest §6 anti-pattern + Communication §11.2 + UI §31.3 + this §3.2.2.** Compatibility shims have explicit removal gates; no permanent dual architecture.

### 24.1 `_RemoteModule` + sys.modules monkey-patch

**Status**: ACTIVE during migration; RETIRED at gate.

**Lifecycle owns**: shim install timing (currently at module-load before UI imports). In target, shim install is invoked from `compose_client()` during migration; eliminated at gate.

**Removal gate**:
- All UI screens consume `UiServiceGateway` (per UI future §7).
- Zero `_RemoteModule` references outside `compatibility/legacy_remote_module.py`.
- Zero `sys.modules['modules.X']` mutations outside `compatibility/legacy_proxy_install.py`.
- CI removal-gate-check: per UI future §26.6 (cross-reference).

**At gate**: MAIN-11 late-wizard restart + `TRADEM_LATE_WIZARD_RESTART_ENV` env loop guard retired (root cause eliminated).

### 24.2 Legacy `/rpc` endpoint

**Status**: ACTIVE during migration; RETIRED at gate.

**Lifecycle owns**: when legacy `/rpc` is exposed (only when compatibility flag enabled in Configuration).

**Removal gate**: All clients on ApiClient typed methods (per Communication future §10).

### 24.3 `/changes` long-poll fallback

**Status**: ACTIVE during migration; RETIRED at gate.

**Lifecycle owns**: when legacy `/changes` is exposed.

**Removal gate**: All clients on EventStreamClient SSE (per Communication future §15).

### 24.4 Daemon-thread uvicorn launch

**Status**: ACTIVE during migration; RETIRED at gate.

**Lifecycle owns**: current `server/launcher.py:687-703` daemon-thread launch — used in standalone-mode in-process server (compatibility) AND in development mode.

**Removal gate**:
- Standalone mode uses StandaloneGateway directly (no HTTP loopback) per UI §7.3.
- Server mode runs as separate process (Windows Service / console / supervisor child) per §25.

**At gate**: current `server/launcher.py` retired or rewritten as separate-process entrypoint.

### 24.5 Tray-coupled scheduler

**Status**: ACTIVE during migration; RETIRED at gate.

**Lifecycle owns**: scheduler boot ordering.

**Removal gate**:
- Scheduler emits typed events; UI tray subscribes via injected EventSubscriber.
- Zero `scheduler → tray.show_balloon` direct calls (per Manifest §6 anti-pattern + §29.4).

### 24.6 QTimer daily reset on client

**Status**: RETIRE at first migration step that moves daily reset to Services & Jobs.

**Lifecycle owns**: client `check_queue` 1000 ms timer that processes daily reset flag (currently `main.py:2233-2271`).

**Removal gate**: Daily reset orchestration moved to Services & Jobs (per §3.2.5 + §20.6); client no longer schedules reset.

### 24.7 MAIN-11 late-wizard restart workaround

**Status**: ACTIVE during migration; RETIRED at gate (along with `_RemoteModule` per §24.1).

**Lifecycle owns**: env loop guard `TRADEM_LATE_WIZARD_RESTART_ENV`.

**Removal gate**: Gateway pattern eliminates underlying issue; restart no longer needed for role change.

### 24.8 DIAG-HTTPS tracer mirror

**Status**: ACTIVE; semantics owned by Logging per Manifest §4.15.

**Lifecycle owns**: process-wide install hook (currently `main.py:2403-2430`); future moves to Logging-owned single contract per Logging future §24.10.

**Cleanup condition** (not strict removal gate): when rogue non-loopback HTTP caller identified and removed.

### 24.9 SHOW-SPY tracer

**Status**: ACTIVE during development; env-gated `TRADEM_SHOW_SPY` per F-01 R3.

**Lifecycle owns**: install hook in client / standalone composition.

**Removal gate**: when production builds disable env var; tracer becomes opt-in development tool only.

### 24.10 Compatibility shim lifecycle policy

For each shim:
1. Lifecycle starts shim only under compatibility mode (Configuration flag `compatibility_<name>_enabled`).
2. CI removal-gate-check: shim file used only by `compatibility/` consumers.
3. No new code may import / depend on shim.
4. At removal gate condition met: CI emits warning; merge with explicit acknowledgment.
5. After 1 release cycle (operator visibility window): shim deleted; CI removes the gate check.

### 24.11 Forbidden in compatibility shim handling

- ❌ Permanent dual architecture (shims as target).
- ❌ New production code depending on a shim.
- ❌ Shims lacking removal gate.
- ❌ Shims lacking CI removal-gate-check.
- ❌ Shims modifying the shim's removal condition implicitly.

### 24.12 Acceptance for compatibility shim lifecycle

- [ ] Each shim documented with removal gate condition.
- [ ] CI removal-gate-check active for each shim.
- [ ] Test: production code (non-`compatibility/`) does not import shim modules.
- [ ] Test: removal gate triggers warning when condition met.

---

## 25. Process / Packaging / Deployment Architecture

> **Per Manifest §4.4 OS startup integration + §31 open question (Windows Service vs console).** Lifecycle defines requirements; final packaging decision deferred to open question §31.

### 25.1 Server process shape

- **Headless**: no PyQt / tray dependency at runtime.
- **Long-running**: typically started by service supervisor (Windows Service Manager, systemd, etc.) OR launched manually from console.
- **Single instance per machine**: server PID lock per §26.6.
- **Restart policy**: external supervisor decides restart on crash.
- **Working directory**: server-specific data path (Configuration provides).
- **Logs path**: Configuration's `logs.server.dir`.

### 25.2 Client process shape

- **Desktop GUI**: PyQt6 application.
- **Single instance per user**: msvcrt.locking on Windows (cross-platform per §31).
- **Started by user**: typically from Start Menu / desktop icon.
- **Working directory**: per-user `LOCALAPPDATA`.
- **Logs path**: Configuration's `logs.client.dir`.

### 25.3 Standalone process shape

- Same as client (desktop GUI, per-user single instance, manual launch).
- Includes server-side components in-process.

### 25.4 Windows desktop app

Per current PyInstaller frozen build:
- Single `.exe` per role (`TrademarkMonitor-Server.exe`, `TrademarkMonitor-Client.exe`, `TrademarkMonitor-Standalone.exe` — naming TBD).
- Or single `.exe` with role flag (`TrademarkMonitor.exe --role=client`).
- Frozen build detected via `getattr(sys, 'frozen', False)`.

### 25.5 Possible Windows Service / console server

Per §31 open question:
- **Option A**: Windows Service (`TrademarkMonitorServer`) — registered via `pywin32` + `win32serviceutil`. Auto-restart by Service Manager.
- **Option B**: Console process supervised externally (e.g., NSSM, supervisord).
- **Option C**: Both — Windows Service installer wraps console executable.

Lifecycle's requirement: server process MUST work in either mode without code changes (only entrypoint differs).

### 25.6 Local development mode

- Developer runs `python main_standalone.py` or `python main_client.py --role=standalone`.
- Same Lifecycle code; Configuration provides dev-specific values (DB path, log level DEBUG).

### 25.7 Frozen executable behavior

Per current MAIN-01 + F-008:
- Frozen build sets working directory to install path; Lifecycle resolves DATA_DIR / LOGS_DIR via Configuration (NOT `__file__`-relative).
- Frozen build's stderr may not be visible (no console attached) — Logging's stderr sink fallback via Windows MessageBoxW handler for fatal pre-Logging errors.

### 25.8 Working directory / path handling

Per Configuration future:
- Configuration provides typed path views (`paths.logs_dir`, `paths.data_dir`, `paths.backups_dir`).
- Lifecycle consumes; never resolves paths from `__file__` or `sys._MEIPASS`.

### 25.9 Logs / config / data directories

Per Configuration future:
- `logs_dir`: per-role default (server: shared install path or service-specific; client: `LOCALAPPDATA`).
- `data_dir`: server-shared OR per-user.
- `backups_dir`: server-shared (UNC path validated per F-012 SMB invariant).

### 25.10 Process exit codes

Per §22.12:
- 0: normal shutdown.
- 1: fatal startup error.
- 2: shutdown timeout.
- 3+: reserved.

### 25.11 Service supervisor expectations

- Service supervisor (Windows Service Manager / systemd / NSSM) expects:
  - Process responds to SIGTERM / Ctrl+C with graceful shutdown.
  - Process exits within reasonable timeout (configurable; default 30 s).
  - Process restarts cleanly after crash.
  - Process does NOT block on user input (server only).

### 25.12 Forbidden in packaging

- ❌ Server requiring console attached (must work as service).
- ❌ Server blocking on user input (no QMessageBox in `compose_server()`).
- ❌ Client running as system service (per-user only).
- ❌ Hardcoded paths in Lifecycle (Configuration provides).

### 25.13 Acceptance for packaging

- [ ] Test: server boots without console attached (e.g., `pythonw.exe main_server.py`).
- [ ] Test: server SIGTERM → graceful shutdown within 30 s.
- [ ] Test: frozen build resolves paths correctly.
- [ ] Static check: server entrypoint zero `print()` calls, zero `input()` / `getpass()` calls (Configuration provides values).
- [ ] Open question §31 — final Windows Service vs console decision.

---

## 26. Single Instance / Multi-Instance / Locks

> **Per Manifest §5 row "single-instance lifecycle" + MAIN-01..14 + F-06 server PID lock.** Lifecycle owns lock primitives and IPC for multi-instance coordination.

### 26.1 Client / Standalone single-instance

- **Mechanism**: `msvcrt.locking(LK_NBLCK)` on Windows on `BASE_DIR/TrademarkMonitor.lock` (cross-platform pending §31).
- **File path**: `BASE_DIR/TrademarkMonitor.lock` with fallback to `%TEMP%/TrademarkMonitor.lock` (MAIN-01).
- **Show-signal**: `BASE_DIR/show.signal` — second-instance writes; existing instance polls and brings window to front.
- **Stale-lock takeover**: MAIN-04 — if existing PID dead, take over.
- **Release**: atexit + force-remove file (MAIN-13 + MAIN-07).

### 26.2 Server single-instance (PID lock)

Per F-06:
- **Mechanism**: separate PID lock per server-mode requirement (currently `server/launcher.py:510`).
- **File path**: server-specific (Configuration provides).
- **Stale takeover**: PID alive check (similar to MAIN-04).
- **Release**: SRV-08 ordering — drain → unsubscribe → release.

### 26.3 Lock path resolution

Per MAIN-01:
- Primary: `BASE_DIR/TrademarkMonitor.lock`.
- Fallback: `%TEMP%/TrademarkMonitor.lock` (when BASE_DIR not writable on PyInstaller frozen build).
- Configuration provides BASE_DIR; Lifecycle resolves with fallback.

### 26.4 Stale-lock takeover (MAIN-04)

1. Try to acquire `LK_NBLCK`.
2. On failure: read existing PID from lock file (MAIN-03 — write before truncate).
3. Check `_is_process_alive(existing_pid)` — Windows-specific (per Lifecycle's platform adapter).
4. If dead: log WARNING + take over (acquire lock + write own PID).
5. If alive: refuse acquire + write show-signal to existing instance + exit gracefully.

### 26.5 Lock acquire algorithm

Per current `_acquire_single_instance_lock` line 671:
1. `_get_lock_path()` — primary or fallback per MAIN-01.
2. `os.open(O_RDWR | O_CREAT)`.
3. `msvcrt.locking(fd, LK_NBLCK, 1)` — non-blocking exclusive byte lock.
4. On success:
   a. Read existing PID before truncate (MAIN-03).
   b. Stale check (MAIN-04).
   c. `os.lseek + ftruncate + write_pid + fsync`.
   d. Stash on `LifecycleHandle._lock_handle` and `_lock_path` (NOT module globals per §28.5).
5. On failure (MAIN-14 catch ANY exception): log WARN + write show-signal + return False.

### 26.6 Server PID lock (separate)

Per F-06:
- Distinct from client/standalone lock.
- Path: server-specific (e.g., `BASE_DIR/TrademarkMonitor-Server.pid`).
- Used by server `compose_server()` only.
- Same algorithm: msvcrt.locking on Windows; cross-platform fcntl on Unix per §31.
- SRV-08 release ordering.

### 26.7 Show-signal IPC

Per MAIN-05:
- Second-instance writes timestamp to `BASE_DIR/show.signal`.
- Existing instance polls (currently `check_queue` 1000 ms; future: file-watcher OR named pipe per §31).
- Bring-window-to-front via UI's window manager.

### 26.8 Database / shared file lock

Per Database future:
- Database owns its own connection pool locks.
- File locks for shared SMB paths (F-012 SMB invariant) handled by file storage layer per Manifest §5 row "atomic import".

### 26.9 Behavior if another instance exists

- Client / Standalone: gracefully exit (write show-signal; no error).
- Server: refuse to start; log ERROR; sys.exit(1).

### 26.10 Safe error display / logging

- Lock acquire failure due to permission: WARN + native dialog (if UI available) + sys.exit(1).
- Lock acquire failure due to existing instance alive: graceful exit (no error dialog; no log error; informational only).

### 26.11 Cross-platform support

Per §31 open question:
- Current: Windows-only (msvcrt.locking).
- Future: cross-platform via abstraction (`SingleInstanceLock` Protocol with platform-specific implementations: Windows msvcrt, Unix fcntl, macOS fcntl).
- Decision deferred per §31.

### 26.12 Forbidden in single-instance / locks

- ❌ Multiple servers owning same DB.
- ❌ Client acting as server accidentally (different lock files prevent).
- ❌ Race during startup (atomic LK_NBLCK ensures).
- ❌ Lock release without atexit safety net (MAIN-13 preserved).
- ❌ Hardcoded lock paths (Configuration provides).

### 26.13 Acceptance for single-instance / locks

- [ ] F-06 server PID lock preserved.
- [ ] MAIN-04 stale-lock takeover preserved.
- [ ] MAIN-13 atexit fires on every sys.exit() path.
- [ ] MAIN-01 BASE_DIR + %TEMP% fallback preserved.
- [ ] Test: second-instance attempt → show-signal + bring window to front.
- [ ] Test: stale lock from dead PID → takeover.
- [ ] Test: server PID lock preserved with SRV-08 ordering.

---

## 27. Observability of Lifecycle

> **Per Logging future §17.4 + §27.2.** Logging owns log schema; Lifecycle emits structured logs via Logging adapter.

### 27.1 Startup phase logs

Each phase emits structured log records:
- `event_name='lifecycle.phase.started'` with `phase=<name>`, `phase_number=<int>`, `role=<server|client|standalone>`.
- `event_name='lifecycle.phase.completed'` with `phase`, `duration_ms`.
- `event_name='lifecycle.phase.failed'` with `phase`, `error_class`, `redacted_error`, `diagnostic_id`.

### 27.2 Shutdown phase logs

- `event_name='lifecycle.shutdown.started'` with `signal_received=<name|None>`.
- `event_name='lifecycle.shutdown.phase.completed'` with `phase`, `duration_ms`.
- `event_name='lifecycle.shutdown.completed'` with `total_duration_ms`, `exit_code`.
- `event_name='lifecycle.shutdown.timeout'` with `phase`, `timeout_ms`.

### 27.3 Duration metrics

- `tradem_lifecycle_phase_duration_ms{phase=,role=}` (histogram-like; first impl: log values).
- `tradem_lifecycle_shutdown_duration_ms{role=}`.
- `tradem_lifecycle_startup_failure_total{phase=,role=}` (counter).

### 27.4 Readiness transitions

- `event_name='lifecycle.readiness.changed'` with `from`, `to`, `reason`.

### 27.5 Component start / stop events

- `event_name='lifecycle.component.start'` with `component_name`.
- `event_name='lifecycle.component.stop'` with `component_name`, `duration_ms`.

### 27.6 Startup failure diagnostic_id

Per Logging future §15.10:
- Each captured startup exception assigned `diagnostic_id`.
- Logged with `event_name='lifecycle.phase.failed'`.

### 27.7 Component failure events

- `event_name='lifecycle.component.failed'` with `component_name`, `error_class`, `redacted_error`.

### 27.8 No secrets in lifecycle logs

Per Logging future §11:
- Lifecycle logs go through Redactor.
- No DB credentials, tokens, salt, cert keys in logs.
- Path tokens applied (BASE_DIR → `{BASE_DIR}` etc.).

### 27.9 Lifecycle observability via Logging contracts only

- Lifecycle does NOT define its own log schema.
- Lifecycle does NOT bypass Redactor.
- Lifecycle does NOT define its own metric endpoint.

### 27.10 Forbidden in lifecycle observability

- ❌ Bypassing Logging contract.
- ❌ Logging secrets / credentials.
- ❌ Free-form `event_name` not in Logging registry.
- ❌ Direct file write to log file.

### 27.11 Acceptance for lifecycle observability

- [ ] Test: each phase emits start + completed/failed log.
- [ ] Test: shutdown emits started + per-phase completed + completed/timeout log.
- [ ] Test: diagnostic_id present on phase.failed records.
- [ ] Static check: zero `print()` in `07_lifecycle/`.
- [ ] Static check: zero raw token / password / salt in any log call.

---

## 28. Dependency Injection / Component Registry

> **Per Architecture Rules §7.1 + §3.7 globals/comment-only contracts forbidden.** Explicit role-specific composition functions; component registry; constructor injection; no service locator.

### 28.1 ComponentRegistry

```
class LifecycleComponent(Protocol):
    """Each layer / sub-component exposing start/stop is a LifecycleComponent."""

    name: str
    start_dependencies: tuple[str, ...]   # names of components that must start first
    role_applicability: tuple[Role, ...]  # ('server',), ('client',), ('standalone',), or all

    def start(self, handle: 'LifecycleHandle') -> StartResult: ...
    def stop(self, handle: 'LifecycleHandle', timeout_seconds: float) -> StopResult: ...
    def health_contribution(self) -> HealthCheck | None: ...   # optional
```

```
class ComponentRegistry:
    """Closed-list registry of LifecycleComponents per role."""

    def register(self, component: LifecycleComponent) -> None: ...
    def for_role(self, role: Role) -> tuple[LifecycleComponent, ...]: ...
    def topological_order(self, role: Role) -> tuple[LifecycleComponent, ...]: ...
```

### 28.2 LifecycleHandle

```
@dataclass
class LifecycleHandle:
    """Encapsulates per-role runtime state. NO module-level globals."""

    role: Role
    config_views: ConfigViews
    components: tuple[LifecycleComponent, ...]
    init_state: InitState
    logging_bootstrap: LoggingBootstrap
    eventing_primitive: EventingPrimitive
    reliability_primitive: ReliabilityPrimitive
    # Per-component refs as needed:
    database_engine: DatabaseEngine | None       # server/standalone only
    application_services: ApplicationServiceRegistry | None
    communication_server: CommunicationServer | None
    communication_client: CommunicationClient | None
    ui_handle: UiHandle | None                   # client/standalone only
    scheduler_port: SchedulerPort | None
    worker_pool: WorkerPool | None
    tray_handle: TrayHandle | None
    # Lock state:
    _instance_lock_handle: object | None         # OS lock handle
    _instance_lock_path: Path
    _server_pid_lock_handle: object | None       # server only
    # Shutdown state:
    _shutting_down: bool                         # H-01 latch
    _shutdown_signal: str | None
    # ...

    def start(self) -> StartResult: ...
    def stop(self, timeout_seconds: float = 30.0) -> StopResult: ...
    def wait_for_shutdown_signal(self) -> None: ...
    def show_fatal_dialog(self, error: BaseException) -> None: ...
    def exit_code_for_error(self, error: BaseException) -> int: ...
    def exit_code_for_shutdown(self) -> int: ...
```

### 28.3 Composition functions

```
def compose_server(config: LifecycleBootstrapConfig) -> LifecycleHandle:
    """Server-mode composition root.

    Constructs all server-applicable components in dependency order.
    NO PyQt imports in this function's import graph.
    """
    handle = LifecycleHandle(role='server', ...)
    # Phase 0: lock + atexit + module-stage excepthook
    # Phase 1: minimal logging
    # Phase 2: configuration / role validation
    # Phase 3: full logging + Sentry + InitState
    # Phase 4: Eventing + Reliability primitives
    # Phase 5: Database (server-side)
    # Phase 6: Application Services + WorkerPool
    # Phase 7: Communication server
    # Phase 8: Scheduler
    # Phase 9: readiness=true
    return handle


def compose_client(config: LifecycleBootstrapConfig) -> LifecycleHandle:
    """Client-mode composition root.

    Constructs all client-applicable components.
    NO Database imports in this function's import graph.
    """
    handle = LifecycleHandle(role='client', ...)
    # Phases 0-4 + 5 (client-specific: ApiClient init + health probe)
    # Phase 7: EventStreamClient + UI
    # Phase 9: readiness=true
    return handle


def compose_standalone(config: LifecycleBootstrapConfig) -> LifecycleHandle:
    """Standalone-mode composition root.

    Constructs server-side + UI in one process; uses StandaloneGateway.
    """
    handle = LifecycleHandle(role='standalone', ...)
    # Phases 0-6
    # Phase 7: UI compose with StandaloneGateway (no Communication server)
    # Phase 8: Scheduler
    # Phase 9: readiness=true
    return handle
```

### 28.4 Constructor injection direction

Per Architecture Rules §2:
- All cross-component dependencies passed via constructor parameters.
- NO global / module-level service locator.
- NO `_app` ~25 globals (eliminated per §3.2.1 + §28.5).

Example:
```
case_app_service = CaseApplicationService(
    repository=case_repository,
    bl=bl_contract,
    event_publisher=eventing.publisher,
    reliability=reliability_primitive,
    policy_provider=policy_provider,
)
```

### 28.5 No global authoritative state

Per Architecture Rules §7.1:
- All previous `_app.X` globals encapsulated as `LifecycleHandle` private attributes.
- Lock handles, shutdown latch, daily reset state (moved to Services & Jobs), etc.
- NO `globals()['_logger_initialized'] = True` mutation (per Logging future §29).
- NO `_app` module-level container.

### 28.6 Failure rollback

Per CR-04 + §23.4:
- `LifecycleHandle.start()` invokes phase functions in order.
- On phase failure: invokes registered `on_rollback` callbacks in reverse.
- Stops are best-effort.

### 28.7 No service locator anti-pattern

- ❌ Global registry from which components retrieve dependencies.
- ❌ `ServiceLocator.get('case_application_service')` pattern.
- ❌ DI container with magic resolution (e.g., `dependency-injector` library).

Use explicit constructor injection.

### 28.8 Decision: explicit composition functions vs generic DI container

**Decision (final)**: explicit role-specific composition functions (`compose_server`, `compose_client`, `compose_standalone`) — NOT a generic DI framework.

**Rationale**:
- Three roles → three functions; clear, readable, debugger-friendly.
- No magic resolution; no metadata.
- Static analysis tools can verify dependency direction.
- Eliminates `_app` globals + sys.modules monkey-patch + service locator anti-patterns.

**Rejected alternatives**:
- ❌ Generic DI container (e.g., `dependency-injector`) — magic resolution; harder to debug; hides dependencies.
- ❌ Magic auto-wiring framework — same issues + framework lock-in.

### 28.9 Forbidden in DI / composition

- ❌ Service locator pattern.
- ❌ Magic auto-wiring DI framework.
- ❌ Module-level globals as authoritative state.
- ❌ `globals()[...] = ...` mutation.
- ❌ Lookup-by-name component retrieval at runtime.

### 28.10 Acceptance for DI / component registry

- [ ] Three composition functions defined (`compose_server`, `compose_client`, `compose_standalone`).
- [ ] Each component implements `LifecycleComponent` Protocol.
- [ ] All cross-layer dependencies passed via constructor.
- [ ] Static check: zero module-level `_app` globals in Lifecycle.
- [ ] Static check: zero `globals()[...] = ...` mutations.
- [ ] Static check: zero `Service Locator.get(...)` patterns.
- [ ] Test: each composition function produces working `LifecycleHandle`.

---

## 29. Static / CI Enforcement

> **Per Architecture Rules §3 + §7 + Manifest §6 anti-patterns + per-section Forbidden subsections.** Static checks gate boundary violations before code lands.

### 29.1 Forbidden patterns (CI greps fail build)

| Pattern | Where | Reason | Tool |
|---------|-------|--------|------|
| `from PyQt6` | Server entrypoint + `compose_server()` import graph | Server is headless | grep + import-linter |
| `from ui.windows` | Server import graph | Same | grep |
| `import database` (mutating) | Client entrypoint + `compose_client()` import graph | Client never starts DB | grep |
| `database.X(...)` startup call | Client | Same | AST |
| `from modules import scheduler` | Client | Client doesn't run scheduler | grep |
| `_RemoteModule` | Outside `compatibility/legacy_remote_module.py` | Manifest §6 anti-pattern | grep + path allowlist |
| `sys.modules['modules.X']` | Outside `compatibility/legacy_proxy_install.py` | Manifest §6 anti-pattern | grep |
| `daemon=True` for `threading.Thread` running uvicorn | Inside desktop UI process | Manifest §6 anti-pattern | AST |
| `from modules import tray` | Scheduler files (`modules/scheduler.py` future location) | Tray-coupled scheduler anti-pattern | grep |
| `from modules import notifier` (PyQt-importing) | Scheduler files | Same | grep |
| `from server import rpc_app` | Scheduler / Lifecycle internal | Manifest §6 anti-pattern | grep |
| `from utils import app_config` (raw) | `07_lifecycle/` | Configuration boundary | grep |
| `from utils import settings_db` (raw) | `07_lifecycle/` | Same | grep |
| `from utils import setting_keys` (raw) | `07_lifecycle/` | Same | grep |
| `from utils import secret_store` (raw) | `07_lifecycle/` | SecretProvider boundary | grep |
| `os.environ.get(` | `07_lifecycle/` (except via approved env-source adapter) | Configuration boundary | grep |
| `getpass.getuser(` | `07_lifecycle/` (except via IdentityContext factory) | IdentityContext via Configuration | grep |
| Raw SQL string (`SELECT|INSERT|UPDATE|DELETE|CREATE|DROP`) | `07_lifecycle/` | Database boundary | regex |
| `business_logic.X` direct call | `07_lifecycle/` | BL via Application Service | grep |
| `@app.get` / `@router.get` / FastAPI route | `07_lifecycle/` | Communication boundary | grep |
| `print(` | Production code (server entrypoint must never print) | Use Logging | grep |
| `globals()[` mutation | `07_lifecycle/` | Architecture Rules §7.1 | grep |
| Module-level `_app` container | `07_lifecycle/` | Architecture Rules §7.1 + §28.5 | AST |
| `QThread.terminate()` | Anywhere | Snake.md 5.7 + UI §21.6 | grep |
| `os._exit(` from normal shutdown | `07_lifecycle/` | atexit not fired | AST |
| `_logger_initialized` global write outside Logging | Anywhere | Logging future | grep |
| `sentry_sdk.init(...)` outside Logging adapter | Anywhere | Logging future §16 | AST |
| Comment-only invariant (`# F-NN: ...`) as sole protection | Anywhere | Architecture Rules §7.2 | code-review process |
| New `MAIN-NN` marker | Codebase | LCH-NN namespace per Manifest §8 | manual review |
| ContextVar identity authority read | Anywhere | Communication §11.10 corrected + Logging §10.4 | AST |

### 29.2 Module size enforcement

- Per-file warning: > 500 lines.
- Per-file failure: > 800 lines.
- Forces decomposition (eliminates 3,014-line `main.py` monolith).

### 29.3 Boundary import enforcement

`import-linter` config:
- `07_lifecycle/main_server.py` does NOT import `01_ui/*`, `from PyQt6`, `from modules import tray`.
- `07_lifecycle/main_client.py` does NOT import `02_database/*` startup paths, `services.scheduler`, `services.maintenance`.
- `07_lifecycle/compose_*.py` consume only typed Configuration views — no raw `app_config.json` reads.
- Scheduler files do NOT import `tray`, `ui.*`, `rpc_app`.
- `services/*` does NOT import `ui/*` (per UI §29.3).
- Communication routes do NOT live in `07_lifecycle/`.

### 29.4 Server mode CI checks

- `compose_server()` static analysis: zero PyQt imports across full import graph.
- `main_server.py` smoke boot: process boots without `PyQt6` package installed.
- Server zero `print()` calls (Logging owns).

### 29.5 Client mode CI checks

- `compose_client()` static analysis: zero `database.X` startup calls.
- `main_client.py` smoke boot: process boots without DB driver imported.
- Client zero scheduler.start invocations.

### 29.6 Compatibility shim removal-gate-check

Per §24.10:
- For each shim: if condition met → CI emits warning; merge requires explicit acknowledgment.
- After 1 release cycle: shim deleted.

### 29.7 Forbidden in static / CI

- ❌ Disabling a CI check without explicit approval marker.
- ❌ Adding a forbidden pattern to allow-list without approval.
- ❌ AST guard regression.

### 29.8 Acceptance for static / CI

- [ ] Each row in §29.1 covered by CI rule.
- [ ] CI fails build on any forbidden pattern.
- [ ] Module size warnings + failures enforced.
- [ ] `import-linter` config covers per-role import graph.
- [ ] Server smoke boot test in CI (no PyQt installed).
- [ ] Client smoke boot test in CI (no DB driver).
- [ ] Compatibility shim removal gates active.

---

## 30. Testing Blueprint

> **Per Architecture Rules §4.5 acceptance + spec §30.** Categories: unit, integration, role-mode smoke, failure-injection, static / CI, Windows / frozen smoke, shutdown timing, client/server smoke.

### 30.1 Test categories

| Category | Description | Where |
|----------|-------------|-------|
| **Unit** | Per-component logic (LifecycleHandle, ComponentRegistry, lock acquire algorithm) | `tests/unit/lifecycle/` |
| **Integration** | Full role-specific composition end-to-end | `tests/integration/lifecycle/` |
| **Role-mode smoke** | Each role boots successfully in isolation | `tests/smoke/lifecycle/` |
| **Failure-injection** | DB unavailable / port bind fail / wizard cancel / signal mid-boot | `tests/failure_injection/lifecycle/` |
| **Static / CI** | grep + AST + import-linter | `tests/static/lifecycle/` |
| **Windows / frozen smoke** | PyInstaller frozen build boots in each mode | `tests/frozen/lifecycle/` |
| **Shutdown timing** | Bounded drain + reverse order + force-kill prevention | `tests/timing/lifecycle/` |
| **Client/server smoke** | Distributed deployment: client connects to server; correlation_id chain | `tests/integration/distributed/` |

### 30.2 Per-guarantee test matrix

| Guarantee | Test type | What it proves | Required before coding? |
|-----------|-----------|-----------------|--------------------------|
| Server boots headless without PyQt | Smoke + static | `pip uninstall PyQt6`; run `main_server.py`; boots | YES |
| Client boots without DB connection | Smoke + static | DB driver not imported on client | YES |
| Standalone uses Gateway / Services not UI→DB | Static | UI imports zero Repository | YES |
| Startup order enforced | Integration | Out-of-order phase invocation detected | YES |
| Shutdown reverse order | Integration | Components stopped in reverse start order | YES |
| Readiness false until DB / Services ready | Integration | /health 503 until Phase 9 | YES |
| DB failure prevents server readiness | Failure-injection | InitState.set + /health 503 | YES |
| Communication failure rolls back startup | Failure-injection | Phase 7 fail → Phase 5/6 rolled back | YES |
| Scheduler starts only in server / standalone | Smoke | Client mode → scheduler.start NOT invoked | YES |
| Client does not start scheduler jobs | Static + smoke | Client zero scheduler imports | YES |
| Worker drain bounded | Timing | WorkerPool.stop within timeout; no force-kill | YES |
| No forced terminate | Static | No `QThread.terminate()` calls | YES |
| Logging captures startup failure | Integration | Phase 1 fail → fatal dialog + exit code 1 | YES |
| FirstRun cancellation stops boot safely | Integration | Wizard cancel → standalone fallback | YES |
| Token / cert invalid blocks client | Failure-injection | Cert mismatch → fatal-closed | YES |
| Role change requires safe restart | Integration | Role change → restart prompt; clean restart | YES |
| No `_RemoteModule` outside compatibility | Static | Grep: `_RemoteModule` only in `compatibility/` | YES |
| No uvicorn daemon thread inside desktop UI | Static | Server runs as separate process | YES |
| Server shutdown closes DB after jobs / requests drained | Timing | G-10 + R5-6 + SRV-08 ordering | YES |
| Logs flushed last | Timing | Logging.stop() invoked after all other components | YES |
| F-002 server startup validation | Integration | 5 s wait + worker_exc check | YES |
| F-26 plaintext refusal | Integration | Non-loopback host without cert → fatal | YES |
| SRV-TLS-RACE actual_bind_host | Integration | TLS auto-gen with correct hostname | YES |
| F-046 unsubscribe before release | Timing | change_log subscriber retired before pid release | YES |
| LCH-02 thread join check | Timing | 2 s join + WARNING if alive | YES |
| LCH-03 release failure WARNING | Failure-injection | PID release fail → WARN log | YES |
| F-008 + CF-1 client cleanup | Timing | api_client + change_listener stop within bounds | YES |
| TRY-01 tray cleanup | Integration | 7-step pre-hide ordering preserved | YES |
| MAIN-13 atexit safety net | Integration | atexit fires on every sys.exit() | YES |
| MAIN-04 stale-lock takeover | Failure-injection | Stale PID → takeover succeeds | YES |
| MAIN-01 BASE_DIR + %TEMP% fallback | Frozen smoke | PyInstaller frozen boots with read-only BASE_DIR | YES |
| MAIN-02 fail-closed corrupt config | Failure-injection | Corrupt config → fatal | YES |
| R9-4 invalid role | Failure-injection | Invalid role string → fatal | YES |
| R6-13 init_error visibility | Integration | DB fail → /rpc 503 + /health 503 | YES |
| F-018 signal bridge | Integration | SIGINT delivered via QTimer bridge in client/standalone | YES |
| F-12 main-thread daily reset | Integration | Daily reset (in Services & Jobs) executes on main thread | YES |
| H-01 one-way latch | Integration | Re-entrant shutdown returns immediately | YES |
| Component registry topological start | Integration | Components started in dependency order | YES |
| Component registry reverse stop | Integration | Components stopped in reverse order | YES |
| Cross-platform readiness (open §31) | Smoke | Lock acquisition cross-platform if implemented | OPEN |

### 30.3 Test infrastructure

- **MockComponentRegistry**: synthetic components for ordering tests.
- **FakeLoggingBootstrap**: records phase invocations.
- **FakeDatabaseEngine** / **FakeCommunicationServer**: simulate startup / shutdown without real DB or HTTP.
- **SignalInjector**: simulates SIGINT / SIGTERM delivery.
- **FrozenBuildTestHarness**: spawns PyInstaller-built executable; checks exit codes.
- **DistributedTestHarness**: spawns server process + client process; verifies correlation_id chain.

### 30.4 Acceptance for testing blueprint

- [ ] Per row in §30.2: at least one passing test in appropriate category.
- [ ] Server headless smoke runs in CI.
- [ ] Client no-DB smoke runs in CI.
- [ ] Frozen build smoke runs (Windows-only initially; cross-platform per §31).
- [ ] Shutdown timing tests verify bounded drain.

---

## 31. Open Questions

> **Per Architecture Rules §8.1 + spec §31.** Only genuinely unresolved questions; each with why-not-decidable + what resolves + blocks-coding status + owner.

### 31.1 Windows Service vs console server packaging

**Why not decidable now**: §25.5 lists three options (Windows Service via `pywin32`, console process under supervisor, both). Operator preferences + deployment infrastructure + restart policy needs unknown.

**What resolves**: operations / IT preference + production deployment requirements.

**Blocks coding?**: NO — Lifecycle's `compose_server()` is process-shape-agnostic; both options invoke the same composition function.

**Owner**: Operations + Lifecycle.

### 31.2 Optional server operational tray / status UI

**Why not decidable now**: §9.5 leaves optional. Operator preference unknown.

**What resolves**: operator feedback; production deployment requirements.

**Blocks coding?**: NO — server core boots without tray; optional UI is separate concern.

**Owner**: Operations + UI.

### 31.3 Exact shutdown timeout values

**Why not decidable now**: §22.8 provides defaults (30 s drain, 10 s worker stop, 5 s log flush, 2 s change_listener). Optimal values depend on production data volume + network conditions.

**What resolves**: production telemetry on shutdown duration.

**Blocks coding?**: NO — defaults acceptable initially; configurable.

**Owner**: Operations + Lifecycle.

### 31.4 Process supervisor expectations

**Why not decidable now**: §25.11 lists generic expectations. Specific supervisor (NSSM / supervisord / systemd / Windows Service Manager) chosen per §31.1.

**What resolves**: operations decision per §31.1.

**Blocks coding?**: NO — generic expectations satisfied.

**Owner**: Operations.

### 31.5 Role-change restart policy

**Why not decidable now**: §12.10 specifies clean restart on role change. Whether to support in-process role transition (e.g., from standalone to client without restart) is open.

**What resolves**: UX feedback + complexity assessment.

**Blocks coding?**: NO — clean restart is acceptable initial.

**Owner**: UI + Lifecycle.

### 31.6 Whether standalone remains long-term or migration-only

**Why not decidable now**: standalone uses same boundary contracts as distributed (§11). Whether standalone is a permanent deployment mode OR migration-only stepping stone toward distributed is open.

**What resolves**: deployment strategy decision (single-PC users vs multi-user network).

**Blocks coding?**: NO — `compose_standalone()` is functional; can be deprecated later if standalone retires.

**Owner**: Product + Operations.

### 31.7 PostgreSQL / server dependency packaging

**Why not decidable now**: per Database future, PostgreSQL migration is a major decision. How PostgreSQL is provisioned (bundled installer, separate IT install, cloud-managed) is open.

**What resolves**: deployment / IT decision per Database future.

**Blocks coding?**: NO — Lifecycle's composition is DB-agnostic (consumes typed `DatabaseConfig`).

**Owner**: Database + Operations.

### 31.8 DR drill final executor — RESOLVED by Batch 16

**Resolution (Manifest §4.14 — confirmed by Batch 16)**: DR drill **execution / orchestration / scheduling integration / result classification** is owned by **Services & Jobs / MaintenanceService**. Multi-layer split:
- Database owns backup/restore/checkpoint verification primitives (consumed by MaintenanceService).
- **Lifecycle owns wiring/start/stop of scheduled maintenance jobs + Task Scheduler entry registration ONLY** (NOT drill execution).
- Configuration & Identity owns DR drill settings + schedule.
- Logging owns reporting + diagnostics + observability output (verification/reporting flavor only).
- Standalone Task Scheduler entry-point script (current `scripts/dr_drill.py`) MAY invoke MaintenanceService directly as legitimate process boundary.

**Blocks coding?**: NO — owner confirmed.

### 31.9 External updater / auto-start behavior

**Why not decidable now**: per Manifest §4.4 split, OS startup integration is Lifecycle's. Auto-update mechanism (separate updater process? Windows Update? manual installer?) is open.

**What resolves**: deployment / update strategy.

**Blocks coding?**: NO — auto-start preference toggle is implementable; updater is a separate concern.

**Owner**: Operations + Lifecycle.

### 31.10 Cross-platform single-instance lock

**Why not decidable now**: §26.11 + §3.2.1 LCH-LIM-02 — current `msvcrt.locking` is Windows-only. Cross-platform via `fcntl` (POSIX) or `filelock` library is open.

**What resolves**: cross-platform support timeline (open question §31.x — future cross-platform).

**Blocks coding?**: NO — Windows-only acceptable for initial; abstraction can be added later.

**Owner**: Lifecycle + Operations.

### 31.11 Cross-platform support timeline

**Why not decidable now**: project currently Windows-only. macOS / Linux support involves Lifecycle (lock primitive, fatal handler dispatch, atexit / signal handling differences), packaging, OS startup integration.

**What resolves**: product strategy decision.

**Blocks coding?**: NO — Windows-first; abstraction Protocols allow future cross-platform.

**Owner**: Product + Lifecycle.

### 31.12 In-process retry of failed phase

**Why not decidable now**: §15.7 hints at `Lifecycle.retry_phase(5)` for server DB recovery without full restart. Whether to support is open.

**What resolves**: operations preference; complexity vs benefit.

**Blocks coding?**: NO — full process restart is acceptable initial; in-process retry is enhancement.

**Owner**: Operations + Lifecycle.

---

## 32. Review Notes Before Coding

> **Per spec §32.** Short notes the implementation team must internalize before the Lifecycle implementation blueprint or any coding lands.

### 32.1 Lifecycle wires, it does not decide business

No BL rules. No DB logic. No Communication routes. No UI rendering. No Logging semantics. No Services job logic.

### 32.2 Server is headless

No PyQt / tray / MainWindow / QMessageBox dependency for server correctness. Server boots without UI installed.

### 32.3 Client never starts Database

Client uses Communication / ApiClient only. Zero DB credentials, zero scheduler jobs.

### 32.4 Standalone keeps boundaries

Same service contracts in one process. No UI → DB shortcut. No `_RemoteModule`.

### 32.5 Logging starts early but semantics stay in Logging

Lifecycle invokes `LoggingBootstrap.start_minimal()` at Phase 1 + `.upgrade()` at Phase 3. Logging owns log shape, redaction, sinks, external reporter.

### 32.6 Readiness is honest

Do not report ready before DB / Services / Communication role requirements are ready. /health returns 503 STARTING until Phase 9 complete.

### 32.7 Shutdown is ordered

Stop accepting work, stop jobs, drain workers, close DB, flush logs LAST.

### 32.8 Compatibility shims are temporary

`_RemoteModule`, legacy `/rpc`, `/changes`, daemon-thread uvicorn, tray-coupled scheduler all require removal gates. No new code may depend on shims.

### 32.9 No `_app` globals

All previous `_app.X` globals encapsulated as `LifecycleHandle` private state. No `globals()['...'] = ...` mutations.

### 32.10 Single-owner per row

Manifest §2 single-owner rule. Where Manifest §4 documents a split, ownership matrix shows partition (e.g., Manifest §4.4 OS startup: Lifecycle = OS integration; Configuration = preference; UI = toggle).

### 32.11 Markers respect Manifest §8

`LCH-NN` namespace for Lifecycle-only markers. Cross-layer concerns cite Manifest entries (BUG-06, F-12, R5-6, etc.); never invent new markers.

### 32.12 Acceptance for review notes

- [ ] All review notes (§32.1–§32.11) read by implementation team before any code lands.
- [ ] Review notes referenced in PR templates / code review checklists.

---

## 33. Closure

### 33.1 Status

This Lifecycle Future Architecture is **ready for review**.

### 33.2 What this file decided

#### Composition + topology
- ✅ **Lifecycle is composition root + runtime role orchestrator** (§4 + §28).
- ✅ **Three explicit composition functions**: `compose_server()`, `compose_client()`, `compose_standalone()` (§28).
- ✅ **Server is headless by default** — no PyQt / tray / MainWindow / QMessageBox dependency for server correctness (§9).
- ✅ **Client never starts Database** — no DB credentials, no scheduler jobs (§10).
- ✅ **Standalone keeps boundaries** — same service contracts in one process (§11).
- ✅ **`_app` globals eliminated** — encapsulated as `LifecycleHandle` private state (§28.5).

#### Boot / shutdown
- ✅ **10 declarative boot phases** ordered by dependency (§8).
- ✅ **Reverse-order shutdown** with bounded drain per layer (§22).
- ✅ **No daemon-thread uvicorn** as target — server runs as separate process (§9.4 + §25).
- ✅ **No `_RemoteModule` / sys.modules mutation** as target — Gateway pattern (§24.1).
- ✅ **Two-stage Logging bootstrap** — minimal at Phase 1 + full at Phase 3 (§13).
- ✅ **R6-13 init_error visibility** — DB failure → /health 503 (§15.7 + §21.5).

#### Role / first-run
- ✅ **Configuration owns role storage** (per Manifest §5 R4-13).
- ✅ **Lifecycle owns first-run wizard timing** (§12).
- ✅ **MAIN-11 late-wizard restart RETIRED** in target via Gateway pattern (§24.1).
- ✅ **MAIN-16 role change → clean restart** (no env loop guard).

#### Single-instance / locks
- ✅ **F-06 server PID lock preserved**.
- ✅ **MAIN-04 stale-lock takeover preserved**.
- ✅ **MAIN-13 atexit safety net preserved**.
- ✅ **MAIN-01 BASE_DIR + %TEMP% fallback preserved**.

#### Compatibility shims
- ✅ **Compatibility shims with removal gates** — `_RemoteModule`, legacy `/rpc`, `/changes`, daemon-thread uvicorn, tray-coupled scheduler, MAIN-11 (§24).
- ✅ **No new code may depend on shims** (§24.10).

#### Observability
- ✅ **Logging contract consumed only** — no Lifecycle-defined log schema (§27).
- ✅ **Phase / shutdown logs structured** with diagnostic_id on failure (§27).

#### Static / CI
- ✅ **Server zero PyQt imports** static check (§29.4).
- ✅ **Client zero `database.X` startup imports** static check (§29.5).
- ✅ **Scheduler zero tray / UI / rpc_app imports** (§29.1).
- ✅ **No `_RemoteModule` outside `compatibility/`** (§29.1).

### 33.3 What remains open (per §31)

- §31.1 — Windows Service vs console server packaging.
- §31.2 — Optional server operational tray / status UI.
- §31.3 — Exact shutdown timeout values.
- §31.4 — Process supervisor expectations.
- §31.5 — Role-change restart policy (clean restart vs in-process transition).
- §31.6 — Standalone long-term vs migration-only.
- §31.7 — PostgreSQL packaging / installation.
- §31.8 — DR drill final executor (Manifest §4.14).
- §31.9 — External updater / auto-start.
- §31.10 — Cross-platform single-instance lock.
- §31.11 — Cross-platform support timeline.
- §31.12 — In-process retry of failed phase.

### 33.4 Should Lifecycle Implementation Blueprint be written next?

**YES** — Lifecycle Implementation Blueprint can be written immediately after this architecture's approval.

**Conditions**:
- Blueprint consumes Cross-Cutting Primitives + Database + Configuration + BL + Services & Jobs + Communication + UI + Logging approved future contracts.
- Blueprint MUST cite this architecture for every Lifecycle decision.
- Blueprint MUST NOT change ownership boundaries.
- Blueprint MUST NOT redesign other layers.

### 33.5 What must Blueprint consult

**Mandatory cross-references to this file**:
- §2 core definitions.
- §6 ownership matrix.
- §7 dependency direction.
- §8 boot phases.
- §9 server mode.
- §10 client mode.
- §11 standalone mode.
- §12 role / first-run.
- §13 logging bootstrap.
- §14 configuration bootstrap.
- §15 database startup.
- §16 eventing / reliability.
- §17 services composition.
- §18 communication startup.
- §19 UI startup.
- §20 scheduler / jobs.
- §21 health / readiness.
- §22 shutdown.
- §23 startup failure.
- §24 compatibility shims.
- §25 packaging.
- §26 single-instance / locks.
- §27 observability.
- §28 DI / component registry.
- §29 static / CI.
- §32 review notes.

**Mandatory cross-references to other futures**:
- Cross-Cutting Primitives §5–§7 (Eventing) + §11–§17 (Reliability) + §22 (CancelToken / ProgressCallback).
- Database future (DatabaseEngine bootstrap; recovery / restore contracts; schema guard).
- Configuration & Identity future §6 (ConfigStore + SecretProvider) + §11 (IdentityContext) + §16 (settings generation).
- Business Logic future (BL is pure deterministic; never called by Lifecycle).
- Services & Jobs future §6 (Application Services) + §9 (NotificationDispatcher) + §10 (DeadLetterService) + §11 (ImportApplicationService) + §22 (CancelToken / ProgressCallback).
- Communication future §10 (ApiClient) + §11 (auth) + §11.5 (cert pinning) + §11.10 (IdentityContext explicit) + §14 (SSE) + §17 (file upload) + §19 (EventStreamClient) + §20.1 (error mapping) + §22 (pairing).
- UI future §6 (topology) + §7 (UiServiceGateway) + §10.5 (compose_ui) + §16 (Settings) + §17 (HistoryWindow) + §18 (FirstRunDialog) + §19 (ErrorDisplay) + §29 (static / CI).
- Logging & Diagnostics future §13 (HealthAssessor + InitState) + §15 (excepthook) + §16 (SentryAdapter) + §17 (LoggingBootstrap) + §24 (DR drill observer) + §29 (static / CI).

### 33.6 Coding can start after Blueprint approval?

**YES** — for Lifecycle implementation scope:
- `LifecycleHandle` + `ComponentRegistry` + `LifecycleComponent` Protocol.
- `compose_server()` + `compose_client()` + `compose_standalone()` skeleton.
- 10 boot phase functions.
- Reverse-order shutdown.
- Single-instance lock primitives + show-signal IPC + stale-lock takeover.
- Server PID lock primitives.
- Signal handler + F-018 bridge wiring.
- Fatal handler dispatch + diagnostic_id assignment.
- Compatibility shim entrypoints + removal gates.
- Static checks + CI rules + per-component tests.

**Blocked features**:
- DR drill executor relocation (open §31.8).
- Cross-platform support (open §31.10 + §31.11).
- In-process phase retry (open §31.12).
- Final packaging decision (open §31.1).
- Auto-update mechanism (open §31.9).

### 33.7 Other layers affected

- **Cross-Cutting Primitives**: provides Eventing + Reliability bootstrap; consumes typed config; not modified by Lifecycle.
- **Database**: provides Engine.start() / .stop() + recovery + schema guard contracts; not modified.
- **Configuration & Identity**: provides ConfigStore + SecretProvider + RoleProfile + IdentityContext + paths; not modified.
- **Services & Jobs**: provides Application Services + WorkerPool + SchedulerPort; daily reset + give-up + drain moved here from current `main.py` (per §3.2.5); blueprint affected.
- **Communication**: provides CommunicationServer + ApiClient + EventStreamClient bootstrap; legacy `/rpc` + `/changes` shim lifecycle owned by Lifecycle; blueprint affected.
- **UI**: provides `compose_ui()` entrypoint + UiServiceGateway; first-run wizard timing now Lifecycle-owned; blueprint affected.
- **Logging**: provides `LoggingBootstrap` + `ExcepthookInstaller` + `SentryAdapter` + `InitState` + `HealthAssessor`; blueprint affected (Lifecycle invokes timing).

### 33.8 الخاتمَة الرَسمية

> **هذا الملف يَحسِم Lifecycle ownership + composition root + boot order + shutdown order + readiness gating + startup failure handling + role-specific component wiring + compatibility-shim removal gates + acceptance criteria.**
>
> **هو ليس implementation. ليس Database design. ليس Communication design. ليس UI design. ليس Services design. ليس Logging design. ليس Configuration design.**
>
> **بَعد اعتِمادك، يَجوز كِتابَة Lifecycle Implementation Blueprint مُباشَرَة (يَستهلِك approved Cross-Cutting Primitives + Database + Configuration + BL + Services & Jobs + Communication + UI + Logging contracts).**
>
> **SERVER IS HEADLESS BY DEFAULT: لا PyQt / tray / MainWindow / QMessageBox للـ server correctness (§9).**
>
> **CLIENT NEVER STARTS DATABASE: لا DB credentials، لا scheduler jobs، لا Application Services تُغَيِّر state (§10).**
>
> **STANDALONE KEEPS BOUNDARIES: نَفس service contracts في process واحد؛ لا UI → DB shortcut (§11).**
>
> **NO DAEMON-THREAD UVICORN INSIDE DESKTOP UI: server يَعمَل كـ independent process (§9.4 + §25).**
>
> **NO `_RemoteModule` / sys.modules MUTATION: Gateway pattern eliminates need (§24.1).**
>
> **NO TRAY-COUPLED SCHEDULER: scheduler emits typed events; UI tray subscribes (§20.5).**
>
> **READINESS IS HONEST: /health returns 503 STARTING حتى Phase 9 complete (§21).**
>
> **SHUTDOWN IS ORDERED: stop accepting work → stop jobs → drain workers → close DB → flush logs LAST (§22).**
>
> **COMPATIBILITY SHIMS HAVE REMOVAL GATES: لا permanent dual architecture (§24).**

**هذا الملف لا يَفتَح implementation. يَنتَظِر اعتِماد المُستَخدِم الصَريح قَبل بَدء أَيّ implementation step.**

---

**End of Lifecycle Future Architecture (§33).**









