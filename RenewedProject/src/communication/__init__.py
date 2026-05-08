"""Communication layer (Layer 04) package skeleton.

Phase 0 placeholder. Implementation in Phase 7 per
`reports/roadmap/phases/phase_07_communication.md`.

Source-of-Truth:
- `layers/00_FUTURE_OWNERSHIP_MANIFEST.md §4.3` (heartbeat split), §4.4 (secret_store),
  §4.13 (diagnostic endpoints), §5 (persist-first change_log).
- `layers/04_communication/future/00_*.md` (architecture — 43 architectural decisions).
- `layers/04_communication/future/01_*.md §28` (18 active build steps; 16-17 N/A in rewrite).

Responsibility (per `layers/00_INITIAL_LAYER_MAP.md §4`):
- HTTP server (FastAPI per C8 + manifest_closures/01).
- ASGI runtime (uvicorn per C9).
- HTTP client (httpx per C11).
- SSE event stream (Starlette StreamingResponse per C10).
- Pydantic v2 schemas + OpenAPI 3.x auto-generation.
- Middleware chain (auth + rate-limit + idempotency + body-size).
- IdentityContext explicit parameter (NOT ContextVars for business decisions).
- TLS + cert fingerprint pinning.
- ChangeLogReader consumption (NOT writer — Database owns writes per §15.4).

CRITICAL constraints:
- Communication calls Application Services ONLY (per §13).
- ZERO `_RemoteModule` (per §10.2 — Manifest §6 anti-pattern).
- ZERO `INSERT INTO change_log` (per §15.4 — Database owns).
- Module size: warning > 500 lines, failure > 800 lines (per §3.2).
"""
