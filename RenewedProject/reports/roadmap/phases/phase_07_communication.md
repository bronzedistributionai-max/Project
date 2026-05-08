# Phase 7 — Communication

> Source: `04_communication/future/01_communication_implementation_blueprint.md §28` — 20 steps.

---

## 1. Goal

كِتابَة Communication transport: HTTP API (FastAPI) + Pydantic schemas + middleware chain (auth + idempotency + rate limit) + ApiClient + SSE event stream + cross-process eventing + endpoints (cases + import + jobs + uploads/downloads).

---

## 2. Source Citation

- **Primary**: `04_communication/future/01_communication_implementation_blueprint.md §28` (lines 3925-4205) — 20 steps.
- **Architecture**: `04_communication/future/00_communication_future_architecture.md` — full architecture.
- **Manifest**: §4.3 (heartbeat split), §4.4 (secret_store consumption), §4.13 (diagnostic endpoints), §5 (persist-first change_log).
- **Baselines**: `decisions/baseline/C8_fastapi.md` + `C9_uvicorn.md` + `C10_sse.md` + `C11_httpx.md`.
- **Manifest closure**: `decisions/manifest_closures/01_fastapi_closure.md`.

---

## 3. Coding-Time Dependencies

**Phase 1, Phase 2, Phase 4, Phase 6**.

- Phase 1: `EventPublisher` + `EventSubscriber` + `RetryExecutor` + `BreakerRegistry` Protocols.
- Phase 2: `IdentityContext` + `SecretProvider` + `RoleProfile`.
- Phase 4: `ChangeLogReader` Protocol (read-only consumption per `04_communication/future/00_*.md §15.4`).
- Phase 6: Application Services interfaces (CaseApplicationService, ImportApplicationService, etc.).

---

## 4. Deliverables

| Component | File | Source Step |
|-----------|------|-------------|
| Communication contracts + schema base | `src/communication/contracts/*` + `server/schemas/common.py` + `server/schemas/errors.py` | Step 1 |
| Error mapping middleware | `src/communication/server/middleware/error_mapping_middleware.py` | Step 2 |
| IdentityContext boundary DTO + adapters | `src/communication/contracts/identity_contracts.py` + `server/adapters/identity_adapter.py` | Step 3 |
| Auth middleware | `src/communication/server/middleware/auth_middleware.py` + `security/token_auth.py` | Step 4 |
| Rate / idempotency / body / context middleware | `src/communication/server/middleware/*.py` | Step 5 |
| Server app factory | `src/communication/server/app_factory.py` + `server/adapters/*` | Step 6 |
| Health + Cases query endpoints | `src/communication/server/routes/health.py` + `cases_query.py` | Step 7 |
| Client ApiClient base + session + cert pinning | `src/communication/client/api_client.py` + `security/cert_pinning.py` | Step 8 |
| Cases command/query endpoints + ApiClient methods | `src/communication/server/routes/cases.py` + `client/cases.py` | Step 9 |
| Import endpoints + ApiClient methods | `src/communication/server/routes/imports.py` + `client/imports.py` | Step 10 |
| Jobs endpoints + ApiClient methods | `src/communication/server/routes/jobs.py` + `client/jobs.py` | Step 11 |
| SSE server bridge | `src/communication/server/sse/sse_bridge.py` | Step 12 |
| SSE client event stream | `src/communication/client/sse/event_stream_client.py` | Step 13 |
| /changes fallback bridge | `src/communication/server/routes/changes.py` | Step 14 |
| Upload / download endpoints + clients | `src/communication/server/routes/files.py` + `client/files.py` | Step 15 |
| Legacy /rpc compatibility shim | (per blueprint Step 16) — **N/A** in rewrite per II-07 | Step 16 — N/A |
| _RemoteModule removal gate | (per blueprint Step 17) — **N/A** in rewrite | Step 17 — N/A |
| OpenAPI schema tests | `tests/communication/test_openapi.py` | Step 18 |
| Security / failure tests | `tests/communication/test_security.py` + `test_failure.py` | Step 19 |
| Full client/server smoke test | `tests/communication/test_smoke.py` | Step 20 |

> **Steps 16-17**: per blueprint = legacy compatibility. **N/A** في rewrite-from-scratch (per `policies/01_legacy_code_policy.md` Rule-2 + II-07).

---

## 5. Steps

per `04_communication/future/01_*.md §28`:

| Step | Component | Citation |
|------|-----------|----------|
| 1 | Communication contracts + schema base | line 3929 |
| 2 | Error schema + error mapping middleware | line 3942 |
| 3 | IdentityContext boundary DTO + adapters | line 3955 |
| 4 | Auth middleware | line 3968 |
| 5 | Rate / idempotency middleware | line 3982 |
| 6 | Server app factory | line 3999 |
| 7 | First typed endpoint group — Health + Cases query | line 4012 |
| 8 | Client ApiClient base + session + cert pinning | line 4024 |
| 9 | Cases command / query endpoints + ApiClient methods | line 4038 |
| 10 | Import endpoints + ApiClient methods | line 4052 |
| 11 | Jobs endpoints + ApiClient methods | line 4065 |
| 12 | SSE server bridge | line 4078 |
| 13 | SSE client event stream | line 4092 |
| 14 | /changes fallback bridge | line 4107 |
| 15 | Upload / download endpoints + clients | line 4120 |
| 16 | **N/A** (Legacy /rpc compatibility shim — rewrite-from-scratch per II-07) | line 4135 |
| 17 | **N/A** (_RemoteModule removal gate — لا _RemoteModule في `src/`) | line 4149 |
| 18 | OpenAPI schema tests | line 4164 |
| 19 | Security / failure tests | line 4178 |
| 20 | Full client / server smoke test | line 4195 |

