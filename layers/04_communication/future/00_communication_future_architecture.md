# 00 — Communication Future Architecture

> **هذا الملف ليس implementation blueprint.**
> ليس Services design ولا UI design ولا Lifecycle design ولا Database design ولا Eventing/Reliability primitive implementation.
> هَدَفه: **حسم client/server transport boundary + auth boundary + serialization contract + cross-process event delivery + acceptance criteria** قَبل أَيّ implementation step في الطبقات التي تَستهلك Communication.

---

## 1. Purpose

`current/` كَشَفَ أن Communication الحالية:
- مَزيج من 4 ملفات monolithic (~9,400 سطر): `rpc_app.py` (3,639) + `api_client.py` (2,312) + `upload_staging.py` (2,095) + `scheduler.py` (1,405).
- تَستضيف `_RemoteModule` proxy mechanism يَعتمد على `sys.modules` monkey-patching ⇒ UI تَستورد `from modules import cases_db` وتَجِد proxy يُحَوِّل إلى RPC تَلقائياً.
- تَملك 12 module proxies + READ_FUNCTIONS + WRITE_FUNCTIONS allowlists hardcoded في `rpc_app.py`.
- تَستخدم legacy `/rpc` endpoint كـ catch-all dispatcher (`{module, function, args, kwargs}` → `{result | error}`).
- تَستخدم long-poll `/changes` بـ epoch UUID + 5 MB cap + heartbeat للـ cross-process events.
- تَحوي 145+ historical fix marker مُغَطّي auth chain + lock ordering + persist-first change_log + TLS pinning + secret store + pairing + LAN discovery.
- تَحوي boundary violations مُتَعَدِّدة: Communication ← Domain (12 modules)، scheduler → rpc_app (R5-4 heartbeat)، scheduler → tray UI، rpc_app يَكتب SQL مُباشَرَة لـ change_log.

هذا الملف يَحسِم:
1. **Server / Client / Standalone topology** كـ runtime concept (ليس layer property).
2. **Transport / API style** evaluated explicitly ضِد options (لا نَفترِض legacy RPC).
3. **API contract architecture** حَول Application Services (per Services & Jobs future §6).
4. **Server-side handler boundary** + Client-side API client boundary.
5. **`_RemoteModule` elimination plan** + transition strategy.
6. **Identity / Auth / Authorization boundary** بـ IdentityContext construction.
7. **Cross-process Eventing transport** (consuming Eventing primitive contracts).
8. **Change log / outbox direction** قَرار صَريح.
9. **Long-running jobs** + Upload/Download boundaries.
10. **Reliability consumption** (consuming Reliability primitive contracts).
11. **Security architecture** (TLS + pinning + token + pairing + LAN discovery transport).
12. **Migration path** من current `rpc_app.py` / `api_client.py`.

**ما لا يَفعَله هذا الملف**:
- ❌ لا يَكتُب كود.
- ❌ لا يَكتُب implementation blueprint.
- ❌ لا يُصَمِّم Services orchestration (Services & Jobs future يَملِك).
- ❌ لا يُصَمِّم UI (UI/future سَيَملِك).
- ❌ لا يُصَمِّم Lifecycle ordering (Lifecycle/future سَيَملِك).
- ❌ لا يُصَمِّم Database storage (Database future يَملِك).
- ❌ لا يُنفِّذ Eventing / Reliability primitives (Cross-Cutting Primitives يَملِك contracts).
- ❌ لا يَفترض legacy `/rpc` كـ target architecture.
- ❌ لا يَنسَخ `rpc_app.py` كـ future design.

---

## 2. Current Lessons

> **مَصدَر**: `current/` 17 preservation summary + 02 rpc_server + 03 rpc_client_proxy + 04 event_bus_and_change_listener + 05 scheduler_circuit_breaker + 06 upload_staging + 08 security_pairing + 10 rpc_contract + 12 boundary_violations + 13 known_issues_active + 16 weaknesses + قراءة `server/rpc_app.py` + `modules/api_client.py` + `utils/event_bus.py` + `utils/change_listener.py` + `utils/circuit_breaker.py`.

### 2.1 Current strengths to preserve

#### Authentication chain (rpc_app + api_client)
- **Bearer token** per-client registry `(token_id, token_value)` with **constant-time compare** (SRV-TIMING — no early-break to block timing attacks).
- **Token length minimum 32** (F-039).
- **X-Caller-User** URL-encoded + sanitized + 256-byte cap (R5-1 + F-040).
- **X-Caller-Scope mandatory** + ContextVar (F-003 + R7-1) — fail-closed on absent scope.
- **Idempotency cache** namespaced by `(token_id, key)` (SRV-02).
- **F-14 cache clear** on token rotation.
- **F-24 strict ordering**: auth → rate-limit → init-error → payload → allowlist → idem.
- **SRV-11 generic 401** (no info leak).
- **F-036 frozen-build pytest reject** (PyInstaller has no shell entry to pytest sentinel).
- **Per-IP rate limit (F-045)** + **per-token rate limit (Batch 05 / Snake.md 3.4+3.8)** post-auth.

#### TLS + cert pinning
- **error.md #34 / C1**: urllib3 `assert_fingerprint` validates SHA-256 DER hash AT CONNECT TIME. Body NEVER sent on pin mismatch.
- **TLS-01 round-trip verification**, **TLS-02 lowercase SAN**, **SRV-12 IPAddress SAN** for IP-literal.
- **F-002 3-step validation** (file + parse + match).
- **F-29 atomic config write**.
- **Self-signed-friendly** — no CA chain dependency (LAN deployment ideal).
- **Transport floor**: no HTTPS → HTTP downgrade (api_client refuses).

