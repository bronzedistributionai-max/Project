# 07 — Communication Evidence

## المصدر

`layers/04_communication/future/01_communication_implementation_blueprint.md` — **§28 Migration Sequencing Blueprint** (lines 3925-4205).

## §28 Steps — 20 Steps (verbatim summary)

| Step | Component | Source line |
|------|-----------|-------------|
| 1 | Communication contracts + schema base | 3929 |
| 2 | Error schema + error mapping middleware | 3942 |
| 3 | IdentityContext boundary DTO + adapters | 3955 |
| 4 | Auth middleware | 3968 |
| 5 | Rate / idempotency middleware | 3982 |
| 6 | Server app factory | 3999 |
| 7 | First typed endpoint group — Health + Cases query | 4012 |
| 8 | Client ApiClient base + session + cert pinning | 4024 |
| 9 | Cases command / query endpoints + ApiClient methods | 4038 |
| 10 | Import endpoints + ApiClient methods | 4052 |
| 11 | Jobs endpoints + ApiClient methods | 4065 |
| 12 | SSE server bridge | 4078 |
| 13 | SSE client event stream | 4092 |
| 14 | /changes fallback bridge | 4107 |
| 15 | Upload / download endpoints + clients | 4120 |
| 16 | Legacy /rpc compatibility shim | 4135 |
| 17 | _RemoteModule removal gate | 4149 |
| 18 | OpenAPI schema tests | 4164 |
| 19 | Security / failure tests | 4178 |
| 20 | Full client / server smoke test | 4195 |

## Approved Architecture Inputs (from §2 verbatim)

per `04_communication/future/01_*.md §2.1` (lines 56-81):

| القَرار | المَكان |
|---------|---------|
| HTTP API + typed schemas / OpenAPI 3.x | §6 + §7 + §25.2 — Pydantic v2 at HTTP edge + frozen dataclass internal |
| SSE for cross-process events | §14 + §15 — Sub-100ms server→client; reconnect via `Last-Event-Id` |
| Legacy `/rpc` compatibility shim only | §7.1 + §24.2 — Removal gate per §27.5 |
| `/changes` long-poll fallback only | §15.1 + §24.2 — Removal gate |
| Explicit typed ApiClient | §10.1 — Per-method explicit calls; ZERO `_RemoteModule` |
| `_RemoteModule` NOT future architecture | §5.5 + §10.2 + §24.7 — Migration-only with removal gate |
| Server / Client / Standalone topology | §5 — Configuration RoleProfile decides; Lifecycle composes |
| Client never connects to PostgreSQL | §5.5 — Topology principle non-negotiable |
| Communication calls Application Services only | §13 — Each endpoint maps to ONE Application Service method |
| IdentityContext explicit parameter (corrected) | §3.8 + §9.5 + §11.10 |
| Eventing primitive consumed via injected contracts | §14.1 + §14.20 |
| Reliability primitive consumed via injected contracts | §18 — Named policies: `COMMUNICATION_REQUEST_RETRY` + named breakers |
| TLS + cert fingerprint pinning preserved | §19.2 + §11.5 |
| `change_log` Database-owned outbox-like | §15.1 + §15.4 — SQL writes MOVED out of `rpc_app.py` to Database contract |
| R5-4 heartbeat split | §15.3 + §24.4 step 6 — scheduler publishes `heartbeat.triggered`; Communication subscribes |

## استخلاص للـ Roadmap

- **Phase 7 = Communication** = **Steps 1-15 + 18-20**.
- **Steps 16-17 N/A** (rewrite-from-scratch per II-13):
  - Step 16 = Legacy /rpc compatibility shim — لا /rpc legacy في `src/`.
  - Step 17 = _RemoteModule removal gate — لا _RemoteModule في `src/`.
- **Step 6 (Server app factory)** يَحقُن Application Services من Phase 6.
- **Step 8 (ApiClient)** يَستَخدِم cert pinning + httpx (per `decisions/baseline/C11_httpx.md`).
- **Step 12 (SSE server bridge)** + **Step 13 (SSE client)** = cross-process events transport.

## القَرارات المَدعومَة بهذا الـ Evidence

1. **Phase 7 = Communication** (Steps 1-15 + 18-20؛ Steps 16-17 N/A).
2. **Phase 7 يَعتَمِد على Phase 1, 2, 4, 6** (Eventing/Reliability + Configuration + Database ChangeLogReader + Application Services).
3. **change_log Database-owned**: Communication consumes ONLY `ChangeLogReader.list_changes_since(...)` for SSE replay (per §15.4 + Manifest §4.13).
4. **R5-4 heartbeat split**: scheduler publishes `heartbeat.triggered`، Communication subscribes (per §15.3).

## تاريخ القراءَة

2026-05-07 — Read lines 3925-4205 (verbatim summary).
