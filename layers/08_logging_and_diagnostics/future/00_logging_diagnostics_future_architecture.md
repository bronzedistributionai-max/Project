# 00 — Logging & Diagnostics Future Architecture

> **هذا الملف ليس implementation. ليس Lifecycle design. ليس Communication endpoint implementation. ليس Database design. ليس UI design. ليس audit persistence implementation. ليس refactor plan.**
>
> هَدَفه الوحيد: **حسم Logging & Diagnostics ownership + boundaries + structured logging schema + correlation model + redaction policy + diagnostic collector contracts + health/metrics schema + retention policy + acceptance criteria** قَبل أَيّ implementation step.

---

## 1. Purpose

### 1.1 What this file is

This file defines the **future architecture** for the Logging & Diagnostics layer (`08_logging_and_diagnostics`). It is consumed by the future Logging Implementation Blueprint (next step) and by reviewers verifying that observability concerns stay inside this layer.

### 1.2 What `current/` revealed

Per `current/16_logging_and_diagnostics_current_preservation_summary.md` + the 15 detail reports, the current Logging surface:

- 3 logging files (`utils/logger.py` 441 lines, `utils/sentry_setup.py` 344 lines, `utils/diagnostic.py` 141 lines).
- 2 standalone scripts (`scripts/audit_temporary_diagnostics.py` 272 lines, `scripts/dr_drill.py` 280 lines).
- 3 HTTP endpoints — `/diagnostic`, `/metrics`, `/health` — physically inside `server/rpc_app.py` (Communication file). Marked `V-LCH-01..03` boundary violations.
- Sentry initialization, DIAG-HTTPS tracer, SHOW-SPY tracer, `_global_excepthook` — all inside `main.py` (Lifecycle file).
- `history_db.py` (Database file) emits `AUDIT_LOG_FAILURE` + `DB_HEALTH_DEGRADED` events — Logging-flavored alerts physically owned by Database.
- Module-level globals as authoritative state: `_logger_initialized`, `_enabled`, `_release`, `_init_error`, `_SENTRY_INIT_LAST_OUTCOME`, `_EARLY_CLIENT_CONFIG_BROKEN`, `_EARLY_INSTALL_OUTCOME`.
- Marker registry chaos: F-NN, R-NN, MAIN-NN, LOG-NN, SENT-INV-NN, DIAG-INV-NN, METR-INV-NN, HEALTH-INV-NN, HOOK-INV-NN, AUD-INV-NN, DRD-INV-NN, SRV-NN, BUG-NN, H-NN, LCH-NN, Batch NN/Snake.md X.Y, Patch N (#M), error.md #N, correct.md #N, LIM-NN, TW-NN, ISSUE-LOG-NN, V-LCH-NN, V-IMP-NN, V-DUP-NN.
- Strong invariants worth preserving: 22 Logging-owned guarantees (LOG-INV-01..11, SENT-INV-01..10, DIAG-INV-01..08, METR-INV-01..05, HEALTH-INV-01..03, HOOK-INV-01..03, AUD-INV-01..04, DRD-INV-01..05).
- Strong cross-layer entanglements: F-044 atomic init_error, SRV-04 metrics lock-pair, F-010 /health auth, R6-13 init error visibility, MAIN-13 Sentry threads frame scrub, F-001 _persisted_seq, F-13 monotonic_ts, F-018 signal-bridge, R2-9 ContextVars, R4-8 ip_address column, BUG-06/F-15 audit alert latch, F-07 cleanup skip, H-06 reset on success.

This file translates those facts into an architectural shape that **separates ownership** without losing any of the 22+ load-bearing behaviors.

### 1.3 What this file decides

1. **Audit vs Logging vs Diagnostics vs Health vs Metrics vs User-visible errors** — definitions and ownership boundaries (§2 + §6 + §7).
2. **Structured logging schema** — JSONL machine-readable + optional human-readable console (§9).
3. **Correlation / trace context model** — `request_id`, `correlation_id`, `event_id`, `job_id`, `import_session_id` (§10).
4. **Redaction policy** — closed-list secrets table + path tokens + free-text scrub + recursive walking, applied **before** any sink (§11).
5. **Diagnostic collector registry** — read-only collectors per layer with timeouts + failure isolation + size limits (§12).
6. **Health / readiness / liveness model** — Logging owns model + collectors; Communication exposes endpoint; Lifecycle uses it for boot ordering; UI displays (§13).
7. **Metrics model** — counters / gauges / histograms with closed-list label dimensions; PII-free; in-process for first impl (§14).
8. **Exception / error reporting model** — typed errors vs unexpected exceptions; UI mapping vs external reporting; redaction before send (§15 + §16 + §26).
9. **External reporting (Sentry) policy** — opt-in with redaction guarantee; fail-closed if scrubber unavailable (§16).
10. **Retention / rotation / log storage** — separate channels (`app.log`, `rpc.log`); rotation resilient under Windows file lock; sink locations per topology (§17).
11. **Topology observability** — server / client / standalone differences with explicit cross-process correlation via `correlation_id` (§18).
12. **Eventing integration** — Logging consumes typed operational events; never publishes domain events (§19).
13. **Reliability integration** — Logging observes retry/circuit-breaker/timeout transitions; never owns retry state (§20).
14. **Jobs / scheduler / worker observability** — Logging observes job lifecycle; never executes jobs (§21).
15. **Import / export / file diagnostics** — Logging records technical context; never owns import logic or file write (§22).
16. **Security event logging** — failed auth, token rotation, cert mismatch, rate-limit hits, path traversal rejection, admin actions — taxonomy and redaction (§23).
17. **DR drill / backup verification observability** — Logging observes verification results; ownership of execution = Operations / Lifecycle (open per Manifest §7.4) (§24).
18. **Diagnostic endpoints boundary** — Logging provides payload builders + collector registry; Communication exposes routes; Configuration controls enablement; Identity/RBAC controls permissions (§25).
19. **User-facing error boundary** — Logging records technical detail with `diagnostic_id`; UI shows safe message + diagnostic_id; raw stack trace never reaches UI (§26).
20. **Marker / incident registry** — `LOG-NN` namespace; deprecation rule; markers are not substitutes for tests (§27).

### 1.4 What this file does NOT do

- ❌ Does NOT write Python code, logger setup, diagnostic endpoints, Sentry setup, collectors, tests, migrations, schemas, or task patches.
- ❌ Does NOT modify `current/` reports.
- ❌ Does NOT modify any other approved `future/` file (Database / Configuration / BL / Services / Communication / UI / Cross-Cutting Primitives / governance).
- ❌ Does NOT redesign Database, Configuration, Business Logic, Services, Communication, UI, or Lifecycle.
- ❌ Does NOT decide HTTP routing (Communication owns routes per Manifest §4.13).
- ❌ Does NOT decide audit persistence schema (Database owns per Manifest §4.1).
- ❌ Does NOT decide retry/circuit-breaker behavior (Cross-Cutting Primitives owns).
- ❌ Does NOT decide Lifecycle boot order (Lifecycle/future owns).
- ❌ Does NOT pick external reporting tools (Sentry vs alternatives) — that is left as an explicit open question per Manifest §7.4.
- ❌ Does NOT pick a metrics backend (Prometheus / OpenTelemetry / etc.) — left open per Manifest §7.4.
- ❌ Does NOT decide DR drill final owner — confirmed by Batch 16 as Services & Jobs / MaintenanceService per Manifest §4.14. Logging owns reporting only.

### 1.5 Audience

- Reviewers verifying ownership splits proposed by Manifest §4.1 (audit), §4.13 (diagnostic/metrics/health), §4.14 (DR drill), §4.15 (DIAG-HTTPS).
- The future Logging & Diagnostics Implementation Blueprint author (next step after approval).
- Cross-layer reviewers (Database, Communication, Configuration, Services, UI, Lifecycle) verifying their layers consume the Logging contracts correctly.

### 1.6 Approval gate

This file is a **proposal**. It MUST NOT be acted on (no code written, no files moved, no tests added) until the user explicitly approves via the chat interface. See §32 Closure.

### 1.7 Mandatory cross-references

This file consumes the following approved governance and future contracts and MUST NOT redefine them:

| Approved file | Consumed for |
|---------------|--------------|
| `00_NAVIGATION_GUIDE.md` | Layer navigation + cross-reference rules |
| `00_INITIAL_LAYER_MAP.md` | Logging is layer 8; closed-by-default scope |
| `00_current_quality_review.md` | Current weaknesses + risks |
| `00_FUTURE_OWNERSHIP_MANIFEST.md` | §4.1 audit split, §4.13 diag/metrics/health split, §4.14 DR drill, §4.15 DIAG-HTTPS, §5 cross-layer invariants, §6 anti-patterns, §8 marker conventions |
| `00_FUTURE_ARCHITECTURE_RULES.md` | Forbidden direct calls, dependency direction, 5 mandatory sections, Globals + Comment-only Contracts rule |
| `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md` | Eventing primitive (subscribe to typed events) + Reliability primitive (subscribe to retry/CB events) — Logging consumes, never re-implements |
| `02_database/future/*` | typed DTOs only; audit storage owner; change_log owner; diagnostic snapshots via approved read-only contracts |
| `06_configuration_and_identity/future/*` | typed logging/diagnostic settings; SecretProvider for token-style secrets; IdentityContext shape; never read raw `app_config` / `settings_db` / `setting_keys` / `local_settings` / `secret_store` |
| `03_business_logic/future/*` | BL is pure deterministic; Logging never calls BL; Logging records BL outcomes via observation |
| `05_services_and_jobs/future/*` | Application Service surface; job lifecycle events; dead-letter events; CancelToken / ProgressCallback contracts |
| `04_communication/future/*` | HTTP/SSE transport; ApiClient; SSE events; auth + token rotation; pairing; cert pinning; `/health`, `/metrics`, `/diagnostic` route exposure |
| `01_ui/future/*` | UiServiceGateway; user-facing error display; tray icon state; banner state |

---

## 2. Core Definitions

> **هذا قِسم إِلزامي. الفَرق بين log / audit / diagnostic / health / metric / trace / user-error / developer-exception / security-event / operational-event = أَساس القَرار في كل قِسم لاحِق.**

### 2.1 Log

A **timestamped, structured record of an operational event** emitted by application code, intended for **operator observation**.

- Mutable in scope: emitted by any layer.
- Not legally binding.
- Subject to retention / rotation / deletion (§17).
- Must NOT contain secrets, raw business payloads, or PII as identifiers (§11).
- Format: structured (JSON Lines preferred per §9.4), with optional human-readable console adapter.
- Examples: `setup_logging completed`, `circuit_breaker.opened state=OPEN reason=...`, `import.session.started session_id=...`, `notification.dispatch.failed reason=...`.

### 2.2 Audit record

A **legally / forensically meaningful record of a domain change**, persisted by Database via approved Application Service contracts.

- Append-only (no UPDATE / DELETE on existing rows).
- Survives hard delete of the original entity (per Manifest §5 "audit survives hard delete" — `case_id_snapshot` denormalization).
- Per-changed-field granularity preserved (current §1.4 — 3 fields changed → 3 audit rows).
- Atomic with the business operation (audit row written within same DB transaction; rollback on failure).
- Examples: case created, case updated (per field), case soft-deleted, case restored, case purged, settings changed, pairing accepted, role changed.

**Logs are NOT audit records.** Audit records are NOT debug logs.

### 2.3 Diagnostic report

A **read-only snapshot of system state** assembled on demand for support / troubleshooting.

- Static at the moment of capture.
- Composed from registered collectors (§12).
- Redacted before exposure (§11).
- Bounded in size (§12.6).
- Never mutates state.
- Examples: diagnostic bundle JSON, `/diagnostic` endpoint response, support package zip.

### 2.4 Health status

A **machine-readable operational state** of the running process, computed from dependency-specific health checks.

- Discrete values: `OK`, `DEGRADED`, `UNHEALTHY`, `STARTING`, `STOPPING` (§13).
- Per-dependency component states aggregated into overall.
- Answer to "is this process serving requests correctly right now?".
- Examples: DB reachable + writable, Communication accepting requests, scheduler running, log sinks writable.

### 2.5 Readiness status

A **subset of health** indicating whether the process is ready to **accept new work**.

- Used by Lifecycle for boot ordering (server waits for DB + Configuration before opening port).
- Used by Communication for `503 Service Unavailable` until ready.
- `READY` = liveness + dependency readiness; `NOT_READY` = init in progress / init failed (per R6-13 / F-044).

### 2.6 Liveness status

A **process-alive heartbeat** indicating the process has not deadlocked or crashed.

- Independent of dependencies.
- Used by external supervisors / orchestration to decide restart.

### 2.7 Metric

An **aggregate signal** of system behavior over time, suitable for dashboards / alerting.

- Counters (monotonically increasing): `tradem_change_log_seq_total`, `tradem_jobs_started_total`.
- Gauges (point-in-time): `tradem_change_log_ring_size`, `tradem_db_volume_free_fraction`.
- Histograms / timers (latency / size distribution).
- Labels MUST be low-cardinality and PII-free (§14.5).
- Not a business record; metrics may be sampled, aggregated, or dropped.

### 2.8 Trace / correlation

A **chain of causally related operations across processes / threads / events**, identified by stable IDs.

- `request_id` — per inbound HTTP request (Communication owns assignment).
- `correlation_id` — chain across processes (client request → server Application Service → background job → published event → client subscriber); equal across the chain.
- `event_id` — per published event instance (Cross-Cutting Eventing owns).
- `job_id` — per scheduler / WorkerPool job instance.
- `import_session_id` — per import wizard run.
- `diagnostic_id` — per error surfaced to user (§26).

These IDs MAY appear in logs and diagnostics; they are never authority for decisions.

### 2.9 User-visible error

A **safe, user-friendly message** rendered by UI when an operation fails.

- Translated for the locale.
- Carries a `diagnostic_id` the user can quote to support.
- NEVER exposes raw stack trace, raw exception class, raw SQL, raw file paths, secrets, or internal field names.
- Mapped from typed Service errors (per Communication §20.1 + UI §19.1).

### 2.10 Developer exception

A **technical exception object** captured by the process for operator / developer analysis.

- Full traceback (after redaction per §11.7).
- Class name, message, frames, locals stripped (`include_local_variables=False` per SENT-INV-03).
- Sent to log sinks + optionally to external reporting (§16).
- Never sent to UI as raw payload.

### 2.11 Security event

A **discrete record of a security-relevant action or rejection**.

- Failed authentication, failed authorization, token rotation, token revocation, cert mismatch, pairing invite verification failure, rate-limit hit, suspicious payload, path traversal rejection, request-too-large rejection, diagnostic access denied, admin action (§23).
- Logged with security-event taxonomy.
- Must NOT include the secret value being attempted.
- Must NOT enable brute-force timing inference (use generic external messages).

### 2.12 Operational event

A **typed event published by Eventing** that Logging subscribes to for observability.

- Examples: `cases.added`, `import.completed`, `circuit_breaker.opened`, `db.health_degraded`, `dead_letter.added` (§19.6).
- Logging consumes; never publishes domain events.
- Taxonomy owned by Cross-Cutting Eventing + per-layer event names registered there.

### 2.13 Mandatory boundary statements

- **Logs are NOT legal/business audit records.** Audit records are NOT debug logs.
- **Diagnostics are read-only snapshots.** A diagnostic collector that mutates state = architectural violation (§12.10).
- **Health is machine-readable operational state.** UI rendering of health = UI responsibility (§13.6 + §26).
- **UI error messages are NOT raw logs.** Stack traces in UI = privacy / safety violation (§26.4 + §29).
- **Metrics are aggregate signals, not business records.** Replacing audit with metrics = legal compliance loss.

---

## 3. Current Lessons

> **مَصدَر**: `current/16` preservation summary + `current/01-15` detail reports + code spot-checks at the cited line numbers. Per `00_FUTURE_ARCHITECTURE_RULES.md §5`, this section reads from `current/` first; code is consulted only to verify ownership/architecture decisions.

### 3.1 Strengths to preserve

#### 3.1.1 Logger foundation
- **LOG-INV-01/02 idempotent + thread-safe `setup_logging`** — `_setup_lock` wraps full init; `_logger_initialized` sentinel set at the END (lines 391-394). Preserved at logger construction contract (§9.10).
- **LOG-INV-03 fail-loud startup** (F-002 / F-003) — `LoggingSetupError` (NOT OSError) → native `MessageBoxW` → `sys.exit(1)`. Preserved as Lifecycle entry-point contract (§9.11 + §17.4).
- **LOG-INV-04 at-least-one-observable** — boot fails if no usable handler attached. Preserved at logger contract (§9.10).
- **LOG-INV-06 RPC channel + `propagate=False`** (R2-6) — separate `rpc.log` (50MB × 10 backups) prevents flooding `app.log`. Preserved at sink architecture (§17.2).
- **LOG-INV-09 side-effect-free import** (F-008) — `mkdir LOGS_DIR` happens inside `setup_logging`, NOT at module import. Preserved at logger contract (§9.10).
- **LOG-INV-10 rotation resilience** (Batch 08 / Snake.md 7.17 + LOG-01) — `_RetryRotatingFileHandler` with 5 retries × 100ms + 10s cooldown + 3× emergency multiplier; survives Windows file-lock briefly held by AV. Preserved at sink contract (§17.5).
- **LOG-INV-11 LoggingSetupError NOT OSError** — caller can distinguish unrelated OS errors. Preserved at error taxonomy (§15.4).
- **R6-14 threadName format** — concurrent worker traces separable. Preserved at log record schema (§9.2).
- **LOG-INV-08 PIL silenced** — third-party library noise filtered. Preserved as default logger config (§9.13).

#### 3.1.2 External reporting (Sentry) safety
- **SENT-INV-01 opt-in** — Sentry initialization requires both `error_reporting_enabled: true` AND non-empty `sentry_dsn`. Preserved at policy (§16.2).
- **SENT-INV-02 6-layer PII scrub** — `_scrub_event_core` runs before any send. Preserved at scrubber contract (§16.5).
- **SENT-INV-03 `include_local_variables=False`** (Batch 05 / Snake.md 7.14) — frame locals never leave process. Preserved at SDK config (§16.5).
- **SENT-INV-04 defensive scrubber wrapper** (Snake.md 7.15) — scrubber crash → minimal placeholder, NOT event drop. Preserved at scrubber contract (§16.6).
- **SENT-INV-05 per-install 256-bit salt** (F-008) — `secrets.token_hex(32)` in `local_settings.json`; replaces public-literal `'trademarkmonitor-v1'`. Preserved at user-hash contract (§16.8).
- **SENT-INV-06 skip set_user on salt failure** (F-008) — degrade safely; never send user identifier without salt. Preserved at user-hash contract (§16.8).
- **SENT-INV-07 capture never crashes** — `try/except` wrap; no-op if not enabled. Preserved at Sentry adapter contract (§16.7).
- **SENT-INV-09 256-char regex bound** — `_QUOTED_PAYLOAD_PATTERN` upper-bounded to prevent catastrophic regex. Preserved at scrubber contract (§16.5).
- **MAIN-13 threads frame scrub** — applied to `event['threads']` (legacy SDK leakage path). Preserved at scrubber contract (§16.5).
- **SENT-INV-10 KNOWN LIMITATION inline tripwire** — partial-state warning when `failed:*` precedes `initialized`. Preserved at outcome state machine (§16.10).

#### 3.1.3 Diagnostic redaction
- **DIAG-INV-02 path redaction longest-first / case-insensitive / idempotent** (Batch 05 / Snake.md 7.19) — `_build_redaction_map` sorted longest-first; `redacted.lower().find(prefix.lower())` + manual splice (no regex escape needed); idempotent because `{BASE_DIR}` token cannot re-match. Preserved at redactor contract (§11.4).
- **DIAG-INV-03 `redact_text` public for UI manual reports** (F-008 2026-04-24) — UI manual report path uses same scrubber as transport; AST guard test ensures public surface preserved. Preserved at redactor contract (§11.5).
- **DIAG-INV-06 recursive walking** — dict / list / tuple walked; Preserved at redactor contract (§11.6).
- **DIAG-INV-07 non-string preservation** — non-string passes through unchanged; no accidental coercion. Preserved at redactor contract (§11.6).
- **DIAG-INV-05 no business data** — diagnostic payload excludes business field values. Preserved at collector contract (§12.5 + §11.3).
- **DIAG-INV-01 transport-agnostic facade** (R7-5) — `fetch()` selects local vs remote per `app_config.role()`. Preserved with Gateway facade (§25.2 + §12.7).

#### 3.1.4 Metrics + health
- **SRV-04 metrics lock-pair** (METR-INV-01) — `_persist_lock + _changes_lock` snapshot prevents `seq > log_size` false alarms. Preserved at metrics collector contract (§14.6) — the **collector** owns lock acquisition; lock primitives still owned by Communication.
- **METR-INV-04 OpenMetrics format** — `# HELP / # TYPE gauge / value` text format; auth-gated. Preserved at metrics rendering contract (§14.7).
- **METR-INV-05 auth-gated** — bearer token required to scrape `/metrics` (rate-limit bucket prevents unauth scans). Preserved at endpoint contract (§25.3) + canonical Endpoint Access Matrix at Communication architecture §23.12.3 (BEARER tier on `/api/v1/metrics`; Configuration cannot relax). Batch 19C / FC-0004 reconciles the earlier "auth-optional" wording in Communication.
- **METR-INV-02 no new metrics counters** — closed list (9 gauges currently). Preserved as design rule: "no high-cardinality labels" (§14.5).
- **HEALTH-INV-01 atomic init_error** (F-044 / correct.md #11) — `_init_error_lock` wraps both read and write. Preserved at health collector contract (§13.4 + §13.7).
- **HEALTH-INV-02 init error propagation to /rpc** (R6-13) — server up but DB init failed → 503 with `RuntimeError("Server not ready")`. Preserved at endpoint contract (§13.5 + §25.3).
- **HEALTH-INV-03 auth-gated /health** (F-010) — bearer required on the rich `/health` (combined detailed) endpoint; prevents unauth version + init-error info leak. Preserved at endpoint contract (§25.3) + canonical Endpoint Access Matrix at Communication architecture §23.12.3 (BEARER tier on `/health` rich body). Batch 19C / FC-0004 clarifies the public/private split: `/health/live` + `/health/ready` are PUBLIC-MINIMAL probes whose closed-shape bodies carry NO version / init_error / dependency details — F-010's intent (no info leak) is preserved because the public probes carry no sensitive fields. The bearer-gated `/health` rich body remains the only surface with version + init_error + dep status.

#### 3.1.5 Excepthook
- **HOOK-INV-01 two-stage excepthook** — module-level handler at import time; main-level handler at app start. Preserved at process-level contract (§15.6).
- **HOOK-INV-02 KeyboardInterrupt preservation** — `KeyboardInterrupt` always delegates to original / system excepthook. Preserved at handler contract (§15.6).
- **HOOK-INV-03 Sentry forward never crashes app** (Patch 1 #23) — `try/except` around forward; main-level handler always delegates to original last. Preserved at handler contract (§15.6).

#### 3.1.6 Audit script + DR drill (operational tools)
- **AUD-INV-01..04 audit script** — process-level enforcement; exit codes 0/1; main.py NOT exempt; no `# noqa` escape hatch. Preserved as operational guard (§29.7).
- **DRD-INV-01..05 DR drill** — read-only; constant-memory copy via `shutil.copyfile` (Batch 08 / Snake.md 7.13); WAL/SHM siblings copied (Snake.md 7.12); `PRAGMA wal_checkpoint(TRUNCATE)`; distinct exit codes 0/1/2. Preserved at verification contract (§24.4 + §24.6). Execution ownership = Services & Jobs / MaintenanceService per Manifest §4.14 (confirmed Batch 16); Logging consumes verification result only.

#### 3.1.7 Audit observability (currently inside Database)
- **BUG-06 / F-15 audit alert atomic latch** — `_alert_shown` latch + rollback on publish failure prevents duplicate `audit_log.failure` events (canonical event name per Cross-Cutting §6.1, **Semantic A only** per Batch 19F split — audit-row WRITE threshold; legacy macro `AUDIT_LOG_FAILURE` maps to this canonical name per Cross-Cutting Blueprint §7.4). Preserved as alert mechanism contract (§7.6); ownership split per Manifest §4.1: Database owns row storage; Logging owns alert semantics. **Per Batch 19F**: orphan-reconciliation alerts (Semantic B) live on a separate event `maintenance.orphan_reconciliation_failed` published by Services/MaintenanceService — Logging subscribes to BOTH events with separate handlers.
- **H-06 reset on success** — alert flag resets when audit write succeeds; future failures surface again. Preserved at alert mechanism contract (§7.6).
- **F-07 cleanup skip alert** — `_consecutive_skips ≥ 3` → `DB_HEALTH_DEGRADED` event. Preserved at health alert contract (§7.6 + §13.4).
- **R4-8 / R2-9 ContextVars `current_user` / `current_ip`** — Communication writes via middleware; Database reads in audit enrichment; stored in `history_log.ip_address` column. Preserved per Communication §11.10 corrected: ContextVars are **migration / Logging-correlation only**; identity authority is explicit IdentityContext (§10.5).

#### 3.1.8 Operational tracing
- **DIAG-HTTPS tracer 2026-04-20** — process-wide monkey-patch on `urllib3.HTTPConnectionPool._new_conn`; logs ERROR for non-loopback hosts. Preserved as **temporary diagnostic** with cleanup condition per Manifest §4.15 (§24.10).
- **SHOW-SPY tracer F-01 R3** — `TRADEM_SHOW_SPY` env-gated; DEBUG-level eventFilter on `QEvent.Show` toplevel widgets. Preserved as opt-in diagnostic (§22.7).

### 3.2 Weaknesses to remove

#### 3.2.1 Boundary violations (HIGH severity)

- **V-LCH-01: `_build_diagnostic_payload` lives inside `server/rpc_app.py:1351-1413`** (Communication file). Mixes payload schema + diagnostic semantics with HTTP transport. Per Manifest §4.13: split — Communication owns route + auth + transport; Logging owns payload schema + redaction policy. **Future**: Logging defines `DiagnosticPayloadBuilder` Protocol; Communication's route handler invokes the Logging-owned builder (§12 + §25).
- **V-LCH-02: `_build_metrics_text` lives inside `server/rpc_app.py:1424-1552`** + 9 manual lock acquisitions read internal Communication state. Per Manifest §4.13 split: Communication owns route + auth; Logging owns metrics schema + label policy + lock-coordination contract. **Future**: Logging defines `MetricsCollector` Protocol; Communication exposes registered metrics through approved snapshot contract (§14).
- **V-LCH-03: `/health` route lives inside `server/rpc_app.py:1574-1592`** (the route definition). Per Manifest §4.13 split: Communication owns route exposure; Logging owns health model + per-dependency aggregation + status taxonomy; Lifecycle owns init-state setter (`set_init_error`). **Future**: Logging defines `HealthAssessor` Protocol; Communication exposes; Lifecycle calls setter (§13).
- **V-LCH-04: `history_db.py` (Database file) emits `AUDIT_LOG_FAILURE` + `DB_HEALTH_DEGRADED`** — Logging-flavored alerts physically owned by Database. Per Manifest §4.1: split — Database owns row storage + transactional inclusion + tombstone-survival; Logging owns audit/forensics semantics + observability/failure alert contract. **Future**: Database emits typed events via Cross-Cutting Eventing; Logging subscribes; Logging owns alert taxonomy (§7).

#### 3.2.2 Lifecycle entanglement (HIGH severity)

- **`main.py` 3,015 lines** mixes Logging concerns: `_global_excepthook` (lines 551-568, 2973-2991), Sentry init (lines 2250-2473), DIAG-HTTPS tracer (lines 2403-2430), SHOW-SPY tracer (lines 2570-2594), `LoggingSetupError` MessageBox handler (lines 2365-2400). Per Manifest §6 anti-pattern row "logging/diagnostics داخل Lifecycle main.py": Lifecycle owns boot timing only; Logging owns semantics. **Future**: Logging exposes a `LoggingBootstrap` Protocol / module; Lifecycle's composition root invokes it at the appropriate boot step (§17.4 + §9.11).

#### 3.2.3 utils → server / modules direct imports (MEDIUM)

- **V-IMP-01: `utils/diagnostic.py:114-141 fetch()` imports `server.rpc_app`** (defer-loaded inside function body) for in-process diagnostic build. Cross-layer reverse import (utils foundation → server vertical). **Future**: Diagnostic facade consumes a typed `DiagnosticSource` Protocol injected via Lifecycle composition (§12.7).
- **V-IMP-02: `utils/diagnostic.py:114-141 fetch()` imports `modules.api_client`** for client-mode HTTP fetch. Same reverse-direction issue. **Future**: same `DiagnosticSource` Protocol; concrete implementations: in-process source (server/standalone) + remote source (client) (§12.7).
- **V-IMP-03: `server/rpc_app.py:1403` imports `utils.logger.RPC_LOG_PATH`** for size enrichment in `_build_diagnostic_payload`. **Future**: Logging exposes `LogSinkInfoProvider` Protocol; rpc.log size becomes a registered diagnostic collector (§12.4).
- **V-IMP-04: `ui/settings_window.py:843-844` imports `LOG_PATH, DB_PATH, BACKUPS_DIR, BASE_DIR`** directly from utils. **Future**: UI consumes a typed `DiagnosticView` from Configuration via UiServiceGateway (UI §16); the path values are not surfaced to UI as raw strings (§11.3 — paths are tokens).
- **V-IMP-05: `utils/sentry_setup.py:195` imports `utils.local_settings`** to read salt; reads `os.environ.get('TRADEM_SENTRY_SALT')` directly. **Future**: Sentry adapter consumes typed Configuration (§16.8) and Configuration's SecretProvider for salt management (per Configuration §6).
- **V-IMP-06: `utils/sentry_setup.py:202-203` reads `getpass.getuser()` directly**. **Future**: user identifier supplied by IdentityContext (per Communication §11.10 corrected) (§16.8).

#### 3.2.4 Module-level globals as authoritative state (MEDIUM)

Per Architecture Rules §7.1:
- `utils/logger.py:62 _logger_initialized` — sentinel for idempotency.
- `utils/sentry_setup.py:25-26 _enabled, _release` — module state.
- `main.py:_SENTRY_INIT_LAST_OUTCOME, _EARLY_CLIENT_CONFIG_BROKEN, _EARLY_INSTALL_OUTCOME` — outcome state machine.
- `server/rpc_app.py:57-58 _init_error, _init_error_lock` — health state.
- `manual globals()['_logger_initialized'] = True` (`utils/logger.py:393`) — idiom-violating mutation.

**Future**: each module-level state becomes either (a) a private attribute on a typed adapter / collector / bootstrap object owned by a single layer, or (b) explicit shared state declared in a contract with a named owner (§9.12 + §13.7 + §16.10). The manual `globals()[...] = True` mutation is removed.

#### 3.2.5 Ad-hoc logging idioms (MEDIUM)

- **No structured log schema** — every log line is a free-form `f"..."` string. Scraping requires regex per call-site. **Future**: structured records with closed schema (§9.2).
- **No correlation IDs in logs** — `request_id` written only in some paths; `correlation_id` not propagated end-to-end. **Future**: correlation propagation contract (§10).
- **Markers as comments** (LOG-NN, F-NN, SENT-INV-NN, etc.) — invariants live in inline comments, not in tests. Per Architecture Rules §7.2: comment-only invariants are forbidden. **Future**: marker registry with deprecation rule + acceptance-test linkage (§27).

#### 3.2.6 Marker overload (MEDIUM)

Current marker namespaces: F-NN, R-NN, MAIN-NN, LOG-NN, SENT-INV-NN, DIAG-INV-NN, METR-INV-NN, HEALTH-INV-NN, HOOK-INV-NN, AUD-INV-NN, DRD-INV-NN, SRV-NN, BUG-NN, H-NN, LCH-NN, Batch NN/Snake.md X.Y, Patch N (#M), error.md #N, correct.md #N, F-08 P4, DIAG-HTTPS-2026-04-20, LIM-NN, TW-NN, ISSUE-LOG-NN, V-LCH-NN, V-IMP-NN, V-DUP-NN.

Same marker ID is sometimes reused across unrelated concerns (e.g., MAIN-13 referenced for both Lifecycle atexit and Sentry threads scrub). **Future**: per-layer namespace per Manifest §8 — Logging uses `LOG-NN` only; cross-layer markers cite the Manifest entry, not a Logging marker (§27.4).

#### 3.2.7 Diagnostic + endpoint mixed ownership (MEDIUM)

- **DIAG-HTTPS tracer mirror** — `main.py:2403-2430` (process-wide install) + `api_client.py:351-401` (client-side mirror). Two sentinels in two files (`_GLOBAL_HTTP_TRACE` + `_DIAG_HTTPS_TRACE_INSTALLED`). Per Manifest §4.15: Logging owns semantics + cleanup condition; installation hooks may live in Lifecycle / Communication adapters. **Future**: tracer contract owned by Logging; install / uninstall hooks invoked by Lifecycle / Communication (§24.10).
- **DR drill in `scripts/dr_drill.py`** uses `logging.basicConfig` (lines 44-47) — bypasses `utils.logger`. Per Manifest §4.14 (confirmed Batch 16): execution owner = Services & Jobs / MaintenanceService. Standalone Task Scheduler entry-point script may invoke MaintenanceService directly — this is a legitimate process boundary (separate process; the script's own `logging.basicConfig` is acceptable for that boundary). **Future**: Logging consumes verification result only (§24); execution body lives in Services & Jobs / MaintenanceService.

#### 3.2.8 Endpoint enrichment leaks abstractions (LOW)

- **`_build_metrics_text:1539` reads `_db._db_path`** directly to compute disk-volume free fraction. Database internal attribute access. **Future**: DB volume free is a registered diagnostic collector with explicit contract input (§14.6).
- **`_build_diagnostic_payload` imports `BACKUPS_DIR`** (line 1381) directly. **Future**: backup metadata collector consumes Configuration contract (§12.4).

#### 3.2.9 Retention / log rotation ambiguity (LOW)

- Rotation max sizes (5MB × 3 for app.log; 50MB × 10 for rpc.log) hardcoded in `utils/logger.py:41-44`. **Future**: rotation policy is configurable via Configuration (§17.5); defaults preserved.
- No retention policy beyond rotation backup count (3 vs 10). **Future**: explicit retention policy + sink-archive lifecycle (§17.6).

#### 3.2.10 Privacy gaps in scrubber closed lists (LOW)

- `_SENSITIVE_KEYS` in Sentry (21 keys) is closed list — new payload field with PII silently leaks until added.
- Path redaction map only covers 4 env vars + `BASE_DIR` — new path-style env var silently leaks.
- 256-char regex bound — longer adversarial input may escape free-text scrub.
- No fuzz tests for scrubber.

**Future**: scrubber closed lists are versioned + audited; AST guards extended; regular fuzz test suite added (§11.10 + §28.4).

### 3.3 Historical bugs to remember

The following incidents drove design decisions that this future architecture preserves. Each entry: marker, what failed, what was fixed, and the future preservation point.

| Marker | What failed | What was fixed | Future preservation |
|--------|-------------|----------------|---------------------|
| **F-002 / F-003** | `LOGS_DIR.mkdir` unwrapped → silent process death in frozen `console=False` | Unified `LoggingSetupError` + native `MessageBoxW` + `sys.exit(1)` | §9.11 + §17.4 fail-loud bootstrap contract |
| **F-008 (logger)** | `import utils.logger` created directory at module-load — bad on first install | mkdir moved into `setup_logging` | §9.10 side-effect-free import contract |
| **F-008 (sentry)** | Public-literal salt `'trademarkmonitor-v1'` → dictionary recovery vulnerability | Per-install 256-bit salt in `local_settings.json` + AST guard test | §16.8 user-hash contract |
| **F-008 (diag)** | Settings window manual report bypassed redaction → Windows username leak | `redact_text` exposed publicly + AST guard test | §11.5 public redactor contract |
| **MAIN-12** | Third-party `basicConfig()` populated `root_logger.handlers`, silencing our setup | Own sentinel `_logger_initialized` | §9.10 idempotency contract |
| **LOG-01** | 60s cooldown → minutes of growth during AV brief locks | Reduced to 10s + 3× emergency multiplier | §17.5 rotation resilience contract |
| **Snake.md 7.17** | Windows file lock → silent rotation halt forever | `_RetryRotatingFileHandler` with retry + cooldown | §17.5 rotation resilience contract |
| **Snake.md 7.18** | Concurrent `setup_logging()` duplicated handlers → every log written twice | `_setup_lock` wraps full init | §9.10 thread-safe init contract |
| **Snake.md 7.14** | `row` dict frame-locals leaked to Sentry | `include_local_variables=False` + frame vars overwrite | §16.5 SDK config contract |
| **Snake.md 7.15** | Scrubber crash → Sentry drops event entirely | Defensive `_scrub_event` wrapper → minimal placeholder | §16.6 defensive scrubber contract |
| **MAIN-13 (Sentry)** | Legacy SDK thread dumps leaked frame locals | `_scrub_frames` applied to `event['threads']` too | §16.5 scrubber contract |
| **SRV-04** | Metrics scrape between seq-increment and log append → false alarms | Lock-pair `_persist_lock + _changes_lock` snapshot | §14.6 metrics-snapshot consistency contract |
| **F-044 / correct.md #11** | `/health` status + reason inconsistent during init_error clear | `_init_error_lock` wraps both read and write | §13.7 atomic health-state contract |
| **F-13** | Missing `monotonic_ts` treated as `-inf` → silent dedup disable | WARNING log surfaces missing producer | §19.10 event observability contract |
| **R6-13** | Server up but DB init failed → silent partial degradation | `set_init_error` + 503 on `/rpc` + `status='error'` on `/health` | §13.5 + §25.3 init-error visibility contract |
| **F-010** | `/health` unauth-leaked version + init error info | Bearer token required | §25.3 endpoint auth contract |
| **R2-6** | RPC traffic flooded `app.log` → rotation rate exploded | Separate `rpc.log` channel + `propagate=False` + 50MB×10 | §17.2 sink separation contract |
| **R6-14** | Concurrent worker traces inseparable | `threadName` added to RPC format | §9.2 log record schema |
| **F-01 R3** | SHOW-SPY always-on at WARNING level → buried real warnings | Env-gated + DEBUG-level + audit script | §22.7 opt-in diagnostic contract |
| **Snake.md 7.12** | DR drill `integrity_check` passed on pre-WAL snapshot, masking corruption | Copy `-wal` + `-shm` siblings + checkpoint TRUNCATE | §24.6 verification correctness contract |
| **Snake.md 7.13** | DR drill `read_bytes` / `write_bytes` on 2GB backup OOM | `shutil.copyfile` (constant memory) | §24.6 verification correctness contract |
| **BUG-06 / F-15** | Concurrent audit log failures → duplicate `audit_log.failure` alerts (canonical per Cross-Cutting §6.1; legacy macro = `AUDIT_LOG_FAILURE`) | Atomic latch `_alert_shown` + rollback on publish failure | §7.6 audit alert contract |
| **H-06** | Alert flag never reset on recovery → future failures silently swallowed | Reset `_alert_shown` on success | §7.6 audit alert contract |
| **F-07 follow-up** | Long-held writer blocked cleanup indefinitely with no signal | Skip-streak counter + `DB_HEALTH_DEGRADED` escalation at 3 | §13.4 + §7.6 health alert contract |
| **F-001** | `current_change_seq` follow-up to SRV-04 — `_persisted_seq` invariant | Drops outer `_persist_lock` for read | §14.6 metrics-snapshot contract |
| **DIAG-HTTPS 2026-04-20** | Non-loopback HTTP attempts unidentified | Process-wide tracer in main.py + client-side mirror | §24.10 temporary tracer contract |
| **Patch 1 #23** | Excepthook chain double-installation | Module-level + main-level handlers documented + `_original_excepthook` snapshot | §15.6 two-stage handler contract |

### 3.4 What `current/` tells us about consumers

Per current §09 + §10:
- `logging.getLogger(__name__)` used in **every Python file** (50+ files; main.py 20 occurrences, modules/ 14 files, utils/ 13 files).
- `'rpc'` channel logger used by `server/rpc_app.py:53`.
- Sentry consumers: `main.py` (init + global handler), `modules/scheduler.py:86-103` (Batch 07 / Snake.md 6.7).
- Diagnostic consumers: `ui/settings_window.py:840-984` (calls `redact_text` line 921), HTTP `/diagnostic`, `utils.diagnostic.fetch()`.
- Health/metrics consumers: HTTP `/health`, HTTP `/metrics`, `api_client` client-mode probes, `/rpc` internal R6-13 check.
- `history_db` ContextVars: set by Communication middleware (`rpc_app.py:1908-1919`), read by `history_db.py` audit enrichment (R2-9 belt-and-suspenders), stored in `history_log.ip_address` column (R4-8).

This consumer map is preserved at the contract level: every consumer has a future contract pointing at the Logging-owned builder / collector / adapter (§4 + §6).

### 3.5 Summary of preservation

The future architecture preserves **every load-bearing behavior** in §3.1 + §3.3 by re-homing them into typed contracts under Logging ownership (§4–§6) while removing the boundary violations in §3.2 by relocating implementations behind the appropriate layer's contract:

- Diagnostic payload → `DiagnosticPayloadBuilder` (Logging owns; Communication invokes for `/diagnostic`).
- Metrics text → `MetricsRenderer` (Logging owns; Communication exposes).
- Health response → `HealthAssessor` (Logging owns; Communication exposes; Lifecycle calls init setter).
- Audit alert taxonomy → typed events emitted by Database; Logging subscribes (Manifest §4.1 split preserved).
- Sentry adapter → owned by Logging; consumed by main-level handler hook (Manifest §6 anti-pattern row removed).
- DIAG-HTTPS tracer → semantics owned by Logging; install hooks in Lifecycle / Communication adapters (Manifest §4.15 preserved).
- DR drill → verification result consumed by Logging; **execution owner = Services & Jobs / MaintenanceService** (Manifest §4.14 — confirmed by Batch 16). Logging owns reporting/diagnostics/observability only; Lifecycle owns wiring/start/stop of scheduled maintenance; Database owns backup/restore/checkpoint verification primitives; Configuration owns DR drill settings/schedule.

---

## 4. Future Responsibility

> **Per Architecture Rules §4.1 + §2.3 + Manifest §3 (layer 8 closed-by-default scope):** Logging & Diagnostics owns observability semantics + structured logging schema + redaction policy + diagnostic collector contracts + health/metrics models + retention policy + marker registry. It **observes and reports**. It does NOT own business state, persistence, transport, lifecycle, or rendering.

Logging & Diagnostics owns the following concerns in the future architecture.

### 4.1 Logging contract

The Logging-owned contract defines:
- The `Logger` Protocol (or thin adapter on top of Python's `logging.Logger`).
- The structured log record shape (§9.2).
- Logger naming conventions per layer (§9.5).
- Log level policy (§9.6).
- Lazy formatting / structured-context APIs (§9.7).
- Bootstrap entry point (`LoggingBootstrap.start()` / `.stop()`) — the **only** place where sinks are created and torn down (§9.10 + §9.11).

Consumers (every layer) MUST go through this contract. No layer creates its own `RotatingFileHandler` or writes to `app.log` / `rpc.log` directly.

### 4.2 Structured log schema

Logging owns:
- The log record JSON shape (§9.2).
- The closed list of standard fields (timestamp, level, logger, component, event_name, marker_id, request_id, correlation_id, ...).
- The serialization format (JSON Lines for machine sinks; human-readable for console).
- The schema version field + migration policy (§9.8).
- The `event_name` taxonomy registry (§9.3 + §27).

**No layer invents its own log shape.** Free-form `f"..."` strings remain allowed during migration but become structured context fields after migration completes (§9.13).

### 4.3 Log sinks / adapters / sink registry

Logging owns:
- Sink registry — set of named sinks (`app_jsonl`, `rpc_jsonl`, `console_human`, `external_reporter`).
- Sink adapter Protocol (each sink implements writeable + flushable + closeable).
- Sink configuration (path, rotation, retention) consumed from Configuration (§17.5).
- Sink lifecycle (start before any layer logs; stop after all layers stop) — invoked by Lifecycle composition root (§17.4).
- Crash-safe flush semantics on shutdown (§17.10).

### 4.4 Log formatting

Logging owns:
- Field rendering rules (timestamp ISO 8601 UTC, level uppercase, marker_id padded width, etc.).
- Multi-line traceback formatting (after redaction).
- Locale-independent format (logs in English; locale-translated text is only at UI / user-error boundary, §26).
- Console human-readable formatting (optional adapter; defaults derived from JSONL source).

### 4.5 Log levels policy

Logging owns:
- Level taxonomy (§9.6): TRACE (DEBUG-level used for development tracing), DEBUG, INFO, WARNING, ERROR, CRITICAL.
- Level intent per layer (e.g., business-rule violations are WARNING, not ERROR; circuit breaker transitions are INFO; partial-state init is WARNING per SENT-INV-10).
- Default level per process role (server: INFO; client: INFO; standalone: INFO; development: DEBUG via env).
- Level escalation rules (no silent demotion of ERROR to WARNING).

### 4.6 Redaction policy

Per architecture §11. Logging owns:
- The closed list of secret types (token, password, salt, private key, invite token, refresh token, DB credential, cert private key) (§11.3).
- The redaction adapter shape — a single deterministic `Redactor` that applies before any sink.
- Path token map (§11.4).
- Recursive walking semantics (§11.6).
- `redact_text` public surface for UI manual report path (§11.5).
- Closed-list audit + extension procedure (§11.10).

**No layer logs raw secrets.** No layer crafts a sink that bypasses the Redactor.

### 4.7 Correlation ID model

Per §10. Logging owns:
- The set of correlation ID types (`request_id`, `correlation_id`, `event_id`, `job_id`, `import_session_id`, `diagnostic_id`).
- Their propagation contract (Communication assigns; Services / BL / DB / UI propagate; Logging records).
- The boundary rule: ContextVars allowed only at Communication / Logging adapters; never as authority for business decisions (§10.5; cross-reference Communication §11.10 corrected).

### 4.8 Diagnostic collector registry

Per §12. Logging owns:
- The `DiagnosticCollector` Protocol (collect read-only payload + return typed snapshot).
- The collector registry (named collectors, registered by each layer).
- Collector timeouts + failure isolation (one collector failing does not prevent others' results being included).
- Diagnostic snapshot schema.
- Diagnostic bundle format (JSON / zipped JSON for support package).
- Bundle size limits + redaction-before-bundle.
- User consent gate for bundle export (UI consultation per §25.5).

### 4.9 Diagnostic snapshot schema

Logging owns:
- Top-level snapshot fields (version, timestamp, role, schema_version, collectors_present, collectors_failed).
- Per-collector payload shape (collector_name, status, payload, duration_ms).
- Bundle wrapper schema.

### 4.10 Read-only diagnostic snapshots

Logging owns the rule: **diagnostic collectors MUST NOT mutate state**. This is enforced at the collector contract (§12.10), the static check (§29.6), and the test plan (§28.10).

### 4.11 Metrics contract

Per §14. Logging owns:
- Metric type taxonomy (counter / gauge / histogram).
- Metric naming convention (`tradem_<concern>_<unit>_<aggregation>` — §14.3).
- Closed list of label dimensions per metric (§14.5).
- Label-value validation (no high-cardinality, no PII).
- Snapshot consistency contract (which metrics are sampled together; lock-pair coordination — §14.6).
- Rendering format (OpenMetrics text, lazy serialization on scrape) (§14.7).

### 4.12 Health / readiness / liveness model

Per §13. Logging owns:
- Status taxonomy (`OK`, `DEGRADED`, `UNHEALTHY`, `STARTING`, `STOPPING`).
- Per-component health check Protocol (`HealthCheck.evaluate() -> ComponentHealth`).
- `HealthAssessor` aggregator (combines component results into overall).
- Per-role component lists (server vs client vs standalone, §13.10).
- Atomic init-error read/write contract (§13.7).
- Health response payload schema (status, components, version, uptime, init_error reason if any).

### 4.13 Exception capture policy

Per §15. Logging owns:
- The two-stage process-level excepthook (§15.6) — module-level + main-level installers + ordering.
- Typed-error vs unexpected-exception classification (§15.4).
- Exception → log record translation (§15.5).
- Exception → external-reporting submission policy (§15.5 + §16).
- Diagnostic-id assignment for user-facing errors (§26.5).

### 4.14 External reporting adapter policy

Per §16. Logging owns:
- The `ExternalReporter` Protocol (Sentry adapter is the first concrete implementation).
- Opt-in policy (must be enabled in Configuration AND have non-empty DSN).
- Pre-send redaction guarantee (defensive scrubber per SENT-INV-04 preserved).
- Per-environment / per-role activation policy.
- Offline queue policy (NOT first-impl; explicit limitation §16.12).
- Fail-closed policy (if scrubber unavailable, do NOT send) (§16.5 + §16.13).

### 4.15 Security event logging policy

Per §23. Logging owns:
- Security event taxonomy (failed_auth, token_rotated, cert_mismatch, rate_limited, ...).
- Generic external-message rule (no brute-force timing leakage) (§23.3).
- Per-event redaction (no secret values; user identifier hashed if needed) (§23.4).
- Severity assignment (security event severity is independent of operational severity).

### 4.16 Retention / rotation policy

Per §17. Logging owns:
- Per-sink rotation rules (max size, backup count) (§17.5).
- Per-sink retention rule (delete after N days OR keep last N rotations) (§17.6).
- Permission model for log files (per §17.7 — log files readable only by app user and Administrators).
- Compression of archived rotations (optional; §17.8).
- Crash-safe flush on shutdown (§17.10).

### 4.17 Operational event taxonomy

Per §19. Logging owns:
- The list of operational events Logging subscribes to (cases.added, import.completed, circuit_breaker.opened, dead_letter.added, db.health_degraded, ...).
- The expected log emission per subscribed event (level, fields, marker).
- The subscriber failure isolation (subscriber failure must not break event publication).

### 4.18 Marker / incident registry

Per §27. Logging owns:
- The `LOG-NN` marker namespace.
- The cross-layer marker citation rule (Logging cites Manifest entries by ID rather than re-numbering).
- The deprecation rule (markers may be retired but never reused for unrelated concerns).
- The marker → acceptance test linkage (every retained marker has at least one acceptance test).

### 4.19 Diagnostic endpoints contract (payload only)

Per §25. Logging owns:
- The payload schemas for `/health`, `/ready`, `/metrics`, `/diagnostic`, `/diagnostic/bundle`.
- The collector / aggregator / renderer Protocols invoked by Communication's route handlers.
- The Configuration-driven enablement flag per endpoint (some may be admin-only or disabled in production).

Logging does NOT own HTTP routing, auth, or rate limiting. Communication owns those (Manifest §4.13).

### 4.20 User-facing error envelope (technical side only)

Per §26. Logging owns:
- The diagnostic-id assignment scheme (§26.5).
- The technical-side log record (logged with diagnostic_id + redacted detail).

UI owns the user-visible message and translation (UI §19.1). Communication owns the wire-error mapping (Communication §20.1).

### 4.21 Observability acceptance criteria

Per §28. Logging owns:
- The set of acceptance tests that prove redaction, correlation, audit/logging boundary, diagnostic read-only-ness, health correctness.
- The static / CI checks (§29).
- The marker → test mapping.

---

## 5. Out of Scope

> **Per Architecture Rules §2.3:** Logging is consumed by all (cross-cutting). It does not implement business logic, persistence, transport, lifecycle, or rendering. Closed-by-default per Manifest §3 layer 8.

The following are explicitly **NOT** owned by Logging & Diagnostics in the future architecture.

### 5.1 Business rules

- ❌ Deadline classification, notification eligibility, dedup key construction, status validation, date parsing — owned by Business Logic.
- ❌ Import row validation, import dedup, generation snapshot — owned by Business Logic + Services & Jobs.
- ❌ Notification dispatch decisions — owned by BL + Services & Jobs.

Logging records these decisions' outcomes; it does NOT make them.

### 5.2 Audit / history persistence

- ❌ Writing audit rows directly — owned by Database (storage) per Manifest §4.1.
- ❌ Audit row schema — owned by Database.
- ❌ Tombstone-survival denormalization (`case_id_snapshot`) — owned by Database.
- ❌ Per-changed-field row generation — owned by Application Services + Database transaction.

Logging owns audit/forensics **semantics + observability/failure alert contract** (Manifest §4.1 split). Database owns storage. Application Services request audit writes via Database contract.

### 5.3 Database transactions

- ❌ `BEGIN / COMMIT / ROLLBACK` — owned by Database.
- ❌ Connection pool — owned by Database.
- ❌ WAL checkpoint — owned by Database.
- ❌ DB schema, migrations, indexes — owned by Database.

Logging may consume **read-only** diagnostic snapshots from Database via approved contracts (§12.4), but never executes queries directly.

### 5.4 `change_log` persistence

- ❌ `change_log` row writing — owned by Database (storage) per Manifest §4.7 + §4.13.
- ❌ `record_change` orchestration — owned by Communication (per §8 below + Manifest §4.7).
- ❌ Change replay for SSE — owned by Communication.

Logging observes change-delivery failures and emits health alerts; it does NOT write `change_log` rows.

### 5.5 Retry / circuit breaker / reliability primitives

- ❌ Retry loop implementation — owned by Cross-Cutting Reliability primitive.
- ❌ Circuit breaker state machine — owned by Cross-Cutting Reliability primitive.
- ❌ Timeout enforcement — owned by Cross-Cutting Reliability primitive.

Logging subscribes to Reliability events (retry attempt, circuit-breaker opened, timeout exhausted) and records them (§20).

### 5.6 Scheduler / job execution

- ❌ Job dispatching — owned by Services & Jobs.
- ❌ WorkerPool, scheduler ticks, job lifecycle — owned by Services & Jobs.
- ❌ Dead-letter queue lifecycle — owned by Services & Jobs.

Logging observes job lifecycle events and records them (§21).

### 5.7 Communication transport

- ❌ HTTP routing, FastAPI endpoint definition — owned by Communication.
- ❌ TLS / cert pinning / pairing protocol — owned by Communication.
- ❌ SSE stream — owned by Communication.
- ❌ Authentication / authorization decisions — owned by Communication / Identity.

Logging provides safe payloads for diagnostic endpoints; Communication owns route exposure (Manifest §4.13).

### 5.8 UI rendering

- ❌ Rendering health status, error banners, diagnostic dialogs — owned by UI.
- ❌ Rendering user-facing error messages — owned by UI.
- ❌ Localization / i18n — owned by UI (per Manifest §4.7).

Logging supplies typed payloads and `diagnostic_id`s; UI presents them (§26).

### 5.9 Lifecycle boot / shutdown ordering

- ❌ Process boot ordering — owned by Lifecycle/future.
- ❌ Process shutdown ordering — owned by Lifecycle/future.
- ❌ Single-instance enforcement — owned by Lifecycle/future.
- ❌ atexit registration ordering — owned by Lifecycle/future.

Logging declares startup/shutdown needs (sink ready before any layer logs; sinks flushed before process exit). Lifecycle invokes them (§17.4).

### 5.10 Secret storage

- ❌ Secret storage — owned by Configuration / SecretProvider.
- ❌ Token at-rest encryption — owned by Configuration.
- ❌ Salt persistence (e.g., `sentry_user_salt`) — Configuration owns; Logging consumes via SecretProvider (§16.8).

Logging never holds raw secrets; never writes secrets to disk.

### 5.11 Authorization decisions

- ❌ Bearer-token verification — owned by Communication.
- ❌ Role / permission enforcement on endpoints — owned by Communication / Identity.
- ❌ Admin / non-admin gating on diagnostic endpoints — owned by Configuration + Communication.

Logging defines payload shape; Communication enforces access (§25.4).

### 5.12 Import / export business behavior

- ❌ Import validation, atomic transaction boundary, generation guard, formula injection prevention — owned by BL + Services & Jobs + Database.
- ❌ Export file formatting (Excel, iCal) — owned by Services & Jobs.

Logging records diagnostics around import/export (success counts, durations, failure reasons after redaction); Logging does NOT decide validation, atomicity, or output format (§22).

### 5.13 Notification decisions

- ❌ Notification eligibility — owned by BL.
- ❌ Notification dispatch — owned by Services & Jobs.
- ❌ Notification display — owned by UI.

Logging records notification dispatch outcomes for observability (§19.6 + §21.7).

### 5.14 Dead-letter lifecycle

- ❌ Dead-letter classification, retention, retry — owned by Services & Jobs (per Services & Jobs future).

Logging observes dead-letter events and emits operational logs / alerts (§19.6).

### 5.15 DR drill / backup execution

- ❌ Backup creation — owned by Database (backup/restore/checkpoint verification primitives).
- ❌ Backup restoration — owned by Database primitives + Services & Jobs / MaintenanceService orchestration.
- ❌ DR drill execution — **owned by Services & Jobs / MaintenanceService** per Manifest §4.14 (confirmed by Batch 16). Lifecycle owns wiring; Database owns primitives; Logging owns reporting only.

Logging owns **verification reporting** (consume drill result + emit operational log + register diagnostic collector); Logging does NOT mutate backup files or run the drill (§24).

### 5.16 Locale / i18n

- ❌ Translation catalogs — owned by UI / Configuration per Manifest §4.7.

Logs are emitted in English. User-visible messages are translated by UI from the typed error code + diagnostic_id (§26).

### 5.17 Marker / incident execution

- ❌ Per-marker test execution — owned by the layer that owns the marker (e.g., DB markers in DB tests, Communication markers in Communication tests).

Logging owns the registry / namespace policy (§27); per-test execution is per-layer.

---

## 6. Ownership Matrix

> **Per Architecture Rules §6 (every cross-layer guarantee references Manifest):** This matrix enforces the **Single-Owner Rule** (Manifest §2). Each row has exactly one final owner; Logging's role is observation / payload / schema / collector — never row-storage, transport, or execution.

### 6.1 Per-concern ownership

| Concern | Final owner | Logging & Diagnostics role | Not owned by Logging | Acceptance criteria |
|---------|-------------|----------------------------|----------------------|---------------------|
| **Application logs** (`app.log` / `rpc.log` content) | **Logging** (sink + adapter + schema) | Owner | — | Per-record schema validation; structured fields present; no secrets per §11 |
| **Audit / history records** (legal / forensic case-change trail) | **Database** (per Manifest §4.1 — storage) | Subscribes to `audit_log.failure` event (canonical per Cross-Cutting §6.1); emits operational log + health degradation; documents audit semantics in payload schemas | Row writing; row schema; tombstone survival | DB writes audit row in same TX as business op; Logging emits one alert per consecutive-failure threshold (BUG-06 / F-15 preserved) |
| **`change_log` persistence** | **Database** (storage) + **Communication** (record_change orchestration + replay) per Manifest §4.7 / §4.13 | Subscribes to delivery-failure events; surfaces stream health; **never writes `change_log` rows** | Row writing, replay protocol, record_change emission | Static check: zero `change_log` writes from `08_logging_and_diagnostics`; metrics expose ring size / seq snapshot via collector (SRV-04 preserved) |
| **`/health` endpoint exposure** | **Communication** (HTTP route + auth) per Manifest §4.13 | Owns health model + per-component check Protocol + payload schema + atomic init-error read (F-044) | HTTP routing, auth | Static check: route definition lives in `04_communication`; payload built from Logging-owned `HealthAssessor` |
| **`/metrics` endpoint exposure** | **Communication** (HTTP route + auth) per Manifest §4.13 | Owns metric naming, label policy, snapshot consistency, OpenMetrics rendering | HTTP routing, auth | Route in `04_communication`; renderer in `08_logging_and_diagnostics`; SRV-04 lock-pair preserved at collector level |
| **`/diagnostic` endpoint exposure** | **Communication** (HTTP route + auth) per Manifest §4.13 | Owns collector registry + aggregator + redaction-before-render | HTTP routing, auth, transport | Route in `04_communication`; collectors registered by each layer; payload redacted before exposure |
| **Diagnostic bundle export** | **Logging** (assembly + redaction) + **UI** (user export action) + **Communication** (transport) | Owns bundle schema, assembly, size limit, redaction; provides typed bundle to UI/Communication | UI button, HTTP transport | Bundle assembled from registered collectors; redaction applied before serialization; bundle ≤ size limit |
| **DR drill verification result** | **Services & Jobs / MaintenanceService** (execution) per Manifest §4.14 — confirmed by Batch 16 | Subscribes to drill-completion event; emits operational log + registers `dr_drill_summary` collector | Drill execution, backup mutation (owned by MaintenanceService + Database primitives) | Verification result logged with timestamp + outcome; collector exposes `last_drill_at` + `last_drill_status` (currently NOT exposed — gap; future contract adds it) |
| **Exception reporting (process)** | **Logging** (excepthook + classifier + adapter) | Owner | UI display, transport, business retry decisions | Two-stage handler installed; KeyboardInterrupt preserved (HOOK-INV-02); Sentry forward never crashes app (HOOK-INV-03) |
| **External reporting (Sentry)** | **Logging** (`ExternalReporter` adapter) | Owner | Configuration storage of DSN + flag (Configuration owns); SecretProvider for salt | Opt-in only; pre-send redaction; AST guards on closed lists; fail-closed if scrubber missing |
| **Correlation IDs** (`request_id`, `correlation_id`, `event_id`, `job_id`, `import_session_id`, `diagnostic_id`) | **Logging** (model + propagation contract) | Owner of model; Communication assigns `request_id`, BL/Services consume + propagate | Authority for business decisions (must be explicit IdentityContext, NOT correlation IDs) | All logs carry correlation context where available; no business decision branches on correlation ID |
| **Event redaction** (logs from subscribed events) | **Logging** (Redactor + subscriber adapter) | Owner | Event publication, event payload taxonomy (Cross-Cutting Eventing) | Subscribed-event log records pass through Redactor before sink |
| **Job failure observability** | **Logging** (subscribes to `job.failed`) | Owner of subscriber + log emission | Job execution, retry decision, dead-letter classification (Services & Jobs) | Job failure log includes `job_id`, `correlation_id`, error classification (transient/permanent), redacted detail |
| **Circuit breaker observability** | **Logging** (subscribes to `circuit_breaker.opened/closed/half_open`) | Owner of subscriber + log emission + metrics counter | Breaker state machine (Cross-Cutting Reliability) | Transition log includes breaker name, state, reason; metric `tradem_circuit_breaker_transitions_total{name=,from=,to=}` |
| **Dead-letter observability** | **Logging** (subscribes to `dead_letter.*` events) | Owner of subscriber + log emission + metric (`tradem_dead_letter_size`) | Dead-letter queue persistence (Services & Jobs + Database) | Each dead-letter event logged; size metric exposed |
| **Security events** | **Logging** (taxonomy + adapter) | Owner of taxonomy; consumers (Communication / Identity / Configuration) emit via Logging adapter | Decision (Communication / Identity owns auth; Configuration owns settings change) | Closed list of security event names; no secret values in log; generic external messages (§23) |
| **Client/server connection status (RPC_DISABLED / RPC_ENABLED)** | **Communication** (publishes events) | Subscribes; renders log; updates connection-status metric | Connection state machine | Subscribed events logged with `correlation_id` if available; metric `tradem_communication_connection_state{role=,state=}` |
| **UI error display** | **UI** (per UI §19.1) | Provides `diagnostic_id`; logs technical detail keyed by `diagnostic_id` | User-visible message text, translation | Diagnostic_id appears in user-visible message + matching log record; raw stack trace never reaches UI |
| **Markers / `LOG-NN` namespace** | **Logging** (per Manifest §8) | Owner | Other layers' marker namespaces (`DB-NN`, `UI-NN`, etc.) | Static check: no `LOG-NN` outside Logging's owned files; cross-layer markers cite Manifest entry, not Logging marker |
| **`history_db.ip_address` column data** | **Database** (per Manifest §5 row "audit row storage" + R4-8) | Reads via approved diagnostic contract for forensic queries (read-only) | Column write, schema | DB owns column; Logging never INSERT/UPDATE/DELETE on `history_log` |
| **ContextVars `current_user` / `current_ip`** | **Communication** (writes — middleware) + **Database** (reads — audit enrichment) per R2-9 | Records boundary writes/reads in correlation logs only | Authority for business decisions (must be explicit IdentityContext) | Static check: no ContextVar reads in Logging code outside the boundary correlation adapter |

### 6.2 Cross-layer invariants Logging participates in

Per Manifest §5:

| Manifest invariant | Logging's participation |
|---------------------|--------------------------|
| **atomic import** (Services + Database) | Logging records `import.session.started` + `import.session.completed/failed/cancelled` events with redacted summaries; never writes import data |
| **soft delete + 30-day Undo** (Database) | Logging records `cases.soft_deleted` / `cases.restored` events at INFO level |
| **audit survives hard delete** (Database) | Logging records `cases.purged` event with `case_id_snapshot` reference (no business data) |
| **logging fail-loud** (Logging owner) | LoggingSetupError → MessageBoxW → exit; preserved at bootstrap contract (§9.11) |
| **PII redaction** (Logging owner) | 6-layer scrub + per-install salt; preserved at scrubber contract (§16.5) |
| **change_log persist-first** (Communication + Database) | Logging exposes ring-size + seq metrics via lock-pair snapshot collector (SRV-04 preserved) |
| **eventing/main-thread marshalling** (Cross-Cutting + UI adapter) | Logging subscribes via the same Eventing primitive; subscriber dispatch handled by primitive |

### 6.3 Single-owner enforcement

Per Manifest §2:
- Each row in §6.1 has exactly **one** Final Owner (Logging or another layer).
- Where Manifest §4 documented a **split**, the matrix shows both owners with a clear partition: e.g., Manifest §4.1 "audit / AUDIT_LOG_FAILURE" splits Database (storage) + Logging (alert semantics) + callers (request via contract). The matrix preserves this split — there is no shared invariant without a named owner per partition.
- Where the Final Owner is **open** (e.g., DR drill), the row points to §30 open question.
- Logging never claims authority over rows assigned to other layers; it holds **observation** authority only.

### 6.4 Acceptance for ownership matrix

- [ ] Per row: a static check or test that proves the boundary (e.g., zero audit-row writes from Logging code; route definitions live in Communication; payload builders live in Logging).
- [ ] Per cross-layer invariant: a Manifest §5 reference present in the implementation blueprint that consumes / preserves it.
- [ ] No row has shared ownership without an explicit partition.
- [ ] Open rows (§6.1 DR drill) cite §30 open question.

---

## 7. Audit vs Logging Boundary

> **هذا قِسم إِلزامي.** Per Manifest §4.1: audit is split — Database owns row storage; Logging owns audit/forensics semantics + observability/failure alert contract; callers (BL / Services / Communication) request audit writes via Database contract.
>
> The current code mixes these in `modules/history_db.py` (Database file emitting `AUDIT_LOG_FAILURE` + `DB_HEALTH_DEGRADED`). Future restores the boundary.

### 7.1 Audit definition

Audit / history records are **legally and forensically meaningful records of domain changes**. They are:
- Append-only (no UPDATE / DELETE on existing rows except by retention purge per architecture-approved policy).
- Atomic with the business operation (audit row written within the same DB transaction; rollback if audit fails — preserved per BUG-02 / BUG-03 / current §1.4).
- Per-changed-field granular (per Manifest §5 + UI §11.14): 3 fields changed → 3 audit rows.
- Tombstone-survival (per Manifest §5 + R4-7): `case_id_snapshot` denormalized so audit row remains identifiable after hard purge.
- Carry IdentityContext + IP at write time (R4-8: `history_log.ip_address` column).

### 7.2 Audit storage owner

**Database** owns audit row persistence per Manifest §4.1 + Manifest §5 row "audit survives hard delete":
- `history_log` table schema.
- Atomic insertion within Application Service transaction.
- Tombstone-survival denormalization.
- Retention purge (per Database future).

Logging does NOT:
- ❌ Write audit rows.
- ❌ Define `history_log` schema.
- ❌ Manage retention purge.
- ❌ Read audit rows for non-diagnostic purposes (audit reads for History UI go through approved Application Service / Repository contracts per Database future + UI §17).

### 7.3 Audit caller responsibility

Callers (BL / Services / Communication / UI gateway) request audit via approved Database contract (typically through Application Service):
- Application Service composes BL + Repository call + audit row in same transaction.
- Application Service supplies `IdentityContext` + change diff + scope.
- Database executes the audit insertion atomically.

Logging is NEVER a caller of audit writes. Logging never orchestrates audit insertion.

### 7.4 Logging's audit-related role

Per Manifest §4.1 split, Logging owns:

1. **Audit/forensics semantics documentation** — the contract that explains what is audit-worthy + how audit rows are structured (this section + future implementation blueprint).
2. **Audit failure observability** — subscribing to `audit_log.failure` event (canonical per Cross-Cutting §6.1) published by Database (per §7.6) and emitting:
   - Operational log at ERROR level with classification.
   - Health degradation when consecutive failures exceed threshold.
   - Optional external-reporting send (after redaction).
3. **Audit cleanup observability** — subscribing to `cleanup_skipped` / `cleanup_completed` events + recording streak counter (replaces current `_consecutive_skips` mechanism in `history_db.py`).
4. **Audit-related diagnostic collectors** — `audit_health_collector` reports recent audit failure rate + `last_audit_failure_at` (read-only via approved DB diagnostic contract).

### 7.5 Audit failure rollback visibility (preserved)

Per BUG-06 / F-15 / H-06 + current §1.4:
- When Database's audit insertion fails within Application Service transaction:
  1. Application Service rolls back the entire transaction (preserved).
  2. Application Service raises typed `ServiceError` to the caller.
  3. UI displays "Operation failed; please retry" with diagnostic_id (per §26).
  4. Database's audit failure counter increments; on threshold (`_FAILURE_ALERT_THRESHOLD = 3` currently — future: configurable via Configuration), Database publishes `audit_log.failure` event (canonical per Cross-Cutting §6.1) via Cross-Cutting Eventing (atomic latch preserved per BUG-06).
  5. Logging subscribes; emits operational log + health degradation.
- This preserves the rule: **a transient audit failure rolls back the business op; a persistent audit failure is surfaced via health degradation, not silently swallowed.**

### 7.6 Audit alert taxonomy (Logging owns)

Logging defines the alert taxonomy:

| Event (subscribed) | Severity | Alert | Owner of alert | Reset condition |
|---------------------|----------|-------|----------------|-----------------|
| `audit.write_failed` (single failure) | DEBUG | Logged with redacted detail | Logging subscriber | N/A |
| `audit_log.failure` (consecutive ≥ N — **Semantic A only** per Batch 19F split: Database BUG-06 audit-write threshold) — canonical per Cross-Cutting §6.1 (legacy macro: `AUDIT_LOG_FAILURE`); payload: `failure_count`, `threshold` | ERROR | Operational log + DB health DEGRADED + tray balloon | Logging subscriber `AuditFailureSubscriber` (Semantic A handler) | `audit.write_succeeded` event resets counter (H-06 preserved) |
| `maintenance.orphan_reconciliation_failed` (Phase C surviving orphan — **Semantic B** per Batch 19F split: Services/MaintenanceService orphan reconciliation); payload: `stuck_folders`, `purge_run_id`, `phase` | WARN | Operational log + per-orphan diagnostic log + UI banner (operator-actionable) | Logging subscriber `OrphanReconciliationSubscriber` (Semantic B handler — SEPARATE from Semantic A handler) | Reset on next successful purge run with zero surviving orphans |
| `audit.cleanup_skipped` (single skip) | DEBUG | Logged | Logging subscriber | N/A |
| `audit.cleanup_skipped_streak` (consecutive ≥ M) | WARN | DB_HEALTH_DEGRADED escalation | Logging subscriber | `audit.cleanup_completed` event resets streak (F-07 preserved) |

The atomic latch (`_alert_shown` in current code, per BUG-06) moves from `history_db` to the Logging subscriber's internal state, encapsulated within a typed `AuditFailureSubscriber` adapter. Database publishes events; Logging owns the latch.

### 7.7 Per-changed-field audit (preserved)

Per current §1.4: 3 fields changed → 3 audit rows. This is owned by Database (per-row insertion within transaction) + Application Services (composing the change diff). Logging does NOT own the per-field expansion. Logging records the **operation outcome** (e.g., `cases.updated session_id=... case_id=... fields_changed=3`) at INFO level.

### 7.8 CASE_RESTORED ≠ CASE_ADDED (preserved)

Per UI §15.6 / §16.8 + error.md #27: `cases.restored` and `cases.added` are DISTINCT events. Logging records both with distinct event_names; alerting / dashboards differentiate them.

### 7.9 Notification action logging

Per current §0 row "ACTION_LOGGED before close" (CLI-13) + Services & Jobs future §9.11:
- Application Service writes `notification_action` row (per Database future) when user takes an action on a notification modal.
- Logging records this as `notification.action.recorded` at INFO level (with `case_id`, `action`, `request_id`); never logs the case content.

Logging does NOT write the notification action row directly.

### 7.10 Delete / restore audit behavior

Per UI §15 + §16:
- `cases.soft_deleted` event → audit row written by Application Service in TX; Logging records event at INFO with `case_id`, `actor_hash`, `request_id`.
- `cases.restored` event → audit row written by Application Service in TX; Logging records distinct event.
- `cases.purged` event → audit row preserved with `case_id_snapshot` (Database tombstone-survival); Logging records purge at INFO.

### 7.11 Import audit behavior

Per UI §13 + Services & Jobs future §11.x:
- Import session writes one or more audit rows depending on outcome (e.g., bulk insert audit summary + per-row entries if configured); Database owns row schema; Application Service composes.
- Logging records `import.session.started/completed/failed/cancelled` operational events with `import_session_id`, `correlation_id`, redacted counts (no business field values).

### 7.12 Forbidden in audit boundary

- ❌ Logging code that calls `history_db.log(...)` directly.
- ❌ Logging code that writes `history_log` rows via raw SQL.
- ❌ Logging code that defines or modifies `history_log` schema.
- ❌ Database code that owns the audit alert taxonomy (the **alert mechanism** moves to Logging per Manifest §4.1; Database publishes events only).
- ❌ Application Service that emits "audit alert" by direct logger call instead of typed event publication (audit alerts go through Eventing, then Logging subscribes).
- ❌ Free-form audit log emission outside the typed event taxonomy.

### 7.13 Acceptance for audit boundary

- [ ] Static check: zero `history_db` writes from `logging_diagnostics/`.
- [ ] Static check: zero `history_log` SQL strings in Logging.
- [ ] Static check: `audit_log.failure` event (canonical per Cross-Cutting §6.1) published only by Database (per Manifest §4.1).
- [ ] Test: BUG-06 atomic latch preserved at Logging subscriber level (consecutive failures → single alert; success resets latch).
- [ ] Test: H-06 reset on success preserved.
- [ ] Test: F-07 cleanup skip streak preserved.
- [ ] Test: per-changed-field audit preserved (3 fields → 3 audit rows; Logging records aggregate INFO once).
- [ ] Test: CASE_RESTORED ≠ CASE_ADDED preserved at log emission.

---

## 8. Change Log / Event Replay Boundary

> **هذا قِسم إِلزامي.** Per Manifest §4.7 + §4.13 + Communication future §14: `change_log` ring buffer + `_change_seq` are owned by **Database (persistence)** + **Communication (record_change orchestration + replay protocol)**. Logging observes; never writes.

### 8.1 `change_log` definition

`change_log` is the **persisted ordered sequence of post-commit domain change events** used by Communication to drive cross-process replay (SSE / `/changes` polling). Per current §06 + §07 + Manifest §4.7:
- Each entry has `seq` (monotonically increasing), payload, optional `monotonic_ts` (per F-13).
- Persistence is durable (SQLite-backed in current; Database future may evolve).
- Ring buffer is the in-memory cache (currently `_change_log` deque in `rpc_app.py`).
- Reads serve client polling / SSE.

### 8.2 Persistence owner

**Database** owns `change_log` row storage per Manifest §4.7. Whatever the underlying storage form (SQLite table, dedicated WAL, etc.) is decided in Database future, NOT here.

### 8.3 Append orchestration owner

**Communication** owns `record_change` orchestration per Manifest §4.13: Communication is the boundary that:
- Receives the post-commit event from Application Services (post-commit hook).
- Persists via Database contract.
- Adds to in-memory ring.
- Notifies subscribers (SSE producers / poll-waiters).

Communication's `record_change` invokes Database's append; Logging is NOT in this path.

### 8.4 Replay reader owner

**Communication** owns `change_log` replay reads (SSE event_stream, `/changes` poll endpoint) per Communication future §14 / §15.

### 8.5 Logging's change-log role

Logging consumes the **observability** of change-log delivery:
- Subscribes to `change_delivery_failed` event (when SSE / poll responder fails).
- Subscribes to `change_persistence_failed` event (when Database append fails).
- Records via operational log + emits health DEGRADED if persistent failure.
- Provides metrics (via lock-pair snapshot collector, preserving SRV-04):
  - `tradem_change_log_seq_total` (last persisted seq).
  - `tradem_change_log_ring_size` (in-memory ring size).
  - `tradem_change_log_persistence_failures_total` (counter incremented by Database event subscription).

Logging does NOT:
- ❌ Write `change_log` rows.
- ❌ Manage seq counter.
- ❌ Acquire `_persist_lock` directly (the SRV-04 lock-pair contract is owned by Communication; Logging's metrics collector receives a typed snapshot via approved Communication contract — see §14.6).
- ❌ Replay `change_log` for SSE.
- ❌ Decide ring buffer size.

### 8.6 Lock-pair snapshot contract (preserved per SRV-04)

Per current SRV-04 + METR-INV-01:
- `tradem_change_log_seq_total` and `tradem_change_log_ring_size` MUST be sampled atomically (or in a way that prevents `seq > log_size` false alarms).

Future: Communication exposes a typed `ChangeLogSnapshot` contract (`{seq: int, ring_size: int, persisted_seq: int}`) that Communication's owner code computes under the appropriate locks. Logging's metrics collector calls this contract — Logging does NOT acquire Communication's locks itself.

### 8.7 F-13 monotonic_ts visibility (preserved)

Per current F-13: when `monotonic_ts` is missing on a change-log entry (legacy or producer bug), Communication emits a WARNING log (currently inline in `rpc_app.py:2680-2706`). Future: Communication publishes a typed `change_log.invariant_violation` event; Logging subscribes; emits WARNING. The semantics (silent dedup-disable visibility) is preserved.

### 8.8 F-001 `_persisted_seq` invariant (preserved)

Per current F-001 + SRV-04 follow-up: `current_change_seq()` reads `_persisted_seq` outside the outer `_persist_lock` (allowed because of lock-pair coordination). This is Communication's invariant; Logging's metrics consumer receives the value via the snapshot contract (§8.6).

### 8.9 Forbidden in change-log boundary

- ❌ Logging code that calls `record_change(...)`.
- ❌ Logging code that reads or writes `_change_log` deque.
- ❌ Logging code that manages `_change_seq`.
- ❌ Logging code that contains `BEGIN IMMEDIATE` / SQL strings for change-log persistence.
- ❌ Communication code that emits "change-log alert" via free-form logger call instead of typed event publication.
- ❌ Duplicate event publishing from multiple layers for the same domain change.

### 8.10 Acceptance for change-log boundary

- [ ] Static check: zero `record_change(` calls from `logging_diagnostics/`.
- [ ] Static check: zero `_change_log` / `_change_seq` references in Logging code.
- [ ] Static check: zero raw SQL in Logging for change-log table.
- [ ] Test: SRV-04 lock-pair preserved at Communication's `ChangeLogSnapshot` contract; Logging metrics call returns coherent snapshot.
- [ ] Test: F-13 missing `monotonic_ts` produces a warning visible in Logging (subscribed event).
- [ ] Test: persistence failure → typed event → Logging emits ERROR + health DEGRADED.

---

## 9. Structured Logging Architecture

> **Strong default per spec:** structured records over free-form strings; Python `logging` foundation (current code uses it everywhere); JSONL machine-readable sink + optional human-readable console adapter.

### 9.1 Decision (final)

**Adopt a structured logging adapter on top of Python's `logging` module:**
1. Underlying mechanism: Python `logging.Logger` (continued from current — every layer already uses `logging.getLogger(__name__)`).
2. Structured field carrier: Python `logging.LogRecord.extra` dict + a thin `StructuredAdapter` that formats records into JSON Lines for file sinks (and into human-readable text for console).
3. Log record schema: closed list of standard fields (§9.2) + per-call `extra` fields (§9.7).
4. Sinks:
   - `app_jsonl` (`logs/app.jsonl`) — primary machine-readable sink (replaces current `app.log` text).
   - `rpc_jsonl` (`logs/rpc.jsonl`) — RPC channel (replaces current `rpc.log`).
   - `console_human` (stderr if attached) — human-readable, optional, dev/operator only.
   - `external_reporter` — Sentry adapter (per §16) — opt-in.
5. Migration: legacy text format may be retained as a transitional adapter (`app.log` continues to receive a human-readable line for one or more rotations) until all consumers move to JSONL. The migration path is documented in the future implementation blueprint.

**Rationale**:
- Preserves all 11 LOG-INV-NN invariants (idempotent, thread-safe, fail-loud, observable, propagate=False, UTF-8, side-effect-free import, rotation resilience, NOT OSError, sentinel-at-end, PIL silenced).
- Enables structured queries / scraping / dashboards without inventing a custom logger framework.
- Keeps `logging.getLogger(__name__)` ergonomic for every layer (no API churn).
- Free-form strings remain supported; structured fields are additive.

**Rejected alternatives**:
- ❌ `structlog` / `loguru` / other framework migration — toolkit churn for low marginal benefit; current PyQt6 + Python `logging` ecosystem stable.
- ❌ JSON-only with no human-readable adapter — dev / operator pain.
- ❌ Replacing Python `logging` entirely — every consumer would need to change.

### 9.2 Log record schema

Every log record carries the following **standard fields** (closed list — additions require schema version bump per §9.8):

| Field | Type | Source | Purpose |
|-------|------|--------|---------|
| `timestamp` | ISO 8601 UTC string with milliseconds | record creation | Time anchor |
| `level` | `'DEBUG' / 'INFO' / 'WARNING' / 'ERROR' / 'CRITICAL'` | logger call | Severity |
| `logger` | string (Python logger name, e.g., `'modules.scheduler'`) | `logging.LogRecord.name` | Origin |
| `component` | string (layer name, e.g., `'services.import'`, `'communication.rpc'`, `'ui.cases_screen'`) | logger config | Layer attribution |
| `event_name` | string (typed event name from §9.3 taxonomy) | `extra={'event_name': ...}` | Machine-actionable category |
| `marker_id` | string or null (e.g., `'LOG-12'`, `'F-008'`) | `extra={'marker_id': ...}` | Marker registry reference (§27) |
| `message` | string (formatted; redacted) | logger call | Free-text human-readable |
| `request_id` | string or null (UUID hex) | correlation context (§10) | Inbound HTTP request ID |
| `correlation_id` | string or null (UUID hex) | correlation context | Cross-process chain ID |
| `event_id` | string or null | Eventing primitive | Per-published-event ID |
| `job_id` | string or null | Services & Jobs WorkerPool | Per-job ID |
| `import_session_id` | string or null | Services & Jobs ImportApplicationService | Per-import ID |
| `diagnostic_id` | string or null | Logging excepthook / typed-error path | Per-user-error ID (§26) |
| `user_hash` | 16-hex string or null | Logging user-hash (§16.8) | Privacy-preserving identifier |
| `scope` | string or null | UI active workspace selection / IdentityContext | Workspace context |
| `role` | `'server' / 'client' / 'standalone'` | RoleProfile | Process role |
| `host` | string | OS | Hostname |
| `pid` | int | OS | Process ID |
| `thread` | string | `logging.LogRecord.threadName` | Thread name (R6-14 preserved) |
| `exception_type` | string or null | `record.exc_info[0]` | Exception class name |
| `exception_message` | string or null | redacted from `record.exc_info[1]` | Exception message after redaction |
| `traceback` | string or null | redacted `record.exc_info[2]` | Multi-line traceback after redaction (§11.7) |
| `schema_version` | int | constant (§9.8) | Log schema version |
| `extra` | dict (closed-key subset; see §9.7) | logger call extras | Per-call structured context |

**Order of fields** in JSONL output is fixed by the sink renderer (deterministic for diff-friendliness); the field set above is closed.

### 9.3 `event_name` taxonomy

`event_name` is a string in dotted format `<area>.<subject>.<state>` drawn from a closed-list registry. Examples:

- `logger.setup.completed` / `logger.setup.failed`
- `sentry.init.attempted` / `sentry.init.completed` / `sentry.init.failed` / `sentry.init.skipped` / `sentry.init.deferred`
- `cases.added` / `cases.updated` / `cases.restored` / `cases.soft_deleted` / `cases.purged`
- `import.session.started` / `import.session.completed` / `import.session.failed` / `import.session.cancelled`
- `export.started` / `export.completed` / `export.failed` / `export.cancelled`
- `notification.cycle.started` / `notification.dispatch.completed` / `notification.dispatch.failed` / `notification.action.recorded`
- `circuit_breaker.opened` / `circuit_breaker.closed` / `circuit_breaker.half_open`
- `dead_letter.added` / `dead_letter.delivered` / `dead_letter.retry_scheduled`
- `db.health.degraded` / `db.health.restored`
- `audit.write_failed` / `audit.write_succeeded` / `audit.cleanup_skipped` / `audit.cleanup_completed` (fine-grained audit observability per Cross-Cutting §6.6) + `audit_log.failure` (canonical alert event per Cross-Cutting §6.1 + §6.6 RCG-001 / F-006 reconciliation; replaces the earlier rejected draft name `audit.alert_threshold_reached` REMOVED Batch 11)
- `change_log.persisted` (DEBUG by default) / `change_log.delivery_failed` / `change_log.invariant_violation`
- `communication.connection.lost` / `communication.connection.restored` / `communication.cert.mismatch` / `communication.token.rotated`
- `security.auth.failed` / `security.authz.denied` / `security.path.traversal_rejected` / `security.rate_limit.hit` / `security.body.too_large` / `security.diagnostic.access_denied`
- `lifecycle.boot.started` / `lifecycle.boot.completed` / `lifecycle.shutdown.started` / `lifecycle.shutdown.completed`
- `dr_drill.started` / `dr_drill.completed` / `dr_drill.failed`
- `backup.created` / `backup.failed`
- `eventing.subscriber.failed`
- `metrics.snapshot.failed`
- `health.degraded` / `health.restored` / `health.unhealthy`

The registry is owned by Logging; cross-layer events that already exist in Cross-Cutting Eventing or other layer futures use the same name (no rename). New names must be added to the registry before use.

**Forbidden**: `event_name` not in registry; `event_name` containing free-form text; `event_name` containing PII.

### 9.4 JSONL sink format

`app_jsonl` and `rpc_jsonl` write **one JSON object per line**, with the standard fields in §9.2 + the `extra` dict.

Example (conceptual):
```
{"timestamp":"2026-05-04T12:34:56.789Z","level":"INFO","logger":"services.import","component":"services.import","event_name":"import.session.started","marker_id":null,"message":"Import session started","request_id":"<uuid>","correlation_id":"<uuid>","import_session_id":"<uuid>","schema_version":1,"role":"server","host":"BRAI29","pid":4567,"thread":"MainThread","extra":{"row_count_estimate":1200}}
```

- UTF-8 only.
- Newline-delimited.
- No leading/trailing whitespace inside record.
- Field absence = key omitted (NOT `null` for every absent field — null reserved for fields that are explicitly null per schema).

### 9.5 Logger naming convention

Loggers continue to use `logging.getLogger(__name__)`. The `__name__` already reflects the layer:
- `modules.cases_db` → `component=database.cases_repository` (set in logger config map).
- `services.notification_cycle` → `component=services.notification`.
- `ui.windows.cases_screen.cases_screen` → `component=ui.cases_screen`.

Logging owns the **module name → component name** mapping (configured in the structured adapter at bootstrap). New modules added to a layer inherit the layer's component automatically via prefix matching.

### 9.6 Log levels policy

| Level | Use | Examples |
|-------|-----|----------|
| `DEBUG` | Development tracing; verbose state transitions; SHOW-SPY events | `change_log.persisted`, `eventing.dispatch.completed` |
| `INFO` | Normal operational events | `cases.added`, `import.session.completed`, `circuit_breaker.closed` |
| `WARNING` | Unusual but non-failing events; partial-state init; transient failures that did not cause user impact | `audit.write_failed` (single), `eventing.subscriber.failed` (single), `sentry.init.deferred`, F-13 invariant violation |
| `ERROR` | Failures requiring attention; user impact occurred OR threshold reached | `import.session.failed`, `audit_log.failure` (canonical per Cross-Cutting §6.1; replaces rejected draft `audit.alert_threshold_reached`), `circuit_breaker.opened`, `cert.mismatch` |
| `CRITICAL` | Process integrity at risk; immediate operator action needed | `lifecycle.boot.failed` (LoggingSetupError), unhandled exception in main, `db.unrecoverable` |

**Level escalation rules** (preserved per current SENT-INV-10 KNOWN LIMITATION pattern):
- Logger MUST NOT silently demote ERROR to WARNING.
- Partial-state init (Sentry `failed:* → initialized`) emits WARNING with KNOWN LIMITATION reference (§16.10).

### 9.7 `extra` field policy

Per-call `extra={...}` dict carries structured context. Closed key set per `event_name` (declared in registry; new keys require registry update).

Examples:
- `cases.added` extras: `case_id, scope, fields_changed, version`.
- `import.session.completed` extras: `import_session_id, inserted, updated, skipped, statuses_added, duration_ms, backup_path` (path is a tokenized form per §11.4).
- `circuit_breaker.opened` extras: `breaker_name, prior_state, failure_count, threshold`.

**Forbidden in `extra`**:
- ❌ Raw secret values (token, password, salt, private key).
- ❌ Raw business field values (trademark_name, app_no, country, mark_text — per `_SENSITIVE_KEYS` closed list, §11.3).
- ❌ Raw file content / Excel rows.
- ❌ Raw stack traces (those go in the dedicated `traceback` field after redaction).
- ❌ Free-form dicts of unknown shape.

### 9.8 Schema version

`schema_version: 1` for first-impl. Increments on:
- Adding/removing a standard field.
- Changing field type / serialization.
- Changing redaction semantics in a way visible to consumers.

Adding a new `event_name` does NOT bump schema_version (it's an additive registry change).

### 9.9 Server vs client log differences

Per §18:
- **Server logs**: full JSONL machine-readable + optional human console; full `request_id` propagation; metrics collector reads server-side state.
- **Client logs**: same JSONL schema; `correlation_id` carries the chain back to server; never logs DB credentials (none on client per UI §6.1); never logs server-internal field values it received (UI redaction guarantees per §11).
- **Standalone logs**: combined; same schema; `correlation_id` chain is in-process.

### 9.10 Bootstrap idempotency + thread-safety contract

Preserves LOG-INV-01 / LOG-INV-02 / LOG-INV-09 / Snake.md 7.18:
- `LoggingBootstrap.start()` is idempotent (safe to call multiple times; second call is a no-op).
- `LoggingBootstrap.start()` is thread-safe (internal lock wraps the entire init).
- The sentinel `_logger_initialized`-equivalent is encapsulated as private state of the `LoggingBootstrap` instance — not a module-level global.
- `LoggingBootstrap.start()` creates the logs directory (mkdir) — never at module import time (LOG-INV-09 / F-008).

### 9.11 Fail-loud bootstrap contract

Preserves LOG-INV-03 (F-002 / F-003) + LOG-INV-04 + LOG-INV-11:
- `LoggingBootstrap.start()` raises typed `LoggingSetupError` (NOT `OSError`) on any of:
  - Logs directory cannot be created.
  - No usable handler attached after init (at-least-one-observable check).
- Caller (Lifecycle's composition root) catches `LoggingSetupError` → invokes the OS-native fatal handler (currently `MessageBoxW` on Windows; future: typed contract that delegates to OS adapter) → `sys.exit(1)`.
- Logging owns `LoggingSetupError`. Lifecycle owns the fatal-handler dispatch.

### 9.12 No module-level globals as authoritative state

Preserves Architecture Rules §7.1:
- `_logger_initialized` becomes private state on the `LoggingBootstrap` instance.
- `_enabled`, `_release` (Sentry) become private state on the `SentryAdapter` instance.
- `_init_error`, `_init_error_lock` (health) become state on the `HealthAssessor` / `InitState` adapter.
- `_SENTRY_INIT_LAST_OUTCOME` becomes private state on the `SentryBootstrap` adapter.
- The `globals()['_logger_initialized'] = True` mutation is removed (current `utils/logger.py:393`).

### 9.13 PIL / third-party noise filter

Preserves LOG-INV-08 + current `utils/logger.py:301`:
- Bootstrap silences known noisy third-party loggers (`PIL`, `urllib3`, etc.) by setting their level to WARNING by default.
- New third-party noise sources are added to the silenced list via Configuration (avoid hardcoding).

### 9.14 Lazy formatting + structured-context APIs

Loggers use lazy formatting (`logger.info("foo %s", value)`) for performance.

Structured calls (preferred for new code):
```
logger.info(
    "import.session.completed",  # message ≈ event_name for grep-friendliness
    extra={
        'event_name': 'import.session.completed',
        'import_session_id': sess_id,
        'inserted': r.inserted,
        'updated': r.updated,
        'duration_ms': r.duration_ms,
    },
)
```

The structured adapter ensures `event_name` from `extra` populates the standard field. Free-form `logger.info("import done")` calls remain valid during migration; static check warns when `event_name` is missing for INFO+ logs that match known taxonomies (§29).

### 9.15 Forbidden in structured logging

- ❌ `print(...)` in production code (per audit script + §29.1). Allowed only in approved CLI entry-point scripts.
- ❌ Direct file writes to `logs/*.log` outside the Logging-owned sinks.
- ❌ `setup_logging` invocations from non-bootstrap code paths.
- ❌ Hardcoded log paths in non-Logging code (consume via Logging contract).
- ❌ Free-form `logger.info(f"... {secret} ...")` — Redactor cannot recover from f-string concatenation; pass values via `extra` instead.

### 9.16 Acceptance for structured logging

- [ ] Per-record schema validator passes on all logged records (test runs synthetic logs through a JSON schema check).
- [ ] LOG-INV-01..11 each have a passing test (idempotency, thread-safety, fail-loud, at-least-one-observable, sentinel-at-end, propagate=False, UTF-8, side-effect-free import, rotation resilience, NOT OSError, PIL silenced).
- [ ] `event_name` field present on all INFO+ records that match taxonomy.
- [ ] No `print(...)` in production code (CI grep).
- [ ] No `globals()['_logger_initialized']` mutation pattern.
- [ ] No module-level `_enabled` / `_release` / `_init_error` as authoritative state (encapsulated in adapters).

---

## 10. Correlation / Trace Context Architecture

> **هذا قِسم إِلزامي.** Logging owns the correlation ID **model**; Communication assigns IDs at request boundary; every layer propagates explicitly via IdentityContext / typed contexts. ContextVars allowed only at boundary adapters per Communication §11.10 corrected — never as authority for business decisions.

### 10.1 Correlation ID model

Logging defines the following correlation ID types:

| ID | Source / generator | Lifetime | Propagation |
|----|---------------------|----------|--------------|
| `request_id` | Communication assigns at inbound HTTP request boundary (per Communication future §10) | Per request | Carried in HTTP headers + IdentityContext + every log line during the request |
| `correlation_id` | Communication assigns at inbound; if absent, equals `request_id` | Per cross-process chain | Propagated to background jobs, published events, SSE clients, and log lines. Carries client UI action → server Application Service → background job → published event chain |
| `event_id` | Cross-Cutting Eventing primitive assigns per published instance (per Cross-Cutting §5.11) | Per published event | Carried in `EventInstance.event_id`; subscribers log it |
| `job_id` | Services & Jobs WorkerPool / scheduler (per Services & Jobs future §22) | Per job instance | Carried in CancelToken context + logged on every per-job log line |
| `import_session_id` | Services & Jobs ImportApplicationService (per Services & Jobs future §11) | Per import wizard run | Logged on analyze + commit + cancel + completed |
| `diagnostic_id` | Logging excepthook / typed-error boundary (§26.5) | Per user-error event | Logged with technical detail; surfaced to UI in user-visible message |
| `case_id` | Database (per case) | Persistent | Logged as safe reference; NOT a correlation ID — domain identifier (treated per redaction rules §11) |

### 10.2 ID format

- All IDs except `case_id` are UUID4 hex strings (32 hex chars; lowercase) for first-impl.
- `case_id` is the existing integer primary key (unchanged from Database).
- `event_id` format owned by Cross-Cutting Eventing; Logging consumes whatever opaque format Eventing provides.

### 10.3 Propagation rules

#### Server-side (Communication assigns at request boundary)
1. Communication's HTTP middleware reads `X-Request-Id` header (or generates one if absent) and `X-Correlation-Id` header (or sets equal to `request_id` if absent).
2. Both IDs are stored on the typed `IdentityContext` (or a sibling `RequestContext`) passed to Application Services.
3. Application Services pass the context to BL + Repository + WorkerPool (per Services & Jobs §22 + future Application Service surface).
4. WorkerPool propagates `correlation_id` (and assigns `job_id`) to background workers.
5. Eventing primitive propagates `correlation_id` on published events.
6. SSE producer includes `correlation_id` in the event envelope so client subscribers can chain.

#### Client-side (Communication propagates over HTTP)
1. UI action constructs `IdentityContext` with a fresh `request_id` per call (UI §7.7).
2. ApiClient writes `X-Request-Id` and `X-Correlation-Id` headers per request.
3. Communication server reads them; same chain continues server-side.
4. SSE client receives events with `correlation_id`; UI subscribers log with it.

#### In-process (standalone)
- Same model — `IdentityContext` constructed at UI call boundary; passed through Application Services; same `correlation_id` chain in-process.

### 10.4 ContextVars role (clarified per Communication §11.10 corrected)

- ContextVars **MAY** be set by Communication's request middleware as a Logging-correlation convenience for code paths that do not naturally receive `IdentityContext`.
- ContextVars are **read-only** outside Communication's middleware + Logging's correlation adapter.
- ContextVars are **NEVER** an authority source for business / authorization / scope / audit decisions. Those use explicit IdentityContext.
- Logging's structured adapter MAY read ContextVars (`current_request_id`, `current_correlation_id`, `current_user_hash`, `current_scope`) to enrich log records when not provided in the call's `extra` — this is a convenience, not authority.
- Static check (per §29.5 + Communication §27.6 + UI §29.5): no ContextVar reads as authority outside the boundary middleware + Logging correlation adapter.

### 10.5 IdentityContext explicit (cross-reference)

Per Communication §11.10 corrected + UI §31.4 + this file §10.4:
- IdentityContext is the authoritative carrier of identity / scope / source / `request_id` / `correlation_id`.
- Every Application Service / Gateway method accepts explicit IdentityContext (per UI §4.4 + §7.7).
- Logging logs the **observable subset** of IdentityContext (user_hash, scope, source, request_id, correlation_id) — never raw user fields, never raw secrets.

### 10.6 SSE / event propagation

Per Communication future §14 / §19 + Cross-Cutting Eventing §5:
- Server-side post-commit event publication carries `correlation_id` in the event envelope.
- SSE delivers; client `EventStreamClient` re-publishes locally via injected `EventPublisher`.
- Client subscribers receive `EventInstance.correlation_id`; Logging records it.
- Client UI action → server → event → client subscriber chain is observable end-to-end via `correlation_id` queries across server + client log files.

### 10.7 UI action correlation

Per UI §7.7 + this file §10.3:
- UI screen constructs `IdentityContext` at user action boundary (button click, form submit).
- Each call may rotate `request_id` (per UI §7.7) while preserving `correlation_id` for the screen's "user task".
- Log record carries both `request_id` (per call) and `correlation_id` (per task).

### 10.8 Background job correlation

Per Services & Jobs future §22:
- Application Service that submits a job to WorkerPool passes the current `correlation_id`.
- Worker logs include both `correlation_id` (chain) and `job_id` (this job instance).
- Job-published events carry the same `correlation_id`.

### 10.9 Diagnostic ID

Per §26.5:
- `diagnostic_id` is generated at the boundary where a user-visible error is created (typically Communication's error mapping or UI's error display).
- Logged with technical detail (full redacted traceback, exception class, request context).
- Returned to UI in the typed error envelope; UI displays it to the user.
- Never substitutes for correlation_id; `diagnostic_id` is **per-error-instance**, while `correlation_id` is **per-task-chain**.

### 10.10 Forbidden in correlation

- ❌ Reading ContextVars as authority for business decisions in any layer.
- ❌ Logging that decides workflow based on `correlation_id` (correlation IDs are observation, not control flow).
- ❌ Re-using `request_id` across requests / threads / processes.
- ❌ Storing correlation IDs in domain rows (those columns are owned by Database for audit; correlation IDs flow through Application Service → Database via approved Repository contract — no Logging-owned column).
- ❌ Hashing IdentityContext.user with `request_id` to form `user_hash` (user_hash uses the per-install salt per §16.8).

### 10.11 Acceptance for correlation

- [ ] Test: client UI action → server Application Service log → background job log → published event log → client subscriber log all share the same `correlation_id`.
- [ ] Test: Communication generates `request_id` if header absent.
- [ ] Test: Communication propagates client-supplied `X-Request-Id` if present.
- [ ] Test: ContextVars are never read as authority in BL / Services / Database / UI (static check + AST guard).
- [ ] Test: Logging's structured adapter enriches log records from ContextVars only when `extra` does not specify the field.
- [ ] Test: `diagnostic_id` differs from `correlation_id` (different generation scheme).

---

## 11. Redaction / Privacy / Secret Safety

> **هذا قِسم إِلزامي.** Per Manifest §5 row "PII redaction" + Architecture Rules §3 + current SENT-INV-02 / DIAG-INV-02..07: **No secret value, no raw business field, no raw file content, no full traceback may leave the process before passing through the Logging-owned Redactor.**

### 11.1 Redaction is non-negotiable

Logs, diagnostic snapshots, diagnostic bundles, external-reporting submissions — every output that leaves the process or is written to disk is redacted by a deterministic Logging-owned Redactor. The Redactor is invoked **before** any sink; no sink may be added without the Redactor in front of it.

This is the load-bearing privacy invariant. Removing or weakening redaction = privacy / security violation.

### 11.2 Redaction scope

The Redactor applies to:
1. Log records (all sinks: app_jsonl, rpc_jsonl, console_human, external_reporter).
2. Diagnostic snapshot payloads.
3. Diagnostic bundles.
4. External reporting events (Sentry).
5. UI manual report path (via public `redact_text` per F-008 / DIAG-INV-03).

It does NOT apply to:
- Audit rows (Database owns audit; audit content is the legal record per §7).
- Domain DB rows (Database owns; not Logging concern).
- UI-rendered field values within the local process (UI shows decrypted values per UI §16.4 — but never logs them).

### 11.3 Secret / PII classification

Logging owns the closed-list classification. Per current `_SENSITIVE_KEYS` (21 keys) + new additions for first-impl future:

| Data type | May log? | Form | Redaction rule | Owner |
|-----------|----------|------|----------------|-------|
| Bearer token | ❌ Never | — | Replaced with `[redacted:token]` | Communication / Configuration |
| Refresh / session token | ❌ Never | — | `[redacted:session]` | Communication / Configuration |
| DB password | ❌ Never | — | `[redacted:secret]` | Configuration / SecretProvider |
| Cert private key | ❌ Never | — | `[redacted:cert-key]` | Communication / SecretProvider |
| Cert fingerprint | ✅ Yes | First 16 chars + `...` | Public-safe truncation | Communication |
| Invite token (pairing) | ❌ Never | — | `[redacted:invite]` | Communication / pairing |
| Sentry user salt | ❌ Never | — | `[redacted:salt]` | Configuration / SecretProvider |
| Server URL | ⚠ Hostname only | `https://<host>` (port + path stripped) | Path token | Communication / Configuration |
| File path | ⚠ Tokenized | `{BASE_DIR}/...`, `{LOCALAPPDATA}/...`, `{USERPROFILE}/...`, `{APPDATA}/...`, `{HOME}/...` | Path redaction map (§11.4) | Logging |
| Username (OS) | ⚠ Hashed | `user_hash` 16-hex per §16.8 | Per-install salted hash | Logging |
| IP address | ⚠ Yes (boundary only) | Stored in audit (R4-8); logged at security events; **never** in arbitrary application logs | Inclusion only at security events + audit; not in domain-event logs | Communication |
| `case_id` | ✅ Yes | Integer | Pass-through | Database / Logging logs as reference |
| `trademark_name` / `trademark_ar` / `trademark_en` | ❌ Never | — | `[redacted:business]` | BL / Database |
| `mark_text` | ❌ Never | — | `[redacted:business]` | BL / Database |
| `client_name` / `client_name_ar` / `client_name_en` | ❌ Never | — | `[redacted:business]` | BL / Database |
| `applicant`, `owner`, `owner_name`, `agent_name`, `address` | ❌ Never | — | `[redacted:business]` | BL / Database |
| `app_no`, `reg_no` | ❌ Never | — | `[redacted:business]` | BL / Database |
| `country` | ⚠ ISO code only | 2-letter ISO | If used as filter; never as label | BL / Database |
| Import row (Excel) | ❌ Never | — | `[redacted:row]` | Services & Jobs |
| Imported file content | ❌ Never | — | `[redacted:file]` | Services & Jobs |
| Attachment bytes | ❌ Never | — | `[redacted:attachment]` | Services & Jobs |
| Generic payload dict | ⚠ Recursive walk | Field-level redaction per closed list | Closed list (§11.6) | Logging |
| Exception traceback | ⚠ Redacted | Frame-locals dropped; path tokens applied; secret keys scrubbed | `_scrub_frames` + path map + key list | Logging |
| Settings values (non-secret) | ✅ Yes | Pass-through | Per Configuration `is_secret` flag | Configuration |
| Settings values (secret) | ❌ Never | — | `[redacted:secret]` | Configuration |
| Notification payload | ⚠ Yes (display-ready DTO) | Includes `case_id`, `status`, `days_remaining`; never raw business fields | Field-level: drop business fields; keep IDs / counts | Services & Jobs / Logging |

### 11.4 Path redaction map

Preserves DIAG-INV-02 (Batch 05 / Snake.md 7.19):
- Map entries: `(prefix, token)` where `prefix` is a file-path string and `token` is a placeholder.
- Default entries (Configuration may extend per role):
  - `BASE_DIR` → `{BASE_DIR}` (current install root).
  - `LOCALAPPDATA` env → `{LOCALAPPDATA}`.
  - `APPDATA` env → `{APPDATA}`.
  - `USERPROFILE` env → `{USERPROFILE}`.
  - `HOME` env → `{HOME}`.
- Sort order: longest-first (so `LOCALAPPDATA` replaces before `USERPROFILE` if nested).
- Matching: case-insensitive (preserves DIAG-INV-02; current implementation uses manual `lower()` + `find()` + splice, no regex needed).
- Idempotent: tokens (`{BASE_DIR}` etc.) cannot re-match real paths.
- Recursive: applies to dict / list / tuple values.

### 11.5 Public `redact_text` surface

Preserves F-008 (2026-04-24) + DIAG-INV-03:
- Logging exposes `Redactor.redact_text(s: str) -> str` as a stable public API.
- UI manual report path (currently `ui/settings_window.py:921`) consumes this to ensure the same redaction applies regardless of the report origin.
- AST guard test ensures the public surface is preserved (AST-level check — same pattern as current `tests/test_F008_diagnostic_redaction.py`).

### 11.6 Recursive walking + closed-list keys

Preserves DIAG-INV-06 / DIAG-INV-07 + SENT-INV-02 _SENSITIVE_KEYS:
- `Redactor.redact(value)` walks dict / list / tuple recursively.
- For dict: each `key` is matched against the **closed PII key list**; if matched, value replaced with `[redacted:<class>]`.
- For string values: path redaction map applied + free-text scrub (§11.7).
- Non-string scalars pass through unchanged.
- Tuple immutability preserved by reconstructing a new tuple.

### 11.7 Free-text scrub + traceback handling

Preserves SENT-INV-09 (256-char regex bound) + SENT-INV-03 (`include_local_variables=False`) + SENT-INV-02 (frame vars overwrite):
- Free-text strings (within messages, exception messages) are scrubbed via a bounded regex that detects quoted payloads and strips their content.
- Traceback frames have `frame.locals` removed entirely (NOT just redacted) — Logging-owned scrubber overwrites with placeholder `{'_': '[redacted by scrubber]'}`.
- Exception class name + message preserved (after redaction of message); full frames preserved as path + line numbers (no locals).
- Threads frames also scrubbed (MAIN-13 preserved).

### 11.8 Diagnostic bundle redaction

Per §12.8:
- Bundle assembly invokes Redactor on every collector payload before serializing.
- Bundle wrapper itself contains no secrets.
- Bundle includes a `redaction_version` field so consumers know which redactor version was applied.

### 11.9 External reporting redaction

Per §16.5:
- Sentry adapter's `before_send` hook invokes the Redactor.
- Defensive wrapper (SENT-INV-04 preserved): if Redactor itself raises, send a minimal placeholder event with `tags={'scrubber_failed':'true'}` instead of dropping the event AND instead of leaking unscrubbed data.
- If the Redactor module is missing entirely (e.g., import error), Sentry adapter is **disabled** (fail-closed per §16.13).

### 11.10 Closed-list extension procedure

When a new PII / secret type is introduced (e.g., new business field, new credential type):
1. Add to the closed list in §11.3 (architecture amendment).
2. Add a corresponding redaction rule in the Redactor implementation.
3. Add an AST guard / fuzz test demonstrating the new rule fires.
4. Update the existing AST guards on `_SENSITIVE_KEYS` and path redaction map.
5. Bump Redactor version.
6. Update the future implementation blueprint.

### 11.11 Screenshots policy

- Screenshots are **excluded** from automatic diagnostic capture by default.
- A future explicit user-consent flow MAY allow capture-on-demand for support; per §30 open question, this is deferred.

### 11.12 No raw Excel / import rows in logs

Per current SENT-INV-02 + Snake.md 7.14:
- Import row dicts redacted via `_SENSITIVE_KEYS` ('row', 'case', 'case_dict', 'payload').
- Frame-locals containing `row` overwritten by `_scrub_frames`.
- Future: import session log emits redacted summaries (`row_count`, `error_count`, `fixable_count`) — never raw rows.

### 11.13 Forbidden in redaction

- ❌ A sink that bypasses the Redactor.
- ❌ Logging code that conditionally skips redaction "for performance" or "for debugging".
- ❌ A new sensitive key added without updating `_SENSITIVE_KEYS` + AST guard.
- ❌ Logging the salt value, even at DEBUG (use `salt_present: bool` instead).
- ❌ Logging full bearer token even at DEBUG.
- ❌ Logging entire HTTP request body / response body in any log.
- ❌ Redaction performed AFTER the sink (must be before).

### 11.14 Acceptance for redaction

- [ ] Per row in §11.3: a fuzz test demonstrating the rule fires for sample inputs.
- [ ] AST guard: `_SENSITIVE_KEYS` closed list size and content audited; CI fails if modified without explicit approval marker.
- [ ] AST guard: path redaction map closed list audited.
- [ ] Test: scrubber crash → defensive wrapper produces `tags={'scrubber_failed':'true'}` placeholder (SENT-INV-04 preserved).
- [ ] Test: `redact_text` public surface preserved (AST guard).
- [ ] Test: traceback locals never appear in any sink output.
- [ ] Test: free-text quoted payload bounded at 256 chars.
- [ ] Test: path redaction longest-first, case-insensitive, idempotent.
- [ ] Test: missing Redactor → external reporting disabled (fail-closed).

---

## 12. Diagnostics Architecture

> **Per Manifest §4.13 split:** Logging owns payload schema + collector registry + redaction policy + bundle format; Communication exposes route + auth (§25); Configuration controls enablement; UI may display or download (UI §16 + §17). Per DIAG-INV-05: collectors are read-only.

### 12.1 Diagnostic collector registry

Logging owns a typed registry of named collectors:

```
class DiagnosticCollector(Protocol):
    name: str             # e.g., 'database.health', 'communication.connection_status'
    timeout_seconds: float
    redaction_required: bool   # always True for first-impl
    def collect(self, ctx: CollectionContext) -> CollectorResult: ...
```

`CollectorResult` is a frozen dataclass:
```
@dataclass(frozen=True)
class CollectorResult:
    name: str
    status: Literal['ok', 'failed', 'timeout', 'skipped']
    payload: dict        # collector-specific payload AFTER redaction-eligible
    duration_ms: int
    error: str | None    # redacted; null on success
```

Collectors are registered at bootstrap by each layer's owner (or by a central registration in Lifecycle composition). Logging's registry provides:
- `register(collector)` — add a collector.
- `unregister(name)` — remove (used in tests).
- `collect_all(timeout_total) -> tuple[CollectorResult, ...]` — invoke all in sequence (or bounded-concurrency) with per-collector timeouts; return all results (failed collectors do not prevent others' inclusion).

### 12.2 Collector categories

Per spec §12 + Manifest §4.13:

| Category | Example collectors | Owner of underlying source |
|----------|---------------------|------------------------------|
| **Runtime / environment** | `runtime.python_version`, `runtime.role`, `runtime.uptime_seconds`, `runtime.host`, `runtime.pid` | Logging (computes from process state) |
| **Configuration summary** | `configuration.role`, `configuration.theme`, `configuration.thresholds` (non-secret subset) | Configuration future |
| **Communication status** | `communication.role`, `communication.last_sse_event_at`, `communication.cert_fingerprint_short`, `communication.connection_state` | Communication future |
| **Database health summary** | `database.schema_version`, `database.journal_mode`, `database.quick_check`, `database.case_count`, `database.last_backup_at`, `database.last_backup_size_mb`, `database.volume_free_fraction` | Database future |
| **Job / scheduler status** | `scheduler.last_tick_at`, `jobs.active_count`, `jobs.dead_letter_size`, `jobs.last_failure` | Services & Jobs future |
| **Eventing status** | `eventing.subscriber_count`, `eventing.recent_failures`, `change_log.snapshot` | Cross-Cutting Eventing + Communication |
| **UI status (client only)** | `ui.active_window_count`, `ui.last_user_action_at` (no business data) | UI future |
| **Logging sink status** | `logger.app_jsonl.size_mb`, `logger.rpc_jsonl.size_mb`, `logger.last_rotation_at`, `logger.handlers_attached_count` | Logging |
| **Recent errors summary** | `errors.last_error_at`, `errors.error_count_last_hour`, `errors.last_diagnostic_id` | Logging |
| **Circuit breaker state** | `circuit_breaker.<name>.state`, `circuit_breaker.<name>.last_transition_at` | Cross-Cutting Reliability |
| **Dead-letter summary** | `dead_letter.queue_size`, `dead_letter.oldest_entry_at` | Services & Jobs |
| **Backup / DR status** | `backup.last_at`, `backup.last_size_mb`, `dr_drill.last_at`, `dr_drill.last_status` | Database / MaintenanceService / DR owner (per §30) |

### 12.3 Collector contract per layer

Each layer that exposes a collector implements the `DiagnosticCollector` Protocol and registers its collectors at bootstrap. Examples:
- Database future exposes `DatabaseHealthCollector` returning the snapshot via approved read-only Repository / Engine contract.
- Communication future exposes `CommunicationStatusCollector` returning typed snapshot.
- Services & Jobs future exposes `JobsStatusCollector` returning typed snapshot.
- Configuration future exposes `ConfigurationSummaryCollector` returning non-secret subset of settings (per Configuration §6).

Logging owns:
- Its own collectors (Logging sink status, Recent errors summary).
- The registry / aggregator.
- The cross-collector timeout policy.

### 12.4 Read-only via approved contracts

Collectors consume **read-only** contracts:
- Database collector calls a typed `DatabaseDiagnosticView` (read-only DTO, no mutating SQL).
- Communication collector calls a typed `CommunicationStatusView`.
- Configuration collector calls Configuration's `ConfigStoreView` (already typed read-only per Configuration future).

Logging never calls Repository writes, Application Service mutating methods, Database `BEGIN`, or any state-changing API.

### 12.5 Diagnostic snapshot schema

```
@dataclass(frozen=True)
class DiagnosticSnapshot:
    schema_version: int           # = 1 for first-impl
    timestamp: str                # ISO 8601 UTC
    role: Literal['server', 'client', 'standalone']
    host: str
    pid: int
    redaction_version: int        # Redactor version applied
    collectors: tuple[CollectorResult, ...]
    # Aggregated convenience fields (filled from collectors for backward compat with current /diagnostic):
    version: str
    uptime_seconds: float
    case_count: int | None
    schema_db_version: int | None
    last_backup_at: str | None
```

The convenience fields preserve current `/diagnostic` payload compatibility (per current §07 + V-LCH-01) while the typed `collectors` tuple becomes the canonical surface.

### 12.6 Bundle format

Diagnostic bundle = a serializable archive (JSON for first-impl; format may evolve per §30 open question):
```
@dataclass(frozen=True)
class DiagnosticBundle:
    schema_version: int
    snapshot: DiagnosticSnapshot
    recent_log_excerpts: tuple[LogExcerpt, ...]   # last N log lines from app_jsonl + rpc_jsonl, redacted
    metrics_snapshot: MetricsSnapshot | None      # optional
    redaction_version: int
    user_consent_recorded_at: str | None          # null if not exported by user; ISO timestamp if exported with consent
```

Bundle limits:
- Max size: 5 MB compressed (configurable via Configuration; defaults to 5 MB to fit email attachment limits).
- Max log excerpt: last 1000 lines per sink (configurable).
- All payloads redacted before serialization.
- No raw file content / Excel rows / database backups included.

### 12.7 Transport-agnostic facade (preserves DIAG-INV-01 / R7-5)

The current `utils/diagnostic.py:fetch()` selects local vs remote per `app_config.role()`. Future preserves this:
- Logging exposes a `DiagnosticGateway` Protocol with `fetch_snapshot()` and `fetch_bundle()`.
- Two implementations:
  - `InProcessDiagnosticGateway` — invokes the local registry.
  - `RemoteDiagnosticGateway` — calls Communication's ApiClient → server `/diagnostic` (or `/diagnostic/bundle`).
- Lifecycle composition wires the appropriate implementation per role.
- The current cross-layer reverse import (`utils/diagnostic.py` → `server.rpc_app` + `modules.api_client`) is removed; Logging's gateway depends on injected Protocols, NOT direct imports.

### 12.8 Bundle assembly + redaction order

Per §11.8 + §12.6:
1. Logging invokes `collect_all` → tuple of `CollectorResult` (each already redaction-eligible).
2. Logging captures recent log excerpts from local sinks (already redacted at write time).
3. Logging applies `Redactor.redact(snapshot)` once more as defense in depth (idempotent; tokens cannot re-match).
4. Logging serializes to JSON.
5. If user consent flow is required (UI-driven), bundle is held until consent recorded; consent timestamp is included in the bundle metadata.

### 12.9 Collector failure isolation

Per spec §12 + DIAG-INV-04 best-effort:
- One collector raising an exception MUST NOT prevent other collectors from running.
- Each collector wrapped in `try/except`; on exception:
  - `CollectorResult.status = 'failed'`.
  - `error = redact(str(exception))`.
  - `payload = {}`.
- Aggregate snapshot reports failed collectors via `collectors` tuple; consumers (UI / endpoint) display per-collector status.

### 12.10 No state mutation

Per DIAG-INV-05 + Architecture Rules §3:
- Collectors MUST NOT mutate state.
- Collector contract test (§28.10): execute `collect()` against a captured snapshot of system state; verify post-state is byte-equal.
- Static check (§29.6): collector files imported; AST analysis flags any function call known to mutate state (e.g., `cursor.execute(INSERT/UPDATE/DELETE/DROP/...)`, `event_bus.publish(...)`, `set_*(...)`).

### 12.11 No raw secrets / business data in bundles

Per §11 + §12.8:
- Bundles never contain raw bearer tokens, raw business field values, or raw file content.
- Audit guard: AST + fuzz test attempts to inject synthetic secrets into a collector return; snapshot serialization MUST replace them with `[redacted:*]`.

### 12.12 No full imported files

Per current SENT-INV-02 + Snake.md 7.14:
- Bundles never include full Excel / iCal / attachment file contents.
- Bundles MAY include redacted summaries (`row_count`, `error_count_by_type`).

### 12.13 No raw DB dump

- Bundles never include `.db` or `.sqlite` files.
- DR drill verification result MAY appear (`{last_drill_at, last_drill_status, integrity_check_passed: bool, smoke_tests_run: int}`) — no raw schema, no raw data.

### 12.14 Forbidden in diagnostics

- ❌ Collector that calls a mutating Repository / Application Service method.
- ❌ Collector that holds locks across yield points or uses module-level mutable state.
- ❌ Collector that reads `app_config.json` / `secret_store` raw — must consume Configuration view.
- ❌ Logging code that invokes `BEGIN` / `COMMIT` / `ROLLBACK`.
- ❌ Bundle serialization that bypasses Redactor.
- ❌ Collector that imports business modules (BL is pure; collectors observe via Application Service / Repository views).
- ❌ Collector running unbounded (must respect timeout).
- ❌ Collector growing unbounded (payload size cap per collector).

### 12.15 Acceptance for diagnostics

- [ ] Test: every registered collector returns a `CollectorResult` with `status` populated.
- [ ] Test: collector exception → status `'failed'`, error redacted; other collectors run.
- [ ] Test: collector exceeding timeout → status `'timeout'`.
- [ ] Test: snapshot JSON-serializable; passes schema validator.
- [ ] Test: bundle ≤ size cap; serialization invokes Redactor.
- [ ] Test: synthetic secret injected into collector → bundle contains `[redacted:*]`, never raw value.
- [ ] Test: collectors do not mutate state (state snapshot before / after byte-equal for read-only collectors).
- [ ] Test: in-process gateway returns same snapshot fields as remote gateway (parity).
- [ ] Test: missing Redactor → bundle assembly fails-closed (no bundle returned; error logged).

---

## 13. Health / Readiness / Liveness Architecture

> **Per Manifest §4.13 split:** Logging owns health model + per-component check Protocol + payload schema + atomic init-error contract; Communication exposes endpoint (§25); Lifecycle uses health for boot decisions; UI displays. Preserves HEALTH-INV-01..03 + R6-13 + F-044 + F-010.

### 13.1 Status taxonomy

Logging defines a closed status set:

| Status | Meaning | Caller behavior |
|--------|---------|-----------------|
| `OK` | Process healthy; all dependencies serving | Communication serves requests normally; UI shows green |
| `DEGRADED` | Process up; some non-critical dependencies impaired (e.g., circuit breaker half-open, `audit_log.failure` alert active — canonical per Cross-Cutting §6.1) | Communication serves; UI shows banner; operators alerted |
| `UNHEALTHY` | Process up but cannot serve correctly (e.g., DB unreachable, init_error set) | Communication returns 503 from `/rpc` (per R6-13); UI shows red |
| `STARTING` | Boot in progress; dependencies still being initialized | Communication returns 503; UI may show splash |
| `STOPPING` | Graceful shutdown in progress | Communication drains; UI shows shutdown indicator |

### 13.2 Liveness vs readiness vs degraded

Per §2.4–§2.6:
- **Liveness** = process alive (no deadlock, no crash). External orchestrator uses it to decide restart.
- **Readiness** = process ready to accept new work (init complete, dependencies up).
- **Degraded** = ready to serve, but with reduced confidence (some non-critical dependency impaired).
- **Unhealthy** = not ready to serve.

Logging surfaces all three on the typed health response per §13.8.

### 13.3 Per-component health check Protocol

```
class HealthCheck(Protocol):
    component_name: str        # e.g., 'database.engine', 'communication.transport'
    timeout_seconds: float
    severity_if_failed: Literal['DEGRADED', 'UNHEALTHY']

    def evaluate(self, ctx: HealthContext) -> ComponentHealth: ...

@dataclass(frozen=True)
class ComponentHealth:
    component_name: str
    state: Literal['OK', 'DEGRADED', 'UNHEALTHY', 'UNKNOWN']
    reason: str | None     # redacted; null on OK
    last_evaluated_at: str # ISO 8601 UTC
    duration_ms: int
```

Each layer that exposes a health check implements the Protocol and registers at bootstrap. Examples per §13.10.

### 13.4 Health components per role

| Component | Owner of source | Server | Client | Standalone | Severity if failed |
|-----------|------------------|--------|--------|------------|---------------------|
| `database.engine` (connection + writable) | Database future | ✔ | — | ✔ | UNHEALTHY |
| `database.audit_alert` (BUG-06 latch active) | Logging subscriber on `audit_log.failure` (canonical per Cross-Cutting §6.1) | ✔ | — | ✔ | DEGRADED |
| `database.cleanup_skip` (F-07 streak ≥ 3) | Logging subscriber on `db.health_degraded` | ✔ | — | ✔ | DEGRADED |
| `database.volume_free` (free fraction > threshold) | Database collector via approved view | ✔ | — | ✔ | DEGRADED |
| `communication.transport` (HTTP listener bound) | Communication future | ✔ | — | ✔ | UNHEALTHY |
| `communication.connection` (client → server reachable) | Communication future | — | ✔ | — | UNHEALTHY (client) |
| `communication.cert` (cert pinning OK) | Communication future | ✔ | ✔ | — | UNHEALTHY |
| `communication.sse_stream` (server publisher / client subscriber) | Communication future | ✔ | ✔ | — | DEGRADED |
| `eventing.subscriber_health` (no recent subscriber failures) | Cross-Cutting Eventing | ✔ | ✔ | ✔ | DEGRADED |
| `circuit_breaker.<name>` per registered breaker | Cross-Cutting Reliability | ✔ | ✔ | ✔ | DEGRADED if open |
| `services.scheduler` (last tick within deadline) | Services & Jobs | ✔ | — | ✔ | DEGRADED |
| `services.dead_letter` (queue size > threshold) | Services & Jobs | ✔ | — | ✔ | DEGRADED |
| `logging.sink` (each sink writable; rotation OK) | Logging | ✔ | ✔ | ✔ | UNHEALTHY (no sink) |
| `logging.disk_storage` (logs dir free space) | Logging | ✔ | ✔ | ✔ | DEGRADED |
| `configuration.consistent` (Configuration loaded successfully) | Configuration future | ✔ | ✔ | ✔ | UNHEALTHY |
| `lifecycle.init_state` (init_error null after boot) | Lifecycle (sets state); Logging reads atomically (F-044) | ✔ | ✔ | ✔ | UNHEALTHY |

### 13.5 Init-state setter contract (preserves R6-13 + F-044)

Per Manifest §4.13 split:
- **Lifecycle** owns the init-error setter (`set_init_error(message: str | None)`) called from launcher / boot path.
- **Logging** owns the atomic read contract — `HealthAssessor.read_init_error()` acquires the same lock as the setter (atomic read/write per F-044).

Implementation: a single `InitState` adapter encapsulates the lock + value; Lifecycle imports the writer Protocol; Logging imports the reader Protocol; both live in Logging's contract module so the lock is single-source.

### 13.6 Health response payload schema

```
@dataclass(frozen=True)
class HealthResponse:
    status: Literal['OK', 'DEGRADED', 'UNHEALTHY', 'STARTING', 'STOPPING']
    version: str
    uptime_seconds: float
    role: Literal['server', 'client', 'standalone']
    components: tuple[ComponentHealth, ...]
    init_error: str | None     # redacted; null when OK
    timestamp: str
    schema_version: int        # = 1
```

Backward-compat with current `/health` (per current §07 + V-LCH-03):
- `status='ok' | 'error'` is mapped: `OK` → `'ok'`; everything else → `'error'`.
- `reason` field aliases `init_error` when status != OK.
- `version`, `uptime_seconds` preserved.

### 13.7 Atomic init-error visibility (preserves F-044)

Per current `server/rpc_app.py:57-58, 223-238` + correct.md #11:
- `_init_error` + `_init_error_lock` move from `rpc_app.py` to a Logging-owned `InitState` adapter (still a single source).
- Both writer (`set_init_error(message)` invoked by Lifecycle) and reader (`read_init_error()` invoked by `HealthAssessor`) use the same lock.
- `read_init_error()` returns `(present: bool, reason_redacted: str | None)` — the value is redacted **before** caching so subsequent reads cannot leak unscrubbed data.

### 13.8 Aggregator (HealthAssessor)

```
class HealthAssessor:
    def __init__(self, components: tuple[HealthCheck, ...], init_state: InitState):
        ...
    def assess(self, ctx: HealthContext) -> HealthResponse:
        # 1. read init_error atomically (F-044)
        # 2. for each component: evaluate with timeout; isolate failures (per 12.9)
        # 3. aggregate: any UNHEALTHY → overall UNHEALTHY; any DEGRADED → overall DEGRADED; else OK
        # 4. STARTING / STOPPING set by Lifecycle via separate state setter (boot phase / shutdown phase)
        ...
```

The aggregator is invoked synchronously per `/health` request (by Communication's route handler).

### 13.9 Endpoint exposure (cross-reference §25)

Communication's `/health` route handler:
1. Acquires the Logging-owned `HealthAssessor`.
2. Invokes `assess()`.
3. Serializes `HealthResponse` to JSON.
4. Sets HTTP status code: `200` if OK / DEGRADED; `503` if UNHEALTHY / STARTING / STOPPING.
5. Auth-gated per F-010 (preserved): bearer token required.

Logging does NOT define the route, headers, or auth. Communication does.

### 13.10 Per-role component subset

Lifecycle composition root registers the appropriate `HealthCheck` instances per role (per §13.4 table):
- Server: all server-applicable checks.
- Client: client-applicable checks (no DB engine; communication.connection check is critical).
- Standalone: combined.

Unregistered checks do NOT appear in the response — keeps payload minimal.

### 13.11 Forbidden in health

- ❌ Health route definition in `logging_diagnostics/`.
- ❌ Health check that mutates state.
- ❌ Health check without timeout.
- ❌ Health response leaking init_error before redaction.
- ❌ Multiple `_init_error` lock instances (single-source per Logging-owned adapter).
- ❌ Health check importing modules from outside its source layer's diagnostic view.
- ❌ Communication's route handler computing aggregate state inline (must invoke `HealthAssessor.assess()`).

### 13.12 Acceptance for health

- [ ] HEALTH-INV-01 atomic init-error preserved (test: concurrent set/clear/read produces consistent status+reason).
- [ ] HEALTH-INV-02 init-error propagates to `/rpc` 503 (test: set init_error → `/rpc` returns 503 with `RuntimeError("Server not ready")`).
- [ ] HEALTH-INV-03 `/health` auth-gated (F-010; test: unauth → 401; auth → 200/503 per state).
- [ ] Test: per-component check failure isolation (one failing check does not prevent others).
- [ ] Test: per-component check timeout returns `state='UNKNOWN'` and overall DEGRADED.
- [ ] Test: status code mapping (OK / DEGRADED → 200; UNHEALTHY → 503).
- [ ] Test: init_error reason redacted before serialization.
- [ ] Test: per-role component subset (server has DB; client does not).
- [ ] Static check: `_init_error` + lock encapsulated in single Logging-owned adapter (no global mutation).

---

## 14. Metrics Architecture

> **Per Manifest §4.13 split + METR-INV-01..05:** Logging owns metrics naming, label policy, snapshot consistency, OpenMetrics rendering; Communication exposes endpoint (auth-gated); Configuration controls enablement.

### 14.1 Metric type taxonomy

| Type | Purpose | Examples |
|------|---------|----------|
| Counter | Monotonically increasing | `tradem_jobs_started_total`, `tradem_change_log_seq_total`, `tradem_audit_failures_total` |
| Gauge | Point-in-time value | `tradem_change_log_ring_size`, `tradem_db_volume_free_fraction`, `tradem_dead_letter_queue_size` |
| Histogram / timer | Distribution | `tradem_request_duration_ms`, `tradem_import_duration_ms` |

Histograms are **NOT first-impl** — open question §30 (metrics backend choice). For first-impl, gauges + counters only (preserves METR-INV-02 "no new counters").

### 14.2 Naming convention

Format: `tradem_<concern>_<unit_or_aggregation>` — preserves current convention (`tradem_uptime_seconds`, `tradem_change_log_seq_total`, etc.).

Unit suffix:
- `_total` for counters.
- `_seconds`, `_bytes`, `_ms`, `_fraction` for gauge units.
- No suffix for dimensionless gauges (`tradem_change_log_ring_size`).

### 14.3 Closed metric registry

First-impl metric set (closed list — additions require architecture amendment):

| Metric name | Type | Owner of source data | Description |
|-------------|------|----------------------|-------------|
| `tradem_uptime_seconds` | Gauge | Logging (process boot time) | Process uptime |
| `tradem_change_log_seq_total` | Gauge | Communication (snapshot) | Latest persisted seq |
| `tradem_change_log_ring_size` | Gauge | Communication (snapshot) | In-memory ring size |
| `tradem_idempotency_cache_size` | Gauge | Communication | Idempotency cache size |
| `tradem_import_sessions_active` | Gauge | Services & Jobs | Active import sessions |
| `tradem_presence_entries` | Gauge | Communication | Editing presence entries |
| `tradem_rate_buckets_ip` | Gauge | Communication | IP rate-limit buckets |
| `tradem_rate_buckets_token` | Gauge | Communication | Token rate-limit buckets |
| `tradem_db_volume_free_fraction` | Gauge | Database (volume info) | Free space fraction |
| `tradem_audit_failures_total` | Counter | Database (`audit.write_failed` event) | Cumulative audit write failures |
| `tradem_audit_alert_threshold_reached_total` | Counter | Logging subscriber (BUG-06 latch fires) | Cumulative alert events |
| `tradem_circuit_breaker_transitions_total{name=,from=,to=}` | Counter | Cross-Cutting Reliability | Breaker transitions |
| `tradem_dead_letter_queue_size` | Gauge | Services & Jobs | Dead-letter queue size |
| `tradem_jobs_started_total{kind=}` | Counter | Services & Jobs | Job starts by kind |
| `tradem_jobs_completed_total{kind=}` | Counter | Services & Jobs | Job completions by kind |
| `tradem_jobs_failed_total{kind=}` | Counter | Services & Jobs | Job failures by kind |
| `tradem_logger_app_jsonl_size_bytes` | Gauge | Logging | Active app sink size |
| `tradem_logger_rpc_jsonl_size_bytes` | Gauge | Logging | Active rpc sink size |
| `tradem_logger_rotation_failures_total` | Counter | Logging | Rotation failures (LOG-01) |
| `tradem_communication_connection_state{role=,state=}` | Gauge | Communication | Connection state per peer (1 if matching state else 0) |

Adding metrics requires:
1. Architecture amendment + Manifest update.
2. Source-layer owner agreement (the layer providing the source data).
3. AST guard: closed-list match.

### 14.4 Labels policy

- Label names are restricted to a closed list per metric (declared in registry).
- Label values MUST be low-cardinality:
  - `role` ∈ {`server`, `client`, `standalone`}.
  - `kind` ∈ small enum per concern (e.g., job kind).
  - `state` ∈ small enum per concern.
  - `name` for circuit breakers — closed list of breaker names registered at bootstrap.
- Forbidden label values: `case_id`, `trademark_name`, `app_no`, `country`, IP address, user identifier, free-form user input — anything high-cardinality or PII.

### 14.5 No high-cardinality labels (preserves METR-INV-02 spirit)

- AST + lint check: label values resolved to closed-list constants.
- Test: synthetic input with PII → label rejected at registration time.

### 14.6 Snapshot consistency contract (preserves SRV-04 + METR-INV-01)

- For metrics that must be coherent (e.g., `tradem_change_log_seq_total` and `tradem_change_log_ring_size`), the source layer (Communication) provides a typed snapshot (`ChangeLogSnapshot`) computed under the appropriate locks.
- Logging's metrics renderer calls the snapshot Protocol — does NOT acquire the underlying locks itself.
- The lock-pair (`_persist_lock + _changes_lock`) ownership stays with Communication; Logging consumes the snapshot.

### 14.7 OpenMetrics rendering (preserves METR-INV-04)

- Output format: OpenMetrics text exposition (`# HELP / # TYPE / value`).
- Content type: `text/plain; version=0.0.4; charset=utf-8`.
- Renderer is Logging-owned (`MetricsRenderer.render(snapshot) -> str`).
- Communication's `/metrics` route handler invokes the renderer; serves the text.
- Preserves auth-gating (METR-INV-05 + F-010): bearer token required.

### 14.8 In-process for first impl (per spec §14)

- Metrics are computed in-process and exposed via `/metrics` endpoint (current pattern preserved).
- No external metrics backend (Prometheus pushgateway, OpenTelemetry collector) — open question §30.
- Log-derived metrics MAY be added later (parsing JSONL sinks externally) — out of scope for this architecture.

### 14.9 Forbidden in metrics

- ❌ Adding a metric without registry update.
- ❌ Using PII / high-cardinality value as label.
- ❌ Reading internal locks from Communication code (must use snapshot Protocol).
- ❌ Metrics route definition in `logging_diagnostics/` (Communication owns route).
- ❌ Metric value computed inside the route handler (must come from registered source).

### 14.10 Acceptance for metrics

- [ ] Test: SRV-04 lock-pair preserved at Communication snapshot Protocol (concurrent scrape never observes `seq > log_size`).
- [ ] Test: every metric in §14.3 registry rendered with valid OpenMetrics syntax.
- [ ] Test: closed-list label values enforced (synthetic PII attempt rejected).
- [ ] Test: `/metrics` requires auth (F-010 preserved).
- [ ] Test: metric scrape returns `text/plain; version=0.0.4; charset=utf-8` content type.
- [ ] Test: missing source snapshot → metric omitted (NOT a default 0 — explicit absence).

---

## 15. Exception / Error Reporting Architecture

> **Per Logging §4.13 + spec §15:** Logging owns the process-level excepthook + typed-error vs unexpected classification + log emission + external-reporting submission policy. UI mapping is owned by UI (§19.1) + Communication (wire mapping). Preserves HOOK-INV-01..03 + Patch 1 #23.

### 15.1 Two-stage excepthook (preserves HOOK-INV-01)

Per current `main.py:551-568, 2973-2991`:
- **Stage 1 (module-level)**: at module import time, install a minimal handler that logs CRITICAL and delegates to original. Captures exceptions occurring during early import before main runs.
- **Stage 2 (main-level)**: after `setup_logging`, install the full handler that classifies exceptions, logs structurally, forwards to `ExternalReporter` (Sentry), then delegates to the previously-stored handler.

The two-stage design is preserved at the Logging-owned `ExcepthookInstaller` Protocol:
```
class ExcepthookInstaller:
    def install_module_stage(self) -> None: ...   # called at Logging module import (no Sentry, no structured adapter)
    def install_main_stage(self, sentry_adapter: ExternalReporter) -> None: ...   # called by Lifecycle after bootstrap
```

### 15.2 KeyboardInterrupt preservation (preserves HOOK-INV-02)

Per current behavior:
- Both stages check `issubclass(exc_type, KeyboardInterrupt)`; if yes, delegate to `sys.__excepthook__` directly (default Python behavior).
- KeyboardInterrupt is NEVER logged at CRITICAL by Logging's handler.
- KeyboardInterrupt is NEVER forwarded to Sentry.

### 15.3 Sentry forward never crashes app (preserves HOOK-INV-03 + Patch 1 #23)

- `ExternalReporter.capture(exc_info)` is wrapped in `try/except` inside the excepthook.
- Forward failure → log WARNING + continue.
- Excepthook always delegates to the original last (so Python's default exception display still happens for top-level exceptions).

### 15.4 Typed errors vs unexpected exceptions

Logging classifies captured exceptions:

| Classification | Type | Log level | External report? | UI display? |
|----------------|------|-----------|-------------------|--------------|
| **Typed `ServiceError` subclass** | `VersionConflictError`, `ImportFailedError`, `BackupRequiredError`, `CommunicationUnavailableError`, etc. (per Communication §20.1 + Services & Jobs §6.5) | `WARNING` (most) or `ERROR` (some) per error class severity policy | Per error class policy (most: NO — they are operational; some: YES) | YES — UI has `ErrorDisplay` per UI §19.1 |
| **Unexpected `Exception`** | Any non-typed | `CRITICAL` (excepthook path) or `ERROR` (caught at boundary) | YES (subject to redaction) | YES — UI shows generic "Internal error" + `diagnostic_id` |
| **`KeyboardInterrupt` / `SystemExit`** | — | NEVER logged by Logging excepthook | NO | NO |
| **`LoggingSetupError`** | Logging-owned | CRITICAL fatal-handler path (LoggingSetupError → MessageBoxW → exit) | NO (logging not yet set up) | YES (MessageBox) |

Severity policy is owned by Logging in coordination with Communication's error mapping table.

### 15.5 Exception → log record translation

Per §9.2 + §11.7:
- `exception_type` field = exception class name.
- `exception_message` field = redacted exception message.
- `traceback` field = redacted multi-line string (locals dropped, paths tokenized, secret keys scrubbed).
- `diagnostic_id` field = generated for the user-visible error path (§26.5).
- Level + event_name set per classification.

### 15.6 Process-level handler structure

```
class LoggingExcepthook:
    def __init__(self, redactor, structured_logger, external_reporter, classifier):
        ...
    def __call__(self, exc_type, exc_value, exc_tb):
        if issubclass(exc_type, KeyboardInterrupt):
            self._delegate_to_original(exc_type, exc_value, exc_tb)
            return
        try:
            classification = self._classifier.classify(exc_type)
            redacted_tb = self._redactor.redact_traceback(exc_tb)
            self._logger.emit(
                level=classification.log_level,
                event_name=classification.event_name,
                message=str(exc_value),  # redacted
                exception_type=exc_type.__name__,
                exception_message=self._redactor.redact_text(str(exc_value)),
                traceback=redacted_tb,
                diagnostic_id=generate_diagnostic_id(),
            )
            if classification.report_externally:
                try:
                    self._external_reporter.capture(exc_type, exc_value, exc_tb)
                except Exception:
                    self._logger.emit(level='WARNING', event_name='external_report.failed')
        finally:
            self._delegate_to_original(exc_type, exc_value, exc_tb)
```

The `classifier.classify(exc_type)` returns a typed `Classification` with log_level + event_name + report_externally flag.

### 15.7 Background thread / job exceptions

Per current `modules/scheduler.py:86-103` (Batch 07 / Snake.md 6.7):
- Scheduler / WorkerPool wraps job execution in `try/except`; catches all exceptions; calls `ExternalReporter.capture` (after redaction); re-raises if needed for the WorkerPool's own retry decision.
- Logging exposes a `JobExceptionAdapter` Protocol so Services & Jobs catches → calls Logging adapter → which logs structured + invokes External Reporter (with classification).

### 15.8 Async / Qt event-loop exceptions

- Qt's `QApplication.exceptHook` (if set) routed through the same Logging excepthook (or via a Qt-specific adapter).
- Worker thread exceptions (e.g., from `QThread.run`) caught by the worker's outer try; routed to `JobExceptionAdapter`.

### 15.9 What is logged vs shown to UI vs sent externally

| Source | Log record | UI display | External report |
|--------|------------|------------|------------------|
| Typed `ServiceError` propagated to UI | YES (level per class) | YES (`ErrorDisplay` per UI §19.1) | NO (operational) |
| `VersionConflictError` (OCC) | INFO/WARNING | YES (visible "Edited externally") | NO |
| `CommunicationUnavailableError` | WARNING (transient) / ERROR (sustained) | YES (connection indicator) | NO (operational) |
| `CertificateMismatchError` | ERROR | YES (modal) | YES (security incident) |
| `BackupRequiredError` | ERROR | YES (abort import) | NO |
| `ImportFailedError` | ERROR | YES (with backup path) | YES (after redaction) |
| Unexpected `Exception` | CRITICAL / ERROR | YES (generic + diagnostic_id) | YES (after redaction) |
| Audit `audit_log.failure` (after threshold — canonical per Cross-Cutting §6.1) | ERROR | tray balloon | NO (operational; surfaced via health) |
| `KeyboardInterrupt` | NEVER | NO | NO |

This table is the authoritative cross-reference between Logging and UI's §19.1 error mapping table.

### 15.10 `diagnostic_id` generation

Per §26.5:
- Generated at the boundary that creates the user-visible error.
- For excepthook path: generated inside the excepthook handler (one per handled exception).
- For typed-error path: generated by Communication's error mapping (or Application Service) when the error envelope is constructed.
- Logging records it as `diagnostic_id` field; UI displays it.

### 15.11 Forbidden in exception handling

- ❌ Excepthook that swallows KeyboardInterrupt.
- ❌ Excepthook that crashes (uncaught exception in handler itself).
- ❌ Excepthook that double-installs (idempotent).
- ❌ Excepthook that does NOT delegate to original (must always delegate last).
- ❌ Logging code that re-raises typed `ServiceError` without redaction in log.
- ❌ Logging code that sends raw stack trace to UI.
- ❌ Logging code that sends to External Reporter before redaction.

### 15.12 Acceptance for exception reporting

- [ ] HOOK-INV-01 two-stage installation verified (module + main).
- [ ] HOOK-INV-02 KeyboardInterrupt preserved (test: raise KeyboardInterrupt → original handler invoked, no log emitted).
- [ ] HOOK-INV-03 Sentry forward failure does not crash app (test: forward raises → WARNING logged, original handler invoked).
- [ ] Test: typed `VersionConflictError` → log WARNING, no external report, UI gets `ErrorDisplay`.
- [ ] Test: unexpected `RuntimeError` → log CRITICAL, external report (after redaction), UI gets generic + `diagnostic_id`.
- [ ] Test: `LoggingSetupError` → fatal handler (MessageBoxW + exit); no Logging emit (sinks not initialized).
- [ ] Test: `diagnostic_id` differs per exception instance.
- [ ] Test: scheduler / WorkerPool exception → Logging emits + External Report; job retry / dead-letter unaffected.

---

## 16. External Reporting / Sentry Architecture

> **Per Manifest §6 anti-pattern row "logging/diagnostics داخل Lifecycle main.py":** Sentry init currently lives in `main.py:2250-2473` — moves to a Logging-owned `SentryAdapter` invoked by Lifecycle. Per Manifest §7.4: choice of Sentry vs alternative external reporting provider is **explicit open question §30**.

### 16.1 Decision (final for first impl)

**Retain Sentry as the first concrete `ExternalReporter` implementation.** This decision is provisional pending §30 open question resolution. Other concrete implementations (alternative providers, internal collector) MAY be added; the `ExternalReporter` Protocol is provider-agnostic.

**Rationale**:
- Current implementation already preserves SENT-INV-01..10 (10 invariants); rewriting risks regressions.
- Switching providers requires architectural amendment + redaction adapter validation.
- Provider switch is reversible (Protocol-based wiring).

**Rejected alternatives in the architecture file**:
- ❌ Replace with alternative provider in this architecture step — open question, not blocked here.
- ❌ Drop external reporting entirely — privacy-first defaults still allow opt-in operational reporting.

### 16.2 Opt-in policy (preserves SENT-INV-01)

External reporting is opt-in, gated by:
1. Configuration `error_reporting_enabled: true` AND
2. Non-empty `sentry_dsn` (or equivalent for chosen provider) AND
3. Redactor is loaded and functional (per §16.13).

If any condition fails: external reporter is **disabled**; `ExternalReporter.capture(...)` is a no-op (preserves SENT-INV-07).

### 16.3 ExternalReporter Protocol

```
class ExternalReporter(Protocol):
    enabled: bool
    provider_name: str           # 'sentry', 'internal', etc.

    def capture(
        self, exc_type: type, exc_value: BaseException, exc_tb: types.TracebackType,
        extra_context: dict | None = None,
    ) -> None: ...

    def flush(self, timeout_seconds: float) -> bool: ...

    def close(self) -> None: ...
```

`capture(...)` MUST:
- Apply Redactor before send.
- Handle Redactor failures via defensive wrapper (§16.6).
- Never raise (preserves SENT-INV-07).
- Be safe to call from any thread.

### 16.4 SentryAdapter implementation discipline

The Logging-owned `SentryAdapter` (concrete `ExternalReporter`) preserves all SENT-INV-NN invariants. The documentation lives under `layers/08_logging_and_diagnostics/...`; the target implementation package is `Code/logging_diagnostics/...` per the Implementation Blueprint module-layout decision.

### 16.5 Pre-send redaction guarantee (preserves SENT-INV-02 + SENT-INV-03 + SENT-INV-09)

The adapter's `before_send` hook (Sentry SDK convention) invokes Logging's Redactor on:
- Event extras (closed-list keys per §11.3).
- Breadcrumb data + message free-text (256-char regex bound preserved per SENT-INV-09).
- Frame locals (overwritten with placeholder per SENT-INV-02 layer 4 + `include_local_variables=False` per SENT-INV-03).
- Exception value + frames + threads frames (MAIN-13 preserved).
- LogEntry message.

`request.data` and `query_string` always dropped (preserves SENT-INV-02 layer 1).

### 16.6 Defensive scrubber wrapper (preserves SENT-INV-04)

If the Redactor itself raises during scrubbing:
- Outer wrapper catches the exception.
- Sends a minimal placeholder event: `{level, platform, tags={'scrubber_failed':'true'}, message: '<scrubber failure: detail redacted>'}`.
- This is the **only** path where the placeholder is sent — never as a fallback for "I don't feel like scrubbing this".
- Preserves the Snake.md 7.15 invariant: scrubber crash MUST NOT cause event drop AND MUST NOT cause unscrubbed leak.

### 16.7 capture never crashes (preserves SENT-INV-07)

`SentryAdapter.capture(...)` is wrapped in `try/except Exception`:
- Any exception (Sentry SDK error, network error, Redactor crash) → swallow + log WARNING via Logging structured logger.
- Returns None.
- The caller (excepthook / scheduler / WorkerPool) is unaffected.

### 16.8 Per-install user-hash (preserves SENT-INV-05 + SENT-INV-06 + F-008)

User identifier:
- Salt sourced from `Configuration.SecretProvider` under key `sentry_user_salt` (currently in `local_settings.json`; future moves to SecretProvider properly).
- Salt resolution order:
  1. `TRADEM_SENTRY_SALT` env (≥ 16 chars) — operator override.
  2. SecretProvider stored value.
  3. Generate 256-bit `secrets.token_hex(32)` and persist via SecretProvider.
- User-hash: `sha256(f"{salt}:{raw_user}").hexdigest()[:16]`.
- If salt resolution fails OR salt < 16 chars: **skip `set_user`** (preserves SENT-INV-06; user identifier never sent without proper salt).
- Public-literal salts ('trademarkmonitor-v1' or any constant) are **forbidden** and AST-guard tested (preserves F-008 fix).

### 16.9 SDK config (preserves SENT-INV-03)

Init kwargs (Sentry SDK):
- `dsn` from Configuration.
- `release` from Configuration `app_version`.
- `environment` from Configuration `environment` (default: `'development'`).
- `traces_sample_rate=0.1` (configurable via Configuration).
- `send_default_pii=False`.
- `before_send=<adapter scrubber wrapper>`.
- `max_breadcrumbs=30` (configurable).
- `include_local_variables=False` (preserves SENT-INV-03; with TypeError fallback for older SDK).
- `LoggingIntegration(level=INFO, event_level=ERROR)` — Sentry breadcrumbs from INFO+, events from ERROR+.

### 16.10 Sentry init outcome state machine (preserves SENT-INV-10)

Outcome states (per current `main.py:_log_sentry_init_outcome`):
- `failed:import:<detail>` — SDK import failed.
- `failed:<detail>` — generic init error.
- `already-enabled` — init called twice; no-op.
- `deferred:config-error-latched` — config load failed previously.
- `deferred:no-config-yet` — boot too early.
- `deferred:config-error:<detail>` — current config load error.
- `skipped:disabled` — `error_reporting_enabled=False`.
- `skipped:no-dsn` — no DSN.
- `initialized` — success.
- `skipped:initialize-noop` — SDK noop after partial state.

KNOWN LIMITATION inline tripwire (preserves SENT-INV-10):
- If a previous outcome was `failed:*` AND a later attempt produces `initialized`, log WARNING with `event_name='sentry.init.partial_state_warning'` and a marker reference. The SDK's partial-state verification is the underlying limitation (LIM-SENT-01).

### 16.11 Per-environment / per-role activation

- Per `role`: server / client / standalone all use the same adapter; per-role enablement controlled by Configuration.
- Per `environment`: development / staging / production may enable different sample rates or log-only mode (configurable via Configuration; default conservative).

### 16.12 Offline queue policy

**NOT first-impl** — explicit limitation:
- If network unavailable, Sentry SDK queues events in memory (default SDK behavior).
- No persistent disk queue; events dropped on process exit if not yet sent.
- Acceptable for first-impl; persistent queue is a future enhancement.
- Documented as a KNOWN LIMITATION at the adapter contract.

### 16.13 Fail-closed if scrubber unavailable

Per §11 + §16.5:
- If Redactor module fails to import (e.g., file missing during deployment): SentryAdapter is **disabled** (`enabled = False`); no events sent.
- If Redactor instance fails to construct: same.
- Logged at WARNING; surfaces as `sentry.init.failed:redactor-unavailable` outcome.
- Better to not send than to send unscrubbed.

### 16.14 No secrets in events (cross-reference §11)

Closed list of secret types (per §11.3) is enforced by Redactor. The Sentry SDK's `_SENSITIVE_KEYS` closed list (currently 21 keys) is the same list used in §11.3 — single source of truth.

### 16.15 User consent (deferred to §30 open question)

Per §16.2: opt-in via Configuration is the first-impl consent mechanism. UI may surface a settings checkbox "Send anonymized error reports" tied to Configuration `error_reporting_enabled`. Per-event consent dialogs are deferred (open question §30).

### 16.16 Forbidden in external reporting

- ❌ Sentry init at module-level outside `LoggingBootstrap.start()`.
- ❌ `capture_exception(...)` invocation that bypasses the `SentryAdapter`.
- ❌ Public-literal salt values (any constant string) — AST-guard tested.
- ❌ `set_user(...)` without successful salt resolution.
- ❌ Sending without Redactor in front.
- ❌ External reporting active when `error_reporting_enabled=False` OR DSN empty.
- ❌ Module-level `_enabled` mutation outside the adapter.

### 16.17 Acceptance for external reporting

- [ ] SENT-INV-01..10 each have a passing test.
- [ ] Test: opt-in disabled → `capture` is no-op.
- [ ] Test: scrubber crash → minimal placeholder event sent (SENT-INV-04).
- [ ] Test: salt missing → `set_user` skipped (SENT-INV-06).
- [ ] Test: public-literal salt → AST guard fails build.
- [ ] Test: Redactor missing at boot → SentryAdapter disabled, WARNING logged.
- [ ] Test: KNOWN LIMITATION warning emitted on `failed:* → initialized` sequence.
- [ ] Test: `capture` with KeyboardInterrupt → no-op (consistent with §15.2).

---

## 17. Log Sinks / Storage / Retention

> **Per LOG-INV-06 + R2-6 + LOG-INV-10 + Snake.md 7.17 + LOG-01:** Logging owns sinks, locations, rotation, retention, and crash-safe flush. Per-role sink locations differ (server vs client vs standalone). Configuration provides paths + tunable parameters.

### 17.1 Sink registry

Logging owns a closed sink registry:

| Sink name | Type | Default location | Format | Owner |
|-----------|------|------------------|--------|-------|
| `app_jsonl` | Rotating file | `logs/app.jsonl` (relative to LOGS_DIR) | JSON Lines | Logging |
| `rpc_jsonl` | Rotating file | `logs/rpc.jsonl` | JSON Lines | Logging |
| `console_human` | StreamHandler (stderr) | stderr | Human-readable text | Logging (optional) |
| `external_reporter` | Sentry / external adapter | Network (if enabled per §16) | SDK-defined | Logging via SentryAdapter |
| `app_log_legacy` (transition only) | Rotating file | `logs/app.log` | Human-readable text | Logging (deprecated; removable post-migration) |

Sinks are added to the loggers at bootstrap; **only Logging adds sinks**. No layer creates its own `RotatingFileHandler`.

### 17.2 Sink separation (preserves R2-6)

- `app_jsonl` receives application logs (component != `communication.rpc`).
- `rpc_jsonl` receives RPC traffic only (logger name `'rpc'` or component `communication.rpc`); `propagate=False` on the RPC logger so RPC traffic does not flood `app_jsonl`.
- This preserves the R2-6 fix (RPC traffic separate channel).

### 17.3 Per-role sink locations

| Role | LOGS_DIR base | Notes |
|------|---------------|-------|
| Server | Configuration-supplied (default: `BASE_DIR/logs/`) | Server may run as service; LOGS_DIR may be system path |
| Client | Configuration-supplied (default: `LOCALAPPDATA/Trademark/logs/` — `Trademark` is the **Windows app-data folder name** per app identity, NOT project source-root; preserved at runtime across the project source-root rename to `Code/`) | Per-user; preserves per-machine privacy |
| Standalone | Configuration-supplied (default: `LOCALAPPDATA/Trademark/logs/` — see Client row note on app-data folder identity) | Same as client |

LOGS_DIR is consumed by `LoggingBootstrap.start()` from Configuration — NOT hardcoded in Logging code (§3.2 weakness removed).

### 17.4 Bootstrap timing (Lifecycle owns ordering)

Per §9.10 + §9.11:
- Lifecycle composition root invokes `LoggingBootstrap.start()` as **the very first step** of boot (before any other layer logs).
- If `LoggingBootstrap.start()` raises `LoggingSetupError`, Lifecycle invokes the OS fatal handler (MessageBoxW on Windows; OS adapter Protocol) → `sys.exit(1)`.
- Other layers begin emitting logs only after `LoggingBootstrap.start()` returns successfully.
- `LoggingBootstrap.stop()` invoked as the very last step of shutdown (after all layers stop).

Lifecycle owns the order; Logging owns the bootstrap object + fail-loud invariant.

### 17.5 Rotation policy (preserves LOG-INV-10 + LOG-01 + Snake.md 7.17)

Per current `_RetryRotatingFileHandler`:
- Max file size: per-sink configurable (defaults: app_jsonl 5 MB, rpc_jsonl 50 MB).
- Backup count: per-sink configurable (defaults: app 3, rpc 10).
- Rotation retry: 5 attempts × 100 ms when Windows file lock held by AV / indexer.
- Cooldown after rotation failure: 10 seconds (LOG-01 reduced from 60 s).
- Emergency override: if file size exceeds 3× max during cooldown, force rotation (LOG-01).
- Rotation failure metric: `tradem_logger_rotation_failures_total` counter incremented.

Rotation parameters consumed from Configuration; defaults preserved.

### 17.6 Retention policy

Per spec §17:
- Retention = max age of archived rotations (independent of backup count).
- Default: 30 days (configurable via Configuration).
- After retention expiry, archived rotations are deleted by a Logging-owned cleanup task invoked at bootstrap + periodically.
- Active log file (current rotation) is NOT subject to retention deletion.

This separates Logging retention from Database backup retention (which is owned by Database future).

### 17.7 Permission model

- Log files are created with permissions readable only by the application user and Administrators (Windows).
- For server role, log files MAY be readable by an operator group (configurable).
- Client log files default to user-only.
- Logging creates LOGS_DIR with `mkdir(mode=0o700)` semantics (Windows ACL equivalent).

### 17.8 Compression

- Archived rotations MAY be compressed (gzip) at rotation time. Configurable; default off for first impl (open question §30 — disk vs CPU trade-off).

### 17.9 Crash-safe flush (preserves LOG-INV-04 spirit)

- `LoggingBootstrap.stop()` invokes flush on all sinks before close.
- Each sink's adapter implements `flush(timeout_seconds)`; bounded.
- Excepthook (§15) flushes `external_reporter` synchronously (with timeout 5 s) before delegating to original — ensures crash details are reported.

### 17.10 Startup log rollover

- At bootstrap, if the current `app.jsonl` exists from a previous run, write a session boundary record (`event_name='lifecycle.boot.started'`) to mark the new session.
- Optionally rotate at startup (configurable; default off for first impl).

### 17.11 Packaging path issues (PyInstaller)

- LOGS_DIR is computed from Configuration, NOT from `__file__` or `sys.frozen` heuristics.
- Frozen build (PyInstaller) sets LOGS_DIR via Configuration based on installation path.
- This preserves the F-008 fix pattern: side-effect-free import + path resolution at runtime, never at module load.

### 17.12 User support bundle collection

Per §12.6:
- Diagnostic bundle includes recent log excerpts from `app_jsonl` + `rpc_jsonl` (last 1000 lines per sink, configurable).
- Excerpts already redacted (writes go through Redactor).
- Bundle assembly does NOT mutate sink files.

### 17.13 No duplication with Database backup

- Logging retention is for log files only.
- Database backups (`.db`) are owned by Database future + MaintenanceService; Logging never manages backup retention.
- Diagnostic bundles MAY reference last backup metadata via the Backup Status Collector (§12.4) but never include the backup files themselves.

### 17.14 Forbidden in sinks / storage / retention

- ❌ Adding a sink outside the Logging registry.
- ❌ Direct `RotatingFileHandler` in non-Logging code.
- ❌ Hardcoded sink path (must come from Configuration).
- ❌ Sink retention deleting backup files (Database owns).
- ❌ Sink rotation that bypasses retry / cooldown (must use Logging's resilient handler).
- ❌ Bootstrap that creates LOGS_DIR at module import (must be inside `start()`).

### 17.15 Acceptance for sinks / storage / retention

- [ ] LOG-INV-10 rotation resilience preserved (test: simulate Windows file lock; rotation succeeds within retry budget).
- [ ] LOG-INV-06 propagate=False preserved (test: RPC log message does not appear in `app_jsonl`).
- [ ] LOG-INV-09 side-effect-free import preserved (test: `import` of Logging does not create LOGS_DIR).
- [ ] Test: retention deletes archived rotations older than max age; never deletes active file.
- [ ] Test: bootstrap fails with `LoggingSetupError` if LOGS_DIR cannot be created.
- [ ] Test: bootstrap fails with `LoggingSetupError` if no usable handler attached.
- [ ] Test: shutdown flushes all sinks within timeout.
- [ ] Test: per-role default LOGS_DIR resolved from Configuration.

---

## 18. Server / Client / Standalone Observability

> **Per UI §6 + Communication §6 + this file §10:** observability differs per topology; correlation IDs unify cross-process logs.

### 18.1 Server observability

Server is **headless by default** (per UI §6.3); no UI dependency.

- Sinks: `app_jsonl`, `rpc_jsonl`, `console_human` (if stderr attached, e.g., service supervisor).
- Health: full server-side checks (DB engine, Communication transport, scheduler, dead-letter, audit alerts) per §13.4.
- Metrics: full server-side gauges (change_log seq, ring size, idempotency cache, presence, rate buckets, db volume, jobs, dead-letter) per §14.3.
- Diagnostic collectors: all server-side (database, communication, services, eventing, logging).
- External reporting: enabled per Configuration; reports server-side exceptions + audit alerts.
- Backup / DR drill verification result logged (consumed via subscribed event).

Server logs are intended for operator review + scraping; never include UI-rendering concerns.

### 18.2 Client observability

Client runs UI; never holds DB credentials (per UI §6.1).

- Sinks: `app_jsonl`, `rpc_jsonl` (RPC traffic = ApiClient HTTP), `console_human` (dev), `external_reporter` (opt-in).
- Health: client-applicable checks (Communication connection state, cert pinning, SSE stream health, logging sinks, configuration consistent, eventing subscriber health) per §13.4.
- Metrics: client-side subset (connection state, sink sizes, eventing subscriber failures); no DB metrics; no scheduler metrics.
- Diagnostic collectors: communication, ui (active window count + last user action time, no business data), logging, eventing.
- External reporting: enabled per per-machine Configuration; reports client-side UI exceptions, ApiClient errors, cert mismatches.
- Logs do NOT include server-internal field values (UI redaction guarantees per §11).

### 18.3 Standalone observability

Combined: same process hosts UI + Application Services + Database + scheduler.

- Sinks: same as server (app_jsonl, rpc_jsonl is empty / minimal, console_human, external_reporter).
- Health: combined (server-side + client-side checks; communication.connection check skipped).
- Metrics: combined.
- Diagnostic collectors: all collectors except client-only.
- External reporting: enabled per Configuration.
- Correlation IDs are in-process; same chain.

### 18.4 Cross-process correlation

Per §10:
- Client UI action → ApiClient sets `X-Request-Id` and `X-Correlation-Id` headers → Server middleware reads → server logs include same IDs → background job inherits → published event carries correlation_id → SSE delivers to client subscribers → client logs the correlation_id.
- Querying server log + client log by `correlation_id=<uuid>` reconstructs the full chain.

### 18.5 Server log security

Server logs MAY include:
- Per-request `correlation_id`, `request_id`, redacted user_hash, scope.
- IP at security events only (per §23.4) — NOT in arbitrary application logs.
- Cert fingerprint short form at TLS events.

Server logs MUST NOT include:
- Full request bodies / response bodies.
- Bearer tokens (any form).
- DB credentials / passwords.
- Server's own private cert key.

### 18.6 Client log privacy

Client logs MAY include:
- `correlation_id`, `request_id`, redacted user_hash, scope.
- Connection state events.
- UI errors with `diagnostic_id`.

Client logs MUST NOT include:
- Server URL with path / query (only `https://<host>` per §11.3).
- Bearer tokens / refresh tokens.
- DB connection strings (clients never have DB).
- Server's internal identifiers beyond what API responses provide.

### 18.7 Standalone log scope

Standalone logs combine server + client safety rules. Strictest of both applies.

### 18.8 Per-topology configuration

Configuration controls per-role:
- Default log levels (server: INFO; client: INFO; standalone: INFO; development override via Configuration).
- LOGS_DIR.
- Rotation parameters.
- Retention parameters.
- External reporting enablement.

### 18.9 Server logs without UI dependency (cross-reference UI §6.3)

- Server's Logging code MUST NOT import PyQt6 or any UI module.
- Static check: zero `from PyQt6` in `logging_diagnostics/` (all Logging code is topology-agnostic).
- Per Architecture Rules §3 forbidden direct calls table: Logging never imports UI modules.

### 18.10 Forbidden in topology observability

- ❌ Server log emitting UI-rendering data (e.g., translated strings in user locale).
- ❌ Client log including DB credentials (clients have none).
- ❌ Client log including server-internal field values.
- ❌ Mode-conditional logger (single Logging code path; per-role configuration only).

### 18.11 Acceptance for topology observability

- [ ] Test: server process has zero UI / PyQt imports at runtime.
- [ ] Test: client log files contain no DB credentials.
- [ ] Test: client UI action's `correlation_id` matches server Application Service log + background job log + published event log + client subscriber log.
- [ ] Test: per-role health check subset (server has DB engine; client does not).
- [ ] Test: per-role default LOGS_DIR resolved correctly.
- [ ] Test: standalone correlation_id chain reconstructable from a single log file.

---

## 19. Eventing Integration

> **Per Cross-Cutting Primitives §5–§7:** Logging consumes typed events via injected `EventSubscriber`. Logging never publishes domain events; never implements its own event bus. Subscriber failures isolated.

### 19.1 Logging is a subscriber, not a publisher

Logging subscribes to operational events and emits log records. Logging does NOT:
- ❌ Implement an event bus.
- ❌ Publish domain events.
- ❌ Maintain an internal event ring.

The Cross-Cutting Eventing primitive owns event publication / subscription. Logging consumes via the typed `EventSubscriber` Protocol.

### 19.2 Subscription mechanism

```
class LoggingEventSubscriberRegistry:
    def __init__(self, subscriber_factory: EventSubscriberFactory):
        ...
    def register_all(self) -> None:
        # subscribes to each operational event in §19.6 with per-event handler
        ...
```

Subscribers are registered at bootstrap by Logging. Each handler:
1. Receives `EventInstance` (typed; includes `event_id`, `correlation_id`, payload).
2. Applies Redactor to the payload.
3. Emits a structured log record with appropriate `event_name`, `level`, `extra`.
4. Returns synchronously (no long-running work in handler).

### 19.3 Avoid raw string events

Logging subscribes via typed event descriptors only — no raw `event_bus.subscribe('cases.added', ...)` strings. Per Cross-Cutting §5 + UI §20.4: typed `EventDescriptor` registry.

### 19.4 No business decisions in subscribers

Per §5.1: Logging subscribers MUST NOT:
- Make business decisions based on event payload.
- Mutate state.
- Trigger retries / circuit breaker decisions.
- Re-publish events (pure observers).

### 19.5 Subscriber failure isolation

Per current §0 + Cross-Cutting §5.x:
- A subscriber that raises does NOT prevent other subscribers from executing.
- Logging's subscriber wraps the handler in `try/except`; on exception, emits ERROR with `event_name='eventing.subscriber.failed'` + the original `event_id` + redacted error.
- This is a Logging concern: when **Logging's own subscriber** fails, it falls back to the structured logger (still on the same process); if the logger itself is unavailable, the failure is silently absorbed (no infinite recursion).

### 19.6 Operational events Logging subscribes to

Per spec §19 + §3.3:

| Event | Level | Notes |
|-------|-------|-------|
| `cases.added` / `cases.updated` / `cases.restored` / `cases.soft_deleted` / `cases.purged` | INFO | Domain operation; redacted (no business field values; case_id only) |
| `import.started` / `import.completed` / `import.failed` / `import.cancelled` | INFO/ERROR | Per outcome; redacted counts only |
| `export.completed` / `export.failed` / `export.cancelled` | INFO/ERROR | Per outcome |
| `job.started` / `job.completed` / `job.failed` / `job.cancelled` | INFO/WARNING/ERROR | Per outcome; `job_id`, `kind`, `duration_ms` |
| `notification.cycle.started` / `notification.dispatch.completed` / `notification.dispatch.failed` / `notification.display_requested` | INFO/ERROR | Per outcome |
| `dead_letter.added` / `dead_letter.delivered` / `dead_letter.retry_scheduled` | WARNING/INFO | Always WARNING for added; INFO for delivered/scheduled |
| `circuit_breaker.opened` / `circuit_breaker.closed` / `circuit_breaker.half_open` | ERROR/INFO/INFO | Opened is ERROR (degradation); closed is INFO (recovery) |
| `db.health.degraded` / `db.health.restored` | ERROR/INFO | Drives health DEGRADED/OK |
| `audit.write_failed` / `audit.write_succeeded` / `audit_log.failure` (threshold — canonical per Cross-Cutting §6.1) | DEBUG/DEBUG/ERROR | Last triggers BUG-06 latch (§7.6) |
| `audit.cleanup_skipped` / `audit.cleanup_completed` | DEBUG/INFO | F-07 streak counter logic |
| `settings.changed` | INFO | Per Configuration §16; `key`, `prior_value_hint` (no secrets) |
| `token.rotated` | INFO | Per Communication §11 |
| `communication.connection.lost` / `communication.connection.restored` | WARNING/INFO | Per Communication §10.13 |
| `communication.cert.mismatch` | ERROR | Per Communication §11.5 |
| `full_resync_requested` | WARNING | Per Communication §15 |
| `backup.created` / `backup.failed` | INFO/ERROR | Per Database / MaintenanceService future |
| `deletions.purged` | INFO | Hard purge after retention; per Database future |
| `change_log.invariant_violation` | WARNING | F-13 missing `monotonic_ts` |
| `eventing.subscriber.failed` | ERROR | Self-emitted on subscriber failure (§19.5) |

### 19.7 Event payload redaction

Every event payload is passed through Redactor before logging. Even when Cross-Cutting Eventing publishes already-typed payloads, the Logging subscriber still applies Redactor as defense in depth.

### 19.8 No event payload secrets

Per §11 + §19.7:
- Event payloads MUST NOT contain raw secrets.
- Event publishers (Database, Services & Jobs, Communication, Configuration) are responsible for not putting secrets into payloads in the first place.
- Logging's subscriber treats payloads as untrusted (Redactor still applied).

### 19.9 `event_id` + idempotency

Per Cross-Cutting §5.11:
- Every published event has a unique `event_id`.
- Logging subscriber records `event_id` in log record.
- Duplicate event delivery (cross-process re-delivery) → idempotent log: same `event_id` produces a single deduped log line if the subscriber dedupes (configurable; first-impl logs each delivery to capture transport-level retries).

### 19.10 Duplicate event handling

- For UI subscribers (debouncing per UI §10.11): UI's responsibility.
- For Logging: each delivery is logged unless the subscriber explicitly dedupes. First-impl: log every delivery (operator can grep / dedupe externally).

### 19.11 Event delivery failure logs

Per §8.5 + Communication §15:
- `change_delivery_failed` event → Logging emits ERROR + increments `tradem_change_log_delivery_failures_total` counter.
- `eventing.subscriber.failed` event → Logging emits ERROR.

### 19.12 Forbidden in eventing integration

- ❌ Logging code that calls `event_bus.publish(...)` (Logging is consumer-only).
- ❌ Logging subscriber that mutates state.
- ❌ Logging subscriber without redaction.
- ❌ Logging subscriber that re-publishes.
- ❌ Logging implementing its own event bus.
- ❌ Subscriber wrapped in retry loop (Reliability primitive owns retry).

### 19.13 Acceptance for eventing integration

- [ ] Test: each event in §19.6 has a registered subscriber; on publication, Logging emits a record with appropriate `event_name` + `level`.
- [ ] Test: subscriber exception → next subscriber still invoked.
- [ ] Test: Logging subscriber never publishes an event.
- [ ] Test: payload redaction applied (synthetic secret in payload → not in log).
- [ ] Test: F-13 missing `monotonic_ts` → `change_log.invariant_violation` event → Logging emits WARNING.
- [ ] Test: BUG-06 atomic latch preserved (concurrent `audit_log.failure` event → single threshold-reached log; canonical event name per Cross-Cutting §6.1).

---

## 20. Reliability Integration

> **Per Cross-Cutting Primitives §11–§17:** Logging observes Reliability events; never implements retry / circuit breaker / timeout state.

### 20.1 Logging is a Reliability observer

Cross-Cutting Reliability primitive owns:
- Retry loops (decision to retry, backoff, retry budget).
- Circuit breaker state machines.
- Timeout enforcement.
- Failure classification (transient vs permanent).

Logging subscribes to Reliability events and emits log records. Logging does NOT:
- ❌ Implement retry loops.
- ❌ Maintain breaker state.
- ❌ Compute backoff timing.
- ❌ Decide failure classification.

### 20.2 Reliability events Logging subscribes to

| Event | Level | Notes |
|-------|-------|-------|
| `retry.attempt` | DEBUG | Per attempt; includes `attempt_number`, `backoff_ms`, `error_class` |
| `retry.exhausted` | ERROR | Retry budget exhausted; includes total attempts, last error |
| `timeout.exhausted` | WARNING | Operation exceeded timeout |
| `circuit_breaker.opened` | ERROR | Breaker tripped; includes `name`, `failure_count`, `threshold`, `prior_state` |
| `circuit_breaker.closed` | INFO | Breaker recovered |
| `circuit_breaker.half_open` | INFO | Breaker testing recovery |
| `retry.budget.exhausted` | ERROR | Global retry budget hit |
| `nested_retry.detected` | WARNING | Tripwire — retry inside retry |
| `failure.classified.permanent` | ERROR | Permanent failure flagged (no further retry) |
| `failure.classified.transient` | DEBUG | Transient failure (retry-eligible) |

### 20.3 Retry attempt logs

Per spec §20 + Cross-Cutting §12.x:
- Retry events at DEBUG level by default (high volume).
- Configurable to INFO for diagnosis.
- Retry exhausted always at ERROR level (with `correlation_id`, `job_id` if available).

### 20.4 Circuit breaker observability

Per §13.4 + §14.3 + §19.6:
- `circuit_breaker.opened` → ERROR log + `tradem_circuit_breaker_transitions_total` counter increment + health DEGRADED for that component.
- `circuit_breaker.closed` → INFO log + counter increment + health restored.
- `circuit_breaker.half_open` → INFO log + counter increment.

### 20.5 Breaker state snapshot

Per §13.4 component check:
- Each registered breaker has a `circuit_breaker.<name>` health check that reads current state (via Cross-Cutting Reliability snapshot Protocol).
- Logging's HealthAssessor reports current state.

### 20.6 Retry budget exhaustion

Per Cross-Cutting Reliability:
- Each protected operation has a retry budget.
- `retry.budget.exhausted` event → Logging emits ERROR with operation name + `correlation_id`.
- Surfaces as DEGRADED in health if persistent.

### 20.7 Nested retry detection

Per Cross-Cutting Reliability tripwire:
- If a retry-protected operation calls another retry-protected operation that retries: `nested_retry.detected` event.
- Logging emits WARNING.
- This is a code-correctness tripwire, not a runtime block.

### 20.8 Permanent vs transient failure logs

Per Cross-Cutting Reliability classification:
- Failures classified as permanent (`AuthenticationError`, `VersionConflictError`, `BodyTooLargeError`, etc.) → ERROR log; no retry log emitted.
- Failures classified as transient (`CommunicationUnavailableError`, `TimeoutExhaustedError`, etc.) → DEBUG / WARNING logs; retry attempts logged.

### 20.9 No retry logic inside Logging

- Logging subscribers MUST NOT wrap calls in `for attempt in range(...)`.
- Logging external reporter (Sentry) uses SDK's built-in transport retry; not Logging's retry.
- Logging structured adapter that fails to write to a sink: best-effort fallback to the next sink; NOT a retry loop.

### 20.10 Forbidden in reliability integration

- ❌ Logging code with `for attempt in range(...)` retry loops (Reliability primitive owns).
- ❌ Logging code with `time.sleep(N)` blocking calls (use non-blocking primitives).
- ❌ Logging subscriber that re-classifies a failure (Reliability owns classification).
- ❌ Logging subscriber that decides to open / close a breaker (Reliability owns state machine).

### 20.11 Acceptance for reliability integration

- [ ] Test: each Reliability event in §20.2 has a registered subscriber.
- [ ] Test: `circuit_breaker.opened` → Logging emits ERROR + counter increment + health DEGRADED.
- [ ] Test: `retry.exhausted` → Logging emits ERROR.
- [ ] Test: nested retry detection emits WARNING.
- [ ] Test: Logging code has no retry loops (static check + AST).
- [ ] Test: Logging code has no `time.sleep(N)` (static check).

---

## 21. Jobs / Scheduler / Worker Observability

> **Per Services & Jobs future §6 + §11 + §22:** Logging observes job lifecycle events; never executes jobs; never owns scheduler.

### 21.1 Job lifecycle events Logging subscribes to

| Event | Level | Notes |
|-------|-------|-------|
| `job.started` | INFO | `job_id`, `kind`, `correlation_id` |
| `job.completed` | INFO | `job_id`, `kind`, `duration_ms` |
| `job.failed` | ERROR | `job_id`, `kind`, `error_class`, redacted error message |
| `job.cancelled` | INFO | `job_id`, `kind`, reason |
| `job.timeout` | WARNING | `job_id`, `kind`, configured timeout |

### 21.2 Job duration logging

- `job.completed` includes `duration_ms`.
- Duration metric is computed at the WorkerPool level (Services & Jobs); Logging records the value.
- Duration histogram is **NOT first-impl** — open question §30 (metrics backend).

### 21.3 Job-id + correlation-id

- `job_id` UUID4 hex, generated by WorkerPool.
- `correlation_id` inherited from the request that submitted the job.
- Both appear on every job-related log line.

### 21.4 Cancellation logging

Per Services & Jobs §22 + UI §13.11 + §14.6:
- Cancel via `CancelToken.request()`.
- Worker emits `job.cancelled` event when it observes cancellation at next checkpoint.
- Logging records `event_name='job.cancelled'` at INFO level.

### 21.5 Overlap policy violations

Per Services & Jobs (scheduler overlap policy):
- If a scheduled job is still running when next tick fires, scheduler MAY skip / queue / spawn (per policy).
- `scheduler.overlap.skipped` / `scheduler.overlap.queued` / `scheduler.overlap.spawned` events → Logging records at WARNING / INFO / DEBUG per policy.

### 21.6 Scheduler paused / resumed

- `scheduler.paused` / `scheduler.resumed` events → Logging records at INFO.
- Reason field carries the trigger (e.g., manual / boot / health-degraded).

### 21.7 Midnight reset / daily reset status

Per current scheduler (per Services & Jobs future):
- `scheduler.daily_reset.completed` / `scheduler.daily_reset.failed` events → Logging records at INFO/ERROR.
- Health check `scheduler.last_tick_at` ensures recent tick presence (§13.4).

### 21.8 Backup / cleanup status

Per Database / MaintenanceService future:
- `backup.created` / `backup.failed` events → Logging records.
- `cleanup.completed` / `cleanup.skipped` events → Logging records (F-07 preserved per §7.6).

### 21.9 Import / export progress logs

Per UI §12.10 + §13:
- Progress callbacks invoked at job-internal checkpoints; UI receives via `ProgressCallback`.
- Logging does NOT log every progress tick (high volume).
- Logging logs `import.session.started` / `completed` / `cancelled` / `failed` at the session level only.

### 21.10 Dead-letter retry logs

Per Services & Jobs future §10:
- `dead_letter.added` / `dead_letter.retry_scheduled` / `dead_letter.delivered` / `dead_letter.permanent_failure` events → Logging records.
- Dead-letter queue size exposed as `tradem_dead_letter_queue_size` gauge (§14.3).

### 21.11 Logging never owns scheduler

- ❌ Logging code that calls `scheduler.start()` / `scheduler.stop()`.
- ❌ Logging code that submits jobs to WorkerPool.
- ❌ Logging code that computes next tick time.

Logging only observes via subscribed events.

### 21.12 Forbidden in jobs / scheduler observability

- ❌ Logging executing a job.
- ❌ Logging deciding job retry.
- ❌ Logging modifying dead-letter queue.
- ❌ Logging acquiring scheduler internal locks.

### 21.13 Acceptance for jobs / scheduler observability

- [ ] Test: each job lifecycle event in §21.1 has a registered subscriber + appropriate log emission.
- [ ] Test: cancellation produces `job.cancelled` log at INFO.
- [ ] Test: overlap-skipped produces WARNING log.
- [ ] Test: dead-letter events produce expected logs + metric updates.
- [ ] Test: scheduler health check `scheduler.last_tick_at` reports current state.

---

## 22. Import / Export / File Diagnostics

> **Per UI §12 + §13 + Services & Jobs future §11 + §12:** Logging records technical context around import / export sessions; never owns import logic, file writes, or business validation.

### 22.1 Import session diagnostic summary

Per UI §13 + §13.18:
- `import.session.started` event → log at INFO with `import_session_id`, `correlation_id`, `row_count_estimate`, `mapping_summary` (column counts only — no field values).
- `import.session.completed` → INFO with `import_session_id`, `inserted`, `updated`, `skipped`, `statuses_added`, `duration_ms`, `backup_path` (tokenized).
- `import.session.failed` → ERROR with `import_session_id`, `error_class`, redacted error message, `backup_path` (tokenized).
- `import.session.cancelled` → INFO with `import_session_id`.

### 22.2 Validation error counts

- ImportApplicationService publishes `import.validation.completed` event with `error_count_by_type` (e.g., `{'SUSPICIOUS_DATE': 12, 'MISSING_REQUIRED': 3}`).
- Logging records at INFO; counts only; no row content.

### 22.3 Backup result visibility

Per UI §13.10 + Services & Jobs §11.9:
- `backup.created` event → INFO with `backup_path` (tokenized) + `size_bytes`.
- `backup.failed` event → ERROR with redacted reason.
- Pre-import backup is mandatory (Application Service / Database owns); Logging only records.

### 22.4 Cancellation visibility

Per UI §13.11 + Services & Jobs §11.10:
- Cancel = ROLLBACK; `import.session.cancelled` records the `(0, 0, 0, 0)` result.
- Logging emits at INFO; never logs the row contents that were rolled back.

### 22.5 Rollback visibility

- Application Service emits `import.rollback.completed` / `import.rollback.failed` events.
- Logging records at INFO/ERROR.

### 22.6 File staging errors

Per Services & Jobs (UploadStagingService) + UI §12.5:
- `upload.staging.failed` event → ERROR with redacted reason, `staging_id`.
- `upload.staging.success` event → DEBUG with `staging_id`.
- Logging never writes / reads the staged file content.

### 22.7 Upload / download errors

Per Communication §17:
- `file.upload.failed` / `file.download.failed` events → ERROR.
- File path tokenized per §11.4; size logged.

### 22.8 Path safety rejection logs

Per F-012 SMB invariant (UI §18.12) + Services & Jobs path safety:
- `path.traversal.rejected` event → security event log per §23.4.

### 22.9 Export write failures

Per UI §13.10 + Services & Jobs §12:
- `export.write.failed` event → ERROR with file extension, redacted error.
- `export.completed` → INFO with `output_path` (tokenized) + `row_count`.

### 22.10 Formula injection defense logs

Per UI §13.6 + Services & Jobs §12.4:
- Excel exporter sanitizes formula-prefixed cells (Snake.md 7.24 + ASC-01 + F-014).
- `export.formula_sanitized` event → DEBUG (not security event since defense, not attack).

### 22.11 No raw file contents

Per §11.13 + §22.3 + §22.7:
- Logs MUST NOT include raw file bytes, raw Excel rows, raw iCal entries.
- Counts and tokenized paths only.

### 22.12 No raw Excel row dumps

Per §11.12:
- Even at DEBUG level, raw rows are forbidden.
- Synthetic test: inject row data into log → fails AST guard / fuzz test.

### 22.13 Forbidden in import / export diagnostics

- ❌ Logging code that opens the imported file.
- ❌ Logging code that writes the export file.
- ❌ Logging emit including `row` / `case` / `payload` field at any level.
- ❌ Logging that bypasses `import_session_id` / `correlation_id` propagation.

### 22.14 Acceptance for import / export diagnostics

- [ ] Test: import session events emit logs with redacted counts only.
- [ ] Test: synthetic row data in event payload → not present in log (Redactor strips per `_SENSITIVE_KEYS`).
- [ ] Test: export completed log includes tokenized path.
- [ ] Test: backup_path tokenized per §11.4.

---

## 23. Security Event Logging

> **Per spec §23:** security events have a closed taxonomy; never include the secret value being attempted; use generic external messages to prevent timing / brute-force inference.

### 23.1 Security event taxonomy (closed list)

| Event name | When emitted | Severity | Source layer |
|------------|--------------|----------|--------------|
| `security.auth.failed` | Bearer token verification fails | WARNING | Communication |
| `security.authz.denied` | Authorized user attempts disallowed action | WARNING | Communication / Identity |
| `security.token.rotated` | Token rotation completes | INFO | Communication |
| `security.token.revoked` | Token revocation completes | INFO | Communication |
| `security.cert.mismatch` | TLS cert pinning fails | ERROR | Communication |
| `security.pairing.failed` | Pairing invite verification fails (HMAC, CRC, expiry, rate limit) | WARNING | Communication |
| `security.rate_limit.hit` | Per-IP or per-token rate limit exceeded | WARNING | Communication |
| `security.body.too_large` | Request body exceeds limit | WARNING | Communication |
| `security.path.traversal_rejected` | Path traversal attempt rejected | WARNING | Services & Jobs / Communication |
| `security.diagnostic.access_denied` | Diagnostic endpoint accessed without auth | WARNING | Communication |
| `security.admin.action` | Admin action (settings update, manual trigger, dead-letter retry) | INFO | Configuration / Services |
| `security.suspicious_payload` | Payload matches suspicion heuristic (oversized JSON, deeply nested) | WARNING | Communication |
| `security.token.refresh.exhausted` | Token refresh failed N times | ERROR | Communication |

### 23.2 Closed list

The taxonomy is closed; new security events require:
1. Architecture amendment.
2. Manifest entry if cross-layer.
3. Test coverage.
4. Static-check registry update.

### 23.3 Generic external messages

Per spec:
- External-facing messages (HTTP error responses, UI messages) MUST NOT distinguish between "wrong username" and "wrong password" — generic "Authentication failed".
- Internal logs MAY contain detail (after redaction) for forensics.
- Rate-limit messages: "Too many requests; please wait" — NOT "You have made N requests in M seconds".
- Cert mismatch: "Server cert changed; verify trust" — NOT "Cert fingerprint XXX does not match expected YYY" (full fingerprint only after explicit verify action).

### 23.4 Per-event redaction rules

| Event | Logged fields | Forbidden in log |
|-------|---------------|-------------------|
| `security.auth.failed` | `correlation_id`, IP (boundary), redacted username (if present), error_code | Token value, password, full bearer header |
| `security.authz.denied` | `correlation_id`, user_hash, action_attempted, role | Full identity context; secret action parameters |
| `security.token.rotated` | `correlation_id`, user_hash, rotation_reason | Old token; new token; salt |
| `security.cert.mismatch` | `correlation_id`, expected_fingerprint_short, actual_fingerprint_short | Full fingerprints; private key |
| `security.pairing.failed` | `correlation_id`, IP, failure_reason (HMAC / CRC / expiry / rate) | Invite token; HMAC value; CRC value |
| `security.rate_limit.hit` | `correlation_id`, IP (or token_hash), bucket_name, count | Token value |
| `security.body.too_large` | `correlation_id`, IP, content_length, limit | Body content |
| `security.path.traversal_rejected` | `correlation_id`, attempted_path_pattern (sanitized), normalized_root | Full attempted path if it contains absolute filesystem paths |
| `security.admin.action` | `correlation_id`, user_hash, action, target | Settings new value (use `key` only); secret values |
| `security.suspicious_payload` | `correlation_id`, IP, payload_size, depth | Payload content |

### 23.5 Severity assignment

Security severity is independent of operational severity:
- `WARNING` = potentially malicious activity, blocked at boundary.
- `ERROR` = security-critical state requiring operator action (cert mismatch, refresh exhausted).
- `INFO` = security-relevant event with normal expected outcome (rotation, admin action).

### 23.6 Brute-force timing inference prevention

- Generic external messages (§23.3).
- Rate-limit responses include same `Retry-After` regardless of bucket emptiness.
- Auth failure constant-time comparison (Communication's responsibility; Logging just records).
- Logging records do NOT include exact timing-sensitive details in external responses.

### 23.7 IP address handling

Per §11.3 + R4-8:
- IP is recorded:
  - In audit rows (Database owns; column `history_log.ip_address`).
  - In security event logs.
  - NOT in arbitrary application logs (e.g., `cases.added` does NOT include IP).

### 23.8 Admin action logging

Per §23.1 + Configuration §16:
- All admin actions (settings update, dead-letter retry, scheduler manual trigger) emit `security.admin.action`.
- Includes user_hash, action name, target.
- Excludes secret values (use `key` only).

### 23.9 Forbidden in security events

- ❌ Secret values in logs (any form: password, token, salt, key).
- ❌ Detailed external messages enabling brute-force (e.g., "wrong password").
- ❌ Free-form security event names outside the closed taxonomy.
- ❌ Logging code that decides authentication / authorization (Communication / Identity owns).
- ❌ Logging that swallows security events.

### 23.10 Acceptance for security event logging

- [ ] Test: each event in §23.1 has a code path in the source layer that emits it.
- [ ] Test: each event's logged fields per §23.4 contain no forbidden values (synthetic test).
- [ ] Test: external response messages are generic (don't reveal which credential failed).
- [ ] Test: closed taxonomy enforced (synthetic event name outside list → CI failure or log warning).
- [ ] Test: admin action log present for each admin operation (settings update, manual trigger).

---

## 24. DR Drill / Backup Verification Observability

> **Per Manifest §4.14 — confirmed by Batch 16:** DR drill execution owner is **Services & Jobs / MaintenanceService**. Logging owns **verification reporting** — consume drill result + emit operational log + register diagnostic collector. Logging does NOT execute the drill.

### 24.1 Ownership statement

- **DR drill execution / orchestration / scheduling integration / result classification**: **Services & Jobs / MaintenanceService** per Manifest §4.14 (confirmed by Batch 16). Standalone Task Scheduler entry-point script may invoke MaintenanceService directly as legitimate process boundary.
- **Backup primitives** (backup/restore/checkpoint verification): Database future.
- **Lifecycle wiring** (start/stop of scheduled maintenance jobs, Task Scheduler entry registration): Lifecycle.
- **DR drill settings + schedule**: Configuration & Identity.
- **Logging's role**: observer + collector + report. Logging DOES NOT mutate backup files; DOES NOT run the drill; DOES NOT execute SQL on backups.

### 24.2 What Logging owns

1. **Drill result event subscription**: subscribe to `dr_drill.completed` / `dr_drill.failed` events (published by the drill executor).
2. **Operational log emission**: record outcome at INFO/ERROR.
3. **Diagnostic collector**: `dr_drill_summary` collector exposes `last_drill_at`, `last_drill_status`, `smoke_tests_passed`, `smoke_tests_failed` (read-only).
4. **Health check**: `dr_drill.health` component check returns DEGRADED if last drill failed OR `last_drill_at` older than threshold.

### 24.3 Verification guarantees preserved

The current DR drill (per current §06) runs 5 smoke tests against the latest backup:
1. `_check_integrity` — `PRAGMA integrity_check == 'ok'`.
2. `_check_schema_version` — `>= MIN_SCHEMA_VERSION (=1 currently)`.
3. `_check_cases_not_empty` — `count >= 1`.
4. `_check_fts_available` — `SELECT * FROM cases_fts LIMIT 1`.
5. `_check_join_with_statuses` — cases LEFT JOIN status_types succeeds.

These verifications survive the ownership move; the executor (whoever owns it) MUST publish the per-test result to the drill outcome event.

### 24.4 Read-only verification

Per current DRD-INV-01 + Patch 1 #24:
- Drill operates on a scratch copy in a TemporaryDirectory.
- Backup file MUST NOT be mutated.
- WAL / SHM siblings copied to scratch (preserves Snake.md 7.12).
- `PRAGMA wal_checkpoint(TRUNCATE)` runs on the scratch copy only.

The verification correctness contract belongs to the drill executor; Logging asserts these properties via the drill outcome event payload (executor reports `read_only: true`, `wal_sibling_copied: true`, `checkpoint_truncate_ran: true`).

### 24.5 Constant-memory copy

Per current DRD-INV-02 + Snake.md 7.13:
- Backup copy uses `shutil.copyfile` (constant memory) — never `read_bytes()` / `write_bytes()`.
- This is an executor invariant; Logging records `bytes_copied` (or omits if unsupported by executor).

### 24.6 WAL / SHM sibling copy

Per current DRD-INV-03:
- WAL `<backup>.db-wal` + SHM `<backup>.db-shm` copied alongside `<backup>.db` so post-WAL state is verified.
- Executor invariant; Logging asserts via outcome event.

### 24.7 Checkpoint TRUNCATE

Per current DRD-INV-04:
- `PRAGMA wal_checkpoint(TRUNCATE)` executed on scratch DB so `quick_check` and `integrity_check` see the consolidated state.
- Executor invariant.

### 24.8 Distinct exit codes

Per current DRD-INV-05:
- Exit 0 = success, exit 1 = test failure, exit 2 = backup not found.
- Logging maps these to `event_name='dr_drill.completed'` / `'dr_drill.failed'` / `'dr_drill.no_backup'` at appropriate levels.

### 24.9 Diagnostic collector + health check

`dr_drill_summary` collector returns:
- `last_drill_at` (ISO timestamp).
- `last_drill_status` ('ok' / 'failed' / 'no_backup').
- `smoke_tests_passed`, `smoke_tests_failed`.
- `bytes_copied` (if reported).

`dr_drill.health` health check:
- DEGRADED if `last_drill_status='failed'` OR `last_drill_at` older than threshold (configurable; default 7 days).
- UNHEALTHY only if explicitly configured to escalate.

### 24.10 DIAG-HTTPS tracer (preserves Manifest §4.15)

Per Manifest §4.15: Logging owns the tracer **semantics + cleanup condition**; installation hooks may live in Lifecycle / Communication adapters.

Future:
- Logging exposes a `HttpsTraceContract` Protocol describing what to detect (non-loopback host) + what to log (ERROR + stack trace).
- Communication's ApiClient adapter installs the client-side tracer (single sentinel).
- Lifecycle's bootstrap installs the process-wide tracer (single sentinel).
- Both call into the Logging-owned `HttpsTraceLogger.log_violation(host, port, stack)`.
- The current mirror (V-DUP-04) becomes a single Logging contract with two installation hooks instead of two duplicated implementations.
- **Cleanup condition + automated CI removal-gate** (Batch 14 / F-032 reconciliation): see Blueprint §24.10 for the canonical removal condition (zero violations for ≥ 30 days OR root-cause-identified-and-fixed + 14-day post-fix monitoring) + automated CI gate `diag_https_removal_gate` declared in Blueprint §28.11. Removal status tracked in Blueprint §24.10 alongside the contract (NOT in §33 generic open-questions).

### 24.11 Forbidden in DR drill / backup observability

- ❌ Logging code that opens / mutates `.db` backup files.
- ❌ Logging code that runs `PRAGMA` / SQL on backups.
- ❌ Logging code that uses `logging.basicConfig` to bypass Logging's structured adapter (current `dr_drill.py` does this; future executor MUST use Logging's structured adapter).
- ❌ Logging code that installs the DIAG-HTTPS tracer monkey-patch directly (installation lives in Lifecycle / Communication adapter; Logging owns semantics only).

### 24.12 Acceptance for DR drill / backup observability

- [ ] Test: `dr_drill.completed` event → Logging emits INFO with smoke test summary.
- [ ] Test: `dr_drill.failed` event → Logging emits ERROR + health DEGRADED.
- [ ] Test: `dr_drill_summary` collector returns last drill metadata (read-only).
- [ ] Test: drill executor (whoever owns it) is verified to be read-only on backup files (separate test owned by drill owner).
- [ ] Test: Logging never writes to backup files (static check + AST).
- [ ] Test: DIAG-HTTPS tracer logs violation via single Logging contract (no duplicated semantics).

---

## 25. Diagnostic Endpoints Boundary

> **Per Manifest §4.13 split:** Communication exposes endpoints + auth + transport mechanics; Logging provides payload builders + collector registry + redaction; Configuration controls enablement + per-endpoint access; Identity/RBAC controls permissions; UI may display or download diagnostic bundle.
>
> **Logging does NOT define HTTP routes in this file.** Communication future owns route exposure.

### 25.1 Endpoint surface (defined here as payload contracts only)

The following endpoint payloads are owned by Logging; HTTP route exposure is owned by Communication per §25.2.

| Endpoint | Method | Purpose | Auth | Payload owner |
|----------|--------|---------|------|----------------|
| `/health` | GET | Health response (§13) | Bearer (F-010 preserved) | Logging |
| `/ready` | GET | Readiness response (subset of health) | Bearer | Logging |
| `/metrics` | GET | OpenMetrics text (§14) | Bearer (METR-INV-05) | Logging |
| `/diagnostic` | GET | Diagnostic snapshot JSON (§12) | Bearer | Logging |
| `/diagnostic/bundle` | GET | Diagnostic bundle (zip / JSON) (§12.6) | Bearer + admin | Logging |

### 25.2 Communication owns route exposure

Per Manifest §4.13:
- Communication's HTTP framework (FastAPI per Communication future) defines the routes.
- Each route handler invokes the Logging-owned payload builder Protocol:
  - `/health` → `HealthAssessor.assess(ctx) → HealthResponse` → JSON serialize.
  - `/ready` → `HealthAssessor.assess(ctx) → HealthResponse.readiness_subset()` → JSON serialize.
  - `/metrics` → `MetricsRenderer.render() → str` (OpenMetrics text).
  - `/diagnostic` → `DiagnosticBuilder.build_snapshot() → DiagnosticSnapshot` → JSON serialize.
  - `/diagnostic/bundle` → `DiagnosticBuilder.build_bundle(consent_recorded_at) → DiagnosticBundle` → serialize.
- Communication owns: HTTP method + path + status code mapping (per §13.9) + Content-Type + auth + rate limiting + error handling at transport boundary.
- Logging owns: payload schema + redaction + collector aggregation + content correctness.

### 25.3 Auth gate (preserves F-010 + METR-INV-05)

Per current `server/rpc_app.py:1419, 1565, 1581`:
- All five endpoint payload surfaces require bearer token auth.
- Auth verification is Communication's responsibility (the route handler invokes Communication's `_check_auth` per current pattern).
- Logging never enforces auth; Logging's payload builders trust the route handler has already authenticated.
- Per `/metrics` endpoint: rate-limit bucket on unauth scans (preserved per current §07).

### 25.4 Configuration-controlled enablement

Per Configuration future:
- Each endpoint has a Configuration flag for enablement: `endpoint.health.enabled`, `endpoint.metrics.enabled`, `endpoint.diagnostic.enabled`, `endpoint.diagnostic_bundle.enabled`.
- Default: `health` + `ready` always enabled (operational necessity); `metrics` + `diagnostic` enabled per role; `diagnostic_bundle` admin-only by default.
- Configuration also controls allowed roles per endpoint (e.g., `/diagnostic/bundle` requires admin role).

### 25.5 UI interaction

Per UI §16 + §17:
- UI may display health status (consumes `/health` via Gateway).
- UI may download diagnostic bundle via Settings → Support button.
- UI's bundle download flow records user consent (per §12.6) before invoking the bundle builder.
- UI consumes diagnostic data via the `DiagnosticGateway` facade (per §12.7) — same mode-independent path as other Gateway calls.

### 25.6 Redaction before exposure

Per §11 + §12.8 + §16.5:
- Every endpoint payload passes through Redactor before serialization.
- For `/metrics`: labels validated against closed list at registration; values pre-redacted at source-snapshot construction.
- For `/diagnostic`: each collector result redacted; aggregator applies Redactor again (idempotent).
- For `/diagnostic/bundle`: all components redacted before zip / JSON serialize.

### 25.7 Endpoints are read-only

Per §12.10 + §29:
- All endpoints are GET only.
- Payload builders MUST NOT mutate state.
- Static check (§29.6) verifies.

### 25.8 Forbidden in diagnostic endpoints boundary

- ❌ Logging code that defines a FastAPI / Flask / aiohttp route (Communication owns).
- ❌ Logging code that performs auth (Communication owns).
- ❌ Logging code that mutates state from a payload builder.
- ❌ Endpoint payload that bypasses Redactor.
- ❌ Endpoint enabled without Configuration flag check.
- ❌ POST / PUT / DELETE endpoints under Logging payload contracts (this file is for read-only diagnostic surfaces).

### 25.9 Acceptance for diagnostic endpoints boundary

- [ ] Test: `/health` route definition lives in `04_communication/`; payload built from Logging-owned `HealthAssessor`.
- [ ] Test: `/metrics` route definition lives in `04_communication/`; renderer in `logging_diagnostics/`.
- [ ] Test: `/diagnostic` route definition lives in `04_communication/`; builder in `logging_diagnostics/`.
- [ ] Test: `/diagnostic/bundle` route in Communication; bundle builder in Logging.
- [ ] Test: each endpoint requires bearer auth (F-010 preserved).
- [ ] Test: `/metrics` auth + rate-limit bucket preserved (per current §07).
- [ ] Test: payload builders are read-only (no state mutation).
- [ ] Test: Configuration flags toggle endpoint enablement.

---

## 26. User-Facing Error Boundary

> **Per UI §19 + Communication §20.1:** Logging records technical detail; UI shows safe user-friendly message; Communication maps internal error to wire error; Services throws typed errors. Logging never exposes raw stack trace to UI.

### 26.1 Boundary definition

When a typed error or unexpected exception reaches the UI, the user sees:
- A safe, locale-appropriate message (UI owns translation per Manifest §4.7).
- A `diagnostic_id` (8-16 char string; per §26.5).
- An optional Retry button (UI's decision; Logging-irrelevant).

The user does NOT see:
- Raw stack trace.
- Raw exception class name (in production environments).
- Raw SQL.
- Raw file paths.
- Raw secret values.
- Internal field names or layer-specific detail.

### 26.2 Error envelope shape

When Communication maps a typed `ServiceError` to a wire response (per Communication §20.1), the response includes:
```
{
  "error": {
    "code": "VERSION_CONFLICT",       // typed code
    "message": "<user-safe message>", // localized; may be defaulted server-side
    "diagnostic_id": "<8-16 chars>",  // for log correlation
    "retry_after_seconds": null,      // optional
    "details": {}                     // optional, redacted
  }
}
```

UI consumes this envelope; renders message + `diagnostic_id`; logs the same `diagnostic_id` on the client side for cross-process traceability (§26.5).

### 26.3 Logging records technical detail

Logging records a structured log entry for each surfaced error:
- Server-side: `event_name='error.<error_code>'` at appropriate level + `diagnostic_id` + `correlation_id` + redacted traceback (if unexpected exception).
- Client-side: `event_name='ui.error.displayed'` at INFO + `diagnostic_id` + `error_code` + `correlation_id`.

Operator querying server logs by `diagnostic_id` recovers the full technical context.

### 26.4 No raw stack trace to UI

- Communication's wire response NEVER includes `traceback` field.
- UI's error envelope NEVER includes `traceback` field.
- Raw traceback exists only in server logs (after redaction per §11.7).
- For developer environments (`environment=development`): UI MAY show `error_class` for diagnostic — but never via production builds.

### 26.5 Diagnostic ID

`diagnostic_id` is a short string (8-16 hex chars from a UUID4). Generated:
- For typed `ServiceError`: at the boundary that constructs the wire envelope (Communication's error mapper for HTTP errors; Application Service for in-process standalone errors).
- For unexpected exceptions: at the excepthook (§15.10).
- Carried in:
  - Wire envelope `error.diagnostic_id` field.
  - Server log record `diagnostic_id` field.
  - Client log record `diagnostic_id` field (when client receives the error envelope).
  - User-visible message (UI displays it next to the message: e.g., "Internal error (ID: a1b2c3d4)").

`diagnostic_id` differs from `correlation_id`: `correlation_id` is the chain (one task may have many errors); `diagnostic_id` is per-error-instance.

### 26.6 Operator workflow

To diagnose a user-reported error:
1. User provides `diagnostic_id` (8-16 chars).
2. Operator greps server log: `grep '"diagnostic_id":"a1b2c3d4"' app.jsonl`.
3. Single record returned with full technical detail (level, exception, redacted traceback, request_id, correlation_id).
4. Optionally extend to client log: same `diagnostic_id` appears in client log if client received the error envelope.

### 26.7 Localization

Per UI §19.1 + Manifest §4.7:
- UI selects locale-appropriate message based on `error.code`.
- Translation catalog owned by UI / Configuration per Manifest §4.7.
- Server-side `error.message` may be a default English fallback; UI overrides.

### 26.8 Forbidden in user-facing error boundary

- ❌ Sending raw stack trace to UI in production.
- ❌ UI rendering raw exception class name in production.
- ❌ Wire envelope without `diagnostic_id`.
- ❌ Logging without `diagnostic_id` for a user-surfaced error.
- ❌ Operator log grep that fails to recover technical detail by `diagnostic_id`.
- ❌ Translating error messages on the server side (server emits typed code; UI translates).

### 26.9 Acceptance for user-facing error boundary

- [ ] Test: each typed `ServiceError` from Communication §20.1 + UI §19.1 produces a wire envelope with `diagnostic_id`.
- [ ] Test: server log record has matching `diagnostic_id` (greppable).
- [ ] Test: client log record has matching `diagnostic_id` when error envelope received.
- [ ] Test: production wire envelope contains no `traceback` field.
- [ ] Test: development wire envelope MAY contain `error_class` for debug; production MUST NOT.
- [ ] Test: `diagnostic_id` differs per error instance.

---

## 27. Marker / Incident Registry

> **Per Manifest §8 + Architecture Rules §7.3 + spec §27:** Logging owns the `LOG-NN` namespace; cross-layer markers cite Manifest entries; deprecation rule preserves history; markers are NOT substitutes for tests.

### 27.1 Naming convention (reaffirms Manifest §8)

| Namespace | Owner | Example |
|-----------|-------|---------|
| `LOG-NN` | Logging & Diagnostics | `LOG-12` (rotation cooldown) |
| `DB-NN` | Database | `DB-05` (audit fix) |
| `BL-NN` | Business Logic | — |
| `CFG-NN` | Configuration & Identity | — |
| `SVC-NN` | Services & Jobs | — |
| `COM-NN` | Communication | — |
| `UI-NN` | UI | `UI-01` |
| `LCH-NN` | Lifecycle | — |

Cross-layer concerns reference the Manifest entry by its identifier, NOT by inventing a new marker. Example: "PII redaction (Manifest §5 row PII redaction)" instead of inventing a new `XL-NN`.

### 27.2 Marker registry file or section

The registry lives in **this file** for now (per spec §27 acceptance "marker registry file or section"). Per §30 open question: whether the registry becomes a global `MARKER_REGISTRY.md` or stays per-layer.

For first-impl, the registry is captured in the Logging implementation blueprint as a section that lists all `LOG-NN` markers + cross-layer markers consumed.

### 27.3 Per-marker fields

Each marker entry MUST carry:
- **Marker ID** (e.g., `LOG-12`).
- **Status** (`active`, `deprecated`, `retired`).
- **Description** (one-line summary).
- **Source incident** (the bug / failure that drove the marker creation; cite `current/` report or commit).
- **Linked test** (file:test_name) — markers are NOT substitutes for tests; every retained marker has at least one acceptance test.
- **Date added**.
- **Deprecation date** if status != active.

### 27.4 No duplicate marker IDs

- Once an ID is used (e.g., `LOG-12`), it is NEVER reused for a different concern.
- A retired marker remains in the registry with status `retired`.
- A new concern needs a new ID.

### 27.5 Cross-layer marker citation rule

When a Logging concern references a cross-layer invariant (e.g., audit BUG-06):
- The Logging text refers to the **Manifest entry** (e.g., "Manifest §4.1 audit / AUDIT_LOG_FAILURE — BUG-06 atomic latch").
- The Logging text does NOT invent a new `LOG-NN` for the same concern.
- This prevents duplicate IDs across layers (current `MAIN-13` was used for both Lifecycle atexit and Sentry threads — future avoids).

### 27.6 Deprecation rule

When a marker's underlying invariant is no longer load-bearing (e.g., the bug it tracked is impossible due to architectural change):
1. Mark status `deprecated` with date.
2. Keep the entry in the registry for traceability.
3. After 1 release cycle (operator visibility window): mark `retired`.
4. Retired markers remain in the registry forever (do NOT delete).

### 27.7 Markers are not substitutes for tests

Per Architecture Rules §7.2:
- Comment-only invariants are forbidden.
- Every retained marker has at least one acceptance test.
- The registry's "Linked test" field is mandatory for `active` status.

### 27.8 Marker registry coverage

Per §3.3, the following markers are first-impl candidates for the registry (status `active` unless noted):

**Logger**:
- `LOG-01` (rotation cooldown 10s + 3× emergency).
- `LOG-INV-01` thru `LOG-INV-11` (consolidate into `LOG-NN` numeric IDs in the implementation blueprint).

**Sentry / external reporting**:
- `LOG-SENT-01` (opt-in policy).
- `LOG-SENT-02` (6-layer scrub).
- `LOG-SENT-03` (`include_local_variables=False`).
- `LOG-SENT-04` (defensive scrubber wrapper).
- `LOG-SENT-05` (per-install salt + AST guard).
- `LOG-SENT-06` (skip set_user on salt failure).
- `LOG-SENT-07` (capture never crashes).
- `LOG-SENT-09` (256-char regex bound).
- `LOG-SENT-10` (KNOWN LIMITATION inline tripwire).

**Diagnostic**:
- `LOG-DIAG-01` (transport-agnostic facade R7-5).
- `LOG-DIAG-02` (path redaction longest-first / case-insensitive / idempotent).
- `LOG-DIAG-03` (`redact_text` public surface F-008).
- `LOG-DIAG-05` (no business data in payload).
- `LOG-DIAG-06` (recursive walking).
- `LOG-DIAG-07` (non-string preservation).

**Health**:
- `LOG-HEALTH-01` (atomic init-error F-044).
- `LOG-HEALTH-02` (init-error propagated R6-13).
- `LOG-HEALTH-03` (auth-gated F-010).

**Hooks**:
- `LOG-HOOK-01` (two-stage excepthook).
- `LOG-HOOK-02` (KeyboardInterrupt preserved).
- `LOG-HOOK-03` (Sentry forward never crashes).

**Cross-layer (cited by Logging via Manifest)**:
- Manifest §4.1 audit / AUDIT_LOG_FAILURE — BUG-06 / F-15 / H-06 / F-07.
- Manifest §4.13 diagnostic / metrics / health endpoints — V-LCH-01..03.
- Manifest §4.14 dr_drill — Services & Jobs / MaintenanceService (confirmed by Batch 16); Logging owns reporting only.
- Manifest §4.15 DIAG-HTTPS tracer — semantics owner Logging; install hooks Lifecycle / Communication.
- Manifest §5 row "atomic import" — CR-01 (Database / Services).
- Manifest §5 row "audit survives hard delete" — Database.
- Manifest §5 row "PII redaction" — Logging-owned (this file).
- Manifest §5 row "change_log persist-first" — Communication / Database (SRV-04 / F-001).

The implementation blueprint produces the final consolidated registry table.

### 27.9 Forbidden in markers

- ❌ Reusing a retired marker ID.
- ❌ Adding a marker without a linked test (active status).
- ❌ Comment-only invariants (per Architecture Rules §7.2).
- ❌ Inventing a new `LOG-NN` for a cross-layer concern (cite Manifest instead).
- ❌ Modifying historical markers in `current/` reports.

### 27.10 Acceptance for marker registry

- [ ] Implementation blueprint produces a `LOG-NN` registry section.
- [ ] Each `active` marker has a linked test.
- [ ] No marker ID reuse (CI check on registry).
- [ ] No `LOG-NN` markers outside Logging-owned files (CI grep).
- [ ] Cross-layer concerns cite Manifest entries (review check).

---

## 28. Testing Blueprint

> **Per Architecture Rules §4.5 acceptance criteria + spec §28:** Every architecture decision is anchored to a testable assertion. Categories: unit, integration, redaction, security, failure-injection, contract, static/CI grep, diagnostics snapshot, client/server correlation smoke.

### 28.1 Test categories

| Category | Description | Where |
|----------|-------------|-------|
| **Unit** | Per-function logic (Redactor, Classifier, Renderer) | `tests/unit/logging/` |
| **Integration** | Bootstrap + sinks + collectors end-to-end | `tests/integration/logging/` |
| **Redaction** | Scrubber correctness + AST guards | `tests/redaction/` |
| **Security** | Security event taxonomy + no-secret-in-log | `tests/security/logging/` |
| **Failure-injection** | Sink failure, Redactor crash, collector exception | `tests/failure_injection/logging/` |
| **Contract** | Per Protocol (HealthCheck, DiagnosticCollector, ExternalReporter, Logger) | `tests/contract/logging/` |
| **Static / CI** | grep + AST + import-linter | `tests/static/logging/` |
| **Diagnostics snapshot** | Read-only verification + payload schema | `tests/diagnostics/` |
| **Client/server correlation smoke** | End-to-end correlation_id chain | `tests/integration/correlation/` |

### 28.2 Per-guarantee test matrix

| Guarantee | Test type | What it proves | Required before coding? |
|-----------|-----------|-----------------|--------------------------|
| **No secrets in logs** | Redaction + AST | Closed list applied; closed list audited | YES |
| **Tokens redacted** | Redaction | Bearer / refresh / invite tokens replaced with `[redacted:*]` | YES |
| **DB passwords redacted** | Redaction | `db_password` key value replaced | YES |
| **Tracebacks redacted for UI/external** | Redaction | Frame locals dropped; paths tokenized | YES |
| **Structured log schema valid** | Unit + integration | JSON schema match per record | YES |
| **Correlation ID propagates client→server→job→event** | Client/server correlation smoke | Same `correlation_id` appears in 4 log files | YES |
| **Audit writes not done by Logging** | Static / AST | Zero `history_db.log(` calls in `logging_diagnostics/` | YES |
| **Change_log writes not done by Logging** | Static / AST | Zero `record_change(` / `_change_log` references | YES |
| **Diagnostic collectors read-only** | Diagnostics snapshot | Pre/post state byte-equal | YES |
| **Diagnostic bundle redacted** | Redaction + diagnostics | Synthetic secret in collector → `[redacted:*]` in bundle | YES |
| **Health degraded when DB unavailable** | Failure-injection | Mock DB collector returns UNHEALTHY → response status code 503 | YES |
| **Health degraded when event stream broken** | Failure-injection | Mock SSE collector returns DEGRADED → response includes degraded component | YES |
| **Metrics omit high-cardinality PII labels** | Static / AST | Synthetic high-cardinality label rejected at registration | YES |
| **Sentry/external reporting redacts** | Redaction + integration | Mock Sentry SDK receives event with `[redacted:*]` only | YES |
| **Log rotation/retention** | Integration | Files rotate at threshold; archives deleted past retention | YES |
| **Server headless logs without UI** | Static / integration | Server process import graph contains zero PyQt6 | YES |
| **Client logs without DB credentials** | Static + redaction | Client process never holds DB credentials; logs verified | YES |
| **Event subscriber failure logged but isolated** | Failure-injection | One subscriber raises → other subscribers still invoked + ERROR log emitted | YES |
| **Circuit breaker transition logged** | Integration | `circuit_breaker.opened` event → ERROR log + counter increment + health DEGRADED | YES |
| **Retry exhaustion logged** | Integration | `retry.exhausted` event → ERROR log | YES |
| **DR verification result logged without mutation** | Failure-injection + diagnostics | Drill result event → log + collector update; backup file unchanged | YES |
| **F-008 logger mkdir** | Integration | `import` Logging does not create LOGS_DIR; `start()` does | YES |
| **F-008 sentry per-install salt** | Static / AST | Public-literal salt → AST guard fails | YES |
| **F-008 redact_text public** | Static / AST | `redact_text` public surface preserved | YES |
| **F-002 / F-003 LoggingSetupError** | Integration | Bootstrap failure → typed error → MessageBoxW handler → exit | YES |
| **F-044 atomic init_error** | Integration | Concurrent set/clear/read produces consistent status+reason | YES |
| **R6-13 init_error propagation** | Integration | Set init_error → /rpc 503 + /health UNHEALTHY | YES |
| **F-010 endpoint auth** | Integration | Unauth `/health` / `/metrics` / `/diagnostic` → 401 | YES |
| **R2-6 RPC channel separation** | Integration | RPC log message NOT in `app.jsonl`; only in `rpc.jsonl` | YES |
| **R6-14 threadName** | Integration | Multi-threaded log records carry distinct threadName | YES |
| **MAIN-12 idempotent setup** | Integration | `setup_logging()` called twice; no duplicate handlers | YES |
| **MAIN-13 Sentry threads frame scrub** | Redaction | `event['threads']` frame locals overwritten | YES |
| **SRV-04 metrics lock-pair** | Integration | Concurrent scrape never observes `seq > log_size` | YES |
| **LOG-01 rotation cooldown + emergency** | Integration | Rotation throttled at 10s; 3× threshold triggers emergency | YES |
| **Snake.md 7.17 rotation resilience** | Failure-injection | Simulate Windows file lock → rotation succeeds within retry budget | YES |
| **Snake.md 7.18 thread-safe init** | Concurrency | 100 threads call `setup_logging()` → single set of handlers | YES |
| **Snake.md 7.14 frame-locals stripped** | Redaction | Exception with `row` local → log has no row content | YES |
| **Snake.md 7.15 defensive scrubber** | Failure-injection | Scrubber raises → minimal placeholder event sent (NOT drop, NOT leak) | YES |
| **Snake.md 7.13 constant-memory copy** | Integration | DR drill verifies `shutil.copyfile`; large backup processed without OOM | YES |
| **Snake.md 7.12 WAL+SHM siblings** | Integration | DR drill copies siblings + checkpoint TRUNCATE | YES |
| **F-13 monotonic_ts visibility** | Integration | Missing `monotonic_ts` event → WARNING log | YES |
| **F-001 _persisted_seq read** | Integration | `current_change_seq()` reads outside outer lock; consistent | YES |
| **F-01 R3 SHOW-SPY env-gated** | Integration | `TRADEM_SHOW_SPY` unset → no SPY logs | YES |
| **DIAG-INV-04 best-effort collectors** | Failure-injection | One collector raises → snapshot still complete with `status='failed'` | YES |
| **DIAG-INV-05 no business data** | Static + integration | Diagnostic payload contains no business field values | YES |
| **DIAG-INV-06 recursive walking** | Redaction | Nested dict / list / tuple all redacted | YES |
| **DIAG-INV-07 non-string preservation** | Redaction | Integer / bool / None pass through unchanged | YES |
| **AUD-INV-01..04 audit script** | Integration | Audit script process-level runs; main.py NOT exempt; no escape hatch | YES |
| **DRD-INV-01 read-only** | Integration | DR drill leaves backup file byte-equal | YES |
| **HOOK-INV-01 two-stage excepthook** | Integration | Module + main installations both work | YES |
| **HOOK-INV-02 KeyboardInterrupt preserved** | Integration | KeyboardInterrupt → original handler invoked | YES |
| **HOOK-INV-03 Sentry forward safe** | Failure-injection | Sentry capture raises → no app crash | YES |

### 28.3 Test infrastructure

- **MockGateway / FakeEventPublisher / FakeEventSubscriber**: per UI testing blueprint, reused.
- **Synthetic JSON Lines validator**: validates log records against schema (§9.2).
- **AST guard library**: shared with current `tests/test_F008_*` AST guards; extended for closed-list checks (`_SENSITIVE_KEYS`, path map, salt literal, marker IDs, label registry).
- **Fuzz test library**: feeds randomized inputs to Redactor; verifies no leak across closed list.
- **Bootstrap test harness**: spawns subprocess with controlled environment; verifies LOG-INV-NN.
- **DR drill test harness**: temp directory + synthetic backup; verifies DRD-INV-NN.

### 28.4 Per-test detail level

- Each test names the marker it verifies (e.g., `test_LOG_SENT_05_per_install_salt_fails_on_public_literal`).
- Each test asserts a single invariant (no compound assertions).
- Marker registry `Linked test` field references the test name.

### 28.5 Acceptance for testing blueprint

- [ ] Per row in §28.2: at least one passing test in the appropriate category.
- [ ] Marker registry `Linked test` field complete for `active` markers.
- [ ] Synthetic closed-list audit (Redactor + label registry + salt literal) passes.
- [ ] Client/server correlation smoke runs in CI.
- [ ] Failure-injection suite covers each load-bearing failure mode.

---

## 29. Static / CI Enforcement

> **Per Architecture Rules §3 + §7 + spec §29:** Static checks gate boundary violations before code lands. Forbidden patterns from §29 below MUST cause CI failure.

### 29.1 Forbidden patterns (CI greps fail build)

| Pattern | Where | Reason | Tool |
|---------|-------|--------|------|
| `print(` (top-level) | Production code (excludes approved CLI scripts in `scripts/`) | Use structured logger | grep |
| `logger.info(f"... {token}` | Logging consumers | Token interpolation bypasses Redactor | regex |
| `logger.exception(...)` without redacted context | Any code | Use Logging excepthook adapter | AST |
| `from modules import history_db` | `logging_diagnostics/` | Audit owned by Database (per Manifest §4.1) | grep |
| `history_db.log(` | `logging_diagnostics/` | Database writes audit | grep |
| `record_change(` | `logging_diagnostics/` | Communication owns change_log orchestration | grep |
| `_change_log` reference | `logging_diagnostics/` | Communication owns change_log ring | grep |
| Raw SQL string (`SELECT|INSERT|UPDATE|DELETE|CREATE|DROP`) | `logging_diagnostics/` | Logging consumes via approved read-only contracts | regex |
| `from utils import app_config` | `logging_diagnostics/` | Configuration boundary | grep |
| `from utils import settings_db` | `logging_diagnostics/` | Configuration boundary | grep |
| `from utils import setting_keys` | `logging_diagnostics/` | Configuration boundary | grep |
| `from utils import secret_store` | `logging_diagnostics/` | SecretProvider boundary | grep |
| `os.environ.get(` | `logging_diagnostics/` (except in approved bootstrap consumers) | Configuration boundary | grep |
| `getpass.getuser(` | `logging_diagnostics/` (except `LoggingBootstrap` consuming IdentityContext) | IdentityContext via Configuration | grep |
| `from PyQt6` | `logging_diagnostics/` | Server-side Logging cannot import UI | grep |
| Sentry `before_send` without scrubber | Sentry adapter | Pre-send redaction | AST |
| `traces_sample_rate` not from Configuration | Sentry adapter | Configuration-driven | AST |
| `for attempt in range(` retry loops | `logging_diagnostics/` | Reliability primitive owns retry | AST |
| `time.sleep(N)` blocking | `logging_diagnostics/` (except approved cooldown in rotation handler) | Non-blocking primitives | AST |
| `globals()['_logger_initialized']` | Anywhere | Eliminated; encapsulated in adapter | grep |
| Module-level `_enabled = True/False` mutation | `logging_diagnostics/` (Sentry adapter) | Encapsulated in adapter | grep |
| Hardcoded color hex outside theme tokens | UI (Logging-irrelevant; cross-reference UI §29.1) | — | (UI's check) |
| New `tradem_*` metric without registry update | Codebase | Closed metric list (§14.3) | registry diff |
| New `_SENSITIVE_KEYS` entry without AST guard update | Codebase | Closed sensitive-keys list (§11.3) | AST diff |
| New `event_name` outside taxonomy | `logging_diagnostics/` | Closed event_name list (§9.3) | registry diff |
| Public-literal salt | `logging_diagnostics/` Sentry adapter | F-008 fix | AST |
| Sentry init at module import | `logging_diagnostics/` | Bootstrap-only | AST |
| Diagnostic collector mutating state | `logging_diagnostics/` | Read-only contract (§12.10) | AST |
| `event_bus.publish` from Logging | `logging_diagnostics/` | Logging is consumer-only | grep |
| `_RemoteModule` instantiation | `logging_diagnostics/` | Manifest §6 anti-pattern | grep |
| Logging route definition (FastAPI / Flask `@route` / `@app.get`) | `logging_diagnostics/` | Communication owns routes | grep |
| Sink path hardcoded (e.g., literal `'logs/app.log'` outside Configuration default) | `logging_diagnostics/` | Configuration-driven | grep |
| ContextVar read as authority | Anywhere | Migration-only at boundary middleware + Logging correlation adapter | AST |
| Duplicate marker ID across files | Codebase | Per §27.4 | registry diff |

### 29.2 Module size enforcement

Per Architecture Rules + spec:
- Per-file warning: > 500 lines.
- Per-file failure: > 800 lines.
- Forces decomposition (replaces current monoliths in `main.py`).

### 29.3 Boundary import enforcement

Use `import-linter` config:
- `logging_diagnostics/` does NOT import `01_ui/` (server-side Logging).
- `logging_diagnostics/` does NOT import `02_database/` (consumes via typed read-only contracts).
- `logging_diagnostics/` does NOT import `04_communication/` server `rpc_app` directly (V-IMP-03 removed).
- `logging_diagnostics/` does NOT import `modules/api_client` directly (V-IMP-02 removed).
- `logging_diagnostics/` does NOT import `business_logic/` (BL is pure; never called).

### 29.4 No `print()` in production code

Per current AUD-INV-01..04:
- `print()` allowed only in approved CLI scripts (`scripts/audit_temporary_diagnostics.py` etc.).
- `print(file=sys.stderr)` allowed only in approved fatal-handler paths (e.g., `LoggingSetupError` MessageBoxW fallback).
- Audit script's lookahead logic preserved.

### 29.5 ContextVar discipline (cross-reference Communication §27.6 + UI §29.5)

- ContextVar **writes** allowed only in Communication's request middleware + Logging's correlation adapter.
- ContextVar **reads** outside boundary middleware + Logging adapter ⇒ flagged migration-only with required removal-gate annotation.
- Logging's structured adapter MAY read ContextVars for log-record enrichment (when `extra` does not specify); never as authority for business decisions.

### 29.6 Diagnostic collector read-only enforcement

- AST analysis of collector files: detect `cursor.execute('INSERT|UPDATE|DELETE|...')`, `event_bus.publish(...)`, `set_*(...)`, etc.
- Any mutation suspect → CI failure with reference to §12.10.

### 29.7 Audit script integration (preserves AUD-INV-01..04)

The current audit script (`scripts/audit_temporary_diagnostics.py`) MUST continue to run in CI:
- Exit 0 = clean.
- Exit 1 = findings.
- main.py NOT exempt (preserves AUD-INV-04).
- No `# noqa` escape hatch.

### 29.8 Forbidden in static / CI

- ❌ Disabling a CI check without explicit approval marker + Manifest amendment.
- ❌ Adding a forbidden pattern to the allow-list without approval.
- ❌ AST guard regression (closed-list change without explicit approval).

### 29.9 Acceptance for static / CI

- [ ] Each row in §29.1 covered by a CI rule.
- [ ] CI fails build on any forbidden pattern.
- [ ] Module size warnings + failures enforced.
- [ ] Cross-package import graph enforced via `import-linter`.
- [ ] AST guards for closed-list changes (sensitive keys, salt literal, marker IDs, metric labels).
- [ ] ContextVar discipline enforced.
- [ ] Audit script runs in CI.

---

## 30. Open Questions

> **Per Architecture Rules §8.1 + spec §30:** Only genuinely unresolved questions. Each entry: why not decidable now, what evidence resolves, whether it blocks coding, owner.

### 30.1 Exact external reporting provider

**Why not decidable now**: §16.1 retains Sentry as first-impl concrete. Whether Sentry remains long-term or is replaced (e.g., self-hosted GlitchTip, internal collector) is a separate operational decision. Provider choice affects ingestion costs, redaction control, and data residency.

**What resolves**: operational decision based on cost / privacy / availability requirements; Manifest §7.4 amendment when decided.

**Blocks coding?**: NO — `ExternalReporter` Protocol is provider-agnostic; SentryAdapter is the first concrete; provider switch is reversible.

**Owner**: Operations + Logging.

### 30.2 Exact metrics backend

**Why not decidable now**: §14.8 keeps metrics in-process for first impl (current pattern). Whether to add Prometheus, OpenTelemetry, or custom collector is a separate operational decision.

**What resolves**: scaling needs; operator preference; CI / monitoring infrastructure.

**Blocks coding?**: NO — first impl exposes via `/metrics` endpoint (text format); external collector can scrape.

**Owner**: Operations + Logging.

### 30.3 Diagnostic bundle format

**Why not decidable now**: §12.6 specifies JSON for first impl. Whether to compress (gzip), bundle as zip, or use a different serialization (Protobuf, MessagePack) is open.

**What resolves**: support workflow needs; operator feedback on bundle size + parseability.

**Blocks coding?**: NO — JSON is acceptable initial format; format can evolve via schema_version.

**Owner**: Logging + Operations.

### 30.4 DR drill final owner — RESOLVED by Batch 16

**Resolution (Manifest §4.14 — confirmed by Batch 16)**: DR drill **execution / orchestration / scheduling integration / result classification** is owned by **Services & Jobs / MaintenanceService**. Multi-layer split:
- Database owns backup/restore/checkpoint verification primitives (consumed by MaintenanceService).
- Logging & Diagnostics owns reporting + diagnostics + observability output (verification/reporting flavor only, NOT execution).
- Lifecycle owns wiring/start/stop of scheduled maintenance jobs (Task Scheduler entry registration).
- Configuration & Identity owns DR drill settings + schedule.
- Operators may run manually or via scheduler. Operations is NOT a code owner.
- Standalone Task Scheduler entry-point script (current `scripts/dr_drill.py`) MAY invoke MaintenanceService directly. This is a legitimate process boundary, NOT a regression.

**Blocks coding?**: NO — owner confirmed. Logging's observability path (event subscription + collector + health check) is independent of executor and can be implemented now per this section. Drill executor moves to Services & Jobs / MaintenanceService.

### 30.5 Diagnostic endpoint visibility (public / admin / local)

**Why not decidable now**: §25.1 + Configuration future may surface different endpoints to different audiences. `/health` + `/ready` are typically public-but-auth-gated; `/metrics` may be admin-only or operator-only; `/diagnostic/bundle` is admin-only by default but UI may expose user-triggered "Send support bundle" flow with consent.

**What resolves**: operational policy on observability access; legal / privacy review of bundle export.

**Blocks coding?**: NO — Configuration flag enables / disables per endpoint; defaults conservative.

**Owner**: Operations + Configuration.

### 30.6 Exact retention duration for logs

**Why not decidable now**: §17.6 specifies 30 days default, configurable. Whether server retains longer (compliance) or client shorter (disk space) is operational.

**What resolves**: operator policy; disk-space telemetry.

**Blocks coding?**: NO — 30 days is acceptable initial; configurable.

**Owner**: Operations + Configuration.

### 30.7 Whether client logs can be uploaded to server

**Why not decidable now**: client-side error / diagnostic data may need centralized collection for support. Upload mechanism (Communication endpoint? Sentry? Manual support bundle?) is open.

**What resolves**: support workflow design; privacy review (clients have personal logs).

**Blocks coding?**: NO — first impl: client logs stay local + per-user-consent diagnostic bundle export via UI; centralized upload is future enhancement.

**Owner**: Operations + UI + Communication.

### 30.8 Whether automated screenshot capture belongs to UI diagnostics

**Why not decidable now**: §11.11 excludes screenshots by default. Whether UI has a "send screenshot with bundle" feature requires UX decision + privacy review.

**What resolves**: UX / support team decision; privacy review.

**Blocks coding?**: NO — first impl excludes screenshots.

**Owner**: UX + Logging + UI.

### 30.9 Whether marker registry is global or per-layer

**Why not decidable now**: §27.2 keeps registry in this file for first impl. Whether to consolidate into a global `MARKER_REGISTRY.md` (cross-layer search) vs per-layer-section is open.

**What resolves**: maintenance experience; reviewer feedback.

**Blocks coding?**: NO — per-layer section sufficient initially; can consolidate later.

**Owner**: Governance + Logging.

### 30.10 Cross-process notification flow first-release timing

**Why not decidable now**: depends on Communication SSE landing + Services & Jobs cross-process emitter. Logging's audit / change_log / notification observer paths are independent of this timing.

**What resolves**: Communication SSE + Services & Jobs emitter landing.

**Blocks coding?**: NO for Logging — observer paths land regardless of dispatch-flow timing.

**Owner**: UI + Services & Jobs + Communication.

### 30.11 Whether the `app_log_legacy` text sink survives migration

**Why not decidable now**: §17.1 lists `app_log_legacy` as a transitional adapter for current text-format log consumers. When all consumers move to JSONL, the legacy sink can be retired.

**What resolves**: migration progress; consumer audit.

**Blocks coding?**: NO — sink retirement is mechanical.

**Owner**: Logging implementation.

### 30.12 Whether `rpc.log` channel survives long-term

**Why not decidable now**: per Manifest §7.4: open. `rpc_jsonl` separation preserved per R2-6, but whether it remains a separate sink or becomes a tagged subset of `app_jsonl` is open.

**What resolves**: operator preference; log-volume telemetry.

**Blocks coding?**: NO — separate sink is a known-good default; can consolidate later.

**Owner**: Logging implementation + Operations.

---

## 31. Review Notes Before Coding

> **Per spec §31:** Short notes the implementation team must internalize before the Logging implementation blueprint or any Logging code lands.

### 31.1 Logs are not audit

Logs are operator observation. Audit records are legally / forensically meaningful and persisted by Database via Application Service contracts. Do NOT use logs as audit storage. Do NOT use audit rows as debug logs.

### 31.2 Diagnostics are read-only

A diagnostic collector that mutates state is an architectural violation (§12.10). Read-only via approved typed contracts only.

### 31.3 Redaction is non-negotiable

No token, DB password, secret, private key, or raw import row may appear in logs / diagnostics / external reports / bundles. Redaction happens **before** any sink.

### 31.4 Correlation is explicit

Use `request_id` / `correlation_id` / `job_id` / `event_id` / `import_session_id` / `diagnostic_id` as observation IDs. Do NOT rely on hidden ContextVars as authority for business / authorization / scope / audit decisions. ContextVars are migration-only at boundary middleware + Logging correlation adapter.

### 31.5 Logging observes; it does not decide

No business rules. No retry decisions. No health endpoint routing ownership. No audit semantics decisions (Database owns rows; Logging owns alert mechanism per Manifest §4.1 split).

### 31.6 Communication exposes endpoints

Logging provides safe payloads (`HealthAssessor`, `MetricsRenderer`, `DiagnosticBuilder`); Communication owns HTTP route exposure. Logging never defines `@route` decorators, never enforces auth, never sets HTTP status codes.

### 31.7 Lifecycle starts sinks

Logging defines `LoggingBootstrap.start()` / `.stop()`; Lifecycle invokes them at the appropriate boot/shutdown step. Logging never owns boot ordering.

### 31.8 External reporting is optional and gated

If redaction / consent is not guaranteed, external reporting is **disabled** (fail-closed per §16.13). Sentry init that bypasses Configuration check is forbidden.

### 31.9 Markers are not substitutes for tests

Every active marker has at least one acceptance test. Comment-only invariants are forbidden (Architecture Rules §7.2). The `LOG-NN` registry is closed-list with deprecation rule (§27).

### 31.10 No new layer / folder beyond `08_logging_and_diagnostics/`

Logging implementation is organized internally per the implementation blueprint (TBD). No new top-level layer.

### 31.11 Visual concerns are NOT Logging's

Logging does NOT render UI, does NOT decide colors, does NOT decide error message wording. UI owns user-facing presentation per UI §19. Logging supplies typed payloads only.

### 31.12 Backward compatibility

The current `/diagnostic`, `/metrics`, `/health` endpoints remain operational throughout migration. Future endpoints add fields (additive); schema_version bumps when fields change incompatibly.

### 31.13 Source-of-truth changes

When implementation moves code from current locations:
- `_build_diagnostic_payload` (in `rpc_app.py`) → `DiagnosticBuilder` (in Logging).
- `_build_metrics_text` (in `rpc_app.py`) → `MetricsRenderer` + collectors (in Logging).
- `_init_error` (in `rpc_app.py`) → `InitState` adapter (in Logging).
- `_global_excepthook` (in `main.py`) → `LoggingExcepthook` (in Logging).
- `_maybe_initialize_sentry` (in `main.py`) → `SentryAdapter.initialize` (in Logging).
- DIAG-HTTPS tracer (in `main.py` + `api_client.py`) → `HttpsTraceLogger` (in Logging) with installation hooks in Lifecycle / Communication.

The migration steps are defined in the implementation blueprint.

### 31.14 Acceptance for review notes

- [ ] All review notes (§31.1–§31.13) read by Logging implementation team before any code lands.
- [ ] Review notes referenced in PR templates / code review checklists.

---

## 32. Closure

### 32.1 Status

This architecture is **ready for review**.

### 32.2 What this file decided

Strong decisions made (per spec §32):

#### Logs vs audit
- ✅ Logs are operator observation; audit records are legally / forensically meaningful.
- ✅ Audit storage owned by Database; audit/forensics semantics + observability/failure alert contract owned by Logging (Manifest §4.1 split preserved).
- ✅ Logging never writes audit rows.

#### Structured logging
- ✅ Python `logging` foundation + structured adapter (JSONL + optional human console).
- ✅ Closed list of standard fields (§9.2).
- ✅ Closed `event_name` taxonomy (§9.3).
- ✅ Sink registry owned by Logging.

#### Correlation model
- ✅ Six correlation ID types: `request_id`, `correlation_id`, `event_id`, `job_id`, `import_session_id`, `diagnostic_id`.
- ✅ Communication assigns at request boundary; every layer propagates explicitly via IdentityContext.
- ✅ ContextVars allowed only at boundary middleware + Logging correlation adapter; never as authority.

#### Redaction
- ✅ Closed-list secrets table (§11.3).
- ✅ Path token map + recursive walking + free-text scrub.
- ✅ Public `redact_text` for UI manual reports.
- ✅ Defensive scrubber wrapper (placeholder on crash, never drop / never leak).
- ✅ AST guards on closed-list changes.

#### Diagnostics
- ✅ Diagnostic collector registry + read-only Protocol.
- ✅ Bundle format (JSON; size-limited; redaction-before-bundle).
- ✅ Transport-agnostic facade (`DiagnosticGateway`).
- ✅ Collectors do NOT mutate state.

#### Health / readiness
- ✅ Status taxonomy: OK / DEGRADED / UNHEALTHY / STARTING / STOPPING.
- ✅ Per-component check Protocol; per-role component subset.
- ✅ HealthAssessor aggregator owned by Logging.
- ✅ `InitState` adapter owns atomic init-error read/write (F-044 preserved).
- ✅ Communication exposes `/health`, `/ready` routes; Logging supplies payload.

#### Metrics
- ✅ Closed metric registry (§14.3).
- ✅ Closed label dimensions per metric.
- ✅ OpenMetrics text rendering owned by Logging.
- ✅ Communication exposes `/metrics`; Logging renders.
- ✅ SRV-04 lock-pair preserved at Communication snapshot Protocol.

#### External reporting
- ✅ `ExternalReporter` Protocol (provider-agnostic).
- ✅ SentryAdapter is first concrete (provisional pending §30.1 open question).
- ✅ Opt-in via Configuration; pre-send redaction; defensive wrapper; per-install salt; KNOWN LIMITATION inline tripwire.
- ✅ Fail-closed if Redactor unavailable.

#### Retention
- ✅ Per-sink rotation (size + count) configurable.
- ✅ Per-sink retention (max age) configurable.
- ✅ Per-role default LOGS_DIR.
- ✅ Crash-safe flush on shutdown.
- ✅ Logging retention separate from Database backup retention.

#### Eventing integration
- ✅ Logging is consumer-only; never publishes domain events.
- ✅ Closed list of subscribed operational events (§19.6).
- ✅ Subscriber failure isolation; payload redaction; idempotency.

#### Reliability integration
- ✅ Logging observes Reliability events (retry, circuit breaker, timeout).
- ✅ Logging never implements retry / breaker / timeout state.

#### Jobs / import / security observability
- ✅ Job lifecycle events subscribed (§21.1).
- ✅ Import / export session events subscribed; redacted summaries only.
- ✅ Security event taxonomy closed (§23.1).
- ✅ Generic external messages; detailed internal logs (after redaction).

#### DR drill boundary
- ✅ Logging owns verification reporting only; execution owner = Services & Jobs / MaintenanceService per Manifest §4.14 (confirmed Batch 16 — see §30.4).
- ✅ Logging never mutates backup files; never runs the drill.

#### Diagnostic endpoints boundary
- ✅ Communication owns route + auth + transport.
- ✅ Logging owns payload schema + collector aggregation + redaction.
- ✅ Configuration controls enablement.

### 32.3 What remains open (per §30)

- §30.1 — Exact external reporting provider (Sentry retained provisionally).
- §30.2 — Exact metrics backend (in-process for first impl).
- §30.3 — Diagnostic bundle format (JSON for first impl).
- §30.4 — DR drill final owner (Operations / Lifecycle / Database / MaintenanceService).
- §30.5 — Diagnostic endpoint visibility (public / admin / local).
- §30.6 — Exact retention duration (30 days default).
- §30.7 — Client log upload to server (deferred).
- §30.8 — Automated screenshot capture (excluded for first impl).
- §30.9 — Marker registry global vs per-layer (per-layer for first impl).
- §30.10 — Cross-process notification flow first-release timing.
- §30.11 — `app_log_legacy` sink retirement.
- §30.12 — `rpc.log` separate channel survival.

### 32.4 Should Logging Implementation Blueprint be written next?

**YES** — Logging Implementation Blueprint can be written immediately after this architecture's approval.

**Conditions**:
- Blueprint consumes Cross-Cutting Primitives + Database + Configuration + Business Logic + Services & Jobs + Communication + UI approved future contracts.
- Blueprint MUST cite this architecture for every Logging decision.
- Blueprint MUST NOT change ownership boundaries.
- Blueprint MUST NOT redesign other layers.

### 32.5 What must Blueprint consult

**Mandatory cross-references to this file**:
- §2 core definitions.
- §6 ownership matrix.
- §7 audit boundary.
- §8 change_log boundary.
- §9 structured logging schema.
- §10 correlation model.
- §11 redaction policy (non-negotiable).
- §12 diagnostic collectors.
- §13 health / readiness model.
- §14 metrics model.
- §15 exception / error reporting.
- §16 external reporting policy.
- §17 sinks / retention.
- §18 topology observability.
- §19–§24 per-domain integration.
- §25 endpoints boundary.
- §26 user-facing error boundary.
- §27 marker registry.
- §28 testing blueprint.
- §29 static / CI enforcement.
- §31 review notes.

**Mandatory cross-references to other futures**:
- Cross-Cutting Primitives §5–§7 (Eventing) + §11–§17 (Reliability).
- Database future (audit storage; change_log persistence; typed read-only diagnostic views).
- Configuration & Identity future §6 (ConfigStore + SecretProvider) + §11 (IdentityContext).
- Business Logic future (BL is pure; never called by Logging).
- Services & Jobs future §6 (Application Services post-commit events) + §9 (NotificationDispatcher) + §10 (DeadLetterService) + §11 (ImportApplicationService) + §22 (CancelToken / ProgressCallback).
- Communication future §10 (ApiClient) + §11 (auth) + §11.5 (cert pinning) + §11.10 (IdentityContext explicit) + §14 (SSE) + §15 (full_resync) + §17 (file upload/download) + §19 (EventStreamClient) + §20.1 (error mapping) + §22 (pairing) + §27.6 (ContextVar discipline).
- UI future §6 (topology) + §7 (UiServiceGateway) + §16 (Settings UI consuming SettingsView) + §17 (HistoryWindow consuming HistoryListResult) + §19 (Error display + ErrorDisplay envelope) + §29 (static / CI).

### 32.6 Coding can start after Blueprint approval?

**YES** — for Logging implementation scope:
- `LoggingBootstrap` / structured adapter / sinks.
- Redactor.
- Correlation adapter.
- HealthAssessor + InitState.
- MetricsRenderer + lock-pair snapshot collectors.
- DiagnosticBuilder + collector registry.
- LoggingExcepthook (two-stage).
- SentryAdapter.
- Marker registry.
- Static checks + AST guards + tests.

**Blocked features / deferred decisions**:
- DR drill executor relocation (open §30.4 — depends on Lifecycle / Operations decision).
- Cross-process diagnostic bundle upload (open §30.7).
- External screenshot capture (open §30.8).
- Marker registry consolidation (open §30.9).
- `app_log_legacy` retirement (sequenced after consumer migration).

### 32.7 Lifecycle/future affected by any open question?

**YES** — partially:
- §30.4 DR drill ownership: if Lifecycle/future decides DR drill runs at boot, the executor moves into Lifecycle's responsibility. Logging's observability path is unaffected.
- §30.5 Diagnostic endpoint visibility: Configuration policy may evolve as Lifecycle/future surfaces operator-mode flags.

The Logging implementation blueprint can proceed without Lifecycle/future being designed first; the cross-references are explicit at the contract boundaries (`set_init_error` setter is invoked by Lifecycle; `LoggingBootstrap.start()` / `.stop()` are invoked by Lifecycle).

### 32.8 الخاتمَة الرَسمية

> **هذا الملف يَحسِم Logging & Diagnostics ownership + boundaries + structured logging schema + correlation model + redaction policy + diagnostic collector contracts + health/metrics models + retention policy + observability acceptance criteria.**
>
> **هو ليس implementation. ليس Lifecycle design. ليس Communication endpoint implementation. ليس Database design. ليس UI design. ليس audit persistence implementation.**
>
> **بَعد اعتِمادك، يَجوز كِتابَة Logging & Diagnostics Implementation Blueprint مُباشَرَة (يَستهلِك approved Cross-Cutting Primitives + Database + Configuration + BL + Services & Jobs + Communication + UI contracts).**
>
> **REDACTION هي القاعِدَة الأَساسية: لا token، لا DB password، لا private key، لا raw import row، لا full traceback يَخرُج من العَمَلية قَبل Redactor (§11). لا استِثناءات.**
>
> **AUDIT vs LOGGING: الـ audit rows مَملوكَة Database؛ الـ alert mechanism مَملوك Logging (Manifest §4.1 split). لا يَكتُب Logging audit rows أَبَداً (§7).**
>
> **DIAGNOSTICS read-only: أَيّ collector يُغَيِّر state = architectural violation (§12.10).**
>
> **CORRELATION explicit: ContextVars للـ migration / Logging correlation فقط؛ كل decision authority عبر IdentityContext (§10.5).**
>
> **EXTERNAL REPORTING fail-closed: لو الـ Redactor غير مُتاح، Sentry يَتَوَقَّف. أَفضَل من إرسال data غَير مُنَقَّى (§16.13).**
>
> **DR DRILL ownership confirmed by Batch 16: Logging يَستَهلِك verification result فَقَط؛ execution owner = Services & Jobs / MaintenanceService (Manifest §4.14 + §30.4).**

**هذا الملف لا يَفتَح implementation. يَنتَظِر اعتِماد المُستَخدِم الصَريح قَبل بَدء أَيّ implementation step.**

---

**End of Logging & Diagnostics Future Architecture (§32).**

---

## Batch 11 — Logging Audit Event Consolidation Resolution Notes (RCG-001 / F-006 follow-up)

**Status**: Resolved by Batch 11 (Full Consolidation) on 2026-05-06.

**Files modified**:
- `layers/08_logging_and_diagnostics/future/00_logging_diagnostics_future_architecture.md` — §8 + §9.6 + §7.6 + §0 + §3.2 + multiple sections (12 active future-state references migrated).
- `layers/08_logging_and_diagnostics/future/01_logging_diagnostics_implementation_blueprint.md` — §17 logger.error event_name + extra dict (2 sites).
- `layers/00_cross_reference_audit.md` — Batch 11 status section added.
- `audit/batch_11_closure.md` — closure report.

**Finding addressed**: **F-006** (RCG-001 follow-up) — Logging future used legacy / rejected event names in 16 active sites:
- 4 sites used REJECTED Blueprint draft name `audit.alert_threshold_reached` (per Cross-Cutting Blueprint Resolution Notes §F-006: REMOVED — canonical is `audit_log.failure`).
- 12 sites used legacy macro `AUDIT_LOG_FAILURE` in future-state contexts (subscriptions, publications, registry tables, static checks, tests).

Cross-Cutting registry canonical: `audit_log.failure` (Architecture §6.1 + Blueprint §7.4 + Blueprint Resolution Notes RCG-001 / F-006). Legacy macro `AUDIT_LOG_FAILURE` is preserved for current/legacy code descriptions + Manifest citations + constant identifier `AUDIT_LOG_FAILURE_THRESHOLD` only.

**Resolution summary** (16 sites total — 4 REJECTED-name + 12 legacy-macro):

**Sites 1-4: `audit.alert_threshold_reached` → `audit_log.failure`** (canonical migration, REJECTED Blueprint draft name removed):
1. §8 line 1099 (event registry list) — replaced + cross-reference to Cross-Cutting §6.1 + §6.6.
2. §9.6 line 1144 (ERROR level table) — replaced + canonical citation.
3. Blueprint §17 line 2850 (Python `self._logger.error(...)` event_name) — replaced + inline reconciliation comment.
4. Blueprint §17 line 2851 (extra dict `event_name`) — replaced.

**Sites 5-16: `AUDIT_LOG_FAILURE` (legacy macro in future-state contexts) → `audit_log.failure`** (canonical naming consistency):
5. Line 285 §3.2 BUG-06 / F-15 audit alert atomic latch contract.
6. Line 390 §4 historical bug table (BUG-06 / F-15 row).
7. Line 765 §0 Audit / history records matrix row.
8. Line 860 §7.6 audit failure observability subscription.
9. Line 874 §7.6 Database publishes via Cross-Cutting Eventing.
10. Line 885 §7.6 event registry alert table.
11. Line 933 §7.6 static check — published only by Database.
12. Line 1721 §13 DEGRADED status descriptor.
13. Line 1762 §13 Logging subscriber row.
14. Line 2089 §17 event level table (after threshold).
15. Line 2598 §22 event level row (DEBUG/DEBUG/ERROR).
16. Line 2655 §22 BUG-06 atomic latch test.

**Sites preserved (NOT migrated — intentional)**:
- **5 Manifest §4.1 citations**: lines 215, 804, 3383, 3440, 4024. Manifest §4.1 title uses `audit / AUDIT_LOG_FAILURE`; citations remain accurate.
- **4 current/legacy descriptions**: lines 23 (current `history_db.py` emits AUDIT_LOG_FAILURE), 301 (V-LCH-04 violation pattern), 821 ("current code mixes these"), 4330 ("current inline AUDIT_LOG_FAILURE removed from `history_db.py`" migration step).
- **1 Python constant identifier**: line 3107 `AUDIT_LOG_FAILURE_THRESHOLD,` — config constant for threshold value (3); SCREAMING_SNAKE_CASE Python convention; unrelated to event-name canonicalization.

**Verification** (greps post-edit):
- `grep -n "audit\.alert_threshold_reached" layers/08_logging_and_diagnostics/future/*.md` → zero active matches; only Resolution Notes / forbidden-pattern callouts ("REMOVED" reconciliation).
- `grep -n "audit_log\.failure" layers/08_logging_and_diagnostics/future/*.md` → 17 canonical references in active sections (event lists, tables, subscriptions, static checks, tests).
- `grep -n "AUDIT_LOG_FAILURE" layers/08_logging_and_diagnostics/future/*.md` → 13 remaining matches all in: Manifest citations (5) + current/legacy descriptions (4) + constant identifier (1) + inline reconciliation comments (3).
- Payload schema: Cross-Cutting §6.1 declares `AuditLogFailureEvent(stuck_folders, failure_count, threshold)`. Logging Blueprint §17 emits log line with `event_name='audit_log.failure'` + extra `{failure_count, threshold}` (subset for diagnostic; `stuck_folders` is event-payload-side, not log-extra-side — acceptable per separation of concerns). No payload schema mismatch.

> **Superseded by Batch 19F semantic split (2026-05-07)**: post-Batch-19F the `audit_log.failure` payload is `{failure_count, threshold}` only (Semantic A — Database BUG-06 audit-write threshold). The `stuck_folders` field moved to a separate event `maintenance.orphan_reconciliation_failed` (Semantic B — Services Phase C orphan reconciliation), handled by `OrphanReconciliationSubscriber` per Logging Blueprint §17.2-bis. The Batch 11 payload-schema declaration recorded above is preserved as historical record; the **canonical post-19F payload** is in Cross-Cutting Architecture §6.1 (2 rows split) + Cross-Cutting Blueprint §7.4 + §7.4.1 EventNames. See `audit/batch_19F_closure.md`.

**Cross-layer alignment status post Batch 11**:
- Cross-Cutting Architecture §6.1 + §6.6 ✅ canonical owner (unchanged — Batch 1 baseline).
- Cross-Cutting Blueprint §7.4 ✅ canonical (unchanged — Batch 1 baseline).
- Database future ✅ uses canonical (unchanged).
- Services future ✅ uses canonical (unchanged — Batch 8).
- Logging Architecture ✅ canonical post-Batch 11 (12 active future-state references migrated).
- Logging Blueprint ✅ canonical post-Batch 11 (2 sites + canonical event_name string).
- UI tray subscriber ✅ subscribes to canonical name (per Cross-Cutting Blueprint §7.4 RCG-001 / F-006 reconciliation).

**RCG-001 / F-006 fully closed**: Cross-Cutting consolidation complete + Logging follow-up complete.

**Remaining follow-up**:
1. **Lifecycle Blueprint §8.5 SYSTEM-identity construction** — flagged in Batches 7, 8, 10, 12 as out-of-scope. Tracked for Batch 9 (Lifecycle Crosswalk) integration or separate batch.

---

**End of Batch 11 — Logging Audit Event Consolidation Resolution Notes.**

---

## Batch 14 — F-032 DIAG-HTTPS Removal-Gate Automation Resolution Notes

**Status**: Resolved by Batch 14 on 2026-05-06.

**Files modified**:
- `layers/08_logging_and_diagnostics/future/00_logging_diagnostics_future_architecture.md` — §24.10 cleanup condition + automated CI removal-gate reference.
- `layers/08_logging_and_diagnostics/future/01_logging_diagnostics_implementation_blueprint.md` — §24.10 explicit CI gate rules + retirement marker pattern + acceptance items; §28.11 new sub-section declaring `diag_https_removal_gate` CI check.
- `layers/00_cross_reference_audit.md` — Batch 14 status section.
- `audit/batch_14_closure.md` — closure report.

**Finding addressed**: **F-032** — DIAG-HTTPS tracer cleanup condition documented but no automated removal-gate CI check; only "Tracker per-§33" prose. Audit §F-032 noted: "Architecture and blueprint both describe a cleanup condition (rogue caller identified+removed) but defer the actual removal to a tracker in §33 (open questions) without binding it to a CI gate, expiry date, or removal acceptance test. Compare with §28.8 / §4.8 compatibility-shim removal gate which DOES have a CI removal-gate-check — DIAG-HTTPS has no equivalent automated gate, just prose."

**Resolution**:

1. **Blueprint §24.10 Cleanup Condition Strengthened** (replaces previous prose-only "Tracker per-§33"):
   - Removal condition #1: zero `communication.non_loopback_http_attempt` events in production logs for ≥ 30 consecutive days.
   - Removal condition #2: root-cause analysis identifies rogue caller AND code change removes offending non-loopback HTTP call AND post-fix monitoring confirms zero violations for ≥ 14 days.

2. **Automated CI Removal-Gate** (`tests/ci/diag_https_removal_gate.py` — analogous to §28.8 compatibility-shim removal-gate pattern):
   - **Rule 1 (warning)**: `HttpsTraceLogger` class exists in `logging/observers/` AND §24.10 cleanup condition documented as met → CI emits WARNING.
   - **Rule 2 (build-fails-error)**: §24.10 contains retirement marker `DIAG-HTTPS-RETIRED-<date>` AND `HttpsTraceLogger` class still active → CI emits ERROR + fail build (forces removal in next batch).
   - **Rule 3 (quarterly review)**: cron-scheduled CI job emits `diag_https.review.due` event with last-24h violation count + days-since-last-violation summary.

3. **§28.11 Sub-section Added** declaring the `diag_https_removal_gate` CI check formally (parallel to §28.8 compatibility-shim removal-gate).

4. **Tracker location moved**: removal status tracked HERE (§24.10) — NOT in §33 generic open-questions list. The previous "Tracker per-§33 if still active" wording is REMOVED + replaced with explicit CI gate.

5. **Architecture §24.10 updated** to cross-reference Blueprint §24.10 + §28.11 for the canonical removal condition + automated CI gate.

**Verification (greps post-edit)**:
- `grep -n "Tracker per-§33" layers/08_logging_and_diagnostics/future/*.md` → 1 match (in inline reconciliation note saying "previous wording REMOVED"); zero active references.
- `grep -n "diag_https_removal_gate" layers/08_logging_and_diagnostics/future/*.md` → 2 active declarations (Blueprint §24.10 + §28.11).
- `grep -n "DIAG-HTTPS-RETIRED" layers/08_logging_and_diagnostics/future/*.md` → 2 references (retirement marker pattern reserved, NOT yet used).
- `grep -n "removal-gate" layers/08_logging_and_diagnostics/future/*.md` → multiple references; both §28.8 (compatibility shim) + §28.11 (DIAG-HTTPS) declared in parallel.

**Cross-reference for F-032 closure**:
- Aligns with Manifest §4.15 ("DIAG-HTTPS — must have removal condition: لو rogue caller identified، REMOVE (not refactor)") — the canonical Manifest decision is now backed by automated CI enforcement.
- Aligns with §28.8 compatibility-shim removal-gate pattern — same enforcement mechanism applied to temporary diagnostic tracer.
- F-032 audit note ("manual tracker, no automated CI") is now obsolete; Batch 14 added the automated CI gate.

**Cross-layer alignment status post Batch 14**:
- Logging Architecture §24.10 ✅ canonical (CI gate cross-referenced).
- Logging Blueprint §24.10 ✅ canonical (CI gate rules + retirement marker pattern).
- Logging Blueprint §28.11 ✅ canonical (formal CI rule declaration parallel to §28.8).
- Manifest §4.15 ✅ aligned (automated enforcement of "REMOVE not refactor" rule).

**Residual risk**: none for Batch 14 scope. Removal of the tracer remains a future operational task (when removal condition is met by production evidence) — Batch 14 declares the automated gate that will fire when that happens.

---

**End of Batch 14 — F-032 DIAG-HTTPS Removal-Gate Automation Resolution Notes.**






