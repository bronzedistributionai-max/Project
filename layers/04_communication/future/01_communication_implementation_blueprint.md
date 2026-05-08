# 01 — Communication Implementation Blueprint

> **هذا الملف ليس code، ليس tests، ليس routes، ليس schemas، ليس client implementation، ليس SSE handlers، ليس middleware code.**
> هو **الخُطّة النِهائية قَبل بَدء الـ coding**: يُتَرجِم Communication Future Architecture المُعتَمَدَة إلى قَرارات implementation مَلموسَة يَتبَعها الـ coder بدون اختِراع client/server architecture أَثناء الـ coding.

---

## 1. Purpose

`00_communication_future_architecture.md` اعتُمِدَ مع 43 قَرار معماري نِهائي (per Closure §30.2) + correction صَريح لِـ ContextVars / IdentityContext direction.

`00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md` مُعتَمَد مع contracts كامِلَة لِـ Eventing + Reliability primitives.

`05_services_and_jobs/future/00 + 01` مُعتَمَدان مع Application Services boundary + 10 conceptual services + scoped purge correction.

`06_configuration_and_identity/future/00 + 01` مُعتَمَدان مع typed CommunicationConfig + RoleProfile + SecretProvider + IdentityContext frozen DTO.

`02_database/future/00 + 01` مُعتَمَدان مع Repository contracts + transaction primitives + change_log persistence ownership.

`03_business_logic/future/00 + 01` مُعتَمَدان مع pure deterministic BL + zero state.

هذا الملف يَحسِم **implementation decisions** لكي:
1. يَعرِف الـ coder بالضَبط أَيّ modules / packages تَنشأ تَحت `communication/`.
2. يَعرِف بالضَبط كَيف يُكَوَّن server app factory + middleware chain.
3. يَعرِف بالضَبط كَيف تُنَظَّم routes + Pydantic schemas + OpenAPI.
4. يَعرِف بالضَبط كَيف تَعمَل typed ApiClient + cert pinning + retry.
5. يَعرِف بالضَبط كَيف تَعمَل SSE event stream + reconnect + replay.
6. يَعرِف بالضَبط كَيف تُعزَل legacy `/rpc` + `_RemoteModule` + `/changes` تَحت removal gates.
7. يَعرِف بالضَبط كَيف يَنبَني IdentityContext + يُمَرَّر explicit + ContextVars migration-only.
8. يَعرِف بالضَبط كَيف تُسْتَهلَك Eventing + Reliability + Application Services + Configuration + Database contracts.
9. يَعرِف بالضَبط أَيّ tests + static checks مَطلوبَة قَبل اعتِماد كل خُطوَة.

**ما لا يَفعَله هذا الملف**:
- ❌ لا يَكتُب Python code.
- ❌ لا يَكتُب tests.
- ❌ لا يُنفِّذ HTTP routes.
- ❌ لا يُنفِّذ Pydantic schemas.
- ❌ لا يُنفِّذ ApiClient.
- ❌ لا يُنفِّذ SSE handlers.
- ❌ لا يُنفِّذ middleware.
- ❌ لا يُنفِّذ Eventing / Reliability primitives.
- ❌ لا يُنفِّذ auth middleware.
- ❌ لا يُعَدِّل أَيّ ملف architecture مُعتَمَد.
- ❌ لا يُعَدِّل أَيّ ملف في current/ أَو future/ موجود.
- ❌ لا يُعَدِّل governance files.
- ❌ لا يُصَمِّم UI / Lifecycle / Database internals / Services internals / Logging internals.

**هذا هو blueprint النِهائي قَبل بَدء coding طبقة Communication**.

---

## 2. Approved Architecture Inputs

### 2.1 من Communication Future Architecture (`00_communication_future_architecture.md`)

| القَرار | المَكان | المُلَخَّص |
|---------|---------|----------|
| HTTP API + typed schemas / OpenAPI 3.x | §6 + §7 + §25.2 | Pydantic v2 at HTTP edge + frozen dataclass internal |
| SSE for cross-process events | §14 + §15 | Sub-100ms server→client; reconnect via `Last-Event-Id` |
| Legacy `/rpc` compatibility shim only | §7.1 + §24.2 | Removal gate per §27.5 |
| `/changes` long-poll fallback only | §15.1 + §24.2 | Removal gate |
| Explicit typed ApiClient | §10.1 | Per-method explicit calls; ZERO `_RemoteModule` |
| `_RemoteModule` NOT future architecture | §5.5 + §10.2 + §24.7 | Migration-only with removal gate |
| Server / Client / Standalone topology | §5 | Configuration RoleProfile decides; Lifecycle composes |
| Client never connects to PostgreSQL | §5.5 | Topology principle non-negotiable |
| Communication calls Application Services only | §13 | Each endpoint maps to ONE Application Service method |
| IdentityContext explicit parameter (corrected) | §3.8 + §9.5 + §11.10 | Application Services ALWAYS receive IdentityContext as explicit method parameter |
| ContextVars migration-only / Logging-only at boundary | §11.10 (corrected) | Future Services / BL / Database / UI MUST NOT rely on ContextVars for business / authorization / scope / audit decisions |
| Eventing primitive consumed via injected contracts | §14.1 + §14.20 | Communication owns SSE transport; Eventing primitive owns descriptors + EventPublisher / EventSubscriber |
| Reliability primitive consumed via injected contracts | §18 | Named policies: `COMMUNICATION_REQUEST_RETRY` + named breakers `comm.rpc_default` / `comm.events_sse` / `comm.upload_staging` |
| TLS + cert fingerprint pinning preserved | §19.2 + §11.5 | error.md #34 / C1 + TLS-01 + TLS-02 + SRV-12 + F-002 + F-29 |
| Auth chain markers preserved | §11 + §9.2 | SRV-TIMING + F-024 + F-039 + F-040 + F-014 + F-003 + SRV-11 + F-036 |
| Pairing 4-layer protection preserved | §22.3 | CRC32 + HMAC + Expiry + Rate-limit + F-25 deprecation + INV-01 |
| LAN discovery preserved | §22.1 | UDP 8766 + SRV-04 + SRV-13 + F-012 + magic byte filter |
| `change_log` Database-owned outbox-like | §15.1 + §15.4 | SQL writes MOVED out of `rpc_app.py` to Database contract |
| R5-4 heartbeat split | §15.3 + §24.4 step 6 | scheduler publishes `heartbeat.triggered`; Communication subscribes |
| Long-running jobs via job_id + status / SSE | §16 | Submit returns immediately; status polled OR via SSE |
| Upload patterns: multipart / streaming / reference | §17 | Communication transports bytes; UploadStagingService orchestrates |
| Error mapping table | §20.1 | Typed Service errors → wire error codes; no traceback leak |
| Phased migration with removal gates | §24 | Per-step gate test + telemetry-driven removal |

### 2.2 من Cross-Cutting Primitives Architecture

- **Eventing primitive contracts** (§5-§7): EventDescriptor + EventPublisher + EventSubscriber + payload schema + post-commit hook.
- **Event Registry**: 33 domain/infrastructure event types in §6.1 + operational/observability namespaces authorized in §6.6 (per Cross-Cutting Architecture Batch 1 amendment, RCG-001 / F-004); cross-process flag per descriptor.
- **Reliability primitive contracts** (§11): RetryPolicy + RetryExecutor + TimeoutPolicy + BackoffStrategy + FailureClassifier + CircuitBreaker + CircuitBreakerRegistry.
- **Retry Policy Registry** (§12.1): 11 named policies including `COMMUNICATION_REQUEST_RETRY`.
- **TimeoutPolicy Registry** (§15.2): 13 named timeout policies including `RPC_DEFAULT_TIMEOUT`, `CHANGE_LOG_POLL_TIMEOUT`, `SHARE_PROBE_TIMEOUT`, `BACKUP_TIMEOUT` (120s, F-015 preserved).
- **Backing implementation continuity** (§22.8): current `event_bus.py` + `circuit_breaker.py` MAY remain via adapter.

### 2.3 من Services & Jobs future

- **Application Services** (Services & Jobs §6): CaseApplicationService, CaseQueryService, ImportApplicationService, NotificationCycleService, MaintenanceService, ExportApplicationService, plus DeadLetterService + FileService + UploadStagingService internals.
- **Application Service contract** (Services & Jobs §6.2): every method accepts `IdentityContext` + returns typed result DTO + raises typed `ServiceError` subclass.
- **WorkerPool + CancelToken + ProgressCallback** (Services & Jobs §22): for long-running jobs.
- **NotificationDispatcher port + UI adapter** (Services & Jobs §9): Services-owned dispatch port.
- **DeadLetterService** (Services & Jobs §10): may be exposed via admin endpoints.

### 2.4 من Configuration & Identity future

- **CommunicationConfig** (Configuration future): typed config DTO consumed by Communication.
- **RoleProfile** (Configuration future §15): determines server/client/standalone role.
- **SecretProvider** (Configuration future §6): owns token at-rest + 3-tier (DPAPI / Fernet / plaintext+WARN).
- **IdentityContext frozen DTO** (Configuration future §6.4.1 — canonical per Batch 7): `actor` + `actor_kind` + `scope` + `ip` + `request_id` + `correlation_id` + `role` + `token_id` + `source`. Legacy `user` field is REMOVED (canonical = `actor`); `source` uses `IdentitySource` enum (NOT legacy `ContextSource`). Re-stated for cross-reference only — single source of truth = Configuration §6.4.1.
- **TOKEN_ROTATED event publish** (Configuration future §11.3): on token rotation.

### 2.5 من Database future

- **`change_log` persistence** owned by Database (per Manifest §4.1 + §4.5 + Communication §15.4): `ChangeLogWriter.append_change(kind, payload, actor, scope)` contract is **consumed by Application Services** (per Services & Jobs future §6) — NOT by Communication. Communication consumes ONLY the **read-only** `ChangeLogReader.list_changes_since(...)` contract for SSE replay + legacy `/changes` (per §16).
- **Repository contracts** (Database future): Communication does NOT consume directly — Application Services consume.
- **No DB credentials on client** (Database future + Communication §5.5).

### 2.6 من Business Logic future

- **BL is pure deterministic** (BL future §3): zero state, zero I/O, zero side effects.
- **Communication does NOT call BL directly** (BL future §6 + Communication §13.6).

### 2.7 Boundary clarifications confirmed

- **`_RemoteModule` REMOVED** from future architecture (migration-only with removal gate).
- **Legacy `/rpc` REMOVED** as target (compatibility shim only with removal gate).
- **`/changes` long-poll REMOVED** as primary (fallback only with removal gate).
- **`change_log` SQL writes MOVED** out of Communication to Database contract.
- **R5-4 heartbeat split** implemented via event publication.
- **ContextVars MIGRATION-ONLY** for deeper-layer reads.
- **Explicit IdentityContext** is non-negotiable for Application Services.

---

## 3. Implementation Principles

### 3.1 Code-level forbidden imports / calls (CI-enforced)

| Forbidden | Why | Replacement |
|-----------|-----|-------------|
| `class _RemoteModule` in target code | Manifest §6 anti-pattern + Communication §10.2 | Typed ApiClient with explicit methods |
| `sys.modules['modules.X'] = ...` | sys.modules monkey-patch forbidden | Explicit import / injection |
| `setattr(_modules_pkg, 'X', proxy)` | Two-phase monkey-patch forbidden | Same |
| `from modules import cases_db` returning proxy | Repository proxy forbidden in client code | `api_client.X(...)` explicit method |
| Client code directly connecting to PostgreSQL | Topology principle §5.5 violation | All data ops go through server Application Services |
| DB credential storage on client | Same | Server holds credentials only |
| `import sqlite3` in Communication modules | Database boundary | Database contract via Application Service |
| `conn.execute("...")` in Communication | Database boundary | Repository / contract |
| `BEGIN IMMEDIATE` / `COMMIT` / `ROLLBACK` strings | Transaction primitives owned by Database | `with database.X_transaction() as txn:` (called by Application Service, not Communication) |
| `INSERT INTO change_log` SQL in Communication | Per Communication §15.4 + Manifest §4.5 | Application Services call Database `ChangeLogWriter.append_change(...)` directly. Communication has zero `append_change` call sites (per §16.2 + §16.13). Communication consumes only `ChangeLogReader.list_changes_since(...)` for replay. |
| `from modules import cases_db / history_db / column_meta_db / ...` in Communication handlers | 12 module hardcoded violation | Inject + call Application Service |
| `from utils import app_config / settings_db / setting_keys / local_settings / secret_store` | Configuration boundary | `CommunicationConfig` + `SecretProvider` injected |
| `from PyQt6` in Communication server core | Server is headless | UI adapter (UI-side) |
| `from utils import event_bus; event_bus.publish(...)` direct | Eventing primitive boundary | Injected `EventPublisher` |
| `for attempt in range(N): try: ...; except: time.sleep(...)` | Reliability primitive boundary | `RetryExecutor.execute(callable, policy)` |
| `time.sleep(N)` between op + retry | Hardcoded backoff | `BackoffStrategy` in RetryPolicy |
| `breaker = CircuitBreaker(...)` at module level | Hidden global breaker | `breaker_registry.get('breaker.name')` injection |
| `from utils.circuit_breaker import CircuitBreaker` direct | Reliability primitive boundary | Registry contract |
| Token / password / API key in event payload | §19.18 + Cross-Cutting §10.7 | NEVER serialize secrets |
| Token in URL string (`?token=...`) | §19.18 | Header only |
| Token in log line | §19.18 | Logging primitive scrubs; Communication does NOT log raw tokens |
| Authoritative ContextVar read for business / authorization / scope / audit decisions in Future code | §3.8 + §11.10 (corrected direction) | Explicit `IdentityContext` parameter |
| BL function calls from handler bodies | BL future §6 + Communication §13.6 | Via Application Service |
| Calling `database.optimize_database()` directly from handler | Communication §9.13 | Via Application Service / OptimizeService contract |
| Direct `notifier.show(...)` / `tray.show_balloon(...)` in Communication | Services & Jobs §9 dispatch port | Service publishes event; UI subscribes |
| `from server import rpc_app; rpc_app.X` from Communication | Manifest §6 | N/A (Communication IS the server) |
| `from apscheduler` in Communication | Scheduler is Services-side | Job submit via Application Service |

### 3.2 Behavioral invariants (must hold at runtime)

- **Every endpoint maps to ONE Application Service method**: enforced by static check + integration test.
- **Every request / response has typed Pydantic schema**: enforced by FastAPI + CI schema check.
- **Every state-changing event uses `publish_after_commit`**: per Cross-Cutting §7 — Application Service responsibility, but Communication SSE adapter must NOT publish events synthesized in handler.
- **Every internal identity / scope decision uses explicit `IdentityContext`**: deeper-layer ContextVar reads = migration-only with removal gate.
- **Legacy `/rpc` code isolated in `compatibility/` package**: removal-gated.
- **`/changes` fallback isolated**: removal-gated.
- **SSE is target event stream**.
- **Communication module size discipline**: per-file warning > 500 lines, failure > 800 lines (replaces current `rpc_app.py` 3,639 + `api_client.py` 2,312 lines).

### 3.3 Coding-time discipline

- **One concern per module** (e.g., `auth_middleware.py` does ONLY auth; not auth + idempotency + rate-limit).
- **All dependencies injected at app factory level** (server) or constructor (client) — zero module-level fetches for business state.
- **All schemas are Pydantic v2 models** at HTTP edge; convert to/from frozen dataclass at Application Service boundary.
- **All exceptions typed** (extending Communication-specific base + mapping to Service-specific bases).
- **Ruff custom rules / import-linter** configured per §27 forbidden patterns.

### 3.4 Cross-reference discipline

- Every module documents which Architecture section it implements (e.g., comment header `Implements Communication Architecture §9.2 middleware ordering`).
- Every endpoint references the Application Service mapping table (Communication Architecture §13.5).
- Every event publish references Cross-Cutting Primitives event registry (§6.1).
- Every retry / breaker / timeout consumption references registry policy by name.

### 3.5 ContextVar discipline (corrected per Architecture §11.10)

- **Application Service ALWAYS receives `IdentityContext` as explicit method parameter** — this is non-negotiable.
- **Communication MAY set ContextVars at the boundary ONLY for**:
  - Legacy compatibility (`_RemoteModule` / `/rpc` callers in transition).
  - Transitional adapters during incremental migration.
  - Logging correlation (Logging primitive surfaces user / ip / scope on log lines without changing every call signature).
- **Future Services + BL + Database + UI MUST NOT rely on ContextVars** for business / authorization / scope / audit-ownership decisions.
- **Any deeper-layer ContextVar read = migration-only** with documented removal gate (per §11 of this blueprint + Architecture §24).
- **Static checks** enforce ContextVar write restriction + read annotation requirement.

---

## 4. Future Package / Module Layout Blueprint

### 4.1 Conceptual layout

```
communication/
  __init__.py
  
  server/                                          # Server-side Communication
    __init__.py
    app_factory.py                                 # FastAPI app composition + middleware registration
    middleware/
      __init__.py
      body_size_middleware.py                      # 64 MB cap (preserved Batch 05 / Snake.md 3.2) + JSON pathology scan (Issue 013)
      auth_middleware.py                           # Bearer token + constant-time compare (SRV-TIMING preserved)
      rate_limit_middleware.py                     # Per-IP (F-045) + per-token (Batch 05 / Snake.md 3.4+3.8)
      idempotency_middleware.py                    # X-Idempotency-Key cache (SRV-02 + F-14)
      request_context_middleware.py                # IdentityContext construction + ContextVar setting (migration/logging-only)
      error_mapping_middleware.py                  # Typed Service errors → wire error responses
    routes/
      __init__.py
      cases_routes.py                              # POST/PATCH/DELETE/GET cases → CaseApplicationService
      case_query_routes.py                         # GET cases (list/search) → CaseQueryService
      import_routes.py                             # POST import/analyze + commit + cancel → ImportApplicationService
      export_routes.py                             # POST export → ExportApplicationService
      cycle_routes.py                              # POST cycle/run + reset-daily → NotificationCycleService
      jobs_routes.py                               # GET/POST jobs → WorkerPool / JobRegistry boundary
      files_routes.py                              # POST upload + GET download → UploadStagingService boundary
      auth_routes.py                               # POST pair + rotate-token
      events_routes.py                             # GET /api/v1/events (SSE)
      health_routes.py                             # GET /health (liveness + readiness — R6-13 preserved)
      diagnostics_routes.py                        # GET /api/v1/diagnostics (admin, Logging-owned schema)
      dead_letter_routes.py                        # GET /dead-letter inspect + retry → DeadLetterService (admin)
      settings_routes.py                           # GET /settings (read-only) — limited subset only
    schemas/
      __init__.py
      common.py                                    # Common base models + pagination + idempotency header
      cases.py                                     # CaseRequest / CaseResponse / CaseDetail Pydantic models
      imports.py                                   # ImportAnalyzeRequest / ImportReportResponse / ImportCommitRequest / ImportResultResponse
      exports.py                                   # ExportExcelRequest / ExportIcalRequest / ExportResultResponse
      cycle.py                                     # CycleRunRequest / CycleResultResponse
      jobs.py                                      # JobSubmitResponse / JobStatusResponse
      files.py                                     # UploadResponse / FileMetadata
      auth.py                                      # PairRequest / PairResponse / RotateTokenRequest
      events.py                                    # EventEnvelope (for SSE wire serialization)
      errors.py                                    # ErrorResponse (per Architecture §8.4 standard shape)
      health.py                                    # HealthResponse / DiagnosticsResponse
    sse/
      __init__.py
      sse_writer.py                                # SSE wire format helper (id: / event: / data: / heartbeat)
      event_subscription_manager.py                # Per-connected-client subscription state + send queue
      event_replay.py                              # Replay missed events from change_log via Database contract
      epoch_handler.py                             # Server boot epoch UUID + initial frame
    adapters/
      __init__.py
      application_services_adapter.py              # Port + injected references to Application Services
      eventing_adapter.py                          # Subscribes to cross_process=True events; forwards to SSE
      reliability_adapter.py                       # Wraps RetryExecutor + CircuitBreakerRegistry for handler use
      identity_adapter.py                          # IdentityContext factory + ContextVar setter (migration-only path)
      change_log_replay_adapter.py                 # READ-ONLY adapter to Database `list_changes_since(...)` contract — used by SSE replay + legacy `/changes` fallback. Does NOT call `append_change`. Communication NEVER owns change_log writes.
  
  client/                                          # Client-side Communication
    __init__.py
    api_client.py                                  # Typed ApiClient with explicit methods (Architecture §10.1)
    session.py                                     # HTTP session + connection pool + persistent headers
    cert_pinning.py                                # _PinnedHTTPSAdapter (preserves error.md #34 / C1)
    transport_floor.py                             # Refuses HTTPS-non-loopback → HTTP downgrade (preserved)
    event_stream_client.py                         # SSE client with Last-Event-Id reconnect
    upload_client.py                               # Multipart + streaming + reference upload
    download_client.py                             # Streaming download
    auth_token.py                                  # Token loading from SecretProvider + injection into session
    errors.py                                      # Client-side typed exceptions: AuthenticationError, CertificateMismatchError, CommunicationUnavailableError, etc.
    legacy_proxy_shim.py                           # Migration-only: _RemoteModule wrapping new ApiClient (removal gated)
  
  security/                                        # Security primitives consumed at boundary
    __init__.py
    token_auth.py                                  # Token verification + per-client registry adapter
    cert_pinning_server.py                         # Server-side TLS cert generation + serving (consumes Configuration paths)
    pairing.py                                     # Pairing URI codec (moved from utils/invite.py — file move only, behavior preserved)
    tls_config.py                                  # TLS configuration helpers (moved from utils/tls_cert.py)
  
  discovery/                                       # LAN discovery transport
    __init__.py
    lan_discovery.py                               # UDP broadcast (moved from utils/lan_discovery.py)
    server_watchdog.py                             # Client-side watchdog (moved from utils/server_watchdog.py)
    server_setup_transport.py                      # Server setup wizard transport bits (moved from utils/server_setup.py)
  
  compatibility/                                   # Migration-only — removal gated
    __init__.py
    legacy_rpc_routes.py                           # POST /rpc compatibility shim (Communication §24.2)
    legacy_changes_routes.py                       # GET /changes long-poll fallback (Architecture §15.1)
    legacy_remote_module.py                        # _RemoteModule migration shim (Architecture §24.4 step 8)
    legacy_change_listener.py                      # Long-poll change_listener bridge (until SSE adoption)
    legacy_proxy_install.py                        # sys.modules monkey-patch installer (CONTAINED here; removal gated)
    removal_gates.py                               # Gate test markers per legacy component
  
  contracts/                                       # Protocols / DTOs Communication depends on
    __init__.py
    communication_config.py                        # CommunicationConfig DTO (re-exported from Configuration future)
    api_protocols.py                               # ApiClient Protocol + EventStream Protocol
    transport_errors.py                            # Wire error code enum + ErrorResponse shape
    application_services_protocols.py              # Re-exports of Application Service Protocols (consumed)
    eventing_contracts.py                          # Re-exports of EventPublisher / EventSubscriber from Cross-Cutting Primitives
    reliability_contracts.py                       # Re-exports of RetryExecutor / CircuitBreakerRegistry / FailureClassifier
    identity_contracts.py                          # Re-exports of IdentityContext + ActorKind + IdentitySource (from Configuration future §6.4.1 — canonical per Batch 7; legacy `ContextSource` enum REMOVED)
    audit_read_contracts.py                        # Re-exports the READ-ONLY portion of the Database audit/change contract (`list_changes_since(...)`) consumed by Communication SSE replay + legacy `/changes` fallback. Communication does NOT consume / re-export the WRITE side (`append_change(...)`) — that is owned by Application Services calling Database directly.
    secret_contracts.py                            # Re-exports of SecretProvider (Configuration future)
```

### 4.2 Per-package responsibility

#### `communication/server/`

**Responsibility**: server-side HTTP API hosting + middleware + routes + SSE.

**Allowed imports**: `communication/contracts/*`, `communication/security/*`, `communication/sse/*`, `communication/adapters/*`, FastAPI / Pydantic / starlette / uvicorn (allowed transport libraries).

**Forbidden imports**:
- ❌ `from modules import cases_db / history_db / column_meta_db / ...` (Repository imports — violates §3.1).
- ❌ `from modules import database; database.get_connection()` (engine direct).
- ❌ `from server import rpc_app` (this IS the server now).
- ❌ `from utils import event_bus / circuit_breaker / app_config / settings_db / setting_keys / local_settings / secret_store` direct.
- ❌ `from PyQt6` (server is headless).
- ❌ `from business_logic.*` direct (use Application Service).
- ❌ `from apscheduler` (scheduler is Services-side).

**Key contracts produced**:
- `app_factory.create_app(...)` returns FastAPI instance.
- Per-route handler with typed Pydantic request + response.
- Middleware ordering preserves F-024 invariant.

**Tests required**:
- App factory composition test (mock all dependencies).
- Per-route integration test (mock Application Service, verify single call).
- Middleware ordering test.
- OpenAPI schema generation test.
- SSE stream connection + reconnect test.

#### `communication/server/middleware/`

**Responsibility**: HTTP middleware preserving F-024 ordering invariant from current `rpc_app.py`.

**Allowed imports**: `communication/contracts/*`, `communication/adapters/*`, FastAPI / starlette.

**Forbidden imports**: same as `server/` package + zero direct imports of upstream layers.

**Key contracts**: each middleware = one responsibility (auth, rate limit, idempotency, request context, error mapping, body size + pathology).

**Tests required**:
- Per-middleware unit test.
- Middleware chain ordering test (asserts order matches Architecture §9.2 + F-024).

#### `communication/server/routes/`

**Responsibility**: per-Application-Service route group + handler functions.

**Allowed imports**: `communication/contracts/*`, `communication/server/schemas/*`, `communication/server/adapters/application_services_adapter`.

**Forbidden imports**:
- ❌ Anything from `modules/` directly.
- ❌ Anything from `business_logic/` directly.
- ❌ Database engine / connection.
- ❌ Direct `event_bus` / `circuit_breaker`.
- ❌ Direct config / secret reads.
- ❌ Other route modules' handlers (zero cross-route imports — keeps decoupled).

**Key contracts**: each handler = thin adapter (auth → validate → context → call Application Service → respond).

**Tests required**:
- Per-handler integration test (mock Application Service).
- Handler delegation test (verify ONE Application Service call per handler).

#### `communication/server/schemas/`

**Responsibility**: Pydantic v2 request / response models + OpenAPI schema source.

**Allowed imports**: `pydantic`, `datetime`, `enum`, frozen dataclass utilities.

**Forbidden imports**: anything else (pure schema definitions).

**Key contracts**: per-domain Pydantic models matching Application Service input/output DTOs.

**Tests required**:
- Schema round-trip test (Pydantic ⇄ frozen dataclass).
- OpenAPI generation correctness.
- Schema drift test (server schema ⇄ documented expected schema).

#### `communication/server/sse/`

**Responsibility**: SSE event stream implementation.

**Allowed imports**: `communication/contracts/eventing_contracts`, `communication/adapters/eventing_adapter`, FastAPI streaming response, Last-Event-Id parsing.

**Forbidden imports**:
- ❌ Direct `event_bus` (uses injected EventSubscriber).
- ❌ Database direct (uses `audit_contracts` for replay).

**Key contracts**: `SseStreamResponse` factory + per-client subscription state.

**Tests required**:
- SSE wire format conformance.
- Reconnect with `Last-Event-Id` test.
- Replay from change_log test.
- Epoch mismatch → full_resync test.
- Multiple concurrent clients test.
- Backpressure handling test (slow client → bounded queue → disconnect).

#### `communication/server/adapters/`

**Responsibility**: bridge Communication-side surface to injected primitives + Application Services.

**Allowed imports**: `communication/contracts/*`, primitives consumed via Protocol.

**Forbidden imports**: concrete primitive implementations (uses Protocols).

**Key contracts**:
- `application_services_adapter`: holds injected references; provides per-handler accessors.
- `eventing_adapter`: subscribes to cross-process events + forwards to SSE.
- `reliability_adapter`: provides RetryExecutor + CircuitBreaker access for middleware.
- `identity_adapter`: IdentityContext factory + migration-only ContextVar setter.
- `change_log_replay_adapter`: **READ-ONLY** bridge to Database `list_changes_since(...)` contract — used by SSE replay + legacy `/changes` fallback for missed event delivery. Does NOT call `append_change(...)`. Communication NEVER owns change_log writes; Application Services own requesting `append_change` through the Database audit/change contract directly.

**Tests required**:
- Per-adapter contract conformance test.
- Mock primitive substitution test.

#### `communication/client/`

**Responsibility**: client-side typed ApiClient + SSE subscription + cert pinning + transport floor.

**Allowed imports**: `communication/contracts/*`, `communication/security/cert_pinning`, `requests` / `httpx` / standard HTTP libs.

**Forbidden imports**:
- ❌ `from modules import cases_db / history_db / ...` (client never imports Repositories).
- ❌ `from modules import database` (client never connects to PostgreSQL).
- ❌ Direct `event_bus` (uses injected EventPublisher for local re-publication after SSE receive).
- ❌ Direct `circuit_breaker` (uses Reliability adapter).
- ❌ Direct config / secret reads.
- ❌ `from PyQt6` (client core is framework-agnostic; UI subscribes via Eventing).

**Key contracts**:
- `ApiClient` class with explicit methods per §10.1 of Architecture.
- `EventStreamClient` for SSE subscription.

**Tests required**:
- Per-method integration test (mock HTTP server).
- Cert pinning fail-closed test.
- Reconnect on transient failure.
- SSE event delivery test.

#### `communication/security/`

**Responsibility**: TLS / cert / pairing / token primitives.

**Allowed imports**: stdlib `ssl`, `urllib3`, `cryptography`, frozen dataclass.

**Forbidden imports**:
- ❌ `from utils import secret_store` direct (uses SecretProvider contract).
- ❌ `from utils import app_config` direct (uses CommunicationConfig).
- ❌ Logging tokens.

**Key contracts**: `TokenAuth.verify(token) → token_id | None`, `CertPinning.assert_fingerprint(cert, expected_fp)`, `Pairing.encode_invite(...)` / `decode_invite(...)`.

**Tests required**:
- Constant-time auth (SRV-TIMING preserved).
- Cert fingerprint mismatch fail-closed.
- Pairing 4-layer protection (CRC + HMAC + Expiry + Rate-limit).
- F-25 HMAC deprecation cutover.

#### `communication/discovery/`

**Responsibility**: LAN discovery + watchdog + server setup transport.

**Allowed imports**: stdlib `socket`, `select`.

**Forbidden imports**:
- ❌ Token in any payload.
- ❌ Direct config reads.

**Key contracts**: `LanDiscovery.advertise(...)` / `probe(...) → list[ServerInfo]`, `ServerWatchdog.check(...)`.

**Tests required**:
- UDP broadcast + response (preserves SRV-04 + SRV-13 + F-012).
- Magic byte filter.
- Token NEVER in discovery payload (static check).

#### `communication/compatibility/`

**Responsibility**: ALL legacy code isolated here. Removal-gated.

**Allowed imports**: per-shim minimum needed for compatibility.

**Forbidden imports**: NEW code outside this package MUST NOT import from here.

