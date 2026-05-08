# 01 — Lifecycle Implementation Blueprint

> **هذا الملف ليس code. ليس tests. ليس launch script. ليس Windows service. ليس Database / Communication / UI / Services / Logging / Configuration / BL internals. ليس refactor plan تَفصيلي مُجَرَّد.**
>
> هَدَفه الوَحيد: تَحويل الـ approved Lifecycle Future Architecture (`layers/07_lifecycle/future/00_lifecycle_future_architecture.md`) إلى **pre-coding implementation blueprint** قابِل للتَنفيذ بِخُطُوات صَغيرَة وقابِلَة للقِياس مع الحِفاظ المُطلَق على الـ 50+ load-bearing lifecycle invariants من `current/` (MAIN-NN, F-NN, R-NN, LCH-NN, SRV-NN, TRY-NN, HI-NN, G-NN, H-NN, CR-NN, CF-NN, PERF-NN, Batch NN, Patch N #M, M-NN, P2 F-NN).

---

## 1. Purpose / Scope

### 1.1 What this file is

Pre-coding implementation blueprint for the Lifecycle layer. Converts the 33 architectural decisions in `00_lifecycle_future_architecture.md` (incl. §21.3.1 readiness gate amendment) into:
- Concrete **target** package layout for the new `lifecycle/` source-code package (§4 describes the target shape; layers/ remains documentation/planning only).
- Concrete Protocol shapes (`LifecycleComponent`, `LifecycleHandle`, `ComponentRegistry`, `ReadinessGate`, `ShutdownCoordinator`, `SignalHandler`, `SingleInstanceLock`, `FirstRunCoordinator`, `FatalHandler`).
- Concrete migration steps from the current 3,014-line `main.py` god-composition + `server/launcher.py` daemon-thread uvicorn + `_RemoteModule` + sys.modules monkey-patch + tray-coupled scheduler + MAIN-11 late-wizard restart.
- Concrete static-check + AST-guard + test surface that gates each step.
- Concrete acceptance criteria per component anchored to architecture sections.

### 1.2 What this file is NOT

- ❌ NOT Python code (file MUST NOT be runnable; sketches use indented blocks for shape only).
- ❌ NOT test code.
- ❌ NOT launch script implementation (`main_server.py` / `main_client.py` / `main_standalone.py`).
- ❌ NOT Windows Service implementation (`pywin32` / `win32serviceutil`).
- ❌ NOT systemd unit files.
- ❌ NOT Database / Communication / UI / Services / Logging / Configuration / BL internals.
- ❌ NOT modification of `current/` reports.
- ❌ NOT modification of any other approved `future/` file.
- ❌ NOT modification of the approved Lifecycle architecture file.
- ❌ NOT modification of governance files.
- ❌ NOT redesign of other layers.
- ❌ NOT decision rewriting — every choice cites the approved architecture section.
- ❌ NOT Lifecycle architecture amendment.

### 1.3 Documentation location vs. target implementation package

> **Mandatory clarification (same pattern as Logging blueprint §1.1):**
>
> - This blueprint **file** lives under `layers/07_lifecycle/future/` — that is the **documentation / planning** location.
> - The **target implementation package** proposed by this blueprint is `Code/lifecycle/` (sibling of `modules/`, `server/`, `ui/`, `utils/`, and the proposed `logging_diagnostics/`) — see §4.
> - `layers/` remains **documentation / planning only**. Implementation code is NOT written inside `layers/`.
> - §4 describes the **target source-code package tree**, NOT the directory where this blueprint file resides.
> - There is **no contradiction** between the documentation root (this file under `layers/`) and the implementation package (`Code/lifecycle/`).

### 1.4 Audience

- Lifecycle implementation engineers who will write the new `lifecycle/` package.
- Reviewers verifying Lifecycle work stays inside the architecture.
- Cross-layer reviewers (Database, Configuration, Communication, Services & Jobs, BL, UI, Logging, Cross-Cutting Primitives) verifying their layers consume the Lifecycle composition contracts correctly.

### 1.5 Relationship to approved layer futures

This blueprint **consumes** the following approved future contracts and MUST NOT redefine them:

| Approved future | Consumed for |
|-----------------|--------------|
| `00_FUTURE_OWNERSHIP_MANIFEST.md` | §4.4 OS startup split, §4.13 readiness setter, §4.14 DR drill, §4.15 DIAG-HTTPS install, §4.16 tray + §5 single-instance + graceful shutdown invariants, §6 anti-patterns, §8 marker conventions |
| `00_FUTURE_ARCHITECTURE_RULES.md` | Forbidden direct calls + dependency direction + Closed by Default + Globals/Comment-only Contracts rule |
| `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md` | Eventing primitive (§5–§7) + Reliability primitive (§11–§17) + main-thread marshaller + CancelToken / ProgressCallback (§22) — Lifecycle invokes via injected adapters; never re-implements |
| `02_database/future/00 + 01` | DatabaseEngine bootstrap + recovery / restore contracts + schema guard + read-only diagnostic views |
| `06_configuration_and_identity/future/00 + 01` | ConfigStore + RoleProfile + DatabaseConfig + CommunicationConfig + LoggingConfig + SecretProvider + IdentityContext + paths views |
| `03_business_logic/future/00 + 01` | BL pure deterministic; never called by Lifecycle |
| `05_services_and_jobs/future/00 + 01` | Application Service surface + WorkerPool + SchedulerPort + DeadLetterService + JobRegistry + CancelToken |
| `04_communication/future/00 + 01` | CommunicationServer + ApiClient + EventStreamClient + auth + pairing + cert pinning + route exposure (Communication's responsibility); Lifecycle owns START / STOP timing only |
| `01_ui/future/00 + 01` | UiServiceGateway + ClientGateway + StandaloneGateway + UI compose entrypoint + first-run wizard presentation |
| `08_logging_and_diagnostics/future/00 + 01` | LoggingBootstrap.start_minimal() / .upgrade() / .stop() + InitState + ExcepthookInstaller + ExternalReporter (SentryAdapter) + diagnostic_id + HealthAssessor + HttpsTraceLogger |
| `07_lifecycle/future/00_lifecycle_future_architecture.md` | THIS blueprint's source of truth — every section here cites architecture sections by number, including §21.3.1 readiness gate amendment |

### 1.6 Approval gate

This blueprint is a **proposal**. It MUST NOT be acted on (no code written, no files moved, no tests added, no `main.py` changes) until the user explicitly approves via the chat interface. See §34 Closure.

### 1.7 Mandatory cross-references to architecture

Every per-component blueprint subsection cites at least one architecture section AND one cross-layer future section where applicable. If a citation is missing, the section is incomplete. If a citation contradicts the cited file, this blueprint is wrong (citations are not paraphrases — read the source).

### 1.8 Out of scope (explicit non-goals)

- ❌ Code commits.
- ❌ Modification of `current/`, governance, architecture file, or any approved future file.
- ❌ HTTP routing / SSE transport / auth implementation.
- ❌ Database engine internals.
- ❌ UI window construction / rendering.
- ❌ Logging redaction / sink construction.
- ❌ Sentry SDK integration logic.
- ❌ Application Service orchestration internals.
- ❌ Scheduler job definitions / cadence.
- ❌ Translation / i18n catalogs.
- ❌ Final Windows Service vs console packaging decision (open question §32).
- ❌ DR drill final executor decision (open question §32).
- ❌ Cross-platform support timeline (open question §32).

### 1.9 Visual / behavioral preservation rule

**Lifecycle behavior preservation is non-negotiable.** Every load-bearing invariant identified in architecture §3.1 + §3.3 is preserved at the contract / implementation level. The implementation team MUST NOT:
- Drop any MAIN-NN / F-NN / R-NN / LCH-NN / SRV-NN / TRY-NN / HI-NN / G-NN / H-NN / CR-NN / CF-NN / PERF-NN / Batch NN / Patch N / M-NN / P2 F-NN invariant during migration.
- Replace fail-loud bootstrap with silent fallback.
- Replace single-instance lock authoritative behavior with weaker advisory checks.
- Remove the F-018 Python signal bridge in client / standalone.
- Remove the MAIN-04 stale-lock takeover.
- Remove the MAIN-13 atexit safety net.
- Remove the F-044 atomic init_error read/write.
- Remove the SRV-08 cleanup ordering.
- Remove the G-10 worker-stop-before-DB-close ordering.
- Remove the R5-6 graceful drain.
- Remove the TRY-01 7-step tray cleanup.
- Remove F-002 server startup validation.
- Remove F-26 plaintext refusal.
- Remove SRV-TLS-RACE actual_bind_host.
- Remove R6-13 init_error → /rpc 503 + /health 503.
- Remove R9-4 fail-loud invalid role.
- Remove MAIN-02 fail-closed corrupt config.
- Remove the readiness gate (§21.3.1) for protected endpoints.

Any architectural change beyond what is in `00_lifecycle_future_architecture.md` requires a **separate approval cycle** (architecture amendment) before implementation.

---

## 2. Approved Architecture Inputs

This blueprint cites the architecture by section number. Reviewers MUST cross-check each citation against `00_lifecycle_future_architecture.md`.

### 2.1 Authoritative architecture decisions consumed

The following architecture decisions are **load-bearing** and consumed by this blueprint without re-decision:

#### Composition + topology
- **Lifecycle is composition root + runtime role orchestrator** (architecture §4 + §28).
- **Three explicit composition functions** — `compose_server()`, `compose_client()`, `compose_standalone()` — explicit, NOT a magic DI container (architecture §28.8).
- **Server is headless by default** (architecture §9).
- **Client never starts Database** (architecture §10).
- **Standalone keeps boundaries** (architecture §11).
- **No `_RemoteModule` / sys.modules monkey-patch** as target (architecture §24.1).
- **No daemon-thread uvicorn** as target (architecture §9.4 + §24.4).

#### Boot / shutdown
- **10 declarative boot phases** (architecture §8).
- **Two-stage Logging bootstrap** — minimal at Phase 1 + full at Phase 3 (architecture §13).
- **Recovery-before-init** in server / standalone (architecture §15.4).
- **Reverse-order shutdown** with bounded drain per layer (architecture §22).
- **No `QThread.terminate()`** (architecture §22.9).
- **MAIN-13 atexit safety net** preserved (architecture §22.10).
- **R6-13 init_error visibility** — DB failure → /health 503 + /rpc 503 (architecture §15.7 + §21.5).

#### Readiness gate (§21.3.1)
- **Server binds early at Phase 7** but `/health` returns 503 STARTING until Phase 9 (architecture §21.3).
- **Protected endpoints readiness-gated** before Phase 9 → return 503 NOT_READY (architecture §21.3.1).
- **Allowed during STARTING**: `/health`, `/ready`, `/metrics` (conditional + auth-gated), `/diagnostic` (conditional + auth-gated).
- **Not allowed during STARTING**: cases CRUD, import analyze/commit, export, jobs submit/cancel, notification cycle, settings mutation, files upload/download, history, statuses, dead-letter retry, pairing, legacy `/rpc`, SSE `/events`.
- **Single source of readiness state**: Communication route handlers consult Lifecycle-owned `LifecycleHandle.readiness` / Logging-owned `HealthAssessor` (architecture §21.3.1 forbidden — Communication does NOT maintain its own readiness flag).

#### Role / first-run
- **Configuration owns role storage** (Manifest §5 R4-13).
- **Lifecycle owns first-run wizard timing** (architecture §12).
- **MAIN-11 late-wizard restart RETIRED** in target via Gateway pattern (architecture §24.1).
- **MAIN-16 role change → clean restart** (architecture §12.10).

#### Single-instance / locks
- **F-06 server PID lock preserved** (architecture §26.6).
- **MAIN-04 stale-lock takeover preserved** (architecture §26.4).
- **MAIN-13 atexit safety net preserved**.
- **MAIN-01 BASE_DIR + %TEMP% fallback preserved**.

#### Compatibility shims (removal-gated)
- **`_RemoteModule` + sys.modules monkey-patch** — removal gate per architecture §24.1.
- **Legacy `/rpc`** — removal gate per architecture §24.2.
- **`/changes` long-poll fallback** — removal gate per architecture §24.3.
- **Daemon-thread uvicorn** — removal gate per architecture §24.4.
- **Tray-coupled scheduler** — removal gate per architecture §24.5.
- **QTimer daily reset on client** — retired per architecture §24.6.
- **MAIN-11 late-wizard restart workaround** — removal gate per architecture §24.7.

#### Static / CI
- **Server zero PyQt imports** (architecture §29.1 + §29.4).
- **Client zero `database.X` startup imports** (architecture §29.1 + §29.5).
- **Scheduler zero tray / UI / rpc_app imports** (architecture §29.1).
- **No `_RemoteModule` outside `compatibility/`** (architecture §29.1).
- **No daemon-thread uvicorn inside desktop UI** (architecture §29.1).
- **Module size ≤ 500 lines warning / ≤ 800 failure** (architecture §29.2).
- **No `globals()[...]` mutation** (architecture §29.1).

### 2.2 Authoritative cross-layer references

| Cross-layer | Used in blueprint § |
|-------------|---------------------|
| Cross-Cutting Primitives §5 (EventPublisher / EventSubscriber) | §21 |
| Cross-Cutting Primitives §5.5 (main-thread marshaller) | §13, §19, §21 |
| Cross-Cutting Primitives §11–§17 (Reliability primitive) | §21 |
| Cross-Cutting Primitives §22 (CancelToken / ProgressCallback) | §11, §12, §17 |
| Database future (DatabaseEngine bootstrap) | §16 |
| Database future (recovery / restore contracts) | §25 |
| Configuration future §6 (ConfigStore + SecretProvider) | §9 (Phase 2 adapter) |
| Configuration future §11 (IdentityContext) | §9 |
| Configuration future Manifest §4.4 (OS startup split) | §24 |
| Services & Jobs future §6 (Application Services) | §17 |
| Services & Jobs future §22 (CancelToken / ProgressCallback / WorkerPool) | §12 |
| Services & Jobs future (daily reset orchestration moved) | §17 |
| Communication future §10 (ApiClient) | §18 |
| Communication future §11 (auth) + §11.5 (cert pinning) | §16, §18 |
| Communication future §11.10 (IdentityContext explicit) | §9 |
| Communication future §14 (SSE) + §15 (full_resync) + §17 (file upload) + §19 (EventStreamClient) | §18 |
| Communication future §22 (pairing) | §15 |
| UI future §6 (topology) + §7 (UiServiceGateway) + §10.5 (compose_ui) | §19 |
| UI future §18 (FirstRunDialog) | §15 |
| Logging future §13 (HealthAssessor + InitState) | §10, §20 |
| Logging future §15 (excepthook + diagnostic_id) | §11, §20 |
| Logging future §16 (SentryAdapter) | §20 |
| Logging future §17 (LoggingBootstrap) | §20 |
| Logging future §24 (DR observer + HttpsTraceLogger) | §22 |

### 2.3 Cross-reference discipline

- Every per-component blueprint subsection cites at least one architecture section AND one cross-layer future section where applicable.
- If a citation is missing, the section is incomplete and CANNOT pass review.
- If a citation contradicts the cited file, this blueprint is wrong (citations are not paraphrases — read the source).

### 2.4 Manifest decisions consumed

| Manifest § | Used in blueprint § |
|------------|---------------------|
| §4.4 OS startup integration split | §24 |
| §4.13 diag/metrics/health endpoints split | §10, §18, §20 |
| §4.14 DR drill ownership = Services & Jobs / MaintenanceService (confirmed Batch 16) | §32 (Lifecycle owns wiring only) |
| §4.15 DIAG-HTTPS tracer install | §22 |
| §4.16 tray UI surface + Lifecycle shutdown contract | §19 |
| §5 row "single-instance lifecycle" (msvcrt.locking + MAIN-04) | §14 |
| §5 row "graceful shutdown" (R5-6 + SRV-08 + 13-step) | §12 |
| §5 row "logging fail-loud" | §20 |
| §5 row "Sentry early init" (R9-4) | §20 |
| §5 row "Recovery before init" | §25 |
| §6 anti-pattern row "monolithic main.py 3,015 سطر" | §29 (forbidden + migration) |
| §6 anti-pattern row "logging/diagnostics داخل Lifecycle main.py" | §20 |
| §6 anti-pattern row "late-wizard restart workaround MAIN-11" | §22 (compat removal) |
| §8 marker conventions (LCH-NN namespace) | §31 |

---

## 3. Implementation Principles

> **Per Architecture Rules §4 (5 mandatory sections per layer/future) + Lifecycle architecture §3.5 + §32 review notes.** Every implementation step must satisfy the principles below. CI rules in §27 enforce them.

### 3.1 Explicit composition over magic container

- `compose_server()` / `compose_client()` / `compose_standalone()` are explicit functions; each manually constructs and wires every component.
- NO `dependency-injector` library, NO auto-wiring framework, NO runtime metadata-driven resolution.
- Static analysis tools can verify dependency direction.

**Solves**: 3,014-line god-composition main.py + `_app` ~25 globals + sys.modules monkey-patch.
**Preserves**: Architecture Rules §7.1 (no globals as authoritative state).
**Anti-pattern avoided**: service locator + magic auto-wiring.
**Risk introduced**: explicit code is verbose; trade-off accepted for clarity + debuggability.
**Acceptance test**: `tests/static/lifecycle/test_no_di_framework.py` — verifies zero DI framework imports; verifies three composition functions defined.

### 3.2 Role-specific entrypoints

Three separate Python module entrypoints:
- `lifecycle/entrypoints/main_server.py` (or `main_server.py` at project root if PyInstaller convention).
- `lifecycle/entrypoints/main_client.py`.
- `lifecycle/entrypoints/main_standalone.py`.
- `lifecycle/entrypoints/main_compat.py` — backward-compatibility shim during migration; routes to legacy `main.py` behavior under role flag.

Each entrypoint is a thin file that:
- Imports its role-specific `compose_*()` only.
- Constructs `LifecycleHandle`.
- Invokes `start()` / `wait_for_shutdown_signal()` / `stop()`.
- Exits with appropriate code.

**Solves**: single `main.py` with role-resolved branching (current); enables CI-enforced per-entrypoint import graph.

### 3.3 Side-effect-free imports

- `import lifecycle.<anything>` MUST NOT acquire locks, register signals, mkdir, install excepthooks, or modify `sys.modules`.
- All side effects happen inside `LifecycleHandle.start()`.

**Preserves**: F-008 logger mkdir-at-start (architecture §3.3 historical incident) extended to all Lifecycle modules.
**Acceptance test**: `tests/static/lifecycle/test_no_import_side_effects.py` — every `lifecycle.*` module imported in sandbox; no file system / signal / global state changes.

### 3.4 No server PyQt imports

- `compose_server()` import graph contains zero `from PyQt6`, zero `from ui.windows`, zero `from modules import tray`.
- CI grep + import-linter enforced.

**Preserves**: architecture §9 server-headless invariant.
**Acceptance test**: `tests/static/lifecycle/test_server_zero_pyqt.py` (grep + AST); `tests/smoke/lifecycle/test_server_boots_without_pyqt.py` (uninstall PyQt6 + run server entrypoint → boots).

### 3.5 No client Database startup

- `compose_client()` import graph contains zero `database.X` startup calls, zero `from modules.database`, zero scheduler.start invocations.
- CI grep + import-linter enforced.

**Preserves**: architecture §10 client-no-DB invariant.
**Acceptance test**: `tests/static/lifecycle/test_client_zero_database.py`; `tests/smoke/lifecycle/test_client_boots_no_db.py` (DB driver not even imported in client process).

### 3.6 No standalone shortcuts

- `compose_standalone()` constructs `UiServiceGateway` with `StandaloneGateway` concrete; UI consumes Gateway only.
- NO UI → Repository direct imports anywhere in standalone composition graph.
- NO BL direct calls; Application Services compose BL.

**Preserves**: architecture §11 standalone-keeps-boundaries invariant.
**Acceptance test**: `tests/static/lifecycle/test_standalone_no_shortcuts.py`.

### 3.7 No service locator

- All cross-component dependencies passed via constructor parameters.
- NO global service registry; NO `ServiceLocator.get('case_application_service')`.

**Preserves**: Architecture Rules §7.1 + architecture §28.4.
**Acceptance test**: AST analysis; zero `*Locator.get(...)` patterns in `lifecycle/*`.

### 3.8 No `_RemoteModule` / sys.modules mutation outside compatibility/

- `_RemoteModule` allowed only in `lifecycle/compatibility/remote_module_shim.py`.
- `sys.modules['modules.X'] = ...` allowed only in `lifecycle/compatibility/remote_module_shim.py`.
- Removal gate per architecture §24.1.

**Solves**: V-04 + MAIN-11 root cause.
**Preserves**: architecture §24.1.
**Acceptance test**: grep + path allowlist; CI fails build if `_RemoteModule` referenced outside compatibility/.

### 3.9 No daemon-thread uvicorn

- Server runs as separate process per architecture §9.4.
- Compatibility shim (current behavior) confined to `lifecycle/compatibility/daemon_thread_server_shim.py`.
- Removal gate per architecture §24.4.

**Acceptance test**: CI grep + AST: zero `daemon=True` for `threading.Thread` running uvicorn outside `compatibility/`.

### 3.10 No scheduler → tray / UI / rpc_app imports

- Scheduler files import zero `tray`, zero `ui.*`, zero `rpc_app`.
- Scheduler emits typed events; UI tray subscribes via Eventing primitive.

**Preserves**: architecture §20.5 + §20.9 + Manifest §6 anti-pattern.
**Acceptance test**: `tests/static/lifecycle/test_scheduler_zero_ui_imports.py`.

### 3.11 No raw config / secret reads

- Lifecycle code MUST NOT import `from utils import app_config / settings_db / setting_keys / local_settings / secret_store`.
- Lifecycle code MUST NOT call `os.environ.get(...)` directly except in approved env-source adapters.
- Lifecycle code MUST NOT call `getpass.getuser()` directly except via IdentityContext factory.
- All config / secrets via Configuration's typed views.

**Preserves**: architecture §14 + Configuration future §6.
**Acceptance test**: AST grep on imports + `os.environ.get` + `getpass.getuser` calls.

### 3.12 No SQL in Lifecycle

- Lifecycle code MUST NOT contain raw SQL strings (`SELECT|INSERT|UPDATE|DELETE|CREATE|DROP`).
- Database operations via DatabaseEngine bootstrap contract only.

**Preserves**: architecture §15 + Architecture Rules §3.

### 3.13 No HTTP route definitions

- Lifecycle code MUST NOT contain `@app.get(...)`, `@app.post(...)`, `@router.*` decorators.
- Routes owned by Communication.

**Preserves**: architecture §18 + Manifest §4.13.

### 3.14 No Business Logic calls

- Lifecycle code MUST NOT call `business_logic.X(...)` directly.
- BL composed by Application Services; Lifecycle constructs Application Services with BL injected.

**Preserves**: architecture §5.1 + §17.

### 3.15 No logging semantics

- Lifecycle code MUST NOT define log record schema, redaction rules, sink construction, Sentry SDK calls.
- All logging via `LoggingBootstrap` contract + structured Logger interface.

**Preserves**: architecture §13 + §20 + Logging future §17.

### 3.16 No retry / eventing implementation

- Lifecycle code MUST NOT implement retry loops, circuit breaker, event bus.
- Cross-Cutting Primitives owns; Lifecycle invokes bootstrap.

**Preserves**: architecture §16 + §21.

### 3.17 Readiness false until fully ready

- `LifecycleHandle.readiness` is False at boot start.
- Becomes True only after Phase 9 completes (all components for the role healthy).
- Becomes False at shutdown start.

**Preserves**: architecture §21.1.
**Acceptance test**: `tests/integration/lifecycle/test_readiness_state_machine.py`.

### 3.18 Protected endpoints readiness-gated

Per architecture §21.3.1:
- Communication route handlers consult `LifecycleHandle.readiness` / `HealthAssessor` (single source).
- Protected endpoints (cases CRUD, import, export, jobs, notification cycle, settings mutation, files, history, statuses, dead-letter, pairing, legacy /rpc, SSE /events) return 503 NOT_READY before Phase 9.
- Allowed during STARTING: /health, /ready, /metrics (conditional), /diagnostic (conditional).
- Wire-error envelope per §21.3.1 includes `Retry-After` header + diagnostic_id.

**Preserves**: architecture §21.3.1 amendment.
**Acceptance test**: `tests/integration/lifecycle/test_readiness_gate_protected_endpoints.py`.

### 3.19 Shutdown reverse-order

- `LifecycleHandle.stop()` invokes per-component stop in reverse of start order.
- Computed via `ComponentRegistry.topological_order(role).reverse()`.

**Preserves**: architecture §22 + Manifest §5 graceful shutdown.
**Acceptance test**: `tests/integration/lifecycle/test_shutdown_reverse_order.py`.

### 3.20 Logs flushed last

- `LoggingBootstrap.stop()` is the last component stopped (per architecture §22.4 step 11 + Logging future §17.10).
- Final shutdown errors captured in logs + external reporter before sinks close.

**Acceptance test**: `tests/integration/lifecycle/test_logs_flushed_last.py`.

### 3.21 Startup rollback on failure

- Each phase's started components tracked on `LifecycleHandle._started_components` stack.
- On phase failure: rollback invokes stop on already-started components in reverse order.
- Stops are best-effort (component may be partially constructed).

**Preserves**: architecture §23.4 + CR-04.
**Acceptance test**: `tests/failure_injection/lifecycle/test_phase_rollback.py`.

### 3.22 Every shim has removal gate

- Each compatibility shim (per architecture §24) has:
  - Clear boundary (one module).
  - Removal gate condition (CI-enforced).
  - No new code dependency.
- After 1 release cycle past gate condition: shim deleted.

**Acceptance test**: `tests/static/lifecycle/test_shim_removal_gates.py`.

### 3.23 Acceptance for implementation principles

- [ ] Every principle §3.1–§3.22 mapped to a CI rule (§27) and at least one acceptance test (§28).
- [ ] CI fails build on any principle violation.
- [ ] Risk introduced + acceptance test documented per principle.

---

## 4. Future Package / Module Layout

> **Cross-references**: architecture §28 + §31.11 (no new layer / folder beyond `07_lifecycle/`). Architecture Rules §2.3 (Lifecycle is cross-cutting).

### 4.1 Top-level package tree (target shape)

> **This tree is the target source-code package shape. It is NOT under `layers/`. The `layers/` directory remains documentation / planning only.**

```
Code/lifecycle/                            # New top-level package (sibling to modules/, server/, ui/, utils/, logging_diagnostics/)
├── __init__.py                                 # Public exports only — Role, LifecycleHandle, compose_*, exit codes
├── roles.py                                    # Role enum + ProcessMode DTOs
├── entrypoints/
│   ├── __init__.py
│   ├── main_server.py                          # Server entrypoint — zero PyQt imports
│   ├── main_client.py                          # Client entrypoint — zero database.* imports
│   ├── main_standalone.py                      # Standalone entrypoint
│   └── main_compat.py                          # Migration shim — routes to legacy main.py during transition
├── composition/
│   ├── __init__.py
│   ├── compose_server.py                       # compose_server() per architecture §28.3
│   ├── compose_client.py                       # compose_client()
│   ├── compose_standalone.py                   # compose_standalone()
│   ├── lifecycle_handle.py                     # LifecycleHandle dataclass + lifecycle methods
│   ├── lifecycle_component.py                  # LifecycleComponent Protocol + StartResult / StopResult
│   ├── component_registry.py                   # ComponentRegistry (closed-list, per-role topology)
│   ├── dependency_graph.py                     # Topological sort + cycle detection + role filtering
│   └── bootstrap_config.py                     # LifecycleBootstrapConfig DTO
├── phases/
│   ├── __init__.py
│   ├── phase0_process_entry.py                 # Process entry / runtime guard
│   ├── phase1_minimal_logging.py               # Minimal logging adapter — invokes Logging's start_minimal()
│   ├── phase2_configuration.py                 # Configuration / RoleProfile / Secrets — invokes ConfigStore.load() + first-run if missing
│   ├── phase3_full_logging.py                  # Full Logging upgrade + Sentry + InitState + ExcepthookInstaller + HttpsTraceLogger
│   ├── phase4_cross_cutting.py                 # Eventing + Reliability primitives bootstrap
│   ├── phase5_infrastructure.py                # Database (server/standalone) + ApiClient configure (client) + cert verification + recovery-before-init
│   ├── phase6_services.py                      # Repositories + BL contracts + Application Services + WorkerPool + JobRegistry (server/standalone)
│   ├── phase7_communication_ui.py              # CommunicationServer.start (server) / EventStreamClient + UI compose (client/standalone)
│   ├── phase8_jobs.py                          # R5-5 clock sanity + SchedulerPort.start (server/standalone)
│   └── phase9_readiness.py                     # Readiness=true; HealthAssessor reports OK
├── shutdown/
│   ├── __init__.py
│   ├── shutdown_coordinator.py                 # Reverse-order stop orchestrator
│   ├── signal_handler.py                       # SIGINT / SIGTERM / SIGBREAK registration + F-018 bridge in client/standalone
│   ├── drain_policy.py                         # Per-component drain timeouts (default + override)
│   ├── exit_codes.py                           # Closed-list exit codes per §22.12
│   └── shutdown_state.py                       # H-01 one-way latch + shutdown phase tracking
├── locks/
│   ├── __init__.py
│   ├── single_instance_lock.py                 # Client/standalone msvcrt.locking + cross-platform Protocol
│   ├── server_pid_lock.py                      # Server PID lock (F-06)
│   ├── show_signal_ipc.py                      # Second-instance show-signal file IPC (MAIN-05)
│   ├── lock_paths.py                           # MAIN-01 BASE_DIR + %TEMP% fallback resolution
│   ├── stale_lock_takeover.py                  # MAIN-04 _is_process_alive + takeover
│   └── platform/                               # Platform-specific lock primitives
│       ├── __init__.py
│       ├── windows_msvcrt_lock.py              # Windows msvcrt.locking
│       └── posix_fcntl_lock.py                 # POSIX fcntl (cross-platform; open §32)
├── startup/
│   ├── __init__.py
│   ├── first_run_coordinator.py                # First-run wizard timing + outcome handling
│   ├── role_change_policy.py                   # MAIN-16 role change → restart prompt
│   ├── startup_failure.py                      # Typed StartupError hierarchy + classification
│   ├── fatal_handler.py                        # OS-native fatal handler dispatch (Windows MessageBoxW; future cross-platform)
│   ├── recovery_before_init.py                 # DB empty + backup → restore offer (server/standalone)
│   └── startup_rollback.py                     # CR-04 wrap-stages rollback orchestrator
├── compatibility/                              # Migration-only; removal-gate enforced (§22 of this blueprint)
│   ├── __init__.py
│   ├── remote_module_shim.py                   # _RemoteModule + sys.modules monkey-patch (removal gate per architecture §24.1)
│   ├── rpc_shim_lifecycle.py                   # Legacy /rpc endpoint enable/disable (removal gate §24.2)
│   ├── changes_fallback_lifecycle.py           # /changes long-poll fallback (removal gate §24.3)
│   ├── daemon_thread_server_shim.py            # uvicorn daemon-thread launch (removal gate §24.4)
│   ├── tray_scheduler_shim.py                  # scheduler→tray.show_balloon direct calls (removal gate §24.5)
│   ├── client_qtimer_daily_reset_shim.py       # Client-side QTimer daily reset (retired per §24.6)
│   ├── late_wizard_restart_shim.py             # MAIN-11 + TRADEM_LATE_WIZARD_RESTART_ENV (removal gate §24.7)
│   └── removal_gates.py                        # Per-shim removal-gate condition definitions + CI hooks
├── health/
│   ├── __init__.py
│   ├── readiness_gate.py                       # Readiness state source — single canonical truth
│   ├── lifecycle_health_adapter.py             # Bridges LifecycleHandle.readiness to Logging's HealthAssessor
│   └── readiness_gate_view.py                  # Communication-facing read-only view (Communication route handlers consume)
├── packaging/
│   ├── __init__.py
│   ├── process_model.py                        # Per-role process shape + supervisor expectations
│   ├── service_requirements.py                 # Windows Service / console / systemd contract definitions
│   ├── paths.py                                # Path resolution adapter — consumes Configuration's typed view
│   ├── frozen_build.py                         # PyInstaller frozen detection + path adjustments (F-008)
│   └── os_startup_integration.py               # Manifest §4.4 — Registry write/read for auto-start preference
└── observability/
    ├── __init__.py
    ├── lifecycle_event_taxonomy.py             # Closed event_name list per architecture §27 (lifecycle.phase.*, lifecycle.shutdown.*)
    └── duration_metrics.py                     # Per-phase duration capture; reports via Logging metrics
```

### 4.2 Per-package responsibility + allowed/forbidden imports

| Package | Responsibility | Allowed imports | Forbidden imports |
|---------|----------------|------------------|---------------------|
| `entrypoints/` | Per-role process entry — thin `if __name__ == '__main__'` files | role-specific `compose_*` only; sys; the role's own composition module | Cross-role composition (server entry imports zero PyQt; client entry imports zero `database.*`) |
| `composition/` | Composition root + handle + component registry | typed contracts from each layer's bootstrap module | Layer internals; mutating Repository methods; UI rendering; HTTP routes |
| `phases/` | Per-phase invocation orchestrators | typed bootstrap contracts (Logging, Configuration, Database, Eventing, Reliability, Services, Communication, UI) | Layer internals; SQL; route definitions; UI widget construction |
| `shutdown/` | Shutdown orchestration | per-layer stop contracts; signal module | Force-kill mechanisms; layer internals |
| `locks/` | OS lock primitives | `os`, `pathlib`, platform-specific `msvcrt` (Windows) or `fcntl` (POSIX) | Layer internals; UI; Configuration raw reads |
| `startup/` | First-run + role change + fatal handler + rollback | UI's first-run compose entrypoint (delegated); Configuration; OS-native dialog adapter | UI rendering internals; Configuration raw reads |
| `compatibility/` | Migration-only shims with removal gates | legacy modules (`utils.app_config`, `_RemoteModule`-equivalent paths); `sys.modules` mutation contained here | Production code paths (CI removal-gate-check enforces) |
| `health/` | Readiness state source + view for Communication | Logging's HealthAssessor + InitState contract | Communication route definitions |
| `packaging/` | Per-role process shape + path resolution + OS startup | platform-specific OS adapters (Registry, LaunchAgent, systemd) | Layer internals; raw config reads |
| `observability/` | Lifecycle event taxonomy + duration metrics | Logging's structured Logger + MetricRegistry contract | Logging's redaction / sinks (Logging owns) |

### 4.3 Naming conventions

- **Protocols** (in `*_protocol.py` or inline): suffixed `Protocol` (e.g., `LifecycleComponent`, `ReadinessGate`, `FatalHandler`, `SingleInstanceLock`).
- **Concrete adapters**: descriptive name (e.g., `WindowsMsvcrtLock`, `PosixFcntlLock`, `WindowsMessageBoxFatalHandler`).
- **Dataclasses (frozen)**: descriptive name (e.g., `LifecycleHandle`, `LifecycleBootstrapConfig`, `StartResult`, `StopResult`).
- **Composition functions**: `compose_<role>()` — verb prefix, no class wrapper.
- **Phase functions**: `phase<N>_<concern>()` — numeric prefix matches architecture §8 phase number.
- **Coordinators**: suffix `Coordinator` (e.g., `ShutdownCoordinator`, `FirstRunCoordinator`).
- **Shims**: suffix `Shim` (e.g., `RemoteModuleShim`, `DaemonThreadServerShim`).

### 4.4 File size discipline

Per Architecture Rules + architecture §29.2:
- Per-file warning: > 500 lines.
- Per-file failure: > 800 lines.
- Forces decomposition (eliminates 3,014-line `main.py` monolith).

### 4.5 No new top-level layer beyond `07_lifecycle/`

Per architecture §31.11. The package `Code/lifecycle/` corresponds to `layers/07_lifecycle/...`. Implementation may organize internally; does NOT create new top-level layers.

### 4.6 No `services/` / `ui/` / `database/` / `communication/` subpackages

Lifecycle-internal packages reflect Lifecycle concerns only. Cross-layer concerns are via injected typed bootstrap contracts.

### 4.7 Compatibility shim removal gates (cross-reference §22)

Each shim file has a single removal-gate condition:
- `remote_module_shim.py` — gate: zero `_RemoteModule` references outside `compatibility/`.
- `rpc_shim_lifecycle.py` — gate: all clients on ApiClient typed methods.
- `changes_fallback_lifecycle.py` — gate: all clients on EventStreamClient SSE.
- `daemon_thread_server_shim.py` — gate: server runs as separate process.
- `tray_scheduler_shim.py` — gate: scheduler emits typed events; UI tray subscribes via Eventing.
- `client_qtimer_daily_reset_shim.py` — gate: daily reset moved to Services & Jobs (Phase 1 of §29 migration).
- `late_wizard_restart_shim.py` — gate: Gateway pattern eliminates underlying issue.

CI removal-gate-check per §27.

### 4.8 Forbidden in module layout

- ❌ A new top-level layer outside `07_lifecycle/`.
- ❌ A `lifecycle/services/` or `lifecycle/database/` folder (those concerns owned by Services / Database).
- ❌ A `lifecycle/communication/` folder (Communication owns transport).
- ❌ A `lifecycle/eventing/` folder (Cross-Cutting Primitives owns).
- ❌ A `lifecycle/ui/` folder (UI owns rendering).
- ❌ Sub-packages that import `from PyQt6` if they are server-applicable.
- ❌ Sub-packages importing Repository / database engine internals.

### 4.9 Acceptance for module layout

- [ ] Target tree (§4.1) committed as part of this blueprint approval (no source code yet — just the tree).
- [ ] Static check: `lifecycle/composition/`, `lifecycle/phases/`, `lifecycle/shutdown/`, `lifecycle/health/` files have zero `from PyQt6` imports.
- [ ] Static check: `lifecycle/entrypoints/main_server.py` import graph zero PyQt.
- [ ] Static check: `lifecycle/entrypoints/main_client.py` import graph zero `from modules.database.X` startup paths.
- [ ] Static check: every file ≤ 500 lines (warning) / ≤ 800 lines (failure).
- [ ] Static check: zero new top-level packages outside `lifecycle/`.
- [ ] Static check: `compatibility/` exists only with removal-gate annotation.

---

## 5. LifecycleComponent Protocol Blueprint

> **Cross-references**: architecture §28.1 (LifecycleComponent Protocol) + §28.6 (failure rollback) + §22 (shutdown ordering).

### 5.1 Protocol shape

```
class LifecycleComponent(Protocol):
    """Each layer / sub-component exposing start/stop is a LifecycleComponent.

    LifecycleHandle invokes start() / stop() on registered components in
    topologically-sorted order (per ComponentRegistry).
    """

    name: str                              # closed-list per role; unique per registry
    role_applicability: tuple[Role, ...]   # ('server',), ('client',), ('standalone',), or all
    start_dependencies: tuple[str, ...]    # names of components that MUST start before this one
    stop_priority: int                     # explicit stop order override (default: reverse start order)

    def start(self, ctx: ComponentContext) -> StartResult: ...
    def stop(self, ctx: ComponentContext, timeout_seconds: float) -> StopResult: ...

    def health_contribution(self) -> HealthCheck | None: ...
    def readiness_contribution(self) -> ReadinessContribution | None: ...
    def is_idempotent(self) -> bool: ...
```

### 5.2 ComponentContext

```
@dataclass(frozen=True)
class ComponentContext:
    """Read-only context passed to start/stop methods.

    Provides handle-level access without exposing full LifecycleHandle mutation surface.
    """

    role: Role
    config_views: ConfigViews
    correlation_context: CorrelationContext
    structured_logger: Logger
    init_state: InitState                  # for atomic init_error read/write
    eventing: EventingPrimitive | None     # None during Phase 0–3
    reliability: ReliabilityPrimitive | None  # None during Phase 0–3
    progress_marshaller: ProgressMarshaller | None  # None in server mode
    cancel_token_factory: CancelTokenFactory
    diagnostic_id_generator: DiagnosticIdGenerator
```

### 5.3 StartResult

```
@dataclass(frozen=True)
class StartResult:
    component_name: str
    status: Literal['ok', 'failed', 'skipped']
    duration_ms: int
    error: BaseException | None            # typed; redacted for logging
    diagnostic_id: str | None              # populated on 'failed' + 'skipped' optional
    rollback_handle: object | None         # opaque handle the component returns for use in stop() during rollback
```

### 5.4 StopResult

```
@dataclass(frozen=True)
class StopResult:
    component_name: str
    status: Literal['ok', 'timeout', 'failed']
    duration_ms: int
    error: BaseException | None
```

### 5.5 ReadinessContribution

```
@dataclass(frozen=True)
class ReadinessContribution:
    """A component's contribution to overall readiness.

    Examples:
      - DatabaseComponent contributes 'database.ready' (UNHEALTHY if DB down).
      - CommunicationServerComponent contributes 'communication.transport.bound'.
      - SchedulerComponent contributes 'services.scheduler.ticking'.
    """

    component_name: str
    blocks_overall_readiness: bool         # True if missing/failed prevents readiness=true
    contributing_check: HealthCheck        # the underlying check for /health endpoint
```

### 5.6 Idempotency

Per §3.10 + Snake.md 7.18:
- `start()` is idempotent: second call after success returns `StartResult(status='ok', ...)` without re-init side effects.
- `stop()` is idempotent: second call after success returns `StopResult(status='ok', ...)` without re-stop attempts.

### 5.7 Failure classification

Each component's `start()` may raise:
- `FatalStartupError` (subclass): typed; cannot recover; Lifecycle exits.
- `RecoverableStartupError`: typed; component degraded; readiness false; process continues.
- Any unhandled exception: wrapped as `FatalStartupError` by phase orchestrator.

### 5.8 Rollback behavior

Per §3.21 + architecture §23.4:
- On phase failure, `LifecycleHandle.rollback_started_components()` invokes `stop()` on every component in `_started_components` stack in reverse.
- Stops are best-effort: a component that fails to stop logs WARNING but does not block subsequent rollbacks.

### 5.9 Component examples (full list per role)

#### 5.9.1 LocksComponent
- Acquires single-instance lock (client/standalone) or server PID lock (server).
- Phase 0; depends on nothing.
- Stop: releases lock + force-removes file (MAIN-07).
- Idempotent.

#### 5.9.2 MinimalLoggingComponent
- Invokes `LoggingBootstrap.start_minimal(logs_dir)`.
- Phase 1; depends on `LocksComponent`.
- Stop: no-op (full logging stop happens via FullLoggingComponent).

#### 5.9.3 ConfigurationComponent
- Invokes `ConfigStore.load()`.
- Resolves `RoleProfile.role`.
- Triggers first-run wizard if needed.
- Phase 2; depends on `MinimalLoggingComponent`.
- Stop: no-op.

#### 5.9.4 FullLoggingComponent
- Invokes `LoggingBootstrap.upgrade(logging_config)`.
- Constructs `InitState`, `ExcepthookInstaller.install_main_stage()`, `SentryAdapter.initialize()`, `HttpsTraceLogger.install()`.
- Phase 3; depends on `ConfigurationComponent`.
- Stop: invokes `LoggingBootstrap.stop()` LAST in shutdown.

#### 5.9.5 EventingComponent
- Invokes `EventingPrimitive.start()`.
- Phase 4; depends on `FullLoggingComponent`.
- Stop: stops AFTER all subscribers / publishers have unsubscribed.

#### 5.9.6 ReliabilityComponent
- Invokes `ReliabilityPrimitive.start()`.
- Phase 4; depends on `FullLoggingComponent`.
- Stop: in-flight retries cancelled cooperatively.

#### 5.9.7 DatabaseComponent
- Server / standalone only.
- Invokes `RecoveryBeforeInit.check_and_apply()` → `DatabaseEngine.start(config)`.
- On failure: server sets `InitState.set('db init error: ...')` (R6-13); standalone fatal.
- Phase 5; depends on `ReliabilityComponent`.
- Stop: `DatabaseEngine.close()` AFTER workers drained (G-10).

#### 5.9.8 CommunicationClientConfigComponent
- Client only.
- Constructs ApiClient + EventStreamClient; performs health probe (5 s); cert pinning verification.
- On failure: fatal.
- Phase 5; depends on `ReliabilityComponent`.
- Stop: F-008 `signal_shutdown()` + EventStream.stop().

#### 5.9.9 ServicesComponent
- Server / standalone only.
- Constructs Repositories + BL + Application Services + WorkerPool + JobRegistry + NotificationDispatcher port.
- Phase 6; depends on `DatabaseComponent`.
- Stop: WorkerPool.stop(timeout=10 s) — G-10 ordering.

#### 5.9.10 CommunicationServerComponent
- Server only.
- Invokes `CommunicationServer.start(config, application_services)`.
- F-002 5 s startup validation; F-26 plaintext refusal.
- Phase 7; depends on `ServicesComponent`.
- Stop: R5-6 graceful drain + SRV-08 cleanup ordering + F-046 unsubscribe + LCH-02 thread join.

#### 5.9.11 UiComponent
- Client / standalone only.
- Invokes UI's `compose_ui(handle, gateway, identity_context_factory)`.
- Phase 7; depends on `CommunicationClientConfigComponent` (client) or `ServicesComponent` (standalone).
- Stop: TRY-01 tray cleanup + MAIN-10 null window pre-cleanup + window.cleanup().

#### 5.9.12 SchedulerComponent
- Server / standalone only.
- R5-5 clock sanity check + `SchedulerPort.start()`.
- Phase 8; depends on `CommunicationServerComponent` (server) or `UiComponent` (standalone).
- Stop: `SchedulerPort.stop(timeout=10 s)`.

#### 5.9.13 ReadinessComponent
- All roles.
- Verifies `InitState.read() == (False, None)`.
- Verifies all registered HealthChecks → not UNHEALTHY.
- Sets `LifecycleHandle.readiness = True`.
- Phase 9; depends on all prior phase components.
- Stop: sets `readiness = False` FIRST in shutdown (so /health returns 503 STOPPING immediately).

#### 5.9.14 FirstRunComponent (Phase 2 sub-component)
- Triggered by ConfigurationComponent if config missing.
- Invokes UI's first-run wizard (client/standalone) or fails fatal (server pre-deployment).
- Phase 2 sub-step.

### 5.10 Forbidden in LifecycleComponent

- ❌ Component implementing layer-internal logic (Database engine, route handler, etc.).
- ❌ Component bypassing `LifecycleHandle` to access other components directly.
- ❌ Component mutating `LifecycleHandle.readiness` outside `ReadinessComponent`.
- ❌ Component starting work before `start()` returns.
- ❌ Component holding state that survives `stop()`.

### 5.11 Acceptance for LifecycleComponent

- [ ] Protocol committed at `lifecycle/composition/lifecycle_component.py`.
- [ ] Each component example (§5.9) implementable as a class fulfilling the Protocol.
- [ ] StartResult / StopResult / ReadinessContribution dataclasses committed.
- [ ] Test: idempotency — second `start()` after success is no-op.
- [ ] Test: rollback — failed start triggers stop on prior components in reverse.
- [ ] Test: per-role applicability — components register only for their `role_applicability` set.
- [ ] Test: dependency declaration — out-of-order start violation detected by topological sort.

---

## 6. LifecycleHandle Blueprint

> **Cross-references**: architecture §28.2 + §28.5 (no module-level globals). Replaces current `_app` ~25 globals + `_shutting_down` + `_shutdown_requested` + `_lock_handle` + `_check_queue_timer` + `_sigint_timer` + `_proxy_watchdog_timer` + `_daily_reset_*` + `_backup_worker` + `_last_reset_date`.

### 6.1 LifecycleHandle dataclass

```
@dataclass
class LifecycleHandle:
    """
    Per-role runtime state container. NO module-level globals.

    Replaces all current _app.* attributes from main.py.
    """

    # Identity
    role: Role
    config_views: ConfigViews                    # typed views from Configuration

    # Component state
    registry: ComponentRegistry
    _started_components: list[LifecycleComponent]   # rollback stack
    _phase: int                                   # 0..9
    _phase_state: PhaseState                      # 'pending' | 'running' | 'completed' | 'failed' | 'rolled_back'

    # Cross-cutting bootstrap
    init_state: InitState                          # F-044 atomic init_error
    structured_logger: Logger                      # populated after Phase 1
    eventing: EventingPrimitive | None             # populated after Phase 4
    reliability: ReliabilityPrimitive | None       # populated after Phase 4
    correlation_provider: CorrelationProvider | None
    excepthook_installer: ExcepthookInstaller | None

    # Role-specific component refs (None for roles that don't apply)
    database_engine: DatabaseEngine | None         # server / standalone
    application_services: ApplicationServiceRegistry | None  # server / standalone
    communication_server: CommunicationServer | None  # server
    communication_client: CommunicationClient | None  # client
    event_stream_client: EventStreamClient | None     # client
    ui_handle: UiHandle | None                        # client / standalone
    ui_service_gateway: UiServiceGateway | None       # client / standalone
    scheduler_port: SchedulerPort | None              # server / standalone
    worker_pool: WorkerPool | None                    # server / standalone
    tray_handle: TrayHandle | None                    # client / standalone (UI-owned)

    # Lock state
    _instance_lock_handle: object | None             # OS lock fd
    _instance_lock_path: Path | None
    _server_pid_lock_handle: object | None           # server only

    # Shutdown state
    _shutting_down: bool                              # H-01 latch
    _shutdown_signal: str | None                      # 'SIGINT' / 'SIGTERM' / 'SIGBREAK' / 'user-quit'
    _shutdown_started_at: float | None                # monotonic timestamp

    # Readiness state
    _readiness: bool                                  # False until Phase 9
    _readiness_lock: threading.Lock                   # F-044-equivalent for readiness

    # Startup error state
    _startup_error: BaseException | None
    _startup_error_phase: int | None
    _startup_diagnostic_id: str | None

    # Cancellation
    _global_cancel_token: CancelToken                 # cooperative shutdown signal
    _signal_bridge_timer: object | None                # F-018 QTimer (client/standalone only)
    _check_queue_timer: object | None                  # legacy compat; retired per §22

    # Exit code
    _exit_code: int                                    # set during stop / fatal handler
```

### 6.2 LifecycleHandle methods

```
class LifecycleHandle:
    def start(self) -> StartResult:
        """Invoke phases 0-9 in order; rollback on failure.

        Returns StartResult(status='ok', ...) on Phase 9 complete.
        Raises FatalStartupError on unrecoverable failure (after rollback).
        """
        for phase_num in range(10):
            try:
                self._run_phase(phase_num)
            except FatalStartupError as e:
                self.record_startup_error(e, phase_num)
                self.rollback_started_components()
                raise
        return StartResult(status='ok', ...)

    def stop(self, timeout_seconds: float = 30.0) -> StopResult:
        """Reverse-order shutdown.

        H-01 idempotent: second call returns immediately.
        """
        with self._readiness_lock:
            if self._shutting_down:
                return StopResult(status='ok', ...)  # already stopping/stopped
            self._shutting_down = True
            self._readiness = False  # readiness false IMMEDIATELY at shutdown start
            self._shutdown_started_at = time.monotonic()

        # Reverse-order stop
        for component in reversed(self._started_components):
            try:
                deadline = self._compute_per_component_deadline(component, timeout_seconds)
                component.stop(self._build_context(), deadline)
            except Exception as e:
                self._logger.error('lifecycle.shutdown.phase.failed', extra={'component': component.name, ...})
                # continue — best-effort
        return StopResult(status='ok', ...)

    def request_shutdown(self, signal_name: str | None = None) -> None:
        """Set shutdown flag; main thread / lifecycle loop will consume.

        Called from signal handler — does NOT call stop() directly (tripwire).
        """
        self._shutdown_signal = signal_name

    def set_readiness(self, ready: bool, reason: str | None = None) -> None:
        """Atomic readiness transition.

        Only ReadinessComponent at Phase 9 sets ready=True.
        Only stop() sets ready=False at shutdown start.
        """
        with self._readiness_lock:
            self._readiness = ready
        # Notify HealthAssessor
        self._init_state.update_phase(...)

    def get_readiness(self) -> bool:
        """Read current readiness state. Used by Communication route guard."""
        with self._readiness_lock:
            return self._readiness

    def record_startup_error(self, error: BaseException, phase: int) -> None: ...
    def register_component(self, component: LifecycleComponent) -> None: ...
    def component_started(self, component: LifecycleComponent) -> None: ...
    def component_failed(self, component: LifecycleComponent, error: BaseException) -> None: ...
    def rollback_started_components(self) -> None: ...
    def wait_for_shutdown_signal(self) -> None: ...
    def show_fatal_dialog(self, error: BaseException) -> None: ...
    def exit_code_for_error(self, error: BaseException) -> int: ...
    def exit_code_for_shutdown(self) -> int: ...
    def close(self) -> None: ...

    def _run_phase(self, phase_num: int) -> None: ...
    def _build_context(self) -> ComponentContext: ...
    def _compute_per_component_deadline(self, component, total_timeout): ...
```

### 6.3 No module-level globals

Per Architecture Rules §7.1 + architecture §28.5:
- All previous `_app.X` attributes encapsulated as `LifecycleHandle` private state.
- NO `globals()['_logger_initialized'] = True`.
- NO `_app` module container.
- NO module-level `_shutting_down`, `_lock_handle`, `_sigint_timer`, etc.

CI grep for `globals()[` mutations + `_app =` module-level assignments → fail.

### 6.4 Encapsulation discipline

- All mutation of `LifecycleHandle` state happens through methods (`start`, `stop`, `request_shutdown`, `set_readiness`, `record_startup_error`, etc.).
- Direct attribute write from outside the handle = AST violation (per §27).
- Read access via getter methods (`get_readiness()`, `current_phase()`, `shutdown_started_at()`).

### 6.5 Thread-safety

- `_readiness_lock` wraps readiness state read/write.
- `start()` not thread-safe by design (called once, on main thread).
- `stop()` thread-safe via H-01 latch (`_shutting_down` checked under lock).
- `request_shutdown()` thread-safe (signal handlers may call from any thread).

### 6.6 Forbidden in LifecycleHandle

- ❌ Module-level globals replicating handle state.
- ❌ `globals()[...]` mutation.
- ❌ Direct attribute mutation from outside the handle.
- ❌ Multiple `LifecycleHandle` instances per process (singleton via composition function return).
- ❌ `LifecycleHandle.start()` re-invoked after success (idempotent no-op preferred OR raise; choose latter for clarity).

### 6.7 Acceptance for LifecycleHandle

- [ ] Dataclass committed at `lifecycle/composition/lifecycle_handle.py`.
- [ ] All 25+ current `_app.X` attributes replaced as `LifecycleHandle` private fields.
- [ ] H-01 one-way latch preserved (test: re-entrant `stop()` → no-op).
- [ ] Atomic readiness preserved (test: concurrent `set_readiness` + `get_readiness` consistent).
- [ ] No module-level globals (CI grep + AST).
- [ ] Test: `start()` invokes phases 0-9 in order.
- [ ] Test: `stop()` reverses order.
- [ ] Test: `record_startup_error` populates handle; `rollback_started_components` invokes stop in reverse.
- [ ] Test: signal handler-style call to `request_shutdown` from thread is safe.

---

## 7. ComponentRegistry / Dependency Graph Blueprint

> **Cross-references**: architecture §28.1 + §28.6 (rollback). Topological sort per role; cycle detection; duplicate name detection.

### 7.1 ComponentRegistry shape

```
class ComponentRegistry:
    """Closed-list registry of LifecycleComponents per role.

    Composition functions register components manually; registry validates
    dependency graph at registration time + computes topological order.
    """

    def __init__(self):
        self._components: dict[str, LifecycleComponent] = {}

    def register(self, component: LifecycleComponent) -> None:
        """Register a component. Validates uniqueness."""
        if component.name in self._components:
            raise DuplicateComponentError(component.name)
        self._components[component.name] = component

    def for_role(self, role: Role) -> tuple[LifecycleComponent, ...]:
        """Returns components applicable to the given role."""
        return tuple(c for c in self._components.values() if role in c.role_applicability)

    def topological_order(self, role: Role) -> tuple[LifecycleComponent, ...]:
        """Returns components in start order (dependencies first).

        Validates:
          - No cycles.
          - All start_dependencies are registered for this role.
          - Phase ordering preserved (Phase N before Phase N+1).
        """
        applicable = self.for_role(role)
        return self._topological_sort(applicable)

    def reverse_stop_order(self, role: Role, started: tuple[LifecycleComponent, ...]) -> tuple[LifecycleComponent, ...]:
        """Returns components in stop order (reverse of started subset)."""
        return tuple(reversed(started))
```

### 7.2 Topological sort

Per architecture §28.6:
- Standard Kahn's algorithm or DFS-based topological sort.
- Validates:
  - **No cycles**: detected as residual nodes after sort.
  - **Missing dependency**: each `start_dependencies[i]` MUST exist in registry for role.
  - **Role applicability**: dependencies must be applicable to same role(s).

### 7.3 Validation at registration

- `register(component)`:
  - Validates uniqueness (duplicate name → `DuplicateComponentError`).
  - Validates `start_dependencies` are non-circular (deferred until `topological_order` call).
- `topological_order(role)`:
  - Computes sort.
  - On cycle → `ComponentDependencyCycleError(cycle: tuple[str, ...])`.
  - On missing dep → `MissingDependencyError(component=, missing=)`.
  - On non-applicable dep → `RoleApplicabilityMismatchError(component=, dep=, role=)`.

### 7.4 Role filtering

Per architecture §28.5:
- `for_role(role)` returns subset matching `role_applicability`.
- Server: includes server-side components only.
- Client: includes client-side components only.
- Standalone: includes server-side + UI components.

### 7.5 Phase ordering

Per architecture §8 + §28.6:
- Each component implicitly belongs to a phase (declared via `start_dependencies` chain).
- Topological sort respects phase boundaries: Phase N components before Phase N+1.
- An optional explicit `phase: int` field on each component (0..9) provides additional check.

### 7.6 Composition functions register manually

Per architecture §28.8 (explicit composition):

```
def compose_server(config) -> LifecycleHandle:
    handle = LifecycleHandle(role=Role.SERVER, ...)
    registry = ComponentRegistry()

    # Phase 0
    registry.register(LocksComponent(...))

    # Phase 1
    registry.register(MinimalLoggingComponent(...))

    # Phase 2
    registry.register(ConfigurationComponent(...))

    # Phase 3
    registry.register(FullLoggingComponent(...))

    # Phase 4
    registry.register(EventingComponent(...))
    registry.register(ReliabilityComponent(...))

    # Phase 5
    registry.register(DatabaseComponent(...))

    # Phase 6
    registry.register(ServicesComponent(...))

    # Phase 7
    registry.register(CommunicationServerComponent(...))

    # Phase 8
    registry.register(SchedulerComponent(...))

    # Phase 9
    registry.register(ReadinessComponent(...))

    # Validate
    order = registry.topological_order(Role.SERVER)

    handle.registry = registry
    return handle
```

NO magic auto-discovery. NO decorator-based registration. NO config-file-driven registration.

### 7.7 Failure rollback computation

Per §3.21 + architecture §28.6:
- `LifecycleHandle._started_components: list[LifecycleComponent]` tracks successfully started components.
- On phase failure: invoke `stop()` on each component in reverse order of the list.
- Stops are best-effort.

### 7.8 Duplicate component error

`DuplicateComponentError(name: str)` raised at `register()` if `name` already in registry.

### 7.9 Cycle detection

`ComponentDependencyCycleError(cycle: tuple[str, ...])` raised at `topological_order()`.

### 7.10 No DI framework

Per §3.1 + architecture §28.8:
- NO `dependency-injector`, `pinject`, `inject`, or similar framework.
- NO decorator-based wiring.
- NO config-file-driven wiring.

### 7.11 Forbidden in ComponentRegistry

- ❌ Magic auto-discovery (e.g., scanning `lifecycle.components.*` modules).
- ❌ Lazy registration (all registrations in `compose_*()` body).
- ❌ Component fetching by string name at runtime (constructor injection only).
- ❌ Mutable registry state after `topological_order()` called.

### 7.12 Acceptance for ComponentRegistry

- [ ] Class committed at `lifecycle/composition/component_registry.py`.
- [ ] DependencyGraph algorithm committed at `lifecycle/composition/dependency_graph.py`.
- [ ] Test: duplicate registration → `DuplicateComponentError`.
- [ ] Test: missing dependency → `MissingDependencyError`.
- [ ] Test: cyclic dependencies → `ComponentDependencyCycleError`.
- [ ] Test: role mismatch → `RoleApplicabilityMismatchError`.
- [ ] Test: topological sort produces valid order respecting phases.
- [ ] Test: per-role subset (server has Database; client does not).
- [ ] Static check: no `dependency-injector` / `pinject` / `inject` imports.

---

## 8. Role-Specific Composition Functions Blueprint

> **هذا قِسم إِلزامي.** Cross-references: architecture §28 + §9 (server) + §10 (client) + §11 (standalone).

### 8.1 compose_server() blueprint

Location: `lifecycle/composition/compose_server.py`.

Signature:
```
def compose_server(config: LifecycleBootstrapConfig) -> LifecycleHandle:
    """Server-mode composition root.

    NO PyQt imports in this function's import graph (CI-enforced per §27).
    NO UI module imports.
    NO Application Service mutating calls (Lifecycle constructs; Communication invokes).
    """
```

#### Components registered (in declaration order)

```
handle = LifecycleHandle(role=Role.SERVER, config_views=ConfigViews.from_config(config), ...)
registry = ComponentRegistry()

# ─── Phase 0 ──────────────────────────────────────
registry.register(LocksComponent(
    role=Role.SERVER,
    lock_factory=ServerPidLockFactory,         # F-06 server-specific PID lock
))

# ─── Phase 1 ──────────────────────────────────────
registry.register(MinimalLoggingComponent(
    logging_bootstrap=logging_bootstrap,       # injected
))

# ─── Phase 2 ──────────────────────────────────────
registry.register(ConfigurationComponent(
    config_store=config_store,                 # Configuration future
    role_validator=RoleValidator(allowed=(Role.SERVER,)),
    first_run_handler=ServerFirstRunHandler(),  # server has no UI; missing config → fatal
))

# ─── Phase 3 ──────────────────────────────────────
registry.register(FullLoggingComponent(
    logging_bootstrap=logging_bootstrap,
    excepthook_installer=excepthook_installer,
    sentry_adapter=sentry_adapter,
    https_trace_logger=https_trace_logger,
))

# ─── Phase 4 ──────────────────────────────────────
registry.register(EventingComponent(eventing_primitive=eventing_primitive))
registry.register(ReliabilityComponent(reliability_primitive=reliability_primitive))

# ─── Phase 5 ──────────────────────────────────────
registry.register(RecoveryBeforeInitComponent(
    recovery_check=database_recovery_check,
    operator_prompt=ServerCliRecoveryPrompt(),  # CLI prompt; no UI
))
registry.register(DatabaseComponent(
    engine_factory=DatabaseEngineFactory(database_config),
))

# ─── Phase 6 ──────────────────────────────────────
registry.register(ServicesComponent(
    repositories_factory=RepositoriesFactory,
    bl_factory=BlContractsFactory,
    application_services_factory=ServerApplicationServicesFactory,
    worker_pool_config=worker_pool_config,
    job_registry_factory=ServerJobRegistryFactory,
))

# ─── Phase 7 ──────────────────────────────────────
registry.register(CommunicationServerComponent(
    server_factory=CommunicationServerFactory,
    readiness_gate=handle.readiness_gate_view(),  # injected for route handlers
    legacy_rpc_compat=config.compat_legacy_rpc_enabled,
    legacy_changes_compat=config.compat_changes_enabled,
))

# ─── Phase 8 ──────────────────────────────────────
registry.register(SchedulerComponent(
    scheduler_factory=ServerSchedulerFactory,
    clock_sanity_check=ConfigurationClockSanityCheck,  # R5-5
))

# ─── Phase 9 ──────────────────────────────────────
registry.register(ReadinessComponent())

# Validate + store
order = registry.topological_order(Role.SERVER)
handle.registry = registry
return handle
```

#### Excluded components (server zero-imports)

- ❌ `UiComponent` — NOT registered.
- ❌ `CommunicationClientConfigComponent` — NOT registered (server is the server, not a client of itself).
- ❌ `_RemoteModule` shim — NOT registered.
- ❌ `client_qtimer_daily_reset_shim` — NOT registered.
- ❌ Any `from PyQt6` import in compose_server's import graph.

### 8.2 compose_client() blueprint

Location: `lifecycle/composition/compose_client.py`.

#### Components registered

```
handle = LifecycleHandle(role=Role.CLIENT, ...)
registry = ComponentRegistry()

# Phase 0
registry.register(LocksComponent(role=Role.CLIENT, lock_factory=SingleInstanceLockFactory))

# Phase 1
registry.register(MinimalLoggingComponent(logging_bootstrap=logging_bootstrap))

# Phase 2
registry.register(ConfigurationComponent(
    config_store=config_store,
    role_validator=RoleValidator(allowed=(Role.CLIENT, Role.STANDALONE)),  # standalone fallback on cancel
    first_run_handler=ClientFirstRunHandler(ui_first_run_compose_factory=...),  # UI presents
))

# Phase 3
registry.register(FullLoggingComponent(...))

# Phase 4
registry.register(EventingComponent(eventing_primitive=eventing_primitive))
registry.register(ReliabilityComponent(reliability_primitive=reliability_primitive))

# Phase 5 (client-specific)
registry.register(CommunicationClientConfigComponent(
    api_client_factory=ApiClientFactory,
    health_probe_timeout_seconds=5.0,
    cert_pinning_verifier=cert_pinning_verifier,
))

# Phase 6 SKIPPED — no Application Services in client

# Phase 7
registry.register(EventStreamClientComponent(event_stream_factory=EventStreamClientFactory))
registry.register(ServerWatchdogComponent(  # compatibility shim per §22
    watchdog_factory=ServerWatchdogFactory,
))
registry.register(UiServiceGatewayComponent(  # constructs ClientGateway
    gateway_factory=ClientGatewayFactory,
    api_client_provider=lambda: handle.communication_client,
    event_stream_provider=lambda: handle.event_stream_client,
))
registry.register(UiComponent(
    ui_compose_factory=UiComposeFactory,
    role=Role.CLIENT,
))

# Phase 8 SKIPPED — no scheduler in client

# Phase 9
registry.register(ReadinessComponent())

# Validate + store
order = registry.topological_order(Role.CLIENT)
handle.registry = registry
return handle
```

#### Excluded components (client zero-DB)

- ❌ `DatabaseComponent` — NOT registered.
- ❌ `ServicesComponent` — NOT registered.
- ❌ `CommunicationServerComponent` — NOT registered.
- ❌ `SchedulerComponent` — NOT registered (client has no scheduler).
- ❌ `from modules.database` startup imports anywhere in compose_client's import graph.
- ❌ DB credentials (Configuration's typed view does not provide DB credentials in client mode).

### 8.3 compose_standalone() blueprint

Location: `lifecycle/composition/compose_standalone.py`.

#### Components registered

```
handle = LifecycleHandle(role=Role.STANDALONE, ...)
registry = ComponentRegistry()

# Phase 0
registry.register(LocksComponent(role=Role.STANDALONE, lock_factory=SingleInstanceLockFactory))

# Phase 1
registry.register(MinimalLoggingComponent(...))

# Phase 2
registry.register(ConfigurationComponent(
    config_store=config_store,
    role_validator=RoleValidator(allowed=(Role.STANDALONE, Role.CLIENT)),  # client fallback
    first_run_handler=ClientFirstRunHandler(ui_first_run_compose_factory=...),  # UI presents
))

# Phase 3
registry.register(FullLoggingComponent(...))

# Phase 4
registry.register(EventingComponent(eventing_primitive=eventing_primitive))
registry.register(ReliabilityComponent(reliability_primitive=reliability_primitive))

# Phase 5
registry.register(RecoveryBeforeInitComponent(
    recovery_check=database_recovery_check,
    operator_prompt=UiRecoveryPrompt(...),  # standalone has UI
))
registry.register(DatabaseComponent(engine_factory=DatabaseEngineFactory(database_config)))

# Phase 6
registry.register(ServicesComponent(
    repositories_factory=RepositoriesFactory,
    bl_factory=BlContractsFactory,
    application_services_factory=StandaloneApplicationServicesFactory,
    worker_pool_config=worker_pool_config,
    job_registry_factory=StandaloneJobRegistryFactory,
))

# Phase 7 (NO Communication server; UI uses StandaloneGateway directly)
registry.register(UiServiceGatewayComponent(  # constructs StandaloneGateway
    gateway_factory=StandaloneGatewayFactory,
    application_services_provider=lambda: handle.application_services,
))
registry.register(UiComponent(
    ui_compose_factory=UiComposeFactory,
    role=Role.STANDALONE,
))

# Phase 8
registry.register(SchedulerComponent(
    scheduler_factory=StandaloneSchedulerFactory,
    clock_sanity_check=ConfigurationClockSanityCheck,
))

# Phase 9
registry.register(ReadinessComponent())

# Validate + store
order = registry.topological_order(Role.STANDALONE)
handle.registry = registry
return handle
```

#### Standalone keeps boundaries

- UI → UiServiceGateway (StandaloneGateway concrete) → Application Services → Database.
- No UI → Repository direct.
- No `_RemoteModule`.
- Same service contracts as distributed.

### 8.4 Identical Logger Factory

All three composition functions construct the same `Logger` factory (per Logging future §17.4); the role-specific config differs (LOGS_DIR per role; sink set per role).

### 8.5 Construction order within `compose_*()`

1. Build `LifecycleBootstrapConfig` from injected raw config (typed views).
2. Construct `LifecycleHandle(role=...)`.
3. Construct cross-cutting infrastructure stubs (logging_bootstrap, eventing_primitive, reliability_primitive — instances created but not yet started).
4. Construct each `LifecycleComponent` with its dependencies.
5. Register each component on `ComponentRegistry`.
6. Validate via `topological_order(role)`.
7. Return handle.

### 8.6 Forbidden in composition functions

- ❌ Server-side `compose_server()` importing PyQt / UI modules.
- ❌ Client-side `compose_client()` importing `database.*` startup paths.
- ❌ Standalone `compose_standalone()` UI importing Repository directly.
- ❌ Magic auto-discovery / decorator-based registration.
- ❌ Mutating `LifecycleHandle` after `topological_order()` succeeds.

### 8.7 Acceptance for composition functions

- [ ] Three explicit `compose_*()` functions committed at `lifecycle/composition/compose_*.py`.
- [ ] Static check: `compose_server()` import graph zero PyQt.
- [ ] Static check: `compose_client()` import graph zero `database.*` startup imports.
- [ ] Static check: `compose_standalone()` does not register CommunicationServerComponent.
- [ ] Test: each composition function validates topological order without errors.
- [ ] Test: each composition function returns a `LifecycleHandle` ready to invoke `start()`.
- [ ] Test: per-role component subset matches §5.9 expected list.

---

## 9. Boot Phases Blueprint

> **Cross-references**: architecture §8 (10 phases) + §13 (logging bootstrap) + §14 (config bootstrap) + §15 (database) + §16 (eventing/reliability) + §17 (services) + §18 (communication) + §19 (UI) + §20 (scheduler).

### 9.1 Phase 0 — Process entry / runtime guard

**Location**: `lifecycle/phases/phase0_process_entry.py`.

**Component**: `LocksComponent` (acquired here) + `ExcepthookInstaller.install_module_stage()` (Logging-owned, invoked here).

**Inputs**: `LifecycleBootstrapConfig` (CLI/env parsed).

**Output**: single-instance lock acquired; atexit registered; module-stage excepthook installed.

**Failure behavior**:
- Lock acquire failure on alive PID → write show-signal + exit 0 (graceful — second-instance success).
- Lock acquire failure on stale PID → MAIN-04 takeover succeeds.
- Permission denied / OS error → MAIN-14 catch-any-exception → fatal handler (stderr fallback) + sys.exit(1).
- DataDirectoryError → fatal handler dispatch + sys.exit(1) (F-002).

**Rollback behavior**: release lock + force-remove file (MAIN-07).

**Role applicability**: all (server / client / standalone).

**Acceptance tests**:
- [ ] Lock acquired on first start.
- [ ] Stale-lock takeover (MAIN-04).
- [ ] atexit fires on every sys.exit() path (MAIN-13).
- [ ] DataDirectoryError → native fatal dialog + exit 1.
- [ ] Module-stage excepthook installed; KeyboardInterrupt preserved (HOOK-INV-02).

### 9.2 Phase 1 — Minimal logging

**Location**: `lifecycle/phases/phase1_minimal_logging.py`.

**Component**: `MinimalLoggingComponent`.

**Inputs**: LOGS_DIR resolved.

**Output**: `LoggingBootstrap.start_minimal()` returns; minimal stderr + JSONL sinks attached.

**Failure behavior**: `LoggingSetupError` → fatal handler dispatch + sys.exit(1) (F-002 / F-003).

**Rollback behavior**: no rollback at Phase 1 (logging not yet up; nothing else to stop).

**Role applicability**: all.

**Acceptance tests**:
- [ ] LOG-INV-04 at-least-one-observable.
- [ ] LOG-INV-09 side-effect-free import.
- [ ] LOG-INV-11 LoggingSetupError NOT OSError.

### 9.3 Phase 2 — Configuration / RoleProfile / Secrets

**Location**: `lifecycle/phases/phase2_configuration.py`.

**Component**: `ConfigurationComponent` + `FirstRunComponent` (sub-component).

**Inputs**: typed `ConfigStore.load()`; `RoleProfile` resolved.

**Output**: `RoleProfile.role` available; `SecretConfig` loaded; `ConfigViews` populated.

**Failure behavior**:
- `ConfigurationCorruptError` → fatal (MAIN-02 preserved).
- `RoleResolutionError` → fatal (R9-4 preserved).
- First-run cancelled → standalone fallback (MAIN-12 preserved).
- Missing required secret in server mode → fatal.

**Rollback behavior**: rollback Phase 1 → `MinimalLoggingComponent.stop()`.

**Role applicability**: all.

**Acceptance tests**:
- [ ] R4-13 3-role schema enforced.
- [ ] MAIN-02 fail-closed corrupt config preserved.
- [ ] R9-4 fail-loud invalid role preserved.
- [ ] MAIN-12 wizard cancel → standalone fallback.

### 9.4 Phase 3 — Full Logging / Diagnostics

**Location**: `lifecycle/phases/phase3_full_logging.py`.

**Component**: `FullLoggingComponent`.

**Inputs**: typed `LoggingConfig` view from Configuration.

**Output**: full structured JSONL sinks attached; `InitState` constructed; `ExcepthookInstaller.install_main_stage()`; `SentryAdapter.initialize()` (R9-4 early init); `HttpsTraceLogger` installed.

**Failure behavior**:
- Full Logging upgrade → log WARNING via minimal logger + continue (degraded).
- Sentry init failure → outcome recorded; `_enabled=False`; continue.
- Excepthook install failure → log ERROR + continue (module-stage handler still active).

**Rollback behavior**: rollback Phases 1-2.

**Role applicability**: all.

**Acceptance tests**:
- [ ] R9-4 Sentry early init.
- [ ] F-044 atomic init_error preserved.
- [ ] HttpsTraceLogger installed.
- [ ] HOOK-INV-01 two-stage excepthook.

### 9.5 Phase 4 — Cross-cutting primitives

**Location**: `lifecycle/phases/phase4_cross_cutting.py`.

**Component**: `EventingComponent` + `ReliabilityComponent`.

**Inputs**: typed configs from Configuration.

**Output**: `EventingPrimitive.start()` + `ReliabilityPrimitive.start()`; main-thread marshaller wired (Qt event loop in client/standalone; thread/asyncio in server).

**Failure behavior**: fatal (foundational); rollback Phases 1-3.

**Role applicability**: all.

**Acceptance tests**:
- [ ] Eventing primitive available before any subscriber registers.
- [ ] Reliability primitive available before any retry/breaker use.
- [ ] Main-thread marshaller wired correctly per role.

### 9.6 Phase 5 — Role-specific infrastructure

**Location**: `lifecycle/phases/phase5_infrastructure.py`.

**Components per role**:
- Server / Standalone: `RecoveryBeforeInitComponent` + `DatabaseComponent`.
- Client: `CommunicationClientConfigComponent` (ApiClient + health probe + cert verification).

**Inputs**: typed `DatabaseConfig` / `CommunicationConfig`.

**Output**:
- Server / Standalone: DB pool open, schema verified.
- Client: ApiClient configured + server reachable + version match + cert pinned.

**Failure behavior**:
- Server DB unavailable → `InitState.set('db init error: ...')` (R6-13); server proceeds; /health 503.
- Standalone DB unavailable → fatal.
- Client server unreachable / version mismatch / cert mismatch → fatal.
- F-26 plaintext refusal (server) → fatal.

**Rollback behavior**: rollback Phases 1-4.

**Acceptance tests**:
- [ ] Recovery-before-init preserved.
- [ ] R6-13 init_error → /health 503 preserved (server).
- [ ] F-012 SMB invariant preserved.
- [ ] F-26 plaintext refusal preserved.
- [ ] Client cert mismatch → fatal-closed.

### 9.7 Phase 6 — Services / Application composition

**Location**: `lifecycle/phases/phase6_services.py`.

**Component**: `ServicesComponent` (server / standalone only; client SKIPS).

**Inputs**: DatabaseEngine + Eventing + Reliability + Configuration views.

**Output**: Repositories + BL contracts + Application Services + WorkerPool + JobRegistry + NotificationDispatcher port constructed.

**Failure behavior**: `ServiceConstructionError` → fatal; rollback Phases 1-5.

**Acceptance tests**:
- [ ] Application Services constructed via DI; no globals.
- [ ] WorkerPool ready before scheduler starts (Phase 6 before Phase 8).
- [ ] Client mode skips this phase entirely.

### 9.8 Phase 7 — Communication / UI startup

**Location**: `lifecycle/phases/phase7_communication_ui.py`.

**Components per role**:
- Server: `CommunicationServerComponent`.
- Client: `EventStreamClientComponent` + `ServerWatchdogComponent` (compat) + `UiServiceGatewayComponent` (ClientGateway) + `UiComponent`.
- Standalone: `UiServiceGatewayComponent` (StandaloneGateway) + `UiComponent` (no Communication server).

**Inputs**: All Phase 6 outputs (server/standalone) or Phase 5 (client).

**Output**:
- Server: HTTP/SSE bound; serving 503 STARTING until Phase 9.
- Client: ApiClient + EventStreamClient + UI MainWindow visible.
- Standalone: UI MainWindow visible; UiServiceGateway (StandaloneGateway) ready.

**Failure behavior**:
- Server `PortBindFailureError` → fatal + rollback.
- Client UI start failure → fatal.
- Client `EventStreamClient` start failure → degrade gracefully (per Communication §15 full_resync on reconnect).

**Acceptance tests**:
- [ ] Server bound; /health returns 503 STARTING (per §10.1).
- [ ] Server F-002 startup validation preserved.
- [ ] Client UI MainWindow visible.
- [ ] Standalone UI MainWindow visible.
- [ ] Server zero PyQt imports at runtime.

### 9.9 Phase 8 — Jobs / scheduler / background loops

**Location**: `lifecycle/phases/phase8_jobs.py`.

**Component**: `SchedulerComponent` (server / standalone only; client SKIPS).

**Inputs**: All Phase 7 outputs.

**Output**: SchedulerPort started; registered jobs scheduled.

**Failure behavior**: scheduler start failure → fatal + rollback (server may degrade per Services & Jobs).

**Acceptance tests**:
- [ ] R5-5 server clock sanity preserved.
- [ ] Scheduler started in server / standalone only.
- [ ] Client mode skips this phase.

### 9.10 Phase 9 — Readiness TRUE

**Location**: `lifecycle/phases/phase9_readiness.py`.

**Component**: `ReadinessComponent`.

**Inputs**: all prior phases complete.

**Output**: `LifecycleHandle.readiness = True`; HealthAssessor reports OK; /health returns 200; /ready returns 200; protected endpoints unblocked.

**Failure behavior**: any HealthCheck UNHEALTHY at this point → readiness stays False; investigate.

**Acceptance tests**:
- [ ] /health returns 200 only after Phase 9.
- [ ] InitState atomic read preserved (F-044).
- [ ] Protected endpoints unblock at readiness=true.

### 9.11 Phase ordering enforcement

Per §7.5 + architecture §28.6:
- `ComponentRegistry.topological_order(role)` enforces dependency-respecting order.
- Each component's implicit phase declared via `start_dependencies` chain.
- Out-of-order invocation → CRITICAL log + abort.

### 9.12 Acceptance for boot phases

- [ ] Each phase committed at `lifecycle/phases/phase<N>_<concern>.py`.
- [ ] Per-phase failure handling tested.
- [ ] Phase order enforced via component dependency declarations.
- [ ] Per-role phase subset (client skips Phase 5 server-side / Phase 6 / Phase 8).
- [ ] Test: out-of-order phase invocation detected.

---

## 10. Readiness Gate Blueprint

> **هذا قِسم إِلزامي.** Cross-references: architecture §21 + §21.3.1 (readiness gate amendment) + Logging future §13. Single source of readiness state; Communication route handlers consume.

### 10.1 ReadinessGate single source

**Location**: `lifecycle/health/readiness_gate.py`.

```
class ReadinessGate:
    """Single canonical source of process readiness state.

    Lifecycle owns the state. Logging's HealthAssessor reads via this gate.
    Communication's route handlers consult this gate to decide 503 NOT_READY.
    """

    def __init__(self, init_state: InitState, lifecycle_handle_view: LifecycleHandleReadinessView):
        self._init_state = init_state
        self._handle = lifecycle_handle_view
        self._lock = threading.Lock()
        self._state: Literal['STARTING', 'OK', 'DEGRADED', 'UNHEALTHY', 'STOPPING'] = 'STARTING'
        self._last_transition_at: str | None = None
        self._reason: str | None = None  # redacted

    def get_state(self) -> ReadinessState:
        with self._lock:
            return ReadinessState(
                state=self._state,
                ready=self._state == 'OK' or self._state == 'DEGRADED',
                reason=self._reason,
                last_transition_at=self._last_transition_at,
            )

    def transition(self, new_state, reason=None):
        with self._lock:
            old_state = self._state
            self._state = new_state
            self._reason = reason
            self._last_transition_at = now_iso()
        # Log event_name='lifecycle.readiness.changed'
```

### 10.2 ReadinessState dataclass

```
@dataclass(frozen=True)
class ReadinessState:
    state: Literal['STARTING', 'OK', 'DEGRADED', 'UNHEALTHY', 'STOPPING']
    ready: bool                       # True only when state in {OK, DEGRADED}
    reason: str | None                # redacted; null when ready
    last_transition_at: str | None    # ISO 8601 UTC
```

### 10.3 LifecycleHandle ↔ ReadinessGate integration

`LifecycleHandle.set_readiness(ready, reason)` invokes `ReadinessGate.transition(...)`:
- Phase 0–8 in progress → `state='STARTING'`.
- Phase 9 complete → `state='OK'` (or `'DEGRADED'` if any non-blocking HealthCheck DEGRADED).
- DB unavailable in server (R6-13) → `state='UNHEALTHY'` (init_error set).
- Shutdown started → `state='STOPPING'`.

### 10.4 Logging HealthAssessor / InitState integration

Per Logging future §13 + architecture §21.5:
- `InitState` adapter is shared single-source for atomic init_error read/write (F-044 preserved).
- `HealthAssessor` reads `ReadinessGate.get_state()` to compute overall response.
- `HealthAssessor.assess(ctx)` returns response with `state` matching ReadinessGate.

### 10.5 Communication route guard integration

Per architecture §21.3.1 + Communication Architecture §23.11 + Communication Blueprint §24a (RCG-003 / F-011 reconciliation).

#### ReadinessGateView (read-only Protocol for Communication)

**Location**: `lifecycle/health/readiness_gate_view.py`.

```
class ReadinessGateView(Protocol):
    """Read-only view for Communication's route handlers.

    Communication does NOT maintain its own readiness flag.
    Single source: Lifecycle's ReadinessGate.
    """

    def is_ready(self) -> bool: ...
    def current_state(self) -> ReadinessState: ...
```

Concrete: `ReadinessGate` itself implements this read-only Protocol.

#### Communication enforcement reference

Communication Blueprint §24a declares `ReadinessGateMiddleware` that consumes this Protocol via DI and applies the canonical 503 envelope (`SERVER_STARTING` / `SERVER_STOPPING` / `SERVER_NOT_READY` per Communication Architecture §23.11.5). Lifecycle owns the gate state + Protocol surface; Communication owns the route-level enforcement + wire envelope. No duplicated readiness state.

#### Route handler integration pattern

Communication route handlers consult the gate via DI:

```
# Communication-side (per Communication future)
class ProtectedRouteHandler:
    def __init__(self, readiness_gate: ReadinessGateView, application_service, ...):
        self._readiness_gate = readiness_gate
        self._service = application_service

    async def handle(self, request) -> Response:
        if not self._readiness_gate.is_ready():
            state = self._readiness_gate.current_state()
            return self._build_503_not_ready(state)
        # Normal flow (auth → business)
        ...
```

The actual route handler implementation lives in Communication future (per Manifest §4.13). This blueprint specifies the **gate-consumption contract** — Communication owns route definition.

### 10.6 Allowed routes during STARTING

Per architecture §21.3.1 closed list:

| Endpoint | Allowed during STARTING | Notes |
|----------|---------------------------|-------|
| `GET /health` | ✅ Yes | Returns 503 STARTING with reason; supervisors detect process alive |
| `GET /ready` | ✅ Yes | Returns 503 NOT_READY |
| `GET /metrics` | ⚠ Conditional | Allowed only if Configuration `endpoint.metrics.during_starting=true` AND auth-gated |
| `GET /diagnostic` | ⚠ Conditional | Same conditional rule |

### 10.7 Protected routes blocked during STARTING

Per architecture §21.3.1:
- All cases CRUD endpoints.
- Import analyze / commit.
- Export.
- Jobs submit / cancel / status.
- Notification cycle manual trigger.
- Settings mutation (admin).
- Files upload / download.
- History queries.
- Statuses CRUD.
- Dead-letter retry.
- Pairing.
- Legacy `/rpc`.
- SSE `/events`.

These return **HTTP 503 NOT_READY** with the wire-error envelope per §10.8.

### 10.8 503 readiness-rejection response envelope (canonical per Communication Architecture §23.11.5 + Blueprint §24a.4)

Per architecture §21.3.1 + Communication Architecture §23.11. Communication Blueprint §24a.4 implements the construction; Lifecycle declares the canonical envelope shape that Communication must produce.

**Three canonical wire codes** (closed list — RCG-003 / F-011 reconciliation):
- `SERVER_STARTING` — readiness=false due to startup phase progression (transient — will become true). Default `Retry-After=5` s.
- `SERVER_STOPPING` — readiness=false due to shutdown beginning (terminal for this process). Default `Retry-After=30` s.
- `SERVER_NOT_READY` — readiness=false due to init_error / unrecoverable initialization failure (R6-13 / F-044). Default `Retry-After=30` s.

Canonical envelope shape (state-dependent code):

```
HTTP/1.1 503 Service Unavailable
Content-Type: application/json
Retry-After: <state-specific default>

{
  "error": {
    "code": "<SERVER_STARTING | SERVER_STOPPING | SERVER_NOT_READY>",
    "message": "<state-specific safe message>",
    "diagnostic_id": "<12-hex from Logging>",
    "retry_after_seconds": <integer matching Retry-After header>,
    "correlation_id": "<request correlation id>"
  }
}
```

Rules:
- `Retry-After` value: state-dependent default (Configuration-tunable per state via `ReadinessGateConfig` per Communication Blueprint §24a.3).
- `diagnostic_id`: per-rejection (Logging future §15.10 `DiagnosticIdGenerator`).
- `message`: locale-translatable on UI side (UI §22.7 + Communication §20.1).
- `correlation_id`: per-request (from Cross-Cutting CorrelationContext per Cross-Cutting Architecture §22.11).
- Body NEVER leaks `init_error` reason for non-health endpoints (only `/health` / `/ready` expose reason — see Communication Architecture §23.11.6).
- Communication Blueprint §24a.4 contains the concrete builder code path (`_build_503_for_state`).

### 10.9 Logging the rejection

Per architecture §21.3.1:
- Each rejection logged at INFO via Logging structured adapter.
- `event_name='lifecycle.readiness_gate.rejected'`.
- Fields: `requested_path`, `correlation_id`, `request_id`, `current_state`, `diagnostic_id`.
- No request body, no headers (per Logging future §11 redaction).

### 10.10 Readiness transitions during shutdown

Per architecture §21.9:
- Shutdown start → `ReadinessGate.transition('STOPPING', reason='shutdown started')`.
- /health returns 503 STOPPING.
- Protected endpoints return 503 NOT_READY immediately.
- Drain in progress → /health 503; new requests rejected.
- Process exit → connection refused.

### 10.11 STOPPING behavior (mirror of STARTING)

- Same wire-error envelope.
- `code='SERVER_STOPPING'` instead of `'SERVER_STARTING'`.
- Retry-After value may differ (e.g., 30 s — wait for restart).

### 10.12 Test coverage per architecture §21.11

Tests per architecture §21.11:
- Server bound at Phase 7 — listener accepts connections — readiness=False.
- /health returns 503 STARTING during Phase 7→9 with reason.
- Business endpoint returns 503 NOT_READY before Phase 9 with code='SERVER_STARTING' + Retry-After + diagnostic_id.
- SSE /events rejects subscribe with 503 NOT_READY before Phase 9.
- Legacy /rpc returns 503 NOT_READY before Phase 9 (in addition to R6-13 init_error 503).
- After Phase 9, same business endpoint allowed if auth/permissions pass.
- Shutdown start → endpoints return 503 STOPPING.
- Static/contract check: every Communication route handler for protected endpoint consults ReadinessGate.
- Static check: zero mutating endpoints proceeding when readiness=False.
- 503 NOT_READY for non-health endpoint does not leak init_error reason.

### 10.13 Forbidden in readiness gate

- ❌ Communication route handler maintaining its own readiness flag (single source).
- ❌ Mutating endpoint proceeding before Phase 9.
- ❌ SSE stream accepting subscriptions before Phase 9.
- ❌ 503 NOT_READY response leaking init_error reason for non-health endpoints.
- ❌ Multiple ReadinessGate instances per process.

### 10.14 Acceptance for readiness gate

- [ ] `ReadinessGate` committed at `lifecycle/health/readiness_gate.py`.
- [ ] `ReadinessGateView` Protocol committed at `lifecycle/health/readiness_gate_view.py`.
- [ ] Communication route handlers consume `ReadinessGateView` via DI.
- [ ] Test: state transitions OK at boot phase progression.
- [ ] Test: protected endpoints return 503 NOT_READY before Phase 9.
- [ ] Test: 503 NOT_READY contains Retry-After + diagnostic_id; no init_error leak.
- [ ] Test: shutdown → STOPPING state immediately.
- [ ] Static check: single source of readiness; Communication has no separate flag.

---

## 11. Startup Failure / Rollback Blueprint

> **Cross-references**: architecture §23 + CR-04 + R6-13 + F-002 + F-003 + MAIN-02 + R9-4. Each phase has typed failure handling with transactional rollback.

### 11.1 Typed StartupError hierarchy

**Location**: `lifecycle/startup/startup_failure.py`.

```
class StartupError(Exception):
    """Base for all typed startup errors."""
    classification: Literal['fatal', 'recoverable', 'recoverable_with_restart']
    phase: int
    diagnostic_id: str | None = None

class FatalStartupError(StartupError):
    classification = 'fatal'

class RecoverableStartupError(StartupError):
    classification = 'recoverable'

class RecoverableWithRestartStartupError(StartupError):
    classification = 'recoverable_with_restart'

# Concrete subclasses
class LoggingSetupError(FatalStartupError): ...           # F-002 / F-003
class ConfigurationCorruptError(FatalStartupError): ...   # MAIN-02
class RoleResolutionError(FatalStartupError): ...         # R9-4
class DatabaseUnavailableError(StartupError):
    """Server: recoverable (InitState set; /health 503).
    Standalone: fatal."""
    @classmethod
    def for_role(cls, role): ...
class SchemaMismatchError(FatalStartupError): ...
class PortBindFailureError(FatalStartupError): ...
class CertificateMismatchError(FatalStartupError): ...
class ServerUnreachableError(FatalStartupError): ...      # client only
class FirstRunCancelledError(StartupError):
    classification = 'recoverable'                        # MAIN-12 — standalone fallback
class SecretLoadError(FatalStartupError): ...
class EventingInitError(FatalStartupError): ...
class ReliabilityInitError(FatalStartupError): ...
class ServiceConstructionError(FatalStartupError): ...
class UiCompositionError(FatalStartupError): ...
class SchedulerStartFailureError(FatalStartupError): ...  # R5-5 clock sanity
class HttpsTraceLoggerInstallError(StartupError):         # non-fatal; log + continue
    classification = 'recoverable'
```

### 11.2 Per-phase failure handling map

Per architecture §23.2:

| Phase | Component | Fatal failures | Recoverable | Action |
|-------|-----------|----------------|-------------|--------|
| 0 | Locks | DataDirectoryError, LockPermissionError | Lock held by alive PID (graceful exit) | Fatal handler + sys.exit(1) |
| 1 | MinimalLogging | LoggingSetupError | None | Fatal handler + sys.exit(1) |
| 2 | Configuration | ConfigurationCorruptError, RoleResolutionError, SecretLoadError | FirstRunCancelled (→ standalone fallback) | Fatal handler OR fallback |
| 3 | FullLogging | None typically | Sentry init failed (continue degraded) | Continue with Sentry disabled |
| 4 | Eventing/Reliability | EventingInitError, ReliabilityInitError | None | Fatal + rollback Phases 1-3 |
| 5 | Database/Comm-client | Server: DB unavailable (RECOVERABLE); Standalone: DB unavailable (FATAL); Client: server unreachable / cert mismatch (FATAL); Server: TLS cert missing (FATAL) | Server: DB → InitState.set | Server continue; Standalone/Client fatal |
| 6 | Services | ServiceConstructionError | None | Fatal + rollback |
| 7 | Communication/UI | PortBindFailureError, UiCompositionError | EventStreamClient init failure (continue degraded) | Fatal + rollback |
| 8 | Scheduler | R5-5 clock failure, SchedulerStartFailureError | None | Fatal + rollback |
| 9 | Readiness | None | Any HealthCheck UNHEALTHY → readiness stays false | Don't transition to ready |

### 11.3 Started-component stack

Per §3.21 + architecture §23.4:
- `LifecycleHandle._started_components: list[LifecycleComponent]`.
- After each successful `start()`: append to list.
- On phase failure: invoke `stop()` on each in reverse.
- After successful stop: pop from list.
- Best-effort: stop failures log WARN but don't block subsequent stops.

### 11.4 StartupRollback orchestrator

**Location**: `lifecycle/startup/startup_rollback.py`.

```
class StartupRollback:
    def __init__(self, handle: LifecycleHandle, structured_logger: Logger):
        ...

    def rollback(self, error: BaseException, phase: int) -> RollbackResult:
        # 1. Record error on handle (init_state, _startup_error, _startup_diagnostic_id)
        # 2. Reverse-iterate _started_components
        # 3. Invoke stop() on each (best-effort)
        # 4. Log every rollback step at INFO
        # 5. Return RollbackResult with per-component status
        ...
```

### 11.5 Rollback per phase

When phase N fails, rollback Phases 0 through N-1 in reverse:
- Phase 8 fail → rollback 7 → 6 → 5 → 4 → 3 → 2 → 1 → 0.
- Phase 5 fail → rollback 4 → 3 → 2 → 1 → 0.
- Phase 1 fail → rollback 0 (release lock).

### 11.6 Diagnostic_id generation

Per Logging future §15.10:
- Each captured startup exception assigned `diagnostic_id` (12 hex chars).
- Logged with full context (phase, role, error_class, redacted_traceback).
- Surfaced in fatal dialog so user can quote to support.

### 11.7 InitState integration

Per Logging future §13.7 + R6-13 + F-044:
- On recoverable failure (server DB unavailable): `InitState.set('db init error: <redacted>')`.
- On fatal failure: log CRITICAL + `InitState.set` may or may not happen (process exits anyway).

### 11.8 Exit codes

Per architecture §22.12:
- 0: normal shutdown.
- 1: fatal startup error (logging / config / role / db-standalone / cert / port).
- 2: shutdown timeout.
- 3+: reserved.

### 11.9 Fatal handler dispatch

Per architecture §13.5 + Logging future §15:
- Pre-Logging fatal (Phase 0–1): OS-native dialog (Windows MessageBoxW; future cross-platform via `FatalHandler` Protocol).
- Post-Logging fatal: CRITICAL log + `InitState.set` (if applicable) + dialog (if UI applicable) + flush + exit.
- Logging future §15.6 owns excepthook handler; Lifecycle owns dispatch decision.

### 11.10 Forbidden in startup failure handling

- ❌ Silent swallowing of startup failures.
- ❌ Continuing after fatal failure.
- ❌ Exit code 0 on startup failure.
- ❌ Skipping rollback steps.
- ❌ Multiple `LifecycleHandle.start()` invocations after fatal.

### 11.11 Acceptance for startup failure / rollback

- [ ] `StartupError` hierarchy committed at `lifecycle/startup/startup_failure.py`.
- [ ] `StartupRollback` committed at `lifecycle/startup/startup_rollback.py`.
- [ ] Test: each fatal failure category produces correct exit code + log + dialog.
- [ ] Test: rollback on phase failure stops prior phases in reverse.
- [ ] Test: server DB unavailable → InitState set; server proceeds; /health 503.
- [ ] Test: standalone DB unavailable → fatal.
- [ ] Test: client server unreachable → fatal.
- [ ] Test: first-run cancel → standalone fallback (MAIN-12).
- [ ] Test: diagnostic_id present on startup error logs.
- [ ] Test: CR-04 wrap-stages rollback.

---

## 12. Shutdown Coordinator Blueprint

> **هذا قِسم إِلزامي.** Cross-references: architecture §22 + Manifest §5 row "graceful shutdown" + R5-6 + SRV-08 + G-10 + LCH-02 + LCH-03 + F-008 + CF-1 + F-046 + F-021 + M-20 + TRY-01 + MAIN-13 + H-01 + MAIN-10 + MAIN-15 + Batch 09 + P2 F-11.

### 12.1 ShutdownCoordinator shape

**Location**: `lifecycle/shutdown/shutdown_coordinator.py`.

```
class ShutdownCoordinator:
    """Orchestrates reverse-order graceful shutdown.

    Invoked from main entrypoint after wait_for_shutdown_signal() returns.
    """

    def __init__(
        self,
        handle: LifecycleHandle,
        drain_policy: DrainPolicy,
        signal_handler: SignalHandler,
        structured_logger: Logger,
    ):
        ...

    def execute(self, timeout_seconds: float) -> ShutdownResult:
        # H-01: idempotent latch
        if self._handle.is_shutting_down():
            return ShutdownResult(status='already_in_progress', ...)

        self._handle.mark_shutting_down(reason=self._signal_handler.last_signal_name())

        # 1. ReadinessGate transition to STOPPING IMMEDIATELY
        self._handle.readiness_gate.transition('STOPPING')

        # 2. Reverse-order stop
        started = self._handle._started_components
        for component in reversed(started):
            deadline = self._drain_policy.deadline_for(component, timeout_seconds)
            try:
                result = component.stop(self._handle._build_context(), deadline)
                self._log_stop_result(component, result)
            except Exception as e:
                self._logger.error('lifecycle.shutdown.phase.failed', extra={'component': component.name, 'error_class': type(e).__name__})
                # continue — best-effort

        # 3. Compute exit code
        return ShutdownResult(status='ok', exit_code=self._compute_exit_code())
```

### 12.2 Signal entry path

Per architecture §22.1:
- Signal handler registered at Phase 0 (per §13).
- Handler sets `LifecycleHandle._shutdown_signal = signal_name` and returns immediately.
- Main thread / lifecycle loop consumes flag.
- `ShutdownCoordinator.execute()` invoked.

### 12.3 H-01 one-way latch

Per architecture §22.3 + F-02:
- `LifecycleHandle._shutting_down` flag set TRUE on shutdown start; never reset.
- Re-entrant `execute()` returns `status='already_in_progress'` immediately.

### 12.4 Readiness=false IMMEDIATELY

Per architecture §22.5:
- ReadinessGate transitions to `'STOPPING'` BEFORE any component stops.
- /health returns 503 STOPPING instantly.
- Protected endpoints return 503 NOT_READY (or STOPPING) for new requests.

### 12.5 Stop accepting work

- Communication server stops accepting new requests (R5-6 graceful drain — Communication-side semantics).
- UI hides modals, disables Quit menu (UI-side).

### 12.6 Worker drain

Per G-10 + architecture §22.6:
- Scheduler stop → tick events stopped + in-flight jobs cancelled cooperatively (CancelToken).
- WorkerPool drain (10 s default).
- DB writes complete before close.

### 12.7 Communication stop / drain

Per R5-6 + SRV-08 + LCH-02 + F-046 + LCH-03:
- Server: should_exit + monitor connections_count + write_lock probe (Batch 06) + force_exit + LAN discovery stop + thread join (LCH-02 2 s) + change_log unsubscribe (F-046) + PID lock release (SRV-08 + LCH-03 WARNING).
- Client: F-008 api_client.signal_shutdown + CF-1 EventStreamClient.stop(2 s) + server_watchdog.stop.

### 12.8 UI close / unsubscribe

Per UI future + current preserved:
- Subscriptions auto-unsubscribe via BaseWindow cleanup (UI §20.10).
- F-018 bridge timer stop + check_queue timer stop (legacy compat).
- Backup worker wait (F-021 + M-20, 5 s).
- MAIN-10 null window pre-cleanup + window.cleanup().
- TRY-01 7-step tray pre-hide.
- MAIN-15 QTimer parent ordering preserved.

### 12.9 Eventing shutdown

- After all subscribers unsubscribed and publishers stopped → `EventingPrimitive.stop()`.

### 12.10 Database close

Per G-10 + architecture §22.6:
- After workers drained AND requests drained → `DatabaseEngine.close()`.
- Pool exhausted, WAL checkpoint, connections released.

### 12.11 Reliability stop

- After Database closed → `ReliabilityPrimitive.stop()`.
- In-flight retries cancelled.

### 12.12 Logging flush LAST

Per architecture §22 + Logging future §17.10:
- `LoggingBootstrap.stop(timeout=5 s)`:
  - External Reporter (Sentry) flushed FIRST (5 s timeout) — capture crash details.
  - Sinks flushed.
  - Sinks closed.
- This is the LAST component stopped (so any earlier shutdown errors logged).

### 12.13 Single-instance lock release

Per MAIN-13 + MAIN-07:
- atexit handler invokes lock release + force-remove file.
- Best-effort: never raises.
- Server PID lock similarly released by Communication server stop (SRV-08 ordering).

### 12.14 Drain policy

**Location**: `lifecycle/shutdown/drain_policy.py`.

```
@dataclass(frozen=True)
class DrainPolicyConfig:
    """Per-component drain timeouts."""

    worker_pool_drain_seconds: float = 10.0           # G-10
    write_lock_drain_seconds: float = 30.0             # P2 F-11
    communication_graceful_drain_seconds: float = 30.0 # R5-6
    change_listener_stop_seconds: float = 2.0          # CF-1
    backup_worker_wait_seconds: float = 5.0            # M-20
    logging_flush_seconds: float = 5.0
    sentry_flush_seconds: float = 5.0
    server_thread_join_seconds: float = 2.0            # LCH-02
    total_shutdown_seconds: float = 30.0               # default total
```

Configuration provides via typed view; per-component override allowed.

### 12.15 No force-kill

Per architecture §22.9 + Snake.md 5.7:
- Cooperative cancellation only (CancelToken).
- Bounded drain with timeout.
- After timeout: log WARN + proceed (workers become daemons).
- NEVER `QThread.terminate()`.
- NEVER `os._exit()` from normal shutdown.

### 12.16 Fatal shutdown error logging

Per architecture §22.11:
- If shutdown step itself raises: log ERROR via Logging structured adapter (sinks still up).
- Continue with remaining steps (do NOT abort shutdown).
- Final flush captures error.

### 12.17 Exit code computation

Per architecture §22.12:
- 0: all stops succeeded.
- 2: one or more stops timed out.
- 3+: reserved.

### 12.18 Forbidden in shutdown coordinator

- ❌ `QThread.terminate()`.
- ❌ `os._exit()` from normal shutdown path.
- ❌ Skipping component stops.
- ❌ Closing Database before workers drained.
- ❌ Flushing logs before final shutdown errors logged.
- ❌ Releasing PID lock before unsubscribe (SRV-08).
- ❌ Out-of-order shutdown (must reverse start order).

### 12.19 Acceptance for shutdown coordinator

- [ ] `ShutdownCoordinator` committed at `lifecycle/shutdown/shutdown_coordinator.py`.
- [ ] `DrainPolicy` committed at `lifecycle/shutdown/drain_policy.py`.
- [ ] H-01 one-way latch preserved.
- [ ] G-10 import worker stop ordering preserved.
- [ ] R5-6 graceful drain preserved (server).
- [ ] SRV-08 cleanup ordering preserved (server).
- [ ] LCH-02 thread join check preserved.
- [ ] F-046 unsubscribe before release.
- [ ] F-008 + CF-1 client cleanup preserved.
- [ ] TRY-01 tray cleanup preserved.
- [ ] MAIN-10 null window pre-cleanup preserved.
- [ ] MAIN-13 atexit safety net.
- [ ] No `QThread.terminate()` (CI grep).
- [ ] Test: signal received → graceful shutdown → exit 0.
- [ ] Test: shutdown timeout → WARN + exit 2.
- [ ] Test: logs flushed LAST (Logging.stop is last component).

---

## 13. Signal Handling Blueprint

> **Cross-references**: architecture §22.1 + §22.2 + Batch 04 + F-018. Preserves SIGINT / SIGTERM / SIGBREAK + atexit + F-018 bridge.

### 13.1 SignalHandler

**Location**: `lifecycle/shutdown/signal_handler.py`.

```
class SignalHandler:
    """Registers OS signal handlers + F-018 bridge timer (UI roles).

    Handler sets shutdown flag; main thread / lifecycle loop consumes.
    Tripwire: handler MUST NOT call shutdown directly (modal dialog deadlock).
    """

    def __init__(self, handle: LifecycleHandle, structured_logger: Logger, role: Role):
        ...

    def register(self) -> None:
        signal.signal(signal.SIGINT, self._on_signal)
        signal.signal(signal.SIGTERM, self._on_signal)
        if hasattr(signal, 'SIGBREAK'):
            signal.signal(signal.SIGBREAK, self._on_signal)
        if self._role in (Role.CLIENT, Role.STANDALONE):
            self._install_f018_bridge()

    def unregister(self) -> None: ...

    def _on_signal(self, signum, frame):
        signal_name = self._signal_name(signum)
        self._logger.info('lifecycle.signal.received', extra={'signal': signal_name})
        self._handle.request_shutdown(signal_name=signal_name)
        # Return immediately — does NOT call stop() directly (tripwire)

    def _install_f018_bridge(self):
        # F-018: 500 ms QTimer no-op timer parented to root window.
        # Defeats Qt event loop blocking Python signal delivery on Windows.
        ...
```

### 13.2 Signal types

Per architecture §22.1:
- **SIGINT** (Ctrl+C): registered all roles.
- **SIGTERM**: registered all roles (Batch 04).
- **SIGBREAK** (Windows-only): registered if `hasattr(signal, 'SIGBREAK')`.

### 13.3 F-018 bridge timer (client / standalone only)

Per architecture §22.1 + F-018:
- 500 ms `QTimer` parented to root window.
- `timeout` connected to `lambda: None` (no-op).
- Defeats Qt event loop blocking Python signal delivery on Windows.
- NOT installed in server mode (no Qt).

### 13.4 Server signal path without Qt

- Server has no Qt; signal handler runs on main thread (or asyncio loop).
- `request_shutdown(signal_name)` sets flag on `LifecycleHandle`.
- Main thread / asyncio loop consumes → invokes `ShutdownCoordinator.execute()`.

### 13.5 No direct quit in handler

Per architecture §22.1 tripwire:
- Signal handler MUST NOT call `LifecycleHandle.stop()` directly.
- Signal handler MUST NOT show modal dialogs.
- Signal handler MUST NOT acquire locks.
- Sets flag and returns immediately.

### 13.6 Main-thread / lifecycle loop consumes

- Server: asyncio loop wake → check flag → invoke shutdown.
- Client / Standalone: F-018 bridge ensures signal delivery → check_queue (legacy compat) OR future event-loop wake → invoke shutdown.
- Future: replace `check_queue` 1000 ms polling with explicit signal-driven wake.

### 13.7 atexit safety net

Per MAIN-13:
- `atexit.register(self._handle.release_locks_best_effort)`.
- Fires on every `sys.exit()` path.
- Lock release + force-remove file (MAIN-07).
- Best-effort: never raises (MAIN-14).
- NOT fired on `os._exit()` / SIGKILL → mitigated by MAIN-04 stale-lock takeover.

### 13.8 Forbidden in signal handling

- ❌ Signal handler calling `stop()` directly.
- ❌ Signal handler showing modal dialogs.
- ❌ Signal handler acquiring locks.
- ❌ Signal handler raising exceptions (Python signal handler context).
- ❌ Skipping atexit registration.

### 13.9 Acceptance for signal handling

- [ ] `SignalHandler` committed at `lifecycle/shutdown/signal_handler.py`.
- [ ] F-018 500 ms QTimer bridge installed in client / standalone only.
- [ ] Test: SIGINT → flag set → main thread drains → graceful shutdown.
- [ ] Test: SIGTERM same path.
- [ ] Test: SIGBREAK Windows-only.
- [ ] Test: signal handler does not call stop() directly.
- [ ] Test: atexit fires on every sys.exit() (MAIN-13).

---

## 14. Single-Instance / Locks Blueprint

> **Cross-references**: architecture §26 + Manifest §5 row "single-instance lifecycle" + MAIN-01..14 + F-06.

### 14.1 SingleInstanceLock Protocol

**Location**: `lifecycle/locks/single_instance_lock.py`.

```
class SingleInstanceLock(Protocol):
    """Cross-platform abstraction. First impl: Windows msvcrt.locking.

    Cross-platform via fcntl on POSIX is open question §32.
    """

    def acquire(self, lock_path: Path) -> AcquireResult: ...
    def release(self) -> None: ...
    def is_alive(self, pid: int) -> bool: ...
```

### 14.2 Concrete: WindowsMsvcrtLock

**Location**: `lifecycle/locks/platform/windows_msvcrt_lock.py`.

```
class WindowsMsvcrtLock:
    """Windows msvcrt.locking implementation."""

    def acquire(self, lock_path: Path) -> AcquireResult:
        # 1. _get_lock_path() — primary or %TEMP% fallback (MAIN-01)
        # 2. os.open(O_RDWR | O_CREAT)
        # 3. msvcrt.locking(fd, LK_NBLCK, 1) — non-blocking
        # 4. On success: read existing PID before truncate (MAIN-03)
        # 5. MAIN-04 stale takeover: _is_process_alive(existing_pid)
        # 6. Write own PID + fsync
        # 7. MAIN-14 catch ANY exception → return AcquireResult(success=False, ...)
        ...
```

### 14.3 Concrete: PosixFcntlLock (open §32)

**Location**: `lifecycle/locks/platform/posix_fcntl_lock.py`.

Cross-platform support pending §32 open question.

### 14.4 Server PID lock

**Location**: `lifecycle/locks/server_pid_lock.py`.

Per F-06 + architecture §26.6:
- Distinct from client/standalone single-instance lock.
- Used by server `compose_server()` only.
- Same algorithm; different file path.
- SRV-08 release ordering (drain → unsubscribe → release).

### 14.5 Show-signal IPC

**Location**: `lifecycle/locks/show_signal_ipc.py`.

Per MAIN-05:
- `BASE_DIR/show.signal` — second-instance writes timestamp.
- Existing instance polls (legacy: check_queue 1000 ms; future: file-watcher OR named pipe per §32).
- Bring-window-to-front via UI's window manager (UI-side responsibility).

### 14.6 Lock path resolution

**Location**: `lifecycle/locks/lock_paths.py`.

Per MAIN-01:
- Primary: `BASE_DIR/TrademarkMonitor.lock`.
- Fallback: `%TEMP%/TrademarkMonitor.lock`.
- Configuration provides BASE_DIR; Lifecycle resolves with fallback.

### 14.7 Stale-lock takeover

**Location**: `lifecycle/locks/stale_lock_takeover.py`.

Per MAIN-04:
- Read existing PID from lock file.
- `_is_process_alive(existing_pid)` — Windows: `OpenProcess(SYNCHRONIZE)` + `WaitForSingleObject(0)`.
- If dead: log WARN + take over.
- If alive: refuse + write show-signal + exit gracefully.

### 14.8 atexit release

Per MAIN-13:
- `atexit.register(_release_lock_best_effort)` registered at Phase 0.
- Best-effort: never raises (MAIN-14 catch ANY exception).
- Force-remove file (MAIN-07).

### 14.9 Cross-platform open question

Per architecture §31.10 + this blueprint §32:
- Current: Windows-only.
- Future: `SingleInstanceLock` Protocol allows POSIX implementation.
- Decision deferred per §32.

### 14.10 Forbidden in single-instance / locks

- ❌ Multiple servers owning same DB.
- ❌ Lock release without atexit safety net.
- ❌ Hardcoded lock paths.
- ❌ Skipping MAIN-04 stale-lock check.
- ❌ Boolean stale check (must be PID alive check).

### 14.11 Acceptance for single-instance / locks

- [ ] `SingleInstanceLock` Protocol committed.
- [ ] `WindowsMsvcrtLock` concrete committed.
- [ ] `ServerPidLock` (F-06) committed.
- [ ] `ShowSignalIpc` committed (MAIN-05).
- [ ] MAIN-04 stale-lock takeover preserved.
- [ ] MAIN-13 atexit fires on every sys.exit().
- [ ] MAIN-01 BASE_DIR + %TEMP% fallback preserved.
- [ ] Test: second-instance attempt → show-signal + bring window to front.
- [ ] Test: stale lock from dead PID → takeover.
- [ ] Test: server PID lock preserved with SRV-08 ordering.

---

## 15. FirstRun / Role Change Blueprint

> **Cross-references**: architecture §12 + UI future §18 + Communication future §22 + Manifest §5 row "3-role schema R4-13".

### 15.1 FirstRunCoordinator

**Location**: `lifecycle/startup/first_run_coordinator.py`.

```
class FirstRunCoordinator:
    """Orchestrates first-run wizard timing.

    Lifecycle owns timing; UI presents; Configuration persists; Communication handles pairing.
    """

    def __init__(
        self,
        config_store: ConfigStoreProtocol,
        ui_first_run_compose_factory: Callable | None,    # None for server
        secret_provider: SecretProviderProtocol,
        role: Role,
    ):
        ...

    def trigger_if_needed(self) -> FirstRunOutcome:
        if self._config_store.has_role():
            return FirstRunOutcome.skipped()
        if self._role == Role.SERVER:
            # Server has no UI; missing config → fatal
            raise ConfigurationCorruptError('server config missing; provision via CLI installer')
        # Client / Standalone: invoke UI wizard
        return self._invoke_ui_wizard()

    def _invoke_ui_wizard(self) -> FirstRunOutcome:
        compose_first_run = self._ui_first_run_compose_factory()
        result = compose_first_run.run_modal()  # UI returns FirstRunResult
        # Persist outcome
        self._persist(result)
        return FirstRunOutcome.from_ui_result(result)
```

### 15.2 FirstRunResult / FirstRunOutcome

```
@dataclass(frozen=True)
class FirstRunResult:
    """Returned by UI wizard."""

    outcome: Literal['standalone', 'client', 'cancelled']
    role: Role | None
    server_url: str | None      # client only
    pairing_token: str | None    # client only — secret
    cert_fingerprint: str | None  # client only

@dataclass(frozen=True)
class FirstRunOutcome:
    """Returned by Lifecycle's coordinator."""

    proceed: bool
    role: Role
    fallback_used: bool         # True if cancelled → standalone fallback
```

### 15.3 Missing config detection

Per §8.3 Phase 2:
- `ConfigStore.load()` invoked.
- If raw config file missing OR `RoleProfile.role` missing → `FirstRunCoordinator.trigger_if_needed()`.

### 15.4 UI presentation boundary

Per UI future §18:
- Lifecycle invokes UI's `compose_first_run_only(handle, gateway_for_pairing)`.
- UI presents wizard; returns typed `FirstRunResult`.
- Lifecycle does NOT render windows.

### 15.5 Configuration persistence

Per Configuration future §6:
- Lifecycle persists `FirstRunResult` via Configuration's typed write API.
- Token + cert fingerprint stored via SecretProvider.
- F-009 invalidate cache after persist.

### 15.6 Communication pairing / discovery boundary

Per Communication future §22:
- Communication owns pairing protocol (HMAC + CRC + expiry + rate-limit).
- Lifecycle invokes via UI gateway: `gateway.pair_with_server(invite_uri) → PairResult`.

### 15.7 MAIN-12 wizard cancel → standalone fallback

Per architecture §12.6 preserved:
- User cancel → `FirstRunResult(outcome='cancelled')`.
- Lifecycle persists minimal standalone config.
- Boot continues as standalone.

### 15.8 MAIN-16 role change detection

Per architecture §12.10:
- Configuration's `settings.changed` event published when role changes.
- Lifecycle subscribes; detects role change.
- Prompts user to restart application.
- User confirms → graceful shutdown → process restart.

### 15.9 Clean restart mechanism

Per architecture §12.10 + §12.7 (target: NO env loop guard):
- `QProcess.startDetached(sys.executable, sys.argv)` (or platform equivalent).
- After current process drains: `os._exit(0)` OR `sys.exit(0)`.
- Restart preserves data + configuration; only role profile changes.

### 15.10 MAIN-11 RETIRED

Per architecture §24.1 + §24.7:
- Late-wizard role change with `_RemoteModule` + `TRADEM_LATE_WIZARD_RESTART_ENV` workaround RETIRED in target.
- Gateway pattern eliminates the underlying issue (UiServiceGateway with role-specific concrete).
- Compatibility shim only during migration; removal gate per §22 of this blueprint.

### 15.11 No late sys.modules proxy install

Per architecture §24.1:
- UI screens consume UiServiceGateway only.
- ClientGateway and StandaloneGateway are explicit concrete implementations.
- No `sys.modules['modules.X']` mutation in target (compatibility shim only).

### 15.12 Wizard re-openable from tray

Per UI future §19.4 + Patch 1 #19:
- UI tray menu MAY include "Run Setup Wizard" action.
- UI invokes wizard; Lifecycle reacts to outcome via `settings.changed` event.

### 15.13 Forbidden in first-run / role change

- ❌ Lifecycle reading raw `app_config.json`.
- ❌ Lifecycle persisting role / token / cert directly (use Configuration / SecretProvider).
- ❌ Lifecycle rendering UI windows.
- ❌ Lifecycle inventing role categories beyond closed-list.
- ❌ `TRADEM_LATE_WIZARD_RESTART_ENV` env var presence check in target (compatibility only).
- ❌ `sys.modules` mutation as target architecture.

### 15.14 Acceptance for first-run / role change

- [ ] `FirstRunCoordinator` committed at `lifecycle/startup/first_run_coordinator.py`.
- [ ] `RoleChangePolicy` committed at `lifecycle/startup/role_change_policy.py`.
- [ ] R3-4 first-run wizard flow preserved.
- [ ] R4-13 3-role schema preserved.
- [ ] R9-4 fail loud on invalid role preserved.
- [ ] MAIN-02 fail-closed on corrupt config preserved.
- [ ] MAIN-12 wizard cancel → standalone fallback preserved.
- [ ] MAIN-16 role change → restart prompt preserved (clean restart).
- [ ] MAIN-11 + `TRADEM_LATE_WIZARD_RESTART_ENV` retired in target (compatibility shim only).
- [ ] F-009 re-read config after wizard preserved.
- [ ] Test: missing config in server mode → fatal.
- [ ] Test: missing config in client/standalone → wizard presented.
- [ ] Test: wizard cancel → standalone fallback.

---

## 16. Database Lifecycle Blueprint

> **Cross-references**: architecture §15 + Database future + R6-13 + Recovery-before-init.

### 16.1 DatabaseComponent

Server / standalone only; client SKIPS.

```
class DatabaseComponent(LifecycleComponent):
    name = 'database.engine'
    role_applicability = (Role.SERVER, Role.STANDALONE)
    start_dependencies = ('reliability', 'recovery_before_init')

    def __init__(self, engine_factory: DatabaseEngineFactory):
        self._factory = engine_factory

    def start(self, ctx) -> StartResult:
        try:
            engine = self._factory.create(ctx.config_views.database_config)
            engine.start()
            engine.verify_schema_compatibility()
            ctx.handle_writer.set_database_engine(engine)
            ctx.init_state.set(None)  # clear init_error
            return StartResult(status='ok', ...)
        except DatabaseUnavailableError as e:
            ctx.init_state.set(f'db init error: {ctx.redactor.redact_text(str(e))}')
            if ctx.role == Role.STANDALONE:
                raise FatalStartupError from e
            # Server: recoverable; init_state reflects, /health 503
            return StartResult(status='failed', error=e, ...)
        except SchemaMismatchError as e:
            raise FatalStartupError from e

    def stop(self, ctx, timeout_seconds) -> StopResult:
        engine = ctx.handle_reader.get_database_engine()
        if engine is None:
            return StopResult(status='ok', ...)
        engine.close()  # AFTER workers drained per G-10
        return StopResult(status='ok', ...)
```

### 16.2 DatabaseConfig injection

Per Database future:
- `DatabaseConfig` typed view from Configuration.
- Connection string, pool size, journal mode, schema version, paths.

### 16.3 Recovery-before-init

Per architecture §15.4 + §25:
- `RecoveryBeforeInitComponent` runs BEFORE `DatabaseComponent.start()`.
- Checks: DB empty + backup present.
- Server: CLI-prompt operator (no UI).
- Standalone: UI prompt.
- On accept → invoke Database's `restore_from_backup(path)`.
- Then proceed with `DatabaseEngine.start(...)`.

### 16.4 Schema guard

Per Database future + architecture §15.5:
- `engine.verify_schema_compatibility()` invoked after pool open.
- Mismatch → `SchemaMismatchError` → fatal (no auto-migration).

### 16.5 No migrations at startup

Per Database future + Manifest §6 anti-pattern:
- Lifecycle does NOT execute migrations.
- Migrations are separate CLI tool.
- Lifecycle's role: VERIFY compatibility; FAIL fast if incompatible.

### 16.6 init_error → /health 503 (R6-13)

Per architecture §15.7 + §21.5 + Logging future §13.7:
- Server DB unavailable → `InitState.set('db init error: <redacted>')`.
- ReadinessGate transitions to UNHEALTHY → /health returns 503 with reason.
- /rpc returns 503 (R6-13).
- Operator can fix DB; restart process.

### 16.7 No client DB startup

Per architecture §10.14 + §29.5:
- Client `compose_client()` does NOT register `DatabaseComponent`.
- Client process import graph: zero `database.X` startup.
- CI-enforced.

### 16.8 Database close ordering (G-10)

Per architecture §22.6 + G-10:
- Workers drained (`WorkerPool.stop` 10 s) BEFORE `DatabaseEngine.close()`.
- Communication server stops accepting requests BEFORE workers drain.

### 16.9 Forbidden in database lifecycle

- ❌ Client mode importing `database.X` startup paths.
- ❌ Lifecycle executing migrations at app startup.
- ❌ Lifecycle holding DB credentials in client mode.
- ❌ Lifecycle issuing raw SQL.
- ❌ Database close before workers drained.

### 16.10 Acceptance for database lifecycle

- [ ] `DatabaseComponent` committed at `lifecycle/composition/components/database_component.py` (or analog).
- [ ] `RecoveryBeforeInitComponent` committed at `lifecycle/startup/recovery_before_init.py`.
- [ ] Test: client mode boots without DB driver imported.
- [ ] Test: server DB unavailable → InitState set + /health 503 (R6-13).
- [ ] Test: standalone DB unavailable → fatal.
- [ ] Test: schema mismatch → fatal.
- [ ] Test: recovery-before-init preserved.
- [ ] Test: G-10 workers drain BEFORE DB close.

---

## 17. Services / Jobs Lifecycle Blueprint

> **Cross-references**: architecture §17 + §20 + Services & Jobs future. Services owns orchestration; Lifecycle constructs and wires.

### 17.1 ServicesComponent

Server / standalone only; client SKIPS.

```
class ServicesComponent(LifecycleComponent):
    name = 'services.application'
    role_applicability = (Role.SERVER, Role.STANDALONE)
    start_dependencies = ('database.engine',)

    def __init__(self, repositories_factory, bl_factory, application_services_factory, worker_pool_config, job_registry_factory):
        ...

    def start(self, ctx) -> StartResult:
        # 1. Construct Repositories with DatabaseEngine
        repos = self._repositories_factory.create(ctx.handle_reader.get_database_engine())
        # 2. BL contracts (pure deterministic; no init)
        bl = self._bl_factory.create()
        # 3. Application Services with full dependency injection
        apps = self._application_services_factory.create(
            repositories=repos,
            bl=bl,
            event_publisher=ctx.eventing.publisher,
            reliability=ctx.reliability,
            policy_provider=ctx.config_views.policy_provider,
            identity_context_factory=ctx.identity_context_factory,
        )
        # 4. NotificationDispatcher port
        dispatcher = self._notification_dispatcher_factory.create(role=ctx.role, apps=apps)
        # 5. WorkerPool
        worker_pool = WorkerPool(self._worker_pool_config)
        # 6. JobRegistry
        job_registry = self._job_registry_factory.create(apps=apps, dispatcher=dispatcher)
        ctx.handle_writer.set_application_services(apps, worker_pool, job_registry)
        return StartResult(status='ok', ...)

    def stop(self, ctx, timeout_seconds):
        worker_pool = ctx.handle_reader.get_worker_pool()
        worker_pool.stop(timeout=timeout_seconds)  # G-10 — 10 s default
        return StopResult(status='ok', ...)
```

### 17.2 SchedulerComponent

Server / standalone only.

```
class SchedulerComponent(LifecycleComponent):
    name = 'services.scheduler'
    role_applicability = (Role.SERVER, Role.STANDALONE)
    start_dependencies = ('communication.server', 'services.application') if SERVER else ('ui.handle', 'services.application')

    def start(self, ctx) -> StartResult:
        # R5-5 server clock sanity check
        ctx.config_views.clock_sanity_check.verify_or_raise()
        scheduler = SchedulerPort(job_registry=ctx.handle_reader.get_job_registry(), ...)
        scheduler.start()
        ctx.handle_writer.set_scheduler(scheduler)
        return StartResult(status='ok', ...)

    def stop(self, ctx, timeout_seconds):
        scheduler = ctx.handle_reader.get_scheduler()
        scheduler.stop(timeout=timeout_seconds)  # 10 s default
        return StopResult(status='ok', ...)
```

### 17.3 Daily reset moves to Services & Jobs

Per architecture §20.6 + §3.2.5:
- Current `main.py:1077-1196` `_daily_reset` orchestration RETIRED in target.
- Services & Jobs owns daily reset state machine + backoff + give-up sentinel + drain queue.
- Lifecycle starts scheduler in server / standalone; daily reset job runs as part of scheduler.
- F-12 main-thread invariant preserved at Services & Jobs job execution + Cross-Cutting main-thread marshaller.
- F-022 backoff reset, MAIN-08 give-up, PERF-01 bounded drain — all preserved at Services & Jobs.

### 17.4 Server / standalone jobs only

Per architecture §20.2:
- Server: full job set (notification cycle, backup, cleanup, dead-letter retry, daily reset).
- Standalone: same jobs locally.
- Client: SCHEDULER NOT STARTED. Compatibility shim `client_qtimer_daily_reset_shim.py` retired per §24.6 (this is the FIRST migration step).

### 17.5 Cancellation / drain

Per Services & Jobs §22 + architecture §22.6:
- WorkerPool drains via CancelToken cooperative cancellation.
- 10 s default timeout.
- No `QThread.terminate()`.

### 17.6 Backup / cleanup / dead-letter jobs

Per Services & Jobs MaintenanceService + DeadLetterService:
- All scheduled by SchedulerPort; Lifecycle does NOT define cadence.
- Lifecycle starts scheduler in Phase 8.

### 17.7 NotificationDispatcher port

Per architecture §17.3 + Manifest §4.10:
- BL: `decide_notification` decides eligibility.
- Services & Jobs: `NotificationCycleService` orchestrates.
- UI: `NotificationDisplayAdapter` implements port (UI side).
- Communication: in client/server, server publishes display event; client UI subscribes.

Lifecycle wires the dispatcher concrete per topology:
- Standalone: in-process `NotificationDisplayAdapter` invoked directly.
- Server: `NotificationEventEmitter` adapter that publishes event.
- Client: `NotificationDisplayCoordinator` subscribes + invokes local adapter.

### 17.8 Forbidden in services / jobs lifecycle

- ❌ Lifecycle calling Application Services directly at runtime.
- ❌ Lifecycle implementing Application Service logic.
- ❌ Application Services constructed via global / module-level instances.
- ❌ Services constructed before Eventing / Reliability primitives ready.
- ❌ Scheduler.start() in client mode.
- ❌ DB writes after `DatabaseEngine.close()`.
- ❌ Daily reset orchestration in Lifecycle.

### 17.9 Acceptance for services / jobs lifecycle

- [ ] `ServicesComponent` committed.
- [ ] `SchedulerComponent` committed.
- [ ] Test: scheduler not started in client.
- [ ] Test: jobs stop before DB close (G-10).
- [ ] Test: daily reset orchestration NOT in Lifecycle (CI grep).
- [ ] Test: R5-5 server clock sanity preserved.
- [ ] Test: WorkerPool drain bounded (10 s default).

---

## 18. Communication Lifecycle Blueprint

> **Cross-references**: architecture §18 + §9.4 + §24.4. Communication owns transport; Lifecycle owns when start/stop.

### 18.1 CommunicationServerComponent

Server only.

```
class CommunicationServerComponent(LifecycleComponent):
    name = 'communication.server'
    role_applicability = (Role.SERVER,)
    start_dependencies = ('services.application',)

    def __init__(self, server_factory, readiness_gate_view, legacy_rpc_compat, legacy_changes_compat):
        ...

    def start(self, ctx) -> StartResult:
        comm_server = self._server_factory.create(
            config=ctx.config_views.communication_config,
            application_services=ctx.handle_reader.get_application_services(),
            readiness_gate=self._readiness_gate_view,
            legacy_rpc_enabled=self._legacy_rpc_compat,
            legacy_changes_enabled=self._legacy_changes_compat,
        )
        # F-002 startup validation: 5 s
        comm_server.start_and_wait(timeout=5.0)
        ctx.handle_writer.set_communication_server(comm_server)
        return StartResult(status='ok', ...)

    def stop(self, ctx, timeout_seconds):
        comm_server = ctx.handle_reader.get_communication_server()
        comm_server.stop(grace_period=timeout_seconds)  # R5-6 + SRV-08
        return StopResult(status='ok', ...)
```

### 18.2 CommunicationClientConfigComponent

Client only.

```
class CommunicationClientConfigComponent(LifecycleComponent):
    name = 'communication.client'
    role_applicability = (Role.CLIENT,)
    start_dependencies = ('reliability',)

    def start(self, ctx) -> StartResult:
        # ApiClient construct + configure
        api_client = self._api_client_factory.create(
            base_url=ctx.config_views.communication_config.server_url,
            token=ctx.config_views.secret_config.token,
            cert_fingerprint=ctx.config_views.secret_config.cert_fingerprint,
            reliability=ctx.reliability,
        )
        # Health probe with 5 s timeout + version match
        try:
            health = api_client.probe_health(timeout=5.0)
            if health.version != ctx.config_views.app_version:
                raise ServerVersionMismatchError(expected=ctx.config_views.app_version, actual=health.version)
        except ConnectionError as e:
            raise ServerUnreachableError() from e
        ctx.handle_writer.set_communication_client(api_client)
        return StartResult(status='ok', ...)

    def stop(self, ctx, timeout_seconds):
        api_client = ctx.handle_reader.get_communication_client()
        api_client.signal_shutdown()  # F-008
        return StopResult(status='ok', ...)
```

### 18.3 EventStreamClientComponent

Client only.

```
class EventStreamClientComponent(LifecycleComponent):
    name = 'communication.event_stream_client'
    role_applicability = (Role.CLIENT,)
    start_dependencies = ('communication.client',)

    def start(self, ctx) -> StartResult:
        ess = self._event_stream_factory.create(api_client=ctx.handle_reader.get_communication_client())
        ess.start()
        ctx.handle_writer.set_event_stream_client(ess)
        return StartResult(status='ok', ...)

    def stop(self, ctx, timeout_seconds):
        ess = ctx.handle_reader.get_event_stream_client()
        ess.stop(timeout=2.0)  # CF-1
        return StopResult(status='ok', ...)
```

### 18.4 No daemon-thread uvicorn (target)

Per architecture §9.4 + §24.4 + this blueprint §22:
- Server runs as separate process.
- Compatibility shim `daemon_thread_server_shim.py` confined; removal gate.
- CI grep enforces zero `daemon=True` for `threading.Thread` running uvicorn outside compatibility/.

### 18.5 F-002 + F-26 + SRV-TLS-RACE preserved

- F-002: 5 s startup validation in `CommunicationServer.start_and_wait()`.
- F-26 plaintext refusal: Communication-side check; raises ConfigError if non-loopback host without cert.
- SRV-TLS-RACE: actual_bind_host explicit.

### 18.6 Legacy /rpc + /changes lifecycle

Per architecture §18.6 + §18.7 + §24.2 + §24.3:
- `legacy_rpc_compat` flag from Configuration enables legacy `/rpc` endpoint.
- `legacy_changes_compat` flag enables `/changes` long-poll.
- Communication owns route definition; Lifecycle owns enable/disable via flag.
- Removal gates per §22 of this blueprint.

### 18.7 Readiness gate integration

Per §10:
- Communication's route handlers consume `ReadinessGateView` (DI'd).
- Protected endpoints return 503 NOT_READY before Phase 9.
- Single source: Lifecycle's `ReadinessGate`.

### 18.8 Communication shutdown

Per architecture §22.4 + R5-6 + SRV-08 + LCH-02 + F-046 + LCH-03:
1. should_exit + monitor connections_count.
2. write_lock probe (Batch 06).
3. force_exit after timeout.
4. Stop LAN discovery responder.
5. Thread join (LCH-02 2 s + WARNING).
6. F-046 unsubscribe change_log subscriber.
7. Release server PID lock (SRV-08 + LCH-03 WARNING).

### 18.9 Forbidden in communication lifecycle

- ❌ Lifecycle defining FastAPI routes.
- ❌ Lifecycle implementing SSE transport.
- ❌ Lifecycle launching uvicorn in daemon thread.
- ❌ Lifecycle implementing TLS handshake.
- ❌ Lifecycle implementing pairing protocol.
- ❌ Lifecycle bypassing F-002 startup validation.

### 18.10 Acceptance for communication lifecycle

- [ ] `CommunicationServerComponent` + `CommunicationClientConfigComponent` + `EventStreamClientComponent` committed.
- [ ] Server F-002 + F-26 + SRV-TLS-RACE preserved.
- [ ] Server SRV-08 + LCH-02 + F-046 + LCH-03 preserved.
- [ ] Client F-008 + CF-1 preserved.
- [ ] Test: server runs as separate process (no daemon thread inside desktop UI).
- [ ] Test: server can bind at Phase 7 while readiness=false; protected endpoints gated.
- [ ] Static check: zero `from fastapi import` / `@app.get` / `uvicorn.Server` in `lifecycle/*`.

---

## 19. UI Lifecycle Blueprint

> **Cross-references**: architecture §19 + UI future §6 + §10.5 + §18 + Manifest §4.16. UI owns rendering; Lifecycle owns when start/stop.

### 19.1 UiServiceGatewayComponent

Client / standalone only.

```
class UiServiceGatewayComponent(LifecycleComponent):
    name = 'ui.gateway'
    role_applicability = (Role.CLIENT, Role.STANDALONE)
    start_dependencies = ('communication.event_stream_client',) if CLIENT else ('services.application',)

    def __init__(self, gateway_factory, **provider_factories):
        ...

    def start(self, ctx) -> StartResult:
        if ctx.role == Role.CLIENT:
            gateway = self._gateway_factory.create_client(
                api_client=ctx.handle_reader.get_communication_client(),
                event_stream_client=ctx.handle_reader.get_event_stream_client(),
                local_event_subscriber=ctx.eventing.subscriber,
                progress_marshaller_factory=ctx.progress_marshaller_factory,
                config_store_view=ctx.config_views.config_store_view,
            )
        elif ctx.role == Role.STANDALONE:
            gateway = self._gateway_factory.create_standalone(
                application_services=ctx.handle_reader.get_application_services(),
                local_event_subscriber=ctx.eventing.subscriber,
                progress_marshaller_factory=ctx.progress_marshaller_factory,
            )
        ctx.handle_writer.set_ui_service_gateway(gateway)
        return StartResult(status='ok', ...)

    def stop(self, ctx, timeout_seconds):
        gateway = ctx.handle_reader.get_ui_service_gateway()
        gateway.close()
        return StopResult(status='ok', ...)
```

### 19.2 UiComponent

Client / standalone only.

```
class UiComponent(LifecycleComponent):
    name = 'ui.handle'
    role_applicability = (Role.CLIENT, Role.STANDALONE)
    start_dependencies = ('ui.gateway',)

    def __init__(self, ui_compose_factory, role):
        ...

    def start(self, ctx) -> StartResult:
        # UI's compose entrypoint (per UI future §10.5)
        ui_handle = self._ui_compose_factory.create(
            lifecycle_handle=ctx.handle_reader,
            gateway=ctx.handle_reader.get_ui_service_gateway(),
            identity_context_factory=ctx.identity_context_factory,
            event_subscriber_factory=ctx.eventing.subscriber_factory,
            logging_bootstrap=ctx.logging_bootstrap,
            dialog_service=ctx.dialog_service_factory,
        )
        ui_handle.show_main_window()
        ctx.handle_writer.set_ui_handle(ui_handle)
        return StartResult(status='ok', ...)

    def stop(self, ctx, timeout_seconds):
        ui_handle = ctx.handle_reader.get_ui_handle()
        # MAIN-10 null window pre-cleanup
        # F-018 + check_queue timer stop
        # Backup worker wait (F-021 + M-20)
        # window.cleanup()
        # TRY-01 tray cleanup
        ui_handle.shutdown(timeout=timeout_seconds)
        return StopResult(status='ok', ...)
```

### 19.3 No server PyQt dependency

Per architecture §9.4 + §29.4:
- Server's `compose_server()` does NOT register `UiComponent` or `UiServiceGatewayComponent`.
- Server import graph zero PyQt (CI-enforced).

### 19.4 First-run UI flow

Per architecture §12 + UI future §18:
- `FirstRunCoordinator` invokes UI's first-run compose entrypoint at Phase 2 if config missing.
- UI presents wizard; returns typed `FirstRunResult`.
- Lifecycle persists; resumes Phase 2.

### 19.5 MainWindow startup after Gateway ready

- `UiComponent.start()` runs at Phase 7.
- `UiServiceGatewayComponent` (Phase 7 prior) provides Gateway.
- UI's `compose_ui` constructs MainWindow with Gateway.

### 19.6 EventStream subscription startup

- UI subscribes to typed events via Gateway: `gateway.subscribe_events(descriptors=..., owner=window)`.
- Subscriptions auto-cleanup on window close (UI future §20.10).

### 19.7 Main-thread marshalling

Per Cross-Cutting Primitives §5.5:
- Eventing primitive's main-thread marshaller wired to Qt event loop at Phase 4.
- UI subscribers automatically marshalled.

### 19.8 UI shutdown sequence

Per architecture §22.7 + UI future §22:
1. User triggers quit.
2. Confirm import-active.
3. Set H-01 latch.
4. UI subscriptions auto-unsubscribe.
5. F-018 bridge timer stop.
6. Backup worker wait (F-021 + M-20).
7. MAIN-10 null window pre-cleanup.
8. window.cleanup() → C++ destruction (WA_DeleteOnClose).
9. TRY-01 tray cleanup.

### 19.9 Tray UI shutdown contract

Per Manifest §4.16:
- UI owns tray rendering.
- Lifecycle owns when `tray.stop()` runs.
- TRY-01 7-step cleanup preserved.

### 19.10 No tray-coupled scheduler (target)

Per architecture §20.5 + §24.5:
- Scheduler emits typed events.
- UI tray subscribes via injected EventSubscriber.
- Compatibility shim `tray_scheduler_shim.py` retired at gate.

### 19.11 Forbidden in UI lifecycle

- ❌ Server invoking `compose_ui(...)`.
- ❌ Server importing PyQt6.
- ❌ UI start before Gateway ready.
- ❌ Tray cleanup bypassing TRY-01 ordering.
- ❌ MainWindow construction outside `compose_ui()`.

### 19.12 Acceptance for UI lifecycle

- [ ] `UiServiceGatewayComponent` + `UiComponent` committed.
- [ ] Test: server boots without PyQt installed.
- [ ] Test: UI starts after Gateway ready.
- [ ] Test: TRY-01 tray cleanup preserved.
- [ ] Test: MAIN-10 null window pre-cleanup preserved.
- [ ] Test: F-021 + M-20 backup worker wait preserved.

---

## 20. Logging Lifecycle Blueprint

> **Cross-references**: architecture §13 + §20 + Logging future §17.4 + Manifest §6 anti-pattern row "logging/diagnostics داخل Lifecycle main.py" + R9-4 + F-002/F-003 + F-044 + HOOK-INV-01..03.

### 20.1 MinimalLoggingComponent

```
class MinimalLoggingComponent(LifecycleComponent):
    name = 'logging.minimal'
    role_applicability = (Role.SERVER, Role.CLIENT, Role.STANDALONE)
    start_dependencies = ('locks.single_instance',)

    def __init__(self, logging_bootstrap):
        ...

    def start(self, ctx) -> StartResult:
        try:
            self._logging_bootstrap.start_minimal(logs_dir=ctx.config_views.paths.logs_dir)
        except LoggingSetupError:
            raise FatalStartupError(...) from
        return StartResult(status='ok', ...)
```

### 20.2 FullLoggingComponent

```
class FullLoggingComponent(LifecycleComponent):
    name = 'logging.full'
    role_applicability = (Role.SERVER, Role.CLIENT, Role.STANDALONE)
    start_dependencies = ('configuration',)

    def start(self, ctx) -> StartResult:
        try:
            self._logging_bootstrap.upgrade(ctx.config_views.logging_config)
            init_state = self._logging_bootstrap.get_init_state()
            ctx.handle_writer.set_init_state(init_state)
            self._excepthook_installer.install_main_stage(
                redactor=self._logging_bootstrap.redactor,
                external_reporter=self._sentry_adapter,
            )
            outcome = self._sentry_adapter.initialize()
            if outcome.kind.startswith('failed:'):
                ctx.structured_logger.warning('sentry.init.failed', extra={'outcome': outcome.kind})
            self._https_trace_logger.install_process_wide_hook()
        except FatalStartupError:
            raise
        return StartResult(status='ok', ...)

    def stop(self, ctx, timeout_seconds):
        # LAST in shutdown
        self._logging_bootstrap.stop(timeout_seconds=timeout_seconds)
        return StopResult(status='ok', ...)
```

### 20.3 InitState integration

Per F-044 + Logging future §13.7:
- Lifecycle constructs `InitState` adapter at Phase 3.
- `set(message: str | None)` invoked by Lifecycle on Phase 5 DB failure (server) → R6-13.
- `read()` invoked by Logging's `HealthAssessor`.

### 20.4 ExcepthookInstaller integration

Per Logging future §15:
- Module-stage installed at Phase 0 (minimal handler; no structured adapter).
- Main-stage installed at Phase 3 (full handler with classifier + diagnostic_id + Sentry forward).
- Uninstalled at shutdown (restore prior).

### 20.5 ExternalReporter (Sentry)

Per Logging future §16:
- `SentryAdapter.initialize()` invoked at Phase 3.
- Outcome state machine (10 states) preserved.
- Fail-closed if Redactor unavailable.

### 20.6 Lifecycle phase logs

Per architecture §27:
- Each phase emits `event_name='lifecycle.phase.started/completed/failed'`.
- Each shutdown step emits `event_name='lifecycle.shutdown.phase.completed'`.
- `event_name='lifecycle.readiness.changed'` on transitions.

### 20.7 Startup failure logging

Per Logging future §15.10:
- Diagnostic_id assigned.
- Logged with full context (phase, role, error_class, redacted_traceback).

### 20.8 Shutdown flush LAST

Per architecture §22.4 step 11 + Logging future §17.10:
- `LoggingBootstrap.stop()` is the LAST component stopped.
- External Reporter flushed first (5 s timeout).
- Sinks flushed + closed.

### 20.9 Forbidden in logging lifecycle

- ❌ Lifecycle defining log record schema.
- ❌ Lifecycle implementing redaction.
- ❌ Lifecycle initializing Sentry directly (`sentry_sdk.init(...)`).
- ❌ Lifecycle hardcoding sink paths.
- ❌ Sentry init at module import.

### 20.10 Acceptance for logging lifecycle

- [ ] `MinimalLoggingComponent` + `FullLoggingComponent` committed.
- [ ] LOG-INV-01..11 preserved per Logging future.
- [ ] R9-4 Sentry early init preserved.
- [ ] HOOK-INV-01..03 preserved.
- [ ] F-044 atomic init_error preserved.
- [ ] Test: minimal logging up at Phase 1.
- [ ] Test: full logging upgraded at Phase 3.
- [ ] Test: pre-Logging fatal → OS-native dialog.
- [ ] Test: post-Logging fatal → CRITICAL log + InitState + dialog + flush + exit.

---

## 21. Eventing / Reliability Lifecycle Blueprint

> **Cross-references**: architecture §16 + Cross-Cutting Primitives §5–§7 + §11–§17 + §22.

### 21.1 EventingComponent

```
class EventingComponent(LifecycleComponent):
    name = 'eventing'
    role_applicability = (Role.SERVER, Role.CLIENT, Role.STANDALONE)
    start_dependencies = ('logging.full',)

    def start(self, ctx) -> StartResult:
        eventing = self._eventing_factory.create(
            main_thread_marshaller=self._main_thread_marshaller_for_role(ctx.role),
        )
        eventing.start()
        ctx.handle_writer.set_eventing(eventing)
        return StartResult(status='ok', ...)

    def stop(self, ctx, timeout_seconds):
        # Stops AFTER all subscribers / publishers stopped (reverse-order)
        eventing = ctx.handle_reader.get_eventing()
        eventing.stop()
        return StopResult(status='ok', ...)
```

### 21.2 ReliabilityComponent

```
class ReliabilityComponent(LifecycleComponent):
    name = 'reliability'
    role_applicability = (Role.SERVER, Role.CLIENT, Role.STANDALONE)
    start_dependencies = ('logging.full',)

    def start(self, ctx) -> StartResult:
        reliability = self._reliability_factory.create()
        reliability.start()
        ctx.handle_writer.set_reliability(reliability)
        return StartResult(status='ok', ...)

    def stop(self, ctx, timeout_seconds):
        reliability = ctx.handle_reader.get_reliability()
        reliability.stop()
        return StopResult(status='ok', ...)
```

### 21.3 Main-thread marshaller per role

- Server: thread-pool / asyncio executor (no Qt).
- Client / Standalone: Qt event loop main-thread marshaller.

### 21.4 Inject into Services / Communication / UI / Logging

Per §28.4 + Cross-Cutting Primitives §5:
- Eventing primitive injected via constructor into Application Services, Communication, UI subscribers, Logging subscribers.
- Reliability primitive injected via constructor.

### 21.5 Shutdown order

- Subscribers / publishers stop first (within their layers).
- Then Eventing / Reliability primitives stop (reverse order from start).

### 21.6 No custom retry / event bus in Lifecycle

- ❌ Lifecycle implementing retry loop.
- ❌ Lifecycle implementing event bus.

### 21.7 Acceptance for eventing / reliability lifecycle

- [ ] `EventingComponent` + `ReliabilityComponent` committed.
- [ ] Eventing started before Services that subscribe.
- [ ] Reliability started before Services that use retry.
- [ ] Test: subscriber dispatch on main thread (client / standalone).
- [ ] Static check: zero ad-hoc retry loops; zero ad-hoc event bus.

---

## 22. Compatibility Shim Lifecycle Blueprint

> **هذا قِسم إِلزامي.** Cross-references: architecture §24 + §3.22. Each shim has a single removal-gate condition; no permanent dual architecture.

### 22.1 Shim list per architecture §24

| Shim | File | Removal gate |
|------|------|--------------|
| `_RemoteModule` + sys.modules monkey-patch | `lifecycle/compatibility/remote_module_shim.py` | All UI screens consume UiServiceGateway; zero `_RemoteModule` outside compatibility/ |
| Legacy `/rpc` endpoint | `lifecycle/compatibility/rpc_shim_lifecycle.py` | All clients use ApiClient typed methods |
| `/changes` long-poll fallback | `lifecycle/compatibility/changes_fallback_lifecycle.py` | All clients use EventStreamClient SSE |
| Daemon-thread uvicorn launch | `lifecycle/compatibility/daemon_thread_server_shim.py` | Server runs as separate process |
| Tray-coupled scheduler | `lifecycle/compatibility/tray_scheduler_shim.py` | Scheduler emits events; UI tray subscribes via Eventing |
| QTimer daily reset on client | `lifecycle/compatibility/client_qtimer_daily_reset_shim.py` | Daily reset moved to Services & Jobs (FIRST migration step per §29) |
| MAIN-11 + `TRADEM_LATE_WIZARD_RESTART_ENV` | `lifecycle/compatibility/late_wizard_restart_shim.py` | Gateway pattern eliminates underlying issue |
| DIAG-HTTPS install hook (process-wide) | (Logging-owned semantics; install hook in `lifecycle/observability/`) | When rogue HTTP caller identified + removed |

### 22.2 Where each shim lives

Per §4.1 module layout: all shims confined to `lifecycle/compatibility/`. CI grep enforces.

### 22.3 When can shim start

- Each shim controlled by Configuration flag (`compat_<name>_enabled`).
- Default: ENABLED for current behavior preservation; FLIPPED to disabled per migration step.
- Lifecycle's composition function checks flag; registers shim component or skips.

### 22.4 Role applicability per shim

- `_RemoteModule`: client mode only (current).
- Legacy `/rpc`: server mode (route exposed).
- `/changes`: server mode (route exposed) + client mode (consumer).
- Daemon-thread uvicorn: standalone (in-process server) + dev mode.
- Tray-coupled scheduler: server / standalone (where scheduler runs).
- Client QTimer reset: client.
- MAIN-11 restart: client / standalone.
- DIAG-HTTPS: all roles (process-wide).

### 22.5 Removal gate condition + CI enforcement

Per §27 + §4.7:
- Each shim has a CI check: when condition met, build emits warning; merge requires explicit acknowledgment.
- After 1 release cycle past gate: shim deleted; CI removes the check.

### 22.6 Static check per shim

- `_RemoteModule`: AST + grep — only in `compatibility/remote_module_shim.py`.
- `sys.modules['modules.X']`: same.
- `daemon=True` for `threading.Thread` running uvicorn: only in `compatibility/daemon_thread_server_shim.py`.
- `scheduler.show_balloon`: only in `compatibility/tray_scheduler_shim.py`.
- `TRADEM_LATE_WIZARD_RESTART_ENV` reads: only in `compatibility/late_wizard_restart_shim.py`.

### 22.7 Test per shim

- Each shim has an acceptance test verifying:
  - Shim functions when enabled.
  - Shim NOT loaded when disabled.
  - CI grep enforces zero references outside compatibility/.

### 22.8 No shim is target architecture

Per architecture §24 + §31 (review notes §32.8):
- Compatibility shims are migration-only.
- New code MUST NOT depend on shims.
- After removal gate met: shim deleted within 1 release cycle.

### 22.9 No new code may depend on shims

CI removal-gate-check:
- Any non-`compatibility/` file referencing legacy patterns → CI failure.
- This prevents new dependencies on shims.

### 22.10 Acceptance for compatibility shims

- [ ] Each shim documented in §22.1 with removal gate condition.
- [ ] CI removal-gate-check active for each shim.
- [ ] Test: production code (non-`compatibility/`) does not import shim modules.
- [ ] Test: each shim's removal gate triggers warning when condition met.
- [ ] After migration: zero shim files remain.

---

## 23. Packaging / Process Model Blueprint

> **Cross-references**: architecture §25 + §32 open question (Windows Service vs console). Lifecycle defines requirements; final packaging deferred to open question §32.

### 23.1 Server process shape

- **Headless**: no PyQt at runtime.
- **Long-running**: started by service supervisor OR manually from console.
- **Single instance per machine**: server PID lock per §14.4.
- **Restart policy**: external supervisor decides.
- **Working directory**: server-specific (Configuration provides).
- **Logs**: `Configuration.paths.logs_dir.server` (default install path or service-specific).

### 23.2 Client process shape

- **Desktop GUI**: PyQt6.
- **Single instance per user**: msvcrt.locking on Windows.
- **Started by user**: Start Menu / desktop icon.
- **Working directory**: per-user `LOCALAPPDATA`.
- **Logs**: `Configuration.paths.logs_dir.client`.

### 23.3 Standalone process shape

- Same as client + server-side components in-process.
- Single instance per user.

### 23.4 Windows desktop executable

Per current PyInstaller frozen build:
- Three `.exe` per role OR single `.exe` with role flag.
- Frozen detected via `getattr(sys, 'frozen', False)`.

### 23.5 Windows Service vs console (open §32)

Per architecture §31.1 + this blueprint §32:
- **Option A**: Windows Service (`pywin32`).
- **Option B**: Console process supervised externally (NSSM / supervisord).
- **Option C**: Both — service installer wraps console executable.

Lifecycle requirement: server process MUST work in either mode without code changes.

### 23.6 Frozen executable paths

Per MAIN-01 + F-008:
- LOGS_DIR / DATA_DIR / BACKUPS_DIR resolved via Configuration at runtime.
- NEVER `__file__`-relative or `sys._MEIPASS`-relative in business code.

### 23.7 Logs / config / data dirs

Per Configuration future:
- Configuration provides typed `paths.logs_dir`, `paths.data_dir`, `paths.backups_dir`.

### 23.8 Exit codes

Per architecture §22.12:
- 0: normal shutdown.
- 1: fatal startup error.
- 2: shutdown timeout.
- 3+: reserved.

### 23.9 Supervisor expectations

- Process responds to SIGTERM with graceful shutdown.
- Process exits within reasonable timeout.
- Process restarts cleanly after crash.
- Process does NOT block on user input (server only).

### 23.10 Local dev mode

- `python main_standalone.py` or `python main_client.py --role=standalone`.
- Same Lifecycle code; Configuration provides dev-specific values.

### 23.11 Forbidden in packaging

- ❌ Server requiring console attached.
- ❌ Server blocking on user input.
- ❌ Client running as system service.
- ❌ Hardcoded paths.

### 23.12 Acceptance for packaging

- [ ] Test: server boots without console attached.
- [ ] Test: server SIGTERM → graceful shutdown.
- [ ] Test: frozen build resolves paths correctly.
- [ ] Static check: server zero `print()` calls / zero `input()` / `getpass()` calls.

---

## 24. OS Startup Integration Blueprint

> **Per Manifest §4.4 split: Configuration stores preference; Lifecycle owns OS integration; UI provides toggle.**

### 24.1 Configuration stores preference

Per Configuration future:
- `auto_start_enabled: bool` stored per-machine.
- UI provides settings toggle (UI delegates to Configuration write).

### 24.2 Lifecycle owns OS integration

**Location**: `lifecycle/packaging/os_startup_integration.py`.

```
class OsStartupIntegration:
    """Platform-specific OS startup integration.

    Windows: Registry HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run.
    macOS: ~/Library/LaunchAgents/com.trademark.app.plist (open §32).
    Linux: ~/.config/systemd/user/trademark.service (open §32).
    """

    def __init__(self, platform_adapter: OsAdapter):
        ...

    def apply_preference(self, enabled: bool, role: Role, executable_path: Path) -> None: ...

    def is_enabled(self) -> bool: ...
```

### 24.3 UI provides toggle

Per UI future §16:
- Settings UI checkbox `auto_start_enabled`.
- UI invokes Configuration's typed write API.
- Configuration publishes `settings.changed` event.

### 24.4 Lifecycle subscribes to settings.changed

- Lifecycle subscribes to `settings.changed` events at Phase 4.
- On `auto_start_enabled` change → invoke `OsStartupIntegration.apply_preference(...)`.

### 24.5 Startup entrypoint per role

- Server auto-start via Windows Service Manager OR Registry (depending on packaging §32).
- Client auto-start via Registry HKCU.
- Standalone auto-start via Registry HKCU.

### 24.6 Failure handling

- Registry write failure → log WARNING; UI shows non-fatal error.
- Permissions failure → log WARNING; suggest user run with appropriate privileges.

### 24.7 Permissions

- Client / Standalone: HKCU (user-level; no admin needed).
- Server: HKLM OR Service Manager (admin needed; deferred to packaging §32).

### 24.8 Acceptance for OS startup integration

- [ ] `OsStartupIntegration` committed at `lifecycle/packaging/os_startup_integration.py`.
- [ ] Test: enabled preference creates Registry entry.
- [ ] Test: disabled preference removes Registry entry.
- [ ] Test: Configuration `settings.changed` event triggers reapply.

---

## 25. Recovery-Before-Init Blueprint

> **Cross-references**: architecture §15.4 + §25 + Database future + Recovery-before-init invariant.

### 25.1 RecoveryBeforeInitComponent

Server / standalone only.

```
class RecoveryBeforeInitComponent(LifecycleComponent):
    name = 'recovery_before_init'
    role_applicability = (Role.SERVER, Role.STANDALONE)
    start_dependencies = ('reliability',)

    def __init__(self, recovery_check, operator_prompt):
        ...

    def start(self, ctx) -> StartResult:
        if self._recovery_check.is_recovery_needed():
            backup_path = self._recovery_check.find_latest_backup()
            if backup_path is not None:
                user_decision = self._operator_prompt.prompt_for_recovery(backup_path)
                if user_decision.accept:
                    self._recovery_check.restore_from_backup(backup_path)
        return StartResult(status='ok', ...)

    def stop(self, ctx, timeout_seconds):
        return StopResult(status='ok', ...)  # no-op
```

### 25.2 Recovery check / restore mechanics

Per Database future:
- `is_recovery_needed()` — DB empty / schema mismatch + backup present.
- `find_latest_backup()` — Database queries backup directory.
- `restore_from_backup(path)` — Database executes restore.

Lifecycle does NOT own restore mechanics; only orchestration.

### 25.3 Operator prompt ownership

- **Server pre-deployment**: CLI prompt (Lifecycle's CLI tool) — operator decides yes/no.
- **Standalone**: UI prompt (UI presents dialog) — user decides.
- Lifecycle does NOT render UI; delegates to UI's prompt provider.

### 25.4 Headless server behavior

- Server has no UI; CLI tool prompts operator.
- If operator accepts via CLI: restore proceeds.
- If operator rejects: skip restore; proceed with `DatabaseEngine.start()` (will then fail or use empty DB).

### 25.5 Fatal / degraded decisions

- Recovery accepted + restore fails → fatal.
- Recovery declined + DB unavailable → server: InitState set + 503; standalone: fatal.

### 25.6 No DB init before recovery decision

Per architecture §15.4:
- Recovery check runs FIRST in Phase 5.
- `DatabaseEngine.start()` runs AFTER recovery decision.

### 25.7 Forbidden in recovery

- ❌ Lifecycle implementing restore logic (Database owns).
- ❌ Lifecycle bypassing recovery check.
- ❌ UI in server mode.

### 25.8 Acceptance for recovery-before-init

- [ ] `RecoveryBeforeInitComponent` committed at `lifecycle/startup/recovery_before_init.py`.
- [ ] Test: DB empty + backup → operator prompted.
- [ ] Test: standalone restore via UI prompt.
- [ ] Test: server restore via CLI prompt.
- [ ] Test: recovery check before DB init.

---

## 26. Observability / Lifecycle Events Blueprint

> **Cross-references**: architecture §27 + Logging future §17.4 + §27.

### 26.1 LifecycleEventTaxonomy

**Location**: `lifecycle/observability/lifecycle_event_taxonomy.py`.

Closed list of `event_name` values per architecture §27:
- `lifecycle.boot.started`
- `lifecycle.boot.completed`
- `lifecycle.phase.started` (with `phase`, `phase_number`, `role`)
- `lifecycle.phase.completed` (with `duration_ms`)
- `lifecycle.phase.failed` (with `error_class`, `redacted_error`, `diagnostic_id`)
- `lifecycle.shutdown.started` (with `signal_received`)
- `lifecycle.shutdown.phase.completed`
- `lifecycle.shutdown.completed` (with `total_duration_ms`, `exit_code`)
- `lifecycle.shutdown.timeout` (with `phase`, `timeout_ms`)
- `lifecycle.readiness.changed` (with `from`, `to`, `reason`)
- `lifecycle.component.start` (with `component_name`)
- `lifecycle.component.stop` (with `component_name`, `duration_ms`)
- `lifecycle.component.failed` (with `error_class`, `redacted_error`)
- `lifecycle.signal.received` (with `signal`)
- `lifecycle.readiness_gate.rejected` (with `requested_path`, `correlation_id`, `current_state`)

### 26.2 DurationMetrics

**Location**: `lifecycle/observability/duration_metrics.py`.

Per architecture §27.3:
- `tradem_lifecycle_phase_duration_ms{phase=,role=}` — histogram-like (first impl: log values).
- `tradem_lifecycle_shutdown_duration_ms{role=}`.
- `tradem_lifecycle_startup_failure_total{phase=,role=}` (counter).

Lifecycle reports values to Logging's `MetricRegistry` per Logging future §14.

### 26.3 Logging contract consumed only

Per architecture §27.9:
- Lifecycle emits structured logs via `Logger` Protocol.
- Lifecycle reports metrics via `MetricRegistry` API.
- Lifecycle does NOT define log schema, redaction, sinks.

### 26.4 No secrets in lifecycle logs

Per Logging future §11:
- Redactor invoked.
- No DB credentials, tokens, salt, cert keys.
- Path tokens applied.

### 26.5 Forbidden in observability

- ❌ Bypassing Logging contract.
- ❌ Logging secrets / credentials.
- ❌ Free-form `event_name` not in taxonomy.
- ❌ Direct file write to log file.

### 26.6 Acceptance for observability

- [ ] `LifecycleEventTaxonomy` committed.
- [ ] Each phase emits start + completed/failed log.
- [ ] Shutdown emits started + per-phase + completed/timeout log.
- [ ] Diagnostic_id present on phase.failed records.
- [ ] Static check: zero `print()` in `lifecycle/`.
- [ ] Static check: zero raw token / password / salt in any log call.

---

## 27. Static / CI Enforcement Blueprint

> **Cross-references**: architecture §29 + Manifest §6 anti-patterns + per-section Forbidden subsections.

### 27.1 Forbidden patterns (CI greps fail build)

| Pattern | Where | Reason | Tool |
|---------|-------|--------|------|
| `from PyQt6` | `lifecycle/entrypoints/main_server.py` + `compose_server()` import graph | Server headless | grep + import-linter |
| `from ui.windows` | Server import graph | Same | grep |
| `import database` (mutating startup) | `lifecycle/entrypoints/main_client.py` + `compose_client()` import graph | Client never starts DB | grep |
| `database.X(...)` startup call | `compose_client()` graph | Same | AST |
| `from modules import scheduler` | Client | Client doesn't run scheduler | grep |
| `_RemoteModule` | Outside `lifecycle/compatibility/remote_module_shim.py` | Manifest §6 anti-pattern | grep + path allowlist |
| `sys.modules['modules.X']` | Outside `lifecycle/compatibility/` | Manifest §6 anti-pattern | grep |
| `daemon=True` for `threading.Thread` running uvicorn | Inside desktop UI process (outside `lifecycle/compatibility/daemon_thread_server_shim.py`) | Manifest §6 anti-pattern | AST |
| `from modules import tray` | Scheduler files (Services & Jobs future) | Tray-coupled scheduler anti-pattern | grep |
| `from modules import notifier` (PyQt-importing) | Scheduler files | Same | grep |
| `from server import rpc_app` | `lifecycle/*` | Communication boundary | grep |
| `from utils import app_config` (raw) | `lifecycle/*` | Configuration boundary | grep |
| `from utils import settings_db` (raw) | `lifecycle/*` | Same | grep |
| `from utils import setting_keys` (raw) | `lifecycle/*` | Same | grep |
| `from utils import secret_store` (raw) | `lifecycle/*` | SecretProvider boundary | grep |
| `os.environ.get(` | `lifecycle/*` (except via env-source adapter) | Configuration boundary | grep |
| `getpass.getuser(` | `lifecycle/*` (except IdentityContext factory) | IdentityContext via Configuration | grep |
| Raw SQL string (`SELECT|INSERT|UPDATE|DELETE|CREATE|DROP`) | `lifecycle/*` | Database boundary | regex |
| `business_logic.X` direct call | `lifecycle/*` | BL via Application Service | grep |
| `@app.get` / `@router.get` / FastAPI route | `lifecycle/*` | Communication boundary | grep |
| `print(` | Production code (server entrypoint zero `print`) | Use Logging | grep |
| `globals()[` mutation | `lifecycle/*` | Architecture Rules §7.1 + §28.5 | grep |
| Module-level `_app` container | `lifecycle/*` | Architecture Rules §7.1 + architecture §28.5 | AST |
| `QThread.terminate()` | Anywhere | Snake.md 5.7 + UI §21.6 | grep |
| `os._exit(` from normal shutdown | `lifecycle/shutdown/` | atexit not fired | AST |
| `_logger_initialized` global write outside Logging | Anywhere | Logging future | grep |
| `sentry_sdk.init(...)` outside Logging adapter | Anywhere | Logging future §16 | AST |
| `TRADEM_LATE_WIZARD_RESTART_ENV` env read | Outside `lifecycle/compatibility/late_wizard_restart_shim.py` | Manifest §6 anti-pattern (target retired) | grep + path allowlist |
| Comment-only invariant as sole protection | Anywhere | Architecture Rules §7.2 | code-review |
| New `MAIN-NN` marker | Codebase | LCH-NN namespace per Manifest §8 | manual review |
| ContextVar identity authority read | Anywhere | Communication §11.10 corrected | AST |
| Protected route handler without `ReadinessGateView` consumption | Communication route handlers | architecture §21.3.1 mandatory | AST |
| Mutating endpoint proceeding when readiness=false | Communication route handlers | architecture §21.3.1 forbidden | runtime test |
| `dependency-injector` / `pinject` / `inject` / similar DI framework imports | Anywhere | architecture §28.8 explicit composition | grep |

### 27.2 Module size enforcement

Per architecture §29.2:
- Per-file warning: > 500 lines.
- Per-file failure: > 800 lines.
- Forces decomposition.

### 27.3 Boundary import enforcement

`import-linter` config:
- `lifecycle/entrypoints/main_server.py` does NOT import `01_ui/*`, `from PyQt6`, `from modules import tray`.
- `lifecycle/entrypoints/main_client.py` does NOT import `02_database/*` startup paths, `services.scheduler`, `services.maintenance`.
- `lifecycle/compose_*` consume only typed views — no raw `app_config.json` reads.
- Communication routes do NOT live in `07_lifecycle/`.

### 27.4 Server zero-PyQt smoke

- `compose_server()` static analysis: zero PyQt imports.
- `main_server.py` smoke boot: process boots without `PyQt6` package installed.
- Server zero `print()` calls.

### 27.5 Client zero-DB smoke

- `compose_client()` static analysis: zero `database.X` startup calls.
- `main_client.py` smoke boot: process boots without DB driver imported.

### 27.6 Compatibility shim removal-gate-check

Per §22.5:
- Each shim's removal-gate-check runs in CI.
- When condition met: warning emitted; merge requires acknowledgment.
- After 1 release: shim deleted.

### 27.7 Forbidden in static / CI

- ❌ Disabling a CI check without explicit approval marker.
- ❌ Adding a forbidden pattern to allow-list without approval.
- ❌ AST guard regression.

### 27.8 Acceptance for static / CI

- [ ] Each row in §27.1 covered by CI rule.
- [ ] CI fails build on any forbidden pattern.
- [ ] Module size warnings + failures enforced.
- [ ] `import-linter` config covers per-role import graph.
- [ ] Server smoke boot test in CI (no PyQt installed).
- [ ] Client smoke boot test in CI (no DB driver).
- [ ] Compatibility shim removal gates active.

---

## 28. Testing Blueprint

> **Cross-references**: architecture §30 + spec §28. Categories: unit, integration, role-mode smoke, failure-injection, static / CI, Windows / frozen smoke, shutdown timing, client/server smoke.

### 28.1 Test categories

| Category | Description | Where |
|----------|-------------|-------|
| **Unit** | Per-component logic (LifecycleHandle, ComponentRegistry, lock acquire algorithm, ReadinessGate state machine) | `tests/unit/lifecycle/` |
| **Integration** | Full role-specific composition end-to-end | `tests/integration/lifecycle/` |
| **Role-mode smoke** | Each role boots successfully in isolation | `tests/smoke/lifecycle/` |
| **Failure-injection** | DB unavailable / port bind fail / wizard cancel / signal mid-boot | `tests/failure_injection/lifecycle/` |
| **Static / CI** | grep + AST + import-linter | `tests/static/lifecycle/` |
| **Windows / frozen smoke** | PyInstaller frozen build boots in each mode | `tests/frozen/lifecycle/` |
| **Shutdown timing** | Bounded drain + reverse order + force-kill prevention | `tests/timing/lifecycle/` |
| **Client/server smoke** | Distributed deployment: client connects to server; correlation_id chain | `tests/integration/distributed/` |

### 28.2 Per-guarantee test matrix

| Guarantee | Test type | What it proves | Required before coding? |
|-----------|-----------|-----------------|--------------------------|
| compose_server no PyQt | Static + smoke | `pip uninstall PyQt6`; run server entrypoint; boots | YES |
| compose_client no Database | Static + smoke | DB driver not imported on client | YES |
| compose_standalone no UI→DB shortcut | Static | UI imports zero Repository | YES |
| Boot phase order | Integration | Out-of-order phase invocation detected | YES |
| Shutdown reverse order | Integration | Components stopped in reverse start order | YES |
| Readiness false until Phase 9 | Integration | /health 503 until Phase 9 complete | YES |
| Protected endpoint 503 before readiness | Integration | `POST /api/v1/cases` returns 503 NOT_READY before Phase 9 | YES |
| /health 503 STARTING before readiness | Integration | /health 503 with reason during Phase 7→9 | YES |
| DB failure prevents readiness | Failure-injection | Server DB unavailable → InitState set + /health 503 | YES |
| Communication failure rolls back startup | Failure-injection | Phase 7 fail → Phase 5/6 rolled back | YES |
| Scheduler server/standalone only | Smoke | Client mode → scheduler.start NOT invoked | YES |
| Worker drain before DB close | Timing | G-10 ordering preserved | YES |
| Logs flushed last | Timing | Logging.stop() invoked LAST | YES |
| Signal handling | Integration | SIGINT → flag → main thread → graceful shutdown | YES |
| Single-instance lock | Integration | Second instance gracefully exits | YES |
| Stale-lock takeover | Failure-injection | Stale PID → MAIN-04 takeover succeeds | YES |
| First-run cancel | Integration | Wizard cancel → standalone fallback | YES |
| Invalid role fail-loud | Failure-injection | R9-4 → fatal | YES |
| Role change restart policy | Integration | Role change → restart prompt; clean restart | YES |
| No `_RemoteModule` | Static | Grep: only in compatibility/ | YES |
| No daemon-thread uvicorn | Static | Grep: only in compatibility/ | YES |
| Tray cleanup | Integration | TRY-01 7-step preserved | YES |
| Compatibility shim removal gates | Static + CI | Each shim has gate condition | YES |
| F-002 server startup validation | Integration | 5 s wait + worker_exc check | YES |
| F-26 plaintext refusal | Integration | Non-loopback host without cert → fatal | YES |
| F-046 unsubscribe before release | Timing | Order verified | YES |
| LCH-02 thread join check | Timing | 2 s join + WARNING | YES |
| F-008 + CF-1 client cleanup | Timing | api_client + change_listener stop within bounds | YES |
| MAIN-13 atexit | Integration | atexit fires on every sys.exit() | YES |
| MAIN-04 stale-lock | Failure-injection | Stale → takeover | YES |
| MAIN-01 BASE_DIR fallback | Frozen smoke | Read-only BASE_DIR → %TEMP% used | YES |
| MAIN-02 fail-closed | Failure-injection | Corrupt config → fatal | YES |
| R6-13 init_error | Integration | DB fail → /rpc 503 + /health 503 | YES |
| F-018 signal bridge | Integration | SIGINT delivered via QTimer in client/standalone | YES |
| H-01 one-way latch | Integration | Re-entrant shutdown returns immediately | YES |
| Component registry topological start | Integration | Components started in order | YES |
| Component registry reverse stop | Integration | Components stopped in reverse | YES |
| Cross-platform readiness (open §32) | Smoke | Lock acquisition cross-platform if implemented | OPEN |

### 28.3 Test infrastructure

- **MockComponentRegistry**: synthetic components for ordering tests.
- **FakeLoggingBootstrap**: records phase invocations.
- **FakeDatabaseEngine** / **FakeCommunicationServer**: simulate startup / shutdown.
- **SignalInjector**: simulates SIGINT / SIGTERM delivery.
- **FrozenBuildTestHarness**: spawns PyInstaller-built executable; checks exit codes.
- **DistributedTestHarness**: spawns server process + client process; verifies correlation_id chain.
- **ReadinessGateTestProbe**: simulates HTTP route handler consulting gate.

### 28.4 Acceptance for testing

- [ ] Per row in §28.2: at least one passing test in appropriate category.
- [ ] Server headless smoke runs in CI.
- [ ] Client no-DB smoke runs in CI.
- [ ] Frozen build smoke (Windows-only initially).
- [ ] Shutdown timing tests verify bounded drain.

---

## 29. Migration Sequencing Blueprint

> **Cross-references**: architecture §3.5 + §32.6. Sequenced steps; per-step CI gates; backward-compat preservation via shims.

### 29.1 Migration principles

1. **One concern at a time**.
2. **Behavior preservation per step**.
3. **Static checks per step**.
4. **Tests per step**.
5. **Backing implementation continuity** via `compatibility/` shims.
6. **Removal gates retire shims** after condition met.

### 29.2 Step order (high-level)

| Step | Component / change | Depends on | Behavior change? |
|------|--------------------|------------|---------------------|
| 0 | Build static check baseline (existing forbidden patterns; module size) | none | NO |
| 1 | Create `lifecycle/` package skeleton + Protocol stubs | Step 0 | NO |
| 2 | Define `Role` enum + `ProcessMode` DTOs | Step 1 | NO |
| 3 | Define `LifecycleComponent` Protocol + `StartResult` / `StopResult` | Step 2 | NO |
| 4 | Define `LifecycleHandle` dataclass | Step 3 | NO |
| 5 | Define `ComponentRegistry` + `dependency_graph` validation | Step 4 | NO |
| 6 | Implement minimal phase runner (`LifecycleHandle.start` invokes phases in order) | Step 5 | NO |
| 7 | Implement `LocksComponent` (single-instance + show-signal IPC) | Step 6 | NO |
| 8 | Implement `MinimalLoggingComponent` (Phase 1 adapter) | Step 7 + Logging future implementation | NO |
| 9 | Implement `ConfigurationComponent` (Phase 2 adapter) | Step 8 + Configuration future implementation | NO |
| 10 | Implement `FullLoggingComponent` (Phase 3 adapter) | Step 9 + Logging future | NO |
| 11 | Implement `EventingComponent` + `ReliabilityComponent` (Phase 4) | Step 10 + Cross-Cutting Primitives implementation | NO |
| 12 | Implement `DatabaseComponent` (Phase 5) | Step 11 + Database future implementation | NO |
| 13 | Implement `RecoveryBeforeInitComponent` | Step 12 | NO |
| 14 | Implement `ServicesComponent` (Phase 6) | Step 12 + Services & Jobs implementation | NO |
| 15 | Implement `CommunicationServerComponent` + `CommunicationClientConfigComponent` + `EventStreamClientComponent` (Phase 7) | Step 14 + Communication implementation | NO |
| 16 | Implement `UiServiceGatewayComponent` + `UiComponent` (Phase 7) | Step 15 + UI implementation | NO |
| 17 | Implement `SchedulerComponent` (Phase 8) | Step 14 + Services & Jobs daily reset moved | NO |
| 18 | Implement `ReadinessGate` + `ReadinessGateView` (Phase 9 + protected endpoints) | Step 15 | NO |
| 19 | Implement `ShutdownCoordinator` + `DrainPolicy` + `ExitCodes` | Step 18 | NO |
| 20 | Implement `SignalHandler` + F-018 bridge | Step 19 | NO |
| 21 | Implement `FirstRunCoordinator` + `RoleChangePolicy` | Step 16 | NO |
| 22 | Implement `RecoveryBeforeInitComponent` for standalone (UI prompt) | Step 13 + Step 16 | NO |
| 23 | Implement `compose_server()` | Steps 7-12, 14, 15 (server-side), 17, 18, 19, 20 | NO |
| 24 | Implement `compose_client()` | Steps 7-11, 15 (client-side), 16, 18, 19, 20 | NO |
| 25 | Implement `compose_standalone()` | Steps 7-14, 16, 17, 18, 19, 20 | NO |
| 26 | Add role-mode smoke tests (server / client / standalone) | Steps 23-25 | YES (verification) |
| 27 | Add readiness-gate tests (per §28.2) | Step 18 | YES (verification) |
| 28 | Add shutdown-order tests | Step 19 | YES (verification) |
| 29 | Add compatibility shim removal-gate-check CI rules | All shim files committed | NO |
| 30 | Begin extracting legacy `main.py` behind `compatibility/main_compat.py` entrypoint | Steps 23-25 | YES (legacy gradually retired) |
| 31 | Retire daemon-thread uvicorn (server runs as separate process; standalone uses StandaloneGateway directly) | Step 23 | YES (compat shim disabled) |
| 32 | Retire `_RemoteModule` + sys.modules monkey-patch (Gateway pattern complete) | Step 24 | YES |
| 33 | Retire tray-coupled scheduler (scheduler emits events; UI tray subscribes) | Step 17 + Services & Jobs implementation | YES |
| 34 | Retire client QTimer daily reset (daily reset moved to Services & Jobs) | Step 17 | YES |
| 35 | Retire MAIN-11 + `TRADEM_LATE_WIZARD_RESTART_ENV` (Gateway pattern eliminates underlying issue) | Step 32 | YES |
| 36 | Final cleanup — delete `lifecycle/compatibility/` files where removal gates met | All migration steps | YES (legacy deleted) |

Each step is its own commit (or sequence) with passing CI.

### 29.3 What must be proven before moving on

For each step:
- All acceptance tests for that step pass.
- All static checks added in that step pass.
- All previous step tests still pass (no regression).
- Reviewer signs off.

### 29.4 Acceptance for migration

- [ ] Each step lands as own commit with passing CI.
- [ ] Per-step acceptance tests pass.
- [ ] Static checks added in each step active for next.
- [ ] No regression in previous-step tests.
- [ ] `compatibility/` retired (Step 36) after gate condition met.

### 29.5 Crosswalk: current `main.py` 21-step boot → future Phase mapping (F-031 reconciliation)

> **Purpose**: Per F-031 (audit_summary §B1 + cross-reference audit §F-031) — Lifecycle Architecture §8 declares 10 phases (Phase 0 → Phase 9), but lacks a row-by-row crosswalk from the current 21-step `main.py` boot sequence (per `current/02_main_entry_point.md` §3) to the future Phase model. Without this crosswalk, an implementer cannot prove that each load-bearing current step (e.g., MAIN-04 single-instance lock acquisition before role detection, F-005 recovery before initialize, R6-13 init_error visibility) lands in the correct future Phase. This subsection closes F-031 by providing the explicit mapping with line-range references, target Phase, target Component, preserved invariants, and reasoning.
>
> **Cross-reference**: Architecture §8 (Boot Phases — Phase 0 through Phase 9) + `current/02_main_entry_point.md` §3 (21-step boot detail with `Code/main.py` line ranges).
>
> **Scope discipline**: This crosswalk maps **current behavior** to **future Phase + Component**. It does NOT prescribe sub-step ordering within a Phase (that is a Component-level implementation detail handled by `LifecycleHandle.start()` topological order per §28). It does NOT introduce new Phases — only documents how each existing main.py step maps to the existing 10-Phase model.

#### 29.5.1 Crosswalk Table

| # | `main.py` Step | Lines | Step Summary | Target Phase | Target Component | Preserved Invariants | Reasoning |
|---|---|---:|---|---|---|---|---|
| 1 | Single-instance lock acquisition | 2329–2348 | Acquire `BASE_DIR/TrademarkMonitor.lock` via `msvcrt.locking(LK_NBLCK)` + register `atexit` lock-release | **Phase 0** | `SingleInstanceLockComponent` (per §5.6 + §13) | MAIN-01, MAIN-04 (stale-lock takeover via PID alive-check), MAIN-13 (atexit on every `sys.exit()` path), MAIN-14 (catch-any-exception fatal) | Architecture §8.1 Phase 0 explicitly: "Acquire single-instance lock (per §26)" + "Register atexit lock-release (MAIN-13)". Direct match. |
| 2 | Logging setup | 2365–2400 | `setup_logging()` minimal sinks (`stderr` + `app_jsonl`); on `LoggingSetupError` → `MessageBoxW` + lock-release + `sys.exit(1)` | **Phase 1** | `LoggingBootstrap.start_minimal(logs_dir)` (per Logging future §17.4) | F-002 (logging fail-loud), F-003 (LOGS_DIR validation fail-loud), LOG-INV-03, LOG-INV-04 (at-least-one-observable-sink), MAIN-12 (latch `_initialized`) | Architecture §8.2 Phase 1 explicitly: "Invoke `LoggingBootstrap.start_minimal(logs_dir)`" + "fatal handler dispatch + lock-release + `sys.exit(1)` (F-002 / F-003 + LOG-INV-03 + LOG-INV-11)". Direct match. |
| 3 | HTTP tracer (DIAG-HTTPS) | 2403–2430 | Process-wide urllib3 hook for non-loopback HTTP attempt detection (diagnostic only) | **Phase 3** | `HttpsTraceLogger` (per Logging future §11; Manifest §4.15) | DIAG-HTTPS-2026-04-20 tracer contract, Manifest §4.15 cleanup gate | Architecture §8.4 Phase 3 explicitly: "Install `HttpsTraceLogger` process-wide hook via Logging contract (Manifest §4.15)". Direct match. |
| 4 | Early-install outcome report | 2432–2466 | Logs `_EARLY_INSTALL_OUTCOME` (success/failure of module-load `_RemoteModule` proxy install for client mode) | **REMOVED — anti-pattern, does NOT migrate** | N/A | (removal-gated: per Architecture §24.1 + §29.4 step 9 + §29.6 — `_RemoteModule` retired; restart-loop guard `TRADEM_LATE_WIZARD_RESTART_ENV` retired; client mode uses Gateway pattern instead) | Per Architecture §24.1: "the restart-loop guard is retired with `_RemoteModule` removal per §24". Step is anti-pattern flagged in Manifest §6 + Lifecycle §3.8 + §3.18. Replacement = Gateway pattern (per UI future §10.5 + Communication future §10). Verifying removal via static check `grep -r "_EARLY_INSTALL_OUTCOME\|_RemoteModule" lifecycle/` returns zero outside `lifecycle/compatibility/` (per §29.6 step 30). |
| 5 | Sentry early init (deferred) | 2468–2474 | `_maybe_initialize_sentry()` — deferred if no config yet | **Phase 3** | `SentryAdapter.initialize()` (per Logging future §16) | R9-4 early init, SENT-INV-10 partial-state KNOWN LIMITATION, F-008 per-install salt | Architecture §8.4 Phase 3 explicitly: "Invoke `SentryAdapter.initialize()` if `error_reporting_enabled=true` AND `sentry_dsn` non-empty AND Redactor available (fail-closed per Logging future §16.13). R9-4 preserved (early init)". Direct match. |
| 6 | Directory setup (`helpers.ensure_dirs()`) | 2501–2560 | Validate / create LOGS_DIR + DATA_DIR + BACKUPS_DIR; on `DataDirectoryError` → fatal native dialog + `sys.exit(1)` | **Phase 0** | `PathResolver` (Configuration future contract; consumed by Phase 0 per Architecture §8.1 action #3) | F-002 fail-loud, DataDirectoryError → `MessageBoxW` + lock-release + `sys.exit(1)`, MAIN-14 catch-any-exception | Architecture §8.1 Phase 0 explicitly: "Resolve working directory + LOGS_DIR / DATA_DIR / BACKUPS_DIR per platform + frozen state (consume Configuration's path resolution contract)" + "DataDirectoryError → fatal handler dispatch + `sys.exit(1)` (F-002)". Direct match. |
| 7 | QApplication creation | 2562–2568 | `QApplication.instance() or QApplication(sys.argv)` + `setQuitOnLastWindowClosed(False)` (tray mode) | **Phase 7 (sub-step)** in client / standalone; **server skips entirely** (headless) | First sub-step of `compose_ui()` UI framework setup (per Architecture §8.8 Phase 7 actions for client / standalone) | tray mode (`setQuitOnLastWindowClosed(False)`), Server zero PyQt imports (Architecture §9.1) | Architecture §8.8 Phase 7 client/standalone: "UI constructs and shows MainWindow"; QApplication is the foundational sub-step that precedes MainWindow construction. **Caveat Q1 (ordering)**: see §29.5.2. **Caveat Q2 (Phase 5 recovery dialog dependency in standalone)**: see §29.5.2. |
| 8 | SHOW-SPY tracer (optional) | 2570–2594 | `qt_app.installEventFilter(_show_spy)` if `TRADEM_SHOW_SPY=1` | **Phase 3** | `ShowSpyTracer` (per Logging future) | F-01 marshaller integration (opt-in via env var) | Phase 3 = "Full Logging / Diagnostics". SHOW-SPY is an opt-in diagnostic tracer. **Sub-step ordering caveat**: SHOW-SPY requires QApplication to exist (client / standalone only). In future Phase 3 ordering, this implies SHOW-SPY install-hook is registered in Phase 3 but the actual QApplication-bound event filter installation deferred to Phase 7 (after QApplication exists). |
| 9 | Early config-broken check (MAIN-02) | 2596–2623 | `if _EARLY_CLIENT_CONFIG_BROKEN: _show_critical_dialog + sys.exit(1)` — fail-closed on corrupt config | **Phase 2** | `ConfigStore.load()` + ConfigurationCorruptError fail-closed handling | MAIN-02 fail-closed on corrupt config (silent client→standalone demotion forbidden) | Architecture §8.3 Phase 2 explicitly: "ConfigurationCorruptError → CRITICAL log + InitState.set(redacted reason) + fatal handler + `sys.exit(1)` (MAIN-02)". Direct match. |
| 10 | Role resolution (`_resolve_role`) | 2625–2777 | Detect role from config / CLI / env → 'standalone' \| 'server' \| 'client' | **Phase 2** | `RoleProfile.resolve()` | R4-13 (3-role schema), R9-4 (fail-loud invalid role), MAIN-12 (wizard cancel → standalone fallback) | Architecture §8.3 Phase 2 explicitly: "Resolve `RoleProfile.role` (closed-list: 'server' / 'client' / 'standalone')" + "RoleResolutionError → CRITICAL log + fatal + `sys.exit(1)` (R9-4)". Direct match. |
| 11 | Theme load (`load_theme_qss()`) | 2779–2787 | UI theme stylesheet load after QApplication | **Phase 7 (sub-step)** in client / standalone; **server skips** | `compose_ui()` UI theme initialization sub-step | UI theme init (visual preservation per UI future §1.1 + §2.4) | Phase 7 = UI startup. Theme load is part of UI framework setup; requires QApplication (so after Step 7's sub-step). **Server skips entirely** (no PyQt). |
| 12 | Recovery check (`database.check_recovery_needed()`) | 2797–2857 | Detect "DB empty + backup present" → offer one-click restore via `_show_recovery_dialog()`; client mode skipped | **Phase 5** | `DatabaseEngine.recovery_flow_check()` (per Architecture §15.4) | F-005 4-layer recovery, recovery-before-initialize invariant, client mode skip | Architecture §8.6 Phase 5 server/standalone: "Recovery flow check (per §15.4): if DB empty + backup present → restore offer (UI in standalone; CLI prompt in server pre-deployment)". Direct match. **Caveat Q2 (recovery dialog UI dependency)**: see §29.5.2. |
| 13 | `_setup_database` | 2859–2861 | `database.initialize()` + `settings_db.insert_defaults()` + `status_db.insert_defaults()` (server / standalone only; client skipped) | **Phase 5** | `DatabaseEngine.start(database_config)` (per Database future) | R6-13 (init_error → 503), F-044 (atomic init state), F-002 (init failure visibility), client mode skip | Architecture §8.6 Phase 5 server/standalone: "Invoke `DatabaseEngine.start(database_config)` per Database future. On success: `InitState.set(None)`. On failure: `InitState.set('db init error: <redacted>')` → R6-13 → 503 on /health (server) or fatal (standalone)". Direct match. |
| 14 | Root window creation (`_RootWindow`) | 2863–2867 | `_app.root = _RootWindow()` (QMainWindow subclass with `closeEvent` minimize-to-tray override) | **Phase 7 (sub-step)** in client / standalone; **server skips** | `compose_ui()` root window construction sub-step | Batch 09 `_RootWindow.closeEvent` (minimize-to-tray correctness), MAIN-15 QTimer parent reference | Phase 7 = UI startup. RootWindow is the parent QMainWindow consumed by `_setup_ui` (Step 16) for MainWindow + by `check_queue` timer (Step 19) for MAIN-15 QTimer parent invariant. **Server skips entirely** (headless, no PyQt). |
| 15 | `_setup_services` | 2869–2879 | `event_bus.set_root()`, `notifier.set_root()`, `_set_dialog_root()`, `colors.set_settings_reader()` (DI), event subscriptions (AUDIT_LOG_FAILURE, MIDNIGHT_RESET_REQUESTED, …) | **Phase 4** (event_bus root in Eventing primitive) **+ Phase 6** (Application Services + notifier + colors DI + subscribers) | `EventingPrimitive.start()` (Phase 4) + `compose_application_services()` (Phase 6) + `NotificationDispatcher` port (per Services & Jobs §9) | F-01 main-thread marshaller (Phase 4), AUDIT_LOG_FAILURE / `audit_log.failure` subscriber registration (Phase 6 — per Manifest §4.1 split + Logging future §7.6), MIDNIGHT_RESET_REQUESTED main-thread invariant (Batch 03 / F-12) | Architecture §8.5 Phase 4: "Invoke `EventingPrimitive.start()` per Cross-Cutting Primitives §5. In client / standalone: main-thread marshaller wired to Qt event loop (per Cross-Cutting §5.5)". This includes `event_bus.set_root()` semantically. Architecture §8.7 Phase 6: Service composition includes notifier dispatch port + subscribers. Multi-phase mapping is necessary because current `_setup_services` mixes Phase 4 marshaller-binding with Phase 6 service construction. |
| 16 | `_setup_ui` | 2881–2893 | `_app.main_window = MainWindow(_app.root)` + `_set_view_details_callback(_app.main_window.show_detail)` | **Phase 7** | `compose_ui()` MainWindow construction | UI MainWindow construction, Server zero PyQt imports invariant | Architecture §8.8 Phase 7 client/standalone: "UI constructs and shows MainWindow". Direct match. **Server skips entirely**. |
| 17 | `_setup_background` | 2895–2900 | (a) tray init (all modes); (b) server / standalone: clock sanity check + scheduler init + scheduler start; (c) server: `launcher.start_rpc_server`; (d) client: `server_watchdog`, proxy_watchdog timer, `change_listener.start()` | **Phase 7 (tray, server_watchdog, EventStreamClient)** + **Phase 8 (scheduler, R5-5 clock check, RPC server)** | `TrayComponent` (Phase 7) + `SchedulerComponent` (Phase 8) + `CommunicationServerComponent` (Phase 7 server) + `EventStreamClient` (Phase 7 client; per Communication future §19) + `ServerWatchdogComponent` (Phase 7 client; compatibility shim per §24.4) | CR-04 wrap (fail one → fail all setup stages), R5-5 server clock sanity, F-001 scheduler init pattern, F-018 SIGINT bridge timer, change_listener startup (R3-1) | Multi-phase mapping. Per Architecture §8.8 Phase 7 server: "Invoke `CommunicationServer.start(...)`"; Phase 7 client: "Invoke `EventStreamClient.start()`"; Phase 7 server / standalone tray = UI surface (per Manifest §4.16 + UI future §22). Per Architecture §8.9 Phase 8: "R5-5 server clock sanity check" + "Invoke `SchedulerPort.start()`". Tray + EventStreamClient = Phase 7; scheduler + clock check = Phase 8. |
| 18 | First-run handler (`_handle_first_run()`) | 2902–2903 | Set FIRST_RUN flag in settings_db (client / standalone — server skips since pre-deployment configured) | **Phase 2** (first-run wizard trigger) **+ Phase 7** (UI flow invocation) | `FirstRunCoordinator` (per UI future §12 + Configuration future §12.6) | R3-4 first-run flow, MAIN-12 wizard cancel → standalone fallback, R4-13 role schema, MAIN-11 late-wizard restart workaround REMOVED in target (per Architecture §24.7 + Manifest §6 anti-pattern; replacement = Gateway pattern) | Architecture §8.3 Phase 2 explicitly: "If config missing → first-run wizard trigger (per §12)". UI invocation (when needed) = Phase 7. **MAIN-11 anti-pattern explicitly retired** in target architecture (Manifest §6 + Architecture §24.7). |
| 19 | check_queue timer (MAIN-15) | 2905–2924 | `QTimer(_app.root)` 1000ms tick → `_daily_reset()` + `_drain_queue()` + `_shutdown_requested` flag check | **Phase 8** for daily reset job-driven replacement; **Phase 7** residual UI client-side timer for drain_queue + shutdown_requested signal handling | `DailyResetJob` (Services & Jobs replaces current `main.py:1077–1196` per Architecture §8.9 + Services & Jobs §6.x) + `MainLoopTimerComponent` (Phase 7 client / standalone — drain UI queue + shutdown_requested check) | MAIN-15 (QTimer parent for Qt cleanup order), F-022 (backoff reset on new day), PERF-01 / F-015 (drain limit), CR-03 (bounded queue 1000), F-018 (SIGINT bridge timer pairing), Batch 03 / F-12 (MIDNIGHT_RESET_REQUESTED main-thread-only execution) | Architecture §8.9 Phase 8 explicitly: "Daily reset job (replaces current `main.py:1077-1196` orchestration; per Services & Jobs)". Drain queue + shutdown_requested handling = residual UI client-side concern (Phase 7); daily reset = scheduler job (Phase 8). |
| 20 | Signal handlers | 2926–2971 | `signal.signal(SIGINT, _request_shutdown)` + `signal.signal(SIGTERM, ...)` + `signal.signal(SIGBREAK, ...)` (Windows) + F-018 SIGINT bridge timer (500ms) | **Phase 0** | `SignalHandlerComponent` (Phase 0 process-entry infrastructure) | SIGINT/SIGTERM/SIGBREAK handler installation, F-018 SIGINT bridge timer (Python+Qt event-loop coordination), Batch 04 process-manager SIGTERM | Phase 0 = process entry. Signal handlers are foundational process-level infrastructure (parallel to atexit + module-stage excepthook + single-instance lock). **Caveat (acceptable reordering)**: current `main.py` installs signal handlers late (Step 20), but they can be safely installed any time before Phase 9 readiness. Architecture's Phase 0 placement is acceptable — bridge timer (F-018) requires QApplication so the bridge timer pairing component sub-step deferred to Phase 7. |
| 21 | Show + exec (`_app.root.show()` + `qt_app.exec()`) | 2993–2995 | Show root window + enter Qt event loop (client / standalone); server enters asyncio/uvicorn loop | **Phase 9** | `LifecycleHandle.mark_ready()` + UI MainWindow `.show()` + Qt event loop entered (client / standalone); server enters Communication's asyncio loop | Readiness=true, /health 200, F-044 atomic InitState read, all HealthChecks not UNHEALTHY | Architecture §8.10 Phase 9 explicitly: "Verify InitState.read() == (False, None). Run all registered HealthChecks; verify overall not UNHEALTHY. Set Lifecycle readiness=true. Logging's `HealthAssessor` reports OK. Server: HTTP `/health` returns 200; clients can connect. Client: UI ready to accept user actions. Standalone: UI ready". Direct match. |

#### 29.5.2 Crosswalk Caveats (decisions deferred to Component implementation)

**Q1 — QApplication creation timing (Step 7 ordering)**:
Current `main.py` creates `QApplication` at Step 7 (line 2562), BEFORE recovery check (Step 12, line 2797). This is because recovery uses a Qt dialog (`_show_recovery_dialog`). Future Architecture §8.8 Phase 7 ("Communication / UI startup") implies QApplication is created within `compose_ui()` in Phase 7. However, Phase 5 recovery (§8.6) precedes Phase 7. Resolution options for Component implementation:
- **(A)** QApplication creation deferred to Phase 7 sub-step; Phase 5 recovery in standalone uses non-Qt prompt (stderr / native CLI).
- **(B)** QApplication creation moved to a Phase 0 / Phase 1 sub-step (`UiFrameworkBootstrapComponent`) for client / standalone; Phase 5 standalone recovery uses Qt dialog.
- **(C)** Phase 5 standalone recovery deferred to a Phase 7 sub-step (recovery-on-first-run flow); Phase 5 only flags `recovery_pending=true`; Phase 7 shows dialog and triggers actual restore.

**Recommendation**: Option (B) — QApplication creation as Phase 1 sub-step (after minimal logging, before configuration / DB). This preserves current ordering semantics + allows Phase 5 recovery to keep its Qt dialog. Option (B) does NOT introduce a new top-level Phase; it adds a sub-step to Phase 1 for client / standalone (server skips).

**Q2 — Phase 5 recovery dialog dependency**:
Per Architecture §8.6: "Recovery flow check (per §15.4): if DB empty + backup present → restore offer (UI in standalone; CLI prompt in server pre-deployment)". For standalone "UI in standalone" means a Qt dialog — which requires QApplication (Q1). Current `main.py` resolves this by creating QApplication early (Step 7 before Step 12 recovery). The future architecture leaves this implicit. Resolution = same as Q1 above; recommended Option (B).

**Q3 — `_setup_services` cross-phase mapping**:
Current `_setup_services` (Step 15, lines 2869–2879) mixes operations that semantically belong to Phase 4 (Eventing main-thread marshaller binding via `event_bus.set_root()`) and Phase 6 (Application Services / NotificationDispatcher / event subscriber registration). The crosswalk maps Step 15 to **both** Phase 4 + Phase 6. For Component implementation, the split is:
- `event_bus.set_root()` / `_safe_dispatch` marshaller binding → Phase 4 (Eventing primitive `start()` per Cross-Cutting §5.5).
- `notifier.set_root()` / `colors.set_settings_reader()` / event subscriber registration → Phase 6 (Application Services composition per Architecture §8.7).

**Q4 — `_setup_background` multi-phase split**:
Current `_setup_background` (Step 17) wraps tray init + scheduler + RPC server (server) + client_watchdog + EventStreamClient (client) under CR-04 fail-one-fail-all. The crosswalk splits per future Phase boundary:
- Tray init → Phase 7 (UI surface; client / standalone / server-with-tray-opt-in).
- Scheduler init + start → Phase 8 (Jobs / scheduler).
- R5-5 server clock sanity check → Phase 8 (preceding scheduler start).
- `launcher.start_rpc_server` → Phase 7 (Communication startup; server only).
- client `server_watchdog` + EventStreamClient + `change_listener.start()` → Phase 7 (Communication client adapter).
- proxy_watchdog timer → REMOVED (anti-pattern: relates to retired `_RemoteModule`).

CR-04 invariant (fail-one-fail-all) is preserved: in future, `LifecycleHandle.start()` topological order rolls back any partial start on Component failure (per §28).

**Q5 — Step 19 (check_queue timer) split**:
Current check_queue timer aggregates 3 concerns: (a) daily reset orchestration, (b) drain UI queue, (c) shutdown_requested flag check. Future split per Architecture §8.9:
- (a) Daily reset → `DailyResetJob` (Services & Jobs scheduler-driven, Phase 8). Replaces current `main.py:1077–1196` orchestration entirely per Architecture §8.9 quote.
- (b) Drain UI queue → residual UI client / standalone main-loop timer (Phase 7 sub-step or Phase 8 component); preserves PERF-01 / F-015 drain limit + CR-03 bounded queue.
- (c) Shutdown_requested flag check → `SignalHandlerComponent` (Phase 0) consumes via shared atomic flag; main-loop timer reads + dispatches. F-018 bridge timer pairing.

#### 29.5.3 Acceptance for crosswalk

- [ ] Per row: target Phase + Component + invariants documented.
- [ ] No current main.py step is silently dropped — Step 4 (`_EARLY_INSTALL_OUTCOME`) explicitly REMOVED with anti-pattern reasoning + replacement (Gateway pattern).
- [ ] Multi-phase mappings (Steps 15, 17, 19) explicitly justified.
- [ ] Caveats Q1–Q5 documented with resolution recommendations.
- [ ] Current line ranges match `current/02_main_entry_point.md` §3 (single source of truth for current behavior).
- [ ] Future Phase ↔ Component map matches Architecture §8 + §28 LifecycleComponent topology.
- [ ] Static check (added in §30 forbidden patterns): `grep -r "_EARLY_INSTALL_OUTCOME\|TRADEM_LATE_WIZARD_RESTART_ENV" lifecycle/` returns zero matches outside `lifecycle/compatibility/` (per §29.6 step 30 + §24.1 + §24.7 removal gates).

#### 29.5.4 Reverse-mapping check (Phase → Steps)

For implementation completeness, reverse direction:

| Future Phase | Source main.py Steps | Notes |
|---|---|---|
| Phase 0 (Process entry / environment guard) | Steps 1, 6, 20 | + Q1 sub-step (QApplication creation if Option B chosen) for client / standalone |
| Phase 1 (Minimal logging) | Step 2 | + Q1 sub-step (UI framework bootstrap if Option B chosen) for client / standalone |
| Phase 2 (Configuration / RoleProfile / Secrets) | Steps 9, 10, 18 (first-run trigger side) | |
| Phase 3 (Full Logging / Diagnostics) | Steps 3, 5, 8 | |
| Phase 4 (Cross-cutting primitives) | Step 15 (event_bus.set_root portion) | |
| Phase 5 (Role-specific infrastructure) | Steps 12, 13 | |
| Phase 6 (Services / Application composition) | Step 15 (notifier / colors / subscribers portion) | |
| Phase 7 (Communication / UI startup) | Steps 7, 11, 14, 16, 17 (tray + RPC server + EventStreamClient + change_listener), 18 (UI flow side) | |
| Phase 8 (Jobs / scheduler / background loops) | Steps 17 (scheduler + R5-5 clock check), 19 (DailyResetJob portion) | |
| Phase 9 (Readiness TRUE) | Step 21 | |
| REMOVED (anti-pattern retired) | Step 4 (`_EARLY_INSTALL_OUTCOME` / `_RemoteModule` related) | |

**All 21 main.py steps accounted for**: 20 mapped + 1 REMOVED-with-reasoning. No silent drops.

---

## 30. Forbidden Implementation Patterns

> **Cross-references**: architecture §29 + Manifest §6 anti-patterns + per-section Forbidden subsections. Consolidated reference for CI rules.

### 30.1 Architectural anti-patterns

- ❌ Monolithic `main.py` regrowth (file size > 800 lines).
- ❌ `_app` module-level globals.
- ❌ Service locator pattern.
- ❌ Magic auto-wiring DI framework.
- ❌ `globals()[...] = ...` mutation.

### 30.2 Cross-layer boundary violations

- ❌ Server importing UI / PyQt.
- ❌ Client starting Database.
- ❌ Standalone UI → DB direct.
- ❌ Lifecycle writing SQL.
- ❌ Lifecycle calling BL.
- ❌ Lifecycle defining HTTP routes.
- ❌ Lifecycle implementing logging / redaction / sinks.
- ❌ Lifecycle implementing retry / event bus.
- ❌ Lifecycle owning job definitions.
- ❌ Lifecycle reading raw config / secrets.

### 30.3 Legacy / compatibility violations

- ❌ `_RemoteModule` outside `compatibility/`.
- ❌ `sys.modules['modules.X']` mutation outside `compatibility/`.
- ❌ Daemon-thread uvicorn inside desktop UI process.
- ❌ Scheduler importing tray / UI / rpc_app.
- ❌ Client-side daily reset QTimer.
- ❌ MAIN-11 `TRADEM_LATE_WIZARD_RESTART_ENV` env var presence check in target.
- ❌ Compatibility shim without removal gate.
- ❌ New code depending on a shim.

### 30.4 Readiness / shutdown violations

- ❌ Protected endpoints not readiness-gated.
- ❌ Communication route handler maintaining its own readiness flag.
- ❌ Mutating endpoint proceeding before Phase 9.
- ❌ SSE stream accepting subscriptions before Phase 9.
- ❌ Shutdown before worker drain.
- ❌ DB close before Communication drain.
- ❌ Logs flushed before other shutdown work.
- ❌ `QThread.terminate()`.
- ❌ `os._exit()` from normal shutdown.
- ❌ Out-of-order shutdown.

### 30.5 Boot / role violations

- ❌ Wrong components starting in wrong role.
- ❌ Role logic scattered outside composition roots.
- ❌ Phase invoked out of order.
- ❌ Reading ready=true before Phase 9.

### 30.6 Acceptance for forbidden patterns

- [ ] Each entry mapped to a CI rule (§27).
- [ ] Each entry has at least one test demonstrating the rule fires.
- [ ] Each entry's rationale traceable to architecture / current/ historical lessons.

---

## 31. Decisions Made in This Blueprint

| Decision | Choice | Why | Risk | Acceptance test |
|----------|--------|-----|------|------------------|
| **Package layout** | `Code/lifecycle/` package with 11 sub-packages (entrypoints / composition / phases / shutdown / locks / startup / compatibility / health / packaging / observability) | Maps to architecture §28 + §31.11; clear single-owner per package | Initial complexity | §4.9 acceptance |
| **LifecycleComponent** | Protocol with `start_dependencies` + `role_applicability` + `health_contribution` | Replaces `_app` globals + manual ordering; preserves all current invariants | Component contract proliferation | §5.11 acceptance |
| **LifecycleHandle** | Single class with private state replacing all `_app.X` globals | Architecture Rules §7.1 compliance; encapsulation; idempotent start/stop | Test mocking complexity | §6.7 acceptance |
| **ComponentRegistry** | Closed-list registry with topological sort + cycle detection + role filtering | Explicit; no magic; debugger-friendly | Registration verbosity | §7.12 acceptance |
| **compose_server / compose_client / compose_standalone** | Three explicit composition functions; constructor injection | Architecture §28.8 explicit composition; per-role import-graph CI checks | Code duplication across compose_* | §8.7 acceptance |
| **Boot phases** | 10 declarative phases (§9) | Architecture §8; deterministic order; per-phase failure handling | Phase ordering rigid | §9.12 acceptance |
| **Readiness gate** | Single source `ReadinessGate` consumed by Communication route handlers via `ReadinessGateView` | Architecture §21.3.1 amendment; protected endpoints 503 NOT_READY before Phase 9 | Communication-side route handler discipline | §10.14 acceptance |
| **Startup rollback** | `StartupRollback` orchestrator + `_started_components` stack | CR-04 wrap-stages preserved; partial-init cleanup | Rollback complexity | §11.11 acceptance |
| **Shutdown coordinator** | `ShutdownCoordinator` invokes reverse-order with bounded drain per `DrainPolicy` | Architecture §22 + Manifest §5 graceful shutdown; G-10 + R5-6 + SRV-08 + LCH-02 + F-046 + TRY-01 + MAIN-13 preserved | Per-component timeout tuning | §12.19 acceptance |
| **Signal handling** | `SignalHandler` registers SIGINT/SIGTERM/SIGBREAK; F-018 bridge in client/standalone; sets flag (no direct quit) | F-018 + Batch 04 + tripwire preserved | Qt signal-delivery on Windows | §13.9 acceptance |
| **Locks** | `WindowsMsvcrtLock` concrete + cross-platform Protocol; `ServerPidLock` separate; `ShowSignalIpc` for second-instance | F-06 + MAIN-04 + MAIN-13 + MAIN-01 preserved | Cross-platform open §32 | §14.11 acceptance |
| **First-run** | `FirstRunCoordinator` invokes UI's wizard at Phase 2 if config missing; UI presents; Configuration persists; Communication handles pairing | Architecture §12 + MAIN-12 fallback preserved; MAIN-11 retired via Gateway pattern | UI-side wizard contract | §15.14 acceptance |
| **Database lifecycle** | Server / standalone only; DatabaseEngine.start at Phase 5; recovery-before-init; close after workers drain (G-10) | R6-13 + Recovery-before-init + G-10 preserved | Standalone DB unavailable fatal | §16.10 acceptance |
| **Services / jobs** | ServicesComponent at Phase 6; SchedulerComponent at Phase 8; daily reset moved to Services & Jobs | Architecture §17 + §20.6; current main.py daily reset retired | Services & Jobs migration dependency | §17.9 acceptance |
| **Communication** | Server runs as separate process; client constructs ApiClient + EventStreamClient; legacy /rpc + /changes gated | Architecture §9.4 + §18 + §24 | Daemon-thread shim retirement timing | §18.10 acceptance |
| **UI lifecycle** | Client / standalone only; UI compose after Gateway ready; TRY-01 + MAIN-10 + F-021 + M-20 preserved at shutdown | Architecture §19 | UI implementation dependency | §19.12 acceptance |
| **Logging lifecycle** | Two-stage bootstrap (minimal Phase 1 + full Phase 3); Logging owns semantics; Lifecycle invokes | Logging future §17.4 + R9-4 + F-002/F-003 + F-044 + HOOK-INV-NN preserved | Logging implementation dependency | §20.10 acceptance |
| **Eventing / Reliability lifecycle** | Cross-Cutting Primitives owns; Lifecycle invokes bootstrap at Phase 4 | Cross-Cutting §5–§17; main-thread marshaller per role | Cross-Cutting implementation dependency | §21.7 acceptance |
| **Compatibility shims** | All shims confined to `lifecycle/compatibility/`; removal-gate-check CI; per-shim removal condition | Architecture §24; no permanent dual architecture | Removal-gate timing per shim | §22.10 acceptance |
| **Packaging / process model** | Server independent process (Windows Service / console / supervised); per-role entrypoints; frozen build path resolution via Configuration | Architecture §25; F-008 frozen-build path safety preserved | Final packaging open §32 | §23.12 acceptance |
| **Static checks** | 30+ forbidden patterns + module size + import-linter + per-role smoke + readiness gate consumption check | Architecture §29 + §27.1 | CI scope grows | §27.8 acceptance |
| **Migration sequence** | 36-step ordered migration with `compatibility/` shims + per-step CI gates + backward-compat preservation | Architecture §3.5 + §32.6 | Step ordering must be respected | §29.4 acceptance |

---

## 32. Remaining Open Questions

> **Cross-references**: architecture §31 + spec §32. Only genuinely unresolved questions.

### 32.1 Windows Service vs console server packaging

**Why not decidable now**: §23.5 lists three options. Operator preferences + deployment infrastructure unknown.

**What resolves**: operations / IT preference.

**Blocks coding?**: NO — `compose_server()` is process-shape-agnostic.

**Owner**: Operations + Lifecycle.

### 32.2 Optional server operational tray / status UI

**Why not decidable now**: §9.5 leaves optional. Operator preference unknown.

**What resolves**: operator feedback.

**Blocks coding?**: NO — server core boots without tray.

**Owner**: Operations + UI.

### 32.3 Exact shutdown timeout values

**Why not decidable now**: §12.14 provides defaults; optimal values depend on production data volume + network conditions.

**What resolves**: production telemetry.

**Blocks coding?**: NO — defaults acceptable initial; configurable.

**Owner**: Operations + Lifecycle.

### 32.4 Process supervisor expectations

**Why not decidable now**: §23.9 generic; specific supervisor (NSSM / supervisord / systemd) chosen per §32.1.

**What resolves**: operations decision per §32.1.

**Blocks coding?**: NO.

**Owner**: Operations.

### 32.5 Role-change restart policy

**Why not decidable now**: §15.9 specifies clean restart. Whether to support in-process role transition is open.

**What resolves**: UX feedback + complexity assessment.

**Blocks coding?**: NO — clean restart acceptable initial.

**Owner**: UI + Lifecycle.

### 32.6 Standalone long-term vs migration-only

**Why not decidable now**: standalone uses same boundary contracts. Permanent vs migration-only is open.

**What resolves**: deployment strategy.

**Blocks coding?**: NO — `compose_standalone()` is functional.

**Owner**: Product + Operations.

### 32.7 PostgreSQL packaging

**Why not decidable now**: per Database future, PostgreSQL provisioning open.

**What resolves**: deployment / IT decision per Database future.

**Blocks coding?**: NO — Lifecycle is DB-agnostic.

**Owner**: Database + Operations.

### 32.8 DR drill final executor — RESOLVED by Batch 16

**Resolution (Manifest §4.14 — confirmed by Batch 16)**: DR drill **execution / orchestration / scheduling integration / result classification** is owned by **Services & Jobs / MaintenanceService**. Lifecycle owns ONLY wiring/start/stop of scheduled maintenance jobs + Task Scheduler entry registration. Database owns backup/restore/checkpoint verification primitives (consumed by MaintenanceService). Configuration owns DR drill settings/schedule. Logging owns reporting only. Standalone Task Scheduler entry-point script may invoke MaintenanceService directly as legitimate process boundary.

**Blocks coding?**: NO — owner confirmed.

### 32.9 External updater / auto-start

**Why not decidable now**: per Manifest §4.4 split, OS startup integration is Lifecycle's. Auto-update mechanism open.

**What resolves**: deployment / update strategy.

**Blocks coding?**: NO — auto-start preference toggle implementable; updater separate concern.

**Owner**: Operations + Lifecycle.

### 32.10 Cross-platform single-instance lock

**Why not decidable now**: §14.9 + LCH-LIM-02 — current `msvcrt.locking` Windows-only.

**What resolves**: cross-platform support timeline.

**Blocks coding?**: NO — Windows-only acceptable initial.

**Owner**: Lifecycle + Operations.

### 32.11 Cross-platform support timeline

**Why not decidable now**: project currently Windows-only; macOS / Linux involves Lifecycle (lock primitive, fatal handler, atexit / signal differences), packaging, OS startup.

**What resolves**: product strategy decision.

**Blocks coding?**: NO — Windows-first; abstraction Protocols allow future cross-platform.

**Owner**: Product + Lifecycle.

### 32.12 In-process retry of failed phase

**Why not decidable now**: architecture §31.12 hints at `Lifecycle.retry_phase(5)`. Whether to support is open.

**What resolves**: operations preference.

**Blocks coding?**: NO — full process restart acceptable initial.

**Owner**: Operations + Lifecycle.

---

## 33. Review Notes Before Coding

### 33.1 Lifecycle wires; it does not decide business

No BL rules, DB logic, Communication routes, UI rendering, or Logging semantics.

### 33.2 Server is headless

No PyQt / tray / MainWindow dependency for server correctness.

### 33.3 Client never starts Database

No DB credentials, no PostgreSQL connection, no scheduler jobs.

### 33.4 Standalone keeps boundaries

Same Gateway / Services contracts; no UI → DB shortcut.

### 33.5 Readiness is honest

No protected endpoint before Phase 9. Per §21.3.1 readiness gate.

### 33.6 Shutdown is ordered

Stop accepting work, stop jobs, drain workers, close DB, flush logs LAST.

### 33.7 Compatibility shims are temporary

`_RemoteModule`, legacy `/rpc`, `/changes`, daemon-thread uvicorn, tray-coupled scheduler, MAIN-11 — all need removal gates. No new code may depend on shims.

### 33.8 No magic DI

Explicit role-specific composition functions only.

### 33.9 No `_app` globals

All previous `_app.X` encapsulated as `LifecycleHandle` private state.

### 33.10 Markers respect Manifest §8

`LCH-NN` namespace for Lifecycle-only markers. Cross-layer concerns cite Manifest entries.

### 33.11 Acceptance for review notes

- [ ] All review notes (§33.1–§33.10) read by implementation team before any code lands.
- [ ] Review notes referenced in PR templates / code review checklists.

---

## 34. Closure

### 34.1 Status

This Lifecycle Implementation Blueprint is **ready for review**.

### 34.2 What this blueprint produced

- Concrete package layout under `Code/lifecycle/` with 11 sub-packages.
- Concrete Protocol shapes for `LifecycleComponent`, `LifecycleHandle`, `ComponentRegistry`, `ReadinessGate`, `ReadinessGateView`, `ShutdownCoordinator`, `SignalHandler`, `SingleInstanceLock`, `FirstRunCoordinator`, `FatalHandler`, `OsStartupIntegration`, `RecoveryBeforeInit`.
- Three explicit composition functions: `compose_server()`, `compose_client()`, `compose_standalone()` (§8).
- 10 declarative boot phase blueprints (§9) preserving all current invariants.
- Readiness gate blueprint (§10) — single source for Communication route handlers; protected endpoints 503 NOT_READY before Phase 9 per architecture §21.3.1.
- Startup failure / rollback orchestrator (§11).
- Shutdown coordinator with bounded drain + reverse order + `QThread.terminate()` forbidden (§12).
- Signal handling with F-018 bridge in client / standalone (§13).
- Single-instance locks with MAIN-04 stale takeover + MAIN-13 atexit + MAIN-01 fallback (§14).
- First-run coordinator + role change policy (§15).
- Per-layer lifecycle adapters (Database §16, Services §17, Communication §18, UI §19, Logging §20, Eventing/Reliability §21).
- Compatibility shim lifecycle with removal gates (§22).
- Packaging requirements (§23) and OS startup integration (§24).
- Recovery-before-init coordinator (§25).
- Observability event taxonomy (§26).
- 30+ static / CI enforcement rules (§27).
- Per-guarantee testing matrix (§28).
- 36-step migration sequencing (§29).
- Forbidden patterns (§30).
- 22 explicit decisions made (§31) + 12 open questions (§32).

### 34.3 What is ready for coding after approval

After explicit user approval, the implementation team may immediately start Steps 0-25 (per §29.2):
- Step 0: static check baseline.
- Step 1-5: package skeleton + Protocols + dataclasses.
- Step 6: phase runner shape.
- Step 7-22: per-component implementation (locks → minimal logging → configuration → full logging → eventing/reliability → database → recovery → services → communication → UI → scheduler → readiness gate → shutdown coordinator → signal handler → first-run coordinator → recovery-before-init).
- Step 23-25: three composition functions.

Steps 26-36 require cross-layer wiring + production telemetry.

### 34.4 What still needs approval before coding

- **This blueprint** (this approval).
- **§32 open questions** resolved per separate cycles (do NOT block first 25 steps):
  - §32.1 Windows Service vs console packaging.
  - §32.2 Optional server operational tray UI.
  - §32.3 Exact shutdown timeouts (defaults acceptable).
  - §32.4 Process supervisor expectations.
  - §32.5 Role-change restart policy.
  - §32.6 Standalone long-term vs migration.
  - §32.7 PostgreSQL packaging (Database future concern).
  - §32.8 DR drill final executor (Manifest §4.14).
  - §32.9 External updater / auto-start.
  - §32.10 Cross-platform single-instance lock.
  - §32.11 Cross-platform support timeline.
  - §32.12 In-process phase retry.

### 34.5 What depends on packaging / product decisions

- Final Windows Service vs console: §32.1.
- Optional server operational UI: §32.2.
- Cross-platform timeline: §32.10 + §32.11.
- DR drill executor: §32.8.

### 34.6 Lifecycle local coding can start after approval?

**YES** — Steps 0-25 are independent of other layers' implementation timing (only consume their bootstrap contracts which are already approved in their respective futures).

Steps 26-36 require cross-layer wiring; can land incrementally as those layers' implementation progresses.

### 34.7 What must be verified before first coding step

Before Step 0:
- [ ] User explicit approval of this blueprint via the chat interface.
- [ ] Architecture file (`00_lifecycle_future_architecture.md`) approval still valid (incl. §21.3.1 readiness gate amendment).
- [ ] Manifest §4.4 + §4.13 + §4.14 + §4.15 + §4.16 + §5 + §6 + §8 still applicable.
- [ ] Cross-Cutting Primitives + Database + Configuration + BL + Services & Jobs + Communication + UI + Logging futures still applicable.

### 34.8 الخاتمَة الرَسمية

> **هذا الملف يَحوِّل approved Lifecycle Future Architecture إلى implementation blueprint قابِل للتَنفيذ بِخُطُوات صَغيرَة وقابِلَة للقِياس مع الحِفاظ المُطلَق على الـ 50+ load-bearing lifecycle invariants.**
>
> **هو ليس code. ليس tests. ليس launch script. ليس Windows service. ليس Database / Communication / UI / Services / Logging / Configuration / BL internals.**
>
> **بَعد اعتِمادك، يَجوز بَدء Step 0 (static check baseline) ثُمَّ Steps 1–25 محلياً، ثُمَّ Steps 26–36 بالتَنسيق مع Services & Jobs / Communication / UI / Logging implementation.**
>
> **SERVER IS HEADLESS BY DEFAULT: لا PyQt / tray / MainWindow / QMessageBox للـ server correctness (§19).**
>
> **CLIENT NEVER STARTS DATABASE: لا DB credentials، لا scheduler jobs، لا Application Services تُغَيِّر state (§16 + §17).**
>
> **STANDALONE KEEPS BOUNDARIES: نَفس service contracts في process واحد؛ لا UI → DB shortcut (§8.3).**
>
> **NO DAEMON-THREAD UVICORN INSIDE DESKTOP UI: server يَعمَل كـ independent process (§22.1 + §23.5).**
>
> **NO `_RemoteModule` / sys.modules MUTATION: Gateway pattern eliminates need (§22.1).**
>
> **NO TRAY-COUPLED SCHEDULER: scheduler emits typed events; UI tray subscribes (§22.5).**
>
> **READINESS IS HONEST: /health returns 503 STARTING حتى Phase 9 complete (§10).**
>
> **PROTECTED ENDPOINTS READINESS-GATED: cases CRUD, import, export, jobs, notification cycle, settings mutation, files, history, statuses, dead-letter, pairing, /rpc, SSE — all return 503 NOT_READY قَبل Phase 9 (§10.7).**
>
> **SHUTDOWN IS ORDERED: stop accepting work → stop jobs → drain workers → close DB → flush logs LAST (§12).**
>
> **COMPATIBILITY SHIMS HAVE REMOVAL GATES: لا permanent dual architecture (§22).**
>
> **NO MAGIC DI: explicit `compose_server()` / `compose_client()` / `compose_standalone()` فَقَط (§8 + §31).**

**هذا الملف لا يَفتَح implementation. يَنتَظِر اعتِماد المُستَخدِم الصَريح قَبل بَدء Step 0.**

---

## Batch 9 — Lifecycle Crosswalk + SYSTEM Identity Cleanup Resolution Notes

**Status**: Resolved by Batch 9 on 2026-05-06.

**Files modified**:
- `layers/07_lifecycle/future/01_lifecycle_implementation_blueprint.md` — §29.5 Crosswalk added (~21-row table + Q1–Q5 caveats + reverse-mapping check + §29.5.3 acceptance) + this Resolution Notes section.
- `layers/07_lifecycle/future/00_lifecycle_future_architecture.md` — §8.13 cross-reference pointer added.
- `layers/00_cross_reference_audit.md` — Batch 9 status section added.
- `audit/batch_9_closure.md` — closure report.

**Findings addressed**:

### F-031 — Lifecycle 21-step → 10-phase crosswalk missing

**Problem**: Architecture §8 declared 10 phases (Phase 0 → Phase 9); Blueprint §29.2 listed a 36-step migration order (phase→component); but neither contained a row-by-row crosswalk from the current 21-step `main.py` boot sequence (per `current/02_main_entry_point.md` §3) to the future Phase model. An implementer reading the future docs could not prove that each load-bearing current step (MAIN-04 single-instance lock acquisition before role detection, F-005 recovery before initialize, R6-13 init_error visibility, F-044 atomic init state, MAIN-13 atexit on every exit path, F-022 daily reset backoff, etc.) landed in the correct future Phase.

**Resolution**: New Blueprint §29.5 contains:
- §29.5.1 — 21-row crosswalk table mapping each `main.py` step (with `Code/main.py` line range from current/02 §3) → target Phase + target Component + preserved invariants + reasoning.
- §29.5.2 — Q1–Q5 caveats documenting decisions deferred to Component implementation (QApplication timing, Phase 5 recovery dialog dependency, multi-phase mappings for `_setup_services` / `_setup_background` / `check_queue` timer).
- §29.5.3 — Acceptance criteria for the crosswalk.
- §29.5.4 — Reverse-mapping check (Phase → Source main.py Steps).
- Step 4 (`_EARLY_INSTALL_OUTCOME` / `_RemoteModule` proxy install reporting) explicitly REMOVED with anti-pattern reasoning + replacement (Gateway pattern per UI future §10.5 + Communication future §10).
- Static check added: `grep -r "_EARLY_INSTALL_OUTCOME\|TRADEM_LATE_WIZARD_RESTART_ENV" lifecycle/` returns zero matches outside `lifecycle/compatibility/`.
- Architecture §8.13 added pointer to Blueprint §29.5 for cross-reference discipline.

**Why crosswalk lives in Blueprint, not Architecture**: per-step mapping is implementation-level migration sequencing (Component-level decisions about when each current code block lands in the future Phase model). Architecture §8 stays at the Phase level; Blueprint §29.5 details the migration translation. This separation matches the "Architecture: contracts; Blueprint: implementation sequencing" discipline.

### SYSTEM-identity construction follow-up (Batches 7 + 8 + 10 + 12)

**Problem**: Batches 7 (Configuration), 8 (Services), 10 (Communication + UI + Services arch), and 12 (Services audit_ctx migration completion) each documented "Lifecycle Blueprint SYSTEM-identity construction code paths" as a remaining follow-up. The follow-up tracked since Batch 7 was: "Lifecycle Blueprint SYSTEM `IdentityContext` construction for scheduler / boot / DR-drill jobs should be made explicit + CI-checkable" (per Batch 2 Resolution Notes).

**Investigation result (Batch 9 broader grep)**:
- `grep -n "IdentityContext\(" layers/07_lifecycle/future/*.md` → **zero matches** (no concrete IdentityContext constructor calls in Lifecycle future).
- `grep -n "actor='SYSTEM'\|user='SYSTEM'\|SYSTEM_CONTEXT" layers/07_lifecycle/future/*.md` → **zero matches**.
- `grep -n "IdentityContext factory" layers/07_lifecycle/future/*.md` → matches in Architecture line 2208 + Blueprint line 342 (DI / forbidden-imports references).

**Conclusion**: Lifecycle future does NOT construct `IdentityContext` directly. Per Architecture §3.11 + Blueprint §3.11 forbidden-imports rule: "Lifecycle code MUST NOT call `getpass.getuser()` directly except via IdentityContext factory" — Lifecycle delegates SYSTEM-identity construction to Configuration & Identity's factory pattern (per Configuration future §6.4.3 + §7.4 — `IdentityContextProvider` Protocol).

**Resolution**: this Resolution Notes section serves as the explicit acknowledgment + canonical reference. Lifecycle's SYSTEM-identity discipline is:

1. **Lifecycle does NOT construct `IdentityContext` directly.** Static check (per Blueprint §3.11 + §30): zero `IdentityContext(actor=...)` / `IdentityContext(user=...)` / `IdentityContext.SYSTEM(...)` constructor calls in `lifecycle/*.py` — the IdentityContext factory is owned by Configuration & Identity (per Manifest §4.12 + Configuration §6.4.3).

2. **Lifecycle invokes IdentityContext factory** for SYSTEM jobs (scheduler-driven, boot-driven, maintenance, DR-drill):
   - Phase 4 + Phase 6 + Phase 8 components that need a SYSTEM IdentityContext receive an `identity_context_factory: Callable[..., IdentityContext]` via DI from Configuration's `IdentityContextProvider` (per Configuration future §7.4).
   - For each SYSTEM job invocation, the factory is called with canonical fields per Configuration future §6.4.3:
     - `actor='SYSTEM'`
     - `actor_kind=ActorKind.SCHEDULER` (for scheduler-triggered jobs) OR `ActorKind.SYSTEM` (for boot-driven) OR `ActorKind.MAINTENANCE` (for maintenance / DR-drill jobs)
     - `ip=None` (SYSTEM jobs have no client IP)
     - `scope=system_scope` (NOT `None` — `scope` is required per Configuration §6.4.1)
     - `request_id=f'system:{job_name}:{run_id}'` (deterministic per Configuration §6.4.1 notes)
     - `correlation_id=f'system:{job_name}:{run_id}'` (equals request_id at SYSTEM boundary)
     - `source=IdentitySource.scheduler` (or `IdentitySource.system` / `IdentitySource.maintenance` per job)

3. **Lifecycle composition functions pass `identity_context_factory` to consumers**: per Blueprint §8.5 ("Construction order within `compose_*()`"), each `compose_*()` function injects `identity_context_factory` into:
   - `SchedulerComponent` (Phase 8) — for scheduler-driven SYSTEM jobs.
   - `compose_ui()` (Phase 7 client / standalone) — UI passes the factory through to its IdentityContext-construction sites (per UI future §10.5).
   - `MaintenanceServiceComponent` (Phase 6 / Phase 8) — for maintenance / DR-drill jobs.

4. **Forbidden patterns** (CI-enforced via Blueprint §30 / §3.11):
   - ❌ `IdentityContext(user=...)` — canonical field is `actor` per Configuration §6.4.1 / Batch 7.
   - ❌ `IdentityContext(actor='SYSTEM', ...)` direct construction in Lifecycle code — must go through factory.
   - ❌ `getpass.getuser()` in `lifecycle/*.py` — except inside the IdentityContext factory adapter.
   - ❌ `ContextSource.X` enum (legacy name) — canonical is `IdentitySource.x` per Configuration §6.4.1 / Batch 7 + Batch 10.
   - ❌ `IdentityContext` ContextVar reads in Lifecycle runtime path — explicit factory invocation only.

5. **CI grep checks** (cross-reference Blueprint §30 + §29.6):
   - `grep -rn "IdentityContext(" layers/07_lifecycle/future/` → zero active constructor calls (verified Batch 9: zero matches in lifecycle/future).
   - `grep -rn "actor='SYSTEM'\|user='SYSTEM'\|SYSTEM_CONTEXT" layers/07_lifecycle/future/` → zero active hardcoded SYSTEM constructions (verified Batch 9: zero matches).
   - `grep -rn "ContextSource\." layers/07_lifecycle/future/` → zero matches (verified Batch 9: zero matches; the canonical `IdentitySource` enum is referenced via Configuration future without local re-declaration).

**Verification (Batch 9 broader greps run after Crosswalk addition)**:
- `grep -n "IdentityContext(\|IdentityContext\.SYSTEM\|user='SYSTEM'\|actor='SYSTEM'\|ContextSource\." layers/07_lifecycle/future/*.md` → zero active matches; only documentation references to "IdentityContext factory" + this Resolution Notes block.
- `grep -n "main\.py step\|Step [0-9]\+ \|Steps [0-9]" layers/07_lifecycle/future/*.md` → matches in Blueprint §29.5 crosswalk + reverse-mapping check (canonical crosswalk content).
- `grep -n "F-031" layers/07_lifecycle/future/*.md` → matches in Architecture §8.13 + Blueprint §29.5 + this Resolution Notes block.

**Cross-layer alignment status post Batch 9**:
- Configuration §6.4.1 + §6.4.3 ✅ canonical owner (unchanged).
- Database §12.1.8 ✅ canonical receiver (unchanged).
- Communication arch + blueprint ✅ canonical (Batch 10 + Final Cleanup).
- UI arch + blueprint ✅ canonical (Batch 10 + extensions).
- Services arch + blueprint ✅ canonical (Batch 10 + Batch 12).
- Logging arch + blueprint ✅ canonical (Batch 11).
- **Lifecycle arch + blueprint ✅ canonical post-Batch 9** (no IdentityContext construction; factory delegation explicit; F-031 crosswalk present).

**Three Original Blocking Findings (audit_summary §B1–§B3) status**:
- **B1 — F-031 Lifecycle Crosswalk Missing** ✅ **CLOSED (this Batch 9)**.
- **B2 — NEW-001 IdentityContext Field Drift** ✅ CLOSED (Batches 10 + Final Cleanup + Batch 12).
- **B3 — F-006 Logging Audit Event Drift** ✅ CLOSED (Batch 11).

**Verdict**: with Batch 9 closure, all three blocking findings are resolved. `future/` is now ready for AI implementation per `audit_summary.md` §1 conditions. 🟢 GREEN achievable.

---

**End of Batch 9 — Lifecycle Crosswalk + SYSTEM Identity Cleanup Resolution Notes.**

---

**End of Lifecycle Implementation Blueprint (§34).**