---

## 6. Acceptance Criteria

per `04_communication/future/01_*.md §28` per-step proven sections + `00_*.md §27` Acceptance:

### 6.1 Architecture Inputs (per `01_*.md §2`)

- [ ] HTTP API + typed Pydantic schemas + OpenAPI 3.x (per `01_*.md §6 + §7 + §25.2`).
- [ ] SSE for cross-process events (per `01_*.md §14 + §15`).
- [ ] Explicit typed ApiClient (per `01_*.md §10.1`) — ZERO `_RemoteModule`.
- [ ] Server / Client / Standalone topology (per `01_*.md §5`).
- [ ] Communication calls Application Services only (per `01_*.md §13`).
- [ ] IdentityContext explicit parameter (per `01_*.md §3.8 + §9.5 + §11.10`).
- [ ] Eventing primitive consumed via injected contracts (per `01_*.md §14.1 + §14.20`).
- [ ] Reliability primitive consumed via injected contracts (per `01_*.md §18`) — named policies.
- [ ] TLS + cert fingerprint pinning preserved (per `01_*.md §19.2 + §11.5`).
- [ ] Auth chain markers preserved (SRV-TIMING, F-024, F-039, F-040, F-014, F-003, SRV-11, F-036).
- [ ] Pairing 4-layer protection preserved (CRC32 + HMAC + Expiry + Rate-limit).
- [ ] LAN discovery preserved (UDP 8766 + magic byte filter).
- [ ] `change_log` Database-owned (per Manifest §4.13) — Communication consumes ONLY `ChangeLogReader.list_changes_since(...)` for SSE replay.
- [ ] R5-4 heartbeat split (per `01_*.md §15.3`): scheduler publishes `heartbeat.triggered`, Communication subscribes.

### 6.2 Module Size Discipline

- [ ] Per-file warning > 500 lines, failure > 800 lines (per `01_*.md §3.2`).
- [ ] Replaces current `rpc_app.py` 3,639 + `api_client.py` 2,312 lines.

### 6.3 Test Coverage

- [ ] OpenAPI schema generation tested (Step 18).
- [ ] Security failures tested (Step 19): SRV-TIMING, F-039, F-014, etc.
- [ ] Smoke test client/server end-to-end (Step 20).

---

## 7. Tripwires

| Tripwire | Mitigation in Phase 7 |
|----------|------------------------|
| **TW-04** (Outbox deferred) | Cross-process events delivered via SSE. Failure = log + counter (لا outbox table). |
| **TW-09** (anti-patterns) | Static checks: forbid `_RemoteModule`, forbid `sys.modules` monkey-patch, forbid raw SQL في Communication. |

---

## 8. Risks

| Risk | Mitigation in Phase 7 |
|------|------------------------|
| **R-08** (Persist-first change_log) | Communication has zero `append_change` call sites (per `01_*.md §15.4 + §16.13`). Communication consumes only `ChangeLogReader.list_changes_since(...)`. |

---

## 9. Static Checks / CI

### 9.1 New Static Checks (WARNING → ERROR)

per `04_communication/future/01_*.md §3.1` Forbidden Imports:

- Forbid `class _RemoteModule` (Manifest §6 anti-pattern).
- Forbid `sys.modules['modules.X'] = ...` (sys.modules monkey-patch).
- Forbid `from modules import cases_db / history_db / column_meta_db / ...` in Communication.
- Forbid `from utils import app_config / settings_db / setting_keys / local_settings / secret_store`.
- Forbid `from PyQt6` in Communication server core.
- Forbid `from utils import event_bus; event_bus.publish(...)` direct.
- Forbid `for attempt in range(N): try: ...; except: time.sleep(...)` retry patterns.
- Forbid `breaker = CircuitBreaker(...)` module-level globals.
- Forbid `from utils.circuit_breaker import CircuitBreaker` direct.
- Forbid Token / password / API key in event payload.
- Forbid Token in URL string (`?token=...`).
- Forbid Token in log line.
- Forbid `INSERT INTO change_log` SQL in Communication.
- Forbid `from apscheduler` in Communication (Scheduler is Services-side).

### 9.2 Manifest Closure Compliance

- FastAPI usage يَلتَزِم بـ `decisions/manifest_closures/01_fastapi_closure.md`.

---

## 10. Phase Completion Gate

- [ ] §6 Acceptance Criteria كلها ✅.
- [ ] Universal Quality Gates §1.1-1.9.
- [ ] phase report مَكتوب في `reports/execution/phase_07_communication_completion.md`.
- [ ] Cross-Cutting §25.2 Step 22 (Communication SSE mapping hooks) accounted for.
- [ ] Logging §30.2 Step 21 (Wire Communication to invoke Logging-owned payload builders) accounted for.

---

> **التاريخ**: 2026-05-07.
> **الحالة**: Phase 7 spec مَكتوبَة. تَنفيذ بَعد Phase 6 completion.