**Key contracts**:
- `legacy_rpc_routes.py`: `/rpc` POST endpoint that internally dispatches to same Application Services as new endpoints.
- `legacy_changes_routes.py`: `/changes` GET long-poll with epoch + 5MB cap + heartbeat preserved.
- `legacy_remote_module.py`: `_RemoteModule` class + sys.modules installer; ZERO new code may instantiate.
- `legacy_change_listener.py`: client-side long-poll bridge; ZERO new client may instantiate.
- `legacy_proxy_install.py`: sys.modules monkey-patch installer (contained here).
- `removal_gates.py`: per-shim removal gate test markers.

**Tests required**:
- Per-shim parity test (legacy ⇄ new endpoint same response).
- Removal gate test (test fails when legacy code is removed AS ENFORCEMENT — forces explicit decision).
- Telemetry counter per shim usage.

#### `communication/contracts/`

**Responsibility**: Protocol re-exports + DTO definitions consumed by Communication.

**Allowed imports**: re-exports from approved future packages, frozen dataclass, `typing.Protocol`.

**Forbidden imports**: concrete implementation details.

**Key contracts**: ALL Protocol definitions for Eventing / Reliability / Application Services / Audit / Secret / Identity / Communication config.

**Tests required**:
- Protocol structural conformance check (any concrete adapter MUST satisfy Protocol).

### 4.3 Module size enforcement

- Per-file warning: > 500 lines.
- Per-file failure: > 800 lines.
- Replaces current `rpc_app.py` (3,639 lines) + `api_client.py` (2,312 lines) monoliths.

### 4.4 Cross-package import graph (allowed)

```
server/app_factory          → server/middleware/* + server/routes/* + server/sse/* + server/adapters/* + contracts/*
server/middleware/*         → contracts/* + adapters/*
server/routes/*             → server/schemas/* + adapters/application_services_adapter + contracts/*
server/schemas/*            → pydantic + frozen dataclass utilities only
server/sse/*                → contracts/* + adapters/eventing_adapter + adapters/change_log_replay_adapter   (read-only)
server/adapters/*           → contracts/*

client/api_client           → contracts/* + client/session + client/cert_pinning + client/auth_token + client/errors
client/event_stream_client  → contracts/* + client/session + client/cert_pinning
client/upload_client        → contracts/* + client/session + client/cert_pinning
client/legacy_proxy_shim    → client/api_client (migration; removal gated)

security/*                  → contracts/secret_contracts + stdlib ssl/cryptography
discovery/*                 → stdlib socket only

compatibility/*             → server/routes/* OR client/* (one-way; new code MUST NOT import from compatibility)
contracts/*                 → re-exports of Protocols from approved future packages
```

**Forbidden cross-package**:
- ❌ `server/routes/*` importing `client/*`.
- ❌ `client/*` importing `server/*`.
- ❌ NEW code (anywhere) importing `compatibility/*`.
- ❌ `server/schemas/*` importing application logic (pure schema definitions only).

### 4.5 Acceptance for module layout

- [ ] Each module ≤ 500 lines (warning) / ≤ 800 lines (failure).
- [ ] Each package has documented responsibility + allowed imports + forbidden imports.
- [ ] Static check (`import-linter` or AST checker) enforces cross-package import graph.
- [ ] Static check verifies `compatibility/*` is one-way isolated.
- [ ] OpenAPI schema generated successfully from `server/schemas/*`.
- [ ] Per-route handler ≤ 80 lines (forces orchestration to Application Service).

---

## 5. Server App Factory Blueprint

### 5.1 App factory signature (conceptual)

**Location**: `communication/server/app_factory.py`.

```
def create_app(
    *,
    # Application Services (per Services & Jobs future §6)
    case_application_service: CaseApplicationService,
    case_query_service: CaseQueryService,
    import_application_service: ImportApplicationService,
    export_application_service: ExportApplicationService,
    notification_cycle_service: NotificationCycleService,
    maintenance_service: MaintenanceService,
    dead_letter_service: DeadLetterService,
    upload_staging_service: UploadStagingService,
    
    # Cross-cutting primitives (per Cross-Cutting Primitives Architecture)
    event_publisher: EventPublisher,
    event_subscriber: EventSubscriber,
    retry_executor: RetryExecutor,
    breaker_registry: CircuitBreakerRegistry,
    failure_classifier: FailureClassifier,
    
    # Configuration / Identity (per Configuration future)
    communication_config: CommunicationConfig,
    secret_provider: SecretProvider,
    role_profile: RoleProfile,
    
    # Database boundaries
    audit_writer: AuditWriter,
    
    # Optional injected
    clock: ClockProvider | None = None,
    
    # Compatibility (migration window)
    enable_legacy_rpc: bool = True,
    enable_legacy_changes: bool = True,
) → FastAPI: ...
```

### 5.2 What app factory does NOT do

- ❌ Does NOT construct Application Services (Lifecycle composes; injected here).
- ❌ Does NOT construct Eventing / Reliability primitives (Lifecycle composes; injected here).
- ❌ Does NOT open Database connections (Application Services use Repositories).
- ❌ Does NOT construct UI components (server is headless).
- ❌ Does NOT read raw config / secrets (CommunicationConfig + SecretProvider injected).
- ❌ Does NOT register scheduler jobs (Services SchedulerPort owns).

### 5.3 Composition steps (in order)

1. Create FastAPI app instance.
2. Configure exception handlers (delegates to `error_mapping_middleware`).
3. Configure middleware (registration order per §6 — preserves F-024 invariant).
4. Register routes (per §8 endpoint groups).
5. If `enable_legacy_rpc`: register `compatibility.legacy_rpc_routes`.
6. If `enable_legacy_changes`: register `compatibility.legacy_changes_routes`.
7. Register SSE event subscription on Eventing primitive (subscribes to `cross_process=True` events).
8. Register lifespan startup hook (e.g., epoch UUID generation).
9. Register lifespan shutdown hook (e.g., flush pending SSE writes).
10. Return app.

### 5.4 TLS configuration

Per Architecture §19.2 + §22:
- Server reads TLS cert + key paths from `CommunicationConfig`.
- Cert generation handled by `communication/security/cert_pinning_server.py` if first-run (consumes Configuration paths).
- TLS-01 round-trip verification + TLS-02 lowercase SAN + SRV-12 IPAddress SAN preserved.
- F-002 3-step validation preserved.

### 5.5 Middleware registration order (preserves F-024 — non-negotiable)

```
1. body_size_middleware             # 64 MB cap + JSON pathology scan
2. auth_middleware                  # Bearer token + constant-time compare
3. rate_limit_middleware            # Per-IP (pre-auth) + per-token (post-auth)
4. error_mapping_middleware         # Wraps inner middleware + handlers
5. idempotency_middleware           # X-Idempotency-Key cache lookup
6. request_context_middleware       # IdentityContext construction + ContextVar setting (migration-only)
```

> **CRITICAL**: order MUST preserve F-024 invariant ordering from current `rpc_app.py:1682-1789`. Any reordering = boundary violation.

Acceptance: ordered middleware test asserts each middleware appears in expected position (per index).

### 5.6 Route registration

Per §8 endpoint groups — registered under `/api/v1/...` prefix.

```
app.include_router(cases_router, prefix='/api/v1/cases')
app.include_router(case_query_router, prefix='/api/v1/cases')
app.include_router(import_router, prefix='/api/v1/import')
app.include_router(export_router, prefix='/api/v1/export')   # submit + download_export
app.include_router(cycle_router, prefix='/api/v1/cycle')
app.include_router(jobs_router, prefix='/api/v1/jobs')
app.include_router(files_router, prefix='/api/v1/files')
app.include_router(auth_router, prefix='/api/v1/auth')
app.include_router(events_router, prefix='/api/v1/events')
app.include_router(health_router, prefix='/health')          # Top-level for k8s/proxy compat
app.include_router(diagnostics_router, prefix='/api/v1/diagnostics')
app.include_router(dead_letter_router, prefix='/api/v1/dead-letter')
app.include_router(settings_router, prefix='/api/v1/settings')
```

### 5.7 Legacy route registration (compatibility shims)

If `enable_legacy_rpc`:
```
app.include_router(legacy_rpc_router, prefix='')              # POST /rpc (root level for backward compat)
```

If `enable_legacy_changes`:
```
app.include_router(legacy_changes_router, prefix='')          # GET /changes (root level)
```

Both routers internally dispatch to same Application Service methods used by new endpoints.

Removal gate: when `enable_legacy_rpc=False` (configured) AND no telemetry usage AND parity tests pass ⇒ delete `compatibility/legacy_rpc_routes.py` + gate test.

### 5.8 Health endpoint registration

Per §23:
- `/health` registered at top level (not under `/api/v1/...`) for proxy / k8s compatibility.
- Returns 200 + structured payload when ready.
- Returns 503 + `init_error` when DB init failed (R6-13 preserved).

### 5.9 No DB / Repository construction

App factory does NOT:
- ❌ Open `database.get_connection()`.
- ❌ Construct Repository instances.
- ❌ Register database migrations.

Database is constructed by Lifecycle composition root and injected via Application Services that consume Repositories.

### 5.10 No UI

App factory does NOT:
- ❌ Import PyQt6.
- ❌ Construct UI windows.
- ❌ Register UI subscribers (UI composes own subscribers via injected EventSubscriber).

Server is headless.

### 5.11 SSE event subscription wiring

```
# Inside app factory or startup hook:
sse_adapter = create_sse_adapter(event_subscriber, audit_writer)
# Subscribes to cross_process=True descriptors:
for descriptor in EVENT_REGISTRY.cross_process_descriptors():
    event_subscriber.subscribe(descriptor, sse_adapter.on_event, owner=app)
```

SSE adapter is the single subscriber that forwards cross-process events to all connected SSE clients.

### 5.12 Acceptance for app factory

- [ ] App factory constructs FastAPI instance with all dependencies injected.
- [ ] Middleware ordering test verifies F-024 invariant preserved.
- [ ] Route registration covers all §8 endpoint groups.
- [ ] Legacy routes registered ONLY when feature flags enabled.
- [ ] Health endpoint at `/health` returns 200 / 503 per state.
- [ ] SSE adapter subscribes to all cross_process=True descriptors at startup.
- [ ] Static check: zero `database.get_connection()` in app factory.
- [ ] Static check: zero `from PyQt6` in server app factory.

---

## 6. Middleware Blueprint

### 6.1 body_size_middleware

**Location**: `communication/server/middleware/body_size_middleware.py`.

**Responsibility**:
- Enforce 64 MB body cap (preserved Batch 05 / Snake.md 3.2).
- JSON pathology scan (Issue 013 preserved) — detect deeply nested containers / huge arrays before Pydantic materialization.
- Streaming endpoints opt-out via decorator / route metadata flag.

**Inputs**: incoming HTTP request (raw body access).

**Outputs**: pass to next middleware OR 413 (body too large) OR 400 (JSON pathology).

**Ordering**: FIRST in chain (cheapest pre-validation; rejects malicious payloads before any other work).

**Preserved markers**: Batch 05 / Snake.md 3.2 + Issue 013 + SRV-03 chunked-transfer wrapping.

**Tests required**:
- Body > 64 MB on standard endpoint → 413.
- Body > 64 MB on streaming endpoint → allowed (with explicit consent).
- JSON pathology (1000-deep nesting) → 400.
- Chunked transfer encoding properly wrapped.

### 6.2 auth_middleware

**Location**: `communication/server/middleware/auth_middleware.py`.