#### Persist-first change log (cross-process events foundation)
- **Allocate seq → persist to SQLite → append to in-memory deque → notify_all** (error.md #23 + R4-5).
- **F-001 `_persisted_seq` cursor** exposed to `/changes`.
- **F-022 sole blessed entry-producer** (`_append_change`).
- **F-013 monotonic_ts mandatory**.
- **F-007 deque maxlen** (O(1) auto-discard).
- **Strict INSERT** (Batch 06 / Snake.md 3.15).
- **30-day retention**.

#### Long-poll `/changes` protocol
- **`since=N` cursor** + **5-30s timeout**.
- **Epoch UUID per server boot** — mismatch ⇒ `full_resync: true` (CLI-16: only act on ACTIVE mismatch).
- **5 MB payload cap** (Batch 06 / Snake.md 3.17) — partial + `more: true` hint.
- **R5-4 heartbeat every 5 min** advances cursor.
- **Validation**: `since>=0` (Batch 06 / Snake.md 3.9).

#### Pairing invite (`tradem://v1/?h=...&p=...&t=...&f=...&u=...&s=...&l=...&v=...&e=...&g=...&c=...`)
- **4-layer protection**: CRC32 + HMAC + Expiry + Rate-limit.
- **F-25 HMAC deprecation window** (2026-05-01 cutover).
- **INV-01 30/60s decode rate limit**.
- **SRV-14 check_dns default False**.
- **Distinct exception types**: InviteError, InviteExpiredError, InviteRateLimitError.

#### Secret store (consumed by Communication for token at-rest)
- **3-tier**: DPAPI → Fernet → plaintext+WARNING.
- **Self-describing prefixes** (`dpapi:`, `fernet:`).
- **F-027 cache integrity** + **F-004 entropy lock** + **F-27 per-install entropy 32 bytes**.

#### LAN discovery
- **UDP port 8766**.
- **SRV-04 per-source rate limit** (1 RPS / 3 RPS burst).
- **SRV-13 SO_EXCLUSIVEADDRUSE** on Windows.
- **F-012 `(host, port, sender_ip)` dedup**.
- **Magic byte filter** + **multi-interface arming**.
- **Token NEVER in discovery channel**.

#### Server lifecycle (launcher)
- **F-06 OS file lock authoritative** + decision matrix.
- **F-002 startup wait 5s**.
- **R6-13 DB init error visibility** (503 on `/health`).
- **R5-6 graceful drain** (write_lock probe + uvicorn graceful + force_exit fallback).
- **SRV-08 cleanup ordering** (unsubscribe BEFORE PID release).
- **F-26 plaintext HTTP refuse** on non-loopback.
- **SRV-TLS-RACE actual_bind_host**.
- **In-process server** (uvicorn daemon thread) — preserves write_lock guarantee.

#### Client proxy (api_client)
- **F-018 atomic snapshot** pattern.
- **F-007 idempotency-aware retry** (pre-send vs post-send).
- **R4-9 exponential backoff** (0.5, 1.5, 4.5s).
- **60s default timeout** + `LONG_TIMEOUTS` dict (import_writer.write 300s, excel_importer.read_file 600s).
- **Batch 06 / Snake.md 3.11 401/403 → AuthenticationError** (no retry).
- **Batch 06 / Snake.md 3.12 Retry-After honored upward**.
- **Batch 06 / Snake.md 3.25 session.headers immutable**.
- **F-04 disabled POST_RPC_EVENTS** dual-publish — change_listener is sole publisher in client mode.
- **Self-healing on detected downgrade** (transport floor).
- **CLI-01 close session outside lock**.
- **CLI-06 deterministic idempotency key** + override.
- **F-024 cleanup categorization** (pre-send vs post-send error).

#### Change listener (cross-process bridge)
- **R5-8 client-mode-only** (server lacks meaning).
- **R9-2 pause/resume** on RPC_DISABLED/ENABLED.
- **CL-5 generation token** — rapid stop/start races prevented.
- **CL-6 one-shot RPC subscription**.
- **Deferred publish** — listener thread doesn't block on subscribers.
- **AuthenticationError stops loop** + **escalating failure logs** (Batch 06 / Snake.md 3.13).

#### Server watchdog
- **2-failure threshold + 30s poll + 5s probe**.
- **WDG-01 slow-response WARNING** (>60% of timeout).
- **Batch 06 / Snake.md 3.14 transition ordering** (flip dispatch BEFORE state).
- **F-11 + R9-2 version mismatch dispatch flip**.

#### Wire contract (rpc_types)
- **Tagged dict format** (`__type__` registry lookup).
- **4 registries**: dataclass + enum + exception + builtins.
- **ISO 8601 datetime, base64 bytes, Decimal-as-string**.
- **SRV-05 exception extras transport**.
- **`allow_nan=False`** outgoing (load-bearing).
- **Unknown __type__ → WARN + raw dict fallback** (DO NOT silence).

#### Body + argument validation
- **64 MB body cap** (Batch 05 / Snake.md 3.2).
- **JSON pathology scan** (Issue 013).
- **SRV-03 chunked-transfer wrapping**.
- **F-035 payload shape validation**.
- **`_MAX_RPC_ARGS=1000` / `_MAX_RPC_KWARGS=500`**.

### 2.2 Current weaknesses to remove

#### `_RemoteModule` + sys.modules monkey-patching (boundary violation)
- `main.py` يَستبدل entries في `sys.modules`: `modules.cases_db → _RemoteModule('cases_db')` (12 modules total).
- UI imports `from modules import cases_db` and finds proxy that synthesizes RPC calls.
- **Two-phase monkey-patch** (Wizard-bug #3): updates `sys.modules['modules.cases_db']` AND `setattr(_modules_pkg, 'cases_db', proxy)`.
- **F-038 pre-bound dataclasses cache** (`ImportReport`, `WriteResult`, `FileSpec`, `SaveResult`) needed because `from modules.X import ClassName` must return real class for `isinstance()`.
- **Brittle import order** + **fragile timing** (excel_exporter NOT installed in sys.modules — KNOWN LIMITATION).
- **Manifest §6 anti-pattern** explicit + Architecture Rules §3 forbidden.

#### Communication ← Domain coupling (12 modules hardcoded)
- `server/rpc_app.py:46+`: 12 modules whitelisted (`cases_db`, `history_db`, `column_meta_db`, `mapping_db`, `settings_db`, `status_db`, `import_writer`, `case_service`, `import_validator`, `excel_importer`, `excel_exporter`, `logic`).
- Adding new module = code change in `rpc_app`.
- `rpc_app` knows schema (SQL writes for `change_log` + `notification_dead_letter` table awareness).
- Changes in domain signatures break rpc_app dispatch.

#### Scheduler ↔ rpc_app coupling (R5-4 heartbeat)
- `scheduler.py:441-443` imports `from server import rpc_app; rpc_app.record_change('heartbeat', ...)`.
- Tight coupling: scheduler assumes server-mode only.
- **Manifest §4.3 split** decided this is REMOVED ⇒ scheduler publishes `heartbeat.triggered` event ⇒ Communication subscribes.

#### Scheduler → tray UI direct call (boundary violation)
- `scheduler.py:131-142` imports `from modules import tray; tray.show_balloon(...)` on circuit breaker open.
- Service ← UI coupling.
- **Resolved at Services & Jobs future §9 + Cross-Cutting §6.1** ⇒ event publication + UI subscribes.

#### Fat `rpc_app.py` (3,639 lines)
- Mixes: auth chain + dispatch + idempotency + change-log writes + import session management + presence + diagnostics + metrics + endpoint routing.
- Cannot be tested module-by-module.

#### Fat `api_client.py` (2,312 lines)
- Mixes: configuration + session + retry + scope/limit/file injection + proxy module shells + monkey-patching + change_listener wiring + auth boundary.

#### `/rpc` as catch-all (no clean API schema)
- Single `POST /rpc` endpoint handles ALL operations via `{module, function, args, kwargs}` payload.
- No typed request/response schemas at HTTP level.
- No OpenAPI documentation.
- Wire contract is implicit (tagged dicts at JSON layer).
- Schema drift risk: any backward-incompatible signature change breaks clients silently until first call.

#### Hidden endpoint whitelist
- READ_FUNCTIONS + WRITE_FUNCTIONS hardcoded per module in `rpc_app.py`.
- Adding endpoint = code change in catch-all dispatcher.

#### Schema awareness in `rpc_app` (SQL writes)
- `server/rpc_app.py:~2479` (Batch 06 / Snake.md 3.15): `conn.execute('INSERT INTO change_log (seq, kind, monotonic_ts, payload) VALUES (?, ?, ?, ?)', ...)`.
- BL-state schema embedded in transport layer.

#### change_log / polling limitations
- 5 MB payload cap forces partial responses with `more: true` hint.
- Long-poll latency 0-500ms.
- Client offline beyond 30-day retention ⇒ catch-up impossible (full resync).
- No SSE / WebSocket / push delivery.

#### Cross-process event ambiguity
- `event_bus.publish(...)` direct calls scattered across UI/Services/Database.
- No declarative typed event registry (`Events.SETTINGS_CHANGED` is bare string constant in `setting_keys.py`).
- Caller-publishes IMPORT_COMPLETED KNOWN LIMITATION (resolved per Services & Jobs future §11.15 via post-commit hook).

#### Upload staging boundary confusion
- `utils/upload_staging.py` (2,095 lines) shared between Communication (api_client integration) and Services (orchestration).
- Manifest §4.9 marks shared ownership "يَحتاج تأكيد".
- `api_client._stage_file_specs` directly invokes upload_staging.

#### Retry / circuit breaker ownership ambiguity
- 6 ad-hoc retry implementations (api_client R4-9, file_manager SMB, upload_staging SMB, excel_exporter, ical_exporter, import_writer FTS).
- `circuit_breaker = CircuitBreaker(...)` as module-level global in `scheduler.py`.
- **Resolved by Cross-Cutting Primitives** ⇒ Reliability primitive owns; Services + Communication consume via injected contracts.

#### 25+ locks across files + ~80 module-level globals
- Cross-file lock-ordering analysis required.
- Module-level state hard to test.

#### No type-safety on wire (tagged dicts runtime-checked)
- `__type__` registry lookup at deserialization.
- No JSON Schema / Protobuf / Avro validation.

#### Hardcoded thresholds (15+)
- 64 MB body, 30 RPS, 1h idem TTL, 5s write-lock, 30 days retention, 5-min heartbeat, etc.
- Most should be configuration-injected.

### 2.3 Historical incidents to remember

#### Proxy install timing fragility
- `excel_exporter` KNOWN LIMITATION: NOT installed in sys.modules ⇒ assumed proxy install before client-mode export.
- **Wizard-bug #3**: pre-fix only `sys.modules` updated ⇒ `from modules import cases_db` (eager) succeeded but `import modules.cases_db` (lazy) returned real module ⇒ silent dual-write bugs.
- Fix: two-phase monkey-patch (sys.modules + setattr).

#### Fatal dialog if proxy vanishes
- If `_RemoteModule` instance was GC'd or replaced ⇒ all UI code crashes (`AttributeError: '_RemoteModule' object has no attribute X`).

#### Token rotation cache invalidation
- F-14 audit fix: `configure()` clears entire idempotency cache to prevent revoked client replaying cached responses for 1h TTL.

#### Certificate fingerprint issues
- Pre-fix: pinning checked AFTER body sent ⇒ MITM possible during hand-shake. Fix: `assert_fingerprint` at connect time.
- Pre-fix: SAN case sensitivity ⇒ TLS-02 lowercase normalization.
- Pre-fix: IP-literal SAN missing ⇒ SRV-12 IPAddress SAN.

#### AuthenticationError loops
- Pre-fix: change_listener retried indefinitely on 401 ⇒ thousands of errors per hour.
- Fix Batch 06 / Snake.md 3.13: stop loop + ERROR log + operator must reconfigure.

#### Epoch mismatch silent
- Pre-fix: missing epoch field ⇒ false force_resync.
- Fix CLI-16: only act on ACTIVE mismatch (client previously had non-empty epoch).

#### Stale listener races
- Pre-fix: rapid stop/start ⇒ 2 listeners ⇒ events delivered N×.
- Fix CL-5: generation token ⇒ worker exits cleanly on token mismatch.

#### Shutdown / teardown event issues
- Pre-fix: Qt teardown ⇒ `invokeMethod` raises ⇒ silent dropped events.
- Fix F-003: log ERROR + stderr fallback.

#### Upload / share path failures
- Pre-fix: `Path.exists()` swallowed OSError in Python 3.12+ ⇒ SMB auth errors misclassified as "share not found".
- Fix 2026-04-23: `.stat()` preserves WinError codes.

#### Heartbeat-as-mitigation tripwire (F-011)
- KNOWN LIMITATION + tripwire — invariant غير enforceable by static analysis.
- Preserved as documented constraint per `feedback_tripwire_over_speculative_machinery.md`.

---

## 3. Future Responsibility

Communication **يَملِك** في future:

### 3.1 Client / server transport boundary
- HTTP server (server-side adapter exposing endpoints).
- HTTP client (client-side adapter calling endpoints).
- Connection lifecycle (connect / disconnect / reconnect).
- Transport-level failure surface (network error / TLS error / timeout).

### 3.2 API contract exposure
- Typed request / response schemas per endpoint.
- Endpoint grouping around Application Services (per Services & Jobs future §6).
- API documentation (OpenAPI or equivalent — see §25 decision).
- API versioning strategy (per §12).

### 3.3 Request / response serialization
- Wire format chosen explicitly (per §25).
- Class identity / type tagging.
- Error response shape.
- Pagination / filtering shape.
- Idempotency key support.

### 3.4 Authentication boundary
- Bearer token verification (preserved current behavior).
- Constant-time compare (SRV-TIMING preserved).
- TLS / cert pinning (preserved current model).
- Per-client token registry + revocation (preserved).
- Token length minimum 32 (preserved).

### 3.5 Authorization boundary handoff
- Communication enforces auth (token valid, cert valid).
- Communication does NOT decide business permissions.
- Communication constructs IdentityContext + passes to Application Service.
- Application Service / BL decides authorization based on context.

### 3.6 Token verification at boundary
- Per request: bearer token decoded, registered, constant-time matched.
- Cache invalidated on token rotation (F-14 preserved).
- Failed auth ⇒ generic 401 (SRV-11 preserved).

### 3.7 Request metadata extraction
- `X-Caller-User` URL-decoded + sanitized + 256-byte cap (preserved R5-1 + F-040).
- `X-Caller-Scope` mandatory, fail-closed on absent (preserved F-003 + R7-1).
- `X-Idempotency-Key` honored (preserved CLI-06).
- Client IP extracted from transport.

### 3.8 IdentityContext construction at boundary
- Per request: Communication constructs `IdentityContext(actor=..., actor_kind=ActorKind.USER, ip=..., scope=..., source=IdentitySource.rpc, request_id=..., correlation_id=...)` (per Configuration future §6.4.1 + Services & Jobs future §6.2). The canonical field is `actor` (NOT `user`); `actor_kind` classifies USER vs RPC_CALLER vs API_TOKEN per `ActorKind` enum (Configuration §6.4.1); `source` uses the `IdentitySource` enum (NOT a string literal). For RPC_CALLER / API_TOKEN paths, Communication sets `actor_kind` accordingly. `correlation_id` is required at construction (typically equal to inbound `X-Correlation-ID` / `X-Request-ID` header, or freshly-generated UUID4 if absent — per Configuration §6.4.1 notes). The earlier draft `IdentityContext(user=..., source='rpc', ...)` (legacy field naming + string-literal source) is REMOVED (Batch 10 / NEW-001 reconciliation).
- **Application Service ALWAYS receives `IdentityContext` as an explicit method parameter** — this is the future-approved, non-negotiable mechanism (per Services & Jobs future §16 + Configuration future §11).
- Communication **MAY** set ContextVars at the boundary **ONLY** for narrow uses: legacy compatibility shims, transitional adapters, and Logging correlation during migration.
- Future Application Services + BL + Database + UI MUST NOT rely on ContextVars for business / authorization / scope / audit-ownership decisions — those are driven by the explicit IdentityContext parameter.
- Any deeper-layer ContextVar read is **migration-only** with a documented removal gate (per §24).

### 3.9 Server-side endpoint adapter to Application Services
- Each public endpoint maps to an Application Service method (per Services & Jobs future §6).
- Endpoint handler is THIN: auth → schema validation → IdentityContext → Application Service call → response serialization.
- ZERO business logic in handlers.

### 3.10 Client-side API client adapter
- Typed methods matching Application Service surface.
- ZERO `_RemoteModule` / `sys.modules` mutation.
- ZERO hidden proxy that imitates `cases_db`.
- Explicit `api_client.create_case(input, context)` style methods.

### 3.11 Cross-process event transport
- Per Cross-Cutting Primitives §6.2: events declared `cross_process=True` need transport.
- Communication owns the **transport**; Eventing primitive owns the **contract**.
- Server-to-client: server publishes event ⇒ Communication transports ⇒ client Communication receives ⇒ client publishes locally.
- Client-to-server events: not first-implementation requirement (clients do not produce domain events; they trigger via Application Service requests which publish events server-side).

### 3.12 Event subscription transport
- Client subscribes to event stream (mechanism chosen per §15).
- Server provides stream endpoint OR push channel.
- Reconnect / resync / missed-event recovery owned by Communication.

### 3.13 Upload / download transport
- Communication transports bytes.
- Services / FileService / UploadStagingService orchestrate staging lifecycle (per Services & Jobs future §6.11 + §17.2).
- File Safety primitive validates paths.
- Database stores metadata only.

### 3.14 Long-running job request / status transport
- Job submit endpoint accepts request → returns job_id (or sync result for short jobs).
- Job status endpoint returns current state.
- Job cancel endpoint signals cancellation.
- Communication transports; Services owns job execution (per Services & Jobs future §22).

### 3.15 Error mapping between internal typed errors and wire errors
- Per §20: typed Service errors mapped to typed wire error responses.
- Generic `RuntimeError` + correlation_id for unknown errors (preserves Batch 05 / Snake.md 3.5 safe forwarding).
- Server traceback NEVER leaked.

### 3.16 Connection health
- Health endpoint contract (`/health` preserves R6-13 + 503 on DB init failure).
- Readiness vs liveness distinction (per §23).

### 3.17 Retry / timeout consumption through Reliability
- Per Cross-Cutting §11 + §15: Communication consumes Reliability primitive contracts.
- Named policies: `COMMUNICATION_REQUEST_RETRY`, `CHANGE_LOG_POLL_TIMEOUT`, `RPC_DEFAULT_TIMEOUT`.
- ZERO ad-hoc retry loops in Communication code.

### 3.18 Security pairing transport
- Pairing invite URI codec (preserved 4-layer protection).
- Invite verification flow.
- F-25 HMAC deprecation pattern preserved.
- Cert fingerprint exchange.
- Initial pairing handshake.

### 3.19 TLS / cert pinning transport behavior
- Server: TLS auto-gen + cert serving + fingerprint exposure.
- Client: cert fingerprint pinning at connect time (preserved error.md #34 / C1).
- F-002 3-step validation preserved.
- Self-signed-friendly trust model preserved.

### 3.20 LAN discovery protocol (if retained — see §22)
- UDP broadcast / response.
- Rate limiting (SRV-04).
- Per-source dedup (F-012).
- Magic byte filter.
- Token NEVER in discovery channel (preserved).

### 3.21 Compatibility transition away from legacy `/rpc`
- Per §24: migration plan from `rpc_app.py` + `api_client.py` + `_RemoteModule`.
- Compatibility shim window with removal gate.

> **القاعدة الأَساسية**: Communication يَملِك **transport + boundary translation + auth boundary + serialization + cross-process event delivery**، وليس business operations أَو storage أَو UI أَو lifecycle boot أَو scheduler/job execution.

---

## 4. Out of Scope

Communication **لا يَملِك** في future:

### 4.1 Business Logic territory
- ❌ Business rules.
- ❌ Deadline classification, notification eligibility, dedup keys, validation rules.
- ❌ Calling BL functions directly from handlers (Application Service mediates).

### 4.2 Services orchestration territory
- ❌ Application Service implementation (Services & Jobs owns).
- ❌ Use-case orchestration in handlers.
- ❌ Multi-step workflows.
- ❌ Long-running job execution (Services WorkerPool owns).
- ❌ Scheduler job execution (Services SchedulerPort owns).
- ❌ Background job execution.
- ❌ File staging lifecycle (Services UploadStagingService owns; Communication transports bytes only).

### 4.3 Database storage territory
- ❌ SQL strings.
- ❌ Raw connection / cursor.
- ❌ Repository implementations.
- ❌ Transaction mechanics (BEGIN / COMMIT / ROLLBACK).
- ❌ `database.get_connection()` (clients must NOT connect to PostgreSQL directly per §5).
- ❌ Schema awareness (current `change_log` SQL writes in `rpc_app.py` ⇒ moved to Database contract per §15).

### 4.4 UI territory
- ❌ QDialog / QMessageBox / PyQt6 imports in Communication core.
- ❌ Dialog rendering.
- ❌ Wizard / form / table presentation.
- ❌ User interaction flow.

### 4.5 Configuration & Identity territory
- ❌ Settings meaning / defaults / ranges.
- ❌ Secret storage (consumed via Configuration / SecretProvider contract).
- ❌ `current_user` / `current_ip` / `scope` ContextVars as the authoritative source for business / authorization / scope / audit-ownership decisions (Configuration owns identity semantics; Application Services receive IdentityContext as explicit parameter per Services & Jobs future §16). Communication **MAY** set ContextVars at the boundary ONLY for legacy compatibility / transitional adapters / Logging correlation during migration; any deeper-layer ContextVar read is migration-only with a removal gate (per §24).
- ❌ Direct `from utils import app_config / settings_db / setting_keys / local_settings / secret_store`.

### 4.6 Lifecycle territory
- ❌ Process boot ordering (Lifecycle owns).
- ❌ Process shutdown ordering (Lifecycle owns; Communication declares stop hooks).
- ❌ OS startup integration.
- ❌ Single-instance enforcement (current F-06 OS file lock — Lifecycle owns).
- ❌ Mode resolution (standalone / server / client decided by Configuration via RoleProfile per Configuration future).

### 4.7 Logging & Diagnostics territory
- ❌ Logging infrastructure.
- ❌ Sentry initialization.
- ❌ Diagnostic payload schema (Manifest §4.13: split between Communication transport + Logging schema).
- ❌ Metrics schema.

### 4.8 Eventing primitive implementation
- ❌ EventBus / EventRouter implementation (Cross-Cutting Primitives owns).
- ❌ Subscriber registry mechanics.
- ❌ Main-thread marshalling primitive (Eventing owns; UI adapter implements).
- ❌ Event descriptor registry (Eventing owns; Communication consumes via injected EventPublisher / EventSubscriber).

### 4.9 Reliability primitive implementation
- ❌ Circuit breaker state machine (Cross-Cutting Primitives owns).
- ❌ RetryExecutor implementation.
- ❌ Backoff strategy implementations.
- ❌ FailureClassifier implementation.

### 4.10 Cross-cutting primitives (Shared Foundation)
- ❌ File Safety primitive implementation.
- ❌ Path safety / sanitization (consumed via primitive).
- ❌ Token at-rest encryption (Configuration / SecretProvider owns).

> **القاعدة**: Communication يَطلُب هذه القُدرات عبر contracts؛ لا يَملِك semantics ولا implementation.

---

## 5. Server / Client / Standalone Topology Principle

> **القَرار الأَساسي**: server / client / standalone هي **runtime topology**، ليست خاصية لطبقة واحدة. كل طبقة تَلعَب دَور مُختَلِف بحَسَب الـ role، لكن الطبقات نَفسها لا تَتَغَيَّر.

### 5.1 Server role

**Process responsibilities**:
- Runs Communication **server** adapter (HTTP server exposing API).
- Runs server-side Application Services (per Services & Jobs future §6).
- Has Database access (PostgreSQL credentials + Repository instances).
- Runs server-owned background jobs through Services SchedulerPort + WorkerPool (per Services & Jobs future §10 + §22).
- Propagates events to clients via Communication transport (per §14).
- Exposes pairing / discovery endpoints (if retained per §22).

**What server does NOT do**:
- ❌ Render UI (UI is client-side).
- ❌ Run UI dialogs.
- ❌ Connect to remote PostgreSQL of OTHER servers (single-server design preserved; multi-server HA out of scope).

**Configuration source**: RoleProfile from Configuration (per Configuration future §15) reports `role='server'` ⇒ Lifecycle starts server-side components.

### 5.2 Client role

**Process responsibilities**:
- Runs desktop UI (Qt application).
- Runs Communication **client** adapter (HTTP client calling server API).
- Sends authenticated requests to server Application Services through API client.
- Subscribes to cross-process events from server (per §14).
- Performs local file staging via UploadStagingService (Services-owned, transports through Communication API per §17).

**What client does NOT do**:
- ❌ Connect directly to PostgreSQL.
- ❌ Know DB password / connection string.
- ❌ Run mutating server jobs (CLIENT_FORBIDDEN per Services & Jobs future §7.4 — `purge_deletions`, `auto_backup`, `change_log_heartbeat`, `check_cycle`, etc. all server-only).
- ❌ Import repositories directly (no `from modules import cases_db` returning real Repository).
- ❌ Import BL modules expecting domain decisions (BL is server-side; client receives results via API).

**Configuration source**: RoleProfile reports `role='client'` ⇒ Lifecycle starts client-side components only.

### 5.3 Standalone role

**Process responsibilities**:
- Single process runs ALL components: UI + Application Services + Database access + scheduler + jobs.
- No network transport for own operations (UI calls Application Services in-process).
- May still expose Communication server if user wants other clients to connect (rare).

**Boundary preservation in standalone**:
- UI still calls **Application Services** (NOT Repository directly).
- Application Services still consume Repository / BL / PolicyProvider per their contract.
- BL still pure deterministic.
- All boundaries from Architecture / Services / BL / Configuration future preserved.

**Useful for**:
- Local / single-user mode.
- Transitional mode during migration.
- Testing / development.

**Configuration source**: RoleProfile reports `role='standalone'` ⇒ Lifecycle starts everything in one process.

### 5.4 Topology decision matrix

| Feature | Server | Client | Standalone |
|---------|--------|--------|------------|
| UI | NO | YES | YES |
| Communication server adapter | YES | NO | OPTIONAL (rare) |
| Communication client adapter | NO | YES | NO (in-process calls) |
| Database connection | YES | NO | YES |
| Application Services in-process | YES | NO (called via API) | YES |
| Server-side jobs (cycle, backup, purge, heartbeat) | YES | NO | YES |
| Local file staging via UploadStagingService | YES | YES (via Communication transport) | YES |
| TLS termination | YES | NO (consumes via pinning) | NO (no transport) |
| Pairing / invite generation | YES | NO (consumes invite) | NO |
| LAN discovery | OPTIONAL (advertise) | OPTIONAL (probe) | NO |

### 5.5 Forbidden topology patterns

- ❌ **Client direct PostgreSQL access** — clients NEVER hold DB credentials. All data operations go through server Application Services via Communication API.
- ❌ **Client owning DB password** — secret_store on client holds API token + cert fingerprint, NEVER DB credential.
- ❌ **`_RemoteModule` as future architecture** — sys.modules monkey-patch is migration-only with removal gate (per §24). Client imports the explicit API client module, NOT a proxy of `cases_db`.
- ❌ **UI repository imports in client mode** — UI calls Application Service client facade methods, NOT repository proxies.
- ❌ **Server running UI** — server is headless (or runs minimal status UI; depends on UI/future decision).
- ❌ **Communication server in client mode** — clients don't expose APIs.
- ❌ **Multi-server PostgreSQL writes** — single-server design preserved (HA out of scope; preserved per Manifest §7.2 open).

### 5.6 Topology determined by Configuration

**Per Configuration future §15** (RoleProfile):
- Configuration reads role from app_config + machine identity.
- Lifecycle consults RoleProfile at boot.
- Lifecycle starts components for that role.
- Communication adapts behavior:
  - Server role: starts HTTP server, registers endpoints, accepts connections.
  - Client role: starts HTTP client, points to server URL, opens event subscription.
  - Standalone role: no network transport for own operations.

### 5.7 Acceptance for topology

- [ ] **Test**: server boot ⇒ HTTP server listening, Database connected, scheduler started.
- [ ] **Test**: client boot ⇒ no HTTP server bound, no DB connection, no server jobs registered.
- [ ] **Test**: standalone boot ⇒ no HTTP server bound (unless explicitly enabled), DB connected, all jobs run in-process.
- [ ] **Static check**: client modules zero `from modules.database` imports.
- [ ] **Static check**: client modules zero PostgreSQL connection string handling.
- [ ] **Static check**: zero `_RemoteModule` class definition in target codebase (allowed only in migration shim with explicit removal date).

---

## 6. Transport / API Style Evaluation

> **هذا قِسم إِلزامي. تَجاهُل process rule §4 = نَحن لا نَفترض legacy RPC. كل خِيار يُقَيَّم ضِد ضَرورَة.**

### 6.1 Options table

| Option | Strengths | Weaknesses | Fit for Windows desktop LAN | Packaging / debugging | Typed contracts | Event support | Migration cost | Recommendation |
|--------|-----------|------------|------------------------------|------------------------|-----------------|---------------|----------------|----------------|
| **Legacy `/rpc` wrapper (current)** | Already implemented; preserves all 145+ markers; minimal change | No typed schema at HTTP layer; catch-all dispatch (`module + function`); no OpenAPI; schema drift risk; obscures API surface; tied to `_RemoteModule` proxy | OK (HTTP works) | Excellent (already packaged) | NO (tagged dicts at JSON layer only) | Long-poll `/changes` (works) | None (zero migration) | NOT TARGET — keep ONLY as compatibility shim with removal gate |
| **JSON-RPC 2.0** | Standard spec; well-known; some tooling | Still RPC-shaped; no resource model; weak typed schemas; not common in Python ecosystem; doesn't solve `_RemoteModule` problem | OK | Good | WEAK (specs exist but ecosystem thin) | Requires separate stream | Medium (adapter rewrite) | NOT RECOMMENDED — solves wire format, not API model |
| **REST / resource-oriented HTTP API** | Standard; well-understood; cacheable; good ecosystem; OpenAPI tooling | Forces resource thinking which doesn't always match use cases (import_pipeline, notification_cycle, dispatch); verbosity for command-style ops | EXCELLENT | EXCELLENT (FastAPI, Pydantic, swagger) | YES (OpenAPI + Pydantic) | Requires separate stream | Medium (handler rewrite) | PARTIAL FIT — works for CRUD, awkward for command-style |
| **Command/Query HTTP API over JSON** | Maps cleanly to Application Services (each endpoint = one use case); typed schemas; OpenAPI; explicit; debuggable; HTTP stack | Less "RESTful" (some endpoints are POST verbs not resources); requires discipline | EXCELLENT | EXCELLENT | YES (OpenAPI + Pydantic) | Requires separate stream | Medium (handler rewrite + client rewrite) | **RECOMMENDED** for command/query operations |
| **OpenAPI-based HTTP API with typed schemas** | Same as command/query + machine-readable schema; client SDK generation possible; schema validation; debuggable; widely supported | Slight overhead | EXCELLENT | EXCELLENT | YES | Requires separate stream | Medium | **RECOMMENDED** as documentation/contract layer |
| **gRPC** | Strongly typed (protobuf); efficient binary; bidirectional streaming; typed errors; great for high-throughput | Heavy tooling; harder to debug (binary wire); proto file mgmt; harder to package on Windows desktop; client/server compat tricky for self-signed TLS scenarios; ecosystem smaller for desktop apps | POOR (Windows desktop packaging concerns; cert pinning interaction; debugging Wireshark less effective) | DIFFICULT (protobuf compiler in build; Windows TLS quirks) | YES (protobuf) | Native streaming | HIGH (full rewrite of transport + serialization + cert handling) | NOT RECOMMENDED — overkill; rejected for first implementation per §28.1 |
| **WebSocket** | Bidirectional push; full-duplex; standard | Stateful connection; reconnect complexity; requires its own framing; often paired with HTTP for commands | OK (Windows desktop supports) | OK (autobahn / wsproto / FastAPI) | NO (raw frames; need own schema) | Native | Medium (event transport only) | **CANDIDATE for event stream** if bidirectional needed |
| **Server-Sent Events (SSE)** | Server-to-client push; HTTP-based; reconnect built-in; simpler than WebSocket; works through HTTP infrastructure | One-direction (server→client); text only (UTF-8); no bidirectional | EXCELLENT (HTTP/1.1 + simple) | EXCELLENT (FastAPI supports) | Schema in payload | Native (server→client) | Medium (event transport only) | **RECOMMENDED for event stream** (server→client only suffices for current use cases) |
| **Long-poll `/changes` (current)** | Already implemented; preserves epoch UUID + 5MB cap + heartbeat + 30-day retention; battle-tested; firewall-friendly | Polling latency 0-500ms; client must repeatedly reconnect; bandwidth overhead; 30-day retention bound | EXCELLENT | EXCELLENT (already works) | Schema in payload | YES (current) | None (zero migration) | KEEP as fallback / compatibility (preserved invariants) |
| **Hybrid: HTTP API for commands/queries + SSE/WebSocket/changes for events** | Best of both: typed command/query API + native event stream; clear separation; debuggable | Two transport mechanisms to maintain | EXCELLENT | EXCELLENT | YES (commands) + payload schema (events) | Native (events) + N/A (commands) | Medium (commands rewrite + events stream addition) | **RECOMMENDED** |

### 6.2 Evaluation criteria explained

#### Windows desktop packaging
- Current: PyInstaller-packaged `.exe` distributed via SMB share or USB.
- Constraint: every dependency must work in PyInstaller bundle (some packages don't).
- gRPC: protobuf compiler + grpcio bundle complexity ⇒ harder.
- HTTP-based (FastAPI / requests / urllib3): proven to work in PyInstaller.

#### LAN deployment
- Current: server on one PC (BRAI29), clients on other PCs in same subnet.
- TLS self-signed (no public CA).
- Cert fingerprint pinning (no chain of trust).
- HTTP/1.1 with Bearer token (current) works on any LAN.

#### Debuggability
- HTTP + JSON: Wireshark, Fiddler, browser DevTools, curl all work.
- gRPC: requires gRPC reflection or grpcurl — fewer admins know.
- WebSocket: requires WebSocket-aware tools.
- SSE: works in `curl` and browser EventSource.

#### Typed request/response contracts
- Without typed schemas (current `{module, function, args, kwargs}`): runtime drift, client/server compat invisible until first call fails.
- With typed schemas (Pydantic + OpenAPI): compile-time / boot-time validation, schema-aware client SDK generation, interactive API docs.
- Current tagged dict format (`__type__` registry) provides class identity but not schema validation.

#### Auth / token handling
- All HTTP options support Bearer tokens.
- gRPC: requires interceptor configuration.
- All options: TLS pinning works at TLS layer (transport-agnostic).

#### Event propagation
- Long-poll (current): 0-500ms latency.
- SSE: native push, sub-100ms typical.
- WebSocket: native push, sub-100ms typical, bidirectional.
- gRPC streaming: binary efficient but heavier tooling.

#### Long-running job status
- HTTP polling: simple, works everywhere.
- SSE / WebSocket: push updates as job progresses.
- gRPC streaming: native.

#### Upload / download
- HTTP multipart / streaming: standard, debuggable.
- gRPC: requires special handling for large blobs.
- WebSocket: works but unusual for files.

#### Migration cost from current
- Legacy `/rpc` wrapper: zero (it exists).
- HTTP command/query API: medium (rewrite handlers + clients but reuse FastAPI infrastructure).
- gRPC: high (full rewrite).

#### Avoidance of `_RemoteModule`
- Any explicit API client (typed methods) eliminates `_RemoteModule`.
- Transport choice doesn't affect this — it's a client-side architecture decision (per §10).

#### Avoidance of direct DB access
- All transport options enforce Communication ⇄ Application Service ⇄ Repository chain.
- Client never reaches Database regardless of transport.

#### Operational simplicity
- HTTP + Bearer + TLS pinning: well-understood by ops.
- gRPC + TLS: requires more knowledge.

### 6.3 Direction recommendation

Per evidence:
- **Best fit**: HTTP API with explicit command/query endpoints + OpenAPI/Pydantic typed schemas for requests/responses, **plus** a separate event stream mechanism (SSE preferred; WebSocket if bidirectional needed).
- **Why**: maximizes preservation of current invariants (auth chain, TLS pinning, idempotency, rate limiting) while:
  - Eliminating `_RemoteModule` (each endpoint = explicit method).
  - Adding typed contracts (OpenAPI schema visible).
  - Adding native event push (SSE replaces long-poll latency).
  - Maintaining packaging simplicity.
  - Preserving FastAPI investment (current uvicorn+FastAPI in `rpc_app.py`).

### 6.4 Direction rejection notes

- **gRPC rejected** for first implementation: Windows desktop packaging complexity + debugging tooling + cert handling concerns outweigh typed-contract benefit. Future revisit is evidence-gated per §28.1.
- **JSON-RPC 2.0 rejected**: solves wire format but not API surface model; doesn't address `_RemoteModule` removal.
- **Pure REST rejected**: forced resource model awkward for command-style operations (e.g., `commit_import`, `run_cycle`); hybrid command/query better fit.
- **Long-poll only rejected**: latency + retention bound problems remain; SSE strictly better for server-to-client push.

---

## 7. Final Transport Decision

### 7.1 Decision (final)

**Communication transport architecture**:
1. **Commands / queries**: HTTP API with explicit command/query endpoints. Each endpoint maps to one Application Service method. Typed Pydantic request/response schemas. OpenAPI documentation generated.
2. **Cross-process events**: HTTP-based **Server-Sent Events (SSE)** stream from server to client. Replaces long-poll `/changes` for new clients.
3. **Long-poll `/changes` retained** as compatibility fallback during migration window.
4. **Legacy `/rpc` retained** as compatibility shim during migration window with **removal gate** (per §24).
5. **Upload / download**: HTTP multipart / streaming endpoints; bytes transported by Communication; staging lifecycle owned by Services UploadStagingService (per Services & Jobs future §17.2).
6. **Long-running jobs**: HTTP submit endpoint returns job_id; HTTP status endpoint polled OR SSE updates pushed; HTTP cancel endpoint.

### 7.2 Reasons

| Reason | Explanation |
|--------|-------------|
| Eliminates `_RemoteModule` | Explicit endpoints + typed client methods replace sys.modules monkey-patch |
| Typed contracts visible | OpenAPI schema documents API; client SDK generation possible; client/server compat verifiable at boot |
| Preserves auth chain | All current auth markers (SRV-TIMING, F-024 ordering, F-039 token min, F-014 cache invalidation, etc.) preserved at HTTP middleware layer |
| Preserves TLS pinning | error.md #34 / C1 + TLS-01 + TLS-02 + SRV-12 + F-002 + F-29 all transport-agnostic + already work over HTTP/HTTPS |
| Preserves idempotency | `X-Idempotency-Key` header + cache (SRV-02 + F-14) preserved at middleware |
| Preserves rate limiting | Per-IP (F-045) + per-token (Batch 05 / Snake.md 3.4+3.8) preserved at middleware |
| Preserves session ownership | SRV-01 import session check preserved at handler level |
| Native server-to-client push (SSE) | Sub-100ms event delivery vs 0-500ms long-poll; reconnect built-in; firewall-friendly |
| Reuses FastAPI investment | Current `rpc_app.py` already FastAPI; route migration is incremental |
| Windows desktop friendly | HTTP/1.1 + JSON works in PyInstaller bundle; no proto compiler |
| Debuggable | curl, browser DevTools, Wireshark, Fiddler all work |
| Compatibility migration path | Legacy `/rpc` + `/changes` retained until removal gate (per §24) |

### 7.3 Risks

| Risk | Mitigation |
|------|------------|
| OpenAPI schema drift | Build-time check: server schema ⇄ client expected schema; CI fails on drift |
| Two transport mechanisms (HTTP + SSE) to maintain | SSE is HTTP-based ⇒ same TLS / auth / cert pinning machinery; minimal duplication |
| SSE single-direction (no client-to-server push) | First-implementation use cases don't need client-push; if needed later, add WebSocket as third option (per §28.2 remaining question) |
| Migration window introduces dual code paths | Removal gate (per §24) + tests verifying parity force timely cutover |
| Client-side API client larger than `_RemoteModule` (explicit methods) | Acceptable trade-off; explicit > magic; can be auto-generated from OpenAPI |
| FastAPI/Pydantic v2 dependency | Already used (Pydantic v2 per Configuration future §4); no new dependency |

### 7.4 Rejected alternatives (recap from §6)

- ❌ **gRPC** — packaging + debugging cost outweighs benefit on Windows desktop LAN (deferred to §28).
- ❌ **JSON-RPC 2.0** — solves wire format but not API model.
- ❌ **Pure REST** — forced resource model awkward for command operations.
- ❌ **Long-poll only** — strictly worse than SSE for server-to-client push.
- ❌ **Keep legacy `/rpc` as target** — process rule §4 explicitly forbids assuming legacy RPC; current `/rpc` is migration-shim only.
- ❌ **`_RemoteModule` as target** — Manifest §6 anti-pattern; sys.modules monkey-patch is migration-only with removal gate.

### 7.5 Acceptance criteria

- [ ] Each Application Service method (per Services & Jobs future §6) maps to one HTTP endpoint.
- [ ] Each endpoint has typed Pydantic request + response schema.
- [ ] OpenAPI documentation generated and accessible (e.g., `/api/v1/openapi.json`).
- [ ] All current auth markers preserved at HTTP middleware level.
- [ ] All current TLS markers preserved.
- [ ] Cross-process events delivered via SSE stream with sub-200ms latency in LAN.
- [ ] Legacy `/rpc` returns same responses for retained operations during migration window.
- [ ] Removal gate test: tests fail when legacy compatibility code is removed (forces explicit decision).
- [ ] Static check: zero `_RemoteModule` instances created in target codebase.

### 7.6 Transition strategy from current (high-level; details in §24)

1. Add new HTTP API endpoints under `/api/v1/...` alongside existing `/rpc`.
2. Add SSE endpoint `/api/v1/events` alongside existing `/changes`.
3. Build typed API client (`services/contracts/api_client.py`) with explicit methods.
4. UI / Application Service callers migrate one use case at a time to new client.
5. After all callers migrated: remove `_RemoteModule`, remove legacy `/rpc` whitelist entries, remove `/changes` (or keep for read-only audit if useful).
6. Removal gate enforced.

---

## 8. API Contract Architecture

### 8.1 Endpoint grouping around Application Services

Per Services & Jobs future §6, Application Services are: CaseApplicationService, CaseQueryService, ImportApplicationService, NotificationCycleService, MaintenanceService, ExportApplicationService, plus DeadLetterService + FileService + UploadStagingService internals.

API endpoints group by Application Service:

| API Group | Application Service | URL prefix |
|-----------|---------------------|------------|
| Cases (commands) | CaseApplicationService | `/api/v1/cases/` |
| Case queries | CaseQueryService | `/api/v1/cases/` (GET) |
| Import | ImportApplicationService | `/api/v1/import/` |
| Export submission / result download | ExportApplicationService | `/api/v1/export/` |
| Notification cycle | NotificationCycleService | `/api/v1/cycle/` |
| Jobs | SchedulerPort + WorkerPool | `/api/v1/jobs/` |
| Dead-letter (admin/diagnostics) | DeadLetterService | `/api/v1/dead-letter/` |
| Auth / pairing | Communication-internal + Configuration | `/api/v1/auth/` |
| Upload / case-file download | Communication transport + UploadStagingService + FileService boundary | `/api/v1/files/` |
| Health / diagnostics | Communication + Logging | `/health`, `/api/v1/diagnostics/` |
| Settings (read-only / limited) | (deferred — Configuration owns; Communication does not expose settings mutations from clients in first impl) | `/api/v1/settings/` (read-only if exposed) |
| Events stream (SSE) | Eventing primitive transport | `/api/v1/events` |

### 8.2 Command / query separation

- **Commands** (mutations): `POST` requests with typed input DTO; return typed result DTO; idempotency key supported.
- **Queries** (reads): `GET` requests with query parameters or compact body; return typed result DTO; cacheable headers possible.
- **Long-running commands**: `POST` returns `{job_id, status}` immediately; client polls `GET /jobs/{job_id}` OR subscribes to job events via SSE.

### 8.3 Typed request / response schemas

- Pydantic v2 models for ALL request bodies and response bodies.
- Schemas live alongside endpoint definitions but mirror Application Service input/output DTOs (which are frozen dataclasses per Services & Jobs future §26.12).
- Conversion: HTTP request body → Pydantic validation → DTO → Application Service input DTO → ... → Application Service result DTO → response Pydantic model → JSON.

**Why two layers (Pydantic at HTTP edge + frozen dataclass internally)**:
- Pydantic at the HTTP edge handles wire-validation, JSON deserialization, OpenAPI schema generation.
- Frozen dataclasses internally preserve immutability across thread boundaries (per Services & Jobs future §26.12 + BL future §4).
- Conversion is one line: `service_input = ServiceInputDTO(**pydantic_request.model_dump())`.

### 8.4 Error response schema

Single shape:
```
{
  "error": {
    "code": "string (machine-readable, e.g., 'CASE_NOT_FOUND', 'VERSION_CONFLICT', 'AUTH_INVALID')",
    "message": "string (user-facing, may be Arabic via UI translation)",
    "correlation_id": "uuid",
    "details": { ... optional structured data ... }
  }
}
```

- HTTP status codes: per §20 mapping table.
- Server traceback NEVER leaked (preserved Batch 05 / Snake.md 3.5).
- Generic 401 (preserved SRV-11) + correlation_id for auditability.

### 8.5 Versioning strategy

Per §12:
- URL prefix `/api/v1/...` for current major version.
- Major version bump for breaking changes.
- Within version: additive changes only (new optional fields, new endpoints).
- Removed fields: deprecation period documented in OpenAPI `description` + tested with old client compat.

### 8.6 Idempotency key support

- `X-Idempotency-Key` header on POST requests (preserved current behavior).
- Server caches `(token_id, idempotency_key) → response` for 1h TTL (preserved SRV-02 + F-14).
- Cache cleared on token rotation (preserved F-14).
- Deterministic key derivation by client (preserved CLI-06).

### 8.7 Pagination / filtering

- Query endpoints accept `limit`, `offset` (or `cursor` for stable pagination).
- Filter parameters as query string for simple filters; POST body for complex query trees.
- Response includes `total_count` + `has_more` flags.
- Default limit: 100; max: 1000 (configurable via Configuration).

### 8.8 File upload / download API style

Per §17:
- **Upload (small)**: multipart/form-data with file + metadata fields.
- **Upload (large)**: streaming chunked upload (HTTP/1.1 chunked transfer) — preserves current 64 MB body cap with explicit streaming endpoint to bypass cap.
- **Upload (file already on shared SMB)**: special endpoint accepting reference path (current upload_staging Strategy A pattern); server validates path under staging root via File Safety.
- **Download**: simple GET endpoint returns file stream with appropriate `Content-Type` + `Content-Disposition`.

### 8.9 Job submit / status / cancel API style

Per §16:
- `POST /api/v1/jobs/{job_type}` → submits job, returns `{job_id, status: 'pending'}`.
- `GET /api/v1/jobs/{job_id}` → returns current status + progress + result (if completed).
- `POST /api/v1/jobs/{job_id}/cancel` → signals cancellation (cooperative; bounded effect).
- SSE stream `/api/v1/events` includes `job.*` events for live updates.

### 8.10 Event subscription API style

Per §14:
- `GET /api/v1/events` opens SSE stream.
- Optional `since=event_id` query for replay from cursor.
- Optional `descriptors=cases.added,import.completed` query for subscription filter.
- Per-event-id ordering preserved within stream.

### 8.11 Backward compatibility strategy

Per §12 + §24:
- During migration: new endpoints under `/api/v1/...` + legacy `/rpc` retained.
- Both server-side; client opts in to new client OR uses legacy `_RemoteModule` (only during transition).
- If a historical export-download call used a nullable / sentinel `case_id`, that form is normalized INSIDE the legacy `/rpc` compatibility shim to the explicit export-download path and is removal-gated. The typed ApiClient + `/api/v1/...` surface expose NO nullable `case_id` download contract.
- Removal gate enforces cutover.

### 8.12 OpenAPI schema generation

Per §25:
- FastAPI auto-generates OpenAPI from Pydantic models + endpoint signatures.
- `/api/v1/openapi.json` exposes machine-readable schema.
- `/api/v1/docs` exposes Swagger UI.
- `/api/v1/redoc` exposes ReDoc UI.
- Build-time check: server schema ⇄ documented expected schema ⇒ CI fails on drift.

### 8.13 Conceptual API groups (full list)

| Group | Endpoints (conceptual) | Application Service mapped |
|-------|-----------------------|----------------------------|
| **Cases** | `POST /cases`, `PATCH /cases/{id}`, `POST /cases/{id}/restore`, `DELETE /cases/{id}` (soft delete), `GET /cases/{id}` | CaseApplicationService + CaseQueryService |
| **Case search / list** | `GET /cases?...`, `POST /cases/search` (complex queries) | CaseQueryService |
| **Import** | `POST /import/analyze`, `POST /import/commit`, `POST /import/cancel/{job_id}`, `GET /import/jobs/{job_id}` | ImportApplicationService |
| **Export** | `POST /export/excel`, `POST /export/ical`, `GET /export/{export_id}/download` | ExportApplicationService |
| **Notification cycle** | `POST /cycle/run`, `POST /cycle/reset-daily` (admin-only) | NotificationCycleService |
| **Jobs** | `GET /jobs/{job_id}`, `POST /jobs/{job_id}/cancel`, `GET /jobs?status=running` | SchedulerPort + WorkerPool |
| **Dead-letter (admin/diagnostics)** | `GET /dead-letter` (inspect), `POST /dead-letter/{case_id}/retry` (manual retry) | DeadLetterService |
| **Settings** | `GET /settings` (read), `PATCH /settings` (admin-only, restricted) | Configuration ConfigStore (via Application Service if defined) |
| **Auth / pairing** | `POST /auth/pair` (invite verification), `POST /auth/rotate-token` (admin-only) | Communication + Configuration / SecretProvider |
| **Upload / case-file download** | `POST /files/upload`, `GET /files/{case_id}/{filename}`, `POST /files/upload/staged` (path reference) | Communication transport + UploadStagingService + FileService boundary |
| **Health / diagnostics** | `GET /health` (liveness + readiness), `GET /api/v1/diagnostics` (auth-gated, redacted) | Communication + Logging |
| **Events** | `GET /api/v1/events` (SSE) | Eventing primitive transport (Communication owns transport) |
| **Legacy compat (transition only)** | `POST /rpc`, `GET /changes`, `POST /presence/edit`, etc. | Compatibility shim — removal gate per §24 |

### 8.14 Acceptance for API contract architecture

- [ ] Every public endpoint has typed Pydantic request + response schema.
- [ ] Every public endpoint maps to ONE Application Service method (no catch-all `/rpc`-style dispatch).
- [ ] OpenAPI schema generated; `/api/v1/openapi.json` returns valid OpenAPI 3.x.
- [ ] CI build-time check: server schema matches documented client expectations.
- [ ] Pydantic + frozen dataclass conversion verified per endpoint.

---

## 9. Server Communication Architecture

### 9.1 Request entry point

FastAPI app (or equivalent ASGI framework — see §25) hosting endpoints under `/api/v1/...`.

Each endpoint is a thin async function that:
1. Accepts Pydantic request model (auto-validation by framework).
2. Runs through middleware chain (auth, rate-limit, idempotency).
3. Builds IdentityContext.
4. Calls Application Service method.
5. Returns Pydantic response model (auto-serialization).

### 9.2 Middleware chain (preserves F-024 ordering)

Order is **strict** — preserves current `rpc_app.py` F-024 invariant ordering:

1. **Per-IP rate limit** (F-045 preserved) — pre-auth, 30 RPS token bucket, 429 response.
2. **Body size cap** (Batch 05 / Snake.md 3.2 preserved) — 64 MB default; streaming endpoints override.
3. **JSON pathology scan** (Issue 013 preserved) — nested containers / large arrays before materialization.
4. **Bearer token check** (`_check_auth` SRV-TIMING preserved) — full registry constant-time compare.
5. **Per-token rate limit** (Batch 05 / Snake.md 3.4+3.8 preserved) — post-auth, HMAC-prefixed key.
6. **Init-error short-circuit** (R6-13 preserved) — 503 if DB init failed.
7. **Payload shape validation** — Pydantic schema validation (replaces F-035 ad-hoc shape check).
8. **X-Caller-User extraction** (R5-1 + F-040 preserved) — URL-decode, sanitize, 256-byte cap.
9. **Caller allowlist** (error.md #25 preserved) — optional.
10. **Idempotency cache lookup** (SRV-02 preserved) — namespace by `(token_id, idempotency_key)`.
11. **X-Caller-Scope validation** (F-003 / R7-1 preserved) — mandatory header, fail-closed on absent.
12. **Authorization handoff to Application Service** — Communication enforces auth presence; Service decides business permission.

### 9.3 Auth middleware

- Verifies bearer token via SecretProvider (Configuration future §6) or local registry.
- Constant-time compare (SRV-TIMING preserved).
- Generic 401 on failure (SRV-11 preserved).
- Logs failure with `correlation_id` (NOT raw token).

### 9.4 Request validation

- Pydantic v2 schemas validate body shape, types, required fields.
- Validation failure ⇒ 400 with structured error body listing field paths and reasons.
- Communication does NOT validate domain rules (BL owns).

### 9.5 IdentityContext creation

Per Configuration future §6.4.1 (canonical Batch 7) + Services & Jobs future §6.2 + §7.5:

```
context = IdentityContext(
    actor=request.headers['X-Caller-User'],         # canonical field per Configuration §6.4.1 (NOT `user`)
    actor_kind=ActorKind.USER,                       # USER for human-driven RPC; RPC_CALLER / API_TOKEN per auth path
    ip=request.client.host,
    scope=request.headers['X-Caller-Scope'],
    source=IdentitySource.rpc,                       # canonical IdentitySource enum (NOT `ContextSource.RPC`)
    request_id=request.headers.get('X-Request-Id') or uuid4().hex,
    correlation_id=request.headers.get('X-Correlation-Id') or request.headers.get('X-Request-Id') or uuid4().hex,  # required per Configuration §6.4.1
)
```

The earlier draft form `IdentityContext(user=..., source=ContextSource.RPC, ...)` (legacy field naming + non-canonical source enum + missing `actor_kind` + missing `correlation_id`) is REMOVED (Batch 10 / NEW-001-discovery-2 reconciliation).

**Future-approved direction** (non-negotiable): the constructed `IdentityContext` is passed as an **explicit method parameter** to the Application Service. This is the ONLY authoritative mechanism for identity / scope / authorization / audit-ownership decisions in deeper layers (per Services & Jobs future §16 + Configuration future §11 + BL future §3 + Manifest §4.12 split).

**Optional ContextVar setting at the boundary (migration-only)**:

Communication **MAY** set ContextVars at the boundary EXCLUSIVELY for the following narrow uses:
- **Legacy compatibility**: code paths still using `_RemoteModule` / legacy `/rpc` / current `change_listener` — until they migrate to the typed ApiClient and explicit IdentityContext (per §24).
- **Transitional adapters**: shim code that bridges current callers to new contracts during migration.
- **Logging correlation**: surfacing user / ip / scope on log lines without forcing every internal call signature to change in lock-step (Logging primitive owns).

```
# Migration-only — must have removal gate per §24
# Canonical field is context.actor per Configuration §6.4.1 / Batch 7.
# Legacy ContextVar names (current_user_var) retained intentionally for migration shim;
# the field access uses canonical context.actor (NOT legacy context.user).
current_user_var.set(context.actor)
current_ip_var.set(context.ip)
scope_var.set(context.scope)
```

**Future Application Services, Business Logic, Database, and UI MUST NOT rely on these ContextVars** for business / authorization / scope / audit-ownership decisions. They consume the explicit `IdentityContext` parameter passed by the Application Service caller.

Any deeper-layer ContextVar read in the future is **migration-only** with a documented removal gate (per §24). Static checks enforce.

### 9.6 Application Service dispatch

```
result_dto = case_application_service.create_case(
    input=service_input_dto,
    context=identity_context,
)
```

NO orchestration in handler. NO multi-step workflow. NO conditional branching beyond input adaptation.

### 9.7 Response serialization

```
return CreateCaseResponse(
    case_id=result_dto.case_id,
    version=result_dto.version,
    file_warnings=result_dto.file_warnings,
)
```

Pydantic auto-serializes to JSON.

### 9.8 Error mapping

Per §20:
- Service raises typed `ServiceError` subclass.
- Middleware catches at outer layer.
- Maps to HTTP status + structured error response.
- Logs with `correlation_id`.

### 9.9 Event publication / transport hook

Application Service publishes events via injected EventPublisher (per Services & Jobs future §20). Server-side Eventing primitive sees events flagged `cross_process=True` and queues for SSE stream (per §14).

Communication does NOT directly publish events — Application Service does.

### 9.10 Upload / download handling

Per §17:
- Upload endpoint accepts multipart OR streaming body.
- Communication writes to staging via UploadStagingService (Services-owned).
- Returns staged path reference to caller.
- Application Service then operates on staged path.

### 9.11 Long-running job submission

Per §16:
- Endpoint submits job via Application Service.
- Application Service uses WorkerPool (Services-owned).
- Returns `{job_id, status: 'pending'}`.
- Client polls or subscribes via SSE.

### 9.12 Health endpoints

Per §23:
- `GET /health` — liveness (process alive) + readiness (DB connected, scheduler running, etc.).
- 200 OK if ready; 503 + structured error if init failed (R6-13 preserved).

### 9.13 No direct DB access from handlers

Per process rule §10:
- Handlers do NOT call `database.get_connection()`.
- Handlers do NOT call repositories directly.
- All data access through Application Service.

### 9.14 No direct BL calls from handlers

Per process rule §12:
- Handlers do NOT import BL modules.
- Handlers do NOT call BL functions.
- All BL invocation is Application Service's job.

### 9.15 No business orchestration in handlers

Handlers are thin adapters. Anything more complex than auth → validate → context → call → respond is wrong.

### 9.16 Forbidden in server handlers

- ❌ `from modules import cases_db / history_db / column_meta_db / ...` (12 module direct imports — current `rpc_app.py` weakness).
- ❌ `conn = database.get_connection(); conn.execute("INSERT INTO change_log ...")` (current `rpc_app.py:~2479` SQL — moved to Database contract per §15).
- ❌ `from utils import app_config / settings_db / setting_keys / local_settings / secret_store` (Configuration future §6).
- ❌ Calling BL functions directly.
- ❌ Multi-step orchestration (call Application Service instead).
- ❌ PyQt6 imports (server is headless).
- ❌ `from utils import event_bus; event_bus.publish(...)` direct (Application Service publishes via injected EventPublisher per Services & Jobs future §20).

### 9.17 Acceptance for server architecture

- [ ] **Static check**: zero `from modules.cases_db` (etc.) imports in server handler modules.
- [ ] **Static check**: zero `database.get_connection()` calls in server handlers.
- [ ] **Static check**: zero raw SQL strings in server handlers.
- [ ] **Static check**: zero PyQt6 imports in server handlers.
- [ ] **Static check**: zero `from utils import app_config / settings_db / ...` in server handlers.
- [ ] **Test**: each handler delegates to ONE Application Service method (mock Service, verify single call).
- [ ] **Test**: middleware chain ordering matches F-024 invariant.
- [ ] **Test**: auth failure returns generic 401 + correlation_id (SRV-11 preserved).
- [ ] **Test**: TLS fingerprint mismatch fails connection BEFORE body sent (preserved error.md #34).

---

## 10. Client Communication Architecture

### 10.1 Typed API client

**Location**: `services/contracts/api_client.py` (Protocol definition) + `communication/client/api_client_http.py` (concrete HTTP implementation).

**Conceptual surface**:
```
class ApiClient(Protocol):
    def create_case(self, input: CreateCaseInput, context: IdentityContext) → CreateCaseResult: ...
    def update_case(self, input: UpdateCaseInput, context: IdentityContext) → UpdateCaseResult: ...
    def list_cases(self, filter: CaseFilter, context: IdentityContext) → CaseListResult: ...
    def analyze_import(self, input: ImportAnalyzeInput, context: IdentityContext) → ImportReport: ...
    def commit_import(self, report: ImportReport, options: ImportOptions, context: IdentityContext, cancel: CancelToken | None, progress: ProgressCallback | None) → ImportResult: ...
    def export_excel(self, input: ExportExcelInput, context: IdentityContext) → ExportResult: ...
    def run_manual_cycle(self, context: IdentityContext) → CycleResult: ...
    def submit_job(self, job_type, input, context) → JobSubmitResult: ...
    def get_job_status(self, job_id, context) → JobStatus: ...
    def cancel_job(self, job_id, context) → None: ...
    def upload_file(self, local_path: str, context: IdentityContext) → StagedPath: ...
    def download_file(self, case_id: int, filename: str, context: IdentityContext) → bytes: ...
    def download_export(self, export_id: str, context: IdentityContext) → bytes: ...
    def subscribe_events(self, descriptors: tuple[str, ...] | None, since: str | None) → EventStream: ...
```

Each method is **explicit** — no magic dispatch, no module proxy, no `__getattr__`.

### 10.2 No `_RemoteModule`

**Forbidden** (per Manifest §6 + Architecture Rules §3 + this §5.5):
- ❌ `class _RemoteModule:` definition (allowed only in migration shim with removal gate per §24).
- ❌ `sys.modules['modules.cases_db'] = _RemoteModule(...)` mutation.
- ❌ `setattr(_modules_pkg, 'cases_db', proxy)` mutation.
- ❌ Synthesized callables that imitate `cases_db.get_filtered({})`.

### 10.3 No sys.modules mutation

Static check: zero `sys.modules[` assignments in production code paths.

### 10.4 No repository-like remote proxy hiding network calls

UI / Application Service callers see explicit `api_client.create_case(input, context)` calls, NOT hidden RPC dispatch.

### 10.5 Explicit methods matching Application Service API

Per §10.1 — each Application Service method has a corresponding ApiClient method. Client SDK can be auto-generated from OpenAPI schema (per §25).

### 10.6 Auth token injection

ApiClient maintains:
- `_session` (HTTP session with persistent connection pool).
- `_session.headers`:
  - `Authorization: Bearer <token>` (preserved current).
  - `Content-Type: application/json`.
  - `X-Caller-User: <urlencoded user>` (preserved R5-1).

Per request:
- `X-Caller-Scope: <scope>` from IdentityContext (preserved R7-1).
- `X-Idempotency-Key: <key>` for non-idempotent commands (preserved CLI-06).
- `X-Request-Id: <uuid>` for traceability.

### 10.7 Certificate pinning

Per Cross-Cutting Primitives §11 + current error.md #34 / C1:
- Custom HTTPS adapter with `assert_fingerprint`.
- Validates SHA-256 DER hash AT CONNECT TIME.
- Body NEVER sent on pin mismatch (preserved).
- `SSLError` raised on mismatch.
- Self-signed-friendly preserved.
- Transport floor: HTTPS-non-loopback once configured ⇒ refuses HTTP downgrade (preserved).

### 10.8 Retry / timeout through Reliability primitive

Per Cross-Cutting §12.1:
- `COMMUNICATION_REQUEST_RETRY` policy (3 attempts × EXPONENTIAL_JITTER, retryable: TRANSIENT_IO + TIMEOUT + NETWORK_UNAVAILABLE, non-retryable: AUTHENTICATION_FAILED + AUTHORIZATION_FAILED + VALIDATION_ERROR).
- `RPC_DEFAULT_TIMEOUT` (30s) per request; `LONG_TIMEOUTS` for specific endpoints (preserved current behavior — e.g., import_writer.commit 300s, excel_importer.read_file 600s).
- Auth bypass breaker (preserved Batch 10).
- Retry-After honored upward (preserved Batch 06 / Snake.md 3.12).

### 10.9 Connection status

ApiClient publishes connection status events:
- `RPC_DISABLED` / `RPC_ENABLED` (preserved current names) — used by change_listener / event subscription for pause/resume coordination.
- Publish via injected EventPublisher (no direct event_bus calls).

### 10.10 Offline / error behavior

Per §21:
- Server unreachable ⇒ `CommunicationUnavailableError` typed.
- Token expired ⇒ `AuthenticationError` (no retry, stops event stream — preserved Batch 06 / Snake.md 3.13).
- Cert mismatch ⇒ `CertificateMismatchError` (fail-closed; no insecure fallback).
- LAN discovery failure ⇒ caller decides retry / manual URL entry.

### 10.11 Event subscription client

Per §14:
- `subscribe_events(...)` opens SSE stream.
- Returns `EventStream` object with `__iter__` or async iterator.
- Each event is typed `EventInstance` (per Cross-Cutting §5.1).
- Reconnect built-in (SSE handles via `Last-Event-Id` header).
- Resync via `since=event_id` query parameter.

### 10.12 Upload / case-file download / export-download client

Per §17:
- `upload_file(local_path, context) → StagedPath`:
  - Reads local file (chunked if needed).
  - Sends to `POST /api/v1/files/upload` (multipart) OR `POST /api/v1/files/upload/staged` (reference if local_path is on shared SMB).
  - Server stages via UploadStagingService.
  - Returns staged path reference.
- `download_file(case_id, filename, context) → bytes`:
  - Case-attachment-only client method.
  - GET `/api/v1/files/{case_id}/{filename}`.
  - `case_id` is REQUIRED; `case_id=None` is invalid.
  - UI `UiServiceGateway.download_file(...)` maps here; UI does NOT build raw URLs.
  - Returns body bytes (streamed for large files) after FileService-owned authorization / resolution.
- `download_export(export_id, context) → bytes`:
  - Export-result-only client method.
  - GET `/api/v1/export/{export_id}/download`.
  - Uses opaque `export_id`; does NOT reuse `download_file`, filename sentinels, or `case_id=None`.
  - UI `UiServiceGateway.download_export(...)` maps here; UI does NOT build raw URLs.
  - Returns body bytes (streamed for large files) after ExportApplicationService-owned authorization / artifact delivery.

### 10.13 Job status polling / streaming client

Per §16:
- `submit_job(job_type, input, context) → JobSubmitResult` returns `{job_id, status: 'pending'}`.
- `get_job_status(job_id, context) → JobStatus` polls.
- OR subscribe to `job.*` events via `subscribe_events(descriptors=['job.completed', 'job.failed', 'job.cancelled'])`.

### 10.14 Decisions (final)

- ✅ Client code calls **ApiClient methods directly**, NOT fake `cases_db`.
- ✅ UI calls **Application Service client facade** OR **ApiClient methods**, NOT repositories.
- ✅ **Legacy `_RemoteModule` is migration-only** if temporarily retained, with removal target.
- ✅ **No sys.modules mutation** in target code.
- ✅ **Typed methods** match Application Service API surface.

### 10.15 Forbidden in client

- ❌ `_RemoteModule` class definition (except migration shim).
- ❌ `sys.modules[...] = ...` mutation.
- ❌ `from modules import cases_db / history_db / ...` returning proxy.
- ❌ Direct PostgreSQL connection.
- ❌ DB credential storage on client side.
- ❌ `from utils import event_bus; event_bus.publish(...)` direct (use injected EventPublisher).
- ❌ Ad-hoc retry loops (use Reliability primitive).
- ❌ Module-level circuit breaker globals.
- ❌ Hardcoded server URL (Configuration provides).

### 10.16 Acceptance for client architecture

- [ ] **Static check**: zero `class _RemoteModule` definitions in target codebase.
- [ ] **Static check**: zero `sys.modules[` assignments in target codebase.
- [ ] **Static check**: zero `from modules.cases_db` (etc.) imports in client modules (UI calls ApiClient).
- [ ] **Static check**: zero PostgreSQL driver imports on client side.
- [ ] **Static check**: zero hardcoded server URLs (Configuration provides).
- [ ] **Test**: ApiClient.create_case sends correct HTTP request with auth headers + IdentityContext data.
- [ ] **Test**: cert mismatch fails connection BEFORE body sent.
- [ ] **Test**: token expired raises AuthenticationError; no retry.
- [ ] **Test**: SSE event stream reconnects on transient failure with `Last-Event-Id`.

---

## 11. Identity / Auth / Authorization Boundary

### 11.1 Bearer token strategy

- Bearer token over HTTPS (preserved current).
- Token issued during pairing (per §22).
- Per-client token registry on server (preserved error.md #33 — multi-token support for revocation).
- Token min length 32 (preserved F-039).
- Token NEVER in URL (per §19); only in `Authorization: Bearer ...` header.

### 11.2 Token verification

- Constant-time compare via `hmac.compare_digest` (preserved SRV-TIMING).
- Full registry iteration (no early-break).
- `(token_id, token_value)` tuples; revoked entry removed from registry.
- Generic 401 on mismatch (preserved SRV-11).

### 11.3 Token rotation

- Server admin rotates token via `POST /api/v1/auth/rotate-token` (admin-only).
- New token added to registry; old token marked deprecated with grace window.
- Eventually old token removed from registry (revocation).
- `TOKEN_ROTATED` event published (per Cross-Cutting §6.1) — `cross_process=True` so all clients receive notification.
- Client refreshes token via SecretProvider (Configuration future §11) — secret_store re-encrypts new token.
- F-14 cache invalidation: server clears idempotency cache on registry change (preserved).

### 11.4 Pairing / invite relationship

Per §22:
- Pairing produces token + cert fingerprint + URL.
- Token stored in client's secret_store (3-tier: DPAPI / Fernet / plaintext+WARN per current).
- Client uses token + fingerprint for all subsequent requests.

### 11.5 TLS / cert fingerprint

Per §19:
- Client pins server's cert fingerprint at connect time (`assert_fingerprint`).
- Self-signed-friendly trust model.
- Body NEVER sent on mismatch.
- F-002 3-step validation (file + parse + match).
- F-29 atomic config write.

### 11.6 Server identity

- Server presents TLS cert with appropriate SAN (DNS or IP per SRV-12 + TLS-02 lowercase).
- Cert fingerprint exchanged during pairing.
- Future cert rotation via re-pairing flow.

### 11.7 Client identity

- Client presents bearer token in `Authorization` header.
- `X-Caller-User` identifies the user account on client PC (URL-encoded, sanitized, 256-byte cap per R5-1 + F-040).
- Client IP captured from transport layer.

### 11.8 current_user / current_ip extraction

Per §9.5:
- `X-Caller-User` URL-decoded + sanitized.
- IP from `request.client.host`.
- Composed into the explicit `IdentityContext` passed as method parameter to the Application Service.
- Communication **MAY** also set ContextVars at the boundary, but ONLY for legacy compatibility / transitional adapters / Logging correlation per §9.5 — NEVER as the authoritative source for deeper-layer decisions.

### 11.9 IdentityContext construction

Per §9.5 (canonical per Configuration §6.4.1 / Batch 7):
```
context = IdentityContext(
    actor=decoded_user,                              # canonical field (NOT `user`)
    actor_kind=ActorKind.USER,                       # classifies actor kind per Configuration §6.4.1
    ip=client_ip,
    scope=request.headers['X-Caller-Scope'],         # mandatory; 400 on absent (F-003 preserved)
    source=IdentitySource.rpc,                       # canonical IdentitySource enum
    request_id=request.headers.get('X-Request-Id') or uuid4().hex,
    correlation_id=request.headers.get('X-Correlation-Id') or request.headers.get('X-Request-Id') or uuid4().hex,
)
```

Passed as method parameter to Application Service. Application Service NEVER stores or re-reads ContextVars for identity — it consumes the explicit `IdentityContext` parameter.

### 11.10 Explicit IdentityContext is the future direction (ContextVars are migration-only)

Per Manifest §4.12 split + Configuration future §11 + Services & Jobs future §16 + BL future §3:

**Future-approved direction (non-negotiable)**:
- ✅ Application Services receive **explicit `IdentityContext` parameter** on every method.
- ✅ BL functions are pure — they never see ContextVars and never see IdentityContext directly (Application Service composes BL inputs from IdentityContext as needed).
- ✅ Database (Repository contracts) accept identity-related parameters EXPLICITLY (e.g., `txn.write_audit(actor=context.actor, scope=context.scope, ...)` — canonical field is `context.actor` per Configuration §6.4.1 / Batch 7; legacy `context.user` REMOVED). Repository implementations may internally read ContextVars during the transition, but this is **migration-only** (per §24).
- ✅ UI receives typed result DTOs and passes IdentityContext through Application Service call boundaries. UI does NOT consume ContextVars.

**Communication ContextVar boundary (migration-only)**:
- Communication MAY set `current_user_var`, `current_ip_var`, `scope_var` at the boundary EXCLUSIVELY for:
  - Legacy compatibility (`_RemoteModule` / `/rpc` callers still in transition).
  - Transitional adapters during incremental migration.
  - Logging correlation (Logging primitive surfaces user/ip/scope on log lines without changing every call signature).
- These ContextVars are **NOT** the authoritative source for any future business / authorization / scope / audit-ownership decision.
- Any deeper-layer read of these ContextVars is **migration-only** with a documented removal gate (per §24).

**Acceptance criteria for this rule**:
- Static check counts deeper-layer ContextVar reads ⇒ count must trend to zero before each migration milestone.
- Removal gate test: when last legacy caller migrates, the deeper-layer ContextVar reads can be deleted; gate test fails if they reappear.
- New code MUST consume explicit IdentityContext parameter ⇒ static check forbids `current_user_var.get()` (etc.) outside Communication boundary middleware + the documented Logging-correlation adapter.

### 11.11 Role / permission handoff to Services

- Communication enforces auth presence (token valid, cert valid).
- Communication does NOT decide business permissions (e.g., "can this user delete this case?").
- Application Service / BL decides authorization based on IdentityContext.user + scope + business rules.
- Service raises typed `AuthorizationDeniedError` if user lacks permission.
- Communication maps to HTTP 403 (per §20).

### 11.12 Auth error behavior

- Token absent / invalid ⇒ 401 generic (SRV-11 preserved).
- Token expired ⇒ 401 with `code: 'TOKEN_EXPIRED'`.
- Token rotated (cache hit on old token) ⇒ 401 forces client refresh.
- AuthenticationError on client ⇒ stops event stream loop (preserved Batch 06 / Snake.md 3.13) ⇒ UI prompts re-auth.
- Bypass breaker (preserved Batch 10) ⇒ AuthenticationError NOT counted as breaker failure.

### 11.13 Authorization failure behavior

- Service raises `AuthorizationDeniedError`.
- Communication maps to HTTP 403.
- Audit row written via Database AuditWriter (Manifest §4.1).
- `audit_log.failure` event (canonical lowercase per Cross-Cutting §6.1; legacy macro `AUDIT_LOG_FAILURE` is current-code wording only) — **Semantic A only** per Batch 19F split: published by **Database** (NOT Communication) via BUG-06 atomic latch when the audit-row WRITE itself fails persistently (`_FAILURE_ALERT_THRESHOLD = 3` consecutive failures). Communication does NOT publish this event; Communication's role is to write the audit row via Database's AuditWriter (Manifest §4.1). For orphan-reconciliation contexts use `maintenance.orphan_reconciliation_failed` (separate event per Cross-Cutting §6.1 Batch 19F split).

### 11.14 Token expiration / revocation

- Token has no inherent expiration in current design (revoked by removal from registry).
- Future enhancement: token expiry timestamp stored in registry; check at auth.
- Revocation: admin removes token from registry + `configure()` invalidates idempotency cache (F-14 preserved).
- TOKEN_ROTATED event published.

### 11.15 Replay / idempotency considerations

- `X-Idempotency-Key` header per request (preserved CLI-06).
- Server caches `(token_id, idempotency_key) → response` for 1h TTL (preserved SRV-02).
- Cache cleared on token rotation (preserved F-14).
- Client derives key deterministically from payload hash (preserved); explicit override via parameter.

### 11.16 What Communication does NOT own

- ❌ Secret storage (SecretProvider / secret_store — Configuration future §6).
- ❌ Settings meaning.
- ❌ Business permissions beyond boundary enforcement / handoff.
- ❌ User account management.
- ❌ Password / credential storage.

### 11.17 Acceptance for identity boundary

- [ ] **Test**: bearer token absent → 401 generic.
- [ ] **Test**: bearer token invalid → 401 generic + correlation_id.
- [ ] **Test**: AuthenticationError → does NOT increment breaker (Batch 10 preserved).
- [ ] **Test**: X-Caller-Scope absent → 400 fail-closed (F-003 preserved).
- [ ] **Test**: X-Caller-User > 256 bytes → 400 (F-040 preserved).
- [ ] **Test**: token rotation → idempotency cache cleared (F-14 preserved).
- [ ] **Test**: TOKEN_ROTATED event published cross-process.
- [ ] **Test**: IdentityContext passed to Application Service has correct user/ip/scope.
- [ ] **Static check**: zero `from utils import secret_store` in Communication.
- [ ] **Static check**: ContextVar **writes** (`*_var.set(...)`) restricted to Communication boundary middleware + documented Logging-correlation adapter.
- [ ] **Static check**: ContextVar **reads** (`*_var.get()`) outside Communication boundary middleware + Logging-correlation adapter ⇒ flagged as migration-only with required removal-gate annotation; CI fails on un-annotated occurrences in new code.
- [ ] **Test**: every Application Service method signature accepts explicit `IdentityContext` parameter (no implicit ContextVar fallback inside Application Service body).
- [ ] **Test**: BL functions never receive nor read ContextVars (BL purity preserved per BL future §3).
- [ ] **Test**: Repository / Database audit calls receive identity fields EXPLICITLY from Application Service (no implicit ContextVar fallback in future code paths).

---

## 12. API Versioning / Compatibility / Migration

### 12.1 API version prefix strategy

- All new endpoints under `/api/v1/...`.
- Future major version: `/api/v2/...` introduced when breaking changes accumulate.
- Minor changes (additive only) within same version.
- Removed fields: deprecated → grace period → removed in next major version.

### 12.2 Compatibility with current `/rpc`

Per §24:
- `/rpc` retained as compatibility shim during migration window.
- Same endpoint signature (`{module, function, args, kwargs}`).
- Same auth chain (preserved at middleware level — same code path).
- Same idempotency semantics.
- Internally: dispatches to same Application Service methods that new endpoints use.
- **Removal gate**: tests fail when legacy `/rpc` is removed; forces explicit decision.

### 12.3 Deprecation path

- New API endpoint added under `/api/v1/...`.
- Legacy `/rpc` continues to work.
- Documentation marks legacy path as DEPRECATED with target removal version.
- Telemetry counts legacy usage.
- After all callers migrated (verified via telemetry + tests): remove legacy path.

### 12.4 Old client / new server interaction

- Old client uses `_RemoteModule` + `/rpc` + `/changes` endpoints.
- New server keeps `/rpc` + `/changes` working during migration.
- New API endpoints serve new clients.
- Both can coexist.

### 12.5 New client / old server interaction

- Out of scope: new clients require new servers (no backward downgrade promised).
- Documented in deployment notes.

### 12.6 Feature negotiation

Optional `GET /api/v1/capabilities` returns server capability flags:
```
{
  "version": "1.0.0",
  "features": {
    "sse_events": true,
    "openapi": true,
    "long_running_jobs": true,
    "upload_chunked": true,
    "legacy_rpc": true  // during migration
  }
}
```

Client adapts behavior based on capabilities.

### 12.7 Schema version mismatch behavior

- Pydantic validates request schemas at server.
- Schema mismatch ⇒ 400 with structured error listing field paths.
- Server responds with current schema version in response headers.
- Client compares; if major mismatch ⇒ refuses operation, surfaces "version mismatch — update client".

### 12.8 Graceful refusal behavior

- Unknown endpoint ⇒ 404.
- Unsupported HTTP method ⇒ 405.
- Body too large ⇒ 413 (preserved 64 MB cap).
- Unsupported content type ⇒ 415.

### 12.9 Migration away from `_RemoteModule`

Per §24 — multi-step:
1. Build typed ApiClient (per §10).
2. UI / Application Service callers migrate one use case at a time.
3. Static check progressively forbids new `_RemoteModule` references.
4. Removal gate: when last reference removed, `_RemoteModule` definition deleted.

### 12.10 Cutover testing

- Per-endpoint parity test: legacy `/rpc` call ⇄ new endpoint call ⇒ same response.
- Per-event-stream parity test: long-poll `/changes` ⇄ SSE stream ⇒ same events delivered (with idempotency_key dedup).
- Removal gate test: tests fail if legacy code reintroduced after removal.

### 12.11 Decisions

- ✅ Legacy `/rpc` becomes a **compatibility adapter** during migration; removal gated.
- ✅ New endpoints live under `/api/v1/...`.
- ✅ Compatibility window duration: documented in §24 (target one major release post-cutover).
- ✅ Removal conditions: zero telemetry usage of legacy + parity tests passing + removal gate test active.

### 12.12 Acceptance for versioning / compatibility

- [ ] All new endpoints under `/api/v1/...`.
- [ ] Legacy `/rpc` returns same responses as equivalent new endpoint for retained operations.
- [ ] OpenAPI schema documents version + deprecation status per endpoint.
- [ ] Capability discovery endpoint exists (`GET /api/v1/capabilities`).
- [ ] Removal gate test active (forces explicit decision before deleting compat code).

---

## 13. Application Service Exposure Contract

### 13.1 Mandatory mapping rule

**Every public endpoint maps to an Application Service method or query boundary.** No exceptions.

- ❌ NO endpoint exposes raw BL function.
- ❌ NO endpoint exposes Repository method directly.
- ❌ NO endpoint exposes internal job objects.
- ❌ NO endpoint executes business logic inline.

### 13.2 Request DTO → Service input DTO conversion

```
# In handler:
def create_case_handler(request: CreateCaseRequest, context: IdentityContext) → CreateCaseResponse:
    service_input = CreateCaseInput(
        fields=request.fields,
        file_specs=request.file_specs,
        general_files=request.general_files,
        scope=context.scope,
    )
    result = case_application_service.create_case(input=service_input, context=context)
    return CreateCaseResponse(
        case_id=result.case_id,
        version=result.version,
        file_warnings=result.file_warnings,
    )
```

- Pydantic request → frozen dataclass input.
- Application Service result → Pydantic response.

### 13.3 Service result DTO → response DTO conversion

Same pattern (reverse direction).

### 13.4 Validation layering

| Layer | Validates | Owns |
|-------|-----------|------|
| Communication (Pydantic) | Wire schema (types, required fields, format) | Per-endpoint Pydantic model |
| Business Logic | Domain validation rules (date format, required combinations, dedup semantics) | `business_logic.import_validation.validate_case_row(...)` |
| Database | Storage constraints (foreign keys, unique constraints, OCC) | Repository methods raise typed errors |

Communication does NOT replicate BL validation. BL does NOT replicate wire validation. Database does NOT replicate either.

### 13.5 Conceptual mapping table

| API Operation | HTTP | Application Service Method | Input | Output | Auth/role | Event impact |
|---------------|------|----------------------------|-------|--------|-----------|--------------|
| Create case | POST `/api/v1/cases` | CaseApplicationService.create_case | CreateCaseInput | CreateCaseResult | Auth: any user; Authz: BL decides scope access | Publishes `cases.added` post-commit |
| Update case | PATCH `/api/v1/cases/{id}` | CaseApplicationService.update_case | UpdateCaseInput | UpdateCaseResult | Auth: any user; Authz: BL decides | Publishes `cases.updated` post-commit |
| Soft-delete case | DELETE `/api/v1/cases/{id}` | CaseApplicationService.soft_delete_case | case_id | DeleteResult | Auth: any user; Authz: BL decides | Publishes `cases.soft_deleted` post-commit |
| Restore case | POST `/api/v1/cases/{id}/restore` | CaseApplicationService.restore_case | case_id | RestoreResult | Auth: any user; Authz: BL decides | Publishes `cases.restored` post-commit |
| List cases | GET `/api/v1/cases?...` | CaseQueryService.list_cases | CaseFilter | CaseListResult | Auth: any user; Authz: scope filter | None |
| Search cases | POST `/api/v1/cases/search` | CaseQueryService.search_cases | SearchQuery | SearchResult | Auth: any user; Authz: scope filter | None |
| Get case detail | GET `/api/v1/cases/{id}` | CaseQueryService.get_case_detail | case_id | CaseDetail | Auth: any user; Authz: scope filter | None |
| Analyze import | POST `/api/v1/import/analyze` | ImportApplicationService.analyze_import | ImportAnalyzeInput | ImportReport | Auth: any user; Authz: scope | None (no DB write) |
| Commit import | POST `/api/v1/import/commit` | ImportApplicationService.commit_import | (ImportReport, ImportOptions) | ImportResult | Auth: any user; Authz: scope | Publishes `import.completed` post-commit (resolves KNOWN LIMITATION) |
| Cancel import | POST `/api/v1/import/jobs/{job_id}/cancel` | (via WorkerPool cancel) | job_id | None | Auth: any user; Authz: job owner | Publishes `import.cancelled` |
| Export Excel | POST `/api/v1/export/excel` | ExportApplicationService.export_excel | ExportExcelInput | ExportResult | Auth: any user; Authz: scope | Publishes `export.completed` |
| Export iCal | POST `/api/v1/export/ical` | ExportApplicationService.export_ical | ExportIcalInput | ExportResult | Auth: any user; Authz: scope | Publishes `export.completed` |
| Download export result | GET `/api/v1/export/{export_id}/download` | ExportApplicationService (export-result delivery / authorization) | export_id | bytes | Auth: any user; Authz: export owner / scope | None |
| Run notification cycle (manual) | POST `/api/v1/cycle/run` | NotificationCycleService.run_manual_cycle | None | CycleResult | Auth: admin only | Publishes `cycle.completed` |
| Get job status | GET `/api/v1/jobs/{job_id}` | (via WorkerPool / Services internal) | job_id | JobStatus | Auth: any user; Authz: job owner | None |
| Cancel job | POST `/api/v1/jobs/{job_id}/cancel` | (via WorkerPool cancel) | job_id | None | Auth: any user; Authz: job owner | Publishes `job.cancelled` |
| Upload file | POST `/api/v1/files/upload` | UploadStagingService.stage_for_upload (via Communication transport) | (multipart) | StagedPath | Auth: any user | None |
| Download case attachment | GET `/api/v1/files/{case_id}/{filename}` | FileService (case-attachment resolution / authorization handoff) | case_id, filename | bytes | Auth: any user; Authz: scope | None |
| Read settings | GET `/api/v1/settings` | (Configuration ConfigStore via Application Service) | None | SettingsDTO | Auth: any user (read-only public subset) | None |
| Update settings | PATCH `/api/v1/settings` | (Configuration ConfigStore via Application Service — admin only) | SettingsUpdate | SettingsDTO | Auth: admin only | Publishes `settings.changed` post-commit |
| Health — liveness probe | GET `/health/live` | (Communication-internal closed-shape body) | None | HealthLiveResponse (MINIMAL-STATUS body) | **PUBLIC-MINIMAL** (per §23.12) | None |
| Health — readiness probe | GET `/health/ready` | (Communication-internal closed-shape body) | None | HealthReadyResponse (MINIMAL-STATUS body) | **PUBLIC-MINIMAL** (per §23.12) | None |
| Health — combined detailed | GET `/health` | (Logging-owned `HealthAssessor`) | None | HealthDetailedResponse (HEALTH-DETAILED body) | **BEARER** required (HEALTH-INV-03 / F-010 — per §23.12) | None |
| Metrics scrape | GET `/api/v1/metrics` | (Logging-owned `MetricsRenderer`) | None | OpenMetrics text (METR-INV-04) | **BEARER** required (METR-INV-05 — per §23.12) | None |
| Capabilities | GET `/api/v1/capabilities` | (Communication-internal — feature negotiation per §22.6) | None | CapabilitiesResponse (CAPABILITY-LIST body) | **PUBLIC-FEATURE** (per §23.12) | None |
| Diagnostics | GET `/api/v1/diagnostics` | (Logging diagnostic builder + Communication redaction) | None | DiagnosticsResponse | **BEARER-ADMIN** (per §23.12) | None |

### 13.6 Forbidden in API exposure

- ❌ Endpoint exposing `cases_db.purge_old_deletions(...)` directly (BL/Repository layer).
- ❌ Endpoint exposing `business_logic.deadlines.classify(...)` directly.
- ❌ Endpoint exposing `column_meta_db._refresh_cache(...)` private method.
- ❌ Endpoint exposing `database.get_connection()` or any DB engine method.
- ❌ Endpoint exposing internal scheduler / WorkerPool internals (use Application Service abstractions).

### 13.7 Acceptance for service exposure

- [ ] Per §13.5 mapping table — every endpoint has corresponding Application Service method.
- [ ] `download_file(case_id, filename, context)` maps only to the case-file endpoint / FileService path; `download_export(export_id, context)` maps only to the export-download endpoint / ExportApplicationService path.
- [ ] **Static check**: zero handler bodies that call BL functions directly.
- [ ] **Static check**: zero handler bodies that call repository methods directly.
- [ ] **Test**: each handler delegates to ONE Application Service method (mock, verify single call).
- [ ] **Test**: typed Pydantic request → frozen dataclass input conversion preserves all fields.

---

## 14. Cross-Process Eventing Architecture

### 14.1 Approved primitive consumption

Per Cross-Cutting Primitives §8 + this §3.11:
- **Eventing primitive** owns event contracts + descriptors + EventPublisher / EventSubscriber API.
- **Communication owns the cross-process transport** for events declared `cross_process=True` per descriptor.
- Communication does NOT implement EventBus internals.

### 14.2 Local vs cross-process eventing distinction

| Scope | Owner | Mechanism |
|-------|-------|-----------|
| Local in-process delivery | Eventing primitive | Synchronous main-thread marshalled (preserved current event_bus pattern) |
| Cross-process delivery (server → client) | Communication transport | SSE stream `/api/v1/events` (per §15) |
| Cross-process delivery (client → server) | NOT first-implementation requirement | Clients publish via Application Service requests; server-side Application Services publish events |

### 14.3 Server-to-client event stream

**Mechanism**: HTTP-based Server-Sent Events (SSE).

**Endpoint**: `GET /api/v1/events`.

**Connection flow**:
1. Client opens SSE connection with auth header + optional `since=event_id` for replay + optional `descriptors=...` filter.
2. Server validates auth, then opens SSE stream.
3. Server writes events as they occur (with `id:` header for resume) + heartbeat every 5 minutes (preserves R5-4 behavior).
4. Client receives events; on disconnect, browser/SSE client auto-reconnects with `Last-Event-Id` header.

**Server-side flow**:
- Application Service publishes event via injected EventPublisher (per Services & Jobs future §20).
- EventPublisher locally dispatches to in-process subscribers (synchronous).
- For events flagged `cross_process=True`: Communication's SSE adapter is one of the in-process subscribers. It enqueues for SSE delivery.
- SSE adapter writes to all connected client streams.

### 14.4 Client-to-server event implications

Clients do NOT publish domain events (Manifest §6.5 + Cross-Cutting Primitives §6.5).

If client needs to trigger server state change:
- Client calls Application Service via API (e.g., `POST /api/v1/cases`).
- Server-side Application Service publishes the resulting event.
- Event propagates back to ALL clients (including the originator) via SSE.

This avoids round-trip event publishing complexity.

### 14.5 Event descriptors with `cross_process=True`

Per Cross-Cutting Primitives §6.2 (consumed list):
- `cases.added`, `cases.updated`, `cases.restored`, `cases.soft_deleted`
- `import.completed`, `import.failed`, `import.cancelled`
- `settings.changed`
- `token.rotated`
- `cache.invalidation_requested`

Communication transport delivers ONLY these descriptors via SSE stream. Local-only events stay in-process.

### 14.6 Event id

Per Cross-Cutting Primitives §5.10 + §7.7:
- Every published EventInstance has unique `event_id` (uuid4) generated by Eventing primitive.
- Communication SSE adapter uses `event_id` as SSE `id:` field for resume support.

### 14.7 Idempotency key

Per Cross-Cutting Primitives §5.11 + §7.8:
- Optional `idempotency_key` on payload.
- Communication transport preserves payload as-is.
- Subscriber (client-side) uses key to dedup if duplicate delivery occurs (e.g., retry after disconnect).

### 14.8 Ordering expectations

- Server-side: events published in order by Application Services preserve order in SSE stream.
- Cross-publisher: NO total ordering guarantee.
- Client-side: SSE delivers in order received from server.
- Client subscriber receives in delivered order.

### 14.9 Reconnection

- SSE built-in reconnect: client sends `Last-Event-Id: <last_id>` header on reconnect.
- Server resumes from last_id+1 if event_id still in retention window.
- If event_id beyond retention ⇒ server responds with `event: full_resync` ⇒ client invalidates caches and reloads full state.

### 14.10 Missed event recovery

Per §15 — change_log retention provides bounded replay window:
- 30-day retention preserved.
- Within window: replay via `since=event_id`.
- Beyond window: full_resync trigger.

### 14.11 Epoch handling

Per current CLI-16 + Batch 06 / Snake.md 3.10:
- Server boot generates new epoch UUID.
- Sent to client in SSE stream metadata (initial `event: epoch` message OR `epoch:` SSE field).
- Client compares with stored `_last_epoch`.
- Mismatch + client had non-empty epoch ⇒ `event: full_resync` published locally.
- First connection (empty epoch) ⇒ no false trigger (CLI-16 preserved).

### 14.12 Client resync

On `full_resync` event:
- Client invalidates local caches.
- Client refetches authoritative state via API queries (CaseQueryService.list_cases, etc.).
- Client publishes local `cache.invalidated` event for UI to refresh.

### 14.13 Duplicate delivery

Possible scenarios:
- Client reconnects and server replays from `Last-Event-Id` ⇒ clean (no duplicates).
- Network glitch during stream ⇒ SSE reconnect handles via `Last-Event-Id`.
- Server publishes same event twice (bug) ⇒ subscriber dedups via `idempotency_key`.

Communication transport does NOT dedup; delegates to subscriber per Eventing contract.

### 14.14 Subscriber isolation

Per Cross-Cutting Primitives §5.13:
- Subscriber exception isolated by Eventing primitive.
- Server-side SSE adapter is one subscriber; failure does NOT prevent other subscribers from receiving event.

### 14.15 Backpressure

- SSE adapter maintains per-client send queue.
- Slow client ⇒ queue grows.
- Bounded queue (configurable, default 1000 events): overflow ⇒ disconnect that client; force resync on reconnect.

### 14.16 Event redaction

Per Cross-Cutting Primitives §5.19:
- Descriptor declares `pii_redaction_required: bool`.
- Communication SSE adapter applies PII scrubbing (delegated to Logging primitive's scrub function — Manifest §5 PII redaction invariant) BEFORE serializing for cross-process delivery.
- Local in-process delivery does NOT redact (subscribers may need full data).

### 14.17 No secrets in event payload

Per Cross-Cutting Primitives §10.7:
- Token / password / API key NEVER in event payload.
- `token.rotated` event includes `rotation_id` + `actor`, NOT the token itself.
- Static check at descriptor declaration time forbids known secret field names.

### 14.18 Comparison: long-poll vs SSE vs WebSocket vs polling+change_log vs outbox

| Option | Latency | Complexity | Reconnect | Bidirectional | Recommendation |
|--------|---------|------------|-----------|---------------|----------------|
| Long-poll `/changes` (current) | 0-500ms | Low | Manual | NO | KEEP as fallback during migration |
| SSE | <100ms | Low | Built-in (`Last-Event-Id`) | NO (server→client) | **CHOSEN** for first-implementation |
| WebSocket | <100ms | Medium | Manual (lib helps) | YES | Defer to §28.2 remaining question (when bidirectional needed) |
| Polling + change_log | 0-N seconds (poll interval) | Low | N/A | NO | Stays as legacy compat |
| Outbox (DB-backed) | depends on poll | Medium-High | N/A | NO | Deferred per §28.3 durability question |

### 14.19 Decision (final)

- ✅ **SSE** for first-implementation cross-process event delivery.
- ✅ **Long-poll `/changes`** retained as legacy compatibility during migration.
- ✅ **Outbox escalation** deferred as a remaining durability question (per Cross-Cutting §21.1 + §28.3).
- ✅ **WebSocket** deferred (per §28).
- ✅ **gRPC streaming** rejected (per §6.4 + §28).

### 14.20 Communication does NOT implement Eventing primitive

- Communication consumes `EventPublisher` + `EventSubscriber` Protocols injected at boot.
- Communication's SSE adapter is a subscriber that forwards cross-process events to connected clients.
- Eventing primitive owns descriptor registry, EventBus, lifetime mgmt, etc.

### 14.21 Acceptance for cross-process eventing

- [ ] **Test**: server-side `cases.added` published ⇒ all connected SSE clients receive within 200ms.
- [ ] **Test**: client disconnects mid-stream ⇒ reconnects with `Last-Event-Id` ⇒ resumes without missing events (within retention).
- [ ] **Test**: client offline beyond retention ⇒ reconnect ⇒ `full_resync` triggered ⇒ client refetches state.
- [ ] **Test**: server epoch change ⇒ `full_resync` triggered for clients with non-empty stored epoch (CLI-16 preserved).
- [ ] **Test**: subscriber raises exception in SSE delivery ⇒ other clients still receive event (isolation per Cross-Cutting §5.13).
- [ ] **Test**: PII redaction applied for cross-process delivery (descriptors flagged `pii_redaction_required`).
- [ ] **Test**: token NEVER in event payload (static check at descriptor declaration).
- [ ] **Test**: 5-minute heartbeat preserved (R5-4) — SSE keep-alive comment frame OR explicit heartbeat event.
- [ ] **Static check**: zero direct event_bus.publish in Communication SSE adapter (uses EventSubscriber).

---

## 15. Change Log / Outbox / Event Delivery Decision

### 15.1 Decision (final)

| Component | Decision |
|-----------|----------|
| **Long-poll `/changes` endpoint** | RETAINED as legacy compatibility during migration window. **REMOVAL GATED** (per §24). |
| **`change_log` table (Database-side)** | RETAINED in Database (NOT Communication). Database owns schema. Used by both legacy `/changes` and SSE replay. |
| **`change_log` SQL writes** | MOVED out of `rpc_app.py` to Database contract (per Manifest §4.1 audit ownership split + this §15.4). |
| **30-day retention** | PRESERVED (current trade-off — see preservation summary §4.4). |
| **5 MB payload cap** | PRESERVED for legacy `/changes` (current trade-off §4.6). |
| **5-min heartbeat** | PRESERVED (§4.5 trade-off). Mechanism: scheduled job publishes `heartbeat.triggered` event ⇒ Database `change_log` record + SSE keep-alive frame. |
| **Epoch UUID per server boot** | PRESERVED (CLI-16 invariant). Sent in SSE initial frame + legacy `/changes` response. |
| **SSE stream `/api/v1/events`** | NEW. Primary mechanism for first-implementation. |
| **Outbox pattern** | DEFERRED to Cross-Cutting §21.1 Open Question. NOT first-implementation. |

### 15.2 Rationale

- Current `change_log` is **already** an outbox-like pattern (events persisted before notify, allowing replay).
- SSE consumes `change_log` for replay support — preserves all current durability invariants.
- True outbox (separate table + drain process) is an enhancement that may be added later if specific events need stronger durability.
- Long-poll retained because it works; removal gated to force explicit decision.

### 15.3 Server push events over SSE

Per §14.3:
- Application Service publishes event via EventPublisher.
- For `cross_process=True` events: Communication's SSE adapter (a subscriber) writes to all connected SSE clients.
- AND: Application Service requests `change_log` row write via Database contract (for replay support).
- Both happen post-commit (per Cross-Cutting §7).

### 15.4 `change_log` ownership split

Per Manifest §4.1 + §4.5 (audit split + change_log persistence):
- **Database** owns: `change_log` table schema, persist-first invariant (error.md #23), F-001 `_persisted_seq` cursor, F-022 sole producer, F-013 monotonic_ts mandatory, strict INSERT (Batch 06 / Snake.md 3.15), F-007 deque maxlen, 30-day retention.
- **Communication** owns: legacy `/changes` endpoint (during migration) + SSE stream endpoint.
- Application Service owns: REQUESTING change_log writes via Database contract (e.g., `audit_writer.append_change(kind='cases.added', payload=...)`).
- Communication adapter does NOT directly INSERT into `change_log` (current `rpc_app.py:~2479` SQL ⇒ MOVED).

### 15.5 How clients recover missed events

Three layers:
1. **SSE reconnect**: `Last-Event-Id` resumes from cursor (within retention).
2. **`since=event_id` query**: explicit replay request.
3. **Full resync**: epoch mismatch OR event_id beyond retention ⇒ client refetches authoritative state.

### 15.6 Event ordering tracked

- Per-publisher in-order preservation (Eventing primitive contract).
- `monotonic_ts` mandatory (F-013 preserved at Database).
- SSE delivers in stored order.
- Client trusts delivery order within stream.

### 15.7 Server epoch handled

Per CLI-16 + §14.11.

### 15.8 Duplicate events handled

- `event_id` unique per published instance (uuid4).
- `idempotency_key` available for subscriber dedup.
- SSE replay window may produce duplicates if client's `Last-Event-Id` overlaps server-replayed range; subscriber dedups.

### 15.9 What happens if client offline

- Beyond SSE keep-alive timeout (default 30 minutes): server drops connection.
- Client (running) detects via SSE error handler ⇒ reconnects with `Last-Event-Id`.
- Client (offline / process exited) reconnects on restart with stored `Last-Event-Id`.
- Within 30-day retention: replays from `change_log`.
- Beyond retention: full_resync.

### 15.10 No claim of guaranteed delivery

Per Cross-Cutting Primitives §7.10:
- In-process delivery: best-effort (post-commit logs failure but does NOT retry by default).
- Cross-process delivery: at-least-once with subscriber dedup (via `idempotency_key`).
- Strict exactly-once requires outbox pattern (remaining durability question §28.3).

### 15.11 Communication transport for events

Communication's SSE adapter:
- Subscribes to all `cross_process=True` event descriptors via injected EventSubscriber.
- Maintains per-connected-client send queue.
- Writes events to SSE streams.
- Handles client disconnect + reconnect.
- Reads `change_log` for replay support (read-only Database contract method).

Communication does NOT:
- Write to `change_log` (Database contract owns).
- Decide event ordering (Database/Eventing own).
- Decide retention (Database owns).
- Decide payload schema (Eventing primitive owns).

### 15.12 Acceptance for change log / outbox / event delivery

- [ ] **Static check**: zero `INSERT INTO change_log` SQL strings in Communication modules (moved to Database contract).
- [ ] **Test**: Application Service publishes event ⇒ Database `change_log` row written + SSE clients receive within 200ms.
- [ ] **Test**: client reconnect with `Last-Event-Id` ⇒ replays missing events from `change_log`.
- [ ] **Test**: client offline > retention ⇒ reconnect triggers `full_resync`.
- [ ] **Test**: server boot ⇒ new epoch UUID ⇒ first SSE message includes epoch ⇒ client with stored non-empty epoch triggers full_resync (CLI-16 preserved).
- [ ] **Test**: 5-min heartbeat preserved (SSE keep-alive OR explicit `heartbeat.triggered` event).
- [ ] **Test**: legacy `/changes` long-poll still works for unmigrated clients (compatibility window).

---

## 16. Long-Running Jobs Communication

### 16.1 Use cases requiring long-running treatment

| Operation | Typical duration | Long-running? |
|-----------|-----------------|---------------|
| Import commit | seconds to minutes | YES |
| Export Excel/iCal | seconds to minutes | YES |
| Auto backup | up to 120s (F-015) | YES (server-internal job) |
| Purge deletions | seconds | YES (server-internal job) |
| Notification cycle | < 5s typical | NO (sync) |
| File upload staging | seconds | YES (sometimes) |
| File download | sub-second to seconds | NO (HTTP body stream) |

### 16.2 Job submit endpoint

```
POST /api/v1/jobs/import-commit
Body: ImportCommitRequest
Returns: { job_id: "uuid", status: "pending" }
```

Equivalent for export, backup, purge etc.

### 16.3 Job status endpoint

```
GET /api/v1/jobs/{job_id}
Returns: {
  job_id: "uuid",
  status: "pending" | "running" | "completed" | "failed" | "cancelled",
  progress: { processed: N, total: M } | null,
  result: <typed result if completed> | null,
  error: <error response if failed> | null,
  started_at: "iso8601",
  finished_at: "iso8601" | null
}
```

### 16.4 Job cancel endpoint

```
POST /api/v1/jobs/{job_id}/cancel
Returns: 202 Accepted (cancellation signaled, cooperative)
```

Cancellation is **cooperative** (per Services & Jobs future §22.5 — no force terminate). Server signals cancel via CancelToken; job exits at next checkpoint.

### 16.5 Progress events

Per §14:
- Job publishes `job.started`, `job.progress` (optional), `job.completed`, `job.failed`, `job.cancelled` events.
- Client subscribes via SSE for live updates.
- Polling (§16.3) is fallback / compatibility.

### 16.6 Polling vs event stream

- **Polling** (`GET /jobs/{job_id}`): simple, works without SSE, fallback.
- **Event stream** (SSE): live updates, sub-100ms latency.
- Client choice based on UI requirements + connection state.

### 16.7 Cancellation auth

- Cancel requires same auth as job submit.
- Authz: caller must be job owner OR admin.
- Forbidden cancellation ⇒ 403.

### 16.8 Idempotency

- Submit endpoint accepts `X-Idempotency-Key` header.
- Same key ⇒ returns existing job_id (preserves SRV-02 + F-14).

### 16.9 Result retrieval

- Once job completes: `GET /jobs/{job_id}` returns result.
- Result retained for 1h after completion (configurable).
- Beyond retention: 410 Gone.

### 16.10 Timeout behavior

- Per-job-type timeout from Reliability TimeoutPolicy (per Cross-Cutting §15.2).
- Server-side: `WorkerPool` enforces job timeout (per Services & Jobs future §22.9).
- Client-side: `submit_job` returns immediately; status polling has its own timeout.

### 16.11 Forbidden patterns

- ❌ Blocking HTTP request for long-running operation (synchronous wait > 30s on submit endpoint).
- ❌ UI relying on thread internals (UI sees only job_id + events / status).
- ❌ Communication owning job execution (delegates to Services WorkerPool).
- ❌ Job result stored in Communication state (Application Service / WorkerPool owns).

### 16.12 Acceptance for long-running jobs

- [ ] **Test**: job submit returns immediately with job_id (sub-100ms response).
- [ ] **Test**: job status endpoint returns current state.
- [ ] **Test**: cancel endpoint signals cancellation; job exits cooperatively at next checkpoint.
- [ ] **Test**: SSE delivers `job.completed` event when job finishes.
- [ ] **Test**: long-running import does NOT block other API requests on same connection.
- [ ] **Static check**: no synchronous wait > 30s on any non-streaming endpoint.

---

## 17. Upload / Download Communication

### 17.1 Upload initiation

Three patterns:
1. **Multipart upload** (small files, < 64 MB): standard `multipart/form-data` POST to `/api/v1/files/upload`. File + metadata in one request.
2. **Streaming upload** (large files): POST with chunked transfer encoding to `/api/v1/files/upload/streaming`. Bypasses 64 MB cap with explicit consent.
3. **Reference upload** (file already on shared SMB): POST with path reference to `/api/v1/files/upload/staged`. Server validates path under staging root via File Safety, then triggers UploadStagingService to stage.

### 17.2 Staged upload

- All uploads route through Services UploadStagingService (per Services & Jobs future §17.2).
- Phase 4 atomic quarantine preserved (F-011 heartbeat as KNOWN LIMITATION + tripwire — per `feedback_tripwire_over_speculative_machinery.md`).
- F-009 wall-clock + grace + flag preserved.
- UPLD-02 SMB retry preserved (via Reliability primitive `UPLOAD_STAGING_RETRY` policy).

### 17.3 Upload token / session if needed

For streaming upload:
- Server returns `upload_session_id` on initial request.
- Subsequent chunks include `X-Upload-Session-Id` header.
- Session expires after configurable inactivity (default 5 minutes).

### 17.4 Chunking or whole-file strategy

- Files < 64 MB: whole-file (multipart).
- Files >= 64 MB: streaming chunked OR reference upload (if shared SMB available).
- No first-implementation requirement for resumable upload (deferred to §28).

### 17.5 File size limits

- Multipart: 64 MB (preserved current 64 MB body cap per Batch 05 / Snake.md 3.2).
- Streaming: configurable (default 1 GB cap; admin can adjust).
- Reference (already on SMB): no transport size limit.

### 17.6 Path safety

Per Manifest §4.6 + §4.18:
- ALL paths validated by File Safety primitive (path containment + sanitization).
- Communication does NOT validate paths directly — delegates to UploadStagingService.

### 17.7 Server-side staging handoff to Services UploadStagingService

```
@app.post("/api/v1/files/upload")
async def upload_file(file: UploadFile, context: IdentityContext):
    # Communication: receive bytes
    temp_path = await save_to_temp(file)
    
    # Handoff to UploadStagingService
    staged_path = upload_staging_service.stage_for_upload(local_path=temp_path)
    
    return UploadResponse(staged_path=staged_path)
```

### 17.8 Download authorization

- Both download endpoints require auth.
- `GET /api/v1/files/{case_id}/{filename}`: authz is case-scope-based and is decided by the FileService-owned case-file path.
- `GET /api/v1/export/{export_id}/download`: authz is export-result-based and is decided by ExportApplicationService.
- Communication enforces auth presence and passes `IdentityContext` to the owning Service boundary; Communication does NOT invent file/export authorization rules.

### 17.9 Attachment / logo download

```
GET /api/v1/files/{case_id}/{filename}
Returns: file bytes with Content-Type + Content-Disposition: attachment
```

- Client contract: `ApiClient.download_file(case_id: int, filename: str, context: IdentityContext) → bytes`.
- Scope: case attachments / logos only.
- `case_id` is REQUIRED; `case_id=None` is never an export-download signal.
- Server mapping: FileService-owned case-file resolution / authorization path.

### 17.10 Export result download

```
GET /api/v1/export/{export_id}/download
Returns: file bytes with Content-Type + Content-Disposition: attachment
```

- Client contract: `ApiClient.download_export(export_id: str, context: IdentityContext) → bytes`.
- Scope: export-result artifacts only.
- Uses opaque `export_id`; does NOT reuse the case-file endpoint, filename sentinel values, or `case_id=None`.
- Server mapping: ExportApplicationService-owned export-result delivery / authorization path.

### 17.11 Separate path-parameter schemas

- GET path parameters are sufficient; no shared nullable download request body exists.
- If materialized as typed route params, they are separate by contract:
  - `CaseFileDownloadPathParams(case_id: int, filename: str)`
  - `ExportDownloadPathParams(export_id: str)`

### 17.12 Temporary URLs

NOT first-implementation. All downloads require auth header.

If needed later: signed URL pattern (HMAC + expiry) — future enhancement per §28.14.

### 17.13 Cleanup

- UploadStagingService manages staging lifecycle (per Services & Jobs future §17.2).
- F-024 cleanup categorization preserved (pre-send vs post-send error).
- Async cleanup pool (preserved).

### 17.14 Retry / timeout

- `UPLOAD_STAGING_RETRY` policy from Cross-Cutting §12.1.
- `STAGING_PROMOTE_TIMEOUT` (10s) preserved.
- `CLEANUP_STAGED_TIMEOUT` (5s) preserved.

### 17.15 Partial upload handling

- Multipart fail mid-upload ⇒ server discards partial; client retries with same idempotency key.
- Streaming fail mid-chunk ⇒ session abandoned; client may resume if resumable supported (§28.7 remaining question).

### 17.16 Malware / security scan placeholder

NOT first-implementation. If needed: hook in UploadStagingService post-stage step ⇒ future enhancement per §28.15.

### 17.17 No path traversal

Per Manifest §4.6 (File Safety primitive):
- Filename sanitization (Batch 08 / Snake.md 7.1+7.3+7.4 preserved at File Safety level).
- Path containment via `_is_under` equivalent (BUG-08 preserved).
- Static check: no direct `os.path.join` with user input bypassing File Safety.

### 17.18 Roles

- **Communication**: transports bytes.
- **FileService**: owns case-attachment download resolution / authorization handoff.
- **ExportApplicationService**: owns export-result download authorization / artifact delivery.
- **UploadStagingService**: orchestrates staging lifecycle.
- **File Safety primitive**: validates paths.
- **Database**: stores metadata only (file references in `cases` table; NOT file bytes).

### 17.19 Acceptance for upload / download

- [ ] **Test**: upload < 64 MB via multipart succeeds.
- [ ] **Test**: upload > 64 MB via streaming succeeds (with explicit endpoint).
- [ ] **Test**: reference upload (path on shared SMB) staged correctly.
- [ ] **Test**: path traversal attempt in filename ⇒ rejected by File Safety primitive.
- [ ] **Test**: case attachment download with valid `case_id + filename` delegates to the case-file / FileService path.
- [ ] **Test**: case attachment download rejects missing / null `case_id`.
- [ ] **Test**: export download with `export_id` delegates to ExportApplicationService.
- [ ] **Test**: export download does NOT call the case-file / FileService path.
- [ ] **Test**: both download endpoints require auth and pass `IdentityContext` to the correct owning Service boundary.
- [ ] **Static check**: zero active `download_file(case_id=None, ...)` future contract text outside explicit historical rejection / resolution notes.
- [ ] **Static check**: zero active nullable `download_file(case_id: int | None, ...)` contract text.
- [ ] **Test**: cleanup categorization preserved (pre-send vs post-send error).
- [ ] **Static check**: zero direct `shutil.copyfile` / `os.replace` in Communication (delegates to UploadStagingService / File Safety).
- [ ] **Static check**: route mapping tables keep separate entries for case-file download and export-result download.
- [ ] **Static check**: if legacy `/rpc` keeps a historical export-download alias, it is confined to the compatibility shim and removal-gated.

---

## 18. Reliability Consumption

### 18.1 Approved primitive

Per Cross-Cutting Primitives §11 + §15: Reliability primitive owns RetryPolicy, RetryExecutor, TimeoutPolicy, BackoffStrategy, FailureClassifier, CircuitBreaker, CircuitBreakerRegistry.

Communication consumes via injected contracts.

### 18.2 Client request retry

Per Cross-Cutting §12.1 — `COMMUNICATION_REQUEST_RETRY`:
- Max attempts: 3.
- Backoff: EXPONENTIAL_JITTER (base 1s, max 10s).
- Timeout per attempt: 30s default; `LONG_TIMEOUTS` for specific operations.
- Retryable: TRANSIENT_IO, TIMEOUT, NETWORK_UNAVAILABLE.
- Non-retryable: AUTHENTICATION_FAILED, AUTHORIZATION_FAILED, VALIDATION_ERROR.
- Bypass breaker: NO (`bypass_breaker=False`); but auth failures (AUTHENTICATION_FAILED) bypass via classifier default.
- Breaker name: `comm.rpc_default` (registered in CircuitBreakerRegistry).

### 18.3 Server outbound event delivery retry

For SSE write failures:
- Per-client retry with backoff.
- Persistent failure ⇒ disconnect client; force resync on reconnect.
- Reliability `COMMUNICATION_REQUEST_RETRY` policy reused.

### 18.4 Connect timeout

- TCP connect: 5s default.
- TLS handshake: 5s additional.
- Together: 10s budget for connection establishment.
- Configurable via TimeoutPolicy.

### 18.5 Read timeout

- Per request: `RPC_DEFAULT_TIMEOUT` = 30s.
- Long operations: `LONG_TIMEOUTS` overrides (preserved current values).
- Configurable per endpoint via TimeoutPolicy.

### 18.6 Upload timeout

- Multipart upload: `RPC_DEFAULT_TIMEOUT` × 2 (60s default).
- Streaming upload: no overall timeout; per-chunk timeout 30s.
- Cleanup timeout: `CLEANUP_STAGED_TIMEOUT` = 5s.

### 18.7 Event stream reconnect

- SSE built-in reconnect via `Last-Event-Id`.
- Reconnect backoff: EXPONENTIAL_JITTER (base 1s, max 30s).
- Auth failure on reconnect ⇒ stops loop (preserved Batch 06 / Snake.md 3.13).

### 18.8 Circuit breaker for server unavailable

- Named breaker: `comm.rpc_default` (per request channel).
- Named breaker: `comm.changes_poll` (legacy long-poll, deprecated).
- Named breaker: `comm.events_sse` (SSE stream channel).
- Named breaker: `comm.upload_staging` (file upload channel).

### 18.9 Auth failure bypass breaker

Preserved Batch 10:
- AuthenticationError → `AUTHENTICATION_FAILED` category.
- `bypass_breaker=True` per default classifier registration.
- Token revocation does NOT trip circuit; user reconfigures and resumes.

### 18.10 Retry policies (mapping)

| Operation | Policy name | Source |
|-----------|------------|--------|
| Generic API request | `COMMUNICATION_REQUEST_RETRY` | Cross-Cutting §12.1 |
| Upload staging | `UPLOAD_STAGING_RETRY` | Cross-Cutting §12.1 |
| Event stream reconnect | `COMMUNICATION_REQUEST_RETRY` (with longer overall budget) | Cross-Cutting §12.1 |
| Long-poll change_log (legacy) | `COMMUNICATION_REQUEST_RETRY` | Cross-Cutting §12.1 |
| Token refresh | NO_RETRY (deterministic; user reconfigures) | Cross-Cutting §12.1 |
| Validation / business errors | NO_RETRY | Cross-Cutting §12.1 |

### 18.11 No ad-hoc retries

Forbidden:
- ❌ `for attempt in range(N): try: ...; except: time.sleep(...)` in Communication.
- ❌ Hardcoded backoff inline.
- ❌ Inline `if isinstance(e, AuthenticationError): bypass` classification.

### 18.12 Retry budget

Per RetryPolicy `overall_budget_seconds`:
- Communication request: 60s default overall budget.
- Upload staging: 30s default.

### 18.13 Exponential jitter

`EXPONENTIAL_JITTER` strategy preferred for:
- Multi-client retry storm prevention (when many clients retry concurrently).
- Communication endpoints (multi-client environment).

### 18.14 User-visible connection state

Communication publishes connection status events:
- `RPC_DISABLED` (preserved name) — server unreachable.
- `RPC_ENABLED` — connection restored.
- UI subscribes to display status indicator.

### 18.15 Acceptance for reliability consumption

- [ ] **Static check**: zero `for attempt in range(...)` retry patterns in Communication modules.
- [ ] **Static check**: zero `time.sleep(` between exception and retry in Communication.
- [ ] **Static check**: zero module-level `breaker = CircuitBreaker(` in Communication.
- [ ] **Static check**: zero `from utils.circuit_breaker import` in Communication consumers.
- [ ] **Test**: communication retry uses `COMMUNICATION_REQUEST_RETRY` policy via injected RetryExecutor.
- [ ] **Test**: AuthenticationError → bypass_breaker; raises immediately; loop stops.
- [ ] **Test**: ValidationError → no retry, no breaker count.
- [ ] **Test**: per-channel breaker opens after threshold; subsequent requests fail-fast with CircuitOpenError.

---

## 19. Security Architecture

### 19.1 TLS requirement

- All client/server traffic over TLS (HTTPS).
- F-26 plaintext HTTP refuse on non-loopback (preserved).
- Loopback (127.0.0.1) may use HTTP for diagnostics / local-only endpoints.

### 19.2 Cert fingerprint pinning

Per error.md #34 / C1 + §11.5:
- Client pins server's cert SHA-256 DER fingerprint at connect time.
- Body NEVER sent on mismatch.
- Self-signed-friendly trust model.
- F-002 3-step validation preserved.
- F-29 atomic config write preserved.

### 19.3 Token storage dependency on Configuration

- Token at-rest encrypted via SecretProvider (Configuration future §6).
- 3-tier: DPAPI / Fernet / plaintext+WARNING (preserved).
- Self-describing prefixes (preserved).
- F-027 cache integrity + F-004 entropy lock + F-27 per-install entropy preserved.

### 19.4 Pairing / invite flow

Per §22:
- Server generates invite URI (`tradem://v1/?...`).
- 4-layer protection: CRC32 + HMAC + Expiry + Rate limit (preserved).
- F-25 HMAC deprecation window (preserved).
- INV-01 30/60s decode rate limit (preserved).
- SRV-14 check_dns default False (preserved).
- Distinct exception types preserved.

### 19.5 Bearer token behavior

- Per §11.1-11.2.
- Token min length 32 (preserved F-039).
- Constant-time compare (preserved SRV-TIMING).
- Generic 401 on failure (preserved SRV-11).
- Per-client registry (preserved).

### 19.6 Token rotation

Per §11.3.

### 19.7 Revocation

Per §11.14:
- Removed from registry on server.
- F-14 idempotency cache cleared.
- TOKEN_ROTATED event published.

### 19.8 CSRF relevance

- Bearer token in `Authorization` header (NOT cookie) ⇒ CSRF not applicable to API.
- If browser-based UI added later: CSRF protection needed (§28.13 remaining question).

### 19.9 LAN exposure

- Server binds to specific interface (configured) OR 0.0.0.0 (LAN-wide).
- LAN-wide exposure documented as security responsibility of network admin.
- Cert pinning + token + TLS all required for LAN deployment.

### 19.10 Allowed origins (CORS)

- API designed for native desktop client (no browser CORS).
- If browser UI added: explicit CORS whitelist (§28.13 remaining question).

### 19.11 Request size limits

- Default 64 MB body cap (preserved).
- Streaming endpoints opt-out with explicit consent.
- 413 on cap exceeded.

### 19.12 Rate limits

Per §9.2 middleware chain:
- Per-IP: 30 RPS pre-auth (preserved F-045).
- Per-token: post-auth, HMAC-prefixed key (preserved Batch 05 / Snake.md 3.4+3.8).
- Idempotency cache: 1h TTL (preserved SRV-02).
- LAN discovery: SRV-04 1 RPS / 3 RPS burst (preserved).
- Invite decode: INV-01 30/60s (preserved).

### 19.13 Brute-force protection

- Per-IP rate limit blocks high-rate auth attempts.
- Generic 401 (no info leak per SRV-11).
- Failed auth logged with correlation_id.
- Future enhancement: progressive backoff per-IP after N failures (§28.9 deferred enhancement).

### 19.14 Audit of auth failures

- Per failed auth: log ERROR + correlation_id.
- Sentry forwarding (preserved Batch 07 / Snake.md 6.7).
- `audit_log.failure` event (canonical lowercase per Cross-Cutting §6.1; **Semantic A only** per Batch 19F split — audit-row WRITE threshold via BUG-06 atomic latch; **Database publishes**, not Communication; per Manifest §4.1). Legacy macro `AUDIT_LOG_FAILURE` is current-code wording only.

### 19.15 Secrets redaction

Per §14.16 + Cross-Cutting §10.7 + Manifest §5 PII redaction:
- Secrets NEVER in event payloads.
- Secrets NEVER in logs (Logging primitive scrubs).
- Secrets NEVER in URLs.
- Token NEVER in discovery channel (preserved current).

### 19.16 Log scrubbing

- Logging primitive scrubs PII per Manifest §5.
- Communication does NOT implement scrubbing; relies on Logging contract.

### 19.17 No plaintext token in events / logs

Static check + runtime detection at descriptor declaration.

### 19.18 Avoid (security)

- ❌ Secrets in event payloads.
- ❌ Tokens in URLs.
- ❌ Tokens in logs.
- ❌ Direct DB credentials on clients.
- ❌ HTTP downgrade (transport floor preserved).
- ❌ Plaintext HTTP on non-loopback (F-26 preserved).
- ❌ Cert validation skipped.
- ❌ Self-signed bypass.

### 19.19 Acceptance for security architecture

- [ ] **Test**: TLS required for all endpoints; HTTP refused on non-loopback.
- [ ] **Test**: cert mismatch fails BEFORE body sent.
- [ ] **Test**: token < 32 chars logs WARNING.
- [ ] **Test**: per-IP rate limit returns 429 above threshold.
- [ ] **Test**: per-token rate limit returns 429 above threshold.
- [ ] **Test**: token NEVER appears in event payload (static check).
- [ ] **Test**: token NEVER appears in log lines (Logging scrubs).
- [ ] **Test**: token NEVER in URL parameters (static check on URL building code).
- [ ] **Test**: discovery payload does NOT include token (preserved).
- [ ] **Test**: F-25 HMAC deprecation enforced after cutover date.
- [ ] **Static check**: zero `Authorization=...` in URL strings.
- [ ] **Static check**: zero raw token logging (greppable patterns).

---

## 20. Error Mapping Architecture

### 20.1 Error mapping table

| Internal error (Service-side) | Wire error code | HTTP status | Retry? | User-visible message owner |
|-------------------------------|-----------------|-------------|--------|----------------------------|
| `ServiceInputInvalidError` | `VALIDATION_FAILED` | 400 | NO (deterministic) | UI displays field errors |
| `VersionConflictError` | `VERSION_CONFLICT` | 409 | NO (caller refreshes data) | UI prompts user to reload + retry |
| `CaseNotFoundError` | `NOT_FOUND` | 404 | NO | UI shows "case not found" |
| `RestoreWindowExpiredError` | `RESTORE_EXPIRED` | 410 | NO | UI shows "restore window expired" |
| `AuthenticationError` | `AUTH_INVALID` | 401 | NO (bypass breaker) | UI prompts re-auth |
| `AuthorizationDeniedError` | `AUTHZ_DENIED` | 403 | NO | UI shows "no permission" |
| `IdentityRequiredError` | `IDENTITY_REQUIRED` | 401 | NO | UI prompts auth |
| `BackupRequiredError` | `BACKUP_FAILED` | 503 | NO | UI shows "backup unavailable; check disk space" |
| `StaleSnapshotError` | `STALE_SNAPSHOT` | 409 | NO (caller re-analyzes) | UI prompts re-analyze import |
| `ImportFailedError` | `IMPORT_FAILED` | 500 | NO (user investigates) | UI shows error + backup path |
| `CancellationError` | `CANCELLED` | 499 (client closed request) OR 200 with `cancelled: true` | NO | UI shows "cancelled" |
| `DispatcherError` | `DISPATCH_FAILED` | 500 | per BL classification | Logging captures |
| `DatabaseUnavailableError` | `DB_UNAVAILABLE` | 503 | YES (after Retry-After) | UI shows "service degraded" |
| `RetryBudgetExhaustedError` | `RETRY_EXHAUSTED` | 503 | NO (after exhaustion) | UI shows "operation failed; please retry later" |
| `CircuitOpenError` | `SERVICE_DEGRADED` | 503 | YES (after Retry-After = breaker cooldown) | UI shows "service temporarily unavailable" |
| `TimeoutExhaustedError` | `TIMEOUT` | 504 (gateway timeout) OR 408 | YES (idempotent ops only) | UI shows "operation took too long" |
| `RateLimitExceededError` | `RATE_LIMITED` | 429 + Retry-After header | YES (after Retry-After) | UI shows "too many requests" |
| `BodyTooLargeError` | `PAYLOAD_TOO_LARGE` | 413 | NO | UI shows "file too large; use streaming" |
| `JsonPathologyError` | `MALFORMED_REQUEST` | 400 | NO | UI shows "request malformed" |
| `EpochMismatchError` (cross-process events) | `EPOCH_MISMATCH` | (SSE event, not HTTP error) | N/A | Client triggers full_resync |
| `CertificateMismatchError` (client-side) | `CERT_MISMATCH` | (SSL error, not HTTP) | NO (fail-closed) | UI shows "server cert changed; verify trust" |
| `CommunicationUnavailableError` (client-side) | `COMM_UNAVAILABLE` | (network error, not HTTP) | YES (after backoff) | UI shows "server unreachable" |
| `ServerStartingError` (readiness-gate rejection during startup, per §23.11) | `SERVER_STARTING` | 503 | YES (Retry-After=5s default, Configuration-tunable) | UI shows "server starting; please retry shortly" |
| `ServerStoppingError` (readiness-gate rejection during shutdown, per §23.11) | `SERVER_STOPPING` | 503 | YES (Retry-After=30s default; client should reconnect after restart) | UI shows "server is shutting down" |
| `ServerInitError` (R6-13 init_error active; readiness-gate rejection due to initialization failure, per §23.11) | `SERVER_NOT_READY` | 503 | YES (Retry-After=30s default; operator restart required) | UI shows "server not ready; please contact support" |
| Unknown / unclassified | `INTERNAL_ERROR` | 500 + correlation_id | NO | UI shows "internal error; contact support with correlation_id" |

### 20.2 Error response shape (per §8.4)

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

### 20.3 No raw internal traceback exposed

Per Batch 05 / Snake.md 3.5 (preserved):
- Whitelist allowed exception classes (`DatabaseError`, `OptimisticLockError`, `RecordDeletedError`, `ImportValidationError`, `RPCError`, `PermissionError`, `AuthenticationError`, plus new typed Service errors).
- Unknown exception ⇒ generic `RuntimeError` + correlation_id.
- Server traceback logged ONLY in server logs (with correlation_id for cross-reference).
- Wire response: only `code` + `message` + `correlation_id` + safe `details`.

### 20.4 Generic 401 / 403 / 404

- 401: token invalid OR missing OR expired ⇒ generic message (preserved SRV-11 — no info leak).
- 403: authz denied ⇒ generic "no permission" (no resource enumeration).
- 404: resource not found ⇒ generic (no auth status leak).

### 20.5 Retry-After header

- 429 (rate limit): `Retry-After: <seconds>` based on bucket reset.
- 503 (service unavailable): `Retry-After: <seconds>` per breaker cooldown OR exponential backoff.
- 503 (transient DB): `Retry-After: 2` (preserved current behavior).
- Honored by client per Reliability `COMMUNICATION_REQUEST_RETRY` policy (preserved Batch 06 / Snake.md 3.12 — only upward).

### 20.6 Acceptance for error mapping

- [ ] **Test**: each row in §20.1 table has integration test verifying mapping.
- [ ] **Test**: server traceback NEVER appears in wire response body.
- [ ] **Test**: correlation_id appears in both server log AND client error response.
- [ ] **Test**: 429 / 503 include Retry-After header.
- [ ] **Test**: client honors Retry-After upward only (preserved).
- [ ] **Static check**: zero `traceback.format_exc()` in error response builders.

---

## 21. Client Connection / Offline Behavior

### 21.1 Server unavailable

- HTTP request fails with connection error / timeout.
- Reliability `COMMUNICATION_REQUEST_RETRY` retries with backoff.
- After exhaustion: `CommunicationUnavailableError` typed.
- Client publishes `RPC_DISABLED` event ⇒ UI shows "server unreachable" indicator.
- Event stream loop pauses (preserved R9-2 RPC_DISABLED/ENABLED semantics).

### 21.2 Token expired

- Server returns 401.
- Client raises `AuthenticationError` immediately (no retry — preserved Batch 06 / Snake.md 3.11).
- Event stream loop stops (preserved Batch 06 / Snake.md 3.13).
- UI prompts re-auth (re-pair OR re-enter token).

### 21.3 Cert mismatch

- TLS handshake fails with `SSLError` (preserved error.md #34 / C1).
- Body NEVER sent.
- Client raises `CertificateMismatchError` typed.
- UI shows "server cert changed; verify trust before continuing".
- NO silent fallback to insecure mode (preserved fail-closed).

### 21.4 Network timeout

- Read timeout per `RPC_DEFAULT_TIMEOUT` OR `LONG_TIMEOUTS` (preserved current).
- Connect timeout: 5s (per §18.4).
- Reliability retries idempotent operations.
- Non-idempotent: classify per F-007 pre-send vs post-send (preserved).

### 21.5 LAN discovery failure

Per §22:
- Discovery probe times out OR no response.
- UI offers manual URL entry.
- No automatic fallback to insecure / unencrypted endpoint.

### 21.6 Reconnect strategy

- `COMMUNICATION_REQUEST_RETRY` for HTTP requests.
- SSE built-in reconnect with `Last-Event-Id`.
- Long-poll legacy: explicit retry per change_listener current behavior.

### 21.7 Offline mode (if any)

**Decision (final, first-implementation)**: NO offline mode.
- All mutations require server.
- Reads cached briefly via UI but invalidated on reconnect.
- UI shows degraded read-only state when disconnected.

**Rationale**:
- Offline write queue + conflict resolution = significant complexity.
- Multi-client environment makes offline writes risky (stale baselines, conflicting edits).
- Out-of-scope for first implementation per §28.6 closed first-implementation decision.

### 21.8 Read-only degraded mode

- When `RPC_DISABLED` published: UI may show last-known data as read-only.
- All mutation buttons disabled.
- UI shows clear "offline / read-only" indicator.
- On reconnect: UI invalidates caches via `cache.invalidation_requested` event (or full_resync).

### 21.9 UI status event

- `RPC_DISABLED` published when communication degraded (preserved name).
- `RPC_ENABLED` published when restored.
- UI subscribes via injected EventSubscriber.

### 21.10 Retry / backoff

Per Reliability primitive consumption (§18). NO ad-hoc retries in Communication client.

### 21.11 Cache policy

- UI may cache responses briefly for performance.
- Cache invalidated on `cache.invalidation_requested` event (per Configuration future §22).
- Cache invalidated on `cases.added` / `cases.updated` / `cases.soft_deleted` / `cases.restored` events.
- Cache invalidated on full_resync.

### 21.12 Decision (final)

- ✅ NO offline writes initially.
- ✅ Fail-closed for mutations when disconnected.
- ✅ Read-only degraded UI mode acceptable.
- ✅ Cache invalidation event-driven.

### 21.13 Acceptance for client connection / offline

- [ ] **Test**: server unreachable → 3 retry attempts → CommunicationUnavailableError → `RPC_DISABLED` event.
- [ ] **Test**: token expired → AuthenticationError → no retry → event stream stops.
- [ ] **Test**: cert mismatch → SSLError → fail-closed → no body sent.
- [ ] **Test**: read timeout on idempotent request → retry; on non-idempotent → propagate.
- [ ] **Test**: reconnect → `RPC_ENABLED` event → caches invalidated.
- [ ] **Test**: mutation while disconnected → fail-closed (no offline queue).

---

## 22. LAN Discovery / Pairing / Setup

### 22.1 LAN discovery decision

**Retained**: UDP broadcast on port 8766 (preserved current).

**Rationale**:
- First-run zero-config experience.
- LAN-only (no internet dependency).
- Battle-tested (current implementation works).

### 22.2 Discovery protocol preserved

- UDP port 8766.
- Magic byte filter (preserved).
- SRV-04 per-source rate limit (1 RPS / 3 RPS burst, preserved).
- SRV-13 SO_EXCLUSIVEADDRUSE (preserved).
- F-012 `(host, port, sender_ip)` dedup (preserved).
- Token NEVER in discovery channel (preserved).
- Multi-interface arming preserved.

### 22.3 Pairing / invite retained

**Retained**: pairing URI codec (`tradem://v1/?...`).

**4-layer protection preserved**: CRC32 + HMAC + Expiry + Rate-limit.

**F-25 HMAC deprecation window preserved** (cutover 2026-05-01).

**INV-01 30/60s decode rate limit preserved**.

**SRV-14 check_dns default False preserved**.

**Distinct exception types preserved**: InviteError, InviteExpiredError, InviteRateLimitError.

### 22.4 Server URL config

- Discovered URL stored in client's app_config (per Configuration future).
- Manual URL entry as fallback when discovery fails.

### 22.5 Manual URL entry

- UI provides "enter server URL" form when discovery fails.
- URL validated (scheme + host + port).
- TLS pinning still required.

### 22.6 Cert fingerprint verification

- Pairing URI includes server cert fingerprint.
- Client stores fingerprint in app_config.
- Subsequent connections pin against stored fingerprint.

### 22.7 First-run relationship

Per UI/future + Lifecycle/future:
- First-run wizard offers "discover server" or "enter manually" or "create local server".
- Pairing flow: scan invite QR / URI ⇒ verify ⇒ store token + fingerprint ⇒ test connection.

### 22.8 QR / token invite

Already supported via `tradem://...` URI (can be encoded as QR). UI/future decides QR rendering.

### 22.9 Deprecation of unsafe setup paths

- F-25 HMAC deprecation window preserved.
- Plaintext HTTP refused on non-loopback (preserved F-26).
- Token NEVER in URL parameters (preserved §19.18).

### 22.10 Cross-platform considerations

- Current: Windows-only (server_setup uses Windows-specific firewall/share commands).
- Future: cross-platform support is out of scope for first implementation and tracked by §28.11.

### 22.11 Ownership separation

| Concern | Owner |
|---------|-------|
| Stored config + secrets | Configuration future (ConfigStore + SecretProvider) |
| Pairing transport / protocol (URI codec, HMAC verification, rate-limit) | Communication |
| LAN discovery transport (UDP socket, broadcast/listen) | Communication |
| Wizard presentation (UI flow, QR display, error messages) | UI/future |
| When setup runs (boot ordering, first-run detection) | Lifecycle/future |
| TLS cert generation | Communication (consumes Configuration paths) |
| Cert fingerprint storage | Configuration (via app_config) |

### 22.12 Acceptance for LAN discovery / pairing

- [ ] **Test**: UDP broadcast on port 8766 returns server announce within 1s on LAN.
- [ ] **Test**: SRV-04 rate limit prevents > 3 RPS bursts (preserved).
- [ ] **Test**: invite URI decode + verify + rate-limit (preserved 4-layer).
- [ ] **Test**: F-25 HMAC enforced after cutover date.
- [ ] **Test**: token NEVER in discovery channel (static check on broadcast payload).
- [ ] **Test**: manual URL entry fallback works when discovery fails.

---

## 23. Health / Watchdog / Diagnostics Boundary

### 23.1 Health endpoint contract (canonicalized by §23.12 — Batch 19C)

Three endpoints — auth tiers + body shapes per the §23.12 canonical matrix:

```
GET /health/live         (PUBLIC-MINIMAL; closed-shape body, NO sensitive fields)
Returns:
  200 OK { "status": "alive" }
  503 Service Unavailable { "status": "not_alive" }   # set only by liveness signal, never includes init_error reason

GET /health/ready        (PUBLIC-MINIMAL; closed-shape body, NO sensitive fields)
Returns:
  200 OK { "status": "ready" }
  503 Service Unavailable { "status": "not_ready" }   # NO init_error reason in body

GET /health              (BEARER required — HEALTH-INV-03 / F-010 preserved per §23.12)
Returns:
  200 OK    { "status": "ok"\|"degraded", "uptime_seconds": N, "version": "x.y.z", "dependencies": {...}, "init_error": null\|"<reason>" }
  503 Service Unavailable { "status": "degraded"\|"unhealthy"\|"starting"\|"stopping", "init_error": "<reason>", ... }
```

Preserves R6-13 (DB init error visibility — 503 path on `/health` rich body) + F-010 (no info leak via unauthenticated probes — closed minimal-body shape on `/health/live` + `/health/ready`).

### 23.2 Readiness vs liveness (canonicalized by §23.12 — Batch 19C)

The split is **mandatory**, not optional:

- **Liveness probe** (`/health/live`): process is alive — answers "should the orchestrator restart me?". **PUBLIC-MINIMAL** body. No sensitive info. Orchestrator-driven.
- **Readiness probe** (`/health/ready`): process is ready to serve traffic — answers "should the load balancer route to me?". **PUBLIC-MINIMAL** body. No init_error reason. Orchestrator/LB-driven.
- **Health detailed** (`/health`): rich operator-visible body — version + uptime + per-dependency status + init_error reason when set. **BEARER required** (HEALTH-INV-03 / F-010). Operator + UI use.

This satisfies F-010's intent (no info leak via unauth) while satisfying watchdog probe needs — the public probes intentionally carry no sensitive info, so there is nothing to leak. See §23.12.4 rationale.

### 23.3 DB health degraded signal

Per Manifest §4.13 + §5 cross-layer invariants:
- Database publishes `db.health_degraded` event when disk threshold crossed (preserved error.md #28).
- Communication SSE adapter forwards to clients.
- UI subscribes for status indicator.

### 23.4 Server watchdog role

Per current `utils/server_watchdog.py`:
- Client-side periodic ping to server `/health`.
- 2-failure threshold + 30s poll + 5s probe (preserved).
- WDG-01 slow-response WARNING preserved.
- F-11 + R9-2 version mismatch dispatch flip preserved.
- Batch 06 / Snake.md 3.14 transition ordering preserved.

Watchdog is part of Communication client.

### 23.5 Communication health vs Services health

- **Communication health**: transport reachable, auth working, TLS valid.
- **Services health**: scheduler running, jobs not stuck, dead-letter not overflowing, etc.
- Separate observability — Communication exposes transport status; Services exposes job status.

### 23.6 Metrics exposure boundary (canonicalized by §23.12 — Batch 19C)

Per Manifest §4.13:
- **Communication** owns HTTP route + auth + transport mechanics.
- **Logging & Diagnostics** owns payload schema + metrics semantics + redaction policy.
- **Lifecycle** may own readiness/liveness during boot/shutdown.

Communication endpoint:
```
GET /api/v1/diagnostics
Auth: BEARER-ADMIN (per §23.12 + Logging blueprint §25.3)
Returns: structured payload (Logging primitive provides schema)
```

Communication endpoint:
```
GET /api/v1/metrics
Auth: BEARER required (METR-INV-05 / F-010 preserved — per §23.12 + Logging architecture §3.1.4 line 269 + Logging blueprint §25.3)
Returns: Prometheus-style gauges (Logging primitive provides schema; OpenMetrics format per METR-INV-04)
```

> **Batch 19C reconciliation note (FC-0004)**: the earlier "Auth: optional (configurable)" wording on `/api/v1/metrics` is RETIRED. METR-INV-05 is a preserved invariant from the current code; it is non-negotiable. Configuration controls whether the endpoint is exposed at all (`endpoint.metrics.enabled`) and whether scrape is allowed during STARTING (`endpoint.metrics.during_starting`), but it does NOT relax the BEARER tier. See §23.12.5.

### 23.7 Diagnostics redaction

Per Manifest §5 PII redaction + Logging primitive scrub:
- Diagnostic payload redacted before serialization.
- Communication does NOT implement scrubbing — relies on Logging contract.

### 23.8 Logging ownership

Per process rule §16 + Manifest §4.13:
- Logging owns log line formatting, sinks, diagnostic payload schema, metrics semantics.
- Communication transports; Logging interprets.
- Communication does NOT design Logging internals here.

### 23.9 Client-visible status

- Health endpoint accessible to authenticated clients.
- UI displays server status indicator based on health responses + Communication status events.

### 23.10 Acceptance for health / diagnostics

> **Cross-reference**: §23.12.8 is the canonical acceptance list for endpoint auth + body redaction matrix. The tests below cover health-specific behaviors that pair with §23.12.8.

- [ ] **Test**: GET `/health/live` (PUBLIC-MINIMAL) returns 200 `{"status": "alive"}` when process alive; closed-key body (§23.12.2 schema check).
- [ ] **Test**: GET `/health/ready` (PUBLIC-MINIMAL) returns 200 `{"status": "ready"}` when ready; 503 `{"status": "not_ready"}` when not — no `init_error` reason in body.
- [ ] **Test**: GET `/health` (BEARER) without `Authorization` → 401 (HEALTH-INV-03 / F-010 preserved).
- [ ] **Test**: GET `/health` (BEARER) with valid token returns 200 with HEALTH-DETAILED body when ready.
- [ ] **Test**: GET `/health` (BEARER) returns 503 when DB init failed; rich body includes `init_error` reason (R6-13 preserved on the bearer-gated rich endpoint, NOT on public probes).
- [ ] **Test**: GET `/api/v1/diagnostics` requires BEARER-ADMIN per §23.12.
- [ ] **Test**: diagnostic payload PII-redacted (Logging primitive scrub applied).
- [ ] **Test**: server_watchdog detects 2 consecutive failures (probing `/health/live` PUBLIC-MINIMAL — no credentials needed) → flips dispatch state → publishes RPC_DISABLED.
- [ ] **Static check**: zero diagnostic payload schema definitions in Communication (Logging owns).
- [ ] **Static check**: PUBLIC-MINIMAL endpoint bodies are enumerated against a closed key allow-list (per §23.12.7 forbid).

### 23.11 Readiness gate contract (RCG-003 / F-011 reconciliation; canonical per Lifecycle Architecture §21.3.1)

> **Architecture acknowledgment**: this section formally declares Communication's acceptance of the readiness-gate contract that Lifecycle Architecture §21.3.1 mandates. The audit (RCG-003 / F-011) flagged that Lifecycle issued a directive that Communication future did not document; this section closes that gap by declaring Communication's route-handler enforcement contract explicitly.

#### 23.11.1 Ownership split

| Concern | Owner | Notes |
|---------|-------|-------|
| Readiness state transition (STARTING / READY / STOPPING) | **Lifecycle** | Per Lifecycle Architecture §21.3 + §21.9. Communication does NOT compute readiness. |
| Readiness state source of truth | **Lifecycle** (`LifecycleHandle.readiness` / `ReadinessGate`) + Logging-owned `HealthAssessor` (atomic snapshot per F-044) | Single source. Communication does NOT maintain its own readiness flag. |
| Route-handler enforcement of readiness gate | **Communication** | Every protected route consults the gate before proceeding to auth / business flow. |
| 503 wire-error envelope shape | **Communication** (per §20 error envelope) consuming Lifecycle's canonical codes (per Lifecycle Architecture §21.3.1) | Single envelope; canonical codes `SERVER_STARTING` / `SERVER_STOPPING` / `SERVER_NOT_READY`. |
| `/health`, `/ready`, `/metrics`, `/diagnostic` endpoint exposure | **Communication** (HTTP routes + auth) consuming **Logging** payload (per Manifest §4.13) | Allowed during STARTING per the closed list below. |
| Logging the rejection | **Logging** subscriber for `lifecycle.readiness_gate.rejected` event (per Cross-Cutting Architecture §6.6 + Lifecycle Blueprint §10.9) | Communication route handler emits the event via `EventPublisher`; Logging subscribes. |

#### 23.11.2 Source of readiness truth (single source)

Communication route handlers obtain readiness state via injected `ReadinessGateView` Protocol owned by Lifecycle (per Lifecycle Blueprint §10.5):

```
class ReadinessGateView(Protocol):
    def is_ready(self) -> bool: ...
    def current_state(self) -> ReadinessState: ...   # STARTING | READY | STOPPING | (FAILED if applicable)
```

Forbidden:
- ❌ Communication route handlers reading `LifecycleHandle` internals directly.
- ❌ Communication maintaining a parallel `bool _is_ready` flag.
- ❌ Communication subscribing to lifecycle phase events to compute its own readiness state.

#### 23.11.3 Allowed during STARTING (closed list)

| Endpoint | Allowed | Notes |
|----------|---------|-------|
| `GET /health/live` | ✅ Yes | **PUBLIC-MINIMAL** body per §23.12; orchestrator probes; no init_error reason in body. |
| `GET /health/ready` | ✅ Yes | **PUBLIC-MINIMAL** body per §23.12; returns `{"status": "not_ready"}` during STARTING; no init_error reason in body. |
| `GET /health` (combined detailed) | ✅ Yes | **BEARER** required per §23.12 / HEALTH-INV-03 / F-010; rich body MAY include init_error reason for operator visibility. |
| `GET /api/v1/metrics` | ⚠ Conditional | **BEARER** required per §23.12 / METR-INV-05; additionally gated by Configuration `endpoint.metrics.during_starting=true`. |
| `GET /api/v1/diagnostics` | ⚠ Conditional | **BEARER-ADMIN** per §23.12; additionally gated by Configuration `endpoint.diagnostic.during_starting=true`. |

These five endpoints are the **only** routes allowed to execute their handler bodies before readiness is true. They MUST NOT call any business / mutating Application Service path; they read only from Logging-owned `HealthAssessor` payload builders + `InitState`. The `init_error` reason is exposed only on the **bearer-gated** `/health` (combined detailed) endpoint — never on the public minimal probes (`/health/live` / `/health/ready`), which carry no sensitive fields per §23.12.2 MINIMAL-STATUS body tier.

#### 23.11.4 Not allowed during STARTING (closed list — return 503)

The following endpoint families MUST return `503 SERVER_STARTING` while readiness is false due to startup. Each is a protected business / mutating / Application-Service-dependent endpoint:

| Endpoint family | Reason gated |
|-----------------|--------------|
| `POST /api/v1/cases` (create) | Mutating Application Service |
| `PATCH /api/v1/cases/{id}` (update) | Mutating |
| `DELETE /api/v1/cases/{id}` (soft delete) | Mutating |
| `POST /api/v1/cases/{id}/restore` | Mutating |
| `GET /api/v1/cases` / `search` (list / read) | Depends on Application Services + DB readiness |
| `POST /api/v1/import/analyze` | Depends on Application Services + Database readiness |
| `POST /api/v1/import/commit` | Mutating + long-running job |
| `POST /api/v1/export/excel` / `/ical` | Depends on Application Services |
| `POST /api/v1/cycle/run` (manual notification cycle) | Mutating + scheduler readiness |
| `POST /api/v1/jobs/{id}/cancel` | Depends on WorkerPool readiness |
| `GET /api/v1/jobs/{id}` (job status) | Depends on JobStatusService readiness |
| `POST /api/v1/files/upload` | Depends on UploadStagingService readiness |
| `GET /api/v1/files/{case_id}/{filename}` | Depends on FileService readiness |
| `GET /api/v1/export/{export_id}/download` | Depends on ExportApplicationService readiness |
| `GET /api/v1/history` (audit list) | Depends on HistoryQueryService readiness |
| `POST /api/v1/statuses` / `DELETE /api/v1/statuses/{id}` | Mutating |
| `PATCH /api/v1/settings` (admin settings update) | Mutating + admin |
| `POST /api/v1/dead_letter/{id}/retry` | Mutating + admin |
| `POST /api/v1/pair` (pairing) | Depends on Communication pairing module readiness |
| **SSE `/events`** (event stream subscribe) | Depends on Eventing primitive (Phase 4) + Application Services (Phase 6); subscriptions accepted only after readiness true. **No partial-state stream is exposed before readiness.** |
| **Legacy `/rpc`** (compatibility shim per §24.x of Lifecycle / §28 of this blueprint) | Returns 503 if init_error set (R6-13) **AND** 503 SERVER_STARTING before readiness — `/rpc` MUST NOT bypass the gate. |
| **Legacy `/changes`** (compatibility long-poll fallback) | Rejected with 503 SERVER_STARTING before readiness; protected change_log read state is not exposed before readiness. |

If a future endpoint is added that is intentionally allowed during STARTING (e.g., a new diagnostic-only read), it MUST be added to §23.11.3 explicitly, gated by Configuration, and auth-gated.

#### 23.11.5 HTTP behaviour and canonical wire codes

When readiness is false **due to startup** (Lifecycle phases 0..8 before Phase 9 readiness=true):

```
HTTP/1.1 503 Service Unavailable
Content-Type: application/json
Retry-After: 5

{
  "error": {
    "code": "SERVER_STARTING",
    "message": "Server is starting; please retry shortly.",
    "diagnostic_id": "<12-hex-from-Logging>",
    "retry_after_seconds": 5,
    "correlation_id": "<request correlation id>"
  }
}
```

When readiness is false **due to shutdown** (Lifecycle has begun teardown):

```
HTTP/1.1 503 Service Unavailable
Content-Type: application/json
Retry-After: 30

{
  "error": {
    "code": "SERVER_STOPPING",
    "message": "Server is shutting down; please retry against another instance or after restart.",
    "diagnostic_id": "<12-hex-from-Logging>",
    "retry_after_seconds": 30,
    "correlation_id": "<request correlation id>"
  }
}
```

When readiness is false **due to initialization failure** (Lifecycle Phase 5 DB init failed; `InitState` set per F-044 / R6-13):

```
HTTP/1.1 503 Service Unavailable
Content-Type: application/json
Retry-After: 30

{
  "error": {
    "code": "SERVER_NOT_READY",
    "message": "Server is not ready. Please retry after restart.",
    "diagnostic_id": "<12-hex-from-Logging>",
    "retry_after_seconds": 30,
    "correlation_id": "<request correlation id>"
  }
}
```

**Canonical wire codes (closed list)**:
- `SERVER_STARTING` — readiness=false due to startup phase progression (transient — will become true).
- `SERVER_STOPPING` — readiness=false due to shutdown beginning (terminal for this process).
- `SERVER_NOT_READY` — readiness=false due to init_error / unrecoverable initialization failure (preserves R6-13). Existing earlier draft `ServerInitError → SERVER_NOT_READY` (per §20.1 + Blueprint §21.1) maps onto this code; the gate now distinguishes STARTING vs NOT_READY by reason.

`Retry-After` rule:
- **Required** for `SERVER_STARTING` (default 5 s, Configuration-tunable).
- **Required** for `SERVER_STOPPING` (default 30 s — wait for restart).
- **Required** for `SERVER_NOT_READY` (default 30 s — operator restart needed).

`diagnostic_id` rule: required on every readiness-rejection 503 envelope (sourced from Logging's `DiagnosticIdGenerator` per Logging future §15.10).

#### 23.11.6 Init-error reason isolation

Per Lifecycle Architecture §21.3.1 + Logging future §13.7 (R6-13 preserved):
- `/health` and `/ready` MAY include the `init_error` reason in the body (operator visibility).
- **Every other endpoint** (protected business + SSE `/events` + legacy `/rpc` + legacy `/changes` + diagnostic / metrics conditional endpoints) MUST NOT include `init_error` reason in the body. The protected-endpoint 503 body contains only the canonical `error.code` + safe message + `diagnostic_id` + `retry_after_seconds` + `correlation_id`.

#### 23.11.7 SSE `/events` behaviour

- **Before readiness true**: subscribe attempts return `503 SERVER_STARTING` with the canonical envelope; no SSE stream opens; no partial-state events are emitted.
- **During shutdown** (readiness flipped to STOPPING): new subscribe attempts return `503 SERVER_STOPPING`. Existing open streams emit a final typed `lifecycle.shutdown.started` event to subscribers and close gracefully (per Lifecycle Architecture §21.9 + Cross-Cutting Architecture §6.6 lifecycle.* events). No partial-state event is dropped silently — close-with-event is preferred over abrupt drop.
- **Init-error after readiness lost**: existing streams close with `lifecycle.startup_failed` event then close.

#### 23.11.8 Legacy `/rpc` behaviour

- Legacy `/rpc` is the compatibility shim retired per §28 (this blueprint) + Lifecycle Architecture §24.x. While the shim exists, it is **subject to the same readiness gate** as `/api/v1/*` business endpoints.
- Before readiness true: `/rpc` returns the canonical 503 envelope. The legacy `/rpc` response uses the same envelope shape so existing legacy clients receive the canonical wire code.
- `_RemoteModule` proxy bypass is forbidden (per Lifecycle Architecture §24.x removal gate).

#### 23.11.9 Legacy `/changes` behaviour

- Legacy `/changes` is the compatibility long-poll fallback retired per §28. While present, it is **subject to the same readiness gate**.
- Before readiness true: `/changes` returns the canonical 503 envelope. No partial epoch / change-log state is exposed before readiness.
- After readiness true: `/changes` proceeds to its normal long-poll behaviour. Cross-process events flow via SSE `/events` per §14.

#### 23.11.10 Forbidden in readiness gating

- ❌ Communication route handlers maintaining their own readiness flag.
- ❌ Mutating endpoint proceeding before Phase 9 readiness=true.
- ❌ SSE stream accepting subscriptions before readiness true.
- ❌ Legacy `/rpc` or `/changes` bypassing the gate.
- ❌ 503 readiness-rejection response leaking `init_error` reason on non-`/health` (bearer-gated combined detailed) endpoints. The public minimal probes (`/health/live` + `/health/ready`) MUST NOT include `init_error` reason in their body either — only the bearer-gated `/health` rich body may, per §23.12.2 / §23.12.3.
- ❌ 503 readiness-rejection response without `Retry-After` header.
- ❌ 503 readiness-rejection response without canonical `error.code` (`SERVER_STARTING` / `SERVER_STOPPING` / `SERVER_NOT_READY`).
- ❌ 503 readiness-rejection response with a non-canonical wire code (e.g., `NOT_READY` raw — must be one of the three canonical codes).
- ❌ Communication computing readiness from lifecycle phase events directly instead of consuming `ReadinessGateView`.

#### 23.11.11 Acceptance for readiness gate

- [ ] **Test**: protected endpoint (e.g., `POST /api/v1/cases`) before readiness true → 503 with canonical envelope (`code='SERVER_STARTING'` + `Retry-After` + `diagnostic_id`).
- [ ] **Test**: SSE `/events` subscribe before readiness true → 503 SERVER_STARTING; no stream opened.
- [ ] **Test**: legacy `/rpc` request before readiness true → 503 SERVER_STARTING.
- [ ] **Test**: legacy `/changes` request before readiness true → 503 SERVER_STARTING.
- [ ] **Test**: `/health/live` + `/health/ready` (PUBLIC-MINIMAL) + `/health` (BEARER detailed) accessible during STARTING per §23.12; `/metrics` (BEARER) + `/diagnostics` (BEARER-ADMIN) only when Configuration flag enabled per §23.11.3.
- [ ] **Test**: 503 readiness-rejection on protected endpoint does NOT include `init_error` reason in body. The public minimal probes (`/health/live` / `/health/ready`) MUST NOT include `init_error` either — only the bearer-gated `/health` rich body may (per §23.12.2 / §23.12.3).
- [ ] **Test**: shutdown begins → readiness flips to STOPPING **before** teardown of protected components → new protected requests receive 503 SERVER_STOPPING.
- [ ] **Test**: existing SSE stream receives final `lifecycle.shutdown.started` event then closes (no abrupt drop).
- [ ] **Test**: after readiness true, same protected endpoint proceeds to auth + business flow normally.
- [ ] **Static check**: every protected route handler consults `ReadinessGateView` (CI grep on route registration table).
- [ ] **Static check**: zero `bool _is_ready` / `self._ready_flag` / equivalent independent readiness state in Communication code (CI grep + AST).
- [ ] **Static check**: every readiness-rejection envelope construction in Communication uses one of the three canonical codes (`SERVER_STARTING` / `SERVER_STOPPING` / `SERVER_NOT_READY`).

### 23.12 Canonical Endpoint Access Matrix (Batch 19C — FC-0004 reconciliation)

> **Authored by Batch 19C (FC-0004 reconciliation).** This is **THE** source of truth for per-endpoint authentication tier, response-body redaction tier, rate-limit bucket, and STARTING-phase availability. All earlier per-section endpoint declarations (§13.5, §23.1, §23.6, §23.11.3, blueprint §8.1, §24.6) reconcile to this matrix. Logging architecture invariants HEALTH-INV-03 (F-010) + METR-INV-05 + Logging blueprint §13.7 + §25.3 cross-reference this matrix.

#### 23.12.1 Authentication tiers (closed list)

| Tier | Wire requirement | When used |
|------|-------------------|-----------|
| **PUBLIC-MINIMAL** | No `Authorization` header required | Reserved for endpoints whose response body **MUST NOT** contain version, init_error reason, dependency status, build metadata, or any operationally-sensitive field. Bodies are restricted to a closed minimal-status shape (see §23.12.3 below). |
| **PUBLIC-FEATURE** | No `Authorization` header required | Reserved for `/api/v1/capabilities` only — feature-flag negotiation per §22.6. Body contains only an opt-in capability list; never version / init_error / dep status. |
| **BEARER** | Valid bearer token in `Authorization: Bearer <token>` header (per §11) | Standard authenticated-user tier. Required for every endpoint that exposes version, init_error reason, dependency status, business data, or metrics. Preserves F-010 (`/health` rich body) + METR-INV-05 (`/metrics`). |
| **BEARER-ADMIN** | Valid bearer token + identity in admin scope (per §11) | Reserved for diagnostic / mutating-admin endpoints. Required for `/api/v1/diagnostics`, `/api/v1/dead-letter`, settings update, etc. |
| **BEARER-OWNER** | Valid bearer token + resource-owner authorization (per §11) | Reserved for resource-scoped reads/writes (per-job, per-export, per-case attachment). |

**No "auth-optional" / "auth-configurable" tier exists.** Every endpoint chooses one of the five tiers above. If an endpoint is sometimes public and sometimes authenticated, it MUST be split into separate routes per tier (the public/private split).

#### 23.12.2 Response-body redaction tiers

| Tier | What the body may contain | What the body MUST NOT contain |
|------|---------------------------|---------------------------------|
| **MINIMAL-STATUS** | Closed shape `{"status": "alive"\|"ready"\|"not_ready"\|"degraded"}`. May include a server-monotonic `served_at` epoch ms for clock-skew detection by orchestrators. | Version, build, init_error reason, dependency names, dependency status detail, metrics, host, OS, port, uptime, scheduler state, breaker state — anything operationally-sensitive. |
| **CAPABILITY-LIST** | Closed shape `CapabilitiesResponse` per §22.6 — feature flags only. | Same exclusions as MINIMAL-STATUS. |
| **HEALTH-DETAILED** | Rich body: version + uptime + status taxonomy (OK/DEGRADED/UNHEALTHY/STARTING/STOPPING) + per-dependency check results + init_error reason (when set). Defined by Logging-owned `HealthAssessor` payload. | Per-request user data; secrets; full stack traces. |
| **METRICS-OPENMETRICS** | OpenMetrics text per METR-INV-04 (`# HELP` / `# TYPE` / gauge / value). 9 closed-list gauges per Logging architecture §3.1.4 + METR-INV-02. | New metrics outside the closed registry; high-cardinality labels; raw user identifiers. |
| **DIAGNOSTIC-REDACTED** | Diagnostic snapshot per Logging-owned `DiagnosticPayloadBuilder`. Already redacted via Logging's Redactor primitive (DIAG-INV-03). | Anything failing Logging Redactor's checks. |
| **BUSINESS** | Per-endpoint typed Pydantic schema (cases, imports, exports, etc.). | Out-of-scope business data; secrets. |

#### 23.12.3 Per-endpoint authentication + body matrix (canonical)

| Endpoint | HTTP method + path | Auth tier | Body tier | Rate-limit bucket | STARTING phase | Owner of route + auth | Owner of body |
|----------|---------------------|-----------|-----------|-------------------|----------------|------------------------|----------------|
| **Liveness probe** | `GET /health/live` | **PUBLIC-MINIMAL** | MINIMAL-STATUS | `health.live` (10 RPS / IP) | ✅ Allowed | Communication | Communication (closed body shape) |
| **Readiness probe** | `GET /health/ready` | **PUBLIC-MINIMAL** | MINIMAL-STATUS (`{"status": "ready"\|"not_ready"}`) | `health.ready` (10 RPS / IP) | ✅ Allowed (returns `not_ready`) | Communication | Communication (closed body shape) |
| **Health detailed** | `GET /health` | **BEARER** (HEALTH-INV-03 / F-010) | HEALTH-DETAILED | `health.detail` (1 RPS / token) | ✅ Allowed (operator visibility for init_error reason) | Communication | Logging (`HealthAssessor`) |
| **Metrics scrape** | `GET /api/v1/metrics` | **BEARER** (METR-INV-05 / F-010) | METRICS-OPENMETRICS | `metrics.scrape` (1 RPS / token) | ⚠ Conditional — only if Configuration `endpoint.metrics.during_starting=true` | Communication | Logging (`MetricsRenderer`) |
| **Diagnostic snapshot** | `GET /api/v1/diagnostics` | **BEARER-ADMIN** | DIAGNOSTIC-REDACTED | `diagnostics.snapshot` (1 RPS / token) | ⚠ Conditional — only if Configuration `endpoint.diagnostic.during_starting=true` | Communication | Logging (`DiagnosticPayloadBuilder`) |
| **Diagnostic bundle** | `POST /api/v1/diagnostics/bundle` | **BEARER-ADMIN** | DIAGNOSTIC-REDACTED (zipped) | `diagnostics.bundle` (1 RPS / token) | ❌ Not allowed (gate) | Communication | Logging (`BundleBuilder`) |
| **Capabilities** | `GET /api/v1/capabilities` | **PUBLIC-FEATURE** | CAPABILITY-LIST | `capabilities` (5 RPS / IP) | ✅ Allowed | Communication | Communication (per §22.6) |
| **Auth — pair** | `POST /api/v1/auth/pair` | PUBLIC-FEATURE (per §22 LAN pairing) — rate-limited per SRV-04 (3 RPS) | BUSINESS | `auth.pair` (3 RPS / IP per SRV-04) | ❌ Not allowed (gate) | Communication + Configuration | Configuration |
| **Auth — rotate token** | `POST /api/v1/auth/rotate-token` | BEARER-ADMIN | BUSINESS | `auth.rotate` (1 RPS / token) | ❌ Not allowed (gate) | Communication + Configuration | Configuration |
| **All business / mutating endpoints** | `/api/v1/cases/*`, `/import/*`, `/export/*`, `/cycle/*`, `/jobs/*`, `/files/*`, `/settings`, `/dead-letter/*`, etc. | BEARER / BEARER-ADMIN / BEARER-OWNER per §13.5 | BUSINESS | per-endpoint or per-Application-Service bucket | ❌ Not allowed (readiness-gated; see §23.11.4) | Communication | Application Service (Services & Jobs / Database / Configuration / Logging — per §13.5 routing) |
| **SSE event stream** | `GET /api/v1/events` | BEARER (rate-limited) | event stream (typed envelope per Cross-Cutting §5) | `events.sse` (per-token concurrency cap) | ❌ Not allowed (gate) | Communication | Cross-Cutting Eventing |
| **Legacy `/rpc`** | `POST /rpc` | BEARER (per F-024 chain) | LegacyRpcResponse | per-method | ❌ Not allowed (gate) | Communication (compat shim) | Application Services |
| **Legacy `/changes`** | `GET /changes` | BEARER | LegacyChangesResponse | `changes.poll` | ❌ Not allowed (gate) | Communication (compat shim) | Database |

#### 23.12.4 Rationale — why the public/private split for `/health/*`

The current code's F-010 invariant ("bearer required to prevent unauth version + init_error info leak") was authored on a single combined `/health` endpoint. Industry-standard orchestrators (Kubernetes, systemd, supervisord, load balancers) require **unauthenticated** liveness/readiness probes — they cannot present credentials. Two ways to satisfy both:

1. **(Rejected)** Make all health endpoints bearer-required → orchestrators cannot probe → watchdog ineffective.
2. **(Selected)** Split health into:
   - `/health/live` + `/health/ready` → **PUBLIC-MINIMAL** body (closed shape; no version / init_error / dep details). Orchestrators probe; **no info is leaked because the body intentionally contains none**.
   - `/health` (combined detailed) → **BEARER**, rich body (version + init_error reason + dep status). Operator + UI uses; F-010 / HEALTH-INV-03 preserved.

This is the canonical industry pattern (see Kubernetes liveness/readiness probe documentation). It satisfies F-010's intent (no info leak via unauth) while satisfying watchdog probe needs.

#### 23.12.5 Rationale — why `/api/v1/metrics` is BEARER (not "auth-optional")

METR-INV-05 (Logging architecture §3.1.4 line 269; preserved at endpoint contract Logging architecture §25.3 + Logging blueprint §25.3) explicitly requires bearer token for `/metrics` to prevent unauth scans. Earlier wording in this document and the implementation blueprint described `/metrics` as "auth-optional (configurable)"; this is now retired by Batch 19C. The canonical tier is **BEARER**. Configuration may control whether the endpoint is exposed at all (`endpoint.metrics.enabled`) and whether scrape is allowed during STARTING (`endpoint.metrics.during_starting`), but it does NOT relax the BEARER tier.

#### 23.12.6 Cross-references to invariants

| Invariant | Source | Honored by |
|-----------|--------|------------|
| **F-010** (current code) — bearer required for `/health` rich body | Communication current §07 + Logging architecture §3.1.4 | §23.12.3 BEARER tier on `/health` (combined detailed); PUBLIC-MINIMAL probes do not leak info because body is closed-shape minimal |
| **HEALTH-INV-01** atomic init_error read | Logging architecture §3.1.4 line 271 | §23.12.3 — `/health` body provided by Logging's `HealthAssessor`; atomic-read primitive lives in Logging per F-044 |
| **HEALTH-INV-02** init_error 503 on `/rpc` | Logging architecture §3.1.4 line 272 | §23.12.3 — Legacy `/rpc` honors readiness gate + R6-13; init_error path returns 503 |
| **HEALTH-INV-03** auth-gated `/health` (F-010) | Logging architecture §3.1.4 line 273 | §23.12.3 — BEARER tier on `/health` (rich body); split with PUBLIC-MINIMAL probes |
| **METR-INV-04** OpenMetrics format | Logging architecture §3.1.4 line 268 | §23.12.2 METRICS-OPENMETRICS body tier |
| **METR-INV-05** auth-gated `/metrics` | Logging architecture §3.1.4 line 269 | §23.12.3 BEARER tier on `/metrics`; rate-limit bucket on the same endpoint |
| **SRV-04** auth-pair rate limit (3 RPS) | Logging architecture §3.1.4 line 267 | §23.12.3 `auth.pair` bucket (3 RPS / IP) |
| **R6-13** init error visibility on `/rpc` 503 | Communication current §07 | §23.12.3 + §23.11.5 wire codes |
| **F-044** atomic init_error read/write | Logging architecture §13.7 / Communication §13.7 | §23.12.3 — provided by Logging-owned `InitState` adapter |

#### 23.12.7 Forbidden in endpoint access matrix

- ❌ A `PUBLIC-MINIMAL` endpoint whose body contains **anything** beyond the MINIMAL-STATUS closed shape (version, init_error reason, dep status, build, host, OS, port, uptime, scheduler state, breaker state). Static check (CI): a JSON-schema test asserts `/health/live` and `/health/ready` response bodies match a closed allow-list of keys.
- ❌ Reintroducing an "auth-optional" / "auth-configurable" tier (every endpoint chooses one of the 5 closed tiers in §23.12.1).
- ❌ A bearer-gated endpoint serving the public liveness/readiness function (orchestrators can't authenticate; would defeat the probe).
- ❌ Configuration overriding the BEARER tier on `/health` (combined) or `/metrics` (the tier is invariant; only the enable flag is configurable).
- ❌ Logging defining a route or enforcing auth (Logging owns the body, Communication owns the route + auth — Manifest §4.13 split preserved).
- ❌ A new endpoint added without entering it into §23.12.3 with all 7 columns filled (auth tier + body tier + rate-limit bucket + STARTING phase + route owner + body owner).

#### 23.12.8 Acceptance for endpoint access matrix

- [ ] **Test**: `GET /health/live` without `Authorization` → 200 with body `{"status": "alive"}` (or 503 if process is dying); body MUST NOT contain `version` / `init_error` / dep status keys (CI JSON-schema assertion).
- [ ] **Test**: `GET /health/ready` without `Authorization` → 200 `{"status": "ready"}` when ready; 503 `{"status": "not_ready"}` when not (no `init_error` reason in body).
- [ ] **Test**: `GET /health` without `Authorization` → 401 (BEARER required per HEALTH-INV-03 / F-010).
- [ ] **Test**: `GET /health` with valid bearer → 200 with HEALTH-DETAILED body (version + uptime + status taxonomy + per-dep results + init_error reason if set).
- [ ] **Test**: `GET /api/v1/metrics` without `Authorization` → 401 (BEARER required per METR-INV-05). Configuration cannot relax this.
- [ ] **Test**: `GET /api/v1/metrics` with valid bearer → 200 with OpenMetrics text per METR-INV-04.
- [ ] **Test**: `GET /api/v1/diagnostics` without admin scope → 403 (BEARER-ADMIN required).
- [ ] **Test**: `GET /api/v1/capabilities` without `Authorization` → 200 with capability list; body MUST NOT contain version / init_error / dep status.
- [ ] **Test**: rate-limit buckets enforced per §23.12.3 (each bucket independently).
- [ ] **Static check**: every route handler in Communication is registered with one of the 5 auth tiers from §23.12.1 (CI grep on route registration table — no "auth-optional" / "auth-configurable" wording).
- [ ] **Static check**: every PUBLIC-MINIMAL endpoint's response model is enumerated in a closed allow-list of body keys.
- [ ] **Static check**: `/health` (combined) and `/metrics` route handlers invoke the bearer-auth dependency unconditionally (CI grep on FastAPI dependency declarations).

#### 23.12.9 Roadmap note — PUBLIC-MINIMAL must NOT drift into "public rich response"

> **Forward-looking note for the roadmap author and AI rewrite implementer.** This is not an active issue today (the closed-shape body is already specified at §23.12.2 + §23.12.7 + §23.12.8); it is a tripwire to keep in place over time so the public probes never silently widen.

The `PUBLIC-MINIMAL` body tier exists **only** because it carries no operationally-sensitive information. If a future change adds richer fields to `/health/live` or `/health/ready` while keeping the endpoint public, the F-010 / HEALTH-INV-03 information-leak invariant is silently violated — the auth tier label stays "PUBLIC-MINIMAL" but the body is no longer minimal.

The roadmap author / AI implementer MUST keep an enforced, automated guard that **prevents** the following keys from appearing in `/health/live` or `/health/ready` response bodies:

```
version
init_error
dependency details (per-dep names, statuses, latencies, last-check timestamps)
traceback
config info (paths, hosts, ports, role, build metadata)
uptime / boot_time
scheduler state
breaker state
host / OS / process metadata
```

Concretely, the roadmap MUST keep at least these guards intact (they already exist conceptually in §23.12.7 + §23.12.8 — the roadmap MUST schedule them as build-blocking acceptance, not warnings):

1. **JSON-schema closed allow-list** (per §23.12.8 acceptance test): the response model for `HealthLiveResponse` and `HealthReadyResponse` is a Pydantic model with `model_config = ConfigDict(extra='forbid')` + a fixed key set (`{"status"}` plus an optional `served_at` epoch ms for clock-skew detection). Any added field fails the build.
2. **Snapshot test against an explicit golden body** for each public probe (200 + 503 paths) — the test asserts the body is exactly the expected closed-shape JSON, byte-for-byte. Adding a new field changes the snapshot and forces a deliberate review.
3. **AST/grep guard** that fails CI if the public-probe route handlers reference any of the forbidden symbols (`version`, `init_error`, `health_assessor.assess`, `init_state.read`, etc.) — public probes MUST NOT consult the Logging-owned `HealthAssessor` (only the bearer-gated `/health` rich body does).
4. **Code-review gate**: any PR that touches `health_routes.py` or `HealthLiveResponse` / `HealthReadyResponse` Pydantic models requires explicit review against §23.12.2 MINIMAL-STATUS body tier + §23.12.7 forbid list. The roadmap MUST specify this as a CODEOWNERS entry on those files.

**Why this note matters even though §23.12 already covers it**: the matrix declares the forbid; the roadmap is where that forbid becomes scheduled, build-blocking acceptance work. Without explicit roadmap scheduling, the static checks become "TODO at some point", and the public probes accumulate "just one more useful field" over time. The endpoint label says "PUBLIC-MINIMAL" but the body becomes rich — and HEALTH-INV-03 / F-010 are silently broken.

The closed-shape body design at §23.12.2 is the architectural answer; this note is the operational reminder that the answer needs build-blocking enforcement at implementation time.

Cross-reference: §23.12.2 (body tiers) + §23.12.7 (forbidden patterns) + §23.12.8 (acceptance + static checks) + Logging architecture §3.1.4 lines 269 + 273 (HEALTH-INV-03 / METR-INV-05 invariants) + `audit/batch_19C_closure.md`.

---

## 24. Transition Plan from Current Communication

### 24.1 Migration scope

Components requiring migration:
- `server/rpc_app.py` (3,639 lines) — fat dispatcher.
- `modules/api_client.py` (2,312 lines) — fat client + `_RemoteModule` proxy.
- `_RemoteModule` class + sys.modules monkey-patching.
- `utils/change_listener.py` (293 lines) — long-poll bridge.
- `utils/upload_staging.py` (2,095 lines, shared with Services per §17).
- Current pairing/invite (`utils/invite.py`).
- Current TLS/cert handling (`utils/tls_cert.py`).

### 24.2 What may be temporarily wrapped

| Component | Temporary state | Removal gate |
|-----------|-----------------|--------------|
| `/rpc` endpoint | Compatibility shim — internally dispatches to same Application Service methods that new endpoints use | Tests fail when removed; gated on telemetry showing zero usage + parity tests passing |
| `/changes` long-poll | Compatibility shim — coexists with SSE | Tests fail when removed; gated on all clients migrated to SSE |
| `_RemoteModule` proxy | Migration shim — UI legacy code can still use `from modules import cases_db` proxy until callsite migrates | Tests fail when removed; gated on zero `_RemoteModule` instantiations in target code |
| `change_listener` long-poll bridge | Compatibility shim — coexists with SSE client | Tests fail when removed; gated on SSE client active |
| Current `utils/invite.py` codec | Wrapped under Communication module structure — moves to `communication/security/invite.py` (file move only, behavior preserved) | N/A (move not removal) |
| Current `utils/tls_cert.py` | Wrapped under Communication module structure | N/A (move not removal) |

### 24.3 What must be removed

| Component | Removal target | Rationale |
|-----------|----------------|-----------|
| `_RemoteModule` class | After all UI / Application Service callers migrated to typed ApiClient | Manifest §6 anti-pattern; sys.modules monkey-patch fragile |
| 12-module hardcoded whitelist in `rpc_app.py` | After all new endpoints in place | Replaced by explicit endpoint declarations |
| READ_FUNCTIONS + WRITE_FUNCTIONS allowlist in `rpc_app.py` | After all new endpoints in place | Replaced by explicit endpoint declarations |
| `scheduler.py` direct `from server import rpc_app; rpc_app.record_change(...)` | After Manifest §4.3 split implemented | Per Services & Jobs future §5.6 + §6.4: scheduler publishes `heartbeat.triggered` event; Communication subscribes |
| `scheduler.py` direct `from modules import tray; tray.show_balloon(...)` | After Services & Jobs future §9 dispatch port + UI adapter | Boundary violation removed |
| `rpc_app.py` raw SQL `INSERT INTO change_log` | After Database contract `audit_writer.append_change(...)` available | Manifest §4.1 + §4.5: schema awareness moves to Database |
| `api_client.py` `_RemoteModule` synthesis | After typed ApiClient methods cover all use cases | Per §10 |
| `main.py` mode-switching logic | After Configuration future RoleProfile drives mode + Lifecycle composes | Per Configuration future + Lifecycle/future |

### 24.4 Removal targets (sequencing)

| Step | What | When |
|------|------|------|
| 1 | Add new HTTP API endpoints under `/api/v1/...` alongside legacy `/rpc` | Communication Implementation Blueprint phase 1 |
| 2 | Add SSE endpoint `/api/v1/events` alongside legacy `/changes` | Phase 1 |
| 3 | Build typed ApiClient with explicit methods | Phase 2 |
| 4 | UI / Application Service callers migrate one use case at a time | Phase 2 (incremental, per use case) |
| 5 | Move `change_log` SQL writes from `rpc_app.py` to Database `audit_writer.append_change(...)` contract | Phase 1 (parallel with new endpoints) |
| 6 | Implement Manifest §4.3 split: scheduler publishes `heartbeat.triggered` event, Communication subscribes | Per Services & Jobs Implementation Blueprint |
| 7 | Implement notification dispatch via NotificationDispatcher port + UI adapter (per Services & Jobs §9) | Per Services & Jobs Implementation Blueprint |
| 8 | After all callers migrated AND zero `_RemoteModule` references: delete `_RemoteModule` class | Phase 3 (removal gate) |
| 9 | After all clients on SSE: delete `/changes` long-poll endpoint | Phase 3 (removal gate) |
| 10 | After all callers on new endpoints: delete legacy `/rpc` whitelist + dispatcher | Phase 3 (removal gate) |
| 11 | Move `utils/invite.py` + `utils/tls_cert.py` + `utils/lan_discovery.py` + `utils/server_setup.py` under `communication/security/` | Phase 4 (file reorganization) |

### 24.5 Compatibility boundaries

- During migration: **both old and new paths working** simultaneously.
- Static checks progressively enforce new patterns + forbid new uses of old patterns.
- Each removal step has a removal gate test that fails when legacy code is removed (forces explicit decision).

### 24.6 Tests proving no hidden proxy remains

- **Static check**: grep for `class _RemoteModule` ⇒ should be 0 after Phase 3.
- **Static check**: grep for `sys.modules['modules.` ⇒ should be 0 after Phase 3 (except in migration shim with explicit removal date).
- **Static check**: grep for `setattr(_modules_pkg,` ⇒ should be 0 after Phase 3.
- **Runtime test**: import `modules.cases_db` in client mode ⇒ either real module (standalone) OR raises ImportError (client mode after migration). Should NOT return a proxy.
- **Test**: every UI / Application Service caller uses explicit `api_client.X(...)` method (verified by code review + grep).

### 24.7 Mandatory statements (per process rule §17)

- ✅ **`_RemoteModule` is NOT future architecture.** Migration shim only with removal gate.
- ✅ **Legacy `/rpc` is NOT target architecture.** Compatibility shim only with removal gate.
- ✅ **Any compatibility shim must have a removal gate.** Tests fail if compat code is reintroduced after removal.

### 24.8 Risks during migration

| Risk | Mitigation |
|------|------------|
| Two code paths to maintain | Removal gate forces timely cutover; tests verify parity |
| Schema drift between legacy and new | OpenAPI schema test + per-endpoint parity tests |
| Hidden caller still using `_RemoteModule` after Phase 3 | Static check fails build |
| Performance regression on new endpoints | Telemetry comparison legacy vs new |
| User confusion during migration | UI surfaces no difference (transparent migration via Application Service abstraction) |

### 24.9 Acceptance for transition plan

- [ ] Each migration step has explicit removal gate test.
- [ ] Static checks progressively enforce target patterns.
- [ ] Per-endpoint parity test: legacy `/rpc` ⇄ new endpoint ⇒ same response.
- [ ] Per-event-stream parity test: long-poll `/changes` ⇄ SSE stream ⇒ same events delivered.
- [ ] Telemetry tracks legacy usage; removal gated on zero usage.
- [ ] Final state: zero `_RemoteModule` references in target codebase.

---

## 25. Technology / Representation Decisions

### 25.1 Wire schema representation

**Decision**: **Pydantic v2** for HTTP edge schema validation + **frozen dataclass** for internal Application Service input/output (per Services & Jobs future §26.12).

**Rationale**:
- Pydantic v2 already approved (Configuration future §4.1).
- FastAPI auto-generates OpenAPI from Pydantic models.
- Conversion frozen dataclass ⇄ Pydantic is one-line.
- Pydantic at edge owns wire-validation; frozen dataclass internally owns immutability.

### 25.2 API schema generation

**Decision**: **OpenAPI 3.x** auto-generated by FastAPI.

**Rationale**:
- Standard format.
- Tooling support (Swagger UI, ReDoc, client SDK generators).
- Build-time check: server schema ⇄ documented expected schema ⇒ CI fails on drift.
- Visibility for debugging + client/server compat verification.

### 25.3 Request / response DTO strategy

Per §8.3: Pydantic models at HTTP edge, frozen dataclasses internally. One-line conversion.

### 25.4 Event stream representation

**Decision**: **JSON-encoded events** in SSE stream.

**Format per SSE event**:
```
id: <event_id>
event: <descriptor.name>
data: <JSON-encoded payload + metadata>

```

(Empty line terminates event per SSE spec.)

### 25.5 Error schema

Per §8.4: structured `{ "error": { "code", "message", "correlation_id", "details" } }`.

### 25.6 Client API facade style

**Decision**: **explicit typed methods on ApiClient class** (per §10.1).

**Rationale**:
- Eliminates `_RemoteModule` magic.
- IDE autocomplete + type checking.
- Client SDK can be auto-generated from OpenAPI.

### 25.7 Server handler organization

**Decision**: **handlers grouped by Application Service** in separate files (per §4.1 conceptual layout).

**Module structure** (proposed):
```
communication/
  server/
    app.py                       # FastAPI app + middleware setup
    middleware/
      auth.py                    # Bearer token + constant-time compare
      rate_limit.py              # Per-IP + per-token rate limiting
      idempotency.py             # X-Idempotency-Key cache
      identity_context.py        # IdentityContext construction
      error_mapping.py           # Typed error → wire error
    handlers/
      cases.py                   # POST/PATCH/DELETE/GET cases
      case_query.py              # GET cases with filters
      import_pipeline.py         # POST import/analyze + commit
      export_pipeline.py         # POST export
      cycle.py                   # POST cycle/run
      jobs.py                    # GET/cancel jobs
      dead_letter.py             # GET dead-letter
      auth.py                    # POST pair + rotate
      files.py                   # POST upload + GET download
      health.py                  # GET health + diagnostics
      events_sse.py              # GET events (SSE)
      legacy_rpc.py              # POST /rpc compat (removal gated)
      legacy_changes.py          # GET /changes compat (removal gated)
    schemas/
      case_schemas.py            # Pydantic request/response
      import_schemas.py
      ...
  client/
    api_client.py                # Typed ApiClient class
    sse_client.py                # SSE event subscription client
    upload_client.py             # Upload helpers
    cert_pinning.py              # _PinnedHTTPSAdapter
    legacy_remote_module.py      # Migration shim (removal gated)
  security/
    invite.py                    # Pairing URI codec (moved from utils/)
    tls_cert.py                  # TLS cert generation (moved from utils/)
    lan_discovery.py             # UDP discovery (moved from utils/)
    server_setup.py              # Server setup wizard transport (moved from utils/)
  contracts/
    api_client.py                # ApiClient Protocol (re-exported in services/contracts/)
    notification_display.py      # (Services-defined; UI implements)
```

### 25.8 Upload transport model

Per §17:
- Multipart for small files.
- Streaming chunked for large files.
- Reference upload for shared SMB.

### 25.9 Auth middleware model

Per §9.2: ordered middleware chain preserving F-024 invariant.

### 25.10 Idempotency key support

Per §8.6: `X-Idempotency-Key` header + cache (preserved SRV-02 + F-14 + CLI-06).

### 25.11 Decisions justified

- Pydantic v2: already approved (Configuration future §4.1) + FastAPI native.
- OpenAPI 3.x: industry standard + tooling.
- SSE: simpler than WebSocket; sufficient for server→client first-impl.
- Frozen dataclass internal: per Services & Jobs §26.12 + BL §4.
- Typed ApiClient: eliminates _RemoteModule + IDE-friendly.
- FastAPI: already in current `rpc_app.py` (no new framework dependency).

### 25.12 Acceptance for technology decisions

- [ ] OpenAPI 3.x schema generated and accessible at `/api/v1/openapi.json`.
- [ ] Pydantic v2 schemas validated for every endpoint.
- [ ] Frozen dataclass internal types preserved per Services & Jobs future.
- [ ] SSE stream tested with multiple concurrent clients.
- [ ] FastAPI app starts in PyInstaller bundle.

---

## 26. Testing Blueprint

| Guarantee | Test Type | What it proves | Required before coding? |
|-----------|-----------|----------------|-------------------------|
| **No `_RemoteModule` in target code** | Static / CI grep | Architecture boundary; eliminates sys.modules monkey-patch | YES |
| **No sys.modules monkey-patching** | Static / CI grep | Same | YES |
| **Client does not import repositories** | Static / CI grep | Client→Application Service boundary | YES |
| **Client does not connect to PostgreSQL** | Static / CI grep + integration | Topology principle (§5.5) | YES |
| **Server handlers call Application Services only** | Static / CI grep + integration mock | Application Service exposure contract (§13) | YES |
| **No SQL in Communication** | Static / CI grep | Database boundary | YES |
| **No raw `INSERT INTO change_log`** | Static / CI grep | Manifest §4.1 + §15.4 — change_log SQL moved to Database | YES |
| **No BL rules in Communication** | Static / CI grep | BL boundary (§3 process rule 12) | YES |
| **Auth failure maps correctly** | Integration | 401 generic + correlation_id (SRV-11 preserved) | YES |
| **Token rotation invalidates cache** | Integration | F-14 cache clear preserved | YES |
| **Cert fingerprint mismatch fails closed** | Security test | error.md #34 / C1 preserved; body NEVER sent | YES |
| **Event stream reconnect** | Integration | SSE Last-Event-Id resume works | YES |
| **Duplicate event idempotency** | Integration | idempotency_key dedup at subscriber | YES |
| **Missed event resync** | Failure-injection | Client offline > retention → full_resync triggered | YES |
| **import.completed cross-process event** | Integration | Application Service publish_after_commit ⇒ SSE delivers to clients | YES |
| **Upload path traversal blocked** | Security test | File Safety primitive rejects traversal | YES |
| **Job status flow** | Integration | submit → poll status → completed | YES |
| **Long-running job does not block request thread** | Concurrency | submit returns sub-100ms; status polled separately | YES |
| **Request retry uses Reliability** | Integration + mock | RetryExecutor invoked with `COMMUNICATION_REQUEST_RETRY` | YES |
| **Auth errors do not trip breaker** | Integration | AuthenticationError → bypass_breaker (Batch 10 preserved) | YES |
| **Legacy RPC compatibility** | Compatibility test | `/rpc` returns same response as equivalent new endpoint | YES (during migration) |
| **OpenAPI schema contract** | Contract test | OpenAPI 3.x valid + matches expected schema | YES |
| **F-024 middleware ordering** | Integration | Auth → rate-limit → init-error → payload → allowlist → idem (preserved) | YES |
| **Constant-time auth (SRV-TIMING)** | Security test | Full registry iteration; no early-break (timing attack resistance) | YES |
| **F-039 token min 32 chars** | Unit | Short token logs WARNING | YES |
| **F-003 X-Caller-Scope mandatory** | Integration | Absent header → 400 fail-closed | YES |
| **Per-IP rate limit (F-045)** | Integration | 429 returned above 30 RPS | YES |
| **Per-token rate limit** | Integration | 429 returned above per-token threshold | YES |
| **Body size cap 64 MB (Batch 05 / Snake.md 3.2)** | Integration | 413 returned above cap | YES |
| **JSON pathology scan (Issue 013)** | Security test | Pathological JSON rejected before materialization | YES |
| **Persist-first change_log (error.md #23)** | Integration | Allocate seq → persist → notify_all (preserved) | YES |
| **F-001 _persisted_seq cursor** | Integration | `/changes` returns events up to persisted seq | YES (during legacy compat) |
| **F-022 sole producer** | Static check | Only Database contract `audit_writer.append_change` writes change_log | YES |
| **Long-poll heartbeat 5 min (R5-4)** | Integration | Heartbeat published every 5 min | YES |
| **Long-poll 5 MB cap (Batch 06 / Snake.md 3.17)** | Integration | Partial response with `more: true` (during compat) | YES |
| **Long-poll epoch UUID (CLI-16)** | Integration | Epoch mismatch with non-empty stored epoch → full_resync (preserved) | YES |
| **TLS-01 round-trip verification** | Security test | Cert parse + key match preserved | YES |
| **TLS-02 lowercase SAN** | Security test | SAN lowercased for case-insensitive match (preserved) | YES |
| **F-002 3-step validation** | Security test | File + parse + match validation chain preserved | YES |
| **F-29 atomic config write** | Integration | tmp + os.replace preserved | YES |
| **Transport floor (no HTTPS → HTTP downgrade)** | Security test | HTTPS-non-loopback → refuses HTTP | YES |
| **F-26 plaintext HTTP refuse** | Security test | Non-loopback HTTP → refused | YES |
| **F-018 client atomic snapshot** | Concurrency | Client retry uses snapshotted session (preserved) | YES |
| **F-007 idempotency-aware retry** | Integration | Pre-send vs post-send error classification (preserved) | YES |
| **R4-9 exponential backoff (0.5, 1.5, 4.5s)** | Integration | Now via Reliability `COMMUNICATION_REQUEST_RETRY` (preserved values) | YES |
| **F-04 disabled POST_RPC_EVENTS dual-publish** | Integration | change_listener / SSE is sole publisher in client mode (preserved) | YES |
| **CLI-06 deterministic idempotency key** | Unit | Key derived from payload hash (preserved) | YES |
| **F-024 cleanup categorization** | Integration | Pre-send error → safe to delete; post-send → leave for server cleanup (preserved) | YES |
| **CL-5 generation token (legacy listener)** | Concurrency | Rapid stop/start no duplicate listeners (preserved during compat) | YES |
| **CL-6 one-shot RPC subscription** | Integration | Pause/resume subscription stable across listener lifecycle (preserved) | YES |
| **WDG-01 watchdog slow-response WARNING** | Integration | > 60% timeout → WARN (preserved) | YES |
| **Pairing 4-layer protection** | Security test | CRC32 + HMAC + Expiry + Rate-limit preserved | YES |
| **F-25 HMAC deprecation** | Compatibility | Cutover date enforced (preserved) | YES |
| **INV-01 invite decode rate limit** | Integration | 30/60s preserved | YES |
| **SRV-04 LAN discovery rate limit** | Integration | 1/3 RPS preserved | YES |
| **F-012 sender_ip dedup** | Integration | Discovery dedup preserved | YES |
| **Token NEVER in discovery channel** | Static check + integration | Discovery payload has no token (preserved) | YES |
| **Frozen-build pytest reject (F-036)** | Security test | Frozen builds refuse pytest auth bypass (preserved) | YES |
| **Safe exception forwarding (Batch 05 / Snake.md 3.5)** | Integration | Whitelist enforced; unknown → generic + correlation_id (preserved) | YES |

### 26.1 Test categories defined

- **Unit**: pure function / class behavior in isolation. Mock all dependencies.
- **Integration**: full Communication stack with mocked Application Services OR real ephemeral test instances.
- **Contract**: Protocol conformance (ApiClient ⇄ Application Service surface).
- **Static / CI grep**: ruff custom rules + grep for forbidden patterns.
- **Security**: TLS, auth, cert pinning, path traversal, secret leakage.
- **Failure-injection**: server unreachable, cert mismatch, TLS handshake fail, network partition, DB init fail.
- **Compatibility**: legacy `/rpc` ⇄ new endpoint parity; `/changes` ⇄ SSE parity.
- **Packaging / smoke test on Windows**: PyInstaller bundle starts; FastAPI runs; TLS works; client connects.

---

## 27. Static / CI Enforcement

### 27.1 Forbidden patterns (CI greps fail build)

| Pattern | Where | Reason |
|---------|-------|--------|
| `class _RemoteModule` | Target code | Manifest §6 anti-pattern; allowed only in migration shim with explicit removal date |
| `sys.modules['modules.` (assignment) | Target code | sys.modules monkey-patch forbidden |
| `setattr(_modules_pkg,` | Target code | Two-phase monkey-patch forbidden |
| `from modules import cases_db / history_db / column_meta_db / ...` | Communication client + UI client modules | Repository imports forbidden in client (calls ApiClient) |
| `from modules.database` | Communication client + UI client modules | DB engine imports forbidden in client |
| `from modules import cases_db` | Server Communication handlers | Use Application Service instead |
| `cases_db.` direct calls | Server Communication handlers | Use Application Service |
| `database.get_connection()` | Communication modules (any) | Use Repository / contract |
| `conn.execute(` | Communication modules | Database boundary |
| Raw SQL strings | Communication modules | Database boundary |
| `BEGIN IMMEDIATE` / `COMMIT` / `ROLLBACK` | Communication modules | Transaction primitive owned by Database |
| `INSERT INTO change_log` | Communication modules | Per §15.4 — Database contract |
| `from utils import app_config` | Communication modules | Configuration boundary |
| `from utils import settings_db` | Communication modules | Configuration boundary |
| `from utils import setting_keys` | Communication modules | Configuration boundary |
| `from utils import local_settings` | Communication modules | Configuration boundary |
| `from utils import secret_store` | Communication modules | Configuration / SecretProvider boundary |
| `from PyQt6` | Communication server core | UI boundary; server is headless |
| Logging tokens / passwords | Communication modules | §19 secret leakage |
| `event_bus.publish('` raw string | Communication modules | Use injected EventPublisher with descriptor |
| `for attempt in range(` retry loops | Communication modules | Reliability primitive boundary |
| `time.sleep(` near retry patterns | Communication modules | Reliability primitive boundary |
| `breaker = CircuitBreaker(` module-level | Communication modules | Reliability primitive boundary |
| `from utils.circuit_breaker import` | Communication consumers | Use registry |
| Direct scheduler / job internals | Communication modules | Services boundary; submit via API |
| `Authorization=` in URL strings | Communication modules | §19.18 — token NEVER in URL |
| `from apscheduler` | Communication modules | Scheduler is Services-side |

### 27.2 Module size enforcement

- Per-file warning: > 500 lines.
- Per-file failure: > 800 lines.
- Forces decomposition (replaces current 3,639-line `rpc_app.py` + 2,312-line `api_client.py`).

### 27.3 Boundary import enforcement

CI tool (`import-linter` or custom AST checker):
- Verifies `communication/server/handlers/` modules do NOT import `modules/` (Repository) directly.
- Verifies `communication/client/` modules do NOT import `modules/` Repository proxies.
- Verifies `communication/` modules do NOT import `business_logic/` directly.
- Verifies `communication/` modules call Application Services via injected references only.

### 27.4 OpenAPI schema check

- CI generates OpenAPI from server.
- CI compares with documented expected schema (committed in repo).
- Drift ⇒ CI fails.

### 27.5 Removal gate enforcement

- Per §24: each migration step has a removal gate test.
- Removal gate test asserts that legacy code can be removed without breaking tests.
- When ready to remove: delete legacy code; gate test now fails (because code doesn't exist) ⇒ also delete the gate test ⇒ removal complete.

### 27.6 Acceptance for static / CI enforcement

- [ ] All forbidden patterns covered by ruff custom rules OR `import-linter` config OR custom AST checker.
- [ ] CI fails build on any forbidden pattern.
- [ ] OpenAPI schema check runs on every PR.
- [ ] Removal gate tests active per migration step.

---

## 28. Open Questions, Deferred Items, and Closed First-Implementation Decisions

> **Alignment note**: Blueprint §31 is the canonical list of remaining Communication open questions for coding. This Architecture section preserves the broader decision record, but each entry must state whether it is a remaining question, deferred future decision, or closed first-implementation decision. Closed first-implementation decisions are not open blockers.

### 28.1 Final transport decision and future gRPC revisit trigger

**Status**: CLOSED for first implementation; deferred only as a future revisit trigger.

**Decision**:
- Per §6.4 + §7: HTTP API + typed schemas + SSE is the first-implementation transport.
- gRPC is rejected for first implementation due to Windows desktop packaging concerns + debugging tooling cost.
- Future gRPC reconsideration is not a coding blocker and is not part of Blueprint §31's remaining open list.

**What resolves**:
- Production telemetry showing HTTP/JSON inadequate.
- Cross-platform deployment requirements (where gRPC tooling is more uniform).

**Blocks Communication Implementation Blueprint?**: NO — HTTP+SSE chosen for first impl.

**Owner**: Communication / future revision.

### 28.2 SSE vs WebSocket vs long-poll for cross-process events

**Status**: REMAINING QUESTION only for future bidirectional event needs; SSE is closed for first implementation.

**Why not decidable now**:
- Per §14.18 + §6.4: SSE chosen for first-impl based on simplicity + server→client suffices.
- WebSocket needed if bidirectional client-to-server push becomes requirement (e.g., real-time collaborative editing).
- Long-poll retained as compatibility.

**What resolves**:
- Specific use case requiring bidirectional push.
- Performance comparison after SSE deployed.

**Blocks Communication Implementation Blueprint?**: NO — SSE chosen for first impl.

**Owner**: Communication / future revision.

### 28.3 True outbox escalation beyond retained change_log

**Status**: REMAINING QUESTION only for true outbox escalation; `change_log` remains for first implementation.

**Why not decidable now**:
- Per §15 + Cross-Cutting §21.1: change_log retained as Database-owned outbox-like pattern. True outbox (separate table + drain process) deferred.
- Strong durability requirements may prompt full outbox pattern.

**What resolves**:
- Production incident where missed event caused inconsistency.
- Multi-client scenarios at scale.
- Specific events identified as critical-durability.

**Blocks Communication Implementation Blueprint?**: NO — current `change_log` mechanism + SSE replay sufficient for first impl.

**Owner**: shared (Communication + Database + Eventing primitive).

### 28.4 How long legacy `/rpc` compatibility stays

**Status**: REMAINING QUESTION for operational removal timing only; compatibility mechanism is closed by Blueprint.

**Why not decidable now**:
- Per §24: removal gated on telemetry showing zero usage + parity tests passing.
- Specific date depends on migration progress (per use case).

**What resolves**:
- Telemetry tracking legacy usage per endpoint.
- Production-readiness sign-off on new endpoints.

**Blocks Communication Implementation Blueprint?**: NO — removal gate is a future operational decision; Blueprint defines mechanism.

**Owner**: Operations + Communication.

### 28.5 gRPC first-implementation rejection status

**Status**: CLOSED for first implementation; no longer a separate open question.

**Decision**:
- Per §6.4 + §28.1: rejected for first implementation.
- Future revisit is evidence-gated only and does not affect the current Blueprint.

**Decision (final for first impl)**: rejected.

**Blocks Communication Implementation Blueprint?**: NO.

**Owner**: Communication (revisit only on strong evidence).

### 28.6 Offline write support first-implementation decision

**Status**: CLOSED for first implementation; possible future product revisit only.

**Decision**:
- Per §21.7 + §21.12: NO offline writes initially.
- Mutations fail closed when the server is unreachable.
- This is not a remaining Communication Blueprint open question.

**What resolves**:
- User research showing offline writes needed.
- Conflict resolution design completed.

**Blocks Communication Implementation Blueprint?**: NO — fail-closed for mutations chosen.

**Owner**: Product + Communication.

### 28.7 Upload chunk-size tuning and future resumable upload

**Status**: REMAINING QUESTION only for exact chunk-size tuning and future resumable uploads; streaming support is closed.

**Why not decidable now**:
- Per §17.4 + §17.13: streaming chunked transport supported; resumable upload (checkpoint + resume) NOT first-impl.
- Resumable needed only if very large files (> 1 GB) on unreliable connections.

**What resolves**:
- Specific use case showing > 1 GB uploads on flaky LAN.

**Blocks Communication Implementation Blueprint?**: NO — first impl supports up to streaming cap.

**Owner**: Communication.

### 28.8 OpenAPI generation mandate

**Status**: CLOSED for first implementation.

**Decision**:
- Per §25.2 and Blueprint §7.4 / §30: OpenAPI 3.x generation is mandatory.
- FastAPI auto-generates the schema and CI checks contract drift.
- This is not a remaining open question.

**Decision (final for first impl)**: mandatory — auto-generated by FastAPI; CI checks drift.

**Blocks Communication Implementation Blueprint?**: NO.

**Owner**: Communication.

### 28.9 Rate limiting details (progressive backoff per IP)

**Status**: DEFERRED enhancement; current per-IP rate limiting is closed for first implementation.

**Why not decidable now**:
- Per §19.13: brute-force protection currently relies on per-IP rate limit; progressive backoff (exponential per-IP penalty) is enhancement.
- Production incidents may justify.

**What resolves**:
- Brute-force attempt patterns observed in production.

**Blocks Communication Implementation Blueprint?**: NO — current rate limiting sufficient for first impl.

**Owner**: Communication / Security.

### 28.10 Public deployment TLS / cert automation

**Status**: REMAINING QUESTION only for public deployment automation; LAN self-signed TLS + pinning is closed for first implementation.

**Why not decidable now**:
- Per §22 + current: TLS auto-gen + cert pinning works for LAN self-signed deployment.
- Public deployment / multi-server / Let's Encrypt integration NOT in scope.

**What resolves**:
- Public deployment requirements.
- Multi-server HA requirements.

**Blocks Communication Implementation Blueprint?**: NO — LAN self-signed is target.

**Owner**: Communication / Operations.

### 28.11 Cross-platform server out-of-scope status

**Status**: CLOSED as out of scope for first implementation; future architecture decision only.

**Decision**:
- Current target remains Windows-only.
- `server_setup` uses Windows-specific firewall/share commands and `msvcrt.locking` for single-instance.
- Cross-platform server support is not a Communication Blueprint blocker.

**What resolves**:
- Cross-platform deployment requirement.

**Blocks Communication Implementation Blueprint?**: NO — Windows-only first impl.

**Owner**: future architectural decision; out of scope here.

### 28.12 Multi-server HA

**Status**: REMAINING QUESTION only if HA becomes a requirement; single-server is closed for first implementation.

**Why not decidable now**:
- Per §5.5 + Manifest §7.2: single-server design preserved; HA out of scope.

**What resolves**:
- HA requirement.

**Blocks Communication Implementation Blueprint?**: NO.

**Owner**: future architectural decision.

### 28.13 Browser-based UI (CORS + CSRF)

**Status**: REMAINING QUESTION only if a browser UI is approved; native desktop client is closed for first implementation.

**Why not decidable now**:
- Per §19.8 + §19.10: native desktop client (no browser) for first impl; CORS + CSRF not applicable.
- Browser UI may be added later.

**What resolves**:
- Browser UI requirement.

**Blocks Communication Implementation Blueprint?**: NO.

**Owner**: UI/future + Communication.

### 28.14 Signed URLs for downloads future enhancement

**Status**: CLOSED as not first implementation; future external-sharing feature only.

**Decision**:
- Per §17.10: signed URLs are NOT first implementation.
- All first-implementation downloads require the authenticated Communication client path and auth header.
- This is not a remaining Communication Blueprint open question.

**Blocks Communication Implementation Blueprint?**: NO.

**Owner**: Communication.

### 28.15 Malware / security scan on uploads future enhancement

**Status**: CLOSED as not first implementation; future security enhancement only.

**Decision**:
- Per §17.14: malware/security scanning is NOT first implementation.
- This is not a remaining Communication Blueprint open question unless upload threat model changes.

**Blocks Communication Implementation Blueprint?**: NO.

**Owner**: Security + Communication.

---

## 29. Review Notes Before Coding

### 29.1 Do not assume RPC

Per process rule §4 + §6 + §7:
- Legacy `/rpc` is NOT automatically approved as future architecture.
- JSON-RPC NOT chosen.
- HTTP API + typed schemas + SSE event stream chosen explicitly with justification.

### 29.2 No `_RemoteModule`

Per §10.2 + §24.7:
- `_RemoteModule` is migration-only with removal gate.
- Future coding may NOT depend on `sys.modules` proxy mutation.
- Static check enforces.

### 29.3 Client never connects directly to PostgreSQL

Per §5.5:
- All data operations go through server Application Services.
- Clients NEVER hold DB credentials.
- Topology principle non-negotiable.

### 29.4 Communication calls Services only

Per §13:
- No route handler should call Database / BL directly.
- Every endpoint maps to one Application Service method.
- Static check enforces.

### 29.5 Cross-process Eventing must follow approved primitives

Per §14:
- Communication consumes EventPublisher / EventSubscriber from Cross-Cutting Primitives.
- Communication does NOT implement EventBus internals.
- SSE adapter is one subscriber that forwards cross-process events.

### 29.6 Reliability must be consumed, not reimplemented

Per §18:
- Communication consumes RetryExecutor / CircuitBreakerRegistry / FailureClassifier injected.
- Zero ad-hoc retries / breakers in Communication.
- Static check enforces.

### 29.7 Lifecycle remains separate

Per process rule §15 + §24:
- Communication declares start/stop needs.
- Lifecycle decides final boot order.
- Communication does NOT design Lifecycle here.

### 29.8 UI remains separate

Per process rule §16 + §22:
- Communication does NOT render dialogs or own desktop UI.
- UI consumes Application Services via Communication client + subscribes to events.
- UI/future owns presentation.

### 29.9 Backing implementation continuity

- Current `server/rpc_app.py` + `modules/api_client.py` + `utils/event_bus.py` + `utils/circuit_breaker.py` MAY remain as backing implementations during migration via adapter pattern.
- Acceptable IF: consumers go through new contracts; primitives wrap legacy modules; future migration replaces transparently.

### 29.10 Marker convention

New Communication markers use `COMM-NN` prefix (per Manifest §8). Historical markers in current/ NOT modified.

### 29.11 No new layer / folder beyond approved

- Communication module structure organized internally per §25.7.
- No new top-level layer beyond current `04_communication/`.

### 29.12 Ownership splits respected

- Manifest §4.1: history_db audit split (Database storage + Logging semantics + Services request via contract).
- Manifest §4.3: scheduler heartbeat split (Services publishes; Communication transports).
- Manifest §4.5: settings_db split (Configuration owns schema; Database stores).
- Manifest §4.9: upload_staging shared (Services owns; Communication consumes).
- Manifest §4.13: diagnostic / metrics endpoints (Communication transport + Logging schema).
- All preserved in this architecture.

---

## 30. Closure

### 30.1 Status

This architecture is **ready for review**.

### 30.2 Decisions made (final)

#### Topology
1. ✅ **Server / Client / Standalone as runtime topology** (§5) — Configuration decides via RoleProfile; Lifecycle starts components.
2. ✅ **Client never connects to PostgreSQL** (§5.5).
3. ✅ **`_RemoteModule` is NOT future architecture** — migration-only with removal gate (§5.5 + §10.2 + §24).

#### Transport / API
4. ✅ **HTTP API + typed schemas + OpenAPI** for command/query (§6 + §7 + §25.2).
5. ✅ **Server-Sent Events (SSE)** for cross-process event delivery (§14 + §15).
6. ✅ **Legacy `/rpc` retained as compatibility shim** with removal gate (§24.2).
7. ✅ **Long-poll `/changes` retained as compatibility** with removal gate (§15.1).
8. ✅ **gRPC rejected** for first impl (§6.4 + §28.1).
9. ✅ **Pydantic v2 + frozen dataclass** stack (§25.1).

#### API contract
10. ✅ **`/api/v1/...` URL prefix** for new endpoints (§8.1 + §12.1).
11. ✅ **Each endpoint maps to one Application Service method** (§13.1).
12. ✅ **OpenAPI 3.x auto-generated by FastAPI** (§25.2).
13. ✅ **Idempotency key support preserved** (§8.6 + §11.15).
14. ✅ **Error response shape standardized** (§8.4 + §20.2).

#### Server architecture
15. ✅ **Thin handlers**: auth → validate → context → call Application Service → respond (§9).
16. ✅ **Middleware chain preserves F-024 ordering** (§9.2).
17. ✅ **Zero SQL in handlers** + **zero direct repository imports** + **zero direct BL calls** (§9.16).
18. ✅ **`change_log` SQL writes moved to Database contract** (§15.4 — Manifest §4.1 + §4.5 split).

#### Client architecture
19. ✅ **Typed ApiClient with explicit methods** (§10.1).
20. ✅ **Zero `sys.modules` mutation** (§10.3).
21. ✅ **Cert fingerprint pinning preserved** (§10.7 + §11.5 + §19.2).
22. ✅ **Reliability `COMMUNICATION_REQUEST_RETRY` + named breakers** (§10.8 + §18).
23. ✅ **SSE event subscription client** (§10.11 + §14).

#### Identity / Auth
24. ✅ **Bearer token + constant-time compare + per-client registry** preserved (§11).
25. ✅ **IdentityContext constructed at boundary and passed as explicit method parameter** to Application Services (per Services & Jobs future §16 + Configuration future §11). Future Services / BL / Database / UI MUST NOT rely on ContextVars for business / authorization / scope / audit-ownership decisions. Communication MAY set ContextVars at the boundary ONLY for legacy compatibility / transitional adapters / Logging correlation; any deeper-layer ContextVar read is migration-only with a removal gate (§9.5 + §11.10 + §24).
26. ✅ **Auth bypass breaker preserved** (Batch 10 — §11.12 + §18.9).
27. ✅ **F-14 cache invalidation on token rotation preserved** (§11.3 + §11.15).
28. ✅ **TOKEN_ROTATED event published cross-process** (§11.3).

#### Cross-process eventing
29. ✅ **Communication owns SSE transport; Eventing primitive owns contracts** (§14.1 + §14.20).
30. ✅ **`change_log` retained as Database-owned outbox-like pattern**; true outbox deferred (§15.1 + §28.3).
31. ✅ **R5-4 heartbeat split implemented**: scheduler publishes `heartbeat.triggered` event; Communication subscribes (Manifest §4.3 — §15.3 + §24.4 step 6).
32. ✅ **Full resync on epoch mismatch (CLI-16) + retention boundary preserved** (§14.11 + §15.5).

#### Long-running jobs / Upload / Download
33. ✅ **Job submit returns job_id immediately**; status polled OR via SSE (§16).
34. ✅ **Upload via multipart / streaming / reference patterns**; staging owned by Services UploadStagingService (§17 + Manifest §4.9).
35. ✅ **No blocking HTTP request for long ops** (§16.11).

#### Reliability / Security
36. ✅ **Reliability primitive consumed via injected contracts** (§18).
37. ✅ **TLS required + cert pinning + transport floor preserved** (§19).
38. ✅ **Secrets NEVER in event payloads / logs / URLs** (§19.18).
39. ✅ **Pairing 4-layer protection preserved** (§22.3).
40. ✅ **LAN discovery preserved** (§22.1-22.2).

#### Migration
41. ✅ **Phased migration with removal gates** (§24).
42. ✅ **Per-endpoint parity tests** (§24.6 + §27.5).
43. ✅ **Removal gate tests force explicit decisions** (§27.5).

### 30.3 Decision status summary (per §28)

Blueprint §31 is the canonical remaining-open list for Communication coding. Architecture §28 keeps the broader decision record with explicit statuses:

- **Remaining / deferred future questions**: §28.2 WebSocket if bidirectional events are needed; §28.3 true outbox escalation; §28.4 legacy `/rpc` removal date; §28.7 exact upload chunk-size / future resumable upload; §28.10 public deployment TLS automation; §28.12 multi-server HA; §28.13 browser UI CORS/CSRF.
- **Closed for first implementation**: §28.1 / §28.5 gRPC rejected; §28.6 offline writes disabled; §28.8 OpenAPI generation mandatory; §28.9 current rate limiting sufficient; §28.11 Windows-only server target; §28.14 signed URLs not first implementation; §28.15 malware scan not first implementation.

### 30.4 Communication Implementation Blueprint can be written next?

**YES** — Communication Implementation Blueprint can be written immediately after this architecture's approval.

**Conditions**:
- Blueprint consumes Eventing + Reliability **contracts** (per Cross-Cutting Primitives architecture).
- Blueprint may use current `event_bus.py` / `circuit_breaker.py` / `rpc_app.py` / `api_client.py` as **backing implementations** during migration via adapter pattern.
- Blueprint MUST cite this architecture for every transport / boundary / event-stream / auth / security / migration decision.
- Blueprint MUST NOT invent transport mechanisms not chosen here.

### 30.5 What must Communication Blueprint consult

**Mandatory cross-references to this file**:
- §5 topology (server/client/standalone behavior).
- §7 transport decision (HTTP + SSE).
- §8 API contract groups.
- §9 server middleware chain.
- §10 client architecture.
- §11 identity boundary.
- §13 Application Service exposure mapping.
- §14 cross-process eventing transport.
- §15 change_log / outbox direction.
- §17 upload / download patterns.
- §18 Reliability consumption.
- §19 security requirements.
- §20 error mapping table.
- §24 transition plan.
- §25 technology decisions.
- §27 static checks.

**Mandatory cross-references to other future files**:
- Cross-Cutting Primitives §5-§7 (Eventing) + §11-§17 (Reliability) — all primitive contracts.
- Services & Jobs future §6 (Application Services that handlers delegate to).
- Services & Jobs future §10 (DeadLetterService — Communication may expose admin endpoints).
- Services & Jobs future §17 (UploadStagingService — Communication transports bytes).
- Services & Jobs future §22 (Cancellation + WorkerPool — long-running jobs).
- BL future §3 (BL pure deterministic — Communication never calls BL directly).
- Configuration future §6 (ConfigStore + SecretProvider — token storage).
- Configuration future §11 (IdentityContext shape).
- Configuration future §15 (RoleProfile — topology decision).
- Configuration future §22 (cross-process cache invalidation event needs).
- Database future (Repository contracts + transaction primitives + change_log persistence).

### 30.6 Services coding affected by Communication open questions?

**Local / single-process Services coding NOT blocked** — Services Implementation Blueprint already shipped per previous task.

**Services features that wait Communication Implementation**:
- Cross-process event delivery beyond legacy `/changes` polling (waits §14 + §15 SSE implementation).
- UploadStagingService Communication-side integration (waits §17 implementation).
- Long-running job HTTP API (waits §16 implementation).

In the meantime, Services can use current `event_bus.py` for in-process events + current `api_client.py` for legacy compat — per Services & Jobs Blueprint §32.8.

### 30.7 الخاتمَة الرَسمية

> **هذا الملف يَحسِم Communication transport boundary + auth boundary + serialization + cross-process event delivery لِـ future architecture.**
> **هو ليس implementation. هو ليس Services design. هو ليس UI design. هو ليس Lifecycle design. هو ليس Eventing/Reliability primitive implementation.**
> **بَعد اعتِمادك، يَجوز كِتابَة Communication Implementation Blueprint مُباشَرَة (يَستهلِك approved Cross-Cutting Primitives + Services & Jobs + BL + Configuration + Database contracts).**

**هذا الملف لا يَفتَح implementation. يَنتَظِر اعتِماد المُستَخدِم الصَريح قَبل بَدء أَيّ implementation step.**

---

## Batch 10 — Communication + UI IdentityContext Field Migration (NEW-001 + extensions)

**Status**: Resolved by Batch 10 (extended scope) on 2026-05-06.

**Files modified**:
- `layers/04_communication/future/00_communication_future_architecture.md` — §3.8 line 335 + §9.5 + §11.9 rewritten with canonical fields.
- `layers/04_communication/future/01_communication_implementation_blueprint.md` — §12.2 + §12.4 + §12.5 + §12.6 rewritten with canonical fields.
- `layers/01_ui/future/00_ui_future_architecture.md` — §7.6 rewritten with canonical fields.
- `layers/01_ui/future/01_ui_implementation_blueprint.md` — §10.5 line 1804 rewritten with canonical fields.
- `layers/05_services_and_jobs/future/00_services_jobs_future_architecture.md` — §16.1 stale local re-declaration removed.
- `layers/00_cross_reference_audit.md` — Batch 10 status section added + extended.

**Finding addressed**: NEW-001 (+ NEW-001-extension + NEW-001-discovery-2) — `IdentityContext(user=...)` + `ContextSource` legacy enum naming actively used in 16 sites across Communication Architecture, Communication Blueprint, UI Architecture, UI Implementation Blueprint, and Services Architecture, contradicting the canonical `IdentityContext(actor=..., actor_kind=ActorKind.USER, ..., source=IdentitySource.x, ..., correlation_id=...)` shape declared by Configuration future §6.4.1 (Batch 7) and consumed by Services & Jobs future §6.2 + §7.5 + Blueprint §9.5 (Batch 8).

**Root cause**: Communication Architecture and UI Implementation Blueprint were authored before Batch 7's IdentityContext field renaming (`user` → `actor` + `actor_kind`). Batch 7 + Batch 8 explicitly flagged Communication and UI as out-of-scope follow-ups; the residual remained until this Batch 10.

**Options considered**:
1. Adopt the legacy `IdentityContext(user=...)` field naming as canonical and reverse Batch 7. **Rejected** — would invalidate Configuration §6.4.1 + Database §12.1.8 + Services & Jobs §6.2 + Blueprint §5.1 / §5.4 / §9.5 / §9.6 alignment work; canonical alignment with Database audit-row column names (`actor`, `actor_kind`) is load-bearing for audit forensics.
2. Keep both names as accepted aliases. **Rejected** — duplicates type-system surface; CI grep cannot enforce a single canonical form; Pydantic / dataclass cannot accept both kwargs simultaneously without code complexity.
3. **Migrate Communication and UI references to the canonical Batch 7 shape**. **Chosen.**

**Resolution summary**:
1. **Communication Architecture §3.8 line 335**: Pseudo-code example rewritten with canonical fields (`actor=`, `actor_kind=ActorKind.USER`, `source=IdentitySource.rpc`, `correlation_id=`). Legacy `user=` + `source='rpc'` REMOVED.
2. **Communication Architecture §9.5 IdentityContext creation example**: Rewritten with canonical fields. Legacy `user=`, `ContextSource.RPC` REMOVED.
3. **Communication Architecture §11.9 IdentityContext construction example**: Rewritten with canonical fields. Legacy `user=`, `ContextSource.RPC` REMOVED.
4. **Communication Blueprint §12.2 request_context_middleware code**: Rewritten with canonical fields (added `correlation_id` extraction; `actor_kind=ActorKind.USER`; `source=IdentitySource.rpc`). The `current_user_var.set(context.user)` line updated to `current_user_var.set(context.actor)` (canonical field; legacy ContextVar name retained for migration shim).
5. **Communication Blueprint §12.4 Header → IdentityContext mapping table**: Updated to canonical field names (`actor`, `correlation_id`, `actor_kind`, `IdentitySource.rpc`). Legacy `user` + `ContextSource.RPC` rows REMOVED.
6. **Communication Blueprint §12.5 SYSTEM_CONTEXT**: Reframed — Communication does NOT mint SYSTEM contexts (Lifecycle does, per Configuration §6.4.3 + Lifecycle blueprint §8.5). Canonical Lifecycle-owned construction example added with `actor='SYSTEM'`, `actor_kind=ActorKind.SCHEDULER`, `scope=system_scope` (NOT None), `source=IdentitySource.scheduler`, deterministic `request_id` + `correlation_id`. Legacy constant form REMOVED.
7. **Communication Blueprint §12.6 client constructs**: Rewritten with canonical fields. Legacy `user=`, `ContextSource.UI` REMOVED.
8. **UI Architecture §7.6 IdentityContext construction example** (NEW-001-extension): Rewritten with canonical fields. Legacy `user=`, `ContextSource.UI` REMOVED.
9. **UI Implementation Blueprint §10.5 line 1804**: Construction wiring example rewritten with canonical fields. Legacy form REMOVED.
10. **Services Architecture §16.1 stale local IdentityContext re-declaration**: Replaced with canonical reference + ownership statement (Configuration owns; Services consumes via injection; no local re-declaration). Forbidden-pattern callouts added.

**Verification** (greps run after extended edits):
- `grep -n "IdentityContext(user=" layers/04_communication/future/*.md layers/01_ui/future/*.md layers/05_services_and_jobs/future/00_services_jobs_future_architecture.md` → zero active matches in active sections across all 5 modified files; only Resolution Notes / forbidden-pattern callouts.
- `grep -n "ContextSource\." layers/04_communication/future/*.md layers/01_ui/future/*.md layers/05_services_and_jobs/future/00_services_jobs_future_architecture.md` → zero active matches in active sections; only forbidden-pattern callouts.
- `grep -n "IdentityContext(actor=" layers/04_communication/future/00_communication_future_architecture.md` → canonical form present in §3.8 + §9.5 + §11.9.
- `grep -n "IdentityContext(actor=" layers/04_communication/future/01_communication_implementation_blueprint.md` → canonical form present in §12.2 + §12.6.
- `grep -n "IdentityContext(actor=" layers/01_ui/future/00_ui_future_architecture.md layers/01_ui/future/01_ui_implementation_blueprint.md` → canonical form present in UI §7.6 + UI §10.5.
- `grep -n "IdentitySource\.\(rpc\|local_ui\|system\|scheduler\)" layers/04_communication/future/*.md layers/01_ui/future/*.md` → canonical enum forms (NOT string literals / `ContextSource.X` / nullable scope).

**Cross-layer alignment status post Batch 10 (extended)**:
- Communication Architecture §3.8, §9.5, §11.9 ✅ canonical.
- Communication Blueprint §12.2, §12.4, §12.5 (Lifecycle-owned), §12.6 ✅ canonical.
- UI Architecture §7.6 ✅ canonical.
- UI Blueprint §10.5 ✅ canonical.
- Services Architecture §16.1 ✅ canonical (references Configuration; no local re-declaration).
- Services Blueprint §9.5 ✅ canonical (already aligned per Batch 8).
- Configuration Architecture §6.4.1 ✅ canonical owner.

**Residual risk**: none. All 16 active mention sites discovered (4 original + NEW-001-extension UI arch + Services §16.1 stale re-declaration + 12 NEW-001-discovery-2 sites) closed at canonical form. Cross-layer alignment fully intact.

---

**End of Batch 10 — Communication + UI IdentityContext Field Migration Resolution Notes.**