**Responsibility**:
- Extract `Authorization: Bearer <token>` header.
- Verify token via injected token registry (preserved error.md #33 per-client registry).
- Constant-time compare (`hmac.compare_digest`) — no early-break (preserved SRV-TIMING).
- Token min length 32 (preserved F-039) — short token logs WARNING (NOT block).
- Generic 401 on failure (preserved SRV-11 — no info leak).
- Set `token_id` on request state for downstream middleware (idempotency cache namespacing).

**Inputs**: incoming request with auth header.

**Outputs**: pass to next middleware OR 401 generic.

**Ordering**: SECOND (after body_size; before rate_limit + idempotency + handler).

**Preserved markers**: SRV-TIMING + F-039 + SRV-11 + error.md #33.

**Forbidden**:
- ❌ Logging raw token.
- ❌ Token length comparison without constant-time guarantee.
- ❌ Early-break on first match (allows timing attack).

**Tests required**:
- Valid token → pass + token_id set.
- Invalid token → 401 generic (no detail).
- Missing token → 401 generic.
- Constant-time test: timing variance across token mismatches ≤ N nanoseconds (statistical).
- Token length < 32 → WARN logged (not blocked).
- Token NEVER appears in log lines (static check + integration).

### 6.3 rate_limit_middleware

**Location**: `communication/server/middleware/rate_limit_middleware.py`.

**Responsibility**:
- **Per-IP rate limit (pre-auth)**: 30 RPS token bucket (preserved F-045) — applied BEFORE auth verification (DOS protection).
- **Per-token rate limit (post-auth)**: HMAC-prefixed key bucket (preserved Batch 05 / Snake.md 3.4+3.8) — applied AFTER auth.
- **Retry-After header** on 429 responses.

**Inputs**: incoming request + (post-auth) token_id from request state.

**Outputs**: pass OR 429 + Retry-After.

**Ordering**: 
- Per-IP portion: actually splits — needs to run BEFORE auth (so unauthenticated DOS blocked) AND per-token portion runs AFTER auth.
- Implementation: TWO middleware functions OR one middleware with two phases.

**Preserved markers**: F-045 + Batch 05 / Snake.md 3.4+3.8.

**Forbidden**:
- ❌ Blocking based on token bucket (always non-blocking + 429).
- ❌ Per-token rate limit before auth (would be by-IP at that stage).

**Tests required**:
- 30 RPS per-IP enforced (pre-auth).
- Per-token rate limit enforced (post-auth).
- 429 includes Retry-After header.

### 6.4 idempotency_middleware

**Location**: `communication/server/middleware/idempotency_middleware.py`.

**Responsibility**:
- Extract `X-Idempotency-Key` header on POST / PATCH / DELETE requests.
- Cache namespaced by `(token_id, idempotency_key)` (preserved SRV-02).
- Cache hit → return cached response.
- TTL 1 hour (preserved current).
- Cache cleared on token rotation (preserved F-14 — handled by separate hook listening to `TOKEN_ROTATED` event from Configuration).

**Inputs**: incoming request + token_id from request state.

**Outputs**: pass to handler OR return cached response.

**Ordering**: AFTER auth (needs token_id) + AFTER rate-limit (don't waste idempotency entries on rate-limited callers).

**Preserved markers**: SRV-02 + F-14.

**Methods requiring idempotency key** (defaults; configurable per route):
- POST `/api/v1/cases` (create_case).
- PATCH `/api/v1/cases/{id}` (update_case).
- DELETE `/api/v1/cases/{id}` (soft_delete).
- POST `/api/v1/cases/{id}/restore` (restore).
- POST `/api/v1/import/commit` (commit_import).
- POST `/api/v1/cycle/run` (run_manual_cycle).

**Methods NOT requiring idempotency**:
- GET requests (read-only; idempotent by HTTP semantics).
- POST `/api/v1/import/analyze` (read-only analysis).
- POST `/api/v1/auth/rotate-token` (sensitive; handled separately).

**Forbidden**:
- ❌ Caching responses for endpoints that produce events (caching stale event would skip publishing).
- ❌ Caching beyond TTL.
- ❌ Caching across token rotations (F-14 invalidation mandatory).

**Tests required**:
- Same idempotency_key + same token → cached response returned.
- Different idempotency_key → new processing.
- Token rotation → cache cleared.
- TTL expiry → cache miss + reprocess.

### 6.5 request_context_middleware

**Location**: `communication/server/middleware/request_context_middleware.py`.

**Responsibility**:
- Extract `X-Caller-User` URL-decoded + sanitized + 256-byte cap (preserved R5-1 + F-040).
- Extract `X-Caller-Scope` mandatory; absent ⇒ 400 fail-closed (preserved F-003 + R7-1).
- Extract or generate `X-Request-Id`.
- Extract `request.client.host` for IP.
- Construct `IdentityContext` frozen DTO (per Configuration future §11).
- Store IdentityContext on `request.state.identity_context` for handler access.
- **Migration-only**: set ContextVars (`current_user_var`, `current_ip_var`, `scope_var`) at boundary for legacy compatibility / Logging correlation. NEVER as authoritative source for downstream business decisions (per Architecture §3.8 + §11.10).

**Inputs**: incoming request with headers + auth-validated state.

**Outputs**: pass to handler with IdentityContext attached OR 400 (scope absent / user too long / etc.).

**Ordering**: AFTER auth (uses authenticated identity).

**Preserved markers**: R5-1 + F-040 + F-003 + R7-1.

**Forbidden** (per Architecture §11.10 corrected direction):
- ❌ Setting ContextVars as authoritative source for any business / authorization / scope / audit decision.
- ❌ Reading ContextVars in handlers / Application Services / BL / Database / UI as decision source.
- ❌ Skipping IdentityContext construction even if ContextVars are also set.

**Tests required**:
- IdentityContext correctly constructed from headers.
- X-Caller-User URL-decoded + sanitized.
- X-Caller-User > 256 bytes → 400 (F-040 preserved).
- X-Caller-Scope absent → 400 fail-closed (F-003 preserved).
- ContextVars set at boundary (verify in middleware stack only — NOT relied upon by handler).
- Handler receives explicit IdentityContext via request.state.

### 6.6 error_mapping_middleware

**Location**: `communication/server/middleware/error_mapping_middleware.py`.

**Responsibility**:
- Wraps inner middleware + handlers in try/except.
- Catches typed Service exceptions; maps to wire error responses (per Architecture §20.1).
- Generates `correlation_id` for traceability.
- Logs ERROR with correlation_id (Logging primitive owns formatting; Communication delegates).
- Forwards uncaught exceptions to Sentry via Logging contract (preserved Batch 07 / Snake.md 6.7).
- NEVER leaks server traceback in wire response (preserved Batch 05 / Snake.md 3.5).
- Uses `FailureClassifier` (Reliability primitive) for unknown exception classification.

**Inputs**: exception raised by inner middleware / handler.

**Outputs**: wire error response per Architecture §20.1 mapping table.

**Ordering**: WRAPS all other middleware (outermost in chain).

**Preserved markers**: Batch 05 / Snake.md 3.5 + Batch 07 / Snake.md 6.7 + SRV-11 (generic 401).

**Forbidden**:
- ❌ Server traceback in response body.
- ❌ Internal field names leaked.
- ❌ Stack info exposed.

**Tests required**:
- Each typed Service error → correct HTTP status + wire code (per Architecture §20.1).
- Unknown exception → 500 + generic + correlation_id.
- Response NEVER includes traceback (string assertion).

### 6.7 Middleware ordering summary

```
Request flow (outer → inner):
  error_mapping_middleware    [outermost — wraps everything]
    body_size_middleware      [pre-validation; cheap reject]
      auth_middleware          [verify token; set token_id]
        rate_limit_middleware  [per-IP pre-auth + per-token post-auth phases]
          idempotency_middleware  [cache lookup; namespace by token_id]
            request_context_middleware  [IdentityContext construction]
              [HANDLER]
```

> **NON-NEGOTIABLE**: this ordering preserves F-024 invariant. Any change requires Architecture amendment.

### 6.8 Acceptance for middleware

- [ ] Per-middleware unit test.
- [ ] Middleware chain ordering test (asserts position per index).
- [ ] F-024 ordering preserved exactly.
- [ ] All preserved markers verified per middleware.
- [ ] Static check: zero raw token logging in any middleware.
- [ ] Static check: zero direct config / secret reads in middleware.

---

## 7. API Schema Blueprint

### 7.1 Schema strategy

**Decision**: **Pydantic v2** at HTTP edge + **frozen dataclass** internally (per Services & Jobs future §26.12 + BL future §4 + Architecture §25.1).

**Rationale**:
- Pydantic v2 already approved (Configuration future §4.1).
- FastAPI auto-generates OpenAPI from Pydantic models.
- Frozen dataclass internally preserves immutability across thread boundaries.
- One-line conversion: `service_input = ServiceInputDTO(**pydantic_request.model_dump())`.

### 7.2 Pydantic v2 request / response schemas

Every endpoint declares:
- Request model (extends `pydantic.BaseModel`).
- Response model (extends `pydantic.BaseModel`).
- Error response (single shape per Architecture §20.2 — `ErrorResponse`).

**Convention**:
- Request: `<UseCase>Request` (e.g., `CreateCaseRequest`).
- Response: `<UseCase>Response` (e.g., `CreateCaseResponse`).
- Result-only response (no extra wrapping): `<UseCase>Result` (e.g., `ImportResult`).

### 7.3 Frozen dataclass internal conversion

Pattern:
```
# In handler:
def create_case_handler(request: CreateCaseRequest, context: IdentityContext) → CreateCaseResponse:
    service_input = CreateCaseInput(
        fields=request.fields,
        file_specs=request.file_specs,
        ...
        scope=context.scope,
    )
    result = case_application_service.create_case(input=service_input, context=context)
    return CreateCaseResponse(
        case_id=result.case_id,
        version=result.version,
        file_warnings=result.file_warnings,
    )
```

### 7.4 OpenAPI generation

- FastAPI auto-generates from Pydantic models + endpoint signatures.
- Available at:
  - `/api/v1/openapi.json` (machine-readable).
  - `/api/v1/docs` (Swagger UI; admin-only or disabled in production).
  - `/api/v1/redoc` (ReDoc; admin-only or disabled).

### 7.5 Versioning

Per Architecture §12:
- All new endpoints under `/api/v1/...`.
- Within version: additive changes only (new optional fields, new endpoints).
- Removed fields: deprecation period documented in OpenAPI `description` field.
- Major version bump for breaking changes (`/api/v2/...`).

### 7.6 Field naming conventions

- snake_case for JSON fields (Python convention; Pydantic configured).
- ISO 8601 for datetime (timezone-aware).
- Decimal-as-string for monetary / precise values (preserved current convention).
- Enum values as strings (Pydantic auto-serializes Enum members).

### 7.7 Enum serialization

- Pydantic v2 serializes Enum to value (string).
- Deserializes from string back to Enum.
- Unknown enum value → 400 validation error.

### 7.8 Date / time serialization

- ISO 8601 with timezone (`2026-05-04T16:30:00+03:00`).
- Pydantic auto-handles via `datetime` field type.
- UTC backup filenames preserved (Issue 012) — but THIS is server-internal, NOT API surface.

### 7.9 Decimal / bytes handling

- Decimal: serialize as string `"123.45"` (preserved current convention via rpc_types).
- Bytes: base64-encoded string (preserved current convention).
- Pydantic v2 supports both via field validators.

### 7.10 No NaN behavior

- `allow_nan=False` on JSON serialization (preserved current convention — load-bearing per Communication current §1.17).
- NaN values in float fields → serialization error.
- Pydantic v2 configurable via `model_config = ConfigDict(json_encoders={...})`.

### 7.11 Error response schema

Per Architecture §8.4 + §20.2:
```python
class ErrorResponse(BaseModel):
    error: ErrorBody

class ErrorBody(BaseModel):
    code: str          # Machine-readable, e.g., 'CASE_NOT_FOUND'
    message: str       # User-facing
    correlation_id: str
    details: dict | None = None
```

### 7.12 Pagination schema

```python
class PaginationParams(BaseModel):
    limit: int = Field(100, ge=1, le=1000)
    offset: int = Field(0, ge=0)
    cursor: str | None = None   # For cursor-based pagination (preferred for stable order)

class PaginatedResponse(BaseModel):
    items: list[...]
    total_count: int
    has_more: bool
    next_cursor: str | None = None
```

### 7.13 Idempotency header schema

```python
# Convention (FastAPI dependency):
def idempotency_key(x_idempotency_key: str | None = Header(None, max_length=128)) → str | None:
    return x_idempotency_key
```

### 7.14 Schema compatibility tests

**Required**:
- OpenAPI generation test (server boots → schema generated → valid OpenAPI 3.x).
- Schema drift test: server schema ⇄ documented expected schema (committed in repo) ⇒ CI fails on drift.
- Round-trip test: every Pydantic model serializes + deserializes losslessly.

### 7.15 Tagged dict (`__type__`) scope

**Decision**: tagged dict `__type__` format (current `rpc_types.py` registry) is **PRESERVED ONLY in legacy `/rpc` compatibility shim**. NEW API endpoints use explicit Pydantic schemas.

**Rationale**:
- Tagged dict serves backward compatibility for `_RemoteModule` callers passing dataclass instances.
- New API is explicit; type discrimination is at Pydantic schema level (discriminated unions if needed).

### 7.16 Forbidden in new API schemas

- ❌ `dict[str, Any]` request / response bodies (Pydantic must validate shape).
- ❌ `__type__` tagged dict in new API (legacy only).
- ❌ Inline schemas (must be reusable Pydantic models).
- ❌ Schemas without docstring / description (OpenAPI doc quality).
- ❌ Mutable default values (Pydantic warning).

### 7.17 Acceptance for schemas

- [ ] Every new endpoint has Pydantic request + response model.
- [ ] OpenAPI generation succeeds.
- [ ] Schema drift CI test active.
- [ ] Round-trip test per model.
- [ ] Static check: zero `dict[str, Any]` request bodies in new endpoints.
- [ ] Static check: zero `__type__` tagged dict in new endpoint schemas (legacy only).
- [ ] Pagination + idempotency + error schemas reused across endpoints.

---

## 8. Endpoint Groups Blueprint

### 8.1 Endpoint mapping table

| Endpoint group | Route concept | Application Service method | Request schema | Response schema | Auth/role | Events |
|----------------|---------------|----------------------------|----------------|-----------------|-----------|--------|
| **Cases — create** | `POST /api/v1/cases` | `CaseApplicationService.create_case` | `CreateCaseRequest` | `CreateCaseResponse` | Auth: any user; Authz: BL decides scope | `cases.added` post-commit |
| **Cases — update** | `PATCH /api/v1/cases/{case_id}` | `CaseApplicationService.update_case` | `UpdateCaseRequest` | `UpdateCaseResponse` | Auth: any user; Authz: BL | `cases.updated` post-commit |
| **Cases — soft delete** | `DELETE /api/v1/cases/{case_id}` | `CaseApplicationService.soft_delete_case` | (path only) | `DeleteResponse` | Auth: any user; Authz: BL | `cases.soft_deleted` post-commit |
| **Cases — restore** | `POST /api/v1/cases/{case_id}/restore` | `CaseApplicationService.restore_case` | (path only) | `RestoreResponse` | Auth: any user; Authz: BL | `cases.restored` post-commit |
| **Cases — get detail** | `GET /api/v1/cases/{case_id}` | `CaseQueryService.get_case_detail` | (path only) | `CaseDetailResponse` | Auth: any user; Authz: scope filter | None |
| **Cases — list** | `GET /api/v1/cases?...` | `CaseQueryService.list_cases` | `CaseFilterParams` (query) | `PaginatedCaseListResponse` | Auth: any user; Authz: scope filter | None |
| **Cases — search** | `POST /api/v1/cases/search` | `CaseQueryService.search_cases` | `SearchQueryRequest` | `SearchResultResponse` | Auth: any user; Authz: scope filter | None |
| **Import — analyze** | `POST /api/v1/import/analyze` | `ImportApplicationService.analyze_import` | `ImportAnalyzeRequest` | `ImportReportResponse` | Auth: any user; Authz: scope | None (no DB write) |
| **Import — commit** | `POST /api/v1/import/commit` | `ImportApplicationService.commit_import` | `ImportCommitRequest` | `JobSubmitResponse` (long-running ⇒ job_id) | Auth: any user; Authz: scope | `import.completed` / `import.failed` / `import.cancelled` post-commit |
| **Import — status** | `GET /api/v1/import/jobs/{job_id}` | (delegates to Jobs) | (path only) | `JobStatusResponse` | Auth: job owner | None |
| **Import — cancel** | `POST /api/v1/import/jobs/{job_id}/cancel` | (delegates to Jobs) | (path only) | `CancelResponse` | Auth: job owner | `import.cancelled` |
| **Export — Excel** | `POST /api/v1/export/excel` | `ExportApplicationService.export_excel` | `ExportExcelRequest` | `JobSubmitResponse` (long-running) | Auth: any user; Authz: scope | `export.completed` |
| **Export — iCal** | `POST /api/v1/export/ical` | `ExportApplicationService.export_ical` | `ExportIcalRequest` | `JobSubmitResponse` (long-running) | Auth: any user; Authz: scope | `export.completed` |
| **Export — result download** | `GET /api/v1/export/{export_id}/download` | `ExportApplicationService` (export-result delivery / authorization path) | `ExportDownloadPathParams` | (file stream) | Auth: any user; Authz: export owner / scope | None |
| **Cycle — manual run** | `POST /api/v1/cycle/run` | `NotificationCycleService.run_manual_cycle` | (none) | `CycleResultResponse` | Auth: admin | `cycle.completed` |
| **Cycle — reset daily** | `POST /api/v1/cycle/reset-daily` | `NotificationCycleService.reset_daily` | (none) | `ResetResponse` | Auth: admin | `midnight_reset.requested` (trigger event) |
| **Jobs — list** | `GET /api/v1/jobs?status=running` | (Services SchedulerPort + WorkerPool list) | `JobFilterParams` (query) | `PaginatedJobListResponse` | Auth: any user; Authz: own jobs OR admin all | None |
| **Jobs — get status** | `GET /api/v1/jobs/{job_id}` | (Services internal) | (path only) | `JobStatusResponse` | Auth: job owner | None |
| **Jobs — cancel** | `POST /api/v1/jobs/{job_id}/cancel` | (Services internal cancel) | (path only) | `CancelResponse` | Auth: job owner | `job.cancelled` |
| **Files — upload (multipart)** | `POST /api/v1/files/upload` | `UploadStagingService.stage_for_upload` (via Communication transport) | `multipart/form-data` | `UploadResponse` (staged_path) | Auth: any user | None |
| **Files — upload (streaming)** | `POST /api/v1/files/upload/streaming` | Same | (streaming body, chunked) | `UploadResponse` | Auth: any user | None |
| **Files — upload (reference)** | `POST /api/v1/files/upload/staged` | Same (path reference if already on shared SMB) | `UploadStagedRequest` | `UploadResponse` | Auth: any user | None |
| **Files — case attachment download** | `GET /api/v1/files/{case_id}/{filename}` | `FileService` (case-attachment resolution / authorization path) | `CaseFileDownloadPathParams` | (file stream) | Auth: any user; Authz: scope | None |
| **Auth — pair** | `POST /api/v1/auth/pair` | (invite verification — Communication-internal + Configuration / SecretProvider integration) | `PairRequest` | `PairResponse` (token + cert fingerprint) | Public (rate-limited) | None |
| **Auth — rotate token** | `POST /api/v1/auth/rotate-token` | (Configuration / SecretProvider) | `RotateTokenRequest` | `RotateTokenResponse` | Auth: admin | `token.rotated` post-commit |
| **Events — SSE stream** | `GET /api/v1/events` | (Communication SSE adapter — subscribes to cross_process events) | Query: `since=event_id`, `descriptors=...` | (SSE stream) | Auth: any user (rate-limited) | N/A (this IS the event stream) |
| **Health — combined detailed** | `GET /health` | (Logging-owned `HealthAssessor`) | (none) | `HealthDetailedResponse` (HEALTH-DETAILED body — version + uptime + per-dep status + init_error reason if set) | **BEARER** required (HEALTH-INV-03 / F-010 preserved — per architecture §23.12) | None |
| **Health — liveness probe** | `GET /health/live` | (Communication-internal closed-shape body) | (none) | `HealthLiveResponse` (MINIMAL-STATUS body — `{"status": "alive"}` only; NO version / NO init_error / NO dep status) | **PUBLIC-MINIMAL** per architecture §23.12 (rate-limited via `health.live` bucket) | None |
| **Health — readiness probe** | `GET /health/ready` | (Communication-internal closed-shape body) | (none) | `HealthReadyResponse` (MINIMAL-STATUS body — `{"status": "ready"\|"not_ready"}`; NO init_error reason; 503 if not ready) | **PUBLIC-MINIMAL** per architecture §23.12 (rate-limited via `health.ready` bucket) | None |
| **Metrics scrape** | `GET /api/v1/metrics` | (Logging-owned `MetricsRenderer`) | (none) | `MetricsResponse` (METRICS-OPENMETRICS body — METR-INV-04 format) | **BEARER** required (METR-INV-05 / F-010 preserved — per architecture §23.12 + Logging blueprint §25.3) | None |
| **Diagnostics** | `GET /api/v1/diagnostics` | (Logging diagnostic builder + Communication redaction) | (none) | `DiagnosticsResponse` (redacted) | **BEARER-ADMIN** per architecture §23.12 | None |
| **Dead-letter — inspect** | `GET /api/v1/dead-letter` | `DeadLetterService.inspect` | `PaginationParams` (query) | `DeadLetterListResponse` | Auth: admin | None |
| **Dead-letter — manual retry** | `POST /api/v1/dead-letter/{case_id}/retry` | `DeadLetterService.force_retry` | (path only) | `RetryResponse` | Auth: admin | `dead_letter.retry_scheduled` |
| **Settings — read** | `GET /api/v1/settings` | (Configuration ConfigStore via Application Service) | (none) | `SettingsResponse` | Auth: any user | None |
| **Settings — update** | `PATCH /api/v1/settings` | (Configuration ConfigStore via Application Service) | `SettingsUpdateRequest` | `SettingsResponse` | Auth: admin | `settings.changed` post-commit |
| **Capabilities** | `GET /api/v1/capabilities` | (Communication-internal — feature negotiation per Architecture §12.6) | (none) | `CapabilitiesResponse` | Public | None |
| **Legacy — `/rpc`** | `POST /rpc` (compatibility) | (dispatches to same Application Services as new endpoints) | `LegacyRpcRequest` (`{module, function, args, kwargs}`) | `LegacyRpcResponse` (`{result | error}`) | Auth: any user (per F-024 chain) | Per-endpoint events as new API |
| **Legacy — `/changes`** | `GET /changes` (compatibility) | (Database change_log polling) | Query: `since=N` | `LegacyChangesResponse` | Auth: any user | N/A (this IS event stream alternative) |

### 8.2 Mandatory rules

Per Architecture §13.6:
- ❌ **NO endpoint calls Database directly** — Application Service is mandatory mediator.
- ❌ **NO endpoint calls BL directly** — Application Service composes BL.
- ❌ **NO endpoint contains use-case orchestration** — Application Service owns.
- ❌ **NO endpoint exposes raw repository method** (e.g., NO `cases_db.purge_old_deletions(...)` exposed directly).
- ❌ **NO endpoint exposes private API** (e.g., NO `_*` prefixed functions).

### 8.3 Sub-route grouping by Application Service

Per §4.1 — routes grouped per Application Service in separate modules:
- `cases_routes.py` ← CaseApplicationService methods.
- `case_query_routes.py` ← CaseQueryService methods (separated for read concern).
- `import_routes.py` ← ImportApplicationService methods.
- `export_routes.py` ← ExportApplicationService methods.
- `cycle_routes.py` ← NotificationCycleService methods.
- `jobs_routes.py` ← Jobs introspection / cancel.
- `files_routes.py` ← Upload / download.
- `auth_routes.py` ← Pairing / token rotation.
- `events_routes.py` ← SSE.
- `health_routes.py` ← Health endpoints.
- `diagnostics_routes.py` ← Diagnostics + metrics.
- `dead_letter_routes.py` ← Dead-letter inspection / manual retry.
- `settings_routes.py` ← Settings read / update.

### 8.4 Per-route handler thinness

Per §3.3 + Architecture §9.16:
- Handler ≤ 80 lines.
- ONE Application Service call per handler.
- Auth → schema validation → context → call → respond.
- Zero business logic.
- Zero orchestration beyond simple input adaptation.

### 8.5 Acceptance for endpoint groups

- [ ] Per §8.1 mapping table — every endpoint exists in routes module.
- [ ] Static check: each handler delegates to ONE Application Service method (mock verifies single call).
- [ ] Static check: zero handler bodies that call repositories OR BL functions.
- [ ] OpenAPI schema reflects all endpoints accurately.

---

## 9. Server Handler Pattern Blueprint

### 9.1 Handler template (conceptual)

```python
# In communication/server/routes/cases_routes.py

@router.post('', response_model=CreateCaseResponse, status_code=201)
async def create_case(
    request: CreateCaseRequest,
    context: IdentityContext = Depends(get_identity_context),  # from request.state.identity_context
    app_services: ApplicationServicesAdapter = Depends(get_application_services),
) → CreateCaseResponse:
    """Create a new case."""
    # 1. Pydantic request → frozen dataclass input
    service_input = CreateCaseInput(
        fields=request.fields,
        file_specs=tuple(spec.to_dataclass() for spec in (request.file_specs or [])),
        general_files=tuple(request.general_files or []),
        scope=request.scope or context.scope,
    )
    
    # 2. Call Application Service
    result: CreateCaseResult = app_services.case.create_case(
        input=service_input,
        context=context,
    )
    
    # 3. frozen dataclass result → Pydantic response
    return CreateCaseResponse(
        case_id=result.case_id,
        version=result.version,
        file_warnings=tuple(result.file_warnings),
    )
```

### 9.2 What the template enforces

- Pydantic validation at entry (FastAPI auto-validates `CreateCaseRequest`).
- Explicit `IdentityContext` parameter (NOT from ContextVar — middleware-set, but read via `request.state` injection).
- Application Service injected via `app_services` adapter (NOT module global).
- ONE Application Service call.
- Typed result conversion.
- ZERO business logic.

### 9.3 Eventing responsibility

Per Cross-Cutting Primitives §7 + Architecture §6.4:
- Application Service publishes events via injected `EventPublisher`.
- Handler does NOT publish events directly.
- For state-changing operations: Application Service uses `publish_after_commit(event, commit_hook=txn.commit_hook())`.

### 9.4 Error mapping responsibility

Per §6.6:
- Handler raises typed `ServiceError` (or lets Application Service raise).
- `error_mapping_middleware` catches + maps to wire response.
- Handler does NOT map errors itself.
- Handler does NOT include traceback / internal details.

### 9.5 Long-running operation handler pattern

For operations that take > 5 seconds (import commit, export, backup):
```python
@router.post('/commit', response_model=JobSubmitResponse, status_code=202)
async def commit_import(
    request: ImportCommitRequest,
    context: IdentityContext = Depends(get_identity_context),
    app_services: ApplicationServicesAdapter = Depends(get_application_services),
) → JobSubmitResponse:
    # Submit as long-running job; return immediately
    job_id = app_services.import_pipeline.submit_commit(
        input=ImportCommitInput.from_request(request),
        context=context,
    )
    return JobSubmitResponse(job_id=job_id, status='pending')
```

Client polls `GET /api/v1/import/jobs/{job_id}` OR subscribes to SSE.

### 9.6 Bad examples (forbidden patterns)

#### ❌ Handler opening DB transaction
```python
# WRONG
@router.post('')
async def create_case_wrong(request: CreateCaseRequest, ...):
    conn = database.get_connection()
    conn.execute("BEGIN IMMEDIATE")
    conn.execute("INSERT INTO cases ...")
    conn.execute("COMMIT")
    return CreateCaseResponse(...)
```
**Forbidden**: Architecture §9.13 + §9.16 — handlers do NOT open transactions.

#### ❌ Handler calling cases_db
```python
# WRONG
@router.post('')
async def create_case_wrong(request: CreateCaseRequest, ...):
    case_id = cases_db.insert_case(request.fields)  # ❌ direct repository call
    return CreateCaseResponse(case_id=case_id)
```
**Forbidden**: §3.1 + Architecture §9.16.

#### ❌ Handler calling BL validate
```python
# WRONG
@router.post('')
async def create_case_wrong(request: CreateCaseRequest, ...):
    result = business_logic.import_validation.validate_case_row(...)  # ❌ direct BL call
    if result.errors:
        raise HTTPException(400, ...)
    ...
```
**Forbidden**: §3.1 + BL future §6 — Application Service composes BL.

#### ❌ Handler publishing event for state-changing operation
```python
# WRONG
@router.post('')
async def create_case_wrong(request: CreateCaseRequest, ...):
    case_id = app_services.case.create_case(...)
    event_bus.publish('cases.added', {'case_id': case_id})  # ❌ direct event_bus + raw string
    return CreateCaseResponse(case_id=case_id)
```
**Forbidden**: §3.1 + Cross-Cutting §7.7 — Application Service publishes via post-commit hook.

#### ❌ Handler reading settings_db
```python
# WRONG
@router.post('')
async def create_case_wrong(request: CreateCaseRequest, ...):
    threshold = settings_db.get_int('alert_threshold_days')  # ❌ direct config read
    ...
```
**Forbidden**: §3.1 — Application Service consumes typed policy via PolicyProvider.

### 9.7 Acceptance for handler pattern

- [ ] Per-handler integration test (mock Application Service; verify single call + correct conversion).
- [ ] Static check: zero direct repository / BL / event_bus / config imports in `routes/` modules.
- [ ] Static check: handler size ≤ 80 lines.
- [ ] Static check: handler has ONE Application Service call (no multi-step orchestration).

---

## 10. Client ApiClient Blueprint

### 10.1 ApiClient class shape (conceptual)

**Location**: `communication/client/api_client.py`.

```python
class ApiClient:
    """
    Typed client for the Communication API.
    
    Per Communication Architecture §10.1 + §10.5:
    - Explicit methods matching Application Service surface.
    - Zero _RemoteModule.
    - Zero sys.modules mutation.
    - Per-request auth headers + cert pinning.
    - Reliability primitive consumed via injected RetryExecutor.
    """
    
    def __init__(
        self,
        *,
        base_url: str,                                    # e.g., "https://server.lan:8443"
        token: str,                                       # from SecretProvider via Configuration
        cert_fingerprint: str,                            # from app_config via Configuration
        retry_executor: RetryExecutor,                    # from Reliability primitive
        breaker_registry: CircuitBreakerRegistry,         # from Reliability primitive
        failure_classifier: FailureClassifier,            # from Reliability primitive
        event_publisher: EventPublisher,                  # for re-publishing received SSE events locally
        clock: ClockProvider,                             # for utc stamps in idempotency keys
    ): ...
    
    # ── Cases ──────────────────────────────────────────────
    def create_case(self, input: CreateCaseInput, context: IdentityContext) → CreateCaseResult: ...
    def update_case(self, input: UpdateCaseInput, context: IdentityContext) → UpdateCaseResult: ...
    def soft_delete_case(self, case_id: int, context: IdentityContext) → DeleteResult: ...
    def restore_case(self, case_id: int, context: IdentityContext) → RestoreResult: ...
    def get_case_detail(self, case_id: int, context: IdentityContext) → CaseDetail: ...
    def list_cases(self, filter: CaseFilter, context: IdentityContext) → CaseListResult: ...
    def search_cases(self, query: SearchQuery, context: IdentityContext) → SearchResult: ...
    
    # ── Import ─────────────────────────────────────────────
    def analyze_import(self, input: ImportAnalyzeInput, context: IdentityContext) → ImportReport: ...
    def commit_import(
        self, report: ImportReport, options: ImportOptions, context: IdentityContext,
        cancel: CancelToken | None = None, progress: ProgressCallback | None = None,
    ) → ImportResult: ...
    
    # ── Export ─────────────────────────────────────────────
    def export_excel(self, input: ExportExcelInput, context: IdentityContext) → ExportResult: ...
    def export_ical(self, input: ExportIcalInput, context: IdentityContext) → ExportResult: ...
    
    # ── Cycle ──────────────────────────────────────────────
    def run_manual_cycle(self, context: IdentityContext) → CycleResult: ...
    
    # ── Jobs ───────────────────────────────────────────────
    def submit_job(self, job_type: str, input: object, context: IdentityContext) → JobSubmitResult: ...
    def get_job_status(self, job_id: str, context: IdentityContext) → JobStatus: ...
    def cancel_job(self, job_id: str, context: IdentityContext) → None: ...
    
    # ── Files ──────────────────────────────────────────────
    def upload_file(self, local_path: str, context: IdentityContext) → StagedPath: ...
    def upload_staged_reference(self, smb_path: str, context: IdentityContext) → StagedPath: ...
    def download_file(self, case_id: int, filename: str, context: IdentityContext) → bytes: ...
    def download_export(self, export_id: str, context: IdentityContext) → bytes: ...
    
    # ── Auth ───────────────────────────────────────────────
    def pair(self, invite_uri: str) → PairResult: ...
    def rotate_token(self, context: IdentityContext) → None: ...
    
    # ── Events (SSE subscription) ──────────────────────────
    def subscribe_events(
        self,
        descriptors: tuple[str, ...] | None = None,
        since: str | None = None,
    ) → EventStream: ...
    
    # ── Lifecycle ──────────────────────────────────────────
    def close(self) → None: ...   # Closes session, drains pending requests
```

### 10.2 No `_RemoteModule`

Per Architecture §10.2 + §24.7:
- ZERO `class _RemoteModule:` definitions in `client/` (allowed only in `compatibility/legacy_remote_module.py` migration shim with removal gate).
- ZERO `__getattr__` magic dispatching to RPC.
- ZERO synthesized callables imitating `cases_db.X(...)`.

### 10.3 No `__getattr__` RPC dispatch

`ApiClient` has explicit methods. No `__getattr__` fallback.

If method not found ⇒ standard `AttributeError` (NOT proxy-synthesized RPC).

### 10.4 No `sys.modules` mutation

Per Architecture §10.3 + §24.7:
- Static check: zero `sys.modules[...] = ...` assignments in `client/` (allowed only in `compatibility/legacy_proxy_install.py` migration shim).
- Static check: zero `setattr(_modules_pkg, ...)` calls.

### 10.5 Session management

```python
# Per Architecture §10.6:
self._session = requests.Session()  # OR httpx for async
self._session.mount('https://', _PinnedHTTPSAdapter(fingerprint=cert_fingerprint))
self._session.headers.update({
    'Authorization': f'Bearer {token}',
    'X-Caller-User': urllib.parse.quote(getpass.getuser())[:256],
    'Content-Type': 'application/json',
})
```

Session is constructed at `ApiClient.__init__`. Headers immutable after construction (preserved Batch 06 / Snake.md 3.25).

### 10.6 Auth header injection

Per §10.5: `Authorization: Bearer <token>` set in session headers at construction.

On token rotation:
- `ApiClient.rotate_token(context)` calls server endpoint.
- New token received.
- Session reconstructed (atomic swap per F-018) with new token.
- Old session closed OUTSIDE lock (preserved CLI-01).

### 10.7 Scope / user headers

Per request:
- `X-Caller-Scope: <scope>` from `IdentityContext.scope` (preserved R7-1).
- `X-Idempotency-Key: <key>` for non-idempotent methods (preserved CLI-06).
- `X-Request-Id: <uuid>` for traceability.

### 10.8 Idempotency key generation

Per CLI-06 preserved:
- Deterministic from payload hash (SHA-256 of canonical JSON).
- Stable across caller retries (same payload ⇒ same key).
- Override via `_idempotency_key` parameter.

### 10.9 Request / response schema validation

- Pydantic v2 models match server schemas.
- Client serializes input via Pydantic.
- Client deserializes response via Pydantic.
- Schema mismatch ⇒ `SchemaValidationError` typed.

### 10.10 Retry / timeout through Reliability primitive

Per Architecture §10.8 + §18:
- `RetryExecutor.execute(callable, policy=COMMUNICATION_REQUEST_RETRY)` wraps each request.
- Per-method timeout from `LONG_TIMEOUTS` dict (preserved current values).
- Auth bypass breaker (preserved Batch 10 — AuthenticationError NOT counted).

### 10.11 Cert pinning

Per §10.5 + Architecture §10.7 + §11.5:
- `_PinnedHTTPSAdapter` with `assert_fingerprint`.
- SHA-256 DER hash validated AT CONNECT TIME.
- Body NEVER sent on mismatch (preserved error.md #34 / C1).

### 10.12 Error translation

Per Architecture §20.1:
- Wire error response → typed Service error subclass.
- 401 → `AuthenticationError` (no retry per Batch 06 / Snake.md 3.11).
- 403 → `AuthorizationDeniedError`.
- 409 → `VersionConflictError` OR `StaleSnapshotError` (per `code` field).
- 503 → `DatabaseUnavailableError` OR `ServiceTemporarilyUnavailableError`.
- SSL error → `CertificateMismatchError` (fail-closed).
- Connection error → `CommunicationUnavailableError`.

### 10.13 Connection state events

Per Architecture §10.9 + §21.9:
- ApiClient publishes via injected `EventPublisher`:
  - `RPC_DISABLED` when communication degraded.
  - `RPC_ENABLED` when restored.
- UI subscribes via injected `EventSubscriber`.

### 10.14 Close / dispose

`close()` method:
- Stops accepting new requests.
- Drains pending requests (bounded).
- Closes session.
- Cancels SSE subscriptions.

### 10.15 Thread safety

- `ApiClient` instance is thread-safe (session + headers immutable after construction; sender uses session per-thread under-the-hood).
- `subscribe_events()` returns thread-safe `EventStream`.
- `cancel_job()` etc. are atomic at server side.

### 10.16 Forbidden in client

- ❌ `class _RemoteModule:` (except in compatibility shim).
- ❌ `__getattr__` magic dispatch.
- ❌ `sys.modules[...] = ...`.
- ❌ Module-level state for sessions / tokens / breakers.
- ❌ Direct PostgreSQL connection.
- ❌ DB credential storage.
- ❌ Hardcoded server URL (Configuration provides via `CommunicationConfig`).
- ❌ Hardcoded retry policy (uses Reliability primitive).
- ❌ Direct `event_bus.publish` (uses injected EventPublisher).

### 10.17 Acceptance for ApiClient

- [ ] Per-method integration test (mock HTTP server; verify request shape + response parsing).
- [ ] Static check: zero `class _RemoteModule:` in `client/` (only in `compatibility/`).
- [ ] Static check: zero `sys.modules[` assignments in `client/` (only in `compatibility/`).
- [ ] Static check: zero `__getattr__` magic dispatch in ApiClient.
- [ ] Cert pinning fail-closed test.
- [ ] Token rotation invalidates session test.
- [ ] AuthenticationError propagated without retry test.
- [ ] Reliability `COMMUNICATION_REQUEST_RETRY` consumed test.

---

## 11. Legacy Compatibility Blueprint

### 11.1 `/rpc` compatibility shim

**Location**: `communication/compatibility/legacy_rpc_routes.py`.

**Status**: compatibility shim only — removal gated.

**Scope**:
- Single endpoint: `POST /rpc` (root path; not under `/api/v1/`).
- Accepts current payload `{module, function, args, kwargs}` (preserved current `rpc_app.py` shape).
- Returns current response shape `{result | error}` with tagged dict `__type__` (preserved current).
- Auth chain: SAME middleware as new endpoints (auth → rate-limit → idempotency → context → handler).

**Internal dispatch**:
- Maps `(module, function)` to corresponding Application Service method.
- Internally calls SAME Application Service that new endpoint would call.
- Wraps response in legacy tagged dict format for client compat.

**Mapping table** (per module/function pair):
| Legacy call | Application Service method |
|-------------|---------------------------|
| `('case_service', 'create_case')` | `case_application_service.create_case(...)` |
| `('case_service', 'update_case')` | `case_application_service.update_case(...)` |
| `('cases_db', 'soft_delete_case')` | `case_application_service.soft_delete_case(...)` |
| `('cases_db', 'undelete_case')` | `case_application_service.restore_case(...)` |
| `('cases_db', 'get_case_by_id')` | `case_query_service.get_case_detail(...)` |
| `('cases_db', 'get_filtered')` | `case_query_service.list_cases(...)` |
| `('cases_db', 'search_cases')` | `case_query_service.search_cases(...)` |
| `('import_validator', 'validate')` | `import_application_service.analyze_import(...)` |
| `('import_writer', 'write')` | `import_application_service.commit_import(...)` |
| `('excel_exporter', 'export_cases')` | `export_application_service.export_excel(...)` |
| `('logic', 'run_check_cycle')` | `notification_cycle_service.run_manual_cycle(...)` |
| ... | (full mapping in implementation; one-to-one with current `rpc_app.py` whitelist) |

**Disabled by config flag**:
```
# In CommunicationConfig:
enable_legacy_rpc: bool = True   # Default True during migration; False in production after cutover
```

**Telemetry**:
- Per-call counter: `legacy.rpc.call_count` per `(module, function)` pair.
- Logging primitive subscribes for usage tracking.
- Removal gate consults telemetry: zero usage for N consecutive days = safe to remove.

**Removal gate**:
- Test `test_legacy_rpc_removal_gate.py` passes when `legacy_rpc_routes.py` is REMOVED.
- Currently the test fails (legacy code present) ⇒ FORCES explicit decision when ready to remove.
- Removal sequence:
  1. Set `enable_legacy_rpc=False` in production config (smoke test).
  2. Wait N days for telemetry confirmation.
  3. Delete `compatibility/legacy_rpc_routes.py` + import `legacy_rpc_router` references.
  4. Delete the gate test (because gate now triggers).

### 11.2 `_RemoteModule` migration shim

**Location**: `communication/compatibility/legacy_remote_module.py` + `communication/compatibility/legacy_proxy_install.py`.

**Status**: NOT future architecture (per Architecture §5.5 + §10.2 + §24.7). Allowed only as migration shim with explicit removal date / gate.

**Isolation**:
- ALL `_RemoteModule` code contained in `compatibility/` package.
- NEW code outside `compatibility/` MUST NOT import `_RemoteModule`.
- Static check enforces: grep for `from communication.compatibility.legacy_remote_module import` ⇒ allowed only in `compatibility/legacy_proxy_install.py` (the installer) + main entry that wires it.

**Migration shim behavior**:
- `_RemoteModule(module_name)` instance synthesizes attribute access into ApiClient method calls.
- Internally wraps `ApiClient` (NOT the legacy raw `/rpc` endpoint).
- Two-phase install (preserved current behavior — Wizard-bug #3): both `sys.modules['modules.cases_db']` AND `setattr(_modules_pkg, 'cases_db', proxy)`.
- F-038 pre-bound dataclass cache preserved (so `from modules.X import ClassName` returns real class).

**Static check**:
- CI greps for `from communication.compatibility.legacy_remote_module import _RemoteModule` outside allowed paths ⇒ build fails.
- CI greps for `class _RemoteModule:` outside `legacy_remote_module.py` ⇒ build fails (would indicate someone copied / re-implemented).

**Explicit removal date / gate**:
- Configuration documents target removal date (e.g., 6 months post-cutover).
- Test `test_remote_module_removal_gate.py` fails when `_RemoteModule` is removed (forces explicit decision).
- Removal sequence:
  1. UI / Application Service callers ALL migrated to typed ApiClient (verified by code review + grep).
  2. Static check confirms zero `_RemoteModule` instantiation outside `legacy_proxy_install.py`.
  3. Remove `legacy_proxy_install.py` invocation from main entry.
  4. Verify with end-to-end smoke test.
  5. Delete `compatibility/legacy_remote_module.py` + `legacy_proxy_install.py`.
  6. Delete the gate test.

### 11.3 `/changes` long-poll fallback

**Location**: `communication/compatibility/legacy_changes_routes.py`.

**Status**: fallback only — removal gated. Retained until SSE adoption complete.

**Scope**:
- Single endpoint: `GET /changes?since=N` (root path).
- Returns same response shape as current: `{changes: [...], seq: N, epoch: "uuid", more: bool, full_resync: bool}`.
- 5 MB payload cap preserved (Batch 06 / Snake.md 3.17).
- Long-poll timeout 5-30s preserved.
- Epoch UUID per server boot (preserved CLI-16).
- Heartbeat preserved (R5-4 — but now triggered by `heartbeat.triggered` event published by scheduler per Manifest §4.3 split; Communication subscribes + writes change_log).

**Internal source**:
- Reads `change_log` table via Database `ChangeLogReader.list_changes_since(...)` **read-only** contract.
- NO direct SQL (per §15.4 + §16.4).
- NO `append_change(...)` call (per §16.2 + §16.12 — write side owned by Application Services).

**No new clients should depend on it**:
- New ApiClient uses SSE.
- Legacy clients (during migration) may continue with `/changes`.

**Removal gate**:
- Test `test_legacy_changes_removal_gate.py` fails when `legacy_changes_routes.py` is removed (forces explicit decision).
- Removal sequence:
  1. All clients migrated to SSE (verified via telemetry).
  2. Set `enable_legacy_changes=False` in production config (smoke test).
  3. Wait N days for confirmation.
  4. Delete `compatibility/legacy_changes_routes.py`.
  5. Delete the gate test.

### 11.4 Concrete removal gates

| Gate | What unblocks removal | Test |
|------|----------------------|------|
| `_RemoteModule` removal | Zero `_RemoteModule` instantiations in production code (static check); all UI / Application Service callers using ApiClient | `test_remote_module_removal_gate.py` fails when removed |
| `legacy_proxy_install` removal | Same + main entry no longer calls installer | `test_proxy_install_removal_gate.py` |
| `/rpc` endpoint removal | Zero telemetry usage for N days + parity tests passing | `test_legacy_rpc_removal_gate.py` |
| `/changes` endpoint removal | Zero telemetry usage for N days + SSE clients verified | `test_legacy_changes_removal_gate.py` |
| `legacy_change_listener` removal | Zero clients using long-poll change_listener | `test_legacy_change_listener_removal_gate.py` |

Each gate test explicitly fails when the legacy code is REMOVED. This pattern forces explicit decision: removing legacy means accepting that the gate test must be deleted simultaneously.

### 11.5 New code must not import from `compatibility/`

Static check (per §27.1):
- `import-linter` config: `compatibility/*` is "leaf" — nothing else imports from it (one-way).
- Allowed importer of `compatibility/*`: `communication/server/app_factory.py` (via flag-conditional registration) + main entry installer.

### 11.6 Acceptance for legacy compatibility

- [ ] Static check: `compatibility/` is one-way isolated (no NEW code imports from it).
- [ ] Per-shim parity test: legacy `/rpc` `(module, function)` ⇄ new endpoint ⇒ same response.
- [ ] `/changes` long-poll ⇄ SSE event stream ⇒ same events delivered (with idempotency_key dedup).
- [ ] Removal gate tests active per shim.
- [ ] Telemetry counters per shim usage.
- [ ] Static check: zero `class _RemoteModule:` outside `compatibility/legacy_remote_module.py`.
- [ ] Static check: zero `sys.modules[` outside `compatibility/legacy_proxy_install.py`.

---

## 12. IdentityContext / ContextVar Blueprint

### 12.1 Approved correction (per Architecture §3.8 + §11.10 corrected)

**Future-approved direction (non-negotiable)**:
- Application Services ALWAYS receive `IdentityContext` as **explicit method parameter**.
- BL functions are pure — never see ContextVars / never see IdentityContext directly (Application Service composes BL inputs).
- Database (Repository contracts) accept identity-related fields EXPLICITLY (e.g., `txn.write_audit(actor=context.actor, scope=context.scope, ...)` — canonical field is `context.actor` per Configuration §6.4.1 / Batch 7; legacy `context.user` REMOVED).
- UI receives typed result DTOs and passes IdentityContext through Application Service call boundaries.

**ContextVar boundary (migration-only)**:
- Communication MAY set `current_user_var`, `current_ip_var`, `scope_var` at the boundary EXCLUSIVELY for:
  - Legacy compatibility (`_RemoteModule` / `/rpc` / current `change_listener` callers in transition).
  - Transitional adapters during incremental migration.
  - Logging correlation (Logging primitive surfaces user/ip/scope on log lines).
- These ContextVars are **NOT** the authoritative source for any future business / authorization / scope / audit decision.
- Any deeper-layer ContextVar read = **migration-only** with documented removal gate.

### 12.2 IdentityContext object creation

**Where**: `communication/server/middleware/request_context_middleware.py` (server-side) + `communication/client/api_client.py` (client-side, IdentityContext passed in by caller).

**Server-side construction** (per §6.5):
```python
async def request_context_middleware(request: Request, call_next):
    # Headers extraction
    user = urllib.parse.unquote(request.headers.get('X-Caller-User', 'unknown'))[:256]
    user = sanitize_control_chars(user)  # F-040 preserved
    
    scope_header = request.headers.get('X-Caller-Scope')
    if not scope_header:
        return JSONResponse(status_code=400, content={'error': {'code': 'SCOPE_REQUIRED', ...}})
    if scope_header not in VALID_SCOPES:
        return JSONResponse(status_code=400, content={'error': {'code': 'INVALID_SCOPE', ...}})
    
    request_id = request.headers.get('X-Request-Id') or uuid4().hex
    correlation_id = request.headers.get('X-Correlation-Id') or request_id  # canonical per Configuration §6.4.1 — required
    
    # IdentityContext construction (frozen DTO — canonical shape from Configuration future §6.4.1 / Batch 7)
    context = IdentityContext(
        actor=user,                          # canonical field per Configuration §6.4.1 (NOT `user`)
        actor_kind=ActorKind.USER,           # USER for human-driven RPC; RPC_CALLER / API_TOKEN per auth path
        ip=request.client.host,
        scope=scope_header,
        source=IdentitySource.rpc,           # canonical IdentitySource enum (NOT `ContextSource.RPC`)
        request_id=request_id,
        correlation_id=correlation_id,       # required per Configuration §6.4.1
    )
    
    # Stored on request state for handler access
    request.state.identity_context = context
    
    # Migration-only: set ContextVars at boundary for legacy + Logging correlation
    # (NEW code MUST NOT read these as authoritative)
    token_user = current_user_var.set(context.actor)   # canonical field is `actor` (legacy ContextVar name retained for migration shim)
    token_ip = current_ip_var.set(context.ip)
    token_scope = scope_var.set(context.scope)
    
    try:
        response = await call_next(request)
    finally:
        # Reset ContextVars (avoid leakage across requests)
        current_user_var.reset(token_user)
        current_ip_var.reset(token_ip)
        scope_var.reset(token_scope)
    
    return response
```

### 12.3 IdentityContext passed to Application Service

Handler injection:
```python
def get_identity_context(request: Request) → IdentityContext:
    """FastAPI dependency — fetches IdentityContext from request state."""
    return request.state.identity_context

@router.post('')
async def create_case(
    request: CreateCaseRequest,
    context: IdentityContext = Depends(get_identity_context),  # ← EXPLICIT injection
    app_services: ApplicationServicesAdapter = Depends(get_application_services),
) → CreateCaseResponse:
    result = app_services.case.create_case(input=..., context=context)  # ← EXPLICIT pass
    return CreateCaseResponse(...)
```

Application Service (per Services & Jobs future §6.2) receives `context` as method parameter — does NOT call `context_var.get()`.

### 12.4 Header → IdentityContext mapping (canonical fields per Configuration §6.4.1 / Batch 7)

| HTTP Header | IdentityContext field | Source |
|-------------|----------------------|--------|
| `Authorization: Bearer <token>` | (used for auth; NOT in IdentityContext directly — auth_middleware sets `token_id` on request state) | auth_middleware |
| `X-Caller-User` | `actor` (canonical name; URL-decoded + sanitized + 256-byte cap) | request_context_middleware (preserved R5-1 + F-040) |
| `X-Caller-Scope` | `scope` (mandatory; 400 if absent) | request_context_middleware (preserved F-003 + R7-1) |
| `X-Request-Id` (or generated) | `request_id` | request_context_middleware |
| `X-Correlation-Id` (or fallback to `request_id`) | `correlation_id` (required per Configuration §6.4.1) | request_context_middleware |
| (transport) `request.client.host` | `ip` | request_context_middleware |
| (constant per auth path) | `actor_kind = ActorKind.USER` (or RPC_CALLER / API_TOKEN per auth path) | request_context_middleware |
| (constant) | `source = IdentitySource.rpc` | request_context_middleware |

The earlier mapping rows referencing `user` field + `source = ContextSource.RPC` are REMOVED (Batch 10 / NEW-001-discovery-2 reconciliation).

### 12.5 Server internal jobs

Per Services & Jobs future §7.5 + Configuration future §6.4.1 (canonical SYSTEM construction per Batch 7) — internal jobs use SYSTEM IdentityContext minted by Lifecycle (NOT by Communication):

```python
# Lifecycle-owned construction (per Configuration §6.4.3 + Lifecycle blueprint §8.5):
identity_ctx = IdentityContext(
    actor='SYSTEM',                                         # canonical field (NOT `user`)
    actor_kind=ActorKind.SCHEDULER,                         # or ActorKind.SYSTEM / ActorKind.MAINTENANCE per job
    ip=None,                                                # SYSTEM jobs have no client IP
    scope=system_scope,                                     # documented system scope (NOT None — scope is required per Configuration §6.4.1)
    source=IdentitySource.scheduler,                        # or IdentitySource.system / IdentitySource.maintenance per job (canonical IdentitySource enum, NOT `ContextSource.INTERNAL_JOB`)
    request_id=f'system:{job_name}:{run_id}',               # deterministic per Configuration §6.4.1 notes
    correlation_id=f'system:{job_name}:{run_id}',           # equals request_id at SYSTEM boundary
)
```

Server-internal jobs (e.g., MaintenanceService.run_auto_backup invoked by SchedulerPort) receive a Lifecycle-constructed SYSTEM IdentityContext (NOT a request-derived context). Communication does NOT mint SYSTEM contexts; the constant `SYSTEM_CONTEXT = IdentityContext(user='SYSTEM', ip='127.0.0.1', scope=None, source=ContextSource.INTERNAL_JOB, request_id=None)` form is REMOVED (Batch 10 / NEW-001-discovery-2 reconciliation — legacy field naming + non-canonical source enum + nullable scope all violated canonical).

### 12.6 Client obtains actor / scope (canonical per Configuration §6.4.1 / Batch 7)

- Actor: from OS `getpass.getuser()` (preserved current; canonical field name is `actor`, NOT `user`).
- Scope: from `app_state.get_active_scope()` OR explicit caller parameter.
  - **NOTE**: `app_state.get_active_scope()` is itself a ContextVar; per Manifest §4.12, this is acceptable on the client UI side because it represents the user's active workspace selection (NOT a security decision).
  - Client constructs IdentityContext at API call site:
    ```python
    context = IdentityContext(
        actor=getpass.getuser(),                # canonical field (NOT `user`)
        actor_kind=ActorKind.USER,              # USER for local-UI human actor
        ip='127.0.0.1',
        scope=ui_active_scope,                  # from UI state, NOT from server-side ContextVar
        source=IdentitySource.local_ui,         # canonical IdentitySource enum (NOT `ContextSource.UI`)
        request_id=uuid4().hex,
        correlation_id=uuid4().hex,             # required per Configuration §6.4.1 (typically equals request_id at UI boundary)
    )
    api_client.create_case(input=..., context=context)
    ```

The earlier draft form `IdentityContext(user=getpass.getuser(), source=ContextSource.UI, ...)` (legacy field naming + non-canonical source enum + missing `actor_kind` + missing `correlation_id`) is REMOVED (Batch 10 / NEW-001-discovery-2 reconciliation).

### 12.7 Tests + static checks

Per Architecture §11.17 (corrected acceptance criteria):
- ✅ Static check: ContextVar **writes** (`*_var.set(...)`) restricted to Communication boundary middleware + documented Logging-correlation adapter.
- ✅ Static check: ContextVar **reads** (`*_var.get()`) outside Communication boundary middleware + Logging-correlation adapter ⇒ flagged as migration-only with required removal-gate annotation.
- ✅ Test: every Application Service method signature accepts explicit `IdentityContext` parameter.
- ✅ Test: BL functions never receive nor read ContextVars (BL purity preserved per BL future §3).
- ✅ Test: Repository / Database audit calls receive identity fields EXPLICITLY from Application Service (no implicit ContextVar fallback in future code paths).

### 12.8 Forbidden patterns

- ❌ Application Service body calling `current_user_var.get()` — must use `context.actor` from explicit `IdentityContext` parameter (canonical field per Configuration §6.4.1 / Batch 7; legacy ContextVar name `current_user_var` retained only as migration shim — see §12.4 + §12.7).
- ❌ BL function calling any `*_var.get()` — BL is pure deterministic (BL future §3).
- ❌ Database / Repository implementation reading `*_var.get()` for audit fields — must accept explicit `actor` parameter.
- ❌ UI subscriber reading `*_var.get()` — UI receives explicit data via API responses + events.
- ❌ Setting ContextVars in NEW code outside Communication boundary middleware + documented Logging adapter (without explicit removal-gate annotation).

### 12.9 Migration plan for existing ContextVar reads

For current code that reads `current_user_var.get()` etc.:
1. Identify each call site (CI grep).
2. Annotate as MIGRATION-ONLY with removal date.
3. Refactor to accept explicit IdentityContext parameter (incremental).
4. After last migration: delete the ContextVar reads + delete the annotation.
5. Static check now forbids ContextVar reads outside Communication + Logging adapter.

### 12.10 Acceptance for IdentityContext / ContextVar

- [ ] Static check: ContextVar writes restricted per §12.7.
- [ ] Static check: ContextVar reads annotated migration-only OR refactored to explicit IdentityContext.
- [ ] Test: Application Service methods accept explicit `IdentityContext` parameter (signature inspection).
- [ ] Test: BL functions zero ContextVar references (purity preserved).
- [ ] Test: Repository audit calls receive explicit identity fields.
- [ ] Test: middleware sets + resets ContextVars correctly per request (no leakage across requests).
- [ ] Test: SYSTEM_CONTEXT used for all internal jobs (audit row has actor='SYSTEM').

---

## 13. Auth / Token / Pairing Blueprint

### 13.1 Bearer token extraction

**Location**: `communication/server/middleware/auth_middleware.py`.

```python
async def auth_middleware(request: Request, call_next):
    auth_header = request.headers.get('Authorization', '')
    if not auth_header.startswith('Bearer '):
        return JSONResponse(status_code=401, content={'error': {'code': 'AUTH_INVALID', ...}})
    
    token = auth_header[len('Bearer '):]
    token_id = await token_auth.verify(token)  # constant-time compare
    if token_id is None:
        return JSONResponse(status_code=401, content={'error': {'code': 'AUTH_INVALID', ...}})
    
    # Token length validation (preserved F-039)
    if len(token) < 32:
        logger.warning('Short token used (len=%d) by token_id=%s', len(token), token_id)
        # WARNING only; NOT block
    
    request.state.token_id = token_id
    return await call_next(request)
```

### 13.2 Token registry (per-client multi-token preserved)

Per error.md #33 + Architecture §11.1:
```python
class TokenRegistry:
    """Per-client token registry. Preserved error.md #33 H2."""
    
    def __init__(self, secret_provider: SecretProvider):
        self._secret_provider = secret_provider
        self._tokens: list[tuple[str, str]] = []  # [(token_id, token_value), ...]
        self._refresh()
    
    def _refresh(self):
        """Load tokens from SecretProvider via Configuration."""
        # Loads encrypted tokens (3-tier: DPAPI / Fernet / plaintext+WARN)
        ...
    
    async def verify(self, provided: str) → str | None:
        """Constant-time compare against full registry."""
        result = None
        for tid, tval in self._tokens:
            if hmac.compare_digest(provided, tval):
                result = tid
            # NO early break — preserve SRV-TIMING
        return result
```

### 13.3 Constant-time compare

Preserved SRV-TIMING:
- Full registry iteration on every auth check.
- `hmac.compare_digest` byte-by-byte.
- N-1 extra comparisons = nanoseconds; LAN RTT = milliseconds; timing attacks impossible.

### 13.4 Token min length

Preserved F-039 — token < 32 chars logs WARNING (not block).

### 13.5 Token rotation

Per Architecture §11.3:
- Server admin calls `POST /api/v1/auth/rotate-token`.
- Server adds new token to registry.
- Server schedules deprecation of old token (grace window).
- Server publishes `TOKEN_ROTATED` event (cross_process=True).
- Client receives event via SSE → calls `ApiClient.rotate_token(context)`:
  1. Server returns new token + cert fingerprint.
  2. Client stores via SecretProvider (Configuration future §6).
  3. Client reconstructs session with new token (atomic per F-018).
  4. Old session closed OUTSIDE lock (preserved CLI-01).
- F-14 cache invalidation: server idempotency cache cleared on registry change.

### 13.6 Token revocation

Per Architecture §11.14:
- Admin removes token from registry on server.
- F-14 cache invalidation triggered.
- `TOKEN_ROTATED` event published.
- Revoked client gets 401 on next request → `AuthenticationError` → loop stops (preserved Batch 06 / Snake.md 3.13).

### 13.7 Idempotency cache invalidation on token rotation

Per F-14 preserved + §6.4:
- `TOKEN_ROTATED` event subscriber clears idempotency cache:
```python
@event_subscriber.subscribe(TOKEN_ROTATED_DESCRIPTOR, owner=app)
def on_token_rotated(event):
    idempotency_cache.clear_all()
    logger.info('Idempotency cache cleared due to token rotation: %s', event.payload.rotation_id)
```

### 13.8 Pairing invite validation

**Location**: `communication/security/pairing.py` (moved from `utils/invite.py` — file move only, behavior preserved).

Per Architecture §22.3:
- Pairing URI: `tradem://v1/?h=...&p=...&t=...&f=...&u=...&s=...&l=...&v=...&e=...&g=...&c=...`
- 4-layer protection preserved: CRC32 + HMAC + Expiry + Rate-limit.
- F-25 HMAC deprecation window enforced (cutover 2026-05-01).
- INV-01 30/60s decode rate limit.
- SRV-14 check_dns default False.
- Distinct exception types: `InviteError`, `InviteExpiredError`, `InviteRateLimitError`.

### 13.9 HMAC / CRC / Expiry / Rate-limit

All preserved at adapter level (file moved from `utils/invite.py` to `communication/security/pairing.py`; behavior unchanged).

### 13.10 Cert fingerprint exchange

- During pairing: server's cert SHA-256 DER fingerprint included in invite URI (`f=...` field).
- Client decodes invite, extracts fingerprint, stores in Configuration.
- Subsequent connections pin against stored fingerprint.

### 13.11 LAN discovery relationship

Per §22 + Architecture §22:
- LAN discovery (UDP 8766) advertises server presence.
- Discovery payload includes server URL + version (NOT token, NOT fingerprint).
- Client receives discovery, prompts user to scan invite (separate channel — QR code or copy-paste).
- Pairing flow handles cert fingerprint + token exchange.

### 13.12 Token at-rest via SecretProvider

Per Configuration future §6:
- Token stored via `SecretProvider.set('communication.token', token_value)`.
- 3-tier preserved: DPAPI / Fernet / plaintext+WARN.
- F-027 cache integrity + F-004 entropy lock + F-27 per-install entropy preserved.
- `secret_store` legacy DPAPI compat preserved.

Communication NEVER directly imports `secret_store` — uses `SecretProvider` Protocol (per §3.1 forbidden imports).

### 13.13 No plaintext secret handling in Communication

- Communication NEVER stores token in plaintext.
- Communication NEVER logs raw token.
- Communication NEVER serializes token in event payload.
- Communication NEVER includes token in URL parameters.

### 13.14 No token in logs or events

Per §19.18 + Cross-Cutting §10.7:
- Static check: zero `logger.X(...)` containing `token` variable interpolation in raw form.
- Static check: zero `token` field in event payload Pydantic models.
- Logging primitive scrubs PII patterns including token-like strings.

### 13.15 Acceptance for auth / token / pairing

- [ ] Constant-time auth (SRV-TIMING) — statistical timing variance test.
- [ ] Token < 32 chars → WARN logged (F-039).
- [ ] Token rotation → idempotency cache cleared (F-14).
- [ ] TOKEN_ROTATED event published cross_process.
- [ ] Pairing 4-layer protection per security test.
- [ ] F-25 HMAC deprecation enforced after cutover.
- [ ] INV-01 invite decode rate limit (30/60s).
- [ ] Token NEVER in logs (static check + integration).
- [ ] Token NEVER in event payload (static check at descriptor declaration).
- [ ] Token NEVER in URL parameters (static check on URL building).
- [ ] Token NEVER in discovery payload (preserved from current).
- [ ] Static check: zero `from utils import secret_store` in Communication.

---

## 14. TLS / Cert Pinning Blueprint

### 14.1 Server TLS config input

**Location**: `communication/security/tls_config.py` (moved from `utils/tls_cert.py`).

Per Configuration future:
- `CommunicationConfig.tls_cert_path: str` (path to cert file).
- `CommunicationConfig.tls_key_path: str` (path to key file).
- `CommunicationConfig.tls_fingerprint: str` (SHA-256 DER hex, computed at first generation).

### 14.2 Cert generation dependency

**Location**: `communication/security/cert_pinning_server.py`.

- If first run: generate self-signed cert + key (preserves current `utils/tls_cert.py` behavior).
- F-002 3-step validation: file exists + parses + matches expected key.
- F-29 atomic config write preserved.

### 14.3 SAN handling

- Server cert includes SAN entries:
  - DNS name (e.g., `BRAI29.local`).
  - IP address (preserved SRV-12 IPAddress SAN for IP-literal LAN deployment).
- TLS-02 lowercase SAN preserved.
- TLS-01 round-trip verification preserved.

### 14.4 Fingerprint generation

- SHA-256 DER hash of server cert.
- Computed at cert generation time.
- Stored in Configuration (`CommunicationConfig.tls_fingerprint`).
- Included in pairing invite URI for client.

### 14.5 Client fingerprint pinning

**Location**: `communication/client/cert_pinning.py`.

```python
class _PinnedHTTPSAdapter(requests.adapters.HTTPAdapter):
    """Per Architecture §10.7 + §11.5; preserves error.md #34 / C1."""
    
    def __init__(self, fingerprint: str, **kwargs):
        self._fingerprint = fingerprint  # SHA-256 DER hex
        super().__init__(**kwargs)
    
    def init_poolmanager(self, *args, pool_kwargs=None, **kwargs):
        pool_kwargs = pool_kwargs or {}
        if self._fingerprint:
            pool_kwargs['assert_fingerprint'] = self._fingerprint
        super().init_poolmanager(*args, pool_kwargs=pool_kwargs, **kwargs)
```

### 14.6 `assert_fingerprint` at connect time

- urllib3's `assert_fingerprint` validates AT TLS handshake, BEFORE body sent.
- Mismatch → `SSLError` raised, connection aborted.
- Body NEVER reaches the wire.

### 14.7 Fail closed on mismatch

- `SSLError` not caught by retry logic (cert mismatch is permanent failure, not transient).
- Client raises `CertificateMismatchError` typed.
- UI prompts user to verify trust + re-pair.

### 14.8 No HTTP downgrade on non-loopback

Per Architecture §19.1 + F-26 preserved:
- Server: refuses to bind plaintext HTTP on non-loopback interface.
- Client: refuses HTTPS-non-loopback → HTTP downgrade (preserved transport floor).

### 14.9 Self-signed-friendly behavior

- No CA chain dependency.
- Pinning replaces CA validation for trust.
- LAN deployment ideal use case (preserved current trade-off §4.1).

### 14.10 Acceptance for TLS / cert pinning

- [ ] Server starts with TLS config; cert serves correctly.
- [ ] Cert SAN includes both DNS + IP (TLS-02 + SRV-12 preserved).
- [ ] F-002 3-step validation passes on cert load.
- [ ] Client connects → fingerprint matches → request proceeds.
- [ ] Client connects → fingerprint mismatch → `SSLError` + body NEVER sent.
- [ ] Client refuses HTTP downgrade on non-loopback (transport floor).
- [ ] Server refuses HTTP bind on non-loopback (F-26).
- [ ] First-run cert generation works.
- [ ] F-29 atomic config write of fingerprint.

---

## 15. SSE Event Stream Blueprint

### 15.1 SSE endpoint

**Location**: `communication/server/routes/events_routes.py` + `communication/server/sse/sse_writer.py` + `communication/server/sse/event_subscription_manager.py`.

```
GET /api/v1/events
Headers:
  Authorization: Bearer <token>          (required; auth_middleware applied)
  Accept: text/event-stream
  Last-Event-Id: <event_id>              (optional; for resume after disconnect)
Query:
  since=<event_id>                        (optional; explicit replay request)
  descriptors=cases.added,import.completed (optional; subscription filter)
Response:
  Content-Type: text/event-stream
  Cache-Control: no-cache
  Connection: keep-alive
```

### 15.2 Event serialization

Per SSE spec:
```
id: <event_id>
event: <descriptor.name>
data: <JSON-encoded payload>

```

(Empty line terminates each event.)

### 15.3 Event descriptors

Per Cross-Cutting Primitives §6.2 — events with `cross_process=True`:
- `cases.added`, `cases.updated`, `cases.restored`, `cases.soft_deleted`
- `import.completed`, `import.failed`, `import.cancelled`
- `settings.changed`
- `token.rotated`
- `cache.invalidation_requested`

Communication SSE adapter subscribes to these via injected `EventSubscriber`.

### 15.4 event_id

- uuid4 generated by Eventing primitive at publish time (per Cross-Cutting §5.10).
- Used as SSE `id:` field for resume support.

### 15.5 Last-Event-Id support

- SSE built-in: client auto-reconnects with `Last-Event-Id: <last_id>` header on disconnect.
- Server resumes from `last_id + 1` if event_id still in retention window (30 days).
- Beyond retention: server responds with `event: full_resync` ⇒ client invalidates caches.

### 15.6 `since=` query

Explicit replay request (e.g., on first connection with stored cursor):
```
GET /api/v1/events?since=evt-uuid-1234
```

Server retrieves events from change_log via `ChangeLogReader.list_changes_since(since_event_id, limit)` (read-only contract — Communication does NOT call `append_change`).

### 15.7 Subscription filters

```
GET /api/v1/events?descriptors=cases.added,import.completed
```

Server filters per-client; only sends matching events.

### 15.8 Heartbeat / keepalive

Per R5-4 preserved:
- Server sends SSE comment frame every 5 minutes:
  ```
  : heartbeat
  
  ```
- Keeps connection alive through proxies / firewalls.
- Triggered by `heartbeat.triggered` event (Manifest §4.3 split):
  - Scheduler publishes event every 5 minutes (per Services & Jobs future §5.6 + §6.4 + §10.4).
  - Communication SSE adapter subscribes + forwards as keepalive frame.
  - Communication audit_writer adapter subscribes + writes change_log row (replaces direct rpc_app.record_change).

### 15.9 Reconnection

- SSE built-in auto-reconnect (browser EventSource behavior).
- Reconnect delay: starts at 1s, exponential jitter (uses Reliability `COMMUNICATION_REQUEST_RETRY` policy with longer overall budget per §20).
- `Last-Event-Id` header on reconnect → server resumes.

### 15.10 Epoch mismatch

Per CLI-16 + Architecture §14.11 preserved:
- Server boot generates new epoch UUID.
- Initial SSE message includes epoch:
  ```
  event: epoch
  data: {"epoch": "uuid-new", "generated_at": "..."}
  
  ```
- Client compares with stored `_last_epoch`.
- Mismatch + client had non-empty epoch ⇒ client publishes local `event: full_resync` ⇒ UI invalidates caches.
- First connection (empty epoch) ⇒ no false trigger (CLI-16 preserved).

### 15.11 Full resync

When triggered (epoch mismatch OR event_id beyond retention):
- Server emits `event: full_resync` SSE frame.
- Client invalidates local caches.
- Client refetches authoritative state via API queries (CaseQueryService.list_cases, etc.).
- Client publishes local `cache.invalidated` event for UI to refresh.

### 15.12 Duplicate event handling

- `event_id` unique per published instance.
- Subscriber-side dedup via `idempotency_key` (per Cross-Cutting §5.11).
- SSE replay window may produce duplicates if client's `Last-Event-Id` overlaps server-replayed range.
- Dedup is subscriber's responsibility — Communication transport delivers as-is.

### 15.13 Backpressure

- Per-connected-client send queue (configurable, default 1000 events).
- Slow client → queue grows → at threshold:
  - Drop oldest events with WARN log + `dead_letter.overflow` diagnostic event.
  - OR disconnect client; force resync on reconnect.

### 15.14 Client disconnect cleanup

- On client disconnect (TCP RST, timeout, etc.):
  - SSE adapter detects via send failure.
  - Removes client from `event_subscription_manager` per-client state.
  - Releases per-client send queue.

### 15.15 Auth for event stream

- SSE endpoint requires auth (Bearer token).
- Auth verified at connection setup (auth_middleware).
- Token rotation during active connection: server forces reconnect (sends final `event: token_rotated` then closes).
- AuthenticationError on reconnect → client stops loop (preserved Batch 06 / Snake.md 3.13).

### 15.16 No secrets in event payload

Per Cross-Cutting §10.7 + Architecture §14.17:
- Token / password / API key NEVER in payload.
- `token.rotated` event includes `rotation_id` + `actor`, NOT token value.
- Static check at descriptor declaration time forbids known secret field names.

### 15.17 Bridge from local Eventing primitive to cross-process transport

```python
# In communication/server/adapters/eventing_adapter.py
class EventingSseAdapter:
    """Bridges local Eventing primitive to cross-process SSE transport."""
    
    def __init__(self, event_subscriber: EventSubscriber, sse_manager: SseSubscriptionManager):
        self._sse_manager = sse_manager
        # Subscribe to all cross_process=True descriptors
        for descriptor in EVENT_REGISTRY.cross_process_descriptors():
            event_subscriber.subscribe(descriptor, self._on_event, owner=self)
    
    def _on_event(self, event: EventInstance):
        """Called by Eventing primitive when a cross_process event is published."""
        # Optional PII redaction per descriptor.pii_redaction_required
        if event.descriptor.pii_redaction_required:
            payload_dict = redact(event.payload.model_dump())
        else:
            payload_dict = event.payload.model_dump()
        
        # Forward to all connected SSE clients (filtered per subscription)
        self._sse_manager.broadcast(
            event_id=event.event_id,
            descriptor_name=event.descriptor.name,
            payload=payload_dict,
        )
```

### 15.18 Relationship with change_log / outbox

Per §16:
- SSE delivers events live (sub-100ms latency).
- `change_log` provides replay buffer (30-day retention preserved).
- Reconnect with `Last-Event-Id` → server queries change_log for missed events.
- Beyond retention → full_resync.

### 15.19 SSE chosen as first target (decision recap)

Per Architecture §14.19 + §6.4:
- ✅ SSE for first-implementation.
- ✅ Long-poll `/changes` retained as legacy compat with removal gate.
- ✅ WebSocket deferred (when bidirectional client-to-server push needed).
- ✅ gRPC streaming rejected (deferred per §28).
- ✅ Outbox as Open Question (Cross-Cutting §21.1).

### 15.20 Acceptance for SSE event stream

- [ ] Server-side `cases.added` published → all connected SSE clients receive within 200ms.
- [ ] Client disconnect → reconnect with `Last-Event-Id` → resume without missing events (within retention).
- [ ] Client offline > retention → reconnect → `full_resync` triggered → UI refreshes state.
- [ ] Server epoch change → `full_resync` for clients with non-empty stored epoch (CLI-16 preserved).
- [ ] Subscriber raises in SSE delivery → other clients still receive event (isolation per Cross-Cutting §5.13).
- [ ] PII redaction applied for cross-process delivery (descriptors flagged `pii_redaction_required`).
- [ ] Token NEVER in event payload (static check at descriptor declaration).
- [ ] 5-minute heartbeat preserved (R5-4) — SSE keepalive frame OR explicit `heartbeat.triggered` event.
- [ ] Static check: zero direct `event_bus.publish` in Communication SSE adapter (uses EventSubscriber).
- [ ] Backpressure: slow client → bounded queue → disconnect (no memory exhaustion).
- [ ] Multiple concurrent clients receive same event correctly.

---

## 16. Change Log / Outbox Compatibility Blueprint

### 16.1 change_log retained as Database-owned outbox-like

Per Architecture §15.1 + §15.4 + Manifest §4.1 + §4.5:
- **Database** owns: schema, persist-first invariant (error.md #23), F-001 `_persisted_seq` cursor, F-022 sole producer, F-013 monotonic_ts mandatory, strict INSERT (Batch 06 / Snake.md 3.15), F-007 deque maxlen, 30-day retention.
- **Communication** consumes via Database contract for replay support.

### 16.2 Communication consumes change_log for REPLAY ONLY (read-only)

> **Ownership clarification (mandatory)**:
> - **Application Services** own *requesting* `append_change` writes through the Database audit/change contract for state-changing domain events (per Services & Jobs future §6 — events tied to transaction commit).
> - **Database** owns `change_log` *persistence* + the `append_change(...)` *implementation* + all persistence invariants (error.md #23 persist-first + F-001 + F-022 + F-013).
> - **Communication** owns ONLY: SSE transport, legacy `/changes` replay endpoint, and a **read-only** replay adapter that consumes `list_changes_since(...)`.
> - **Communication MUST NOT** be the owner of `append_change` calls for state-changing domain events. Communication has zero `append_change(...)` call sites in any production code path.

```python
# In communication/server/sse/event_replay.py
class EventReplay:
    """READ-ONLY consumer of Database change_log for SSE replay + legacy /changes fallback.
    
    This class NEVER calls append_change. Writes are owned by Application Services
    calling the Database audit/change contract directly (per Services & Jobs future §6).
    """
    
    def __init__(self, change_log_reader: ChangeLogReader):
        self._reader = change_log_reader   # READ-ONLY contract; no write methods exposed
    
    def list_changes_since(self, since_event_id: str | None, limit: int) → list[ChangeRecord]:
        """Read change_log via Database read contract (NOT raw SQL, NOT a writer)."""
        return self._reader.list_changes_since(since_event_id=since_event_id, limit=limit)
```

### 16.3 SQL writes MOVED out of Communication (ownership recap)

Per Architecture §15.4 + the ownership clarification in §16.2:
- ❌ Current `server/rpc_app.py:~2479` raw SQL `INSERT INTO change_log (seq, kind, monotonic_ts, payload) VALUES (?, ?, ?, ?)` ⇒ **REMOVED from Communication**.
- ✅ The corresponding *write capability* now lives entirely in the Database `append_change(...)` contract; the *callers* of that contract are **Application Services**, NOT Communication. Communication does not see, hold, or proxy this write contract for state-changing domain events.
- All persistence invariants (error.md #23 persist-first + F-001 + F-022 + F-013) owned by Database implementation of the contract.

### 16.4 Database audit/change contract — write side (consumed by Application Services, NOT Communication)

> **Note**: this contract is shown here for cross-reference only — Communication does NOT consume the write side. Application Services own the call sites (per Services & Jobs future §6 + this §16.2). Communication consumes ONLY the READ side (`list_changes_since`) per §16.10 + §16.11.

Per Database future + Architecture §15.4:
```python
class ChangeLogWriter(Protocol):
    """Owned by Database. Called by Application Services post-commit (per Services & Jobs future §6).
    Communication does NOT call this contract."""
    
    def append_change(
        self,
        kind: str,                    # event descriptor name
        payload: dict,                # JSON-serializable
        actor: str,                   # from IdentityContext.user (NOT ContextVar)
        scope: str | None,            # from IdentityContext.scope
        monotonic_ts: int | None = None,  # auto if None
    ) → ChangeRecord: ...             # returns persisted record with seq + event_id

class ChangeLogReader(Protocol):
    """Owned by Database. Consumed by Communication ONLY for SSE replay + legacy /changes."""
    
    def list_changes_since(
        self,
        since_event_id: str | None,
        limit: int,
    ) → list[ChangeRecord]: ...
```

Communication wires only `ChangeLogReader` into `change_log_replay_adapter`. The write side (`ChangeLogWriter` / `append_change`) is wired by Lifecycle into Application Services — never into Communication code paths.

### 16.5 Event ordering / cursor

- `event_id` (uuid4) per record.
- `seq` (monotonic int) per record.
- Database guarantees seq monotonic (preserved F-001 _persisted_seq).
- Replay queries: `WHERE seq > <since_seq> ORDER BY seq ASC LIMIT N`.

### 16.6 30-day retention

Preserved (current trade-off Architecture §15.1 + Communication current §4.4):
- Database periodically purges records older than 30 days.
- Beyond retention: full_resync on client reconnect.

### 16.7 Client offline recovery

Per Architecture §15.5:
1. SSE reconnect with `Last-Event-Id` → server queries change_log for missed events within retention.
2. Beyond retention → server emits `event: full_resync`.
3. Client invalidates caches + refetches state via API queries.

### 16.8 Full resync behavior

Per §15.11:
- Client invalidates local caches.
- Client refetches authoritative state.
- Client publishes local `cache.invalidated` event for UI.

### 16.9 True outbox deferred

Per Cross-Cutting §21.1 Open Question + Architecture §15.10:
- Current `change_log` IS already an outbox-like pattern (events persisted before notify).
- True outbox (separate table + drain process) deferred.
- May be reconsidered if specific events need stronger durability than current best-effort post-commit.

### 16.10 SSE uses change_log for missed event replay (read-only)

Per §15.18:
- SSE adapter: on reconnect with `Last-Event-Id`, the `change_log_replay_adapter` queries change_log via `ChangeLogReader.list_changes_since(...)` (read-only contract).
- Replay events to reconnected client.
- Then continue with live stream.
- **Communication NEVER calls `append_change`** — replay is read-only.

### 16.11 `/changes` legacy compatibility (read-only)

Per §11.3:
- `compatibility/legacy_changes_routes.py` retained until SSE adoption complete.
- Returns same response shape.
- Reads change_log via SAME `ChangeLogReader.list_changes_since(...)` read-only contract.
- 5 MB cap preserved (Batch 06 / Snake.md 3.17).
- Heartbeat preserved (R5-4 — published via event split).
- Removal gated.
- **`/changes` legacy endpoint is read-only** — does NOT call `append_change`.

### 16.12 Legacy `/rpc` shim — must delegate to Application Service path (NOT call append_change directly)

> **Critical**: if a legacy `/rpc` mutation arrives at the compatibility shim, the shim MUST dispatch to the same Application Service that the new endpoint would call (per §11.1 mapping table). The Application Service then performs its normal `append_change` request through the Database contract as part of its post-commit publication.
>
> The legacy shim **MUST NOT** call `append_change` (or any other write side of the change_log contract) directly to "simulate" what the old `rpc_app.py` did. Doing so would re-introduce Communication-owned change_log writes, defeating the §15.4 / §16.2 separation.

Forbidden in legacy `/rpc` shim:
- ❌ `change_log_writer.append_change(...)` direct call.
- ❌ Raw `INSERT INTO change_log` SQL.
- ❌ Building a payload and writing change_log row inside the shim.

Required in legacy `/rpc` shim:
- ✅ Map `(module, function)` to the corresponding Application Service method per §11.1.
- ✅ Build the Application Service input DTO from the legacy `args / kwargs`.
- ✅ Call `application_services.X.method(input=..., context=identity_context)`.
- ✅ Return the result via the legacy tagged-dict response shape.
- ✅ Legacy case-file download calls delegate only to the case-file / FileService path with a concrete `case_id`.
- ✅ If a historical export-download alias used nullable / sentinel `case_id`, the shim normalizes it to the explicit export-download path (`download_export(export_id)` / `GET /api/v1/export/{export_id}/download`) INSIDE compatibility code only; this alias is removal-gated and MUST NOT appear in the typed ApiClient or `/api/v1/...` contract.

### 16.13 Forbidden patterns

- ❌ `rpc_app.py` raw `INSERT INTO change_log` SQL (removed per §15.4).
- ❌ Communication writing SQL anywhere.
- ❌ Caller-publishes events before commit (per Cross-Cutting §7).
- ❌ **Communication code calling `append_change(...)` for state-changing domain events** — this is owned by Application Services calling the Database contract directly (per §16.2 + §16.4).
- ❌ Communication wiring `ChangeLogWriter` into any adapter (only `ChangeLogReader` is wired into `change_log_replay_adapter`).
- ❌ Legacy `/rpc` shim simulating `append_change` directly instead of delegating to the Application Service path (per §16.12).

### 16.14 Acceptance for change_log / outbox

- [ ] Static check: zero `INSERT INTO change_log` SQL in Communication modules.
- [ ] Static check: zero `append_change(...)` call sites in any Communication module (server / client / sse / adapters / compatibility / security / discovery / contracts).
- [ ] Static check: `change_log_replay_adapter` is wired with `ChangeLogReader` Protocol only — never `ChangeLogWriter`.
- [ ] Static check: legacy `/rpc` shim handlers delegate to Application Services (per §11.1 mapping); zero direct `append_change(...)` calls in shim bodies.
- [ ] Static check: any historical export-download compatibility alias is confined to `compatibility/*`, normalized to explicit `download_export(export_id)`, and covered by a removal gate.
- [ ] Application Service publishes a state-changing event ⇒ the Application Service itself requests `append_change` through the Database contract ⇒ change_log row written ⇒ SSE clients receive within 200ms (Communication observed only on the read / forward side).
- [ ] Client reconnect with `Last-Event-Id` ⇒ replays missing events via `ChangeLogReader.list_changes_since(...)`.
- [ ] Client offline > retention ⇒ reconnect triggers `full_resync`.
- [ ] Server boot ⇒ new epoch UUID ⇒ first SSE message includes epoch ⇒ client with stored non-empty epoch triggers full_resync (CLI-16 preserved).
- [ ] 5-min heartbeat preserved (event split: scheduler publishes ⇒ Communication subscribes; Communication does NOT write the heartbeat row directly — the heartbeat-handling Application Service path requests `append_change` via Database contract per Manifest §4.3 + Services & Jobs future §5.6).
- [ ] Legacy `/changes` long-poll still works for unmigrated clients (read-only against `ChangeLogReader`).

---

## 17. Long-Running Jobs Communication Blueprint

### 17.1 Long-running operations identified

Per Architecture §16.1:
| Operation | Typical duration | Long-running |
|-----------|-----------------|--------------|
| Import commit | seconds to minutes | YES |
| Export Excel/iCal | seconds to minutes | YES |
| Auto backup (server-internal) | up to 120s (F-015) | YES |
| Purge deletions (server-internal) | seconds | YES |
| Notification cycle | < 5s typical | NO |
| File upload staging | seconds | sometimes |
| File download | sub-second to seconds | NO |

### 17.2 Job submit endpoint

```
POST /api/v1/{operation_group}/{operation_name}
Body: <OperationRequest>
Returns: 202 Accepted
{
  "job_id": "uuid",
  "status": "pending",
  "submitted_at": "iso8601"
}
```

E.g., `POST /api/v1/import/commit` returns `JobSubmitResponse(job_id, status='pending')`.

### 17.3 Job status endpoint

```
GET /api/v1/jobs/{job_id}
Returns: 200 OK
{
  "job_id": "uuid",
  "status": "pending" | "running" | "completed" | "failed" | "cancelled",
  "progress": {"processed": N, "total": M} | null,
  "result": {...typed result...} | null,
  "error": {...error response...} | null,
  "started_at": "iso8601",
  "finished_at": "iso8601" | null
}
```

OR 404 if job_id unknown / expired.

### 17.4 Job cancel endpoint

```
POST /api/v1/jobs/{job_id}/cancel
Returns: 202 Accepted (cancellation signaled, cooperative)
```

Per Services & Jobs future §22.5: cooperative cancellation (no force-terminate). Server signals CancelToken; job exits at next checkpoint.

### 17.5 Job result retrieval

Once `status='completed'`:
- `GET /api/v1/jobs/{job_id}` returns full result in `result` field.
- Result retained 1 hour after completion (configurable).
- Beyond retention: 410 Gone.

### 17.6 Progress events via SSE

Per §15:
- Job publishes `job.started`, `job.progress` (optional), `job.completed`, `job.failed`, `job.cancelled` events via injected EventPublisher.
- Client subscribes via SSE for live updates.
- Polling fallback always available (`GET /jobs/{job_id}`).

### 17.7 Polling fallback

- Client may poll `GET /jobs/{job_id}` instead of subscribing to SSE.
- Default poll interval: 1s (configurable per UI).
- Server-side rate-limited per token (preserved Batch 05 / Snake.md 3.4+3.8).

### 17.8 Auth / role rules

- Job submit: any authenticated user (authz: scope).
- Job status: job owner OR admin.
- Job cancel: job owner OR admin.
- Forbidden cancellation ⇒ 403.

### 17.9 Idempotency

- Submit endpoint accepts `X-Idempotency-Key` header (preserved CLI-06).
- Same key → returns existing job_id (preserves SRV-02 + F-14).

### 17.10 Cancellation semantics

Per Services & Jobs future §22.7:
- Cancel signals `CancelToken.request()`.
- Job checks `CancelToken.requested` at every checkpoint.
- On cancel: ROLLBACK transaction (if open).
- Returns `CancellationError` (mapped to HTTP 499 OR 200 with `cancelled: true` per Architecture §20.1).

### 17.11 No blocking request threads

Per Architecture §16.11:
- Submit endpoint returns ≤ 100ms (sub-100ms response).
- Long-running execution in WorkerPool (Services-owned).
- HTTP request thread NOT blocked by job execution.

### 17.12 Mapping to Services WorkerPool / JobRegistry

Per Services & Jobs future §10 + §22:
- Each long-running endpoint maps to:
  1. Application Service method that submits to WorkerPool.
  2. WorkerPool returns immediately with handle.
  3. Application Service returns job_id.
- Job lifecycle owned by WorkerPool.
- Status / cancel routed through WorkerPool API.

### 17.13 Timeout behavior

Per Cross-Cutting §15.2 + Services & Jobs future §22.9:
- Per-job-type timeout from Reliability TimeoutPolicy.
- Server-side: WorkerPool enforces.
- Client-side: submit endpoint returns immediately; status polling has its own timeout (default 30s per request).

### 17.14 Error handling

- Submit fails (validation / auth / etc.) → 4xx + structured error.
- Submit succeeds but job fails later → status endpoint returns `status='failed'` + `error` field.
- Job cancelled via timeout → `status='cancelled'` + reason.

### 17.15 Flows per use case

#### Import commit
1. `POST /api/v1/import/commit` → submits to WorkerPool.
2. Returns `{job_id, status: 'pending'}`.
3. WorkerPool runs `ImportApplicationService.commit_import(...)`.
4. Progress events published per batch.
5. On completion: `import.completed` event published post-commit (per Services & Jobs future §11.15).
6. Client polls / subscribes for status.
7. `GET /api/v1/import/jobs/{job_id}` returns final `ImportResult` in `result` field.

#### Export generation
Same pattern.

#### Notification cycle
- Manual run is short (< 5s) → synchronous `POST /api/v1/cycle/run` returns result directly (NOT via job_id).
- Long-running batch processing not applicable here.

#### Backup (server-internal)
- Triggered by SchedulerPort (NOT Communication endpoint).
- No client-facing API.
- Status visible via `BACKUP_CREATED` / `BACKUP_FAILED` SSE events.

#### Purge (server-internal)
- Same as backup — SchedulerPort-triggered.
- `DELETIONS_PURGED` SSE event.

#### Upload staging
- Synchronous if small file.
- Asynchronous (long-running) if large file → uses job pattern.

### 17.16 Forbidden patterns

- ❌ Synchronous wait > 30s on submit endpoint.
- ❌ UI relying on thread internals (UI sees only job_id + events / status).
- ❌ Communication owning job execution (delegates to Services WorkerPool).
- ❌ Job result stored in Communication state.

### 17.17 Acceptance for long-running jobs

- [ ] Job submit returns immediately (< 100ms response).
- [ ] Job status endpoint returns current state.
- [ ] Cancel endpoint signals cancellation; job exits cooperatively.
- [ ] SSE delivers `job.completed` event when job finishes.
- [ ] Long-running import does NOT block other API requests.
- [ ] Static check: no synchronous wait > 30s on any non-streaming endpoint.

---

## 18. Upload / Download Blueprint

### 18.1 Multipart small upload

Per Architecture §17.1 + §17.4:
- Endpoint: `POST /api/v1/files/upload`.
- `Content-Type: multipart/form-data`.
- Default 64 MB body cap (preserved current).
- Files > 64 MB use streaming endpoint.

### 18.2 Chunked / streaming large upload

- Endpoint: `POST /api/v1/files/upload/streaming`.
- `Transfer-Encoding: chunked`.
- Default 1 GB cap (configurable).
- No resumable upload first-implementation (Open Question §31.5).

### 18.3 Shared SMB reference upload

- Endpoint: `POST /api/v1/files/upload/staged`.
- Body: `{smb_path: "//server/share/path/file.pdf"}`.
- Server validates path under staging root via File Safety.
- Server triggers UploadStagingService to stage (without bytes transfer).
- Returns `StagedPath`.

### 18.4 Upload limits

- Default body cap: 64 MB (preserved).
- Streaming cap: 1 GB (configurable via Configuration).
- Per-file cap: 50 MB (preserved current F-14 file count limit at FileService).
- Per-folder cap: 100 MB (preserved current).

### 18.5 Content-Type rules

- Multipart: `multipart/form-data` standard.
- Streaming: `application/octet-stream` for raw bytes.
- Reference: `application/json` body.

### 18.6 File metadata schema

Pydantic models for upload metadata:
```python
class UploadMetadata(BaseModel):
    case_id: int | None = None    # if uploading to specific case
    field_name: str | None = None # which case field this attaches to
    kind: Literal['logo', 'attachment', 'general'] = 'general'
    subfolder: str | None = None
```

### 18.7 Upload token / session

For streaming uploads:
- Server returns `upload_session_id` on initial request.
- Subsequent chunks include `X-Upload-Session-Id`.
- Session expires after 5 minutes inactivity (configurable).

### 18.8 Handoff to UploadStagingService

```python
# In communication/server/routes/files_routes.py
@router.post('/upload')
async def upload_file(
    file: UploadFile,
    metadata: UploadMetadata,
    context: IdentityContext = Depends(get_identity_context),
    app_services: ApplicationServicesAdapter = Depends(get_application_services),
):
    # Communication: receive bytes
    temp_path = await save_to_temp(file)  # bounded streaming write
    
    # Handoff to Services UploadStagingService (per Services & Jobs future §17.2)
    staged_path = app_services.upload_staging.stage_for_upload(
        local_path=temp_path,
        context=context,
    )
    
    return UploadResponse(staged_path=staged_path, metadata=metadata)
```

### 18.9 File Safety validation

Per Manifest §4.6 + §4.18:
- ALL paths validated by File Safety primitive (path containment + sanitization).
- Communication does NOT validate paths directly — delegates to UploadStagingService.

### 18.10 Path traversal prevention

- File Safety primitive sanitizes filename + asserts containment under staging root.
- Filename sanitization preserved (Batch 08 / Snake.md 7.1+7.3+7.4).
- Path containment via `_is_under` (BUG-08 preserved).

### 18.11 Partial upload cleanup

- Multipart fail mid-upload → server discards partial; client retries with same idempotency key.
- Streaming session abandoned → server cleanup after timeout.
- F-024 cleanup categorization preserved (pre-send vs post-send error).

### 18.12 Download authorization

- Both download endpoints require auth.
- `GET /api/v1/files/{case_id}/{filename}` passes `IdentityContext` to the case-file / FileService path for case-scope authorization.
- `GET /api/v1/export/{export_id}/download` passes `IdentityContext` to ExportApplicationService for export-result authorization.
- Communication enforces auth presence and error-envelope mapping; it does NOT overload one download endpoint to authorize the other.

### 18.13 Case attachment download

```
GET /api/v1/files/{case_id}/{filename}
Returns:
  Content-Type: <inferred>
  Content-Disposition: attachment; filename="..."
  (file stream)
```

- Maps `UiServiceGateway.download_file(case_id, filename, context)` to `ApiClient.download_file(case_id, filename, context)`.
- Case-attachment-only contract.
- `case_id` is REQUIRED and MUST be non-null.
- Route delegates to the case-file / FileService path; export-result delivery is forbidden here.

### 18.14 Export result download

```
GET /api/v1/export/{export_id}/download
Returns:
  Content-Type: <inferred>
  Content-Disposition: attachment; filename="..."
  (file stream)
```

- Maps `UiServiceGateway.download_export(export_id, context)` to `ApiClient.download_export(export_id, context)`.
- Export-result-only contract.
- Uses opaque `export_id`; no `case_id`, no filename sentinel, no reuse of the case-file route.
- Route delegates to ExportApplicationService's export-result delivery / authorization path; case-file / FileService is not called.

### 18.15 Separate path-parameter schemas

```python
class CaseFileDownloadPathParams(BaseModel):
    case_id: int
    filename: str

class ExportDownloadPathParams(BaseModel):
    export_id: str
```

GET path parameters are sufficient for both endpoints; no merged `DownloadRequest` with nullable `case_id` exists in the future contract.

### 18.16 Retry / timeout

Per Cross-Cutting §12.1 + §15.2:
- `UPLOAD_STAGING_RETRY` policy (3 attempts × EXPONENTIAL_JITTER).
- `STAGING_PROMOTE_TIMEOUT` (10s with F-009 grace flag).
- `CLEANUP_STAGED_TIMEOUT` (5s — preserves F-013).

### 18.17 Communication transports bytes only

Per Architecture §17.18:
- **Communication**: transports bytes (HTTP body / multipart / streaming).
- **FileService**: owns case-attachment download resolution.
- **ExportApplicationService**: owns export-result delivery / authorization.
- **UploadStagingService**: orchestrates staging lifecycle.
- **File Safety primitive**: validates paths.
- **Database**: stores metadata only (file references in `cases` table).

### 18.18 Forbidden in upload / download

- ❌ Direct `os.path.join` with user input bypassing File Safety.
- ❌ Direct `shutil.copyfile` / `os.replace` in Communication (delegates to UploadStagingService).
- ❌ Storing file bytes in Database.
- ❌ Hardcoded staging paths (Configuration provides via CommunicationConfig).
- ❌ Skipping path containment check.
- ❌ `download_file(case_id=None, ...)` as active future contract text.
- ❌ `download_file(case_id: int | None, ...)` in typed ApiClient / route / Gateway mapping.
- ❌ Export-result download routed through the case-file endpoint.
- ❌ UI constructing raw download URLs instead of calling the Gateway / ApiClient method.

### 18.19 Acceptance for upload / download

- [ ] Upload < 64 MB via multipart succeeds.
- [ ] Upload > 64 MB via streaming succeeds.
- [ ] Reference upload (path on shared SMB) staged correctly.
- [ ] Path traversal attempt → rejected by File Safety.
- [ ] Case attachment download with valid `case_id + filename` calls the case-file / FileService path.
- [ ] Case attachment download rejects missing / null `case_id`.
- [ ] Export download with `export_id` calls ExportApplicationService.
- [ ] Export download does NOT call the case-file / FileService path.
- [ ] Both download endpoints require auth and pass `IdentityContext` to the correct owning Service boundary.
- [ ] Download errors map through the canonical Communication error envelope.
- [ ] Static check: zero active `download_file(case_id=None, ...)` contract text outside explicit historical rejection / resolution notes.
- [ ] Static check: zero active `download_file(case_id: int | None, ...)` signatures for download contracts.
- [ ] Static check: route mapping table contains separate rows for case-file download and export-result download.
- [ ] Static check: any historical export-download compatibility alias is removal-gated inside `compatibility/*` and normalizes to `download_export(export_id)`.
- [ ] Cleanup categorization preserved (pre-send vs post-send error).
- [ ] Static check: zero direct `shutil.copyfile` / `os.replace` in Communication.
- [ ] Static check: zero hardcoded staging paths.

---

## 19. Client Event Stream / Change Listener Blueprint

### 19.1 Replacement for current change_listener.py

**Location**: `communication/client/event_stream_client.py`.

Replaces current `utils/change_listener.py` (293 lines) for new clients. Old `change_listener` retained in `communication/compatibility/legacy_change_listener.py` during migration with removal gate.

### 19.2 SSE client

```python
class EventStreamClient:
    """SSE-based event subscription client."""
    
    def __init__(
        self,
        api_client: ApiClient,
        event_publisher: EventPublisher,
        retry_executor: RetryExecutor,
        breaker_registry: CircuitBreakerRegistry,
        clock: ClockProvider,
    ):
        ...
    
    def start(self, descriptors: tuple[str, ...] | None = None) → None: ...
    def stop(self) → None: ...
    def is_running(self) → bool: ...
    def get_last_event_id(self) → str | None: ...
```

### 19.3 Reconnect

Per §15.9 + Cross-Cutting §12.1:
- SSE built-in auto-reconnect via `Last-Event-Id`.
- Reconnect backoff: `COMMUNICATION_REQUEST_RETRY` policy (longer overall budget).
- AuthenticationError stops loop (preserved Batch 06 / Snake.md 3.13).

### 19.4 Pause / resume

Per current R9-2:
- `RPC_DISABLED` event (in-process) → stream pauses.
- `RPC_ENABLED` event → stream resumes.
- `EventStreamClient` subscribes to these via injected EventSubscriber (one-shot per CL-6).

### 19.5 Generation token

Per CL-5 preserved:
- Per-start increment `_listener_token`.
- Worker thread captures token at start; checks on each loop iteration.
- Token mismatch → exit cleanly.
- Prevents duplicate listeners after rapid stop/start.

### 19.6 Auth failure stops loop

Per Batch 06 / Snake.md 3.13 preserved:
- 401 / 403 from SSE → AuthenticationError raised.
- Stream stops.
- `RPC_DISABLED` event published (UI shows "auth required").

### 19.7 Dispatch to local Eventing primitive

Received SSE events:
1. Parse SSE frame → event_id + descriptor_name + payload.
2. Lookup descriptor in EVENT_REGISTRY.
3. Construct `EventInstance`.
4. Publish locally via injected `EventPublisher.publish(event)`.
5. Local subscribers receive (UI refresh, etc.).

### 19.8 Deferred publish

Per CL preserved + Cross-Cutting §5.5:
- `EventStreamClient` releases its loop iteration BEFORE invoking subscribers (deferred publish via local EventPublisher).
- Subscriber invocation happens on main thread (Eventing primitive marshalls).
- Slow subscriber → does NOT block event stream loop.

### 19.9 Destroyed UI subscriber behavior

Delegated to Eventing primitive + UI adapter (per Cross-Cutting §5.17):
- UI adapter handles destroyed-widget guard at delivery time.
- EventStreamClient does NOT special-case (Eventing primitive owns).

### 19.10 `/changes` fallback

Per §11.3:
- `compatibility/legacy_change_listener.py` retained for unmigrated clients.
- `EventStreamClient` does NOT use long-poll — purely SSE.

### 19.11 Compatibility with existing event names during migration

- Event descriptor names match Cross-Cutting §6.1 (`cases.added`, `import.completed`, etc.).
- During migration: new SSE event names match old `event_bus` names where possible (via descriptor.name).
- Breaking changes deferred to next major version.

### 19.12 Acceptance for event stream client

- [ ] SSE client connects → receives events → re-publishes locally via EventPublisher.
- [ ] Reconnect with `Last-Event-Id` resumes stream.
- [ ] AuthenticationError stops loop (preserved Batch 06 / Snake.md 3.13).
- [ ] Generation token prevents duplicate listeners (CL-5 preserved).
- [ ] One-shot RPC_DISABLED / RPC_ENABLED subscription (CL-6 preserved).
- [ ] Deferred publish: slow subscriber does NOT block loop.
- [ ] Destroyed widget handling delegated to Eventing primitive + UI adapter.

---

## 20. Reliability Consumption Blueprint

### 20.1 Reliability primitive consumption

Per Cross-Cutting Primitives §11 + §15 + Architecture §18:
- Communication consumes injected: `RetryExecutor`, `CircuitBreakerRegistry`, `FailureClassifier`.
- Communication does NOT implement Reliability primitive internals.

### 20.2 Operation → policy mapping

| Operation | Retry policy | Timeout policy | Breaker name |
|-----------|--------------|----------------|--------------|
| Generic API request (client → server) | `COMMUNICATION_REQUEST_RETRY` | `RPC_DEFAULT_TIMEOUT` (30s) or `LONG_TIMEOUTS` per method | `comm.rpc_default` |
| SSE event stream reconnect | `COMMUNICATION_REQUEST_RETRY` (with longer overall budget) | (long-running stream; per-message no specific timeout) | `comm.events_sse` |
| Long-poll `/changes` legacy | `COMMUNICATION_REQUEST_RETRY` | `CHANGE_LOG_POLL_TIMEOUT` (30s) | `comm.changes_poll` |
| Upload staging | `UPLOAD_STAGING_RETRY` | `STAGING_PROMOTE_TIMEOUT` (10s) + `CLEANUP_STAGED_TIMEOUT` (5s) | `comm.upload_staging` |
| Token refresh | `NO_RETRY` (deterministic; user reconfigures) | (uses `RPC_DEFAULT_TIMEOUT`) | `comm.rpc_default` |
| Pairing request | `NO_RETRY` (rate-limited at server; client-side retry would exceed limits) | `RPC_DEFAULT_TIMEOUT` | (none specific) |
| Validation / business errors | `NO_RETRY` (deterministic) | N/A | N/A |

### 20.3 Client request retry

```python
# In communication/client/api_client.py
result = self.retry_executor.execute(
    callable=lambda: self._do_http_post(url, json=payload, headers=headers),
    policy=self.retry_policy_registry.get('COMMUNICATION_REQUEST_RETRY'),
)
```

### 20.4 SSE reconnect retry

```python
# In communication/client/event_stream_client.py
self.retry_executor.execute(
    callable=lambda: self._open_sse_connection(headers={'Last-Event-Id': last_id}),
    policy=COMMUNICATION_REQUEST_RETRY_LONG_BUDGET,
)
```

### 20.5 Upload / download retry

```python
# In communication/client/upload_client.py
self.retry_executor.execute(
    callable=lambda: self._stage_via_api(local_path),
    policy=UPLOAD_STAGING_RETRY,
)
```

### 20.6 Token refresh retry

`NO_RETRY` policy — token refresh is deterministic; failure means user must reconfigure.

### 20.7 Server unavailable circuit breaker

Per Cross-Cutting §14.7 + Architecture §18.8:
- Per-channel breakers registered:
  - `comm.rpc_default` (generic API).
  - `comm.events_sse` (SSE stream).
  - `comm.changes_poll` (legacy long-poll).
  - `comm.upload_staging` (file upload channel).
- Reliability primitive opens breaker after threshold (preserved 5 failures + 300s cooldown).
- Open breaker → fail-fast on subsequent requests with `CircuitOpenError`.

### 20.8 Auth bypass breaker

Preserved Batch 10:
- `AuthenticationError` → `AUTHENTICATION_FAILED` category.
- `bypass_breaker=True` per default classifier registration.
- Token revocation does NOT trip breaker; user reconfigures.

### 20.9 Timeout policies (registry)

Per Cross-Cutting §15.2:
- `RPC_DEFAULT_TIMEOUT` (30s) for standard requests.
- `LONG_TIMEOUTS` per method (preserved current values: import_writer.write 300s, excel_importer.read_file 600s, etc.).
- `CHANGE_LOG_POLL_TIMEOUT` (30s) for legacy long-poll.
- `SHARE_PROBE_TIMEOUT` (5s) for upload share probe.
- `STAGING_PROMOTE_TIMEOUT` (10s) for atomic rename (with F-009 grace flag).
- `CLEANUP_STAGED_TIMEOUT` (5s) for staging cleanup.

### 20.10 Failure classification

Per Cross-Cutting §13:
- `FailureClassifier.classify(exception) → FailureCategory` typed.
- Communication uses for retry decision + breaker counting.

### 20.11 Retry exhaustion

- `RetryBudgetExhaustedError(final_exception, attempts_made, elapsed)` raised.
- Communication wraps in typed `CommunicationUnavailableError` (per Architecture §20.1).
- Surfaces to caller; UI shows degraded state.

### 20.12 User-visible connection state

Per Architecture §10.9 + §21.9:
- `RPC_DISABLED` event published when communication degraded.
- `RPC_ENABLED` published when restored.
- UI subscribes via injected EventSubscriber.

### 20.13 No ad-hoc retries

Per §3.1:
- Static check: zero `for attempt in range(...)` retry loops in Communication modules.
- Static check: zero `time.sleep(...)` between exception and retry.
- Static check: zero module-level `breaker = CircuitBreaker(...)`.

### 20.14 Acceptance for Reliability consumption

- [ ] Static check: zero `for attempt in range(...)` in Communication.
- [ ] Static check: zero `time.sleep(` near retry patterns.
- [ ] Static check: zero module-level `breaker = CircuitBreaker(`.
- [ ] Static check: zero `from utils.circuit_breaker import` in Communication consumers.
- [ ] Test: client retry uses `COMMUNICATION_REQUEST_RETRY` via injected RetryExecutor.
- [ ] Test: AuthenticationError → bypass_breaker; raises immediately; loop stops.
- [ ] Test: ValidationError → no retry, no breaker count.
- [ ] Test: per-channel breaker opens after threshold; subsequent requests fail-fast with CircuitOpenError.

---

## 21. Error Mapping Blueprint

### 21.1 Internal error → wire error mapping

Per Architecture §20.1:

| Internal error | Wire error code | HTTP status | Retry? | UI message owner |
|----------------|-----------------|-------------|--------|------------------|
| `ServiceInputInvalidError` | `VALIDATION_FAILED` | 400 | NO | UI displays field errors |
| `VersionConflictError` | `VERSION_CONFLICT` | 409 | NO (caller refreshes) | UI prompts reload + retry |
| `CaseNotFoundError` | `NOT_FOUND` | 404 | NO | UI shows "case not found" |
| `RestoreWindowExpiredError` | `RESTORE_EXPIRED` | 410 | NO | UI shows "restore window expired" |
| `AuthenticationError` | `AUTH_INVALID` | 401 | NO (bypass breaker) | UI prompts re-auth |
| `AuthorizationDeniedError` | `AUTHZ_DENIED` | 403 | NO | UI shows "no permission" |
| `IdentityRequiredError` | `IDENTITY_REQUIRED` | 401 | NO | UI prompts auth |
| `BackupRequiredError` | `BACKUP_FAILED` | 503 | NO | UI shows "backup unavailable; check disk" |
| `StaleSnapshotError` | `STALE_SNAPSHOT` | 409 | NO (re-analyze) | UI prompts re-analyze import |
| `ImportFailedError` | `IMPORT_FAILED` | 500 | NO | UI shows error + backup path |
| `CancellationError` | `CANCELLED` | 499 OR 200 with `cancelled: true` | NO | UI shows "cancelled" |
| `DispatcherError` | `DISPATCH_FAILED` | 500 | per BL classification | Logging captures |
| `DatabaseUnavailableError` | `DB_UNAVAILABLE` | 503 | YES (after Retry-After) | UI shows "service degraded" |
| `RetryBudgetExhaustedError` | `RETRY_EXHAUSTED` | 503 | NO | UI shows "operation failed; retry later" |
| `CircuitOpenError` | `SERVICE_DEGRADED` | 503 | YES (after Retry-After=cooldown) | UI shows "service temporarily unavailable" |
| `TimeoutExhaustedError` | `TIMEOUT` | 504 OR 408 | YES (idempotent only) | UI shows "operation took too long" |
| `RateLimitExceededError` | `RATE_LIMITED` | 429 + Retry-After | YES (after Retry-After) | UI shows "too many requests" |
| `BodyTooLargeError` | `PAYLOAD_TOO_LARGE` | 413 | NO | UI shows "file too large; use streaming" |
| `JsonPathologyError` | `MALFORMED_REQUEST` | 400 | NO | UI shows "request malformed" |
| `EpochMismatchError` | `EPOCH_MISMATCH` | (SSE event) | N/A | Client triggers full_resync |
| `CertificateMismatchError` (client) | `CERT_MISMATCH` | (SSL error) | NO (fail-closed) | UI shows "server cert changed; verify trust" |
| `CommunicationUnavailableError` (client) | `COMM_UNAVAILABLE` | (network error) | YES (after backoff) | UI shows "server unreachable" |
| `JobNotFoundError` | `JOB_NOT_FOUND` | 404 | NO | UI shows "job not found" |
| `ServerStartingError` (readiness gate rejection during startup, per §24a) | `SERVER_STARTING` | 503 | YES (Retry-After=5s default) | UI shows "server starting; please retry shortly" |
| `ServerStoppingError` (readiness gate rejection during shutdown, per §24a) | `SERVER_STOPPING` | 503 | YES (Retry-After=30s default) | UI shows "server is shutting down" |
| `ServerInitError` (R6-13 init_error active — readiness gate rejection due to initialization failure, per §24a) | `SERVER_NOT_READY` | 503 (R6-13 preserved) | YES (Retry-After=30s default) | UI shows "server not ready; contact support" |
| `UnknownError` (any uncaught) | `INTERNAL_ERROR` | 500 + correlation_id | NO | UI shows "internal error; contact support" |

### 21.2 Error response shape (single shape per Architecture §8.4)

```json
{
  "error": {
    "code": "VERSION_CONFLICT",
    "message": "Case has been modified by another user. Please reload and try again.",
    "correlation_id": "uuid",
    "details": {
      "case_id": 42,
      "expected_version": 5,
      "actual_version": 7
    }
  }
}
```

### 21.3 No internal traceback leaked

Per Batch 05 / Snake.md 3.5 preserved:
- Whitelist allowed exception classes (typed Service errors).
- Unknown exception → generic `RuntimeError` + correlation_id.
- Server traceback logged ONLY in server logs (with correlation_id for cross-reference via Logging primitive).
- Wire response: only `code` + `message` + `correlation_id` + safe `details`.

### 21.4 Generic 401 / 403 / 404

Per SRV-11 preserved:
- 401: token invalid / missing / expired → generic message (no info leak).
- 403: authz denied → generic "no permission" (no resource enumeration).
- 404: resource not found → generic (no auth status leak).

### 21.5 Retry-After header

- 429 (rate limit): `Retry-After: <seconds>` based on bucket reset.
- 503 (service unavailable): `Retry-After: <seconds>` per breaker cooldown OR exponential backoff.
- 503 (transient DB): `Retry-After: 2` (preserved current behavior).
- Honored by client per Reliability `COMMUNICATION_REQUEST_RETRY` (preserved Batch 06 / Snake.md 3.12 — only upward).

### 21.6 Acceptance for error mapping

- [ ] Each row in §21.1 table has integration test verifying mapping.
- [ ] Server traceback NEVER appears in wire response body.
- [ ] correlation_id appears in both server log AND client error response.
- [ ] 429 / 503 include Retry-After header.
- [ ] Client honors Retry-After upward only.
- [ ] Static check: zero `traceback.format_exc()` in error response builders.

---

## 22. Security / Hardening Blueprint

### 22.1 TLS required

- All non-loopback traffic over HTTPS.
- F-26 plaintext HTTP refuse on non-loopback (preserved).
- Loopback (127.0.0.1) may use HTTP for diagnostics / local-only endpoints.

### 22.2 Cert pinning

Per §14 + Architecture §19.2.

### 22.3 Token handling

Per §13.

### 22.4 Token redaction

Per §19.18 + Cross-Cutting §10.7:
- Logging primitive scrubs token-like patterns.
- Communication does NOT log raw tokens.
- Static check: zero `logger.X(...)` containing token variable.

### 22.5 Request size limits

Per §6.1:
- Default 64 MB body cap (preserved Batch 05 / Snake.md 3.2).
- Streaming endpoints opt-out with explicit consent.
- 413 on cap exceeded.

### 22.6 Rate limiting

Per §6.3:
- Per-IP 30 RPS pre-auth (preserved F-045).
- Per-token post-auth (preserved Batch 05 / Snake.md 3.4+3.8).
- Idempotency cache 1h TTL (preserved SRV-02).
- LAN discovery SRV-04 1/3 RPS.
- Invite decode INV-01 30/60s.

### 22.7 Pairing invite hardening

Per §13.8 + Architecture §22.3:
- 4-layer protection preserved (CRC32 + HMAC + Expiry + Rate-limit).
- F-25 HMAC deprecation cutover enforced.

### 22.8 LAN discovery hardening

Per Architecture §22.2:
- UDP 8766 + magic byte filter.
- SRV-04 rate limit.
- SRV-13 SO_EXCLUSIVEADDRUSE.
- F-012 dedup.
- Token NEVER in discovery channel.

### 22.9 Allowed host / bind behavior

- Server binds to specific interface (configured via `CommunicationConfig.bind_host`) OR 0.0.0.0 (LAN-wide).
- LAN-wide exposure: documented as security responsibility of network admin.
- Cert pinning + token + TLS all required.

### 22.10 CORS / CSRF stance

Per Architecture §19.8 + §19.10:
- API designed for native desktop client (no browser).
- CORS not applicable.
- CSRF not applicable (Bearer token in header, not cookie).
- If browser UI added later: explicit CORS whitelist + CSRF protection (Open Question §31.7).

### 22.11 Replay protection

- `X-Idempotency-Key` for non-idempotent requests (preserved CLI-06).
- Server caches `(token_id, idempotency_key) → response` (preserved SRV-02).
- Cache TTL 1h.
- Cache cleared on token rotation (preserved F-14).

### 22.12 Audit of auth failures

- Per failed auth: log ERROR + correlation_id (Logging primitive).
- Sentry forwarding (preserved Batch 07 / Snake.md 6.7).
- `audit_log.failure` event (canonical lowercase per Cross-Cutting §6.1; **Semantic A only** per Batch 19F split — audit-row WRITE threshold via BUG-06 atomic latch; **Database publishes**, not Communication; per Manifest §4.1). Communication's role is to write the audit row via Database's AuditWriter; if the write fails persistently, Database's BUG-06 latch trips and Database publishes the canonical event. Legacy macro `AUDIT_LOG_FAILURE` is current-code wording only.

### 22.13 No secrets in payload / events / logs

Per §19.18 + Cross-Cutting §10.7:
- Tokens, passwords, API keys NEVER serialized in:
  - Event payloads (descriptor declaration check).
  - Log lines (Logging primitive scrubs).
  - URL parameters (static check on URL builders).

### 22.14 Security tests

- TLS handshake with valid cert → success.
- TLS handshake with invalid fingerprint → SSLError; body NEVER sent.
- HTTP request on non-loopback → refused (F-26 preserved).
- Bearer token absent → 401 generic (no info leak).
- Bearer token timing attack → constant-time mitigates (statistical test).
- Pairing invite: tampered HMAC → InviteError.
- Pairing invite: expired → InviteExpiredError.
- Invite decode rate limit → InviteRateLimitError.
- LAN discovery: token NEVER in payload (static + integration).
- Idempotency cache: token rotation → cache cleared.
- Per-IP rate limit → 429 above 30 RPS.
- Body > 64 MB → 413.
- JSON pathology → 400 before materialization.
- Token NEVER in log line (static check).
- Token NEVER in event payload (descriptor declaration check).
- Token NEVER in URL (URL builder static check).

### 22.15 Acceptance for security / hardening

- [ ] All §22.14 tests pass.
- [ ] Static check: zero token-like field names in event payload Pydantic models.
- [ ] Static check: zero raw token logging in any Communication module.
- [ ] Static check: zero `Authorization=...` in URL strings.
- [ ] F-25 HMAC deprecation cutover enforced (test passes after cutover date).

---

## 23. LAN Discovery / Pairing / Setup Blueprint

### 23.1 Discovery advertise / probe

**Location**: `communication/discovery/lan_discovery.py` (moved from `utils/lan_discovery.py`).

Per Architecture §22.1-22.2:
- UDP port 8766.
- Magic byte filter.
- SRV-04 rate limit (1 RPS / 3 RPS burst).
- SRV-13 SO_EXCLUSIVEADDRUSE on Windows.
- F-012 `(host, port, sender_ip)` dedup.
- Multi-interface arming.
- Token NEVER in discovery channel.

### 23.2 Manual server URL

- UI provides "enter server URL" form when discovery fails.
- URL validated (scheme + host + port).
- TLS pinning still required.

### 23.3 Invite link flow

**Location**: `communication/security/pairing.py` (moved from `utils/invite.py`).

Per §13.8 + Architecture §22.3:
- Pairing URI format: `tradem://v1/?h=...&p=...&t=...&f=...&u=...&s=...&l=...&v=...&e=...&g=...&c=...`.
- Client decodes invite, extracts:
  - Server host + port.
  - Token.
  - Cert fingerprint.
  - Expiry.
  - HMAC verification.
- Stores token via SecretProvider.
- Stores cert fingerprint via Configuration.

### 23.4 Fingerprint validation

Per §14.4 + §14.5.

### 23.5 Pairing token validation

- Token from invite URI.
- Stored encrypted (3-tier preserved).
- Verified against server's per-client registry.

### 23.6 Expiry / rate limit

- Invite expiry: per `e=...` field.
- INV-01 30/60s decode rate limit (preserved).
- Distinct `InviteExpiredError` + `InviteRateLimitError`.

### 23.7 check_dns default

SRV-14 preserved: `check_dns=False` default.

### 23.8 Unsafe mode prohibition

- F-26 plaintext HTTP refuse (preserved).
- Self-signed bypass NOT allowed (cert pinning required).

### 23.9 Configuration storage handoff

Per Configuration future §6:
- Token → `SecretProvider.set('communication.token', ...)`.
- Cert fingerprint → `app_config.set('communication.tls_fingerprint', ...)` (NOT secret; visible config).
- Server URL → `app_config.set('communication.server_url', ...)`.

### 23.10 UI wizard boundary

Per process rule §15:
- UI/future owns wizard presentation.
- Communication owns invite codec + pairing transport.
- UI consumes Communication via injected `ApiClient.pair(invite_uri)` method.

### 23.11 Lifecycle boot relationship

Per process rule §15:
- Lifecycle/future owns when first-run setup runs.
- Communication exposes `is_paired() → bool` for Lifecycle to check.

### 23.12 Acceptance for LAN discovery / pairing

- [ ] UDP broadcast on port 8766 returns server announce within 1s on LAN.
- [ ] SRV-04 rate limit prevents > 3 RPS bursts.
- [ ] Invite URI decode + verify + rate-limit (4-layer preserved).
- [ ] F-25 HMAC enforced after cutover date.
- [ ] Token NEVER in discovery channel (static check on broadcast payload).
- [ ] Manual URL entry fallback works when discovery fails.

---

## 24a. Readiness Gate Middleware Blueprint (RCG-003 / F-011 reconciliation; canonical per Architecture §23.11 + Lifecycle Architecture §21.3.1 + Lifecycle Blueprint §10.5–§10.12)

> **هذا قِسم إِلزامي** — Communication's enforcement of the readiness gate. The gate state is owned by Lifecycle (single source); Communication's route handlers consume the read-only `ReadinessGateView` Protocol and reject protected endpoints with the canonical 503 envelope while readiness is false. This section closes RCG-003 / F-011: Lifecycle issued the directive in §21.3.1; Communication now formally implements + tests it.

### 24a.1 Readiness gate consumption — `ReadinessGateView` injection

**Location**: route handlers + middleware throughout `communication/api/` consume an injected `ReadinessGateView` Protocol owned by Lifecycle (per Lifecycle Blueprint §10.5).

```
# Communication's API composition root receives ReadinessGateView via DI from Lifecycle:
class CommunicationCompose:
    def __init__(self, readiness_gate: ReadinessGateView, ...):
        self._readiness_gate = readiness_gate
        ...
```

`ReadinessGateView` Protocol (Lifecycle-owned, read-only):
```
class ReadinessGateView(Protocol):
    def is_ready(self) -> bool: ...
    def current_state(self) -> ReadinessState: ...   # STARTING | READY | STOPPING | (FAILED if applicable)
```

Forbidden in Communication:
- ❌ Communication does NOT define its own `is_ready: bool` flag.
- ❌ Communication does NOT subscribe to lifecycle phase events to compute readiness.
- ❌ Communication does NOT read `LifecycleHandle` internals; only `ReadinessGateView`.

### 24a.2 Route classification (closed list)

Every route in Communication's HTTP surface is classified into exactly one of four categories. The classification lives in the route registration table (`communication/api/routes.py` or equivalent):

| Class | Allowed during STARTING | Auth required | Examples |
|-------|-------------------------|----------------|----------|
| `PUBLIC_HEALTH` | ✅ Yes | Public (rate-limited) | `GET /health`, `GET /health/live`, `GET /health/ready` |
| `DIAGNOSTIC_CONDITIONAL` | ⚠ Yes — only if Configuration `endpoint.<name>.during_starting=true` AND admin-auth | Admin | `GET /api/v1/diagnostics`, `GET /api/v1/metrics` |
| `PROTECTED_BUSINESS` | ❌ No — return 503 SERVER_STARTING / SERVER_STOPPING / SERVER_NOT_READY | per route | All `POST/PATCH/DELETE/GET /api/v1/*` business endpoints + SSE `/events` |
| `LEGACY_COMPATIBILITY` | ❌ No — same readiness gate as `PROTECTED_BUSINESS` | per legacy route | Legacy `/rpc`, legacy `/changes` |

Route registration: every route declares its `readiness_class` literal at registration time. CI static check (per §24a.7) enforces classification — no route may register without a `readiness_class`.

### 24a.3 Middleware — `ReadinessGateMiddleware`

**Location**: `communication/api/middleware/readiness_gate.py`.

```
class ReadinessGateMiddleware:
    """Per-request middleware that enforces the readiness gate.

    Mounted before auth + business middleware in the Communication request pipeline.
    Reads `ReadinessGateView` (Lifecycle-owned, single source) — never maintains own flag.
    """

    def __init__(
        self,
        readiness_gate: ReadinessGateView,
        diagnostic_id_generator: DiagnosticIdGenerator,   # Logging-owned
        event_publisher: EventPublisher,                  # Cross-Cutting Eventing
        config: ReadinessGateConfig,                      # Configuration-typed
    ):
        ...

    async def __call__(self, request, route_meta, call_next) -> Response:
        # 1. Health / diagnostic-conditional routes: pass through (handler emits 503 with state itself).
        if route_meta.readiness_class == 'PUBLIC_HEALTH':
            return await call_next(request)
        if route_meta.readiness_class == 'DIAGNOSTIC_CONDITIONAL':
            if not self._config.allow_during_starting(route_meta.name):
                if not self._readiness_gate.is_ready():
                    return self._build_503(...)
            return await call_next(request)

        # 2. PROTECTED_BUSINESS + LEGACY_COMPATIBILITY: enforce gate.
        if not self._readiness_gate.is_ready():
            state = self._readiness_gate.current_state()
            return self._build_503_for_state(state, request, route_meta)

        # Readiness true → continue to auth + business.
        return await call_next(request)
```

The middleware is mounted **before** auth + business middleware so a non-ready route never reaches Application Service code paths.

### 24a.4 503 response builder — canonical wire envelope

```
def _build_503_for_state(state: ReadinessState, request, route_meta) -> JsonResponse:
    if state == ReadinessState.STARTING:
        wire_code = 'SERVER_STARTING'
        retry_after = self._config.retry_after_starting_seconds  # default 5
        message = 'Server is starting; please retry shortly.'
    elif state == ReadinessState.STOPPING:
        wire_code = 'SERVER_STOPPING'
        retry_after = self._config.retry_after_stopping_seconds  # default 30
        message = 'Server is shutting down; please retry against another instance or after restart.'
    elif state == ReadinessState.FAILED:  # init_error active per F-044 / R6-13
        wire_code = 'SERVER_NOT_READY'
        retry_after = self._config.retry_after_not_ready_seconds  # default 30
        message = 'Server is not ready. Please retry after restart.'
    else:
        # Defensive fallback — should never happen if ReadinessGateView is honored.
        wire_code = 'SERVER_NOT_READY'
        retry_after = 30
        message = 'Server is not ready.'

    diagnostic_id = self._diagnostic_id_generator.new()
    # EventNames.LIFECYCLE_READINESS_GATE_REJECTED is the canonical symbolic constant per Cross-Cutting Blueprint §7.4.1; raw string literal is forbidden at publish call sites per §3.3.
    self._event_publisher.publish(
        event_name=EventNames.LIFECYCLE_READINESS_GATE_REJECTED,
        payload=LifecycleReadinessGateRejectedEvent(
            requested_path=route_meta.path,
            current_state=state.name,
        ),
    )
    return JsonResponse(
        status_code=503,
        headers={'Retry-After': str(retry_after)},
        body={
            'error': {
                'code': wire_code,
                'message': message,
                'diagnostic_id': diagnostic_id,
                'retry_after_seconds': retry_after,
                'correlation_id': request.correlation_id,
            },
        },
    )
```

**Init-error reason isolation** (per Architecture §23.11.6 + Lifecycle Architecture §21.3.1): the protected-endpoint 503 body NEVER includes `init_error` reason text. Only `/health` + `/ready` handlers (which read Logging's `HealthAssessor` payload directly) may include `init_error` in the body — those handlers do not go through this middleware path.

### 24a.5 SSE `/events` integration

Per Architecture §23.11.7:
- SSE `/events` route is classified `PROTECTED_BUSINESS`.
- Subscribe attempt before readiness true → middleware returns 503 SERVER_STARTING; no SSE stream opens; Connection header closed.
- After readiness true → SSE handler opens stream; subscribes to local Eventing primitive.
- Shutdown begins (readiness flips to STOPPING) → middleware rejects new subscriptions with 503 SERVER_STOPPING; existing open streams emit a final `lifecycle.shutdown.started` typed event then close gracefully (per Architecture §23.11.7 + Lifecycle Architecture §21.9 + Cross-Cutting Architecture §6.6 lifecycle.* events).
- Existing streams during init_error reset (FAILED) → emit `lifecycle.startup_failed` event then close.

### 24a.6 Legacy `/rpc` + legacy `/changes` integration

Per Architecture §23.11.8 + §23.11.9:
- Legacy `/rpc` route is classified `LEGACY_COMPATIBILITY`. Middleware applies the same readiness gate; before readiness true → 503 with the canonical envelope. The legacy `/rpc` JSON-RPC fault response uses the same `error.code` taxonomy so legacy clients receive `SERVER_STARTING` / `SERVER_STOPPING` / `SERVER_NOT_READY` as the wire code. `_RemoteModule` proxy bypass forbidden (per Lifecycle Architecture §24.x removal gate).
- Legacy `/changes` route is classified `LEGACY_COMPATIBILITY`. Middleware applies the same gate; before readiness true → 503 with canonical envelope. No partial epoch / change_log state is exposed before readiness.
- Removal-gate behavior preserved: when the legacy shims retire (per §28 of this blueprint), their route registrations disappear; the readiness-gate middleware does not require modification (it operates on the closed-list `readiness_class` of registered routes).

### 24a.7 Acceptance + static checks

- [ ] **Test (protected business)**: `POST /api/v1/cases` before readiness true → 503; body contains `error.code='SERVER_STARTING'` + `Retry-After=5` header + `diagnostic_id` + `correlation_id`; body does NOT contain `init_error`.
- [ ] **Test (SSE)**: `GET /events` (Accept: text/event-stream) before readiness true → 503 SERVER_STARTING; no SSE handshake completed.
- [ ] **Test (legacy /rpc)**: `POST /rpc` (any method) before readiness true → 503 SERVER_STARTING; legacy fault envelope uses canonical `error.code`.
- [ ] **Test (legacy /changes)**: `GET /changes?since=...` before readiness true → 503 SERVER_STARTING; no partial change_log state in body.
- [ ] **Test (allowed during STARTING)**: `GET /health` + `GET /health/ready` accessible during STARTING; bodies may include `init_error` reason for operator visibility.
- [ ] **Test (conditional during STARTING)**: `GET /api/v1/diagnostics` returns 503 SERVER_STARTING when Configuration `endpoint.diagnostic.during_starting=false`; returns 200 (admin-auth-required) when flag enabled.
- [ ] **Test (init_error)**: Phase 5 DB init fails → `InitState.set('db init error')` → `/cases` request returns 503 with `error.code='SERVER_NOT_READY'` (not `SERVER_STARTING`); body does NOT include the raw init_error reason.
- [ ] **Test (shutdown)**: Lifecycle begins shutdown → readiness flips to STOPPING → new `POST /api/v1/cases` request returns 503 with `error.code='SERVER_STOPPING'` + `Retry-After=30`; existing SSE stream receives `lifecycle.shutdown.started` event then closes.
- [ ] **Test (readiness true)**: after Phase 9 readiness=true, `POST /api/v1/cases` proceeds to auth + business flow normally; middleware passes through with no 503.
- [ ] **Test (rejection logging)**: every readiness-rejection emits `lifecycle.readiness_gate.rejected` event (Logging primitive subscriber consumes); event payload contains `requested_path` + `current_state` + `correlation_id` + `diagnostic_id`; body of HTTP response and event payload do NOT contain request body / headers / sensitive fields.
- [ ] **Static check (route classification)**: every route in `communication/api/routes.py` has a `readiness_class` literal (one of the four allowed values); CI fails build if any route is registered without classification.
- [ ] **Static check (no parallel readiness flag)**: zero `bool _is_ready` / `self._ready_flag` / `_readiness_state` module-level state in `communication/api/` (CI grep + AST). Communication consumes only `ReadinessGateView`.
- [ ] **Static check (canonical wire codes)**: every readiness-rejection envelope construction in Communication uses one of the three canonical codes (`SERVER_STARTING` / `SERVER_STOPPING` / `SERVER_NOT_READY`); CI grep blocks `'NOT_READY'` / `'STARTUP_IN_PROGRESS'` / other variants in 503-builder code paths.
- [ ] **Static check (init_error isolation)**: protected-endpoint 503 builder code paths must NOT reference `init_error` field in the body construction (CI grep + AST); only `/health` + `/ready` handlers may include init_error.
- [ ] **Static check (Retry-After)**: every 503 response constructed by the readiness gate middleware sets the `Retry-After` HTTP header; CI test injects all three states (STARTING / STOPPING / NOT_READY) and verifies header present in every response.

---

## 24. Health / Watchdog / Diagnostics Blueprint

### 24.1 /health liveness / readiness

Per Architecture §23 + §23.11:
- `GET /health` (combined): 200 OK if ready; 503 (`SERVER_STARTING` / `SERVER_STOPPING` / `SERVER_NOT_READY` per state) if not ready.
- `GET /health/live` (liveness only): 200 OK if process alive (independent of readiness).
- `GET /health/ready` (readiness): 200 OK if DB connected + scheduler started + etc.; 503 with canonical envelope otherwise.

`/health` and `/ready` handlers are classified `PUBLIC_HEALTH` and bypass the protected-endpoint readiness gate middleware (per §24a.2). They read Logging's `HealthAssessor` payload directly and MAY include the `init_error` reason in the body for operator visibility (R6-13 preserved). All other endpoints follow the readiness gate per §24a.

Response shape:
```json
{
  "status": "ok" | "degraded" | "starting" | "stopping" | "not_ready",
  "uptime_seconds": N,
  "version": "x.y.z",
  "init_error": null | "..."
}
```

R6-13 preserved: 503 + `init_error` when DB init failed (visible only on `/health` + `/ready`, never on protected endpoints — see §24a.4 + Architecture §23.11.6).

### 24.2 DB health degraded signal

Per Manifest §4.13 + §5:
- Database publishes `db.health_degraded` event when disk threshold crossed (preserved error.md #28).
- Communication SSE forwards to clients.
- UI subscribes for status indicator.

### 24.3 Communication health vs Services health

- **Communication health**: transport reachable, auth working, TLS valid.
- **Services health**: scheduler running, jobs not stuck, dead-letter not overflowing.
- Separate observability surfaces.

### 24.4 Server watchdog

**Location**: `communication/discovery/server_watchdog.py` (moved from `utils/server_watchdog.py`).

Per current preserved:
- Client-side periodic ping to server `/health`.
- 2-failure threshold + 30s poll + 5s probe.
- WDG-01 slow-response WARNING (>60% timeout).
- F-11 + R9-2 version mismatch dispatch flip.
- Batch 06 / Snake.md 3.14 transition ordering (flip dispatch BEFORE state).
- F-05 QApplication precondition (Qt-bound; UI side may consume).

### 24.5 Client connection state

- ApiClient publishes `RPC_DISABLED` / `RPC_ENABLED` events.
- Watchdog informs ApiClient via shared state OR event subscription.
- UI displays status indicator.

### 24.6 Metrics endpoint

Per Architecture §23.6 + §23.12 (canonical Endpoint Access Matrix — Batch 19C / FC-0004) + Manifest §4.13:
- `GET /api/v1/metrics`: Prometheus-style gauges. **BEARER required** (METR-INV-05 / F-010 preserved per Logging architecture §3.1.4 line 269 + Logging blueprint §25.3). The earlier "auth-optional" wording is RETIRED by Batch 19C.
- **Communication** owns HTTP route + auth + transport.
- **Logging & Diagnostics** owns payload schema + metrics semantics + redaction.
- Configuration controls whether the endpoint is exposed at all (`endpoint.metrics.enabled`) and whether scrape is allowed during STARTING (`endpoint.metrics.during_starting`); it does NOT relax the BEARER tier (per architecture §23.12.5).

### 24.7 Diagnostics redaction

Per Manifest §5 PII redaction + Architecture §23.7:
- Diagnostic payload redacted before serialization.
- Communication does NOT implement scrubbing — relies on Logging primitive contract.

### 24.8 Logging ownership

Per process rule §16 + Manifest §4.13:
- Logging owns log line formatting, sinks, diagnostic payload schema.
- Communication transports; Logging interprets.

### 24.9 No raw secrets

Per §22.13.

### 24.10 Acceptance for health / diagnostics

- [ ] GET /health returns 200 with status when ready.
- [ ] GET /health returns 503 when DB init failed (R6-13 preserved).
- [ ] GET /api/v1/diagnostics requires admin auth.
- [ ] Diagnostic payload PII-redacted.
- [ ] Server watchdog detects 2 consecutive failures → flips dispatch state → publishes RPC_DISABLED.
- [ ] Static check: zero diagnostic payload schema definitions in Communication (Logging owns).

---

## 25. Client Offline / Degraded Mode Blueprint

### 25.1 No offline writes initially

Per Architecture §21.7 + §21.12:
- Decision: NO offline mode for first-implementation.
- All mutations require server.
- Reads cached briefly via UI but invalidated on reconnect.

### 25.2 Server unavailable behavior

Per Architecture §21.1:
- Reliability `COMMUNICATION_REQUEST_RETRY` retries with backoff.
- After exhaustion: `CommunicationUnavailableError` typed.
- ApiClient publishes `RPC_DISABLED` event.
- UI shows "server unreachable" indicator.
- Event stream loop pauses (R9-2 RPC_DISABLED/ENABLED preserved).

### 25.3 Read-only cache (if any)

Per Architecture §21.8:
- UI may cache responses briefly for performance.
- Invalidated on `cache.invalidation_requested` event.
- Invalidated on `cases.added` / `cases.updated` / `cases.soft_deleted` / `cases.restored` events.
- Invalidated on full_resync.

### 25.4 Cert mismatch

Per Architecture §21.3:
- TLS handshake fails with `SSLError`.
- Body NEVER sent.
- Client raises `CertificateMismatchError`.
- UI shows "server cert changed; verify trust".
- NO silent fallback to insecure mode.

### 25.5 Token expired

Per Architecture §21.2:
- Server returns 401.
- Client raises `AuthenticationError` (no retry per Batch 06 / Snake.md 3.11).
- Event stream loop stops (Batch 06 / Snake.md 3.13).
- UI prompts re-auth.

### 25.6 LAN discovery failure

Per Architecture §21.5:
- Discovery probe times out OR no response.
- UI offers manual URL entry.
- No automatic fallback to insecure / unencrypted.

### 25.7 Reconnect

- `COMMUNICATION_REQUEST_RETRY` for HTTP requests.
- SSE built-in reconnect with `Last-Event-Id`.

### 25.8 Queued requests forbidden

NO offline write queue (per §25.1). Mutations fail-closed when disconnected.

### 25.9 UI state events

- `RPC_DISABLED` / `RPC_ENABLED` (preserved current names).
- UI subscribes for status indicator.

### 25.10 Fail-closed mutations

When disconnected:
- All mutation buttons disabled.
- UI shows clear "offline / read-only" indicator.
- On reconnect: UI invalidates caches via events.

### 25.11 Acceptance for offline / degraded

- [ ] Server unreachable → 3 retry attempts → CommunicationUnavailableError → RPC_DISABLED event.
- [ ] Token expired → AuthenticationError → no retry → event stream stops.
- [ ] Cert mismatch → SSLError → fail-closed → no body sent.
- [ ] Read timeout on idempotent request → retry; on non-idempotent → propagate.
- [ ] Reconnect → RPC_ENABLED event → caches invalidated.
- [ ] Mutation while disconnected → fail-closed (no offline queue).

---

## 26. OpenAPI / Schema / Compatibility Testing Blueprint

### 26.1 OpenAPI generated

- FastAPI auto-generates OpenAPI 3.x from Pydantic models + endpoint signatures.
- Available at:
  - `/api/v1/openapi.json` (machine-readable).
  - `/api/v1/docs` (Swagger UI; admin-only or disabled in production).
  - `/api/v1/redoc` (ReDoc; admin-only or disabled).

### 26.2 Client expected schema matches server schema

- CI test: load expected OpenAPI schema (committed in repo) ⇄ load server-generated schema ⇒ assert match.
- Drift ⇒ CI fails.

### 26.3 No breaking schema changes without version bump

- Within `/api/v1/...`: additive changes only (new optional fields, new endpoints).
- Removed fields: deprecation period documented in OpenAPI.
- Breaking change ⇒ `/api/v2/...`.
- CI test: previous version's schema is subset of current ⇒ no removed required fields, no removed endpoints.

### 26.4 Request / response round-trip

- Per Pydantic model: serialize → JSON → deserialize ⇒ equal.
- Tests for every model in `server/schemas/`.

### 26.5 Enum / date / Decimal / bytes serialization

- Enum: serialized as value (string), deserialized back to Enum.
- Date / datetime: ISO 8601 with timezone.
- Decimal: serialized as string, deserialized as Decimal.
- Bytes: base64-encoded string, deserialized as bytes.
- Tests per type.

### 26.6 Error schema

- Single `ErrorResponse` shape per Architecture §8.4.
- All error responses match this shape.
- Test: every endpoint that can fail returns `ErrorResponse`-shaped body.

### 26.7 Legacy /rpc parity

- Per §11.1: legacy `/rpc` dispatches to same Application Services.
- Parity test: invoke `/rpc` with `(module, function)` ⇄ invoke equivalent new endpoint ⇒ same response (modulo wire shape).

### 26.8 Client generated code

- OPTIONAL: client SDK generated from OpenAPI (e.g., `openapi-python-client`).
- First-implementation: handwritten typed `ApiClient` per §10.1.
- Generated SDK as future enhancement (Open Question §31).

### 26.9 Acceptance for testing

- [ ] OpenAPI 3.x generated; `/api/v1/openapi.json` returns valid OpenAPI.
- [ ] CI build-time schema drift check passes.
- [ ] Per-Pydantic-model round-trip test.
- [ ] Per-endpoint response shape matches OpenAPI spec.
- [ ] Per-error-class wire mapping test.
- [ ] Legacy `/rpc` parity test (per `(module, function)` pair).

---

## 27. Static / CI Enforcement Blueprint

### 27.1 Forbidden patterns (CI greps fail build)

| Pattern | Where | Reason |
|---------|-------|--------|
| `class _RemoteModule` | Outside `compatibility/legacy_remote_module.py` | Manifest §6 anti-pattern |
| `sys.modules['modules.` (assignment) | Outside `compatibility/legacy_proxy_install.py` | sys.modules monkey-patch forbidden |
| `setattr(_modules_pkg,` | Outside `compatibility/legacy_proxy_install.py` | Two-phase monkey-patch contained |
| `from modules import cases_db / history_db / column_meta_db / ...` | Communication client + UI client modules | Repository imports forbidden in client |
| `from modules.database` | Communication client modules | DB engine imports forbidden in client |
| `from modules import cases_db` | Communication server handlers | Use Application Service |
| `cases_db.` direct calls | Communication server handlers | Use Application Service |
| `database.get_connection()` | Communication modules (any) | Use Repository / contract |
| `conn.execute(` | Communication modules | Database boundary |
| Raw SQL strings | Communication modules | Database boundary |
| `BEGIN IMMEDIATE` / `COMMIT` / `ROLLBACK` | Communication modules | Transaction primitive owned by Database |
| `INSERT INTO change_log` | Communication modules | Per §15.4 — write owned by Application Services calling Database `ChangeLogWriter.append_change(...)`; Communication consumes only `ChangeLogReader.list_changes_since(...)` |
| `append_change(` direct call | Communication modules | Per §16.2 + §16.13 — Application Services own this call site, not Communication |
| Wiring `ChangeLogWriter` Protocol into Communication adapters | Anywhere in `communication/*` | Per §16.4 — only `ChangeLogReader` is wired (read-only) |
| `from utils import app_config` | Communication modules | Configuration boundary |
| `from utils import settings_db` | Communication modules | Configuration boundary |
| `from utils import setting_keys` | Communication modules | Configuration boundary |
| `from utils import local_settings` | Communication modules | Configuration boundary |
| `from utils import secret_store` | Communication modules | Configuration / SecretProvider boundary |
| `from PyQt6` | Communication server core | UI boundary; server is headless |
| `event_bus.publish('` raw string | Communication modules | Use injected EventPublisher with descriptor |
| `for attempt in range(` retry loops | Communication modules | Reliability primitive boundary |
| `time.sleep(` near retry patterns | Communication modules | Reliability primitive boundary |
| `breaker = CircuitBreaker(` module-level | Communication modules | Reliability primitive boundary |
| `from utils.circuit_breaker import` | Communication consumers | Use registry |
| Direct scheduler / job internals | Communication modules | Services boundary; submit via API |
| `Authorization=` in URL strings | Communication modules | §22.13 — token NEVER in URL |
| Raw token logging | Communication modules | §22.4 + §22.13 |
| `from apscheduler` | Communication modules | Scheduler is Services-side |
| `from server import rpc_app` | Communication modules | Communication IS the server now |

### 27.2 Module size enforcement

- Per-file warning: > 500 lines.
- Per-file failure: > 800 lines.
- Forces decomposition (replaces 3,639-line `rpc_app.py` + 2,312-line `api_client.py`).

### 27.3 Boundary import enforcement

CI tool (`import-linter` or AST checker):
- `compatibility/*` is one-way leaf (no NEW code imports from it).
- `server/handlers/*` does NOT import `modules/` (Repository) directly.
- `client/*` does NOT import `modules/` Repository proxies.
- `communication/*` does NOT import `business_logic/` directly.
- `communication/*` calls Application Services via injected references only.

### 27.4 OpenAPI schema check

- CI generates OpenAPI from server.
- CI compares with documented expected schema (committed in repo).
- Drift ⇒ CI fails.

### 27.5 Removal gate enforcement

- Per §11.4: each migration shim has a removal gate test.
- Removal gate test: when ready to remove, delete legacy code; gate test now fails (because code doesn't exist) ⇒ delete the gate test simultaneously.
- Forces explicit decision; prevents accidental reintroduction.

### 27.6 ContextVar discipline check

Per §12.7:
- ContextVar **writes** restricted to Communication boundary middleware + documented Logging adapter.
- ContextVar **reads** outside boundary middleware + Logging adapter ⇒ flagged migration-only with required removal-gate annotation.

### 27.7 Acceptance for static / CI enforcement

- [ ] All §27.1 forbidden patterns covered by ruff custom rules OR `import-linter` config OR custom AST checker.
- [ ] CI fails build on any forbidden pattern.
- [ ] OpenAPI schema check runs on every PR.
- [ ] Removal gate tests active per migration shim.
- [ ] ContextVar write / read restrictions enforced.

---

## 28. Migration Sequencing Blueprint

> **هذا تَتابُع منطقي، ليس قائمة tasks. كل خُطوَة تَعتمد على ما قبلها.**

### Step 1: Communication contracts + schema base

**Files**: `communication/contracts/*` + `communication/server/schemas/common.py` + `communication/server/schemas/errors.py`.

**Why first**: every later module consumes contracts + base schemas.

**Dependencies**: stdlib + Pydantic v2 + frozen dataclass + Protocol re-exports from approved future packages.

**Proven before next step**:
- All Protocols defined as `typing.Protocol`.
- Common base + ErrorResponse Pydantic models defined.
- Round-trip serialization verified.

### Step 2: Error schema + error mapping middleware

**Files**: `communication/server/schemas/errors.py` + `communication/server/middleware/error_mapping_middleware.py`.

**Why next**: every endpoint depends on error response shape.

**Dependencies**: Step 1 + injected FailureClassifier.

**Proven**:
- ErrorResponse shape per Architecture §8.4.
- Per-typed-Service-error mapping per Architecture §20.1.
- No traceback leak.

### Step 3: IdentityContext boundary DTO + adapters

**Files**: `communication/contracts/identity_contracts.py` + `communication/server/adapters/identity_adapter.py`.

**Why next**: middleware depends on IdentityContext construction.

**Dependencies**: Steps 1-2 + Configuration future IdentityContext re-export.

**Proven**:
- IdentityContext DTO matches Configuration future §11.
- SYSTEM_CONTEXT singleton.
- Migration-only ContextVar setter (with explicit annotation).

### Step 4: Auth middleware

**Files**: `communication/server/middleware/auth_middleware.py` + `communication/security/token_auth.py`.

**Why next**: every middleware after this needs auth state.

**Dependencies**: Steps 1-3 + injected SecretProvider via Configuration future.

**Proven**:
- Constant-time compare (SRV-TIMING).
- Generic 401 (SRV-11).
- Token min length warning (F-039).
- Token registry per-client (error.md #33).

### Step 5: Rate / idempotency middleware

**Files**: `communication/server/middleware/rate_limit_middleware.py` + `communication/server/middleware/idempotency_middleware.py` + `communication/server/middleware/body_size_middleware.py` + `communication/server/middleware/request_context_middleware.py`.

**Why next**: complete middleware chain; preserves F-024 ordering.

**Dependencies**: Steps 1-4.

**Proven**:
- F-024 middleware ordering.
- Per-IP rate limit (F-045).
- Per-token rate limit.
- Idempotency cache (SRV-02 + F-14).
- Body size cap (Batch 05 / Snake.md 3.2).
- JSON pathology (Issue 013).
- Request context construction.

### Step 6: Server app factory

**Files**: `communication/server/app_factory.py` + adapters in `communication/server/adapters/`.

**Why next**: aggregates middleware + routes + dependencies.

**Dependencies**: Steps 1-5 + injected Application Services + Eventing + Reliability.

**Proven**:
- App factory composes middleware in F-024 order.
- App factory accepts injected dependencies (no module-level fetches).
- Health endpoint registered.

### Step 7: First typed endpoint group — Health + Cases query

**Files**: `communication/server/routes/health_routes.py` + `communication/server/routes/case_query_routes.py` + `communication/server/schemas/health.py` + `communication/server/schemas/cases.py` (read parts).

**Why now**: simplest endpoint group (read-only); proves end-to-end flow works.

**Dependencies**: Steps 1-6 + CaseQueryService injected.

**Proven**:
- GET /health returns correct status.
- GET /api/v1/cases (list) delegates to CaseQueryService; returns enriched DTOs via BL.classify.

### Step 8: Client ApiClient base + session + cert pinning

**Files**: `communication/client/api_client.py` (skeleton) + `communication/client/session.py` + `communication/client/cert_pinning.py` + `communication/client/transport_floor.py` + `communication/client/auth_token.py` + `communication/client/errors.py`.

**Why now**: client-side base for subsequent typed methods.

**Dependencies**: Steps 1-3 + Configuration injection (CommunicationConfig + SecretProvider) + Reliability primitive injection.

**Proven**:
- ApiClient constructor accepts dependencies.
- Cert pinning fail-closed test.
- Transport floor (no HTTPS → HTTP downgrade).
- AuthenticationError typed propagation.

### Step 9: Cases command / query endpoints + ApiClient methods

**Files**: `communication/server/routes/cases_routes.py` + `communication/server/schemas/cases.py` (write parts) + `ApiClient.create_case` + `ApiClient.update_case` + `ApiClient.soft_delete_case` + `ApiClient.restore_case`.

**Why now**: most-used Application Service; proves command/query separation.

**Dependencies**: Steps 1-8 + CaseApplicationService injected.

**Proven**:
- POST/PATCH/DELETE/restore endpoints work.
- ApiClient methods explicit + typed.
- Per-endpoint integration test.
- F-21 / F-22 / CR-3 / CLI-14 preserved at Application Service layer.

### Step 10: Import endpoints + ApiClient methods

**Files**: `communication/server/routes/import_routes.py` + `communication/server/schemas/imports.py` + `ApiClient.analyze_import` + `ApiClient.commit_import`.

**Why now**: critical path; resolves caller-publishes IMPORT_COMPLETED KNOWN LIMITATION via Application Service.

**Dependencies**: Steps 1-9 + ImportApplicationService injected.

**Proven**:
- Import analyze + commit endpoints.
- Long-running commit returns job_id immediately.
- IMPORT_COMPLETED published post-commit (verified via Eventing primitive subscriber).

### Step 11: Jobs endpoints + ApiClient methods

**Files**: `communication/server/routes/jobs_routes.py` + `communication/server/schemas/jobs.py` + `ApiClient.submit_job` + `ApiClient.get_job_status` + `ApiClient.cancel_job`.

**Why now**: long-running operations need status polling.

**Dependencies**: Steps 1-10 + Services WorkerPool / SchedulerPort injected.

**Proven**:
- Job submit returns immediately.
- Job status polling.
- Cooperative cancellation.

### Step 12: SSE server bridge

**Files**: `communication/server/routes/events_routes.py` + `communication/server/sse/sse_writer.py` + `communication/server/sse/event_subscription_manager.py` + `communication/server/sse/event_replay.py` + `communication/server/sse/epoch_handler.py` + `communication/server/adapters/eventing_adapter.py`.

**Why now**: server-side cross-process event delivery.

**Dependencies**: Steps 1-11 + EventSubscriber + AuditWriter (for replay) injected.

**Proven**:
- SSE endpoint serves events.
- Subscribes to cross_process=True descriptors.
- Bridges local Eventing primitive to SSE clients.
- Heartbeat preserved (R5-4 via event split).

### Step 13: SSE client event stream

**Files**: `communication/client/event_stream_client.py`.

**Why now**: client-side cross-process event consumption.

**Dependencies**: Steps 1-12 + EventPublisher (for local re-publish) + Reliability for reconnect.

**Proven**:
- SSE client connects + receives events.
- Reconnect with `Last-Event-Id` resumes.
- Generation token (CL-5 preserved).
- Auth failure stops loop (Batch 06 / Snake.md 3.13 preserved).
- Local re-publish via EventPublisher (NOT direct event_bus).

### Step 14: /changes fallback bridge

**Files**: `communication/compatibility/legacy_changes_routes.py` + `communication/compatibility/legacy_change_listener.py` + `communication/compatibility/removal_gates.py`.

**Why now**: legacy compatibility for unmigrated clients.

**Dependencies**: Steps 1-13 + AuditWriter (for change_log read).

**Proven**:
- Legacy `/changes` endpoint serves long-poll response.
- Legacy `change_listener` bridges to local Eventing.
- Removal gate test active.

### Step 15: Upload / download endpoints + clients

**Files**: `communication/server/routes/files_routes.py` + `communication/server/schemas/files.py` + `communication/client/upload_client.py` + `communication/client/download_client.py`.

**Why now**: file transfer for case attachments + import / export workflows.

**Dependencies**: Steps 1-14 + UploadStagingService injected + File Safety primitive.

**Proven**:
- Multipart upload < 64 MB.
- Streaming upload > 64 MB.
- Reference upload (shared SMB).
- Download with auth + scope check.
- Path traversal blocked by File Safety.

### Step 16: Legacy /rpc compatibility shim

**Files**: `communication/compatibility/legacy_rpc_routes.py` + parity tests.

**Why now**: enables current clients to continue working during migration.

**Dependencies**: Steps 1-15 + all Application Services available.

**Proven**:
- Legacy `/rpc` dispatches to same Application Services.
- Per-`(module, function)` parity test.
- Removal gate test active.
- Telemetry counter per legacy call.

### Step 17: _RemoteModule removal gate

**Files**: `communication/compatibility/legacy_remote_module.py` + `communication/compatibility/legacy_proxy_install.py` + removal gate test.

**Why now**: enables UI / Application Service callers to continue using `from modules import cases_db` during migration.

**Dependencies**: Steps 1-16 + ApiClient available (shim wraps ApiClient internally).

**Proven**:
- `_RemoteModule` migration shim wraps ApiClient.
- Two-phase monkey-patch (Wizard-bug #3 preserved).
- F-038 pre-bound dataclass cache preserved.
- ZERO new code may import `_RemoteModule` (static check).
- Removal gate test active with explicit removal date.

### Step 18: OpenAPI schema tests

**Files**: CI test scripts + committed expected OpenAPI schema.

**Why now**: catches schema drift early.

**Dependencies**: Steps 1-17.

**Proven**:
- OpenAPI generated.
- CI build-time drift check.
- Per-Pydantic-model round-trip.
- Per-error-class wire mapping.

### Step 19: Security / failure tests

**Files**: security test suite.

**Why now**: comprehensive security coverage before production.

**Dependencies**: Steps 1-18.

**Proven**:
- TLS handshake fail-closed.
- Cert mismatch → SSLError.
- Constant-time auth (SRV-TIMING).
- Per-IP + per-token rate limit.
- Body cap + JSON pathology.
- Token NEVER in logs / events / URLs.
- Pairing 4-layer protection.

### Step 20: Full client / server smoke test

**Files**: end-to-end smoke test (server boot + client connect + full workflow).

**Why last**: requires all components in place.

**Dependencies**: All steps.

**Proven**:
- Server boots in PyInstaller bundle.
- Client connects with cert pinning.
- Pairing flow works.
- All Application Service flows end-to-end.
- SSE delivers events.
- Long-running jobs work.
- Upload / download works.

---

## 29. Forbidden Implementation Patterns

> **هذه ليست تَوصيات. هذه قَواعِد إِلزامية يَفشَل البِناء عند انتِهاكها.**

### 29.1 Communication as god-layer

- ❌ Single module > 800 lines.
- ❌ Single module mixing 3+ concerns (e.g., auth + dispatch + idempotency + change_log + import + presence).
- ✅ Per §4 module layout — one concern per module.

### 29.2 Legacy `/rpc` as target architecture

- ❌ NEW code paths using `/rpc`.
- ❌ Documentation positioning `/rpc` as primary.
- ✅ `/rpc` exists ONLY in `compatibility/legacy_rpc_routes.py` with removal gate.

### 29.3 `_RemoteModule`

- ❌ NEW code importing `_RemoteModule`.
- ❌ NEW class definition `class _RemoteModule:`.
- ❌ NEW code instantiating `_RemoteModule(...)`.
- ✅ Migration shim contained in `compatibility/legacy_remote_module.py` with removal gate.

### 29.4 sys.modules mutation

- ❌ `sys.modules['modules.X'] = ...` anywhere outside `compatibility/legacy_proxy_install.py`.
- ❌ `setattr(_modules_pkg, ...)` outside same.
- ✅ Explicit imports + dependency injection.

### 29.5 Client DB credentials

- ❌ DB connection string on client.
- ❌ DB password storage on client (even encrypted).
- ✅ Server holds DB credentials only.

### 29.6 Client PostgreSQL connection

- ❌ `psycopg.connect(...)` on client.
- ❌ Any direct DB driver usage on client.
- ✅ All data ops via server Application Services.

### 29.7 Handler calling repositories

- ❌ `cases_db.X(...)` in handler body.
- ❌ `from modules import cases_db / history_db / column_meta_db / ...` in `routes/`.
- ✅ Inject Application Service; call its method.

### 29.8 Handler calling BL

- ❌ `business_logic.deadlines.classify(...)` in handler body.
- ❌ `from business_logic import ...` in `routes/`.
- ✅ Application Service composes BL.

### 29.9 Handler writing SQL

- ❌ `conn.execute("...")` in handler.
- ❌ Raw SQL strings in handler body.
- ✅ Application Service uses Repository contract.

### 29.10 Handler orchestrating workflows

- ❌ Multi-step orchestration in handler (e.g., create_case → copy files → write history → publish event all inline).
- ✅ ONE Application Service call per handler; Application Service orchestrates.

### 29.11 Communication reading raw settings / secrets

- ❌ `from utils import app_config / settings_db / setting_keys / local_settings / secret_store`.
- ✅ Inject `CommunicationConfig` + `SecretProvider` via Configuration contract.

### 29.12 Communication implementing Eventing

- ❌ Building EventBus inside Communication.
- ❌ Implementing event descriptor registry inside Communication.
- ✅ Inject `EventPublisher` + `EventSubscriber` from Cross-Cutting Primitives.

### 29.13 Communication implementing Reliability

- ❌ Building RetryExecutor inside Communication.
- ❌ Building CircuitBreaker inside Communication.
- ✅ Inject `RetryExecutor` + `CircuitBreakerRegistry` + `FailureClassifier` from Cross-Cutting Primitives.

### 29.14 SSE events with secrets

- ❌ Token / password / API key in event payload.
- ❌ Cleartext credentials in any event.
- ✅ Per Cross-Cutting §10.7 + descriptor declaration check.

### 29.15 Ad-hoc retry

- ❌ `for attempt in range(N): try: ...; except: time.sleep(...)`.
- ❌ Hardcoded backoff inline.
- ✅ `RetryExecutor.execute(callable, policy=NAMED_POLICY)`.

### 29.16 Hidden circuit breaker

- ❌ `breaker = CircuitBreaker(...)` at module level.
- ❌ `from utils.circuit_breaker import CircuitBreaker` direct.
- ✅ `breaker = breaker_registry.get('breaker.name')` injection.

### 29.17 ContextVars as authoritative identity

Per §12 + Architecture §11.10 (corrected):
- ❌ Application Service body calling `current_user_var.get()`.
- ❌ BL function calling any `*_var.get()`.
- ❌ Database / Repository reading `*_var.get()` for audit fields.
- ❌ UI reading `*_var.get()`.
- ✅ Explicit `IdentityContext` parameter passed through.

### 29.18 Compatibility shim without removal gate

- ❌ Adding legacy compatibility code without `removal_gates.py` entry + gate test.
- ❌ Removing legacy compatibility code without gate test failing first (forces explicit decision).
- ✅ Per §11.4 — every shim has gate.

---

## 30. Decisions Made in This Blueprint

| Decision | Choice | Why | Risk | Acceptance test |
|----------|--------|-----|------|-----------------|
| **Module layout** | 7-package structure under `communication/` (server / client / security / discovery / compatibility / contracts) per §4 | Each package has single concern; per-file ≤ 800 lines | Module sprawl | §4.5 acceptance: cross-package import graph respected |
| **Server app factory** | Single `create_app(...)` function with all dependencies injected; middleware composed in F-024 order | Lifecycle composes; testable; preserves F-024 invariant | Constructor parameter explosion | Mock all dependencies + verify composition |
| **Middleware structure** | 6 middlewares in F-024 order: body_size → auth → rate_limit → idempotency → request_context (wrapped by error_mapping) | Preserves all current auth chain markers (SRV-TIMING + F-024 + F-039 + F-040 + F-014 + F-003 + SRV-11) | Order regression | §6.7 ordering test |
| **Schema strategy** | Pydantic v2 at HTTP edge + frozen dataclass internal + OpenAPI 3.x auto-generated | Already approved; FastAPI native; type-safe | Schema drift | §26 OpenAPI tests + drift check |
| **Endpoint grouping** | Per Application Service (cases / case_query / import / export / cycle / jobs / files / auth / events / health / diagnostics / dead_letter / settings / capabilities) | Mirrors Services & Jobs §6 boundaries; one endpoint = one Service method | Endpoint sprawl | §8.5 acceptance: each handler delegates to ONE Service |
| **Server handler pattern** | Thin: auth → validate → context → call Application Service → respond; ≤ 80 lines per handler | Forces orchestration to Application Service | Handler bloat | §9.7 size + delegation tests |
| **Client ApiClient** | Typed class with explicit methods; constructor-injected dependencies; ZERO `_RemoteModule` / sys.modules / `__getattr__` magic | Eliminates Manifest §6 anti-pattern | Method count grows | Per-method test + static checks |
| **Legacy /rpc compatibility** | Isolated in `compatibility/legacy_rpc_routes.py`; dispatches to same Application Services; removal-gated | Preserves migration window without permanent dual architecture | Permanent dual code | §11.6 parity test + removal gate test |
| **`_RemoteModule` removal** | Migration shim in `compatibility/legacy_remote_module.py` wraps ApiClient; explicit removal date + gate | Allows UI legacy code to migrate incrementally | Remains permanent | Static check + removal gate test |
| **/changes long-poll fallback** | Isolated in `compatibility/legacy_changes_routes.py`; reads change_log via Database contract; removal-gated | Allows unmigrated clients during SSE adoption | Permanent dual transport | Parity test + removal gate test |
| **IdentityContext** | Explicit parameter on every Application Service method; ContextVars migration-only/Logging-only at boundary | Per Architecture §11.10 corrected — non-negotiable | ContextVar reads creep back | Static check + Application Service signature test |
| **Auth / token** | Bearer token + per-client registry + constant-time compare (SRV-TIMING) + token min 32 (F-039) + idempotency cache cleared on rotation (F-14) + generic 401 (SRV-11) | All current markers preserved exactly | Auth chain regression | §13.15 acceptance |
| **TLS / cert pinning** | Server self-signed + cert SHA-256 fingerprint pinned client-side at connect time (preserves error.md #34 / C1 + TLS-01 + TLS-02 + SRV-12 + F-002 + F-29); transport floor preserved | Self-signed-friendly LAN deployment | Cert mismatch UX confusing | §14.10 acceptance |
| **SSE event stream** | `/api/v1/events` SSE endpoint; per-client subscription manager; `Last-Event-Id` resume; epoch UUID; replay via change_log | Sub-100ms server→client; HTTP-based; firewall-friendly | Single-direction limitation | §15.20 acceptance |
| **change_log / outbox** | `change_log` retained Database-owned (persistence + invariants). Application Services own *requesting* `append_change` writes via Database contract. Communication owns ONLY: SSE transport + legacy `/changes` replay + a **read-only** `change_log_replay_adapter` consuming `ChangeLogReader.list_changes_since(...)`. Communication has zero `append_change` call sites. Legacy `/rpc` shim delegates to Application Service path (NOT direct `append_change`). True outbox deferred | Resolves Communication §15.4 + Manifest §4.5 + clarifies write-vs-read ownership split | Strong durability needs (true outbox) | §16.14 acceptance |
| **Long-running jobs** | Submit returns job_id (≤ 100ms) + status polling + SSE `job.*` events + cooperative cancel | Mapped to Services WorkerPool / JobRegistry per Services & Jobs future §22 | Job lifecycle complexity | §17.17 acceptance |
| **Upload / download** | Multipart < 64 MB + streaming > 64 MB + reference upload (shared SMB); Communication transports bytes; UploadStagingService orchestrates | Per Architecture §17 + Services & Jobs future §17.2 | Path safety violations | §18.17 acceptance |
| **Reliability consumption** | Inject RetryExecutor + CircuitBreakerRegistry + FailureClassifier; named policies (`COMMUNICATION_REQUEST_RETRY` + `comm.*` breakers); auth bypass preserved | Per Cross-Cutting Primitives + Architecture §18 | Ad-hoc retries return | §20.14 acceptance |
| **Error mapping** | Single ErrorResponse shape per Architecture §8.4 + per-typed-error mapping per §20.1 + correlation_id + no traceback leak | Preserves Batch 05 / Snake.md 3.5 + SRV-11 | Internal field leakage | §21.6 acceptance |
| **Security hardening** | TLS required + cert pinning + token redaction + rate limits + pairing 4-layer + LAN discovery hardening + no secrets in payload/events/logs | All current security markers preserved | Security regression | §22.15 acceptance |
| **Migration sequencing** | 20-step sequence per §28; foundations first (contracts → schemas → middleware) → endpoints → clients → SSE → legacy compat → removal gates → tests | Each step depends on prior; testable end-to-end before next | Sequencing skipped | Per-step proven before next |
| **Static checks** | All §27.1 forbidden patterns enforced via ruff + import-linter + custom AST checker | Architecture boundary preserved at CI level | Pattern bypassed | CI build fails on violation |

---

## 31. Remaining Open Questions

> **فقط أَسئلَة غير قابِلَة للحَسم بأَدِلَّة current/ + approved future. كل سؤال = why-not-decidable + ما يَحسِمه + هل يَحجُب coding + المالِك.**

> **Alignment note**: This §31 list is the canonical coding-facing remaining-open list. Communication Architecture §28 keeps the broader decision-status record, including closed first-implementation decisions and deferred future enhancements, but those closed items are not Blueprint blockers.

### 31.1 WebSocket vs SSE if bidirectional events needed

**Why not decidable now**:
- Per Architecture §28.2 — SSE chosen for first-implementation; WebSocket deferred unless bidirectional client-to-server push becomes requirement.

**What resolves**: specific use case requiring bidirectional push (e.g., real-time collaborative editing).

**Blocks coding?**: NO — SSE chosen for first impl.

**Owner**: Communication / future revision.

### 31.2 True outbox implementation

**Why not decidable now**:
- Per Architecture §15.10 + Cross-Cutting §21.1 — current `change_log` IS already outbox-like; true outbox (separate table + drain process) deferred.

**What resolves**: production incident where missed event caused inconsistency; multi-client scale; specific events identified as critical-durability.

**Blocks coding?**: NO — current change_log + SSE replay sufficient for first impl.

**Owner**: shared (Communication + Database + Eventing primitive).

### 31.3 Final duration of /rpc compatibility window

**Why not decidable now**:
- Per Architecture §28.4 — removal gated on telemetry showing zero usage + parity tests passing; specific date depends on migration progress.

**What resolves**: telemetry tracking legacy usage; production-readiness sign-off on new endpoints.

**Blocks coding?**: NO — removal gate is operational decision; Blueprint defines mechanism.

**Owner**: Operations + Communication.

### 31.4 Generated client SDK vs handwritten typed client

**Why not decidable now**:
- Per §10.1 + Architecture §25.6 — handwritten typed ApiClient chosen for first impl; generated SDK from OpenAPI deferred.

**What resolves**: client SDK maintenance burden becomes painful; generated tooling matures.

**Blocks coding?**: NO — handwritten ApiClient acceptable.

**Owner**: Communication.

### 31.5 Exact upload chunk size

**Why not decidable now**:
- Per Architecture §28.7 — streaming chunked supported; resumable upload (checkpoint + resume) deferred.
- Optimal chunk size depends on network conditions + memory budget.

**What resolves**: production telemetry on upload sizes + failure modes.

**Blocks coding?**: NO — default chunk size acceptable for first impl.

**Owner**: Communication.

### 31.6 Browser UI / CORS / CSRF

**Why not decidable now**:
- Per Architecture §19.8 + §19.10 — native desktop client (no browser) for first impl.

**What resolves**: browser UI requirement.

**Blocks coding?**: NO — out of scope for first impl.

**Owner**: UI/future + Communication.

### 31.7 Multi-server HA

**Why not decidable now**:
- Per Architecture §5.5 + Manifest §7.2 — single-server design preserved.

**What resolves**: HA requirement.

**Blocks coding?**: NO — out of scope.

**Owner**: future architectural decision.

### 31.8 Public deployment TLS automation

**Why not decidable now**:
- Per Architecture §28.10 — LAN self-signed + cert pinning works for current deployment; Let's Encrypt / multi-server out of scope.

**What resolves**: public deployment requirement.

**Blocks coding?**: NO — LAN self-signed is target.

**Owner**: Communication / Operations.

---

## 32. Review Notes Before Coding

### 32.1 Do not reintroduce RPC as target

Per process rule §4 + Architecture §6 + §7:
- Legacy `/rpc` is compatibility ONLY.
- ZERO new code paths using `/rpc`.
- Documentation positions HTTP API + SSE as primary.

### 32.2 No `_RemoteModule`

Per §10.2 + §11.2 + Architecture §24.7:
- ZERO new code may rely on module proxy mutation.
- Migration shim contained in `compatibility/legacy_remote_module.py` with removal gate.
- Static check enforces.

### 32.3 Client never touches Database

Per §5 (topology principle) + Architecture §5.5:
- ALL data operations go through server Application Services.
- ZERO PostgreSQL driver imports on client.
- ZERO DB credential storage on client.

### 32.4 Handlers are adapters only

Per §9 + Architecture §9.16:
- ONE Application Service call per handler.
- ZERO business logic / orchestration in routes.
- Static check enforces handler size + Service delegation.

### 32.5 IdentityContext explicit

Per §12 + Architecture §11.10 (corrected):
- ContextVars are migration-only / Logging-only.
- Future Application Services + BL + Database + UI MUST receive explicit `IdentityContext` parameter.
- NEVER rely on ContextVars as authoritative source for business / authorization / scope / audit decisions.
- Static check enforces ContextVar write restriction + read annotation requirement.

### 32.6 SSE is target event stream

Per §15 + Architecture §15:
- `/changes` long-poll is fallback only with removal gate.
- All new clients use SSE.

### 32.7 Eventing / Reliability consumed

Per §20 + §3.1 + Cross-Cutting Primitives:
- ZERO new event bus / retry / circuit breaker implementation in Communication.
- Consume injected primitives via Protocols.

### 32.8 Compatibility shims must have removal gates

Per §11 + Architecture §24:
- EVERY legacy code path has corresponding gate test in `removal_gates.py`.
- Gate test fails when legacy code is removed (forces explicit decision).
- NO permanent dual architecture.

### 32.9 Backing implementation continuity

Per Cross-Cutting §22.8 + Architecture §29.9:
- Current `event_bus.py` / `circuit_breaker.py` MAY remain as backing implementations during migration.
- Acceptable IF consumers go through new contracts; primitives wrap legacy modules; migration replaces transparently.

### 32.10 Marker convention

Per Manifest §8:
- New Communication markers use `COMM-NN` prefix.
- Historical markers in current/ NOT modified.

### 32.11 No PyQt6 in server core

Per §4.2 + Architecture §19.4:
- ZERO `from PyQt6` in `communication/server/*`.
- UI adapters live in UI module (NOT Communication).
- Server is headless.

### 32.12 No new layer / folder beyond approved

Per process rule §11:
- Communication module organized internally per §4.1.
- No new top-level layer beyond `04_communication/`.

### 32.13 Ownership splits respected

- Manifest §4.1: history_db audit (Database storage + Logging semantics + Services request).
- Manifest §4.3: scheduler heartbeat (Services publishes; Communication subscribes).
- Manifest §4.5: settings_db (Configuration owns schema; Database stores).
- Manifest §4.9: upload_staging (Services owns; Communication consumes).
- Manifest §4.13: diagnostic / metrics endpoints (Communication transport + Logging schema).
- All preserved in this Blueprint.

---

## 33. Closure

### 33.1 Status

This blueprint is **ready for review**.

### 33.2 What is ready for coding after approval

**Local / single-server Communication coding can begin immediately**:
- ✅ Step 1: Communication contracts + schema base.
- ✅ Step 2: Error schema + error mapping middleware.
- ✅ Step 3: IdentityContext boundary DTO + adapters.
- ✅ Step 4: Auth middleware.
- ✅ Step 5: Rate / idempotency / request_context / body_size middleware.
- ✅ Step 6: Server app factory.
- ✅ Step 7: First typed endpoint group (Health + Cases query).
- ✅ Step 8: Client ApiClient base + session + cert pinning.
- ✅ Step 9: Cases command / query endpoints + ApiClient methods.
- ✅ Step 10: Import endpoints + ApiClient methods.
- ✅ Step 11: Jobs endpoints + ApiClient methods.
- ✅ Step 12: SSE server bridge.
- ✅ Step 13: SSE client event stream.
- ✅ Step 14: /changes fallback bridge.
- ✅ Step 15: Upload / download endpoints + clients.
- ✅ Step 16: Legacy /rpc compatibility shim.
- ✅ Step 17: _RemoteModule removal gate setup.
- ✅ Step 18: OpenAPI schema tests.
- ✅ Step 19: Security / failure tests.
- ✅ Step 20: Full client / server smoke test.

### 33.3 What remains blocked

**Blocked pending UI/future**:
- Final NotificationDisplayAdapter location (Services & Jobs Open Question).
- UI subscriber wiring details.

**Blocked pending Lifecycle/future**:
- Final boot/shutdown ordering (composition root assembly).

**Blocked pending Logging/future**:
- Final metrics granularity + diagnostic payload schema.
- Sentry integration details.

**Resolved by Batch 19B (FC-0002 — corrected scope)**:
- File Safety contract is canonical at `Code/utils/file_safety/contract.FileSafetyContract` per Cross-Cutting Implementation Blueprint §21.8 + Architecture §22.12 amendment. **Path/name validation only** — Communication consumes via constructor-injected `FileSafetyContract` (`sanitize_user_filename` + `assert_inside` + `create_safe_path` for upload validation paths). **No atomic-write methods on the contract.** Communication does not perform atomic writes; for any file-write path that surfaces through Communication, the owning service (Services & Jobs / Database / Configuration) performs the write via its own atomic-write code path with retry from Reliability. No external dependency remains.

**Blocked pending Eventing primitive Implementation Blueprint**:
- Final Eventing implementation details (Communication uses adapter wrapping current `event_bus.py` meanwhile).

**Blocked pending Reliability primitive Implementation Blueprint**:
- Final Reliability implementation details (Communication uses adapter wrapping current `circuit_breaker.py` meanwhile).

### 33.4 What must be decided by other layers

- **UI/future**: NotificationDisplayAdapter location + UI subscribers wiring + first-run wizard flow.
- **Lifecycle/future**: boot / shutdown ordering composition.
- **Logging/future**: metrics granularity + diagnostic payload schema + Sentry config.
- **Eventing primitive Implementation**: production EventBus implementation.
- **Reliability primitive Implementation**: production RetryExecutor + CircuitBreaker implementation.
- ~~**File Safety primitive future**: Protocol details for path validation.~~ **Resolved Batch 19B**: canonical `FileSafetyContract` Protocol at Cross-Cutting Implementation Blueprint §21.8; Communication consumes via constructor injection.

### 33.5 Communication coding can start for local / single-server scope

**YES** — per §33.2 list. All Communication modules can be built using:
- Approved Cross-Cutting Primitives contracts (consumed via injection; adapters wrap current implementations).
- Approved Services & Jobs Application Services contracts.
- Approved Configuration / Database / BL contracts.
- Mock adapters for not-yet-designed integrations (UI adapter).

### 33.6 What must wait for UI / Lifecycle / Logging / future

- **UI**: explicit NotificationDisplayAdapter implementation (Communication defines port; UI implements when ready).
- **Lifecycle**: final boot ordering (Communication declares dependencies + hooks; Lifecycle composes).
- **Logging**: metrics + diagnostic payload schema (Communication exposes routes + Logging defines payload).
- **Eventing primitive impl**: production EventBus (Communication uses adapter wrapping current event_bus.py meanwhile).
- **Reliability primitive impl**: production RetryExecutor + breaker (Communication uses adapter wrapping current circuit_breaker.py meanwhile).

### 33.7 الخاتمَة الرَسمية

> **هذا الملف هو الـ blueprint النِهائي قَبل بَدء coding طبقة Communication.**
> **يَحوي قَرارات implementation مَلموسَة لكل module / package + middleware + routes + ApiClient + SSE + legacy compatibility + IdentityContext + auth / TLS + reliability consumption + migration sequencing.**
> **يَحوي boundaries صَريحَة مع كل طبقة مُجاوِرة (Services & Jobs / BL / Database / Configuration / UI / Lifecycle / Logging / Eventing primitive / Reliability primitive).**
> **يَحوي 20-step build sequencing + ~90 acceptance test + ~30 static check + 18 forbidden pattern + 22 architectural decision + 8 open questions.**

**هذا الملف لا يَفتَح coding. يَنتَظِر اعتِماد المُستَخدِم الصَريح قَبل بَدء أَيّ implementation step.**

عند الاعتماد، coding يَبدَأ حَسَب §28 sequencing بدون اختِراع client/server architecture أَثناء الـ coding.

---

## RCG-003 Lifecycle / Communication Readiness Resolution Notes

> **Batch 3 reconciliation** (Lifecycle ↔ Communication readiness gate, F-011 of RCG-003 — Cross-future coordination gaps). This section records how F-011 from `layers/00_cross_reference_audit.md` was resolved without changing application code, tests, current/ reports, governance files, or non-Lifecycle / non-Communication future files.

### F-011 Resolution

**Problem**: Lifecycle Architecture §21.3.1 imposed a mandatory directive on Communication route handlers: every business / mutating / Application-Service-dependent endpoint MUST be readiness-gated and return 503 NOT_READY / SERVER_STARTING during Phases 0..8 (before readiness=true at Phase 9). The directive listed 17+ endpoint families plus SSE `/events` plus legacy `/rpc` plus legacy `/changes`. Communication future architecture and blueprint did not formally declare this route-handler enforcement contract: §22 only mentioned `/health` returning 503 when DB init failed (R6-13); §20.1 error mapping listed `ServerInitError → SERVER_NOT_READY` (R6-13 path) but had no `SERVER_STARTING` or `SERVER_STOPPING` codes; the route-handler middleware that enforces the gate was undefined; SSE `/events` + legacy `/rpc` + legacy `/changes` had no readiness-gate documentation. The audit (RCG-003 / F-011 + LCH-F-002 + COMM-F-007 cross-validations) flagged this as a cross-future coordination gap that would let a coding worker implement readiness in Lifecycle while Communication routes still accepted protected calls before readiness.

**Root cause**: Lifecycle Architecture §21.3.1 was a relatively late addition (post-§21.3 binding-before-ready clarification); when added, it described the Communication-side enforcement as "Communication's route handlers MUST gate" but did not require a parallel Communication acknowledgment. Communication Architecture §22 (existing /health behavior) and §20.1 (error mapping) were drafted before §21.3.1 existed, and never updated to add the three canonical wire codes or the readiness-gate middleware. The result was a one-sided contract: Lifecycle issued the directive; Communication's documents did not formally accept it.

**Options considered**:
1. Move the readiness-gate enforcement into Lifecycle (Lifecycle owns route guards). **Rejected** — violates Manifest §4.13 (Communication owns "HTTP route + auth + transport mechanics"); cross-vertical coupling forbidden by Architecture Rules §3 + §2.2.
2. Have Communication compute readiness independently from Lifecycle phase events. **Rejected** — creates duplicate readiness state across two layers; race conditions (Communication's flag may lag Lifecycle's actual state during transitions); breaks F-044 atomic-init_error invariant. Single source of truth (Lifecycle's `ReadinessGate`) is the only safe model.
3. Lifecycle owns readiness state + Protocol surface; Communication owns route enforcement; both layers declare matching contracts; canonical wire codes (`SERVER_STARTING` / `SERVER_STOPPING` / `SERVER_NOT_READY`) defined once and consumed by both layers. **Chosen.**

**Chosen decision**: Lifecycle keeps full ownership of readiness state, the `ReadinessGate` + `ReadinessGateView` Protocol, and the boot-phase / shutdown transitions. Communication formally declares the route-handler enforcement contract in:
- **Communication Architecture §23.11**: ownership split + source of readiness truth + closed-list allowed-during-STARTING + closed-list rejected-during-STARTING (17 endpoint families + SSE `/events` + legacy `/rpc` + legacy `/changes`) + canonical wire codes (`SERVER_STARTING` / `SERVER_STOPPING` / `SERVER_NOT_READY`) + envelope shape + init-error reason isolation + SSE behaviour + legacy `/rpc` behaviour + legacy `/changes` behaviour + forbidden patterns + acceptance criteria.
- **Communication Blueprint §24a**: `ReadinessGateMiddleware` concrete pattern + route classification (PUBLIC_HEALTH / DIAGNOSTIC_CONDITIONAL / PROTECTED_BUSINESS / LEGACY_COMPATIBILITY) + 503 response builder per state + SSE / `/rpc` / `/changes` integration + 11 acceptance tests + 5 static checks.
- **Communication Architecture §20.1 + Blueprint §21.1**: error mapping rows added for `ServerStartingError → SERVER_STARTING` + `ServerStoppingError → SERVER_STOPPING` + clarification of `ServerInitError → SERVER_NOT_READY` (R6-13 preserved).
- **Lifecycle Architecture §21.3.1**: reconciliation note added pointing to Communication §23.11 + Blueprint §24a; bare "NOT_READY" wording mapped to the three canonical codes.
- **Lifecycle Blueprint §10.5 + §10.8**: cross-references to Communication §24a's concrete enforcement; canonical-envelope shape state-dependent across the three wire codes.

**Why this decision**: (1) Manifest §4.13 split is preserved exactly — Communication owns route/auth/transport, Lifecycle owns readiness state, Logging owns payload schema; (2) single source of truth (Lifecycle `ReadinessGate`) eliminates duplicate-state race conditions; (3) closed-list route classification is testable via CI grep + AST signature checks; (4) three canonical wire codes (`SERVER_STARTING` / `SERVER_STOPPING` / `SERVER_NOT_READY`) replace ambiguous "NOT_READY" with state-distinguishing semantics, which the UI can map to different retry strategies; (5) SSE / legacy `/rpc` / legacy `/changes` are explicitly covered by the gate, closing the audit's specific concern that legacy compatibility routes might bypass; (6) init-error reason isolation prevents leaking sensitive boot details to non-health endpoints (preserves R6-13 + Logging future §13.7 redaction).

**Files / sections changed**:
- `04_communication/future/00_communication_future_architecture.md` §20.1 — error mapping table extended with `ServerStartingError` + `ServerStoppingError` + clarified `ServerInitError`.
- `04_communication/future/00_communication_future_architecture.md` §23.11 (new subsection) — full readiness-gate contract: ownership split, source of truth, allowed/disallowed endpoints, canonical wire codes, envelope shape, init-error isolation, SSE behaviour, legacy `/rpc` behaviour, legacy `/changes` behaviour, forbidden patterns, 11 acceptance criteria.
- `04_communication/future/01_communication_implementation_blueprint.md` §21.1 — error mapping table extended with the three canonical readiness wire codes.
- `04_communication/future/01_communication_implementation_blueprint.md` §24a (new section) — `ReadinessGateMiddleware` concrete blueprint: ReadinessGateView injection + route classification (4 classes) + middleware pattern + 503 response builder per state + SSE + legacy `/rpc` + legacy `/changes` integration + 11 acceptance tests + 5 static checks.
- `04_communication/future/01_communication_implementation_blueprint.md` §24.1 — `/health` handler classification clarified (PUBLIC_HEALTH; bypasses readiness-gate middleware; may include init_error reason for operator visibility); response shape extended with `starting` / `stopping` / `not_ready` status values.
- `07_lifecycle/future/00_lifecycle_future_architecture.md` §21.3.1 — RCG-003 reconciliation note added; "NOT_READY" wording mapped to three canonical wire codes.
- `07_lifecycle/future/01_lifecycle_implementation_blueprint.md` §10.5 — cross-reference to Communication Blueprint §24a's concrete enforcement.
- `07_lifecycle/future/01_lifecycle_implementation_blueprint.md` §10.8 — canonical envelope shape rewritten to declare three state-dependent wire codes; cross-reference to Communication Blueprint §24a.4 builder code.

**Cross-layer impact**:
- **Lifecycle**: zero functional change — Lifecycle architecture / blueprint already declared `ReadinessGate` + `ReadinessGateView` + state-transition semantics. Reconciliation notes added to §21.3.1 + §10.5 + §10.8 to point at the now-explicit Communication contract.
- **Communication**: Communication architecture + blueprint formally declare the route-handler enforcement contract; this is the substantive change. Three canonical wire codes added. `ReadinessGateMiddleware` shape declared.
- **Logging & Diagnostics**: zero functional change — `HealthAssessor` payload + `InitState` adapter + `DiagnosticIdGenerator` + `lifecycle.readiness_gate.rejected` event subscriber all already approved. Communication's middleware consumes these; Logging's existing contracts cover the consumption side.
- **UI**: Communication §20.1 + Blueprint §21.1 list three canonical wire codes. UI's typed-error mapping (per UI Architecture §22.7) consumes these explicitly (UI shows "server starting; please retry shortly" / "server is shutting down" / "server not ready; contact support" — distinct user messages per state). UI future already references `ServerStartingError` per UI Architecture §22.1; no UI change required for this batch (the wire codes are received via Communication's error envelope).
- **Services & Jobs**: zero functional change — Application Services are invoked by Communication route handlers only after readiness is true. The middleware blocks the call from reaching Services before readiness.
- **Database**: zero functional change — Database boot is at Phase 5; readiness becomes true at Phase 9 (after all components including Database). The readiness gate prevents protected requests from reaching Database before it is initialized.
- **Configuration & Identity**: Configuration provides `ReadinessGateConfig` typed view (defaults + Configuration-tunable per-state retry-after values). No structural change required.
- **Cross-Cutting Primitives**: zero functional change — `lifecycle.readiness_gate.rejected` event already in operational/observability registry per Architecture §6.6. Communication's middleware publishes the event; Logging subscribes.

**Verification**: validation searches recorded in this RCG-003 Resolution Notes section. Communication formally declares the readiness-gate contract; Lifecycle's directive in §21.3.1 has a matching Communication-side acceptance; `SERVER_STARTING` + `SERVER_STOPPING` + `SERVER_NOT_READY` are the three canonical wire codes referenced consistently across both layers.

**Residual risk**: none functional. Naming-wise, the older Lifecycle wording "NOT_READY" remains in the §21.3.1 prose as a legacy-term reference inside the reconciliation note; the canonical codes are the three above. Future text changes that add new readiness-rejection paths must use one of the three canonical codes.

---

### Validation searches performed

```
grep -n 'SERVER_STARTING\|SERVER_STOPPING\|SERVER_NOT_READY\|NOT_READY\|Retry-After\|readiness gate\|ReadinessGate\|ReadinessGateView\|ReadinessGateMiddleware' \
  04_communication/future/00_communication_future_architecture.md \
  04_communication/future/01_communication_implementation_blueprint.md \
  07_lifecycle/future/00_lifecycle_future_architecture.md \
  07_lifecycle/future/01_lifecycle_implementation_blueprint.md
  → SERVER_STARTING canonical: declared in Communication §20.1 + §23.11 + Blueprint §21.1 + §24a; referenced in Lifecycle §21.3.1 reconciliation note + §10.8 envelope.
  → SERVER_STOPPING canonical: declared in Communication §23.11 + Blueprint §24a + §21.1; referenced in Lifecycle §10.8 envelope.
  → SERVER_NOT_READY canonical: declared in Communication §20.1 (R6-13 preserved) + §23.11 + Blueprint §21.1 + §24a; referenced in Lifecycle §10.8 envelope.
  → "NOT_READY" bare wording: only in Lifecycle §21.3.1 reconciliation note (mapped to canonical codes) + §21.3.1 closed-list table cell text + Lifecycle Blueprint §10.7 (where it points to canonical §10.8 envelope).
  → ReadinessGate / ReadinessGateView / ReadinessGateMiddleware: Lifecycle owns Gate + GateView; Communication owns Middleware; single source declared in Lifecycle Blueprint §10.5 + Communication Blueprint §24a.1.

grep -n '/events\|/rpc\|/changes' \
  04_communication/future/00_communication_future_architecture.md \
  04_communication/future/01_communication_implementation_blueprint.md \
  07_lifecycle/future/00_lifecycle_future_architecture.md \
  07_lifecycle/future/01_lifecycle_implementation_blueprint.md
  → /events: classified PROTECTED_BUSINESS in Communication §23.11.4 + Blueprint §24a.5; rejected before readiness; existing streams close gracefully on shutdown.
  → /rpc: classified LEGACY_COMPATIBILITY in Communication §23.11.4 + §23.11.8 + Blueprint §24a.6; rejected before readiness with canonical envelope.
  → /changes: classified LEGACY_COMPATIBILITY in Communication §23.11.4 + §23.11.9 + Blueprint §24a.6; rejected before readiness.

grep -n 'init_error\|diagnostic_id\|503\|Service Unavailable' \
  04_communication/future/00_communication_future_architecture.md \
  04_communication/future/01_communication_implementation_blueprint.md \
  07_lifecycle/future/00_lifecycle_future_architecture.md \
  07_lifecycle/future/01_lifecycle_implementation_blueprint.md
  → init_error: visible only on /health + /ready (R6-13 + Logging future §13.7 + Architecture §23.11.6 + Blueprint §24a.4 + §24.1); never on protected-endpoint 503 body.
  → diagnostic_id: required on every readiness-rejection envelope per Communication Architecture §23.11.5 + Blueprint §24a.4 + Lifecycle Blueprint §10.8.
  → 503: state-dependent canonical wire codes consistently used.
```

### Follow-up dependencies (out-of-scope for Batch 3)

1. **UI Blueprint** may add explicit typed-error rows for `ServerStartingError` / `ServerStoppingError` / `ServerNotReadyError` so that the user-visible message + retry behavior is locale-aware per state. UI Architecture §22.1 already references `ServerStartingError`; UI Blueprint can extend per Communication Blueprint §21.1's three canonical codes. Out-of-scope for Batch 3 (UI future not in allowed-files list).

2. **Configuration & Identity Blueprint** may formalize `ReadinessGateConfig` typed view with the per-state `retry_after_*_seconds` defaults (5 / 30 / 30) referenced by Communication Blueprint §24a.3. Out-of-scope for Batch 3 (Configuration future not in allowed-files list).

3. **Logging Blueprint** subscriber for `lifecycle.readiness_gate.rejected` event (already approved in Cross-Cutting Architecture §6.6) — no additional Logging change needed; subscriber registration is implementation-time detail per Logging Blueprint §19.

These follow-ups are dependencies on consumer-side cleanup; they do not block the canonical contract declared by Batch 3.

---

**End of RCG-003 Lifecycle / Communication Readiness Resolution Notes.**

---

## Batch 5 Communication Export Download Resolution Notes

### Export Download Mapping Resolution

**Problem**:
- UI Batch 4 made `download_file(case_id: int, filename: str, context)` case-attachment-only and introduced `download_export(export_id, context)`.
- Communication future text still described export-result download via the older nullable / overloaded download shape in follow-up audit notes, leaving the transport mapping ambiguous for future implementation.

**Root cause**:
- Communication future had been written while export-result delivery was still framed around a generic file-stream path and legacy `/rpc` compatibility thinking.
- UI Gateway reconciliation happened first, so Communication retained stale download semantics even after the UI contract split.

**Options considered**:
1. Keep nullable `case_id` in Communication. Rejected: hides operation intent, weakens type safety, and conflicts directly with the canonical UI Gateway contract.
2. Separate case-file and export-download methods. Chosen: preserves explicit ownership, keeps routes / authz / service mapping unambiguous, and matches UI Batch 4.
3. Use a single typed `FileRef` abstraction for all downloads. Rejected for this batch: could work in a future redesign, but no approved cross-layer `FileRef` contract exists today and introducing one here would exceed the targeted reconciliation scope.

**Chosen decision**:
- Keep `ApiClient.download_file(case_id: int, filename: str, context)` as the case-attachment-only method.
- Add / declare `ApiClient.download_export(export_id: str, context)` as the export-result-only method.
- Use separate routes:
  - `GET /api/v1/files/{case_id}/{filename}` for case attachments.
  - `GET /api/v1/export/{export_id}/download` for export results.
- Use separate typed path-param schemas:
  - `CaseFileDownloadPathParams(case_id: int, filename: str)`
  - `ExportDownloadPathParams(export_id: str)`
- Legacy nullable / sentinel `case_id` handling, if still needed, lives ONLY inside the removal-gated `/rpc` compatibility shim.

**Why this decision**:
- It exactly matches the canonical UI Gateway contract already approved in Batch 4.
- It prevents export-result authorization from masquerading as case-file authorization.
- It keeps FileService ownership limited to case attachments while ExportApplicationService owns export-result delivery.
- It gives future coding workers one unambiguous answer: exports never use `case_id=None`.

**Files / sections changed**:
- `layers/04_communication/future/00_communication_future_architecture.md`
  - §8.11 backward compatibility strategy
  - §8.13 conceptual API groups
  - §10.1 / §10.12 typed ApiClient surface
  - §13.5 / §13.7 service mapping + acceptance
  - §17 upload / download contract
  - §23.11 readiness protected-route list
- `layers/04_communication/future/01_communication_implementation_blueprint.md`
  - §5.6 route registration
  - §8.1 endpoint mapping table
  - §10.1 ApiClient blueprint surface
  - §16.12 / §16.14 legacy `/rpc` compatibility rules
  - §18 upload / download blueprint

**Cross-layer impact**:
- **UI**: no UI contract change. Communication now matches the Batch 4 Gateway split: `download_file(...)` for case attachments, `download_export(...)` for exports.
- **Communication**: this batch's substantive change. ApiClient, route tables, authz mapping, compatibility notes, and acceptance checks are now explicit.
- **Services & Jobs**: no ownership change. Case attachments continue to map to FileService; export-result delivery continues to map to ExportApplicationService.
- **Database**: no ownership change. Database remains metadata-only for file references / export metadata if persisted; no file bytes / transport semantics moved into Database.
- **Configuration & Identity**: no structural change. `IdentityContext` continues to flow through Communication into the owning Service boundary for authorization.
- **Lifecycle**: no structural change. Readiness gating now lists both download routes explicitly so neither bypasses startup protection.
- **Logging & Diagnostics**: no structural change. Both download endpoints continue to use the canonical Communication error envelope and correlation flow.

**Verification**:
- Confirm Communication Architecture + Blueprint contain separate case-file and export-download rows, methods, and acceptance checks.
- Confirm no active Communication future contract text says export downloads use `download_file(case_id=None, ...)`.
- Confirm any historical nullable / sentinel form is mentioned only as compatibility-only / rejected historical behavior inside resolution or legacy-shim notes.

**Residual risk**:
- One UI architecture example and one UI blueprint example still use the old `gateway.download_file(case_id=None, ...)` export flow outside the Gateway contract sections. Those UI future files were out of scope for Batch 5 and should be cleaned in a future UI-only reconciliation batch.

---

## Batch 10 — Communication IdentityContext Field Migration Resolution Notes (NEW-001-discovery-2)

**Status**: Resolved by Batch 10 (extended scope) on 2026-05-06.

**Files modified**:
- `layers/04_communication/future/01_communication_implementation_blueprint.md` — §12.2 + §12.4 + §12.5 + §12.6 rewritten with canonical fields.
- `layers/00_cross_reference_audit.md` — Batch 10 status section updated with NEW-001-discovery-2 closure.

**Finding addressed**: NEW-001-discovery-2 — 6 active sites in this Blueprint used legacy `IdentityContext(user=..., source=ContextSource.RPC|INTERNAL_JOB|UI, ...)` form, contradicting the canonical `IdentityContext(actor=..., actor_kind=ActorKind.X, source=IdentitySource.x, ..., correlation_id=...)` shape declared by Configuration future §6.4.1 (Batch 7).

**Sites migrated**:
1. **§12.2 request_context_middleware** — `IdentityContext(user=..., source=ContextSource.RPC, ...)` → canonical with `actor=`, `actor_kind=ActorKind.USER`, `source=IdentitySource.rpc`, `correlation_id=` (extracted from `X-Correlation-Id` header with fallback). Migration-shim ContextVar set call updated from `current_user_var.set(context.user)` to `current_user_var.set(context.actor)` (legacy ContextVar name retained intentionally for shim).
2. **§12.4 Header → IdentityContext mapping table** — Updated row labels: `user` → `actor`; `source = ContextSource.RPC` → `source = IdentitySource.rpc`; added `actor_kind = ActorKind.USER` row + `correlation_id` row mapping `X-Correlation-Id` (or fallback to `request_id`).
3. **§12.5 Server internal jobs / SYSTEM_CONTEXT** — Reframed: Communication does NOT mint SYSTEM contexts; Lifecycle does (per Configuration §6.4.3 + Lifecycle blueprint §8.5). Replaced legacy constant with canonical Lifecycle-owned construction example (`actor='SYSTEM'`, `actor_kind=ActorKind.SCHEDULER`, `scope=system_scope` (NOT None — scope is required per Configuration §6.4.1), `source=IdentitySource.scheduler`, deterministic `request_id` + `correlation_id`).
4. **§12.6 client constructs** — Section title updated from "Client obtains user / scope" to "Client obtains actor / scope". Construction example rewritten with `actor=getpass.getuser()`, `actor_kind=ActorKind.USER`, `source=IdentitySource.local_ui`, `correlation_id=`.

**Verification** (greps run after edits):
- `grep -n "IdentityContext(user=" layers/04_communication/future/01_communication_implementation_blueprint.md` → zero active matches in active sections; only Resolution Notes / forbidden-pattern callouts.
- `grep -n "ContextSource\." layers/04_communication/future/01_communication_implementation_blueprint.md` → zero active matches in active code/tables; only Resolution Notes / forbidden-pattern callouts.
- `grep -n "IdentitySource\.\(rpc\|scheduler\|local_ui\)" layers/04_communication/future/01_communication_implementation_blueprint.md` → canonical enum forms active in §12.2, §12.4, §12.5, §12.6.
- `grep -n "actor_kind=ActorKind\." layers/04_communication/future/01_communication_implementation_blueprint.md` → canonical `actor_kind` field present in all relevant constructions.
- `grep -n "correlation_id" layers/04_communication/future/01_communication_implementation_blueprint.md` → required field now present in all IdentityContext construction examples.

**Cross-reference verification**:
- Communication Architecture §3.8, §9.5, §11.9 ✅ canonical (Batch 10).
- Communication Blueprint §12.2, §12.4, §12.5, §12.6 ✅ canonical (this Resolution Notes).
- UI Architecture §7.6 ✅ canonical (Batch 10 / NEW-001-extension).
- UI Blueprint §10.5 ✅ canonical (Batch 10 original scope).
- Services Architecture §16.1 ✅ canonical (Batch 10 sub-finding).
- Services Blueprint §9.5 ✅ canonical (Batch 8 — pre-existing alignment).
- Configuration Architecture §6.4.1 ✅ canonical owner (Batch 7).

**Residual risk**: none. All 16 active mention sites of legacy `user=` / `ContextSource` form discovered across Communication + UI + Services future files are now closed at canonical form. Cross-layer alignment fully intact.

---

**End of Batch 10 — Communication IdentityContext Field Migration Resolution Notes (NEW-001-discovery-2).**

---

## Batch 10 Final Cleanup — Active Stale Wording Removal Resolution Notes

**Status**: Resolved by Batch 10 Final Cleanup on 2026-05-06 (after analyst's broader validation greps caught residual sites the constructor-only grep missed).

**Files modified**:
- `layers/04_communication/future/01_communication_implementation_blueprint.md` — §2.4 line 104 + §12.1 line 1734 + §12.8 line 1882 rewritten with canonical field references.
- `layers/04_communication/future/00_communication_future_architecture.md` — §9.5 line 990 + §11.10 line 1350 rewritten with canonical field references (extended scope per analyst's "unless validation finds active stale Communication Architecture occurrence" rule).
- `layers/00_cross_reference_audit.md` — Batch 10 status section updated with Final Cleanup closure.
- `audit/batch_10_closure.md` — closure report updated.

**Finding addressed**: Residual stale wording in Communication future files that the constructor-only grep (`IdentityContext\(user=` + `ContextSource\.`) failed to catch:
1. **§2.4 line 104** (Communication Blueprint): IdentityContext frozen DTO field listing used legacy `user + ip + scope + source + request_id` form (active approved-input description, not Resolution Note).
2. **§12.1 line 1734** (Communication Blueprint): Database write_audit example used `actor=context.user` (legacy field access, active code).
3. **§12.8 line 1882** (Communication Blueprint): Forbidden-pattern callout said "must use `context.user` parameter" (legacy field reference, active normative wording).
4. **§9.5 line 990** (Communication Architecture): Migration-only ContextVar set example used `context.user` (legacy field access, active code).
5. **§11.10 line 1350** (Communication Architecture): Database write_audit prescriptive text used `actor=context.user` (legacy field access, active normative wording).

**Resolution summary**:
1. **§2.4 line 104**: Field listing rewritten to canonical `actor + actor_kind + scope + ip + request_id + correlation_id + role + token_id + source` shape with explicit "single source of truth = Configuration §6.4.1" reference. Legacy `user` field listed as REMOVED.
2. **§12.1 line 1734**: `actor=context.user` → `actor=context.actor` with inline annotation citing Configuration §6.4.1 + Batch 7.
3. **§12.8 line 1882**: Forbidden-pattern callout rewritten — replacement text now reads `must use context.actor from explicit IdentityContext parameter`. Legacy ContextVar name `current_user_var` retained intentionally as documented migration-shim name.
4. **§9.5 line 990**: ContextVar set code block: `current_user_var.set(context.user)` → `current_user_var.set(context.actor)` + comment block explaining canonical field vs migration-shim ContextVar name.
5. **§11.10 line 1350**: Database write_audit prescriptive text: `actor=context.user` → `actor=context.actor` with inline canonical citation.

**Verification** (broader validation greps run after edits):
- `grep -n "context\.user" layers/04_communication/future/*.md` → zero active matches; remaining matches are inside Resolution Notes / forbidden-pattern callouts / explanatory comments referring to legacy as REMOVED.
- `grep -n "user \+ ip \+ scope" layers/04_communication/future/*.md` → zero active matches.
- `grep -n "IdentityContext frozen DTO.*user" layers/04_communication/future/*.md` → zero active matches.
- `grep -n "context\.actor" layers/04_communication/future/*.md` → canonical form present in §2.4 + §11.10 + §12.1 + §12.2 + §12.8 + §9.5.

**Residual risk for Batch 10 Final Cleanup**: none for Communication future files. All active stale wording closed.

**NEW DISCOVERY (out-of-scope for Final Cleanup — requires separate batch)**:

The broader validation greps caught **6 active `context.user` sites in Services & Jobs future files** that the original Batch 8 Resolution Notes claim were already migrated:
- `layers/05_services_and_jobs/future/00_services_jobs_future_architecture.md:2691` — `actor=context.user,` (active code).
- `layers/05_services_and_jobs/future/01_services_jobs_implementation_blueprint.md:544` — `actor=context.user,` (CaseApplicationService).
- `layers/05_services_and_jobs/future/01_services_jobs_implementation_blueprint.md:551` — `actor=context.user` in CASES_ADDED_EVENT_INSTANCE.
- `layers/05_services_and_jobs/future/01_services_jobs_implementation_blueprint.md:578` — `actor=context.user,`.
- `layers/05_services_and_jobs/future/01_services_jobs_implementation_blueprint.md:586` — `actor=context.user` in CASES_UPDATED_EVENT_INSTANCE.
- `layers/05_services_and_jobs/future/01_services_jobs_implementation_blueprint.md:3392` — `actor=context.user`.

Services Blueprint Resolution Notes at lines 4738, 4741 (Batch 8) explicitly claim:
> `actor=context.user` replaced with canonical `audit_ctx = AuditContext.from_identity(context, operation='case.create')` + `txn.write_audit(audit_ctx=audit_ctx, ...)`.

But the actual code at the 6 sites above still uses `actor=context.user`. **Batch 8 closure was incomplete at the code level despite Resolution Notes claiming closure.**

This is a NEW sub-finding **NEW-001-discovery-4** out-of-scope for this Final Cleanup (Services & Jobs files were explicitly forbidden by analyst's allowed-files rule). Tracked for a separate Services-only batch (e.g., Batch 12 — Services audit_ctx Migration Completion).

**Validation grep proof**: `grep -n "context\.user" layers/05_services_and_jobs/future/*.md` returns 6 active matches in the listed line numbers; Batch 8 Resolution Notes claimed `actor=context.user` was replaced but the actual edits did not close all sites.

---

**End of Batch 10 Final Cleanup Resolution Notes.**
