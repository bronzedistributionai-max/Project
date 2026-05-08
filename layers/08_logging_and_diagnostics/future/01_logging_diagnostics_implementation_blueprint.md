# 01 — Logging & Diagnostics Implementation Blueprint

> **هذا الملف ليس code. ليس tests. ليس endpoint implementation. ليس logger implementation. ليس Sentry adapter implementation. ليس migration patches. ليس Architecture re-design.**
>
> هَدَفه الوَحيد: تَحويل الـ approved Logging & Diagnostics Future Architecture (`layers/08_logging_and_diagnostics/future/00_logging_diagnostics_future_architecture.md`) إلى **pre-coding implementation blueprint** قابِل للتَنفيذ بِخُطُوات صَغيرَة وقابِلَة للقِياس مع الحِفاظ المُطلَق على الـ 22+ load-bearing observability invariants من `current/` (LOG-INV-NN, SENT-INV-NN, DIAG-INV-NN, METR-INV-NN, HEALTH-INV-NN, HOOK-INV-NN, AUD-INV-NN, DRD-INV-NN).

---

## 1. Purpose / Scope

### 1.1 What this file is

Pre-coding implementation blueprint for the Logging & Diagnostics layer. Converts the 32 architectural decisions in `00_logging_diagnostics_future_architecture.md` into:
- Concrete **target** source-code package layout (§4.1 describes the **final** shape at `Code/logging_diagnostics/` — see §4.7 for the migration root rule).
- Concrete Protocol shapes (`LoggingBootstrap`, `Logger`, `Sink`, `Redactor`, `DiagnosticCollector`, `HealthCheck`, `MetricDescriptor`, `ExternalReporter`, `EventSubscriber-consumer`, `ReliabilityObserver`).
- Concrete migration steps from the current `utils/logger.py` + `utils/sentry_setup.py` + `utils/diagnostic.py` + `scripts/dr_drill.py` + `scripts/audit_temporary_diagnostics.py` + `_build_diagnostic_payload` / `_build_metrics_text` / `/health` (in `rpc_app.py`) + `_global_excepthook` / `_maybe_initialize_sentry` (in `main.py`) + `history_db.py` audit alert mechanism.
- Concrete static-check + AST-guard + test surface that gates each step.
- Concrete acceptance criteria per component anchored to architecture sections.

**Documentation location vs. target implementation package (mandatory clarification)**:
- This blueprint **file** lives under `layers/08_logging_and_diagnostics/future/` — that is the **documentation / planning** location.
- The **target implementation package** proposed by this blueprint is `Code/logging_diagnostics/` (sibling of `modules/`, `server/`, `ui/`, `utils/`) — see §4.1.
- `layers/` remains **documentation / planning only**. Implementation code is **NOT** written inside `layers/`.
- §4.1 describes the **target source-code package tree** that future coding will create, NOT the directory where this blueprint file resides.
- There is **no contradiction** between the documentation root (this file under `layers/`) and the implementation package (`Code/logging_diagnostics/`).

### 1.2 What this file is NOT

- ❌ **NOT** Python code (file MUST NOT be runnable; sketches use indented blocks for shape only).
- ❌ **NOT** test code.
- ❌ **NOT** endpoint route implementation (Communication owns routes per architecture §25).
- ❌ **NOT** logger / Redactor / Sentry / metrics implementation.
- ❌ **NOT** modification of `current/` reports.
- ❌ **NOT** modification of any other approved `future/` file.
- ❌ **NOT** modification of the approved architecture file.
- ❌ **NOT** decision rewriting — every choice cites the approved architecture section.
- ❌ **NOT** new ownership boundary creation (architecture §6 ownership matrix is authoritative).
- ❌ **NOT** Lifecycle boot ordering decisions (Lifecycle/future owns; Logging declares hooks).
- ❌ **NOT** Communication HTTP routing / SSE transport / auth implementation.
- ❌ **NOT** Database audit row schema.
- ❌ **NOT** new observability concerns beyond the architecture.

### 1.3 Single file scope

This is **one file** that lives at:
```
layers/08_logging_and_diagnostics/future/01_logging_diagnostics_implementation_blueprint.md
```

It MUST NOT modify:
- Any file under `current/`.
- Any other file under `future/` except this one.
- Any source file under `Code/modules/`, `Code/utils/`, `Code/server/`, `Code/ui/`, `Code/scripts/`, `Code/main.py`, etc.
- Any governance file.

### 1.4 Audience

- Logging implementation engineers who will write the new `logging_diagnostics/` package.
- Reviewers verifying Logging work stays inside the architecture.
- Cross-layer reviewers (Database, Configuration, Communication, Services & Jobs, BL, UI, Lifecycle) verifying their layers consume the Logging contracts correctly.

### 1.5 Relationship to approved layer futures

This blueprint **consumes** the following approved future contracts and MUST NOT redefine them:

| Approved future | Consumed by this blueprint as |
|-----------------|-------------------------------|
| `00_FUTURE_OWNERSHIP_MANIFEST.md` | Source of truth for §4.1 audit split, §4.7 change_log, §4.13 diag/metrics/health split, §4.14 DR drill, §4.15 DIAG-HTTPS, §5 cross-layer invariants, §6 anti-patterns, §8 marker conventions |
| `00_FUTURE_ARCHITECTURE_RULES.md` | Forbidden direct calls + Single-Owner Rule + Closed by Default + 5 mandatory sections + Globals/Comment-only rule |
| `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md` | EventPublisher / EventSubscriber / EventInstance / main-thread marshaller (§5–§7) + Reliability primitive (§11–§17) + CancelToken / ProgressCallback (§22) |
| `02_database/future/00 + 01` | typed DTOs only; audit storage owner; change_log owner; diagnostic snapshots via approved read-only contracts; backup / DR drill executor candidate |
| `06_configuration_and_identity/future/00 + 01` | Source of typed Logging / diagnostic settings; SecretProvider for token-style secrets; IdentityContext shape; never read raw `app_config` / `settings_db` / `setting_keys` / `local_settings` / `secret_store` |
| `03_business_logic/future/00 + 01` | BL is pure deterministic; Logging never calls BL |
| `05_services_and_jobs/future/00 + 01` | Application Service surface; job lifecycle events; dead-letter events; CancelToken / ProgressCallback contracts |
| `04_communication/future/00 + 01` | HTTP/SSE transport; ApiClient; SSE events; auth + token rotation; pairing; cert pinning; `/health`, `/metrics`, `/diagnostic` route exposure (Communication's responsibility) |
| `01_ui/future/00 + 01` | UiServiceGateway; user-facing error display; tray icon state; banner state; locale translation |
| `08_logging_and_diagnostics/future/00_logging_diagnostics_future_architecture.md` | THIS blueprint's source of truth — every section here cites architecture sections by number |

### 1.6 Approval gate

This blueprint is a **proposal**. It MUST NOT be acted on (no code written, no files moved, no tests added) until the user explicitly approves via the chat interface. See §35 Closure.

### 1.7 Visual / observability preservation rule

**Logging behavior preservation is non-negotiable.** Every load-bearing invariant identified in architecture §3.1 + §3.3 is preserved at the contract / implementation level. The implementation team MUST NOT:
- Drop any LOG-INV / SENT-INV / DIAG-INV / METR-INV / HEALTH-INV / HOOK-INV / AUD-INV / DRD-INV invariant during migration.
- Replace fail-loud bootstrap with silent fallback.
- Replace closed-list redaction with allow-list assumptions.
- Remove the BUG-06 atomic latch on audit alert.
- Remove the F-044 atomic init_error read/write.
- Remove the SRV-04 lock-pair snapshot for change_log metrics.
- Remove the F-008 per-install salt + AST guards.

Any architectural change beyond what is in `00_logging_diagnostics_future_architecture.md` requires a **separate approval cycle** (architecture amendment) before implementation.

### 1.8 Out of scope (explicit non-goals)

- ❌ Code commits.
- ❌ Modification of `current/`, governance, or any approved future file.
- ❌ HTTP routing / SSE transport / auth implementation.
- ❌ Audit row schema decisions.
- ❌ Change_log persistence schema.
- ❌ DR drill executor placement is **NOT** an open question for this Logging blueprint — **closed by Batch 16** (Manifest §4.14): owner is **Services & Jobs / MaintenanceService** with multi-layer split (Database backup primitives + Logging reporting + Lifecycle wiring + Configuration settings). This Logging blueprint owns reporting/observability only (§24); execution lives in Services & Jobs per Manifest §4.14 + Logging blueprint §24.1 + Architecture §24. The pre-Batch-16 "open per architecture §30.4" framing is RETIRED — Logging architecture §24.1 + §31.8 + Lifecycle blueprint §32.8 propagated the closure via Batch 17. Stale "open" text in this line was a residual missed by Batch 17 and corrected by Batch 19H (BIR-MAJOR-007).
- ❌ External reporting provider final selection (open per architecture §30.1).
- ❌ Metrics backend final selection (open per architecture §30.2).
- ❌ Diagnostic bundle format final selection (open per architecture §30.3).
- ❌ Translation / i18n catalogs (UI / Configuration owns per Manifest §4.7).
- ❌ Lifecycle boot ordering.

---

## 2. Approved Architecture Inputs

This blueprint cites the architecture by section number. Reviewers MUST cross-check each citation against `00_logging_diagnostics_future_architecture.md`.

### 2.1 Authoritative architecture decisions consumed

The following architecture decisions are **load-bearing** and consumed by this blueprint without re-decision:

#### Boundary decisions
- **Logs are NOT audit** (architecture §2.1 + §2.2 + §7). Audit storage = Database. Audit alert mechanism = Logging.
- **Diagnostics are read-only** (architecture §2.3 + §12.10). Collectors MUST NOT mutate state.
- **Audit persistence belongs to Database** (architecture §7.2 + Manifest §4.1 split).
- **Change_log persistence belongs outside Logging** (architecture §8 + Manifest §4.7 + §4.13). Database owns storage; Communication owns orchestration; Logging observes.
- **Logging owns structured logging schema** (architecture §9.2).
- **Logging owns Redactor** (architecture §11).
- **Logging owns diagnostic collector registry** (architecture §12).
- **Logging owns HealthAssessor model** (architecture §13).
- **Logging owns MetricsRegistry / Renderer** (architecture §14).
- **Logging owns ExternalReporter policy** (architecture §16).
- **Logging owns retention / rotation policy** (architecture §17).
- **Logging observes Eventing / Reliability** (architecture §19 + §20).
- **Logging provides payloads for Communication endpoints** (architecture §25). Communication exposes routes.

#### Process / safety decisions
- **Redaction before any sink** (architecture §11.1 + §11.2).
- **No secrets in logs / diagnostics** (architecture §11.3 + §11.13 + §16.5).
- **Side-effect-free imports** (architecture §9.10 + LOG-INV-09 / F-008).
- **Fail-loud bootstrap** (architecture §9.11 + LOG-INV-03 / F-002 / F-003).
- **At-least-one-observable sink** (architecture §9.10 + LOG-INV-04).
- **No module-level globals as authoritative state** (architecture §9.12 + Architecture Rules §7.1).
- **No `globals()['...'] = True` mutation** (architecture §3.2.4 + §9.16 + §29).
- **Fail-closed external reporting** (architecture §16.13). Disabled if Redactor unavailable.

#### Topology decisions
- **Server / client / standalone observability** (architecture §18). Same Logging code path; per-role configuration only.
- **Cross-process correlation via correlation_id** (architecture §10 + §18.4).
- **ContextVars allowed only at boundary middleware + Logging correlation adapter** (architecture §10.4 + Communication §11.10 corrected).

#### Observability decisions
- **Structured log schema closed-list standard fields** (architecture §9.2).
- **`event_name` taxonomy registry** (architecture §9.3).
- **JSONL machine-readable + optional human console** (architecture §9.1 + §9.4).
- **6 correlation ID types** (architecture §10.1).
- **Diagnostic snapshot + bundle schema** (architecture §12.5 + §12.6).
- **Health 5-state taxonomy** (architecture §13.1).
- **Per-component HealthCheck Protocol** (architecture §13.3).
- **Closed metric registry** (architecture §14.3).
- **Closed label policy** (architecture §14.4 + §14.5).
- **OpenMetrics text rendering** (architecture §14.7).
- **Two-stage excepthook** (architecture §15.1 + §15.6).
- **Closed security event taxonomy** (architecture §23.1).
- **`LOG-NN` marker namespace** (architecture §27.1).

### 2.2 Authoritative cross-layer references

| Cross-layer | Used in blueprint § |
|-------------|---------------------|
| Cross-Cutting Primitives §5 (EventPublisher / EventSubscriber Protocol) | §6 (sink subscriber wiring), §19 (event observer) |
| Cross-Cutting Primitives §5.5 (main-thread marshaller) | §8 (logger), §19 (subscriber dispatch) |
| Cross-Cutting Primitives §5.11 (event_id + idempotency) | §19.6 |
| Cross-Cutting Primitives §5.17 (destroyed-widget guard) | §19.5 (subscriber failure isolation) |
| Cross-Cutting Primitives §11–§17 (Reliability primitive event surface) | §20 |
| Cross-Cutting Primitives §22 (CancelToken / ProgressCallback) | §15 (excepthook in worker), §21 (job observer) |
| Database future (audit storage) | §17 (audit observability) |
| Database future (change_log storage) | §18 (change_log observer) |
| Database future (DiagnosticView Protocol) | §11 (database collector) |
| Configuration future §6 (ConfigStore + SecretProvider) | §5 (bootstrap config), §16 (Sentry config) |
| Configuration future §11 (IdentityContext shape) | §9 (correlation context) |
| Configuration future §16 (settings generation counter) | §11 (config collector + cache invalidation) |
| Services & Jobs future §6 (Application Services post-commit events) | §17 (audit), §19 (events), §21 (jobs) |
| Services & Jobs future §9 (NotificationDispatcher port) | §19.6 (notification events) |
| Services & Jobs future §10 (DeadLetterService) | §19.6 (dead-letter events), §11 (collector) |
| Services & Jobs future §11 (ImportApplicationService) | §22 (import diagnostics) |
| Services & Jobs future §22 (CancelToken / ProgressCallback) | §15 + §21 |
| Communication future §10 (ApiClient) | §16 (no Logging-side ApiClient) |
| Communication future §10.13 (RPC_DISABLED / RPC_ENABLED events) | §19.6 |
| Communication future §11 (auth + token rotation) | §23 (security event) |
| Communication future §11.5 (cert pinning) | §23 |
| Communication future §11.10 (IdentityContext explicit; ContextVar discipline) | §9.4 |
| Communication future §14 (SSE) | §18.5 |
| Communication future §15 (full_resync) | §19.6 |
| Communication future §17 (file upload / download) | §22 |
| Communication future §19 (EventStreamClient) | §18.4 |
| Communication future §20.1 (error mapping) | §15.4 + §26 |
| Communication future §22 (pairing) | §23 |
| Communication future §27.6 (ContextVar discipline) | §9.4 |
| UI future §6 (topology) | §18 (per-role observability) |
| UI future §7 (UiServiceGateway) | §25.5 (UI consumes diagnostic via Gateway) |
| UI future §16 (Settings UI consuming SettingsView) | §11 (config collector exposes non-secret subset) |
| UI future §17 (HistoryWindow consuming HistoryListResult) | (Database concern; Logging-irrelevant beyond observability) |
| UI future §19 (Error display + ErrorDisplay envelope) | §15.4 + §26 |
| UI future §29 (static / CI) | §28 |

### 2.3 Cross-reference discipline

- Every per-component blueprint subsection cites at least one architecture section AND one cross-layer future section where applicable.
- If a citation is missing, the section is incomplete and CANNOT pass review.
- If a citation contradicts the cited file, this blueprint is wrong (citations are not paraphrases — read the source).

### 2.4 Manifest decisions consumed

| Manifest § | Used in blueprint § |
|------------|---------------------|
| §4.1 audit / AUDIT_LOG_FAILURE | §17 |
| §4.7 i18n / theme alignment | §11 (config collector exposes locale token) |
| §4.13 diag/metrics/health endpoints split | §13, §14, §25 |
| §4.14 dr_drill ownership = Services & Jobs / MaintenanceService (confirmed Batch 16) | §24 (Logging reporting role); execution lives in Services & Jobs |
| §4.15 DIAG-HTTPS tracer | §24.10 |
| §5 cross-layer invariants (audit, PII redaction, atomic import, change_log, eventing) | §10 (redactor), §17 (audit), §18 (change_log) |
| §6 anti-patterns | §31 (forbidden patterns) |
| §8 marker conventions | §27 |

---

## 3. Implementation Principles

> **Per Architecture Rules §4 (5 mandatory sections per layer/future) + architecture §3.5:** every implementation step must satisfy the principles below. CI rules in §28 enforce them.

### 3.1 Side-effect-free imports

- `import logging_diagnostics.<anything>` MUST NOT create files, directories, network sockets, ContextVars, or external SDK clients.
- `mkdir LOGS_DIR` happens inside `LoggingBootstrap.start()` — never at module load (preserves LOG-INV-09 / F-008).
- AST guard tests check the import-time side effect surface.

**Solves**: F-008 logger mkdir bug + Sentry init at module load.
**Preserves**: LOG-INV-09 + SENT-INV-01.
**Anti-pattern avoided**: side-effect-on-import.
**Risk introduced**: minor — tests must verify each module's import-time behavior.
**Acceptance test**: `tests/static/logging/test_no_import_side_effects.py` — every `logging_diagnostics.*` module imported in a sandbox; no file system / network / global state changes.

### 3.2 Fail-loud bootstrap

- `LoggingBootstrap.start()` raises typed `LoggingSetupError` (NOT `OSError`) on:
  - Logs directory cannot be created.
  - No usable handler attached after init.
- Lifecycle catches; invokes OS-native fatal handler → exit.

**Solves**: F-002 / F-003 silent process death in frozen `console=False`.
**Preserves**: LOG-INV-03 + LOG-INV-11.
**Anti-pattern avoided**: silent boot failure.
**Risk introduced**: misconfigured environments fail at boot — desired behavior.
**Acceptance test**: integration test simulates LOGS_DIR unavailable → `LoggingSetupError` raised; integration test simulates no handler attached → `LoggingSetupError`.

### 3.3 At-least-one-observable sink

- After `start()` returns, at least one usable file or stream sink is attached.
- Sentinel verification at end of init (preserves MAIN-12 invariant).

**Solves**: silent loss of logs.
**Preserves**: LOG-INV-04.
**Acceptance test**: `setup_logging` fails if all sinks fail to construct.

### 3.4 No audit writes

- Logging code MUST NOT call `history_db.log(...)`, `history_log` SQL writes, or any audit row creation API.
- AST + grep guards.

**Solves**: V-LCH-04 boundary violation (history_db audit alert mixed in Database file).
**Preserves**: Manifest §4.1 split.
**Anti-pattern avoided**: shared ownership of audit persistence.
**Acceptance test**: static check `grep -r "history_db" logging_diagnostics/` returns empty.

### 3.5 No change_log writes

- Logging code MUST NOT call `record_change(...)` or write `change_log` rows.
- AST + grep guards.

**Solves**: V-LCH-NN potential drift.
**Preserves**: Manifest §4.7 + §4.13.
**Acceptance test**: static check returns zero `record_change(` / `_change_log` references.

### 3.6 No raw SQL in Logging

- Logging code MUST NOT contain raw SQL strings (`SELECT|INSERT|UPDATE|DELETE|CREATE|DROP`).
- Exception: approved read-only diagnostic query contracts owned by Database future and consumed via typed views (e.g., `DatabaseDiagnosticView`).

**Preserves**: Manifest §6 anti-pattern row "direct SQL outside repositories".
**Acceptance test**: regex grep on Logging files; allowed-list of typed view consumers documented.

### 3.7 No HTTP route definitions

- Logging code MUST NOT contain `@app.get(...)`, `@app.post(...)`, `@router.get(...)`, FastAPI / Flask / aiohttp route decorators.

**Solves**: V-LCH-01..03 boundary violations (`/health`, `/metrics`, `/diagnostic` inside `rpc_app.py`).
**Preserves**: Manifest §4.13 split.
**Acceptance test**: AST parse of Logging files — zero route decorators.

### 3.8 No UI rendering

- Logging code MUST NOT import PyQt6, QtWidgets, QMessageBox, QDialog, tray, or any UI widget module.
- Exception: NONE — Logging is server-headless-capable.

**Solves**: server crash on missing UI deps.
**Preserves**: architecture §18.9 server headless guarantee.
**Acceptance test**: static check `grep -r "from PyQt6" logging_diagnostics/` returns empty.

### 3.9 No business decisions

- Logging code MUST NOT call BL (`business_logic.X(...)`).
- Logging code MUST NOT classify domain state, decide notifications, validate imports, parse domain dates.
- Logging records BL outcomes via subscribed events only.

**Preserves**: architecture §5.1 + Architecture Rules §2.1.
**Acceptance test**: static check on imports.

### 3.10 No raw config / secret reads

- Logging code MUST NOT import `from utils import app_config / settings_db / setting_keys / local_settings / secret_store`.
- Logging code MUST NOT call `os.environ.get(...)` directly (except in approved adapters consuming Configuration's typed env-source contract).
- All config consumed via typed Configuration views; all secrets via SecretProvider.

**Solves**: V-IMP-05 + V-IMP-06.
**Preserves**: architecture §5.10 + Configuration future §6.
**Acceptance test**: AST guard on imports + `os.environ.get` calls.

### 3.11 No unredacted logs

- Every sink write passes through Redactor.
- Static-check: each sink registration verifies Redactor is wired in front.
- No conditional skip.

**Preserves**: architecture §11.1 + §11.13.
**Acceptance test**: integration test inserts synthetic secret into log call → no leak in any sink.

### 3.12 No raw exception leakage to UI

- Logging excepthook records redacted technical detail.
- Communication maps to typed wire error envelope (per §15.4 + §26).
- UI receives `error.code` + `error.message` (locale-translated) + `error.diagnostic_id`.
- UI never receives raw `traceback`.

**Preserves**: architecture §15.9 + §26.4.
**Acceptance test**: integration test verifies wire error envelope contains no `traceback` field in production builds.

### 3.13 No direct Sentry send before redaction

- `SentryAdapter.capture(...)` invokes Redactor in `before_send`.
- AST guard: `before_send` parameter present + points at Redactor wrapper.

**Preserves**: architecture §16.5 + SENT-INV-02.
**Acceptance test**: mock Sentry transport receives only redacted payloads.

### 3.14 No diagnostic mutation

- Every collector wrapped in read-only contract.
- Collector contract test: pre/post state byte-equal.

**Preserves**: architecture §12.10 + DIAG-INV-05.
**Acceptance test**: snapshot before / after `collect()` is byte-equal.

### 3.15 No high-cardinality / PII metrics labels

- Label values restricted to closed list per metric (§14 architecture).
- AST + lint check: label values resolved to closed-list constants.

**Preserves**: architecture §14.4 + §14.5.
**Acceptance test**: synthetic high-cardinality value rejected at registration.

### 3.16 Every structured log has `schema_version`

- `LogRecord.schema_version` field always populated.
- Version 1 for first impl.

**Preserves**: architecture §9.8.
**Acceptance test**: schema validator on synthetic log lines.

### 3.17 Every user-visible error has `diagnostic_id`

- Excepthook + typed-error path always assign `diagnostic_id`.
- Wire error envelope always carries it.

**Preserves**: architecture §26.5.
**Acceptance test**: integration test verifies `diagnostic_id` appears in both server log and UI error envelope.

### 3.18 Every collector has timeout

- `DiagnosticCollector.timeout_seconds: float` field mandatory.
- Aggregator enforces; collector exceeding timeout → `status='timeout'`.

**Preserves**: architecture §12.9.
**Acceptance test**: synthetic slow collector returns `status='timeout'`.

### 3.19 Every external report is opt-in and redacted

- `ExternalReporter.enabled` checked before any send.
- Redactor invoked in `before_send`.

**Preserves**: architecture §16.2 + SENT-INV-01.
**Acceptance test**: opt-in disabled → `capture` is no-op.

### 3.20 Acceptance for implementation principles

- [ ] Every principle §3.1–§3.19 mapped to a CI rule (§28) and at least one acceptance test (§29).
- [ ] CI fails build on any principle violation.
- [ ] Risk introduced + acceptance test documented per principle.

---

## 4. Future Package / Module Layout

> **Cross-references**: architecture §3.5 (preservation summary) + §4 (Future Responsibility) + §31.11 (no new layer / folder). Architecture Rules §2.3 (Logging is cross-cutting, used by all).

### 4.1 Top-level package tree (target shape)

> **This tree is the target source-code package shape. It is not under `layers/`. The `layers/` directory remains documentation / planning only.**

```
Code/logging_diagnostics/                # New top-level package (sibling to modules/, server/, ui/, utils/)
├── __init__.py                               # Public exports only — Logger, LoggingBootstrap, ExternalReporter, etc.
├── bootstrap/
│   ├── __init__.py
│   ├── logging_bootstrap.py                  # LoggingBootstrap.start()/.stop() (per arch §9.10 + §9.11)
│   ├── excepthook_installer.py               # Two-stage excepthook installer (per arch §15.1 + §15.6)
│   ├── shutdown_hooks.py                     # Sink flush + external reporter close on shutdown
│   ├── init_state.py                         # InitState adapter (atomic init_error per F-044 / arch §13.7)
│   └── fatal_handler.py                      # OS-native fatal handler dispatch (delegates to Lifecycle's OS adapter)
├── logging/
│   ├── __init__.py
│   ├── logger_protocol.py                    # Logger Protocol (thin wrapper over Python logging.Logger)
│   ├── structured_logger.py                  # StructuredAdapter producing canonical LogRecord
│   ├── log_record.py                         # LogRecord dataclass (frozen) — closed-list standard fields per arch §9.2
│   ├── log_levels.py                         # Level taxonomy + escalation rules per arch §9.6
│   ├── logger_factory.py                     # Logger factory + module-name → component-name mapping
│   ├── context_adapter.py                    # Reads ContextVars only at this boundary; populates record from CorrelationContext
│   └── event_name_registry.py                # Closed event_name taxonomy per arch §9.3
├── sinks/
│   ├── __init__.py
│   ├── sink_protocol.py                      # Sink Protocol — write()/flush()/close()
│   ├── jsonl_file_sink.py                    # JSONL machine-readable sink (app_jsonl, rpc_jsonl)
│   ├── human_console_sink.py                 # Optional stderr human-readable sink
│   ├── rpc_channel_sink.py                   # RPC-channel logger config (propagate=False per LOG-INV-06 / R2-6)
│   ├── rotating_file_policy.py               # _RetryRotatingFileHandler (LOG-01 + Snake.md 7.17)
│   ├── sink_registry.py                      # Sink registry — closed list per arch §17.1
│   ├── retention_cleaner.py                  # Retention deletion task per arch §17.6
│   └── legacy_text_sink.py                   # Transitional `app.log` adapter for migration; retired per §30.11
├── redaction/
│   ├── __init__.py
│   ├── redactor.py                           # Redactor.redact(value) + redact_text(s) public surface (DIAG-INV-03)
│   ├── secret_patterns.py                    # _SENSITIVE_KEYS closed list (21 keys + extensions per arch §11.3)
│   ├── path_redactor.py                      # Path token map + longest-first/case-insensitive/idempotent (DIAG-INV-02)
│   ├── traceback_redactor.py                 # Frame-locals scrub + paths + secret keys (Snake.md 7.14 + MAIN-13)
│   ├── free_text_scrubber.py                 # 256-char regex bound (SENT-INV-09)
│   ├── sentry_scrubber.py                    # _scrub_event_core (6 layers) + defensive _scrub_event wrapper (SENT-INV-04)
│   └── ast_guards.py                         # Runtime-callable AST audit checks (closed-list literal audit)
├── correlation/
│   ├── __init__.py
│   ├── correlation_context.py                # CorrelationContext dataclass + propagation contract
│   ├── correlation_ids.py                    # ID type definitions: request_id / correlation_id / event_id / job_id / import_session_id
│   ├── diagnostic_id.py                      # DiagnosticIdGenerator (UUID4 → 8-16 hex)
│   └── context_var_adapter.py                # Boundary-only ContextVar reads (per arch §10.4)
├── diagnostics/
│   ├── __init__.py
│   ├── collector_protocol.py                 # DiagnosticCollector Protocol + CollectorResult dataclass
│   ├── collector_registry.py                 # CollectorRegistry — register/unregister/collect_all
│   ├── diagnostic_snapshot.py                # DiagnosticSnapshot dataclass per arch §12.5
│   ├── diagnostic_bundle.py                  # DiagnosticBundle dataclass + serializer (JSON for first impl)
│   ├── diagnostic_gateway.py                 # InProcessDiagnosticGateway + RemoteDiagnosticGateway (per arch §12.7)
│   └── collectors/
│       ├── runtime_collector.py
│       ├── config_summary_collector.py       # Consumes Configuration ConfigStoreView
│       ├── database_collector.py             # Consumes Database DatabaseDiagnosticView
│       ├── communication_collector.py        # Consumes Communication CommunicationStatusView
│       ├── jobs_collector.py                 # Consumes Services JobsStatusView
│       ├── eventing_collector.py             # Consumes Cross-Cutting EventingStatusView
│       ├── ui_collector.py                   # Client-only; consumes UI UiStatusView
│       ├── logging_collector.py              # Self-collector: sink sizes, rotation failures, recent errors
│       ├── circuit_breaker_collector.py      # Consumes Reliability CircuitBreakerSnapshotView
│       ├── dead_letter_collector.py          # Consumes Services DeadLetterStatusView
│       ├── backup_collector.py               # Consumes Database / MaintenanceService BackupStatusView
│       └── dr_drill_collector.py             # Consumes drill-result events (per arch §24.9)
├── health/
│   ├── __init__.py
│   ├── health_check_protocol.py              # HealthCheck Protocol + ComponentHealth dataclass
│   ├── health_assessor.py                    # HealthAssessor.assess() aggregator
│   ├── readiness.py                          # Readiness subset (per arch §13.2)
│   ├── liveness.py                           # Liveness check
│   ├── status_taxonomy.py                    # 5-state enum: OK / DEGRADED / UNHEALTHY / STARTING / STOPPING
│   └── component_registrations.py            # Per-role component registration helpers
├── metrics/
│   ├── __init__.py
│   ├── metric_descriptor.py                  # MetricDescriptor dataclass
│   ├── metric_registry.py                    # Closed metric registry per arch §14.3
│   ├── metric_types.py                       # Counter / Gauge / Histogram base types
│   ├── snapshot_consumer.py                  # Calls source-layer snapshot Protocols (e.g., ChangeLogSnapshot — preserves SRV-04)
│   ├── label_validator.py                    # Closed-list label policy enforcement
│   └── openmetrics_renderer.py               # OpenMetrics text rendering per arch §14.7
├── external/
│   ├── __init__.py
│   ├── external_reporter_protocol.py         # ExternalReporter Protocol per arch §16.3
│   ├── sentry_adapter.py                     # First concrete; preserves SENT-INV-01..10
│   ├── sentry_init_outcome.py                # 10-state outcome machine (preserves SENT-INV-10)
│   ├── user_hash.py                          # Per-install salt + sha256 (SENT-INV-05 + F-008)
│   └── external_reporting_policy.py          # Opt-in + redaction guarantee + fail-closed
├── observability/
│   ├── __init__.py
│   ├── event_subscriber_registry.py          # Closed-list operational event subscribers per arch §19.6
│   ├── audit_failure_subscriber.py           # BUG-06 atomic latch + H-06 reset + F-07 streak
│   ├── change_log_subscriber.py              # Stream-health observer + F-13 invariant warnings
│   ├── reliability_observer.py               # Retry / circuit breaker / timeout subscribers per arch §20.2
│   ├── job_observer.py                       # Job lifecycle subscribers per arch §21.1
│   ├── import_export_observer.py             # Import / export session subscribers per arch §22
│   ├── security_event_logger.py              # Closed taxonomy per arch §23.1
│   ├── dr_observer.py                        # DR drill result observer per arch §24
│   └── communication_observer.py             # connection_lost / connection_restored / cert.mismatch / token.rotated
├── markers/
│   ├── __init__.py
│   ├── marker_registry.py                    # LOG-NN namespace registry per arch §27
│   └── marker_policy.py                      # Deprecation + cross-layer citation rules
├── endpoints_payloads/
│   ├── __init__.py
│   ├── health_payload_builder.py             # Invoked by Communication's /health route handler
│   ├── readiness_payload_builder.py
│   ├── metrics_payload_builder.py            # Invoked by Communication's /metrics route handler
│   ├── diagnostic_payload_builder.py         # Invoked by Communication's /diagnostic route handler
│   └── diagnostic_bundle_builder.py          # Invoked by Communication's /diagnostic/bundle route handler
└── compatibility/                            # Migration-only; removal-gate enforced (per §30 sequencing)
    ├── __init__.py
    ├── legacy_logger_bridge.py               # Bridges existing utils.logger callers to new bootstrap
    ├── legacy_diagnostic_bridge.py           # Bridges utils.diagnostic.fetch / redact_text to new gateway
    ├── legacy_sentry_bridge.py               # Bridges utils.sentry_setup to new SentryAdapter
    └── legacy_marker_audit.py                # AST-checks legacy marker IDs migrated to LOG-NN namespace
```

### 4.2 Per-package responsibility + allowed/forbidden imports

| Package | Responsibility | Allowed imports | Forbidden imports |
|---------|----------------|------------------|---------------------|
| `bootstrap/` | Lifecycle entry points + InitState + fatal handler | `logging`, `os`, `sys`, internal Logging packages | UI / Communication routes / BL / Repositories / `utils.app_config` |
| `logging/` | Structured Logger + LogRecord + adapters | `logging`, internal `redaction/` + `correlation/` | UI, BL, Repositories, ApiClient, `os.environ.get` |
| `sinks/` | Sink Protocol + concrete sinks + rotation | `logging.handlers`, `pathlib`, internal `redaction/` | Repositories, ApiClient, UI, BL |
| `redaction/` | Redactor + secret patterns + scrubbers | `re`, `hashlib`, `secrets` (for AST-guard nonce), internal `correlation/` (read CorrelationContext if needed for scrub) | UI, BL, Repositories, raw config |
| `correlation/` | Correlation IDs + ContextVar boundary adapter | `contextvars`, `uuid`, `secrets` | UI, BL, Repositories — pure ID generation only |
| `diagnostics/` | Collector registry + snapshot/bundle assembly | internal `redaction/`, typed views from other layers (Database / Communication / Configuration / Services / UI / Reliability) | Mutating Repository methods, `event_bus.publish`, raw SQL, `cursor.execute('INSERT|UPDATE|DELETE|...')` |
| `health/` | HealthAssessor + component checks | typed views from other layers | Route definitions, mutating APIs |
| `metrics/` | MetricRegistry + snapshot consumer + renderer | typed snapshot Protocols from source layers | Internal locks of source layers (Communication etc.) — must use snapshot Protocol |
| `external/` | ExternalReporter Protocol + SentryAdapter | `sentry_sdk` (or future provider), Configuration SecretProvider | Direct disk writes for events (SDK owns transport) |
| `observability/` | Event subscribers + closed-list observers | `events.EventSubscriber` (Cross-Cutting Eventing), Reliability event types | `event_bus.publish`, mutating Repository, scheduler control |
| `markers/` | Marker registry + cross-layer citation policy | nothing (pure data) | code execution mutating other layers |
| `endpoints_payloads/` | Payload builders consumed by Communication routes | internal Logging packages | `@app.get`, `@router.get`, FastAPI / Flask / aiohttp imports — Communication owns routes |
| `compatibility/` | Migration shims; removal-gate enforced | existing legacy code paths | NEW production code paths (compat is migration-only) |

### 4.3 Naming conventions

- **Protocols** (in `*_protocol.py`): suffixed `Protocol` (e.g., `Logger`, `Sink`, `DiagnosticCollector`, `HealthCheck`, `ExternalReporter`).
- **Concrete adapters**: descriptive name (e.g., `JsonlFileSink`, `SentryAdapter`, `OpenMetricsRenderer`).
- **Dataclasses (frozen)**: descriptive name (e.g., `LogRecord`, `CollectorResult`, `ComponentHealth`, `MetricDescriptor`, `DiagnosticSnapshot`, `DiagnosticBundle`).
- **Registries**: suffix `Registry` (e.g., `MetricRegistry`, `CollectorRegistry`, `EventNameRegistry`, `MarkerRegistry`).
- **Subscribers**: suffix `Subscriber` (e.g., `AuditFailureSubscriber`, `ReliabilityObserver`, `JobObserver`).
- **Builders**: suffix `Builder` (e.g., `HealthPayloadBuilder`, `DiagnosticBundleBuilder`).

### 4.4 File size discipline

Per Architecture Rules + spec:
- Per-file warning: > 500 lines.
- Per-file failure: > 800 lines.
- Forces decomposition (replaces current monoliths in `main.py`, `utils/logger.py`, `rpc_app.py` sections).

### 4.5 No new top-level layer beyond `08_logging_and_diagnostics/`

Per architecture §31.11 + §3.7. The package `Code/logging_diagnostics/` corresponds to `layers/08_logging_and_diagnostics/...`. The actual import path during implementation may be `from logging_diagnostics import ...` — naming choice deferred to coding step but boundary must be inside layer 8.

### 4.6 No `ui/` / `services/` / `database/` / `communication/` subpackages

Logging-internal packages reflect Logging concerns only. Cross-layer concerns are via injected typed views, never re-implemented.

### 4.7 Migration root rule (target tree vs. migration root)

> **Mandatory clarification**: §4.1 describes the **target final package shape** after migration completes.
>
> **During migration**, all NEW code lands under `Code/logging_diagnostics/<package>/` mirroring §4.1. Existing legacy modules (`utils/logger.py`, `utils/sentry_setup.py`, `utils/diagnostic.py`, `scripts/dr_drill.py`, `scripts/audit_temporary_diagnostics.py`, plus the `_build_*` functions in `rpc_app.py`, plus the `_global_excepthook` / `_maybe_initialize_sentry` in `main.py`, plus the audit alert mechanism in `history_db.py`) remain operational and are wrapped by `compatibility/` shims until per-step migration retires them per §30.
>
> **There is no contradiction** between the target tree (§4.1) and the migration root: §4.1 is the destination; §4.7 is the rule for getting there.

### 4.8 Compatibility shim removal gate

Per architecture §3.5 + Communication §11.2:
- `compatibility/legacy_logger_bridge.py` retires when all consumers move to `logging_diagnostics.logging.LoggerFactory`.
- `compatibility/legacy_diagnostic_bridge.py` retires when all consumers move to `logging_diagnostics.diagnostics.DiagnosticGateway`.
- `compatibility/legacy_sentry_bridge.py` retires when `main.py` invokes `LoggingBootstrap.start()` only.
- `compatibility/legacy_marker_audit.py` retires when marker registry consolidation completes.
- Removal-gate verification: see §28 Static / CI Enforcement.

### 4.9 Forbidden in module layout

- ❌ A new top-level layer outside `08_logging_and_diagnostics/`.
- ❌ A `logging_diagnostics/ui/` or `logging_diagnostics/services/` folder.
- ❌ A `logging_diagnostics/communication/` folder (Communication owns transport).
- ❌ A `logging_diagnostics/eventing/` folder (Cross-Cutting Primitives owns).
- ❌ A `logging_diagnostics/reliability/` folder (Cross-Cutting Primitives owns).
- ❌ Sub-packages that import `from PyQt6` (Logging is server-headless-capable).
- ❌ Sub-packages that import Repository / ApiClient / route definitions.
- ❌ Inline custom collectors / sinks scattered outside the registries.

### 4.10 Acceptance for module layout

- [ ] Target tree (§4.1) committed as part of this blueprint approval (no source code yet — just the tree).
- [ ] Static check: `logging_diagnostics/` files have zero `from PyQt6` imports.
- [ ] Static check: `logging_diagnostics/` files have zero Repository / ApiClient / `from server import rpc_app` imports.
- [ ] Static check: zero `@app.get` / `@router.get` / route decorators in any `logging_diagnostics/` file.
- [ ] Static check: zero raw SQL strings in `logging_diagnostics/` (except documented read-only diagnostic view consumers).
- [ ] Static check: every file ≤ 500 lines (warning) / ≤ 800 lines (failure) per architecture §29.2.
- [ ] Static check: zero new top-level packages outside `logging_diagnostics/`.
- [ ] Static check: `compatibility/` exists only with removal-gate annotation.

---

## 5. Bootstrap Blueprint

> **Cross-references**: architecture §9.10 (idempotency / thread-safety / side-effect-free import) + §9.11 (fail-loud) + §15.6 (excepthook) + §17.4 (lifecycle ordering). Preserves LOG-INV-01..04 + LOG-INV-09 + LOG-INV-11 + Snake.md 7.18 + F-002/F-003 + F-008 + MAIN-12.

### 5.1 LoggingBootstrap responsibilities

`LoggingBootstrap` is the **single entry / exit point** for the Logging layer. Lifecycle composition root invokes:
- `LoggingBootstrap.start(config)` — at the very first boot step, before any other layer logs.
- `LoggingBootstrap.stop(timeout)` — at the very last shutdown step, after all layers stop.

Responsibilities:
1. Create LOGS_DIR (mkdir; raises `LoggingSetupError` on failure).
2. Construct the Redactor instance.
3. Construct the LogRecord serializers (JSONL + human-readable).
4. Construct each registered Sink per Configuration (`app_jsonl`, `rpc_jsonl`, `console_human` if stderr attached).
5. Attach handlers to root logger + RPC channel logger.
6. Set logger levels per Configuration default + per-layer overrides.
7. Silence known noisy third-party loggers (PIL, urllib3) per LOG-INV-08.
8. Verify "at-least-one-observable-sink" invariant (LOG-INV-04).
9. Set the bootstrap's `_initialized` private state (NO `globals()[...]` mutation).
10. Construct + return references (or registers via DI) for: ExcepthookInstaller, ExternalReporter (SentryAdapter), HealthAssessor, MetricRegistry, CollectorRegistry, EventSubscriberRegistry, MarkerRegistry, InitState.

### 5.2 LoggingBootstrap shape (conceptual)

```
class LoggingBootstrap:
    """
    Single entry / exit point for the Logging layer.

    Idempotent: safe to call start() / stop() multiple times.
    Thread-safe: internal lock wraps full init.
    Side-effect-free at import: nothing happens until start() is called.
    Fail-loud: raises LoggingSetupError on any setup failure.
    """

    def __init__(self):
        self._lock: threading.Lock = threading.Lock()
        self._initialized: bool = False
        self._stopped: bool = False
        self._sink_registry: SinkRegistry | None = None
        self._redactor: Redactor | None = None
        self._external_reporter: ExternalReporter | None = None
        # ... other component refs

    def start(self, config: LoggingBootstrapConfig) -> LoggingBootstrapResult:
        with self._lock:
            if self._initialized:
                # Idempotent no-op (preserves LOG-INV-01).
                return LoggingBootstrapResult.already_initialized()
            try:
                # Step 1: redactor
                self._redactor = Redactor(...)
                # Step 2: ensure logs dir (raises LoggingSetupError if fails — preserves F-008 / F-002)
                self._ensure_logs_dir(config.logs_dir)
                # Step 3: sinks
                self._sink_registry = SinkRegistry()
                self._construct_sinks(config)
                # Step 4: attach to loggers
                self._attach_handlers(config)
                # Step 5: silence noise
                self._silence_third_party_loggers(config)
                # Step 6: verify at-least-one-observable (LOG-INV-04)
                self._verify_observable_sinks()
                # Step 7: init state (atomic init_error per F-044)
                self._init_state = InitState()
                # Step 8: marker registry
                self._marker_registry = MarkerRegistry.load_default()
                # Step 9: external reporter (gated by config + Redactor presence per fail-closed)
                self._external_reporter = self._construct_external_reporter(config)
                # Step 10: health assessor + metrics + collectors (registries; components registered later by other layers)
                self._health_assessor = HealthAssessor(init_state=self._init_state)
                self._metric_registry = MetricRegistry()
                self._collector_registry = CollectorRegistry()
                self._event_subscriber_registry = EventSubscriberRegistry(redactor=self._redactor, ...)
                # Step 11: excepthook (two-stage; main stage installed here)
                self._excepthook_installer = ExcepthookInstaller(
                    redactor=self._redactor,
                    structured_logger=...,
                    external_reporter=self._external_reporter,
                )
                self._excepthook_installer.install_main_stage()
                # Step 12: latch sentinel (LOG-INV-05 / MAIN-12)
                self._initialized = True
                return LoggingBootstrapResult.ok(...)
            except LoggingSetupError:
                raise  # Lifecycle catches; OS fatal handler dispatches
            except Exception as e:
                # Wrap unexpected as LoggingSetupError (LOG-INV-11 — NOT OSError)
                raise LoggingSetupError(kind='unexpected', cause=e) from e

    def stop(self, timeout_seconds: float = 5.0) -> None:
        with self._lock:
            if self._stopped:
                return
            try:
                # Order: external reporter flush → sinks flush → close
                if self._external_reporter is not None:
                    self._external_reporter.flush(timeout_seconds=timeout_seconds)
                    self._external_reporter.close()
                if self._sink_registry is not None:
                    self._sink_registry.flush_all(timeout_seconds=timeout_seconds)
                    self._sink_registry.close_all()
                self._excepthook_installer.uninstall()  # restore prior excepthook
            finally:
                self._stopped = True
```

### 5.3 Idempotency + thread-safety (preserves LOG-INV-01 / LOG-INV-02 / Snake.md 7.18)

- `_lock` wraps the full `start()` body.
- `_initialized` sentinel set at the END of init only (preserves MAIN-12).
- Concurrent `start()` calls: second observer enters lock after first completes; sees `_initialized=True`; returns `already_initialized()` no-op.
- `stop()` similarly latched via `_stopped`.

### 5.4 Side-effect-free import (preserves LOG-INV-09 / F-008)

- `import logging_diagnostics` does NOT call `start()`.
- `import logging_diagnostics.bootstrap.logging_bootstrap` constructs the class definition only — no instances.
- LOGS_DIR creation happens only inside `start()`.
- AST guard test: `tests/static/logging/test_no_import_side_effects.py` — every `logging_diagnostics.*` module imported in a sandbox; no file system / network / global state changes.

### 5.5 Fail-loud (preserves LOG-INV-03 / LOG-INV-11 / F-002 / F-003)

- `LoggingSetupError` raised on any setup failure:
  - `logs_dir`: LOGS_DIR cannot be created.
  - `no_handlers`: no usable handler attached after init.
  - `redactor`: Redactor construction fails.
  - `unexpected`: any other unhandled exception during init.
- `LoggingSetupError` is a `RuntimeError` subclass, NOT `OSError` (preserves LOG-INV-11).
- Lifecycle's composition root catches; invokes the OS-native fatal handler (typed contract delegating to platform adapter); calls `sys.exit(1)`.

### 5.6 At-least-one-observable (preserves LOG-INV-04)

`_verify_observable_sinks()` checks:
- At least one sink in `app_jsonl` / `human_console` / `legacy_text` (during migration) successfully attached.
- If all failed: `LoggingSetupError(kind='no_handlers')`.

### 5.7 Idempotency latch (preserves MAIN-12 + Snake.md 7.18)

- `_initialized` is a private attribute, NOT a module-level global.
- No `globals()['_logger_initialized'] = True` mutation.
- AST guard: zero `globals()[...]` mutations in `logging_diagnostics/`.

### 5.8 Shutdown flush

- `stop()` flushes external reporter first (preserves "Sentry forward never crashes app" — gives Sentry a chance to deliver buffered events).
- Then flushes sinks (synchronous; bounded by `timeout_seconds`).
- Then closes external reporter + sinks.
- Excepthook uninstalled (restore prior; preserves Patch 1 #23 chain semantics).

### 5.9 Lifecycle integration point

- Lifecycle composition root constructs `LoggingBootstrap` instance.
- Lifecycle calls `start(config)` as the **first** boot step.
- Lifecycle catches `LoggingSetupError` → fatal handler.
- Other layers begin emitting logs only after `start()` returns successfully.
- Lifecycle calls `stop()` as the **last** shutdown step.

### 5.10 Boot config shape

```
@dataclass(frozen=True)
class LoggingBootstrapConfig:
    role: Literal['server', 'client', 'standalone']
    logs_dir: Path                    # from Configuration; never hardcoded
    log_level_default: str            # 'INFO' / 'DEBUG' per role
    rotation_policy: RotationPolicyConfig
    retention_policy: RetentionPolicyConfig
    sentry_config: SentryAdapterConfig | None  # None → external reporter disabled
    metrics_label_validators: tuple[LabelValidator, ...]
    silenced_third_party_loggers: tuple[str, ...]  # default ('PIL', 'urllib3')
    redactor_config: RedactorConfig
    schema_version: int                # = 1
```

Configuration future provides this via typed view; Logging consumes; never reads raw `app_config.json`.

### 5.11 Forbidden in bootstrap

- ❌ `globals()[...]` mutation.
- ❌ `mkdir` at module load.
- ❌ Module-level Sentry init.
- ❌ Reading `os.environ` directly (use Configuration).
- ❌ Importing UI / Communication routes / Repositories.
- ❌ Boolean idempotency flag (current pattern); use the private `_initialized` + lock.
- ❌ Returning silently on bootstrap failure.

### 5.12 Acceptance for bootstrap

- [ ] LOG-INV-01 idempotent: 100 concurrent `start()` calls produce single set of handlers.
- [ ] LOG-INV-02 thread-safe: full init under `_lock`.
- [ ] LOG-INV-03 fail-loud: simulate LOGS_DIR unavailable → `LoggingSetupError`.
- [ ] LOG-INV-04 at-least-one-observable: simulate all sinks fail → `LoggingSetupError(kind='no_handlers')`.
- [ ] LOG-INV-09 side-effect-free import: AST guard passes; sandboxed import does nothing.
- [ ] LOG-INV-11 NOT OSError: `LoggingSetupError` is `RuntimeError` subclass.
- [ ] MAIN-12 sentinel-at-end: integration test simulates third-party `basicConfig()` populating handlers between start step 4 and step 11; init still succeeds because sentinel is private state.
- [ ] Snake.md 7.18 thread-safe: 100-thread `start()` race produces single set of handlers (no duplicates).
- [ ] F-008 mkdir at runtime only: import test passes.
- [ ] Idempotent `stop()`: second call is no-op.
- [ ] `stop()` flushes external reporter within `timeout_seconds`.

---

## 6. Sink Registry / Rotation Blueprint

> **Cross-references**: architecture §17 (sinks / storage / retention) + §3.1.1 (logger foundation strengths). Preserves LOG-INV-06 + LOG-INV-10 + R2-6 + LOG-01 + Snake.md 7.17 + Snake.md 7.18.

### 6.1 Sink Protocol

```
class Sink(Protocol):
    name: str                     # e.g., 'app_jsonl', 'rpc_jsonl', 'console_human'
    kind: Literal['file', 'stream', 'external']

    def write(self, record: LogRecord) -> None: ...
    def flush(self, timeout_seconds: float) -> bool: ...
    def close(self) -> None: ...
```

Sinks are constructed by `LoggingBootstrap` per `LoggingBootstrapConfig.rotation_policy` + `retention_policy`.

### 6.2 SinkRegistry

```
class SinkRegistry:
    """Closed-list registry of sinks (per architecture §17.1)."""

    def register(self, sink: Sink) -> None: ...
    def get(self, name: str) -> Sink | None: ...
    def all(self) -> tuple[Sink, ...]: ...
    def flush_all(self, timeout_seconds: float) -> tuple[FlushResult, ...]: ...
    def close_all(self) -> None: ...
```

Registry is closed: only sinks defined in `sinks/` package register.

### 6.3 Concrete sinks

#### 6.3.1 `JsonlFileSink`
- Writes one JSON object per line (UTF-8).
- Uses Python `logging.handlers.RotatingFileHandler`-equivalent under `RotatingFilePolicy`.
- Format: `{"timestamp":"...", "level":"INFO", ...}` per LogRecord schema.
- Default size 5 MB × 3 backups for `app_jsonl`; 50 MB × 10 for `rpc_jsonl` (preserves LOG-INV-06 / R2-6 defaults).
- Configurable via `RotationPolicyConfig`.

#### 6.3.2 `HumanConsoleSink`
- Optional sink; only attached if stderr is a TTY OR Configuration explicitly enables.
- Renders LogRecord into human-readable text (timestamp + level + logger + message + redacted exception summary).
- Used in dev / operator console.

#### 6.3.3 `RpcChannelSink` (logger config; not a separate sink type)
- Logger named `'rpc'` with `propagate=False` (preserves R2-6).
- Attaches a separate `JsonlFileSink` (`rpc_jsonl`).
- Filter: only records with `component='communication.rpc'` flow here.

#### 6.3.4 `LegacyTextSink` (transitional)
- Mimics current `app.log` text format for transitional consumers.
- Constructed only during migration; retired per §30.11.

### 6.4 Rotating file policy (preserves LOG-INV-10 + LOG-01 + Snake.md 7.17)

```
@dataclass(frozen=True)
class RotationPolicyConfig:
    max_size_bytes: int
    backup_count: int
    retry_attempts: int = 5
    retry_delay_seconds: float = 0.1
    cooldown_seconds: float = 10.0       # LOG-01 (reduced from 60 s)
    emergency_multiplier: int = 3        # LOG-01 (3× max → force rotation during cooldown)
```

`_RetryRotatingFileHandler` (concrete `Sink` adapter for files):
- On rotation attempt: try up to `retry_attempts` times with `retry_delay_seconds` between attempts (Snake.md 7.17 — Windows file lock).
- On failure after all retries: emit `tradem_logger_rotation_failures_total` metric increment + log WARNING at the structured adapter; enter cooldown.
- During cooldown: skip rotation attempts.
- Emergency override: if file size exceeds `max_size_bytes × emergency_multiplier` during cooldown, force rotation.

### 6.5 Per-role default sink locations (preserves architecture §17.3)

| Role | LOGS_DIR base | Source |
|------|---------------|--------|
| Server | Configuration `logging.logs_dir.server` (default: `BASE_DIR/logs/`) | Configuration |
| Client | Configuration `logging.logs_dir.client` (default: `LOCALAPPDATA/Trademark/logs/` — note: `Trademark` here is the **Windows app-data folder name** per the application identity, NOT the project source-root which was renamed to `Code/`. App-data folder name is preserved at runtime to maintain user-data continuity across the project rename) | Configuration |
| Standalone | Same as client | Configuration |

LOGS_DIR is resolved at runtime by Configuration; never hardcoded in Logging code.

### 6.6 RPC vs app log separation (preserves R2-6 + LOG-INV-06)

- Logger `'rpc'` has `propagate=False`.
- Records emitted via `logging.getLogger('rpc')` flow only to `rpc_jsonl`.
- Records from any other logger flow to `app_jsonl` (and console if attached).
- Filter at sink: secondary check that records' `component` field matches expected sink.

### 6.7 Retention cleaner

```
class RetentionCleaner:
    """Deletes archived rotations older than max age."""

    def __init__(self, sink_registry: SinkRegistry, retention_config: RetentionPolicyConfig):
        ...

    def run_once(self) -> RetentionResult:
        # For each file sink: list archived rotations; delete those older than max_age_days.
        # Active log file is NEVER deleted.
        ...
```

Invoked at bootstrap + periodically (e.g., once per day) by Lifecycle's scheduler hook OR by `LoggingBootstrap.start()` post-init.

### 6.8 Permission model

- Log files created with file mode `0o600` (Unix) or restricted ACL (Windows) — readable only by application user + Administrators.
- `LOGS_DIR` created with `0o700` semantics.
- Configurable for server role (operator group access) per `LoggingBootstrapConfig`.

### 6.9 Crash-safe flush

- `flush_all(timeout)` invokes each sink's `flush()` with bounded timeout.
- Bounded total time ≤ `timeout_seconds`.
- Excepthook (§15) flushes external reporter synchronously with timeout (default 5 s) before delegating to original — ensures crash details are reported.

### 6.10 Startup log rollover

- At bootstrap, write `event_name='lifecycle.boot.started'` record to mark new session.
- Optional rotate at startup (configurable; default off).

### 6.11 PyInstaller / packaging path

- LOGS_DIR resolved from Configuration at runtime — never `__file__`-relative.
- Frozen build: Configuration sets LOGS_DIR per installation context.
- Preserves F-008 fix: side-effect-free import + path resolution at runtime.

### 6.12 Forbidden in sinks / rotation

- ❌ Adding a sink outside the registry.
- ❌ Direct `RotatingFileHandler` in non-Logging code.
- ❌ Hardcoded sink paths.
- ❌ Sink retention deleting backup `.db` files (Database owns backup retention).
- ❌ Sink rotation that bypasses retry / cooldown.
- ❌ Bootstrap that creates LOGS_DIR at module import.
- ❌ Sinks without Redactor in front.

### 6.13 Acceptance for sinks / rotation

- [ ] LOG-INV-06 separation: RPC log message NOT in `app_jsonl`; only in `rpc_jsonl`.
- [ ] R2-6 propagate=False: `logger = logging.getLogger('rpc'); logger.warning(...)` does NOT appear in `app_jsonl`.
- [ ] LOG-INV-10 rotation resilience: simulate Windows file lock (5× consecutive `OSError` on rename) → rotation succeeds within retry budget.
- [ ] LOG-01 cooldown: rotation throttled at 10 s; during cooldown, file size > 3× max triggers emergency rotation.
- [ ] LOG-INV-09 side-effect-free import: import test passes.
- [ ] Retention: archived rotations older than `max_age_days` deleted; active file never deleted.
- [ ] Per-role LOGS_DIR: configuration-driven; tests cover each role default + override.
- [ ] Shutdown flush: `flush_all(timeout=5)` returns within 5 s.
- [ ] Startup record: `lifecycle.boot.started` present in `app_jsonl` at first start.

---

## 7. Structured Log Record Blueprint

> **Cross-references**: architecture §9.1 (Python `logging` foundation + JSONL adapter) + §9.2 (record schema) + §9.7 (extra field policy) + §9.8 (schema version).

### 7.1 LogRecord dataclass shape

```
@dataclass(frozen=True)
class LogRecord:
    """Canonical structured log record. Closed-list standard fields per arch §9.2."""

    schema_version: int                 # = 1
    timestamp_utc: str                  # ISO 8601 UTC w/ ms
    level: Literal['DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL']
    logger_name: str                    # Python logging.Logger.name
    component: str                      # Layer/component map (e.g., 'database.cases_repository')
    layer: Literal['ui', 'communication', 'services', 'business_logic', 'database',
                   'configuration', 'logging', 'lifecycle', 'cross_cutting']
    event_name: str | None              # Closed taxonomy per arch §9.3
    marker_id: str | None               # LOG-NN or cited marker
    message_template: str               # The lazy-format template (e.g., "import done %s")
    safe_message: str                   # Redacted formatted message
    request_id: str | None
    correlation_id: str | None
    event_id: str | None
    job_id: str | None
    import_session_id: str | None
    diagnostic_id: str | None
    user_hash: str | None               # 16-hex per arch §16.8
    scope: str | None
    process_role: Literal['server', 'client', 'standalone']
    host_id: str                        # Hostname
    process_id: int
    thread_name: str
    exception_type: str | None
    exception_message: str | None       # Redacted
    traceback: str | None               # Redacted multi-line
    safe_context: dict[str, object]     # Closed-key extras per arch §9.7 (already redacted)
    redaction_status: Literal['applied', 'not_applicable', 'fallback']  # Defense-in-depth marker
```

### 7.2 Required vs. optional fields

**Required** (every record):
- `schema_version`, `timestamp_utc`, `level`, `logger_name`, `component`, `layer`, `safe_message`, `process_role`, `host_id`, `process_id`, `thread_name`, `redaction_status`.

**Optional** (populated when context permits):
- `event_name` (preferred for INFO+ records matching taxonomy).
- `marker_id`, `request_id`, `correlation_id`, `event_id`, `job_id`, `import_session_id`, `diagnostic_id`, `user_hash`, `scope`, `exception_type`, `exception_message`, `traceback`.
- `safe_context` (closed-key dict; default `{}`).

### 7.3 Validation

- LogRecord constructed via `LogRecord(...)` factory that:
  - Validates `level` against allowed set.
  - Validates `layer` against allowed set.
  - Validates `event_name` against `EventNameRegistry` (warns if not in registry; does NOT block — migration tolerance).
  - Validates `redaction_status` set to `'applied'` after Redactor runs (defense-in-depth marker).
  - Truncates `safe_message` to a max length (e.g., 4 KB) to prevent log explosion.
- Validation failures emit ONE `WARNING` log with `event_name='logging.record.validation_failed'` (without recursion — uses an internal raw fallback path) and skip the offending record.

### 7.4 JSONL serialization

```
class JsonlSerializer:
    """Serializes LogRecord → newline-delimited JSON."""

    def serialize(self, record: LogRecord) -> bytes:
        d = self._record_to_dict(record)
        # Field order is deterministic for diff-friendliness.
        return (json.dumps(d, ensure_ascii=False, separators=(',', ':')) + '\n').encode('utf-8')
```

- UTF-8 only.
- Field absence = key omitted (NOT `null` for every absent field; `null` reserved for explicit-null fields per schema).
- `safe_context` always serialized as object (even empty `{}`).
- Strict mode: invalid JSON → fallback record with `event_name='logging.serialize.failed'` and minimal payload.

### 7.5 Human console rendering

```
class HumanRenderer:
    """Renders LogRecord → human-readable text."""

    def render(self, record: LogRecord) -> str:
        # Format:
        # YYYY-MM-DDTHH:MM:SS.sssZ LEVEL [component] [request_id|correlation_id] message
        # If exception present: append redacted traceback as indented block.
        ...
```

- Multi-line tracebacks indented with 4 spaces.
- Color codes (optional) per Configuration; default off.

### 7.6 Migration compatibility for free-form logs

Existing call sites use `logger.info("foo %s", value)` without `extra={'event_name': ...}`. During migration:
- StructuredAdapter wraps the existing `logging.Logger` API.
- When `extra={'event_name': ...}` is absent, adapter populates `event_name=None` and proceeds.
- Static check warns (does NOT block) when INFO+ records that would match a known taxonomy entry lack `event_name`.
- Post-migration: static check escalates to error.

### 7.7 Schema version bumps

- Add or remove a standard field → bump `schema_version`.
- Change a field's serialization → bump.
- Adding a new `event_name` does NOT bump (additive registry).

When `schema_version` bumps:
- All sinks include the version in their first record after migration ("schema_version_changed_from_X_to_Y" event).
- Consumers can grep by version.

### 7.8 Schema version 1 closed-list standard fields

The first-impl shape is fully described in §7.1. Adding a new standard field requires:
1. Architecture amendment + Manifest update (if cross-layer).
2. Schema version bump.
3. AST guard update (closed-list audit).

### 7.9 Forbidden in log record

- ❌ Free-form dict in `safe_context` (must be closed-key per `event_name`).
- ❌ Raw secret value in any field.
- ❌ Raw business field value in any field (per `_SENSITIVE_KEYS` closed list).
- ❌ Stack trace before redaction.
- ❌ `redaction_status='not_applicable'` for records that should be redacted.
- ❌ Adding a new standard field without schema version bump.

### 7.10 Acceptance for log record schema

- [ ] Every record has all 12 required fields populated.
- [ ] JSONL serialization round-trips (parse + re-serialize byte-equal).
- [ ] Human renderer produces deterministic output for given record.
- [ ] Validation failure → single WARNING + skip offending record (no recursion).
- [ ] Truncation: 1 MB log call → record with `safe_message` ≤ 4 KB.
- [ ] Schema validator on synthetic log lines passes.

---

## 8. Logger Factory / Adapter Blueprint

> **Cross-references**: architecture §9.1 (Python `logging` foundation) + §9.5 (logger naming) + §9.13 (PIL silenced) + §9.14 (lazy formatting). Preserves LOG-INV-08 (PIL silenced) + Architecture Rules §3 (forbidden direct calls).

### 8.1 LoggerFactory shape

```
class LoggerFactory:
    """Constructs Logger Protocol instances backed by Python logging.Logger."""

    def __init__(
        self,
        component_map: ComponentMap,           # module-name → component-name mapping
        redactor: Redactor,
        correlation_provider: CorrelationProvider,
        event_name_registry: EventNameRegistry,
    ):
        ...

    def get_logger(self, module_name: str) -> Logger:
        return StructuredLogger(
            python_logger=logging.getLogger(module_name),
            component=self._component_map.resolve(module_name),
            redactor=self._redactor,
            correlation_provider=self._correlation_provider,
            event_name_registry=self._event_name_registry,
        )
```

### 8.2 Logger Protocol

```
class Logger(Protocol):
    def debug(self, msg: str, *args, extra: dict | None = None, exc_info=None) -> None: ...
    def info(self, msg: str, *args, extra: dict | None = None, exc_info=None) -> None: ...
    def warning(self, msg: str, *args, extra: dict | None = None, exc_info=None) -> None: ...
    def error(self, msg: str, *args, extra: dict | None = None, exc_info=None) -> None: ...
    def critical(self, msg: str, *args, extra: dict | None = None, exc_info=None) -> None: ...
    def exception(self, msg: str, *args, extra: dict | None = None) -> None: ...
```

Same surface as Python `logging.Logger` for migration ergonomics (every existing call site continues to work).

### 8.3 StructuredLogger adapter

`StructuredLogger` implements `Logger` Protocol:
1. Format `msg % args` lazily (preserves Python `logging` ergonomics).
2. Build `LogRecord` with closed-list standard fields populated:
   - From the Python `logging.LogRecord` (timestamp, level, logger_name, thread_name, process_id).
   - From injected `CorrelationProvider` (request_id, correlation_id, event_id, job_id, import_session_id, diagnostic_id, user_hash, scope).
   - From `extra` dict (event_name, marker_id, safe_context).
   - From process state (host_id, process_role).
3. Apply `Redactor.redact(record)` → updated record with `redaction_status='applied'`.
4. Pass redacted record to each registered Sink via `Sink.write(record)`.
5. If `exc_info` set, populate `exception_type`, `exception_message` (redacted), `traceback` (redacted).

### 8.4 Contextual binding

```
class StructuredLogger:
    def bind(self, **fields) -> 'StructuredLogger':
        # Returns a new logger with the given fields pre-populated in safe_context.
        # Useful for per-request / per-job loggers:
        #   request_logger = base_logger.bind(request_id='abc', correlation_id='xyz')
        ...
```

Bound fields applied to every record from the bound logger.

### 8.5 Lazy formatting

- Standard `logger.info("foo %s", value)` style preserved.
- StructuredLogger does NOT pre-format the message until needed (matches Python `logging` lazy-eval semantics — no perf penalty for disabled levels).

### 8.6 `event_name` taxonomy enforcement

- `extra={'event_name': '...'}` checked against `EventNameRegistry`.
- Unknown `event_name` → WARNING log with `event_name='logging.event_name.unknown'` (during migration; escalates to error post-migration).

### 8.7 Marker_id validation

- `extra={'marker_id': 'LOG-12'}` checked against `MarkerRegistry`.
- Unknown marker → WARNING.

### 8.8 Child logger naming

- `logger = factory.get_logger('database.cases_repository.read')` creates a child of `database.cases_repository`.
- Component map resolves shortest matching prefix.

### 8.9 Third-party logger noise filtering (preserves LOG-INV-08)

- `LoggingBootstrap` sets `PIL` and `urllib3` (and other configured noise sources) loggers to WARNING level by default.
- New noise sources added via Configuration; never hardcoded.
- Static check: no inline `logging.getLogger('PIL').setLevel(...)` outside `LoggingBootstrap`.

### 8.10 Logger injection strategy

For new code (post-migration):
- Constructors accept `Logger` Protocol via DI.
- Migration: existing `logging.getLogger(__name__)` calls remain; the `LoggerFactory` is invoked at module-load time (NO side effect — it returns a thin wrapper; sinks are not yet attached if bootstrap hasn't run; records are queued or dropped per Configuration).

### 8.11 Migration compatibility for `logging.getLogger(__name__)`

Existing call sites:
- `import logging` and `logger = logging.getLogger(__name__)` continue to work.
- `LoggingBootstrap.start()` attaches handlers to root + 'rpc' loggers via Python `logging`.
- StructuredLogger is a future-pattern wrapper; new code uses it via DI.
- Migration cleanup retires `logging.getLogger(__name__)` patterns gradually per §30 sequencing.

### 8.12 Direct `print()` forbidden

Per AUD-INV-04 (preserved):
- `print()` in production code → CI failure.
- Allowed only in approved CLI scripts (`scripts/audit_temporary_diagnostics.py` etc.).
- Allowed only for `LoggingSetupError` fatal-handler stderr fallback (when sinks aren't yet up).

### 8.13 Forbidden in logger factory

- ❌ `print()` in production code.
- ❌ `logger.info(f"... {token} ...")` — use `extra={'token_present': True}` instead.
- ❌ `logger.exception(...)` without `extra` populated for redaction.
- ❌ Constructing a Logger that bypasses StructuredAdapter (post-migration).

### 8.14 Acceptance for logger factory

- [ ] Every existing `logging.getLogger(__name__)` continues to work (compatibility preserved).
- [ ] `factory.get_logger(...)` returns Logger Protocol instance.
- [ ] LogRecord populated correctly from `extra` + correlation context.
- [ ] PIL and urllib3 silenced by default (LOG-INV-08).
- [ ] Static check: no `print()` in production code.
- [ ] Static check: no `f"... {secret} ..."` patterns at AST level.
- [ ] Migration test: replacing `logger = logging.getLogger(__name__)` with `logger = factory.get_logger(__name__)` is mechanical and produces equivalent records.

---

## 9. Correlation Blueprint

> **Cross-references**: architecture §10 (correlation / trace context) + §10.4 (ContextVars discipline) + §10.5 (IdentityContext explicit). Communication §11.10 corrected (ContextVar discipline).

### 9.1 CorrelationContext shape

```
@dataclass(frozen=True)
class CorrelationContext:
    """Bag of correlation IDs for the current logical operation."""

    request_id: str | None              # UUID4 hex; assigned by Communication at HTTP request boundary
    correlation_id: str | None          # Cross-process chain ID; equals request_id at first hop
    event_id: str | None                # Per-published-event ID; from Cross-Cutting Eventing
    job_id: str | None                  # Per-job ID; from Services WorkerPool
    import_session_id: str | None       # Per-import-session ID; from Services ImportApplicationService
    diagnostic_id: str | None           # Per-user-error ID; assigned at error boundary
    user_hash: str | None               # 16-hex per arch §16.8
    scope: str | None                   # Workspace context — UI-side state, NOT identity authority
```

### 9.2 CorrelationProvider Protocol

```
class CorrelationProvider(Protocol):
    """Source of correlation IDs for the current execution context."""

    def current(self) -> CorrelationContext:
        """Returns the current correlation context (may be partially filled)."""
        ...
```

### 9.3 ID generators

```
class CorrelationIds:
    @staticmethod
    def new_request_id() -> str: ...           # UUID4 hex (32 chars lowercase)
    @staticmethod
    def new_correlation_id() -> str: ...
    @staticmethod
    def derive_correlation_id(request_id: str) -> str:
        # When correlation_id absent, equal to request_id.
        return request_id

class DiagnosticIdGenerator:
    @staticmethod
    def new() -> str:
        # 8-16 hex chars from UUID4 (e.g., first 12 hex chars).
        return uuid.uuid4().hex[:12]
```

### 9.4 ContextVar adapter (boundary-only)

```
# correlation/context_var_adapter.py
class ContextVarCorrelationProvider(CorrelationProvider):
    """
    Reads ContextVars set by Communication request middleware.

    THIS IS THE ONLY PLACE in Logging that reads ContextVars.
    All other correlation context flows through explicit IdentityContext / function args.

    Per architecture §10.4 + Communication §11.10 corrected:
      ContextVars are migration-only / Logging-correlation only.
      Never authority for business decisions.
    """

    def current(self) -> CorrelationContext:
        return CorrelationContext(
            request_id=_request_id_var.get(None),
            correlation_id=_correlation_id_var.get(None),
            event_id=_event_id_var.get(None),
            job_id=_job_id_var.get(None),
            import_session_id=_import_session_id_var.get(None),
            diagnostic_id=_diagnostic_id_var.get(None),
            user_hash=_user_hash_var.get(None),
            scope=_scope_var.get(None),
        )
```

### 9.5 Explicit propagation contract

For non-ContextVar code paths (preferred for new code):
- `Logger.bind(...)` accepts explicit fields.
- Application Services accept `IdentityContext` parameter (per Communication §11.10) which includes `request_id` + `correlation_id`.
- Background jobs receive `correlation_id` via `JobSubmission(correlation_id=..., job_id=..., ...)`.
- Published events carry `correlation_id` in event envelope (per Cross-Cutting Eventing).

### 9.6 Server-side propagation

1. Communication's HTTP middleware:
   - Reads `X-Request-Id` header (or generates UUID4 hex).
   - Reads `X-Correlation-Id` (or sets equal to `request_id`).
   - Sets ContextVars: `_request_id_var`, `_correlation_id_var`, `_user_hash_var`, `_scope_var`.
   - Builds `IdentityContext` for explicit propagation.
2. Application Services pass `IdentityContext` to BL + Repository + WorkerPool.
3. WorkerPool propagates `correlation_id`; assigns `job_id`; sets `_job_id_var` on worker thread.
4. Eventing primitive propagates `correlation_id` on published events.
5. SSE producer includes `correlation_id` in event envelope.

### 9.7 Client-side propagation

1. UI screen action constructs `IdentityContext` with `new_request_id()` per call (per UI §7.7).
2. ApiClient writes `X-Request-Id` and `X-Correlation-Id` headers.
3. Server reads; same chain continues server-side.
4. SSE client receives events with `correlation_id`; sets `_correlation_id_var` for subscriber dispatch.

### 9.8 Background job propagation

Per Services & Jobs §22:
- WorkerPool job submission: `submit(job, correlation_id=..., job_id=..., ...)`.
- Worker thread initializer sets ContextVars before invoking job.
- Job logs include `correlation_id` + `job_id` automatically.

### 9.9 Diagnostic ID generation

Per architecture §26.5:
- For excepthook path: `DiagnosticIdGenerator.new()` called inside the excepthook handler.
- For typed-error path: called by Communication's error mapper or Application Service.
- Stored in:
  - Wire envelope `error.diagnostic_id` field.
  - Server log `diagnostic_id` field.
  - Client log `diagnostic_id` field (when client receives error envelope).
  - User-visible message displayed by UI.

### 9.10 Forbidden in correlation

- ❌ Reading ContextVars outside `correlation/context_var_adapter.py`.
- ❌ Using `correlation_id` as authority for business decisions.
- ❌ Re-using `request_id` across requests / threads.
- ❌ Storing correlation IDs in domain rows (those columns are owned by Database for audit).
- ❌ Hashing IdentityContext.user with `request_id` to form `user_hash` (use per-install salt per §16).

### 9.11 Acceptance for correlation

- [ ] Test: Communication generates `request_id` if header absent.
- [ ] Test: Communication propagates client-supplied `X-Request-Id` if present.
- [ ] Test: client UI action → server Application Service log → background job log → published event log → client subscriber log all share the same `correlation_id`.
- [ ] Test: ContextVars never read outside `correlation/context_var_adapter.py` (AST guard).
- [ ] Test: `diagnostic_id` differs from `correlation_id` (different generation scheme).
- [ ] Test: `IdentityContext` is the authority for business decisions (Logging never reads ContextVars for non-correlation purposes).
- [ ] Test: client / server correlation smoke (5-hop chain reconstructable from log greps).

---

## 10. Redactor Blueprint

> **هذا قِسم إِلزامي.** Cross-references: architecture §11 (redaction / privacy / secret safety) — non-negotiable load-bearing privacy invariant. Preserves DIAG-INV-02 + DIAG-INV-03 + DIAG-INV-06 + DIAG-INV-07 + SENT-INV-02 + SENT-INV-09 + MAIN-13 + Snake.md 7.14 + Snake.md 7.15 + Snake.md 7.19 + F-008.

### 10.1 Redactor Protocol

```
class Redactor(Protocol):
    """
    Single deterministic redaction surface. Applied BEFORE any sink.

    Usage:
      - Logging adapter calls redactor.redact(record) before writing to any Sink.
      - Diagnostic builder calls redactor.redact(snapshot) before bundling.
      - SentryAdapter's before_send hook calls redactor.scrub_sentry_event(event).
      - UI's manual report path calls redactor.redact_text(s) for ad-hoc text.
    """

    def redact(self, value: object) -> object: ...           # Recursive walk + secret/path/free-text scrub
    def redact_text(self, s: str) -> str: ...                # Public for UI manual report (DIAG-INV-03 / F-008)
    def redact_traceback(self, tb: TracebackType | str) -> str: ...  # Frame-locals dropped + paths + secrets scrubbed
    def scrub_sentry_event(self, event: dict, hint: dict | None) -> dict | None: ...  # 6-layer + defensive wrapper
    def version(self) -> int: ...                            # Redactor version (in DiagnosticBundle metadata)
```

### 10.2 Redaction pipeline order

For every value passed to `Redactor.redact(value)`:
1. **If non-string scalar** (int, bool, None, float): pass through unchanged (preserves DIAG-INV-07).
2. **If string**:
   a. Apply path redaction map (longest-first, case-insensitive, idempotent — preserves DIAG-INV-02).
   b. Apply free-text scrub (256-char regex bound — preserves SENT-INV-09).
3. **If dict**:
   a. For each key: if matches `_SENSITIVE_KEYS` closed list → replace value with `[redacted:<class>]` placeholder.
   b. Otherwise: recurse on the value.
4. **If list / tuple**: recurse on each element; reconstruct same type (immutability preserved for tuples).
5. **If frozenset / set**: recurse on each element; reconstruct.
6. **If LogRecord (dataclass)**: redact each field individually; rebuild dataclass with `redaction_status='applied'`.

### 10.3 SecretPatterns (closed-list)

```
_SENSITIVE_KEYS: frozenset[str] = frozenset({
    # Business field names (preserves current SENT-INV-02 list)
    'mark_text', 'trademark_name', 'trademark_ar', 'trademark_en',
    'client_name', 'client_name_ar', 'client_name_en',
    'applicant', 'owner', 'owner_name', 'agent_name', 'address',
    'app_no', 'reg_no',
    # File / row content
    'file_contents', 'attachment_bytes', 'row', 'case', 'case_dict', 'payload',
    # Secret types (extensions)
    'token', 'bearer_token', 'refresh_token', 'session_token',
    'password', 'db_password',
    'salt', 'sentry_user_salt',
    'private_key', 'cert_private_key',
    'invite_token', 'pairing_token',
})
```

This list is closed and audited via AST guard. Adding entries requires architecture amendment + AST guard update + fuzz test.

### 10.4 PathRedactor (longest-first / case-insensitive / idempotent)

```
class PathRedactor:
    """
    Replaces filesystem paths with tokens. Preserves DIAG-INV-02.
    """

    def __init__(self, base_dir: Path, env_paths: dict[str, str]):
        # Build redaction map: [(prefix, token), ...] sorted longest-first.
        self._map: list[tuple[str, str]] = self._build_map(base_dir, env_paths)

    def redact(self, s: str) -> str:
        if not s:
            return s
        result = s
        for prefix, token in self._map:
            # Case-insensitive find + manual splice (no regex; tokens don't need escaping).
            i = 0
            while i < len(result):
                idx = result.lower().find(prefix.lower(), i)
                if idx < 0:
                    break
                result = result[:idx] + token + result[idx + len(prefix):]
                i = idx + len(token)
        return result

    def _build_map(self, base_dir, env_paths) -> list[tuple[str, str]]:
        entries = [(str(base_dir), '{BASE_DIR}')]
        for env_name in ('LOCALAPPDATA', 'APPDATA', 'USERPROFILE', 'HOME'):
            v = env_paths.get(env_name)
            if v:
                entries.append((v, '{' + env_name + '}'))
        return sorted(entries, key=lambda t: -len(t[0]))  # Longest-first
```

Idempotency: tokens (`{BASE_DIR}` etc.) cannot re-match real paths.

### 10.5 FreeTextScrubber (256-char regex bound)

```
class FreeTextScrubber:
    """
    Scrubs quoted payloads in free-text strings.
    Preserves SENT-INV-09: 256-char bound prevents catastrophic regex.
    """

    _QUOTED_PAYLOAD_PATTERN = re.compile(r"""(['"])([^'"\n]{0,256})\1""")

    def scrub(self, s: str) -> str:
        if not s:
            return s
        # Replace quoted payloads with redacted marker; keeps quotes for context.
        return self._QUOTED_PAYLOAD_PATTERN.sub(r"\1[redacted-quoted]\1", s)
```

### 10.6 TracebackRedactor

Preserves Snake.md 7.14 (frame locals) + MAIN-13 (threads frame locals) + path redaction:
1. Format traceback to string.
2. Apply PathRedactor to the string.
3. Drop frame locals (Python `traceback.format_exception(...)` does this when `include_local_variables=False` is set; defense in depth: apply `_scrub_frame_locals` if any frame's `<locals>` block is detected).
4. Apply FreeTextScrubber to remaining text.

### 10.7 SentryScrubber (6 layers; preserves SENT-INV-02)

Per architecture §16.5, the `before_send` hook applies:
- **Layer 1**: drop `request.data` + `query_string`.
- **Layer 2**: redact `extra` keys in `_SENSITIVE_KEYS`.
- **Layer 3**: redact breadcrumb data + scrub message free-text.
- **Layer 4**: `_scrub_frames` overwrites frame `vars` with placeholder.
- **Layer 5**: scrub exception value + frames + threads frames (MAIN-13).
- **Layer 6**: scrub logentry message.

### 10.8 Defensive scrubber wrapper (preserves SENT-INV-04)

```
class SentryScrubber:
    def scrub_event(self, event: dict, hint: dict | None) -> dict | None:
        try:
            return self._scrub_event_core(event, hint)
        except Exception as e:
            # Scrubber crash: send minimal placeholder (NOT drop, NOT leak).
            return {
                'level': 'error',
                'platform': 'python',
                'tags': {'scrubber_failed': 'true'},
                'message': '<scrubber failure: detail redacted>',
            }
```

### 10.9 Diagnostic bundle redaction

Per architecture §11.8 + §12.8:
1. Bundle assembly invokes `Redactor.redact(snapshot)` on every collector payload.
2. After serialization to JSON, defense-in-depth: re-run `Redactor.redact_text(serialized_json)` (idempotent).
3. Bundle wrapper carries `redaction_version` field so consumers know which redactor version was applied.

### 10.10 External reporting redaction

Per architecture §11.9 + §16.5:
1. Sentry SDK calls `before_send=redactor.scrub_sentry_event`.
2. Defensive wrapper guarantees no unscrubbed payload leaves.
3. If Redactor module unavailable / fails to import: SentryAdapter is **disabled** (fail-closed per §16.13).

### 10.11 Public `redact_text` (preserves DIAG-INV-03 / F-008)

```
def redact_text(self, s: str) -> str:
    """Public surface. UI's manual report path calls this directly.

    AST guard test ensures this method exists and is exported on the public Redactor class.
    """
    if not isinstance(s, str):
        return s
    return self._free_text_scrubber.scrub(self._path_redactor.redact(s))
```

### 10.12 Closed-list extension procedure

When a new PII / secret type is introduced:
1. Add to `_SENSITIVE_KEYS` in `secret_patterns.py`.
2. Add corresponding redaction rule in the Redactor implementation.
3. Add AST guard / fuzz test demonstrating the new rule fires.
4. Update existing AST guards on `_SENSITIVE_KEYS` and path redaction map.
5. Bump Redactor version.
6. Update this blueprint § + architecture §11.3.

### 10.13 Redaction policy table (cross-reference architecture §11.3)

| Data type | Redaction strategy | Test | Owner |
|-----------|---------------------|------|-------|
| Bearer / refresh / session / invite / pairing token | Replace value with `[redacted:token]` (key match in `_SENSITIVE_KEYS`) | `tests/redaction/test_token_redaction.py` | Communication / Configuration emit; Logging redacts |
| DB password | Replace with `[redacted:secret]` | `tests/redaction/test_secret_redaction.py` | Configuration emits; Logging redacts |
| Cert private key | Replace with `[redacted:cert-key]` | `tests/redaction/test_cert_key_redaction.py` | Communication / SecretProvider emits; Logging redacts |
| Sentry user salt | Replace with `[redacted:salt]` | `tests/redaction/test_salt_redaction.py` | Configuration / SecretProvider; Logging redacts |
| Cert fingerprint | Truncate to first 16 chars + `...` | `tests/redaction/test_fingerprint_truncate.py` | Communication |
| Server URL | Strip path + query; keep `https://<host>` | `tests/redaction/test_url_redaction.py` | Communication / Configuration |
| File path | Token-replace per longest-first map | `tests/redaction/test_path_token_replacement.py` | Logging |
| Username (OS) | Hash via per-install salt → `user_hash` 16 hex | `tests/redaction/test_user_hash.py` | Logging |
| IP address | Logged at security events + audit only; never arbitrary | `tests/redaction/test_ip_field_constraint.py` | Communication |
| `case_id` | Pass-through | `tests/redaction/test_case_id_passthrough.py` | Database |
| Trademark name / app no / mark text / business fields | `[redacted:business]` (key match) | `tests/redaction/test_business_field_redaction.py` | BL / Database emits; Logging redacts |
| Country | ISO 2-letter only; never as label | `tests/redaction/test_country_constraint.py` | BL |
| Import row (Excel) | `[redacted:row]` (key match) | `tests/redaction/test_row_redaction.py` | Services & Jobs emits; Logging redacts |
| Imported file content | `[redacted:file]` (key match) | `tests/redaction/test_file_content_redaction.py` | Services & Jobs |
| Attachment bytes | `[redacted:attachment]` (key match) | `tests/redaction/test_attachment_redaction.py` | Services & Jobs |
| Generic payload dict | Recursive walk + key-match | `tests/redaction/test_recursive_walking.py` | Logging |
| Exception traceback | Frame-locals dropped + paths tokenized + secret keys scrubbed | `tests/redaction/test_traceback_redaction.py` | Logging |
| Settings (non-secret) | Pass-through | `tests/redaction/test_settings_passthrough.py` | Configuration |
| Settings (secret) | `[redacted:secret]` | `tests/redaction/test_settings_secret_redaction.py` | Configuration |
| Notification payload | Display-ready DTOs only; case_id + status; no business fields | `tests/redaction/test_notification_payload.py` | Services & Jobs / Logging |

### 10.14 Fuzz tests

`tests/redaction/test_fuzz_redactor.py` runs per build:
- 10,000 randomized inputs (mix of strings / dicts / lists / nested).
- Each input may contain synthetic secrets (token-like, password-like).
- Assertion: Redactor output contains no synthetic secret matching known patterns.

### 10.15 AST guards

`tests/redaction/test_ast_guards.py`:
- Asserts `_SENSITIVE_KEYS` size unchanged from baseline (or only additions per approval marker).
- Asserts `_QUOTED_PAYLOAD_PATTERN` bound = 256.
- Asserts `redact_text` is exported on `Redactor` class.
- Asserts no public-literal salt anywhere in `logging_diagnostics/external/`.
- Asserts path redaction map closed list audited.

### 10.16 Forbidden in redactor

- ❌ Conditional skip ("if level == DEBUG, skip redaction").
- ❌ Adding sensitive key without AST guard update.
- ❌ Logging the salt value, even at DEBUG.
- ❌ Logging the full bearer token even at DEBUG.
- ❌ Sink that bypasses Redactor.
- ❌ Redaction performed AFTER sink write (must be before).

### 10.17 Acceptance for redactor

- [ ] Per row in §10.13: at least one passing redaction test.
- [ ] AST guards pass (closed list audited).
- [ ] Fuzz tests pass (no leak across 10,000 randomized inputs).
- [ ] DIAG-INV-02 path redaction longest-first / case-insensitive / idempotent.
- [ ] DIAG-INV-03 `redact_text` public surface preserved.
- [ ] DIAG-INV-06 recursive walking.
- [ ] DIAG-INV-07 non-string preservation.
- [ ] SENT-INV-02 6-layer scrub.
- [ ] SENT-INV-04 defensive wrapper: scrubber crash → minimal placeholder.
- [ ] SENT-INV-09 256-char regex bound.
- [ ] MAIN-13 threads frame scrub.
- [ ] Test: missing Redactor → SentryAdapter disabled, WARNING logged (fail-closed).

---

## 11. Diagnostic Collector Registry Blueprint

> **Cross-references**: architecture §12 (diagnostics) + §12.10 (read-only) + DIAG-INV-04..07. Cross-Cutting Primitives §22 (CancelToken).

### 11.1 DiagnosticCollector Protocol

```
class DiagnosticCollector(Protocol):
    name: str                            # e.g., 'database.health'
    timeout_seconds: float               # mandatory
    redaction_required: bool             # always True for first-impl

    def collect(self, ctx: CollectionContext) -> CollectorResult: ...

@dataclass(frozen=True)
class CollectorResult:
    name: str
    status: Literal['ok', 'failed', 'timeout', 'skipped']
    payload: dict                        # collector-specific payload (will be redacted by aggregator)
    duration_ms: int
    error: str | None                    # redacted; null on success
```

### 11.2 CollectorRegistry

```
class CollectorRegistry:
    """Registry of named collectors. Closed-list per role."""

    def register(self, collector: DiagnosticCollector) -> None: ...
    def unregister(self, name: str) -> None: ...
    def collect_all(self, total_timeout_seconds: float) -> tuple[CollectorResult, ...]:
        results = []
        for c in self._collectors:
            try:
                result = self._run_with_timeout(c, c.timeout_seconds)
            except Exception as e:
                result = CollectorResult(
                    name=c.name,
                    status='failed',
                    payload={},
                    duration_ms=0,
                    error=self._redactor.redact_text(str(e)),
                )
            # Defense-in-depth: redact result regardless of collector's claim
            redacted_payload = self._redactor.redact(result.payload)
            results.append(replace(result, payload=redacted_payload))
        return tuple(results)
```

### 11.3 Collector registration

Each layer registers its collectors at bootstrap via Lifecycle composition:
- Database: `DatabaseHealthCollector`, `DatabaseSchemaVersionCollector`, `BackupSummaryCollector`.
- Communication: `CommunicationStatusCollector`, `ConnectionStateCollector`, `CertFingerprintCollector`.
- Configuration: `ConfigSummaryCollector` (non-secret subset only).
- Services & Jobs: `JobsStatusCollector`, `DeadLetterStatusCollector`, `SchedulerHealthCollector`, `ImportSessionsCollector`.
- Cross-Cutting Eventing: `EventingStatusCollector`, `ChangeLogSnapshotCollector`.
- Cross-Cutting Reliability: `CircuitBreakerStateCollector`.
- UI (client only): `UiStatusCollector`.
- Logging (self): `LoggingSinkStatusCollector`, `RecentErrorsCollector`.
- DR drill: `DrDrillSummaryCollector` (subscribes to drill-completion events).

### 11.4 Collector categories per role

Per architecture §12.2:

| Category | Server | Client | Standalone |
|----------|--------|--------|------------|
| `runtime.*` | ✔ | ✔ | ✔ |
| `configuration.*` | ✔ | ✔ | ✔ |
| `communication.*` | ✔ | ✔ | — (in-process) |
| `database.*` | ✔ | — | ✔ |
| `services.*` (jobs / scheduler / dead-letter) | ✔ | — | ✔ |
| `eventing.*` | ✔ | ✔ | ✔ |
| `ui.*` | — | ✔ | ✔ |
| `logging.*` (self) | ✔ | ✔ | ✔ |
| `circuit_breaker.*` | ✔ | ✔ | ✔ |
| `backup.*` / `dr_drill.*` | ✔ | — | ✔ |

### 11.5 Timeouts

- `timeout_seconds` mandatory per collector.
- Aggregator enforces via `concurrent.futures.ThreadPoolExecutor.submit(...).result(timeout=...)` OR `signal.alarm(...)` (cross-platform; first impl uses ThreadPoolExecutor).
- Collector exceeding timeout → `status='timeout'`, `error='collector exceeded timeout'`.
- `total_timeout_seconds` caps aggregate time (default 30 s for full snapshot; configurable).

### 11.6 Failure isolation (DIAG-INV-04 best-effort)

- Each collector wrapped in `try/except`.
- Exception → `status='failed'`, `error=redact(str(exception))`.
- One collector failing does NOT prevent others from running.
- Aggregate snapshot reports per-collector status; consumers display.

### 11.7 Read-only enforcement (DIAG-INV-05)

- AST guard in `tests/static/diagnostics/test_collectors_read_only.py`:
  - Each collector imported.
  - AST analysis flags any function call known to mutate state:
    - `cursor.execute('INSERT|UPDATE|DELETE|DROP|...')`.
    - `event_bus.publish(...)`.
    - `set_*(...)` patterns.
    - File I/O writes (`open(p, 'w')`).
    - SDK mutating methods (e.g., `Sentry.capture_exception` from a collector).
- Runtime test: collect against captured DB / Configuration / etc. snapshot; verify post-state byte-equal.

### 11.8 Redaction-before-bundle

Per §10.9:
- Aggregator redacts each collector payload via `Redactor.redact(payload)`.
- Bundle assembly applies `Redactor.redact(snapshot)` again as defense in depth.

### 11.9 Size limits

- Per-collector payload max: 64 KB (configurable).
- Per-bundle total: 5 MB compressed (configurable per Configuration).
- Exceeding limit → collector result truncated with marker `'[truncated]'` and `payload_size_bytes` field.

### 11.10 User consent for export

Per architecture §12.6:
- Bundle export through UI requires user consent flow (UI's responsibility).
- UI passes `consent_recorded_at` ISO timestamp to bundle builder.
- Bundle wrapper carries `consent_recorded_at` field.
- Server-side `/diagnostic/bundle` endpoint accepts only authenticated admin requests; consent assumed via admin role.

### 11.11 No raw DB dump

- Collectors return high-level metadata only (schema_version, journal_mode, case_count, last_backup_at).
- Never include `.db` file contents OR exported rows.

### 11.12 No raw files / import rows

- Collectors never include file content.
- Import session collector returns count summaries only.

### 11.13 CollectionContext shape

```
@dataclass(frozen=True)
class CollectionContext:
    """Shared context for collectors (read-only)."""

    role: Literal['server', 'client', 'standalone']
    redactor: Redactor                   # available for collector to pre-redact internal text
    correlation_context: CorrelationContext
    typed_views: TypedViewProvider       # provides Database / Communication / etc. read-only views
```

### 11.14 Forbidden in diagnostic collectors

- ❌ Mutating Repository / Application Service method calls.
- ❌ Holding locks across yield points or using module-level mutable state.
- ❌ Reading raw `app_config.json` / `secret_store` (use Configuration view).
- ❌ Logging code that invokes `BEGIN` / `COMMIT` / `ROLLBACK`.
- ❌ Bundle serialization that bypasses Redactor.
- ❌ Collector importing business modules.
- ❌ Collector running unbounded.
- ❌ Collector growing unbounded.

### 11.15 Acceptance for collector registry

- [ ] Test: every registered collector returns a `CollectorResult` with `status` populated.
- [ ] Test: collector exception → status `'failed'`, error redacted; other collectors run.
- [ ] Test: collector exceeding timeout → status `'timeout'`.
- [ ] Test: snapshot JSON-serializable; passes schema validator.
- [ ] Test: bundle ≤ size cap; serialization invokes Redactor.
- [ ] Test: synthetic secret injected into collector → bundle contains `[redacted:*]`, never raw value.
- [ ] Test: collectors do not mutate state (state byte-equal pre/post).
- [ ] Test: in-process gateway returns same snapshot fields as remote gateway (parity).
- [ ] Test: AST guard on collector files passes.
- [ ] Test: per-role registration produces correct collector subset.

---

## 12. Diagnostic Bundle Blueprint

> **Cross-references**: architecture §12.5 (snapshot schema) + §12.6 (bundle format) + §12.7 (transport-agnostic facade) + §12.8 (assembly + redaction order).

### 12.1 DiagnosticSnapshot dataclass

```
@dataclass(frozen=True)
class DiagnosticSnapshot:
    schema_version: int                  # = 1
    timestamp: str                       # ISO 8601 UTC
    role: Literal['server', 'client', 'standalone']
    host: str
    pid: int
    redaction_version: int               # Redactor version applied
    collectors: tuple[CollectorResult, ...]
    # Convenience fields (preserve current /diagnostic compatibility per V-LCH-01):
    version: str                         # APP_VERSION
    uptime_seconds: float
    case_count: int | None
    schema_db_version: int | None
    last_backup_at: str | None
    # Health summary (subset of HealthAssessor result):
    overall_status: Literal['OK', 'DEGRADED', 'UNHEALTHY']
```

### 12.2 DiagnosticBundle dataclass

```
@dataclass(frozen=True)
class DiagnosticBundle:
    schema_version: int                  # = 1
    snapshot: DiagnosticSnapshot
    recent_log_excerpts: tuple[LogExcerpt, ...]   # Last N log lines from app_jsonl + rpc_jsonl, redacted
    metrics_snapshot: MetricsSnapshot | None       # Optional: rendered metrics text + capture timestamp
    redaction_version: int
    bundle_size_bytes: int
    user_consent_recorded_at: str | None # null if exported by server admin; ISO timestamp if exported with explicit user consent

@dataclass(frozen=True)
class LogExcerpt:
    sink_name: str                       # 'app_jsonl' / 'rpc_jsonl'
    line_count: int
    captured_at: str
    payload: tuple[dict, ...]            # Each line is the parsed LogRecord dict (already redacted at write time)

@dataclass(frozen=True)
class MetricsSnapshot:
    captured_at: str
    text: str                            # OpenMetrics format
```

### 12.3 Bundle assembly flow

`DiagnosticBundleBuilder.build(consent_recorded_at: str | None) -> DiagnosticBundle`:
1. Build `DiagnosticSnapshot` via `CollectorRegistry.collect_all(...)`.
2. Capture recent log excerpts via `SinkRegistry`'s read-back interface (e.g., last N lines of `app_jsonl` and `rpc_jsonl` — already redacted at write time per §10).
3. Capture metrics snapshot via `MetricsRenderer.render()` (rendered text; serialized once).
4. Compose `DiagnosticBundle`.
5. Apply `Redactor.redact(bundle)` once more as defense in depth.
6. Verify total size ≤ size cap; truncate if needed.
7. Return.

### 12.4 Bundle size limits

Per architecture §12.6:
- Max compressed size: 5 MB (configurable via Configuration).
- Max log excerpts: last 1000 lines per sink (configurable).
- Max metrics snapshot: 64 KB.
- Truncation marker: each truncated section carries `[truncated]` with `original_size_bytes`.

### 12.5 Failure handling

If bundle assembly fails:
- Each collector failure isolated (per §11.6).
- If aggregate failure: builder raises `DiagnosticBundleAssemblyError(reason=...)`.
- Communication's route handler catches; returns 500 with redacted reason + `diagnostic_id`.

### 12.6 No mutation

Per architecture §12.10:
- Bundle builder MUST NOT mutate state.
- Reads via collectors only (themselves read-only per §11.7).
- Static check: AST analysis of `diagnostic_bundle_builder.py`.

### 12.7 No secrets

Per architecture §12.11:
- AST guard: synthetic secret injected into collector → bundle contains `[redacted:*]`.
- Fuzz tests cover bundle assembly per §10.14.

### 12.8 Diagnostic_id relationship

- Each bundle assembly is a per-request operation; assigned a `bundle_id` (UUID4 hex) for log correlation.
- The bundle does NOT carry user-error `diagnostic_id`s (those are per-error; bundle is per-snapshot).
- If bundle assembly fails: typed error gets a fresh `diagnostic_id` from `DiagnosticIdGenerator`.

### 12.9 Collector failure representation

Per architecture §12.9:
- Each `CollectorResult.status` reflects per-collector outcome.
- Bundle includes ALL collector results (even failed); consumers decide how to display.

### 12.10 Safe summary vs full bundle

Two surface methods:
- `build_snapshot()` → `DiagnosticSnapshot` (lightweight; no log excerpts; no metrics text).
- `build_bundle(consent_recorded_at)` → `DiagnosticBundle` (full).

Endpoint mapping:
- `/diagnostic` → `build_snapshot()`.
- `/diagnostic/bundle` → `build_bundle(...)`.

### 12.11 Forbidden in bundle

- ❌ Including `.db` / `.sqlite` files.
- ❌ Including raw Excel / iCal / attachment files.
- ❌ Including raw audit row content (audit access via UI's HistoryWindow API only).
- ❌ Bundle serialization without Redactor.
- ❌ Bundle that mutates state during assembly.
- ❌ Bundle that bypasses size limit.

### 12.12 Acceptance for bundle

- [ ] `build_snapshot()` returns `DiagnosticSnapshot` with all registered collectors invoked.
- [ ] `build_bundle(consent_recorded_at='...')` returns `DiagnosticBundle` ≤ size cap.
- [ ] Bundle JSON-serializable.
- [ ] Synthetic secret in collector → bundle contains `[redacted:*]`, never raw.
- [ ] Bundle size cap enforced; truncation marker present.
- [ ] Bundle builder is read-only (state byte-equal pre/post).
- [ ] In-process gateway returns same fields as remote gateway (parity).
- [ ] User consent timestamp present in bundle when supplied; null when admin export.

---

## 13. Health / Readiness / Liveness Blueprint

> **Cross-references**: architecture §13 (health / readiness / liveness). Preserves HEALTH-INV-01..03 + R6-13 + F-044 + F-010.

### 13.1 HealthCheck Protocol

```
class HealthCheck(Protocol):
    component_name: str                        # e.g., 'database.engine'
    timeout_seconds: float
    severity_if_failed: Literal['DEGRADED', 'UNHEALTHY']

    def evaluate(self, ctx: HealthContext) -> ComponentHealth: ...

@dataclass(frozen=True)
class ComponentHealth:
    component_name: str
    state: Literal['OK', 'DEGRADED', 'UNHEALTHY', 'UNKNOWN']
    reason: str | None                         # redacted; null on OK
    last_evaluated_at: str
    duration_ms: int
```

### 13.2 HealthContext shape

```
@dataclass(frozen=True)
class HealthContext:
    role: Literal['server', 'client', 'standalone']
    redactor: Redactor
    correlation_context: CorrelationContext
    typed_views: TypedViewProvider
    init_state: InitState                      # for atomic init_error read (F-044)
```

### 13.3 HealthAssessor aggregator

```
class HealthAssessor:
    """Aggregates component checks into overall HealthResponse."""

    def __init__(self, init_state: InitState, redactor: Redactor):
        self._init_state = init_state
        self._redactor = redactor
        self._checks: list[HealthCheck] = []

    def register(self, check: HealthCheck) -> None: ...

    def assess(self, ctx: HealthContext) -> HealthResponse:
        # 1. Read init_error atomically (F-044)
        init_present, init_reason = self._init_state.read()
        # 2. Evaluate each component check with timeout; isolate failures
        components: list[ComponentHealth] = []
        for check in self._checks:
            try:
                component = self._run_with_timeout(check, ctx)
            except TimeoutError:
                component = ComponentHealth(
                    component_name=check.component_name,
                    state='UNKNOWN',
                    reason='check exceeded timeout',
                    ...
                )
            except Exception as e:
                component = ComponentHealth(
                    component_name=check.component_name,
                    state='UNKNOWN',
                    reason=self._redactor.redact_text(str(e)),
                    ...
                )
            components.append(component)
        # 3. Aggregate: any UNHEALTHY → overall UNHEALTHY; any DEGRADED → DEGRADED; init_error present → UNHEALTHY
        overall = self._aggregate(components, init_present)
        # 4. Build response
        return HealthResponse(
            status=overall,
            version=ctx.version,
            uptime_seconds=ctx.uptime_seconds,
            role=ctx.role,
            components=tuple(components),
            init_error=init_reason,
            timestamp=now_iso(),
            schema_version=1,
        )
```

### 13.4 InitState adapter (preserves HEALTH-INV-01 / F-044)

```
class InitState:
    """Atomic init-error setter / reader.

    Replaces current `_init_error` + `_init_error_lock` in `server/rpc_app.py:57-58`.
    Lifecycle calls set() at boot; HealthAssessor calls read() at health check.
    Same lock wraps both.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._error_message: str | None = None
        self._set_at: str | None = None

    def set(self, message: str | None) -> None:
        with self._lock:
            self._error_message = message
            self._set_at = now_iso() if message else None

    def read(self) -> tuple[bool, str | None]:
        with self._lock:
            if self._error_message is None:
                return False, None
            # Redact reason BEFORE returning so subsequent reads cannot leak unscrubbed.
            return True, self._error_message  # caller redacts; or InitState pre-redacts at set time
```

### 13.5 Per-role component registration (per architecture §13.4)

| Component | Server | Client | Standalone | Severity |
|-----------|--------|--------|------------|----------|
| `database.engine` | ✔ | — | ✔ | UNHEALTHY |
| `database.audit_alert` | ✔ | — | ✔ | DEGRADED |
| `database.cleanup_skip` | ✔ | — | ✔ | DEGRADED |
| `database.volume_free` | ✔ | — | ✔ | DEGRADED |
| `communication.transport` | ✔ | — | ✔ | UNHEALTHY |
| `communication.connection` | — | ✔ | — | UNHEALTHY |
| `communication.cert` | ✔ | ✔ | — | UNHEALTHY |
| `communication.sse_stream` | ✔ | ✔ | — | DEGRADED |
| `eventing.subscriber_health` | ✔ | ✔ | ✔ | DEGRADED |
| `circuit_breaker.<name>` (per breaker) | ✔ | ✔ | ✔ | DEGRADED if open |
| `services.scheduler` | ✔ | — | ✔ | DEGRADED |
| `services.dead_letter` | ✔ | — | ✔ | DEGRADED |
| `logging.sink` | ✔ | ✔ | ✔ | UNHEALTHY |
| `logging.disk_storage` | ✔ | ✔ | ✔ | DEGRADED |
| `configuration.consistent` | ✔ | ✔ | ✔ | UNHEALTHY |
| `lifecycle.init_state` | ✔ | ✔ | ✔ | UNHEALTHY |

### 13.6 HealthResponse payload schema

```
@dataclass(frozen=True)
class HealthResponse:
    status: Literal['OK', 'DEGRADED', 'UNHEALTHY', 'STARTING', 'STOPPING']
    version: str
    uptime_seconds: float
    role: Literal['server', 'client', 'standalone']
    components: tuple[ComponentHealth, ...]
    init_error: str | None                # redacted
    timestamp: str
    schema_version: int                   # = 1
```

Backward-compat with current `/health` (V-LCH-03):
- `'ok' / 'error'` mapping: `OK` → `'ok'`; everything else → `'error'`.
- `reason` field aliases `init_error` when status != OK.

### 13.7 Endpoint exposure (preserves F-010 — canonicalized by Communication architecture §23.12, Batch 19C / FC-0004)

Per architecture §13.9 + §25 + Communication architecture §23.12 canonical Endpoint Access Matrix:

**`/health` (combined detailed) — BEARER tier per Communication §23.12.3** (HEALTH-INV-03 / F-010 preserved):
- Communication's `/health` route handler:
  1. Acquires Logging-owned `HealthAssessor` instance via DI.
  2. Invokes `assess(ctx)`.
  3. Serializes `HealthDetailedResponse` to JSON (HEALTH-DETAILED body tier per §23.12.2 — version + uptime + per-dep status + init_error reason if set).
  4. Sets HTTP status: 200 if OK / DEGRADED; 503 if UNHEALTHY / STARTING / STOPPING.
  5. Auth-gated: bearer token required (F-010 preserved). Configuration cannot relax this tier (per §23.12.5).

**`/health/live` + `/health/ready` (PUBLIC-MINIMAL probes) — split per Batch 19C**:
- Communication owns these route handlers directly (closed-shape MINIMAL-STATUS body per §23.12.2 — `{"status": "alive"\|"ready"\|"not_ready"}` with NO version / NO init_error reason / NO dep details).
- Logging is NOT involved in the public probes' bodies (no Logging-owned payload builder is invoked) — they intentionally carry no sensitive info, so there is nothing for Logging to schema or redact.
- The bearer-gated `/health` (rich body) remains the only surface where Logging's `HealthAssessor` is invoked and where init_error reason / dependency details are exposed.

### 13.8 Init-error propagation to /rpc (preserves R6-13)

Per architecture §13.5 + Communication future:
- Lifecycle calls `init_state.set(message)` on init failure.
- HealthAssessor reads atomically (F-044).
- Communication's `/rpc` route handler also reads via injected `InitState`; on init_error present, returns 503.

### 13.9 STARTING / STOPPING phase

- Lifecycle has separate state (boot phase, shutdown phase).
- HealthAssessor reads boot/shutdown phase from injected provider.
- During STARTING: response status 'STARTING'; HTTP 503.
- During STOPPING: response status 'STOPPING'; HTTP 503.

### 13.10 Forbidden in health

- ❌ Health route in `logging_diagnostics/`.
- ❌ Health check that mutates state.
- ❌ Health check without timeout.
- ❌ Health response leaking init_error before redaction.
- ❌ Multiple `_init_error` lock instances.

### 13.11 Acceptance for health

- [ ] HEALTH-INV-01 atomic init-error preserved (concurrent set/clear/read produces consistent status+reason).
- [ ] HEALTH-INV-02 init-error propagates to `/rpc` 503.
- [ ] HEALTH-INV-03 `/health` auth-gated (F-010).
- [ ] Test: per-component check failure isolation.
- [ ] Test: per-component check timeout returns `state='UNKNOWN'`.
- [ ] Test: status code mapping (OK / DEGRADED → 200; UNHEALTHY → 503).
- [ ] Test: init_error reason redacted.
- [ ] Test: per-role component subset.
- [ ] Static check: `_init_error` encapsulated in single `InitState` adapter (no global mutation).

---

## 14. Metrics Registry / Renderer Blueprint

> **Cross-references**: architecture §14. Preserves SRV-04 + METR-INV-01..05.

### 14.1 MetricDescriptor dataclass

```
@dataclass(frozen=True)
class MetricDescriptor:
    name: str                              # e.g., 'tradem_change_log_seq_total'
    type: Literal['counter', 'gauge', 'histogram']
    help_text: str
    unit_suffix: str | None                # 'seconds', 'bytes', 'fraction', '_total'
    label_keys: tuple[str, ...]            # closed list per metric
    label_validator: LabelValidator        # validates label values against closed list
    source_layer: Literal['logging', 'database', 'communication', 'services',
                          'business_logic', 'configuration', 'cross_cutting',
                          'ui', 'lifecycle']
```

### 14.2 MetricRegistry

```
class MetricRegistry:
    """Closed metric registry per architecture §14.3."""

    def register(self, descriptor: MetricDescriptor) -> None: ...
    def get(self, name: str) -> MetricDescriptor | None: ...
    def all(self) -> tuple[MetricDescriptor, ...]: ...
```

Initial set of metrics:
- `tradem_uptime_seconds` (gauge, no labels).
- `tradem_change_log_seq_total` (gauge, no labels).
- `tradem_change_log_ring_size` (gauge, no labels).
- `tradem_idempotency_cache_size` (gauge, no labels).
- `tradem_import_sessions_active` (gauge, no labels).
- `tradem_presence_entries` (gauge, no labels).
- `tradem_rate_buckets_ip` (gauge, no labels).
- `tradem_rate_buckets_token` (gauge, no labels).
- `tradem_db_volume_free_fraction` (gauge, no labels).
- `tradem_audit_failures_total` (counter, no labels).
- `tradem_audit_alert_threshold_reached_total` (counter, no labels).
- `tradem_circuit_breaker_transitions_total` (counter, labels=`name, from, to`).
- `tradem_dead_letter_queue_size` (gauge, no labels).
- `tradem_jobs_started_total` (counter, label=`kind`).
- `tradem_jobs_completed_total` (counter, label=`kind`).
- `tradem_jobs_failed_total` (counter, label=`kind`).
- `tradem_logger_app_jsonl_size_bytes` (gauge, no labels).
- `tradem_logger_rpc_jsonl_size_bytes` (gauge, no labels).
- `tradem_logger_rotation_failures_total` (counter, no labels).
- `tradem_communication_connection_state` (gauge, labels=`role, state`).

### 14.3 LabelValidator

```
class LabelValidator(Protocol):
    def validate(self, labels: dict[str, str]) -> ValidationResult: ...

class ClosedListLabelValidator:
    """Restricts label values to closed list (PII-free, low-cardinality)."""

    def __init__(self, allowed: dict[str, frozenset[str]]):
        self._allowed = allowed

    def validate(self, labels: dict[str, str]) -> ValidationResult:
        for k, v in labels.items():
            if k not in self._allowed:
                return invalid(f'unknown label key {k}')
            if v not in self._allowed[k]:
                return invalid(f'label {k}={v} not in allowed set')
        return valid()
```

### 14.4 Snapshot consumer (preserves SRV-04)

```
class ChangeLogSnapshotProvider(Protocol):
    """Owned by Communication; consumed by Logging metrics renderer."""

    def snapshot(self) -> ChangeLogSnapshot: ...

@dataclass(frozen=True)
class ChangeLogSnapshot:
    seq: int
    ring_size: int
    persisted_seq: int
    captured_at: str

class MetricsSnapshotConsumer:
    """Calls source-layer Protocols to gather coherent snapshots."""

    def __init__(self, change_log_provider, db_volume_provider, ...):
        ...

    def snapshot(self) -> tuple[MetricSample, ...]:
        # Call each source's snapshot Protocol — they own their own locks.
        # Logging never acquires source-layer locks.
        ...
```

This preserves SRV-04 lock-pair: Communication's `change_log_provider.snapshot()` acquires `_persist_lock + _changes_lock` internally; Logging's renderer only consumes the typed snapshot.

### 14.5 OpenMetricsRenderer

```
class OpenMetricsRenderer:
    """Renders MetricSamples to OpenMetrics text format."""

    def render(self, samples: tuple[MetricSample, ...]) -> str:
        out = []
        for descriptor, sample in samples:
            out.append(f'# HELP {descriptor.name} {descriptor.help_text}')
            out.append(f'# TYPE {descriptor.name} {descriptor.type}')
            for labels, value in sample.values:
                label_str = self._format_labels(labels)
                out.append(f'{descriptor.name}{label_str} {value}')
        return '\n'.join(out) + '\n'
```

Output format: `text/plain; version=0.0.4; charset=utf-8` per METR-INV-04.

### 14.6 Per-role metrics

- Server: full set.
- Client: connection state + sink sizes + eventing subscriber failures.
- Standalone: combined.

### 14.7 Endpoint payload builder

```
class MetricsPayloadBuilder:
    """Invoked by Communication's /metrics route handler."""

    def __init__(self, snapshot_consumer: MetricsSnapshotConsumer, renderer: OpenMetricsRenderer):
        ...

    def build(self) -> str:
        samples = self._snapshot_consumer.snapshot()
        return self._renderer.render(samples)
```

Communication's `/metrics` route invokes this; sets content type `text/plain; version=0.0.4; charset=utf-8`; auth-gated per METR-INV-05.

### 14.8 No metrics backend

Per architecture §14.8 + §30.2:
- First-impl: in-process via `/metrics` endpoint only.
- No external collector / push gateway.
- External scraper (Prometheus etc.) MAY be configured operationally.

### 14.9 Forbidden in metrics

- ❌ Adding metric without registry update.
- ❌ Using PII / high-cardinality value as label.
- ❌ Reading internal locks from Communication code (must use snapshot Protocol).
- ❌ Metrics route definition in `logging_diagnostics/`.
- ❌ Metric value computed inside route handler (must come from registered source).

### 14.10 Acceptance for metrics

- [ ] SRV-04 lock-pair preserved (concurrent scrape never observes `seq > log_size`).
- [ ] Every metric in registry rendered with valid OpenMetrics syntax.
- [ ] Closed-list label values enforced (synthetic PII attempt rejected).
- [ ] `/metrics` requires auth (F-010 / METR-INV-05).
- [ ] Scrape returns `text/plain; version=0.0.4; charset=utf-8`.
- [ ] Missing source snapshot → metric omitted (NOT default 0).

---

## 15. Exception / Error Reporting Blueprint

> **Cross-references**: architecture §15 + §26. Preserves HOOK-INV-01..03 + Patch 1 #23.

### 15.1 ExcepthookInstaller

```
class ExcepthookInstaller:
    """Two-stage process-level excepthook installer.

    Per HOOK-INV-01: module-stage at import time; main-stage after bootstrap.
    """

    def __init__(self, redactor, structured_logger_factory, external_reporter, classifier):
        ...

    def install_module_stage(self) -> None:
        """Called at logging_diagnostics module import time.

        Minimal handler: logs CRITICAL, delegates to original. No structured adapter
        (sinks not yet up); no Sentry (not yet configured).
        """
        self._previous = sys.excepthook
        sys.excepthook = self._minimal_handler

    def install_main_stage(self) -> None:
        """Called by LoggingBootstrap after sinks + Sentry up.

        Replaces module-stage handler with full handler that classifies, logs structurally,
        forwards to external reporter, then delegates to previous (module-stage) handler.
        """
        self._previous_full = sys.excepthook
        sys.excepthook = self._full_handler

    def uninstall(self) -> None:
        """Called by LoggingBootstrap.stop() to restore prior handler."""
        sys.excepthook = self._previous

    def _minimal_handler(self, exc_type, exc_value, exc_tb):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_tb)
            return
        # Best-effort log to stderr; structured adapter not yet up.
        try:
            sys.stderr.write(f'CRITICAL early exception: {exc_type.__name__}\n')
        except Exception:
            pass
        # Delegate to original (often sys.__excepthook__).
        try:
            self._previous(exc_type, exc_value, exc_tb)
        except Exception:
            pass

    def _full_handler(self, exc_type, exc_value, exc_tb):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_tb)
            return
        try:
            classification = self._classifier.classify(exc_type)
            redacted_tb = self._redactor.redact_traceback(exc_tb)
            diag_id = DiagnosticIdGenerator.new()
            self._structured_logger.emit(
                level=classification.log_level,
                event_name=classification.event_name,
                message=str(exc_value),
                exception_type=exc_type.__name__,
                exception_message=self._redactor.redact_text(str(exc_value)),
                traceback=redacted_tb,
                diagnostic_id=diag_id,
            )
            if classification.report_externally:
                try:
                    self._external_reporter.capture(exc_type, exc_value, exc_tb)
                except Exception as e:
                    self._structured_logger.emit(
                        level='WARNING',
                        event_name='external_report.failed',
                        exception_type=type(e).__name__,
                    )
        finally:
            try:
                self._previous_full(exc_type, exc_value, exc_tb)
            except Exception:
                pass
```

### 15.2 KeyboardInterrupt preservation (HOOK-INV-02)

- Both stages check `issubclass(exc_type, KeyboardInterrupt)`; delegate to `sys.__excepthook__`.
- Never logged at CRITICAL.
- Never forwarded to Sentry.

### 15.3 Sentry forward never crashes (HOOK-INV-03 / Patch 1 #23)

- `external_reporter.capture(...)` wrapped in `try/except`.
- Forward failure → log WARNING + continue.
- Excepthook delegates to original last.

### 15.4 Classifier

```
class ErrorClassifier:
    def classify(self, exc_type: type) -> Classification: ...

@dataclass(frozen=True)
class Classification:
    log_level: Literal['DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL']
    event_name: str                        # e.g., 'error.version_conflict'
    report_externally: bool
```

Classification table (cross-reference architecture §15.4):

| Exception | Log level | Event name | External report? |
|-----------|-----------|------------|-------------------|
| `VersionConflictError` | WARNING | `error.version_conflict` | NO |
| `CaseNotFoundError` | INFO | `error.case_not_found` | NO |
| `RestoreWindowExpiredError` | WARNING | `error.restore_window_expired` | NO |
| `AuthenticationError` | WARNING | `error.auth.failed` | NO |
| `AuthorizationDeniedError` | WARNING | `error.authz.denied` | NO |
| `BackupRequiredError` | ERROR | `error.backup_required` | NO |
| `StaleSnapshotError` | WARNING | `error.stale_snapshot` | NO |
| `ImportFailedError` | ERROR | `error.import_failed` | YES |
| `CancellationError` | INFO | `error.cancelled` | NO |
| `DatabaseUnavailableError` | ERROR | `error.db_unavailable` | YES |
| `RetryBudgetExhaustedError` | ERROR | `error.retry_exhausted` | YES |
| `CircuitOpenError` | WARNING | `error.circuit_open` | NO |
| `TimeoutExhaustedError` | WARNING | `error.timeout_exhausted` | NO |
| `RateLimitExceededError` | WARNING | `error.rate_limited` | NO |
| `BodyTooLargeError` | WARNING | `error.body_too_large` | NO |
| `JsonPathologyError` | WARNING | `error.json_pathology` | NO |
| `EpochMismatchError` | WARNING | `error.epoch_mismatch` | NO |
| `CertificateMismatchError` | ERROR | `error.cert_mismatch` | YES (security) |
| `CommunicationUnavailableError` | WARNING (transient) / ERROR (sustained) | `error.comm_unavailable` | NO |
| `JobNotFoundError` | INFO | `error.job_not_found` | NO |
| `ServerInitError` | ERROR | `error.server_init` | YES |
| `LoggingSetupError` | CRITICAL (fatal handler) | `error.logging_setup` | NO (sinks not up) |
| `KeyboardInterrupt` | NEVER | — | NO |
| Unexpected `Exception` | CRITICAL | `error.unexpected` | YES |

### 15.5 Diagnostic_id generation

Per §9.9:
- For excepthook path: generated by `DiagnosticIdGenerator.new()` inside the handler.
- For typed-error path: generated by Communication error mapper or Application Service.
- Stored in wire envelope, server log, client log, user-visible message.

### 15.6 Background thread / job exceptions

Per Services & Jobs §22 + current scheduler Batch 07 / Snake.md 6.7:
- Logging exposes `JobExceptionAdapter` Protocol.
- WorkerPool wraps job execution; on exception calls `JobExceptionAdapter.report(exc_info, job_context)`.
- Adapter logs structured record + invokes `external_reporter.capture(...)` (after redaction).
- Re-raises to WorkerPool for retry / dead-letter decision.

### 15.7 Qt event-loop exceptions

- Qt's `QApplication.exceptHook` (if set) routed through Logging's full handler.
- Worker thread exceptions caught by outer try; routed to JobExceptionAdapter.

### 15.8 Forbidden in exception handling

- ❌ Excepthook that swallows KeyboardInterrupt.
- ❌ Excepthook that crashes (unhandled exception in handler itself).
- ❌ Excepthook that double-installs (idempotent).
- ❌ Excepthook that does NOT delegate to original.
- ❌ Logging that re-raises typed `ServiceError` without redaction.
- ❌ Logging that sends raw stack trace to UI.
- ❌ Logging that sends to External Reporter before redaction.

### 15.9 Acceptance for exception reporting

- [ ] HOOK-INV-01 two-stage installation.
- [ ] HOOK-INV-02 KeyboardInterrupt preserved (no log; original handler invoked).
- [ ] HOOK-INV-03 Sentry forward failure does not crash app.
- [ ] Test: typed `VersionConflictError` → log WARNING, no external report, UI gets `ErrorDisplay`.
- [ ] Test: unexpected `RuntimeError` → log CRITICAL, external report (after redaction), UI gets generic + `diagnostic_id`.
- [ ] Test: `LoggingSetupError` → fatal handler (MessageBoxW + exit); no Logging emit.
- [ ] Test: `diagnostic_id` differs per exception instance.
- [ ] Test: scheduler / WorkerPool exception → Logging emits + external report; job retry / dead-letter unaffected.

---

## 16. External Reporting / Sentry Blueprint

> **Cross-references**: architecture §16. Preserves SENT-INV-01..10 + F-008. Provider choice provisional pending §33 open question.

### 16.1 ExternalReporter Protocol

```
class ExternalReporter(Protocol):
    enabled: bool
    provider_name: str                    # 'sentry' / 'internal' / etc.

    def capture(
        self, exc_type: type, exc_value: BaseException, exc_tb: TracebackType,
        extra_context: dict | None = None,
    ) -> None: ...

    def flush(self, timeout_seconds: float) -> bool: ...

    def close(self) -> None: ...
```

### 16.2 SentryAdapter (first concrete)

```
class SentryAdapter:
    """ExternalReporter implementation backed by sentry_sdk.

    Preserves SENT-INV-01..10. Provider choice provisional pending §33.
    """

    def __init__(
        self,
        config: SentryAdapterConfig,
        redactor: Redactor,
        secret_provider: SecretProviderView,
        user_hash_provider: UserHashProvider,
        identity_context_provider: IdentityContextProvider,
    ):
        self._config = config
        self._redactor = redactor
        self._enabled = False
        self._init_outcome: SentryInitOutcome | None = None
        # Construction does NOT initialize the SDK — only initialize() does.
        # AST guard: no module-level sentry_sdk.init() call.

    def initialize(self) -> SentryInitOutcome:
        """Called by LoggingBootstrap.start().

        Outcome state machine per SENT-INV-10 (10 states).
        """
        # 1. Check Redactor available (fail-closed if missing per §16.13)
        if self._redactor is None:
            return SentryInitOutcome.failed(reason='redactor-unavailable')
        # 2. Check opt-in (SENT-INV-01)
        if not self._config.error_reporting_enabled:
            return SentryInitOutcome.skipped_disabled()
        if not self._config.sentry_dsn:
            return SentryInitOutcome.skipped_no_dsn()
        # 3. Check already-initialized
        if self._enabled:
            return SentryInitOutcome.already_enabled()
        # 4. Salt resolution (SENT-INV-05 / F-008)
        salt = self._resolve_salt()
        if salt is None:
            # Skip set_user (SENT-INV-06)
            user_id = None
        else:
            user_id = self._user_hash_provider.compute_user_hash(
                identity=self._identity_context_provider.current(),
                salt=salt,
            )
        # 5. Init SDK with kwargs (SENT-INV-03 / SENT-INV-09)
        try:
            sentry_sdk.init(
                dsn=self._config.sentry_dsn,
                release=self._config.app_version,
                environment=self._config.environment,
                traces_sample_rate=self._config.traces_sample_rate,
                send_default_pii=False,
                before_send=self._scrubber.scrub_event,
                max_breadcrumbs=self._config.max_breadcrumbs,
                include_local_variables=False,  # SENT-INV-03
                integrations=[
                    sentry_sdk.integrations.logging.LoggingIntegration(
                        level=logging.INFO,
                        event_level=logging.ERROR,
                    ),
                ],
            )
        except TypeError:
            # Older SDK fallback
            sentry_sdk.init(
                dsn=self._config.sentry_dsn,
                release=self._config.app_version,
                environment=self._config.environment,
                ...,
            )
        except Exception as e:
            return SentryInitOutcome.failed(reason=f'init:{type(e).__name__}')
        # 6. set_user (SENT-INV-06)
        if user_id is not None:
            try:
                sentry_sdk.set_user({'id': user_id})
            except Exception:
                pass  # SENT-INV-07: capture never crashes
        self._enabled = True
        return SentryInitOutcome.initialized()

    def capture(self, exc_type, exc_value, exc_tb, extra_context=None):
        if not self._enabled:
            return  # SENT-INV-01 opt-in
        try:
            with sentry_sdk.push_scope() as scope:
                if extra_context:
                    redacted_context = self._redactor.redact(extra_context)
                    for k, v in redacted_context.items():
                        scope.set_extra(k, v)
                sentry_sdk.capture_exception((exc_type, exc_value, exc_tb))
        except Exception:
            pass  # SENT-INV-07: capture never crashes

    def flush(self, timeout_seconds: float) -> bool:
        if not self._enabled:
            return True
        try:
            return sentry_sdk.flush(timeout=timeout_seconds)
        except Exception:
            return False

    def close(self) -> None:
        if self._enabled:
            try:
                sentry_sdk.Hub.current.close()
            except Exception:
                pass
            self._enabled = False
```

### 16.3 SentryAdapterConfig

```
@dataclass(frozen=True)
class SentryAdapterConfig:
    error_reporting_enabled: bool       # from Configuration
    sentry_dsn: str | None              # from Configuration (NOT raw)
    app_version: str                    # from Configuration
    environment: str                    # from Configuration; default 'development'
    traces_sample_rate: float           # from Configuration; default 0.1
    max_breadcrumbs: int                # from Configuration; default 30
    salt_env_var: str | None            # from Configuration; default 'TRADEM_SENTRY_SALT'
    salt_local_setting_key: str         # 'sentry_user_salt'
```

### 16.4 SentryInitOutcome state machine (SENT-INV-10)

```
class SentryInitOutcome:
    @staticmethod
    def failed_import(detail): ...
    @staticmethod
    def failed(reason): ...
    @staticmethod
    def already_enabled(): ...
    @staticmethod
    def deferred_config_error_latched(): ...
    @staticmethod
    def deferred_no_config_yet(): ...
    @staticmethod
    def deferred_config_error(detail): ...
    @staticmethod
    def skipped_disabled(): ...
    @staticmethod
    def skipped_no_dsn(): ...
    @staticmethod
    def initialized(): ...
    @staticmethod
    def skipped_initialize_noop(): ...

    @property
    def kind(self) -> str: ...
    @property
    def detail(self) -> str | None: ...
```

KNOWN LIMITATION inline tripwire (SENT-INV-10):
- `LoggingBootstrap` records previous outcomes; if a `failed:*` was followed by an `initialized`, log WARNING with `event_name='sentry.init.partial_state_warning'`.

### 16.5 Per-install salt (SENT-INV-05 / F-008)

```
class UserHashProvider:
    def __init__(
        self,
        config: SentryAdapterConfig,
        secret_provider: SecretProviderView,
        env_provider: EnvProviderView,
    ):
        ...

    def compute_user_hash(self, identity: IdentityContext, salt: str) -> str | None:
        if not salt or len(salt) < 16:
            return None  # SENT-INV-06: skip set_user
        raw = identity.user_hint  # safe identifier (e.g., OS user)
        return hashlib.sha256(f'{salt}:{raw}'.encode('utf-8')).hexdigest()[:16]
```

Salt resolution order (per architecture §16.8):
1. Env: `TRADEM_SENTRY_SALT` (≥ 16 chars).
2. SecretProvider: `sentry_user_salt`.
3. Generate `secrets.token_hex(32)` and persist via SecretProvider.

### 16.6 Public-literal salt forbidden (F-008)

- AST guard: no `'trademarkmonitor-v1'` or any string-literal salt in `external/`.
- AST guard test: `tests/external/test_F008_no_public_literal_salt.py`.

### 16.7 SentryScrubber (per §10.7)

`SentryScrubber` is a Logging-owned Redactor extension; defensive wrapper preserves SENT-INV-04. See §10.7 + §10.8.

### 16.8 Fail-closed if Redactor unavailable (architecture §16.13)

- If `Redactor` instance fails to construct OR Redactor module fails to import: `SentryAdapter.initialize()` returns `failed(reason='redactor-unavailable')`.
- `_enabled` remains False.
- `capture()` is no-op.

### 16.9 Sampling

- `traces_sample_rate=0.1` default (per current config).
- Configurable via Configuration.

### 16.10 Offline queue policy

Per architecture §16.12:
- NOT first-impl.
- SDK's in-memory queue (default behavior); events dropped on process exit if not yet sent.
- Documented as KNOWN LIMITATION.

### 16.11 User consent / enablement

Per architecture §16.15 + §30.5:
- Opt-in via Configuration `error_reporting_enabled`.
- UI may surface settings checkbox (UI's responsibility).
- Per-event consent dialogs deferred (open question §33).

### 16.12 Forbidden in external reporting

- ❌ Module-level `sentry_sdk.init()` call.
- ❌ `capture_exception(...)` invocation outside the SentryAdapter.
- ❌ Public-literal salt values.
- ❌ `set_user(...)` without successful salt resolution.
- ❌ Sending without Redactor in front.
- ❌ External reporting active when `error_reporting_enabled=False` OR DSN empty.
- ❌ Module-level `_enabled` mutation outside the adapter instance.

### 16.13 Acceptance for external reporting

- [ ] SENT-INV-01..10 each have a passing test.
- [ ] Test: opt-in disabled → `capture` is no-op.
- [ ] Test: scrubber crash → minimal placeholder event sent (SENT-INV-04).
- [ ] Test: salt missing → `set_user` skipped (SENT-INV-06).
- [ ] Test: public-literal salt → AST guard fails build.
- [ ] Test: Redactor missing at boot → SentryAdapter disabled, WARNING logged.
- [ ] Test: KNOWN LIMITATION warning emitted on `failed:* → initialized` sequence.
- [ ] Test: `capture` with KeyboardInterrupt → no-op.

---

## 17. Audit Observability Blueprint

> **هذا قِسم إِلزامي.** Cross-references: architecture §7. Per Manifest §4.1: Database owns audit storage; Logging owns alert mechanism. Preserves BUG-06 + F-15 + H-06 + F-07.

### 17.1 Boundary statement (mandatory)

- **Database** owns audit row persistence (`history_log` table; tombstone-survival; per-changed-field rows; atomic with business operation).
- **Logging** owns audit/forensics observability + failure alert taxonomy.
- **Application Services** request audit writes via approved Database contracts.
- **Logging never calls** `history_db.log` / `history_db.insert` / `history_log` SQL writes.

### 17.2 AuditFailureSubscriber (Semantic A — Database BUG-06 audit-write threshold)

> **Per Batch 19F semantic split**: this subscriber handles **Semantic A only** — Database BUG-06 audit-row WRITE threshold. Orphan-reconciliation alerts (Semantic B) are handled by a separate subscriber `OrphanReconciliationSubscriber` per §17.2-bis below; the two semantics MUST NOT be conflated into a single handler.

```
class AuditFailureSubscriber:
    """
    Subscribes to typed audit-related events published by Database.

    Handles Semantic A only (Batch 19F): audit-row WRITE threshold via BUG-06 atomic latch.
    Replaces the current alert mechanism in `modules/history_db.py:186-235` while
    preserving BUG-06 atomic latch + F-15 rollback-on-publish-failure + H-06 reset.
    """

    def __init__(
        self,
        event_subscriber: EventSubscriber,
        structured_logger: Logger,
        health_assessor: HealthAssessor,
        external_reporter: ExternalReporter,
        config: AuditAlertConfig,
    ):
        self._lock = threading.Lock()
        self._consecutive_failures: int = 0
        self._alert_shown: bool = False     # BUG-06 atomic latch
        # ...

    def start(self) -> None:
        self._sub_failed = self._events.subscribe(
            event_descriptor='audit.write_failed',
            handler=self._on_write_failed,
        )
        self._sub_succeeded = self._events.subscribe(
            event_descriptor='audit.write_succeeded',
            handler=self._on_write_succeeded,
        )
        self._sub_cleanup_skipped = self._events.subscribe(
            event_descriptor='audit.cleanup_skipped',
            handler=self._on_cleanup_skipped,
        )
        self._sub_cleanup_completed = self._events.subscribe(
            event_descriptor='audit.cleanup_completed',
            handler=self._on_cleanup_completed,
        )

    def _on_write_failed(self, event: EventInstance) -> None:
        with self._lock:
            self._consecutive_failures += 1
            self._logger.debug(
                'audit.write_failed',
                extra={'event_name': 'audit.write_failed', 'failure_count': self._consecutive_failures},
            )
            if self._consecutive_failures >= self._config.failure_alert_threshold:
                if not self._alert_shown:
                    self._alert_shown = True   # BUG-06 atomic latch
                    # Canonical event name per Cross-Cutting §6.1 + §6.6 (RCG-001 / F-006 reconciliation; Batch 11).
                    # Earlier draft name 'audit.alert_threshold_reached' REMOVED.
                    self._logger.error(
                        'audit_log.failure',
                        extra={'event_name': 'audit_log.failure',
                               'failure_count': self._consecutive_failures,
                               'threshold': self._config.failure_alert_threshold},
                    )
                    self._health_assessor.degrade('database.audit_alert', reason='audit-failure-threshold')

    def _on_write_succeeded(self, event: EventInstance) -> None:
        with self._lock:
            self._consecutive_failures = 0
            if self._alert_shown:
                self._alert_shown = False  # H-06 reset on success
                self._logger.info(
                    'audit.alert_cleared',
                    extra={'event_name': 'audit.alert_cleared'},
                )
                self._health_assessor.restore('database.audit_alert')

    def _on_cleanup_skipped(self, event: EventInstance) -> None:
        # F-07 streak counter
        with self._lock:
            self._consecutive_skips += 1
            if self._consecutive_skips >= self._config.cleanup_skip_alert_threshold:
                self._logger.warning(
                    'audit.cleanup_skipped_streak',
                    extra={'event_name': 'audit.cleanup_skipped_streak',
                           'skip_count': self._consecutive_skips},
                )
                self._health_assessor.degrade('database.cleanup_skip', reason='cleanup-skip-streak')

    def _on_cleanup_completed(self, event: EventInstance) -> None:
        with self._lock:
            self._consecutive_skips = 0
            # restore health if degraded
```

### 17.2-bis OrphanReconciliationSubscriber (Semantic B — Services/MaintenanceService Phase C orphan reconciliation; Batch 19F semantic split)

> **Per Batch 19F**: separate subscriber for `maintenance.orphan_reconciliation_failed` event published by Services/MaintenanceService when Phase C reconciliation finds surviving orphans. Strictly distinct from `AuditFailureSubscriber` per §17.2 — different event, different publisher, different payload, different remediation.

```
class OrphanReconciliationSubscriber:
    """
    Subscribes to maintenance.orphan_reconciliation_failed events published by
    Services/MaintenanceService Phase C reconciliation.

    Handles Semantic B only (Batch 19F): filesystem orphan reconciliation alert.
    Distinct from AuditFailureSubscriber (which handles Semantic A — audit-row
    write threshold via BUG-06 latch); the two semantics MUST NOT be conflated.
    """

    def __init__(
        self,
        event_subscriber: EventSubscriber,
        structured_logger: Logger,
        ui_notifier: UiNotifier | None,           # operator-actionable banner
    ):
        self._events = event_subscriber
        self._logger = structured_logger
        self._ui_notifier = ui_notifier

    def start(self) -> None:
        # Per Cross-Cutting §3.3 + §7.4.1 — symbolic constant required
        self._sub = self._events.subscribe(
            event_descriptors=(EventNames.MAINTENANCE_ORPHAN_RECONCILIATION_FAILED,),
            handler=self._on_orphan_reconciliation_failed,
            owner=self,
        )

    def _on_orphan_reconciliation_failed(self, event: EventInstance) -> None:
        payload = event.payload   # MaintenanceOrphanReconciliationFailedEvent
        # Per-orphan diagnostic log (each surviving orphan logged with phase + purge_run_id)
        for orphan in payload.stuck_folders:
            self._logger.warning(
                EventNames.MAINTENANCE_ORPHAN_RECONCILIATION_FAILED,
                extra={
                    'event_name': EventNames.MAINTENANCE_ORPHAN_RECONCILIATION_FAILED,
                    'purge_run_id': payload.purge_run_id,
                    'phase': payload.phase,                    # 'phase_a_dangling_folder' | 'phase_b_dangling_row'
                    'orphan_path': self._redactor.redact_text(str(orphan.path)),
                    'orphan_case_id_snapshot': orphan.case_id_snapshot,
                },
            )
        # UI banner (operator-actionable; non-blocking)
        if self._ui_notifier and len(payload.stuck_folders) > 0:
            self._ui_notifier.notify_operator(
                kind='orphan_reconciliation_failed',
                count=len(payload.stuck_folders),
                purge_run_id=payload.purge_run_id,
            )
```

**Acceptance for OrphanReconciliationSubscriber**:
- [ ] Test: Services publishes `maintenance.orphan_reconciliation_failed` with 3 stuck folders ⇒ subscriber emits 3 WARN log lines (one per orphan) + 1 UI banner.
- [ ] Test: payload `phase` field correctly threaded through to log extra (`'phase_a_dangling_folder'` OR `'phase_b_dangling_row'`).
- [ ] Static check: `OrphanReconciliationSubscriber` does NOT subscribe to `audit_log.failure` (Semantic A is `AuditFailureSubscriber`'s scope).
- [ ] Static check: `AuditFailureSubscriber` does NOT subscribe to `maintenance.orphan_reconciliation_failed` (Semantic B is `OrphanReconciliationSubscriber`'s scope).
- [ ] Static check: subscriber uses `EventNames.MAINTENANCE_ORPHAN_RECONCILIATION_FAILED` symbolic constant — never raw string literal (per Cross-Cutting §3.3 + §7.4.1).

### 17.3 AuditAlertConfig

```
@dataclass(frozen=True)
class AuditAlertConfig:
    failure_alert_threshold: int          # Default: 3 (preserves current _FAILURE_ALERT_THRESHOLD)
    cleanup_skip_alert_threshold: int     # Default: 3 (preserves current _CLEANUP_SKIP_ALERT_THRESHOLD)
```

### 17.4 BUG-06 atomic latch (preserved)

- `_alert_shown` flag wrapped under `_lock`.
- Single ERROR alert per consecutive-failure burst.
- On successful audit write, latch reset (H-06).

### 17.5 F-15 rollback-on-publish-failure

- If `_logger.error(...)` itself raises (sink exception), the latch state remains consistent: `with self._lock` + early `_alert_shown = True` ensures atomicity.

### 17.6 F-07 cleanup skip streak

- Same pattern: counter + threshold + health degradation.

### 17.7 No audit row writes from Logging

- AST + grep guards: zero `history_db` references in `logging_diagnostics/`.

### 17.8 Per-changed-field audit (Database concern)

- Logging records aggregate INFO once per business operation (`cases.updated extra={fields_changed: 3}`).
- Database writes 3 audit rows in TX (Application Service composes).
- Logging does NOT see per-row events.

### 17.9 CASE_RESTORED ≠ CASE_ADDED

- Subscribed events distinct.
- Logging emits distinct `event_name`s.

### 17.10 Notification action logging

- Application Service writes `notification_action` row in TX.
- Logging records `notification.action.recorded` event at INFO.

### 17.11 Forbidden in audit observability

- ❌ Logging code that calls `history_db.log(...)`.
- ❌ Logging code that writes `history_log` rows via raw SQL.
- ❌ Logging code that defines or modifies `history_log` schema.
- ❌ Logging code that owns the cleanup / retention purge of audit rows.
- ❌ Free-form audit log emission outside the typed event taxonomy.

### 17.12 Acceptance for audit observability

- [ ] Static check: zero `history_db` writes from `logging_diagnostics/`.
- [ ] Static check: zero `history_log` SQL strings.
- [ ] Test: BUG-06 atomic latch (concurrent failures → single alert; success resets).
- [ ] Test: H-06 reset on success.
- [ ] Test: F-07 cleanup skip streak.
- [ ] Test: per-changed-field audit (3 fields → 3 audit rows; Logging records aggregate INFO once).
- [ ] Test: CASE_RESTORED ≠ CASE_ADDED at log emission.

---

## 18. Change Log / Event Replay Observability Blueprint

> **Cross-references**: architecture §8. Per Manifest §4.7 + §4.13: Database owns persistence; Communication owns orchestration; Logging observes.

### 18.1 Boundary statement

- **Database** owns `change_log` row persistence.
- **Communication** owns `record_change` orchestration + replay protocol (SSE / `/changes`).
- **Logging** observes delivery / persistence failures + emits operational logs + exposes metrics via approved snapshot Protocol.
- **Logging never writes** `change_log` rows.

### 18.2 ChangeLogObserver

```
class ChangeLogObserver:
    """Subscribes to change-log events for observability."""

    def start(self) -> None:
        self._sub_invariant = self._events.subscribe(
            'change_log.invariant_violation',
            self._on_invariant_violation,
        )
        self._sub_persistence_failed = self._events.subscribe(
            'change_log.persistence_failed',
            self._on_persistence_failed,
        )
        self._sub_delivery_failed = self._events.subscribe(
            'change_log.delivery_failed',
            self._on_delivery_failed,
        )

    def _on_invariant_violation(self, event):
        # F-13 missing monotonic_ts
        self._logger.warning(
            'change_log.invariant_violation',
            extra={'event_name': 'change_log.invariant_violation',
                   'violation_type': event.payload.get('violation_type')},
        )
```

### 18.3 ChangeLogSnapshot consumer (preserves SRV-04)

Per §14.4:
- Communication exposes `ChangeLogSnapshotProvider` Protocol.
- Logging's metrics renderer calls `snapshot()` — Communication's implementation acquires `_persist_lock + _changes_lock` internally.
- Logging never acquires Communication locks directly.

### 18.4 F-13 monotonic_ts visibility

- Communication publishes `change_log.invariant_violation` event when `monotonic_ts` is missing.
- Logging subscribes; emits WARNING.

### 18.5 F-001 _persisted_seq invariant

- Communication's `current_change_seq()` reads `_persisted_seq` outside outer lock (per F-001 follow-up).
- Logging's metrics consumer reads via the snapshot Protocol; the value is consistent.

### 18.6 Full resync visibility

Per Communication §15:
- Communication publishes `full_resync_requested` event when SSE epoch mismatch detected.
- Logging subscribes; emits WARNING.

### 18.7 Event replay lag metric

Optional metric (open question §33):
- `tradem_change_log_replay_lag_seconds` (gauge) = time since last delivered seq vs. latest persisted seq.
- First impl: deferred unless operational need surfaces.

### 18.8 Forbidden in change-log observability

- ❌ Logging code that calls `record_change(...)`.
- ❌ Logging code that reads or writes `_change_log` deque.
- ❌ Logging code that manages `_change_seq`.
- ❌ Logging code that acquires `_persist_lock` / `_changes_lock` directly.
- ❌ Logging code that contains raw SQL for `change_log` table.

### 18.9 Acceptance for change-log observability

- [ ] Static check: zero `record_change(` calls from `logging_diagnostics/`.
- [ ] Static check: zero `_change_log` / `_change_seq` references.
- [ ] Test: SRV-04 lock-pair preserved at Communication snapshot Protocol.
- [ ] Test: F-13 missing `monotonic_ts` → WARNING log.
- [ ] Test: persistence failure event → ERROR log + health DEGRADED.
- [ ] Test: full_resync event → WARNING log.

---

## 19. Eventing Observer Blueprint

> **Cross-references**: architecture §19. Cross-Cutting Primitives §5–§7 (Eventing primitive). Logging is consumer-only; never publishes domain events.

### 19.1 EventSubscriberRegistry

```
class EventSubscriberRegistry:
    """Registers Logging's operational event subscribers at bootstrap.

    Subscribers are registered against typed EventDescriptors from Cross-Cutting Eventing.
    """

    def __init__(
        self,
        event_subscriber_factory: EventSubscriberFactory,
        redactor: Redactor,
        structured_logger: Logger,
        health_assessor: HealthAssessor,
        external_reporter: ExternalReporter,
        metric_registry: MetricRegistry,
    ):
        ...

    def start(self) -> None:
        # Register all closed-list operational event subscribers per arch §19.6.
        ...
```

### 19.2 Typed event subscriptions

Subscriptions are declared via `EventDescriptor` objects (NOT raw strings) per Cross-Cutting §5:

```
SUBSCRIBED_EVENTS: tuple[EventDescriptor, ...] = (
    CASES_ADDED,
    CASES_UPDATED,
    CASES_RESTORED,
    CASES_SOFT_DELETED,
    CASES_PURGED,
    IMPORT_STARTED,
    IMPORT_COMPLETED,
    IMPORT_FAILED,
    IMPORT_CANCELLED,
    JOB_STARTED,
    JOB_COMPLETED,
    JOB_FAILED,
    JOB_CANCELLED,
    NOTIFICATION_DISPATCH_COMPLETED,
    NOTIFICATION_DISPATCH_FAILED,
    NOTIFICATION_DISPLAY_REQUESTED,
    DEAD_LETTER_ADDED,
    DEAD_LETTER_DELIVERED,
    DEAD_LETTER_RETRY_SCHEDULED,
    CIRCUIT_BREAKER_OPENED,
    CIRCUIT_BREAKER_CLOSED,
    DB_HEALTH_DEGRADED,
    DB_HEALTH_RESTORED,
    SETTINGS_CHANGED,
    TOKEN_ROTATED,
    COMMUNICATION_CONNECTION_LOST,
    COMMUNICATION_CONNECTION_RESTORED,
    FULL_RESYNC_REQUESTED,
    BACKUP_CREATED,
    BACKUP_FAILED,
    DELETIONS_PURGED,
    AUDIT_WRITE_FAILED,
    AUDIT_WRITE_SUCCEEDED,
    AUDIT_LOG_FAILURE_THRESHOLD,
    CHANGE_LOG_INVARIANT_VIOLATION,
    SECURITY_AUTH_FAILED,
    SECURITY_CERT_MISMATCH,
    SECURITY_RATE_LIMIT_HIT,
    DR_DRILL_COMPLETED,
    DR_DRILL_FAILED,
)
```

### 19.3 Subscriber dispatch

Each subscriber:
1. Receives `EventInstance` from EventSubscriber dispatch.
2. Validates `event_id` for idempotency (per Cross-Cutting §5.11; first-impl logs each delivery).
3. Applies `Redactor.redact(payload)`.
4. Constructs `LogRecord` with appropriate `event_name` + `level` + `extra`.
5. Calls `structured_logger.emit(record)`.
6. Optionally updates metrics (counter increment / gauge set).
7. Optionally updates health (degrade / restore).

### 19.4 No business decisions in subscribers

- Subscribers MUST NOT call BL.
- Subscribers MUST NOT mutate state.
- Subscribers MUST NOT trigger retries / breaker decisions.
- Subscribers MUST NOT re-publish events.

### 19.5 Subscriber failure isolation

Per architecture §19.5 + Cross-Cutting §5.x:
- Each subscriber wrapped in `try/except`.
- Exception → `event_name='eventing.subscriber.failed'` ERROR log + `original_event_id` field.
- Other subscribers run independently.
- Logging's structured logger is the fallback path; if logger itself unavailable, silently absorb (no infinite recursion).

### 19.6 Event-to-log mapping (per architecture §19.6)

Already documented in §17 (audit), §18 (change_log), §22 (import/export), §23 (security). This section provides the consolidated subscriber registry for the remaining categories:

| Event | Level | Subscriber action |
|-------|-------|---------------------|
| `cases.added/updated/restored/soft_deleted/purged` | INFO | Log + metric (events count) |
| `notification.dispatch.completed/failed` | INFO/ERROR | Log + metric |
| `notification.display_requested` | DEBUG | Log only (UI handles display) |
| `dead_letter.*` | WARNING/INFO | Log + `tradem_dead_letter_queue_size` gauge update |
| `circuit_breaker.opened/closed/half_open` | ERROR/INFO/INFO | Log + counter increment + health update (§13) |
| `db.health.degraded/restored` | ERROR/INFO | Log + health update |
| `settings.changed` | INFO | Log (key only; no values) |
| `token.rotated` | INFO | Log (rotation_reason only) |
| `communication.connection.lost/restored` | WARNING/INFO | Log + connection-state metric |
| `backup.created/failed` | INFO/ERROR | Log + backup-status metric |
| `deletions.purged` | INFO | Log + purge counter |

### 19.7 Event payload redaction

- Even when Cross-Cutting Eventing emits already-typed payloads, the Logging subscriber applies `Redactor.redact(payload)` as defense in depth.
- `safe_context` dict on the LogRecord contains only redacted, closed-key fields.

### 19.8 Idempotency

- Per Cross-Cutting §5.11: every event has unique `event_id`.
- First-impl: log every delivery (operator can grep / dedupe externally).
- Future: subscriber-side dedup if cross-process re-delivery becomes problematic.

### 19.9 Forbidden in eventing observer

- ❌ Logging code that calls `event_bus.publish(...)`.
- ❌ Logging subscriber that mutates state.
- ❌ Logging subscriber without redaction.
- ❌ Logging subscriber that re-publishes.
- ❌ Logging implementing its own event bus.
- ❌ Subscriber wrapped in retry loop (Reliability owns retry).

### 19.10 Acceptance for eventing observer

- [ ] Test: each event in §19.2 has a registered subscriber.
- [ ] Test: subscriber exception → next subscriber still invoked.
- [ ] Test: Logging subscriber never publishes an event.
- [ ] Test: payload redaction applied (synthetic secret in payload → not in log).
- [ ] Test: F-13 missing `monotonic_ts` → `change_log.invariant_violation` event → WARNING.
- [ ] Test: BUG-06 atomic latch preserved.

---

## 20. Reliability Observer Blueprint

> **Cross-references**: architecture §20. Cross-Cutting Primitives §11–§17 (Reliability primitive). Logging never implements retry / breaker / timeout state.

### 20.1 ReliabilityObserver

```
class ReliabilityObserver:
    """Subscribes to Reliability events for operational logging + metrics."""

    def start(self) -> None:
        self._sub_retry_attempt = self._events.subscribe(
            'retry.attempt',
            self._on_retry_attempt,
        )
        self._sub_retry_exhausted = self._events.subscribe(
            'retry.exhausted',
            self._on_retry_exhausted,
        )
        self._sub_timeout = self._events.subscribe(
            'timeout.exhausted',
            self._on_timeout,
        )
        self._sub_breaker_opened = self._events.subscribe(
            'circuit_breaker.opened',
            self._on_breaker_opened,
        )
        # ... etc.
```

### 20.2 Reliability event mapping (per architecture §20.2)

| Event | Level | Subscriber action |
|-------|-------|---------------------|
| `retry.attempt` | DEBUG (configurable INFO) | Log with attempt_number, backoff_ms, error_class |
| `retry.exhausted` | ERROR | Log + (optional) external report |
| `timeout.exhausted` | WARNING | Log |
| `circuit_breaker.opened` | ERROR | Log + counter `tradem_circuit_breaker_transitions_total{name=,from=,to=open}` + health DEGRADED for breaker |
| `circuit_breaker.closed` | INFO | Log + counter + health restored |
| `circuit_breaker.half_open` | INFO | Log + counter |
| `retry.budget.exhausted` | ERROR | Log |
| `nested_retry.detected` | WARNING | Log (tripwire) |
| `failure.classified.permanent` | ERROR | Log |
| `failure.classified.transient` | DEBUG | Log |

### 20.3 Breaker state snapshot

- Each registered breaker has a `circuit_breaker.<name>` health check (per §13.5).
- Snapshot via Cross-Cutting Reliability's `CircuitBreakerSnapshotProvider` Protocol.
- Logging consumes; never acquires breaker locks.

### 20.4 Retry budget exhaustion

- Subscriber emits ERROR log with operation name + `correlation_id` + budget consumed.

### 20.5 Nested retry detection

- Cross-Cutting Reliability emits `nested_retry.detected` event when a retry-protected operation calls another retry-protected operation that retries.
- Logging emits WARNING.

### 20.6 Permanent vs transient failure logs

- Cross-Cutting classification → events `failure.classified.permanent` / `failure.classified.transient`.
- Logging records each at appropriate level.

### 20.7 No retry implementation in Logging

- AST + grep guards: no `for attempt in range(...)` loops in `logging_diagnostics/`.
- AST + grep guards: no `time.sleep(N)` blocking calls (except in `_RetryRotatingFileHandler` cooldown — exempted).

### 20.8 Forbidden in reliability observer

- ❌ Custom retry loops.
- ❌ Time.sleep blocking calls (except documented exemption).
- ❌ Re-classifying a failure (Reliability owns classification).
- ❌ Deciding to open / close a breaker (Reliability owns state machine).

### 20.9 Acceptance for reliability observer

- [ ] Test: each event in §20.2 has a registered subscriber.
- [ ] Test: `circuit_breaker.opened` → ERROR log + counter increment + health DEGRADED.
- [ ] Test: `retry.exhausted` → ERROR log.
- [ ] Test: nested retry → WARNING.
- [ ] Static check: no retry loops in Logging.
- [ ] Static check: no `time.sleep(N)` (except exempted).

---

## 21. Jobs / Scheduler / Worker Observability Blueprint

> **Cross-references**: architecture §21. Services & Jobs future §6 + §11 + §22. Logging never executes jobs.

### 21.1 JobObserver

```
class JobObserver:
    """Subscribes to job lifecycle events for operational logging + metrics."""

    def start(self) -> None:
        for descriptor in JOB_LIFECYCLE_EVENTS:
            self._events.subscribe(descriptor, self._handle)

    def _handle(self, event: EventInstance) -> None:
        record = self._build_log_record(event)
        self._structured_logger.emit(record)
        self._update_metrics(event)
```

### 21.2 Job event mapping (per architecture §21.1)

| Event | Level | Notes |
|-------|-------|-------|
| `job.started` | INFO | `job_id`, `kind`, `correlation_id` |
| `job.completed` | INFO | `job_id`, `kind`, `duration_ms` |
| `job.failed` | ERROR | `job_id`, `kind`, `error_class`, redacted error |
| `job.cancelled` | INFO | `job_id`, `kind`, reason |
| `job.timeout` | WARNING | `job_id`, `kind`, configured timeout |
| `scheduler.overlap.skipped/queued/spawned` | WARNING/INFO/DEBUG | Per scheduler policy |
| `scheduler.paused/resumed` | INFO | reason field |
| `scheduler.daily_reset.completed/failed` | INFO/ERROR | — |

### 21.3 Job duration logging

- `duration_ms` in `extra` for `job.completed`.
- Histogram metric NOT first-impl (open question §33).

### 21.4 Job-id + correlation-id

- Both populated automatically from `EventInstance` payload.
- Every per-job log record carries both.

### 21.5 Cancellation logging

Per Services & Jobs §22:
- Worker emits `job.cancelled` at next checkpoint after `CancelToken.request()`.
- Logging records at INFO.

### 21.6 Overlap policy violations

- Scheduler emits per-policy events.
- Logging records appropriately.

### 21.7 Backup / cleanup status

- Subscriptions to `backup.created/failed`, `cleanup.completed/skipped` (cross-reference §17 + §22).

### 21.8 Import / export progress

- Per architecture §21.9: Logging does NOT log every progress tick (high volume).
- Logs session-level events only (`import.session.started/completed/failed/cancelled`).

### 21.9 Dead-letter retry logs

Per architecture §21.10:
- `dead_letter.added/retry_scheduled/delivered/permanent_failure` events.
- Metric: `tradem_dead_letter_queue_size` gauge.

### 21.10 Logging never owns scheduler

- Static + grep guards.

### 21.11 Forbidden in job observability

- ❌ Logging executing a job.
- ❌ Logging deciding job retry.
- ❌ Logging modifying dead-letter queue.
- ❌ Logging acquiring scheduler internal locks.

### 21.12 Acceptance for job observability

- [ ] Test: each job lifecycle event has subscriber + log emission.
- [ ] Test: cancellation → `job.cancelled` INFO.
- [ ] Test: overlap-skipped → WARNING.
- [ ] Test: dead-letter events → expected logs + metric updates.
- [ ] Test: scheduler health check `scheduler.last_tick_at` reports current state.

---

## 22. Import / Export / File Diagnostics Blueprint

> **Cross-references**: architecture §22 + UI §12 + §13 + Services & Jobs future §11 + §12. Logging records technical context; never owns import logic, file writes, or business validation.

### 22.1 ImportExportObserver

```
class ImportExportObserver:
    """Subscribes to import / export session events."""

    def start(self) -> None:
        for d in IMPORT_EXPORT_EVENTS:
            self._events.subscribe(d, self._handle)
```

### 22.2 Import session events

| Event | Level | `extra` fields |
|-------|-------|------------------|
| `import.session.started` | INFO | `import_session_id`, `correlation_id`, `row_count_estimate`, `mapping_summary` (column counts only) |
| `import.session.completed` | INFO | `import_session_id`, `inserted`, `updated`, `skipped`, `statuses_added`, `duration_ms`, `backup_path` (tokenized) |
| `import.session.failed` | ERROR | `import_session_id`, `error_class`, redacted error, `backup_path` (tokenized) |
| `import.session.cancelled` | INFO | `import_session_id` |
| `import.validation.completed` | INFO | `import_session_id`, `error_count_by_type` (dict of code → count); never row content |
| `import.rollback.completed/failed` | INFO/ERROR | `import_session_id`, `reason` (redacted) |

### 22.3 Backup result visibility

- `backup.created` event → INFO with `backup_path` (tokenized) + `size_bytes`.
- `backup.failed` event → ERROR with redacted reason.
- Pre-import backup mandatory (Application Service / Database owns); Logging only records.

### 22.4 Cancellation visibility

- `import.session.cancelled` → INFO with `(0,0,0,0)` result (preserved per UI §13.11).
- Never logs the row contents that were rolled back.

### 22.5 Export events

| Event | Level | `extra` fields |
|-------|-------|------------------|
| `export.started` | INFO | `export_id`, `correlation_id`, `kind` (`excel`/`ical`), `filter_summary` |
| `export.completed` | INFO | `export_id`, `output_path` (tokenized), `row_count`, `duration_ms` |
| `export.failed` | ERROR | `export_id`, `error_class`, redacted error |
| `export.cancelled` | INFO | `export_id` |
| `export.formula_sanitized` | DEBUG | `export_id`, `count` (per defense, not attack) |

### 22.6 File staging errors

Per Services & Jobs UploadStagingService:
- `upload.staging.failed` → ERROR with redacted reason, `staging_id`.
- `upload.staging.success` → DEBUG with `staging_id`.
- Logging never reads / writes staged file content.

### 22.7 Path safety rejection logs

Per F-012 SMB invariant + Services & Jobs path safety:
- `path.traversal.rejected` event → security event log per §23.

### 22.8 Upload / download errors

Per Communication §17:
- `file.upload.failed` / `file.download.failed` → ERROR with extension, redacted error, file_size_bytes.

### 22.9 No raw file contents

- AST + grep guards: zero `read_bytes` / `read_text` of imported / exported files in `logging_diagnostics/`.
- Synthetic test: inject row data into event payload → not present in log (Redactor strips per `_SENSITIVE_KEYS`).

### 22.10 No raw Excel rows

Per architecture §11.12:
- Even at DEBUG level, raw rows are forbidden.
- Synthetic test: row in `extra={'row': {...}}` → key matched → `[redacted:row]`.

### 22.11 Forbidden in import / export observability

- ❌ Logging code that opens the imported file.
- ❌ Logging code that writes the export file.
- ❌ Logging emit including `row` / `case` / `payload` field at any level.
- ❌ Logging that bypasses `import_session_id` / `correlation_id` propagation.

### 22.12 Acceptance for import / export observability

- [ ] Test: import session events emit logs with redacted counts only.
- [ ] Test: synthetic row data → not present in log.
- [ ] Test: export completed log includes tokenized path.
- [ ] Test: backup_path tokenized.
- [ ] Test: F-012 SMB rejection → security event log.

---

## 23. Security Event Logger Blueprint

> **Cross-references**: architecture §23. Closed taxonomy; no secret values; generic external messages.

### 23.1 SecurityEventLogger

```
class SecurityEventLogger:
    """Records security events with closed taxonomy + redaction.

    Source layers (Communication / Identity / Configuration / Services) emit events;
    Logging records via this adapter.
    """

    def __init__(self, structured_logger, redactor, metric_registry):
        ...

    def record(self, event: SecurityEvent) -> None:
        record = self._build_record(event)
        self._structured_logger.emit(record)
        self._update_metrics(event)
```

### 23.2 SecurityEvent dataclass

```
@dataclass(frozen=True)
class SecurityEvent:
    name: Literal[
        'security.auth.failed',
        'security.authz.denied',
        'security.token.rotated',
        'security.token.revoked',
        'security.cert.mismatch',
        'security.pairing.failed',
        'security.rate_limit.hit',
        'security.body.too_large',
        'security.path.traversal_rejected',
        'security.diagnostic.access_denied',
        'security.admin.action',
        'security.suspicious_payload',
        'security.token.refresh.exhausted',
    ]
    severity: Literal['INFO', 'WARNING', 'ERROR']
    correlation_id: str | None
    request_id: str | None
    redacted_fields: dict[str, object]    # closed-list per event type; pre-redacted by source
```

### 23.3 Closed taxonomy enforcement

- AST guard: `name` field is a `Literal` (closed at type level).
- Adding a new event name requires architecture amendment.

### 23.4 Per-event redaction

Per architecture §23.4 — closed list per event:

| Event | Logged fields | Forbidden in log |
|-------|---------------|-------------------|
| `security.auth.failed` | `correlation_id`, IP, redacted username, error_code | Token, password |
| `security.authz.denied` | `correlation_id`, user_hash, action_attempted, role | Full identity context |
| `security.token.rotated` | `correlation_id`, user_hash, rotation_reason | Token values |
| `security.cert.mismatch` | `correlation_id`, expected_fingerprint_short (16 chars), actual_fingerprint_short | Full fingerprints |
| `security.pairing.failed` | `correlation_id`, IP, failure_reason | Invite token, HMAC |
| `security.rate_limit.hit` | `correlation_id`, IP/token_hash, bucket_name, count | Token value |
| `security.body.too_large` | `correlation_id`, IP, content_length, limit | Body content |
| `security.path.traversal_rejected` | `correlation_id`, attempted_path_pattern (sanitized) | Full attempted path |
| `security.admin.action` | `correlation_id`, user_hash, action, target_key | Setting value |
| `security.suspicious_payload` | `correlation_id`, IP, payload_size, depth | Payload content |
| `security.token.refresh.exhausted` | `correlation_id`, user_hash, attempt_count | — |

### 23.5 Generic external messages

- External-facing HTTP / UI messages MUST be generic (no "wrong username" vs "wrong password" distinction).
- Internal logs MAY contain detail (after redaction).
- Source layers (Communication / Identity) own the external message; Logging records internal log only.

### 23.6 Severity policy

- Independent of operational severity.
- WARNING for blocked attempts.
- ERROR for security-critical state (cert mismatch, refresh exhausted).
- INFO for normal expected outcomes (rotation, admin action).

### 23.7 Brute-force timing inference prevention

- Constant-time auth comparison: Communication's responsibility.
- Logging records do NOT include timing-sensitive details in external responses.
- Communication owns external response shape.

### 23.8 IP address handling

Per §11.3 + R4-8:
- IP recorded:
  - In audit rows (Database).
  - In security event logs.
  - NOT in arbitrary application logs.

### 23.9 Forbidden in security events

- ❌ Secret values in logs.
- ❌ Detailed external messages enabling brute-force.
- ❌ Free-form security event names outside closed list.
- ❌ Logging that decides authentication / authorization (Communication / Identity owns).
- ❌ Logging that swallows security events.

### 23.10 Acceptance for security events

- [ ] Test: each event in §23.2 has source-layer code path emitting it.
- [ ] Test: each event's logged fields contain no forbidden values.
- [ ] Test: external response messages are generic.
- [ ] Test: closed taxonomy enforced at type level.
- [ ] Test: admin action log present for each admin operation.

---

## 24. DR Drill / Backup Verification Observability Blueprint

> **Cross-references**: architecture §24. Per Manifest §4.14 (confirmed by Batch 16): execution owner is **Services & Jobs / MaintenanceService**. Logging owns verification reporting only.

### 24.1 Ownership statement

- **DR drill execution / orchestration / scheduling integration / result classification**: **Services & Jobs / MaintenanceService** per Manifest §4.14 (confirmed by Batch 16). Standalone Task Scheduler entry-point script may invoke MaintenanceService directly as legitimate process boundary.
- **Backup primitives** (backup/restore/checkpoint verification): Database future.
- **Lifecycle wiring** (start/stop of scheduled maintenance jobs, Task Scheduler entry registration): Lifecycle.
- **DR drill settings + schedule**: Configuration & Identity.
- **Logging's role**: observer + collector + report. Logging does NOT mutate backup files; does NOT run drill; does NOT execute SQL on backups.

### 24.2 DrObserver

```
from shared_primitives.events import EventNames

class DrObserver:
    """Subscribes to DR drill result events.

    Uses canonical symbolic-constants pattern per Cross-Cutting Blueprint §7.4.1.
    Raw string literals are forbidden at subscribe call sites per §3.3.
    """

    def start(self) -> None:
        self._sub_completed = self._events.subscribe(
            event_descriptors=(EventNames.DR_DRILL_COMPLETED,),
            handler=self._on_completed,
            owner=self,
        )
        self._sub_failed = self._events.subscribe(
            event_descriptors=(EventNames.DR_DRILL_FAILED,),
            handler=self._on_failed,
            owner=self,
        )
        self._sub_no_backup = self._events.subscribe(
            event_descriptors=(EventNames.DR_DRILL_NO_BACKUP,),
            handler=self._on_no_backup,
            owner=self,
        )

    def _on_completed(self, event):
        # LogRecord event_name mirrors the Eventing event_name → reuse the same
        # EventNames constant per Cross-Cutting Blueprint §7.4.1 closing note.
        self._logger.info(
            EventNames.DR_DRILL_COMPLETED,
            extra={
                'event_name': EventNames.DR_DRILL_COMPLETED,
                'smoke_tests_passed': event.payload.get('smoke_tests_passed'),
                'smoke_tests_failed': event.payload.get('smoke_tests_failed'),
                'backup_path': self._redactor.redact_text(event.payload.get('backup_path', '')),
            },
        )
        self._collector.record_summary(event.payload)
```

### 24.3 Verification guarantees preserved (per architecture §24.3)

The drill executor (whoever owns it per §33) MUST run 5 smoke tests and emit results in the event payload:
- `_check_integrity` — `PRAGMA integrity_check == 'ok'`.
- `_check_schema_version` — `>= MIN_SCHEMA_VERSION`.
- `_check_cases_not_empty` — `count >= 1`.
- `_check_fts_available`.
- `_check_join_with_statuses`.

### 24.4 Read-only verification (DRD-INV-01)

- Drill operates on a scratch copy.
- Backup file MUST NOT be mutated.
- Executor invariant; Logging asserts via outcome event payload (`read_only: true`).

### 24.5 Constant-memory copy (DRD-INV-02 / Snake.md 7.13)

- `shutil.copyfile` (constant memory).
- Executor invariant; payload `bytes_copied`.

### 24.6 WAL / SHM sibling copy + checkpoint TRUNCATE (DRD-INV-03 / DRD-INV-04 / Snake.md 7.12)

- Executor invariants; payload fields `wal_sibling_copied: true`, `checkpoint_truncate_ran: true`.

### 24.7 Distinct exit codes (DRD-INV-05)

- 0 = success → `dr_drill.completed`.
- 1 = test failure → `dr_drill.failed`.
- 2 = backup not found → `dr_drill.no_backup`.

### 24.8 DrDrillSummaryCollector

```
class DrDrillSummaryCollector(DiagnosticCollector):
    name = 'dr_drill_summary'
    timeout_seconds = 1.0

    def collect(self, ctx) -> CollectorResult:
        return CollectorResult(
            name=self.name,
            status='ok',
            payload={
                'last_drill_at': self._last_drill_at,
                'last_drill_status': self._last_drill_status,
                'smoke_tests_passed': self._smoke_tests_passed,
                'smoke_tests_failed': self._smoke_tests_failed,
                'bytes_copied': self._bytes_copied,
            },
            duration_ms=...,
            error=None,
        )
```

### 24.9 DrDrill health check

- `dr_drill.health` health check returns DEGRADED if `last_drill_status='failed'` OR `last_drill_at` older than threshold (configurable; default 7 days).
- UNHEALTHY only if explicitly configured to escalate.

### 24.10 DIAG-HTTPS tracer (preserves Manifest §4.15)

```
class HttpsTraceLogger:
    """Logging-owned semantics + cleanup condition for DIAG-HTTPS tracer.

    Installation hooks live in Lifecycle (process-wide) + Communication (ApiClient client-side).
    Both call into this single contract.
    """

    def log_violation(self, host: str, port: int, stack: str) -> None:
        self._logger.error(
            'communication.non_loopback_http_attempt',
            extra={
                'event_name': 'communication.non_loopback_http_attempt',
                'host': host,
                'port': port,
                'redacted_stack': self._redactor.redact_text(stack),
            },
        )

    @staticmethod
    def is_loopback(host: str) -> bool:
        return host in {'127.0.0.1', 'localhost', '::1'}
```

Cleanup condition + automated CI removal-gate (per Batch 14 / F-032 reconciliation):

**Removal condition** (when the tracer can be retired):
1. Zero `communication.non_loopback_http_attempt` events in production logs for ≥ 30 consecutive days OR
2. Root-cause analysis identifies the rogue caller AND code change removes the offending non-loopback HTTP call AND post-fix monitoring confirms zero violations for ≥ 14 days.

**Automated CI removal-gate-check** (`tests/ci/diag_https_removal_gate.py` — analogous to §28.8 compatibility-shim removal-gate):
- **Rule 1**: If `HttpsTraceLogger` class still exists in `logging/observers/` AND removal condition (above) is documented as met in this file → CI emits **WARNING**: "DIAG-HTTPS removal condition met; consider retiring the tracer".
- **Rule 2**: If retirement marker `DIAG-HTTPS-RETIRED-<date>` is added to this section AND `HttpsTraceLogger` class still exists → CI emits **ERROR** + build fails: "Retirement marker present but class still active; remove `HttpsTraceLogger` + install hooks in next batch".
- **Rule 3**: Quarterly review (CI cron job): emits **INFO** event `diag_https.review.due` with last-24h violation count + days-since-last-violation summary.

**Tracker location**: removal status tracked HERE (§24.10) — NOT in §33 generic open-questions list. The previous "Tracker per-§33" wording (Batch 14 reconciliation) is REMOVED; per §28.8 + this section's automated gate, removal status lives in the same section as the contract.

**Acceptance**:
- [ ] CI rule `diag_https_removal_gate` declared in §28.11.
- [ ] Retirement marker pattern (`DIAG-HTTPS-RETIRED-<date>`) reserved (NOT yet used).
- [ ] Quarterly review event registered in event registry (per §7).

### 24.11 Forbidden in DR / backup observability

- ❌ Logging code that opens / mutates `.db` backup files.
- ❌ Logging code that runs `PRAGMA` / SQL on backups.
- ❌ Logging code that uses `logging.basicConfig` to bypass Logging's structured adapter (current `dr_drill.py` does this; future executor MUST use Logging's structured adapter).
- ❌ Logging code that installs the DIAG-HTTPS tracer monkey-patch directly (installation hooks in Lifecycle / Communication; Logging owns semantics only).

### 24.12 Acceptance for DR / backup observability

- [ ] Test: `dr_drill.completed` event → INFO with smoke test summary.
- [ ] Test: `dr_drill.failed` event → ERROR + health DEGRADED.
- [ ] Test: `dr_drill_summary` collector returns last drill metadata (read-only).
- [ ] Test: drill executor read-only on backup files (separate test owned by drill owner).
- [ ] Test: Logging never writes to backup files (static check).
- [ ] Test: DIAG-HTTPS tracer logs violation via single Logging contract.

---

## 25. Diagnostic Endpoint Payload Builders Blueprint

> **Cross-references**: architecture §25. Per Manifest §4.13: Communication owns route + auth + transport; Logging owns payload schema + collector aggregation + redaction.

### 25.1 Payload builders

```
class HealthPayloadBuilder:
    """Invoked by Communication's /health route handler."""

    def __init__(self, health_assessor: HealthAssessor, redactor: Redactor):
        ...

    def build(self, ctx: HealthContext) -> HealthResponse:
        return self._health_assessor.assess(ctx)


class ReadinessPayloadBuilder:
    def build(self, ctx) -> ReadinessResponse:
        full = self._health_assessor.assess(ctx)
        return ReadinessResponse(
            status=full.status,
            init_error=full.init_error,
            timestamp=full.timestamp,
        )


class MetricsPayloadBuilder:
    def __init__(self, snapshot_consumer: MetricsSnapshotConsumer, renderer: OpenMetricsRenderer):
        ...

    def build(self) -> str:
        return self._renderer.render(self._snapshot_consumer.snapshot())


class DiagnosticPayloadBuilder:
    def __init__(self, collector_registry: CollectorRegistry, redactor: Redactor):
        ...

    def build(self, ctx: CollectionContext) -> DiagnosticSnapshot:
        results = self._collector_registry.collect_all(...)
        return DiagnosticSnapshot(
            schema_version=1,
            timestamp=now_iso(),
            collectors=results,
            ...,
        )


class DiagnosticBundleBuilder:
    def __init__(self, snapshot_builder, sink_registry, metrics_builder, redactor):
        ...

    def build(self, consent_recorded_at: str | None) -> DiagnosticBundle:
        snapshot = self._snapshot_builder.build(...)
        log_excerpts = self._capture_log_excerpts(...)
        metrics_snapshot = MetricsSnapshot(captured_at=now_iso(), text=self._metrics_builder.build())
        bundle = DiagnosticBundle(
            schema_version=1,
            snapshot=snapshot,
            recent_log_excerpts=log_excerpts,
            metrics_snapshot=metrics_snapshot,
            redaction_version=self._redactor.version(),
            bundle_size_bytes=...,
            user_consent_recorded_at=consent_recorded_at,
        )
        return self._enforce_size_cap(self._redactor.redact(bundle))
```

### 25.2 Communication's role

Per architecture §25.2 + Manifest §4.13:
- Communication's HTTP framework defines the routes.
- Each route handler invokes the Logging-owned payload builder.
- Communication owns: HTTP method + path + status code + Content-Type + auth + rate limiting.
- Logging owns: payload schema + redaction + collector aggregation + content correctness.

### 25.3 Auth gate (preserves F-010 + METR-INV-05 — canonicalized by Communication architecture §23.12, Batch 19C / FC-0004)

- **All five Logging-owned payload surfaces require bearer token auth** (Communication owns the auth tier — per Communication architecture §23.12.3 canonical Endpoint Access Matrix):
  - `/health` (combined detailed) — BEARER (HEALTH-INV-03 / F-010 preserved on the rich body).
  - `/api/v1/metrics` — BEARER (METR-INV-05 preserved). Configuration cannot relax.
  - `/api/v1/diagnostics` — BEARER-ADMIN.
  - `POST /api/v1/diagnostics/bundle` — BEARER-ADMIN.
  - `/ready` (deep readiness payload) — BEARER (when consumed via the rich `/health` rich-body path).
- **Public minimal probes (`/health/live` + `/health/ready`) are NOT Logging-owned payload surfaces** — they are Communication-internal closed-shape MINIMAL-STATUS bodies (per §23.12.2), carry NO sensitive fields, and do NOT invoke Logging's `HealthAssessor` or any other Logging-owned builder. Logging's redaction primitive does not need to apply to them because they carry nothing to redact.
- Logging's payload builders trust the route handler has authenticated.
- Logging never enforces auth.

### 25.4 Configuration-controlled enablement

- Per-endpoint flag: `endpoint.health.enabled`, `endpoint.metrics.enabled`, etc.
- Defaults conservative.
- Configuration provides via typed view.

### 25.5 UI interaction

Per UI §16 + §17:
- UI displays health status (consumes `/health` via Gateway).
- UI downloads diagnostic bundle via Settings → Support button.
- UI's bundle download flow records user consent before invoking the bundle builder.
- UI consumes diagnostic data via the `DiagnosticGateway` facade.

### 25.6 Redaction before exposure

Per §10 + §11.8 + §16.5:
- Every endpoint payload passes through Redactor before serialization.

### 25.7 Read-only enforcement

- All payload builders MUST NOT mutate state.
- Static check: AST analysis.

### 25.8 Forbidden in payload builders

- ❌ Logging code that defines a route.
- ❌ Logging code that performs auth.
- ❌ Logging code that mutates state from a payload builder.
- ❌ Endpoint payload that bypasses Redactor.
- ❌ Endpoint enabled without Configuration flag check.
- ❌ POST / PUT / DELETE endpoints under Logging payload contracts.

### 25.9 Acceptance for payload builders

- [ ] Test: `/health` route in `04_communication/`; payload from Logging-owned `HealthAssessor`.
- [ ] Test: `/metrics` route in `04_communication/`; renderer in `logging_diagnostics/`.
- [ ] Test: `/diagnostic` route in Communication; builder in Logging.
- [ ] Test: `/diagnostic/bundle` route in Communication; bundle builder in Logging.
- [ ] Test: each endpoint requires bearer auth.
- [ ] Test: `/metrics` auth + rate-limit bucket preserved.
- [ ] Test: payload builders are read-only.
- [ ] Test: Configuration flags toggle endpoint enablement.

---

## 26. User-Facing Error Boundary Blueprint

> **Cross-references**: architecture §26 + UI §19 + Communication §20.1. Logging records technical detail; UI shows safe message; Communication maps wire error.

### 26.1 Error envelope

```
@dataclass(frozen=True)
class WireErrorEnvelope:
    code: str                              # typed code from Communication §20.1
    message: str                           # user-safe message (locale-translated by UI)
    diagnostic_id: str                     # 8-16 hex
    retry_after_seconds: int | None = None
    details: dict | None = None            # redacted, optional
```

### 26.2 DiagnosticIdGenerator (per §9.9)

`DiagnosticIdGenerator.new()` produces 12 hex chars from UUID4.

### 26.3 Generation point

- For typed `ServiceError`: Communication's error mapper generates `diagnostic_id` when constructing wire envelope.
- For unexpected exception: excepthook generates `diagnostic_id` (per §15.5).

### 26.4 Server-side log record

Server logs include:
- `event_name='error.<code>'`.
- `level` per classification.
- `diagnostic_id` (matches wire envelope).
- `correlation_id` (chain).
- `exception_type`, `exception_message` (redacted), `traceback` (redacted).

### 26.5 Client-side log record

When client receives error envelope:
- UI logs `event_name='ui.error.displayed'` at INFO.
- `diagnostic_id` matches.
- `correlation_id` matches.
- `error_code` from envelope.

### 26.6 No raw stack trace to UI

- Wire envelope NEVER includes `traceback` field.
- UI envelope NEVER includes `traceback` field.
- For development environments: UI MAY show `error_class` for diagnostic; production MUST NOT.

### 26.7 Operator workflow

1. User provides `diagnostic_id`.
2. Operator: `grep '"diagnostic_id":"<id>"' app.jsonl`.
3. Single record returned with full technical detail.
4. Optionally extend to client log: same `diagnostic_id` appears.

### 26.8 Localization

Per UI §19.1 + Manifest §4.7:
- UI selects locale message based on `error.code`.
- Translation catalog owned by UI.
- Server-side `error.message` is default English fallback; UI overrides.

### 26.9 Forbidden in error envelope

- ❌ Sending raw stack trace to UI in production.
- ❌ UI rendering raw exception class name in production.
- ❌ Wire envelope without `diagnostic_id`.
- ❌ Logging without `diagnostic_id` for a user-surfaced error.
- ❌ Translating error messages on the server side.

### 26.10 Acceptance for error envelope

- [ ] Test: each typed `ServiceError` produces a wire envelope with `diagnostic_id`.
- [ ] Test: server log record has matching `diagnostic_id` (greppable).
- [ ] Test: client log record has matching `diagnostic_id`.
- [ ] Test: production wire envelope contains no `traceback` field.
- [ ] Test: development wire envelope MAY contain `error_class`; production MUST NOT.
- [ ] Test: `diagnostic_id` differs per error instance.

---

## 27. Marker / Incident Registry Blueprint

> **Cross-references**: architecture §27. `LOG-NN` namespace; deprecation rule; markers are NOT substitutes for tests.

### 27.1 MarkerRegistry

```
class MarkerRegistry:
    """In-memory registry of LOG-NN markers + cross-layer Manifest references."""

    def __init__(self, entries: tuple[MarkerEntry, ...]):
        self._by_id: dict[str, MarkerEntry] = {e.id: e for e in entries}
        # Validate no duplicate IDs at construction.

    def get(self, marker_id: str) -> MarkerEntry | None: ...

    def all(self) -> tuple[MarkerEntry, ...]: ...

@dataclass(frozen=True)
class MarkerEntry:
    id: str                                # 'LOG-12'
    status: Literal['active', 'deprecated', 'retired']
    description: str                       # one-line summary
    source_incident: str                   # link to current/ report or commit
    linked_test: str                       # 'tests/redaction/test_F008.py:test_per_install_salt'
    date_added: str                        # ISO 8601
    deprecation_date: str | None
```

### 27.2 Marker registry location

For first impl: registry data in `markers/marker_data.py` (Python tuple of MarkerEntry literals).

Per architecture §27.2 + open question §33: whether the registry consolidates into a global file is deferred.

### 27.3 Marker namespaces

- `LOG-NN` — Logging & Diagnostics owns.
- `DB-NN` — Database (cross-reference only; Logging never invents).
- `BL-NN` — Business Logic (cross-reference only).
- `CFG-NN` — Configuration & Identity (cross-reference only).
- `SVC-NN` — Services & Jobs (cross-reference only).
- `COM-NN` — Communication (cross-reference only).
- `UI-NN` — UI (cross-reference only).
- `LCH-NN` — Lifecycle (cross-reference only).

### 27.4 First-impl LOG-NN marker set (per architecture §27.8)

| Marker ID | Source | Status |
|-----------|--------|--------|
| LOG-01 | rotation cooldown 10 s + 3× emergency | active |
| LOG-02 | LoggingBootstrap idempotent | active (replaces LOG-INV-01/02) |
| LOG-03 | LoggingBootstrap fail-loud | active (replaces LOG-INV-03) |
| LOG-04 | At-least-one-observable sink | active (replaces LOG-INV-04) |
| LOG-05 | Side-effect-free import | active (replaces LOG-INV-09) |
| LOG-06 | RPC channel separation | active (replaces LOG-INV-06 / R2-6) |
| LOG-07 | LoggingSetupError NOT OSError | active (replaces LOG-INV-11) |
| LOG-08 | PIL silenced | active (replaces LOG-INV-08) |
| LOG-09 | threadName format | active (replaces R6-14) |
| LOG-10 | Sentinel at end | active (replaces MAIN-12) |
| LOG-SENT-01 | Opt-in policy | active (preserves SENT-INV-01) |
| LOG-SENT-02 | 6-layer scrub | active (preserves SENT-INV-02) |
| LOG-SENT-03 | include_local_variables=False | active (preserves SENT-INV-03) |
| LOG-SENT-04 | Defensive scrubber wrapper | active (preserves SENT-INV-04) |
| LOG-SENT-05 | Per-install salt + AST guard | active (preserves SENT-INV-05 / F-008) |
| LOG-SENT-06 | Skip set_user on salt failure | active (preserves SENT-INV-06) |
| LOG-SENT-07 | Capture never crashes | active (preserves SENT-INV-07) |
| LOG-SENT-09 | 256-char regex bound | active (preserves SENT-INV-09) |
| LOG-SENT-10 | KNOWN LIMITATION inline tripwire | active (preserves SENT-INV-10) |
| LOG-DIAG-01 | Transport-agnostic facade R7-5 | active |
| LOG-DIAG-02 | Path redaction longest-first / case-insensitive / idempotent | active |
| LOG-DIAG-03 | redact_text public surface F-008 | active |
| LOG-DIAG-05 | No business data in payload | active |
| LOG-DIAG-06 | Recursive walking | active |
| LOG-DIAG-07 | Non-string preservation | active |
| LOG-HEALTH-01 | Atomic init-error F-044 | active |
| LOG-HEALTH-02 | Init-error propagated R6-13 | active |
| LOG-HEALTH-03 | Auth-gated F-010 | active |
| LOG-HOOK-01 | Two-stage excepthook | active |
| LOG-HOOK-02 | KeyboardInterrupt preserved | active |
| LOG-HOOK-03 | Sentry forward never crashes | active |

### 27.5 Cross-layer marker citations (per architecture §27.5)

When Logging concerns reference a cross-layer invariant, cite Manifest entry, NOT a Logging marker:
- "Manifest §4.1 audit / AUDIT_LOG_FAILURE — BUG-06 atomic latch".
- "Manifest §4.7 change_log persistence".
- "Manifest §4.13 diag/metrics/health endpoints split".
- "Manifest §4.14 dr_drill ownership = Services & Jobs / MaintenanceService (confirmed Batch 16); Logging owns reporting only".
- "Manifest §4.15 DIAG-HTTPS tracer".
- "Manifest §5 row 'PII redaction'".
- "Manifest §5 row 'change_log persist-first' — SRV-04 / F-001".

### 27.6 No duplicate marker IDs

- AST guard: registry validates uniqueness at construction.
- CI: `tests/markers/test_no_duplicate_ids.py`.

### 27.7 Deprecation rule

When a marker's underlying invariant is no longer load-bearing:
1. `status='deprecated'` with date.
2. Keep entry in registry.
3. After 1 release cycle: `status='retired'`.
4. Retired markers remain forever (do NOT delete).

### 27.8 Mapping to tests

- Every `active` marker has `linked_test` field populated.
- CI: `tests/markers/test_active_markers_have_tests.py`.

### 27.9 Migration from existing marker chaos

Per architecture §3.2.6:
- Current marker namespaces (F-NN, R-NN, MAIN-NN, SENT-INV-NN, etc.) consolidate into LOG-NN namespace per §27.4.
- Cross-layer markers (F-044, R6-13, etc.) cite Manifest entries.
- Existing comments referencing old marker IDs are updated as part of migration step (see §30).
- Historical `current/` reports are NOT modified per Architecture Rules §7.3.

### 27.10 Forbidden in marker registry

- ❌ Reusing a retired marker ID.
- ❌ Adding a marker without a linked test (active status).
- ❌ Comment-only invariants.
- ❌ Inventing a new `LOG-NN` for a cross-layer concern.
- ❌ Modifying historical markers in `current/` reports.

### 27.11 Acceptance for marker registry

- [ ] Registry committed at `markers/marker_data.py`.
- [ ] Each `active` marker has linked test.
- [ ] No marker ID reuse (CI check).
- [ ] No `LOG-NN` markers outside Logging-owned files (CI grep).
- [ ] Cross-layer concerns cite Manifest entries.

---

## 28. Static / CI Enforcement Blueprint

> **Cross-references**: architecture §29. Forbidden patterns + module size + boundary imports + ContextVar discipline + audit script + closed-list audits.

### 28.1 Forbidden patterns (CI greps fail build)

| Pattern | Where | Reason | Tool |
|---------|-------|--------|------|
| `print(` (top-level) | Production code (excludes approved CLI scripts) | Use structured logger | grep |
| `logger.info(f"... {token}` (and similar f-string secret interpolation) | Logging consumers | Token interpolation bypasses Redactor | regex |
| `logger.exception(...)` without redacted context | Any code | Use Logging excepthook adapter | AST |
| `from modules import history_db` | `logging_diagnostics/` | Audit owned by Database | grep |
| `history_db.log(` | `logging_diagnostics/` | Database writes audit | grep |
| `record_change(` | `logging_diagnostics/` | Communication owns change_log | grep |
| `_change_log` | `logging_diagnostics/` | Communication owns ring | grep |
| Raw SQL string (`SELECT|INSERT|UPDATE|DELETE|CREATE|DROP`) | `logging_diagnostics/` | Read-only via approved view | regex |
| `from utils import app_config` | `logging_diagnostics/` | Configuration boundary | grep |
| `from utils import settings_db` | `logging_diagnostics/` | Configuration boundary | grep |
| `from utils import setting_keys` | `logging_diagnostics/` | Configuration boundary | grep |
| `from utils import secret_store` | `logging_diagnostics/` | SecretProvider boundary | grep |
| `os.environ.get(` | `logging_diagnostics/` (except in approved bootstrap consumers) | Configuration boundary | grep |
| `getpass.getuser(` | `logging_diagnostics/` (except in IdentityContext consumer) | IdentityContext via Configuration | grep |
| `from PyQt6` | `logging_diagnostics/` | Server headless | grep |
| Sentry `before_send` without scrubber | Sentry adapter | Pre-send redaction | AST |
| `traces_sample_rate` not from Configuration | Sentry adapter | Configuration-driven | AST |
| `for attempt in range(` retry loops | `logging_diagnostics/` | Reliability owns | AST |
| `time.sleep(N)` blocking | `logging_diagnostics/` (except rotation cooldown) | Non-blocking primitives | AST |
| `globals()['_logger_initialized']` | Anywhere | Eliminated | grep |
| Module-level `_enabled = True/False` | `logging_diagnostics/` | Encapsulated | grep |
| New `tradem_*` metric without registry update | Codebase | Closed list | registry diff |
| New `_SENSITIVE_KEYS` entry without AST guard update | Codebase | Closed list | AST diff |
| New `event_name` outside taxonomy | `logging_diagnostics/` | Closed list | registry diff |
| Public-literal salt | `logging_diagnostics/external/` | F-008 | AST |
| `sentry_sdk.init` at module import | `logging_diagnostics/external/` | Bootstrap-only | AST |
| Diagnostic collector mutating state | `logging_diagnostics/diagnostics/collectors/` | Read-only | AST |
| `event_bus.publish` from Logging | `logging_diagnostics/` | Consumer-only | grep |
| `_RemoteModule` instantiation | `logging_diagnostics/` | Manifest §6 anti-pattern | grep |
| `@app.get` / `@router.get` / route decorator | `logging_diagnostics/` | Communication owns routes | grep |
| Sink path hardcoded | `logging_diagnostics/` (except defaults) | Configuration-driven | grep |
| ContextVar read as authority | Anywhere | Migration-only at boundary middleware + Logging adapter | AST |
| Duplicate marker ID | Codebase | §27.6 | registry diff |

### 28.2 Module size enforcement

- Per-file warning: > 500 lines.
- Per-file failure: > 800 lines.
- Forces decomposition.

### 28.3 Boundary import enforcement

`import-linter` config:
- `logging_diagnostics/` does NOT import `01_ui/`.
- `logging_diagnostics/` does NOT import `02_database/` (typed read-only views only).
- `logging_diagnostics/` does NOT import `04_communication/server.rpc_app` directly.
- `logging_diagnostics/` does NOT import `04_communication/modules.api_client` directly.
- `logging_diagnostics/` does NOT import `business_logic/`.
- `logging_diagnostics/diagnostics/collectors/` does NOT import mutating Repository methods.

### 28.4 Visual change detection

Not applicable to Logging (no visuals); cross-reference UI §29.4.

### 28.5 ContextVar discipline (cross-reference Communication §27.6 + UI §29.5)

- Writes allowed only in Communication's request middleware + Logging's correlation adapter.
- Reads outside boundary middleware + Logging adapter ⇒ flagged migration-only.

### 28.6 Diagnostic collector read-only enforcement

- AST analysis of collector files.
- Detect mutation calls.

### 28.7 Audit script integration (preserves AUD-INV-01..04)

The current audit script (`scripts/audit_temporary_diagnostics.py`) MUST continue to run in CI:
- Exit 0 = clean.
- Exit 1 = findings.
- main.py NOT exempt.
- No `# noqa` escape hatch.

### 28.8 Compatibility shim removal gate

Per §4.8:
- CI runs `removal-gate-check`:
  - If any non-`compatibility/` file references legacy patterns: build fails.
  - If `compatibility/` exists AND removal condition met: build emits warning; merge requires explicit acknowledgment.

### 28.11 DIAG-HTTPS tracer removal gate (Batch 14 / F-032 reconciliation)

Per §24.10:
- CI runs `diag_https_removal_gate`:
  - **Rule 1 (warning)**: `HttpsTraceLogger` class exists in `logging/observers/` AND §24.10 cleanup condition documented as met → emit WARNING.
  - **Rule 2 (build-fails-error)**: §24.10 contains retirement marker `DIAG-HTTPS-RETIRED-<date>` AND `HttpsTraceLogger` class still active → emit ERROR + fail build.
  - **Rule 3 (quarterly-info)**: cron-scheduled event `diag_https.review.due` with last-24h violation count + days-since-last-violation summary.
- Acceptance: §24.10 acceptance items + this CI gate's automated invocation in CI pipeline.
- The previous "Tracker per-§33" wording is RETIRED — removal status tracked in §24.10 alongside the contract (NOT in §33 generic open-questions).

### 28.9 Forbidden in static / CI

- ❌ Disabling a CI check without explicit approval marker.
- ❌ Adding a forbidden pattern to allow-list without approval.
- ❌ AST guard regression.

### 28.10 Acceptance for static / CI

- [ ] Each row in §28.1 covered by a CI rule.
- [ ] CI fails build on any forbidden pattern.
- [ ] Module size warnings + failures enforced.
- [ ] `import-linter` config enforced.
- [ ] AST guards for closed-list changes.
- [ ] ContextVar discipline enforced.
- [ ] Audit script runs in CI.
- [ ] Removal gate enforced.

---

## 29. Testing Blueprint

> **Cross-references**: architecture §28. Categories: unit, integration, redaction, security, failure-injection, contract, static / CI grep, diagnostics snapshot, client/server correlation smoke.

### 29.1 Test categories

| Category | Description | Where |
|----------|-------------|-------|
| **Unit** | Per-function logic (Redactor, Classifier, Renderer, ID generators) | `tests/unit/logging/` |
| **Integration** | Bootstrap + sinks + collectors end-to-end | `tests/integration/logging/` |
| **Redaction** | Scrubber correctness + AST guards + fuzz | `tests/redaction/` |
| **Security** | Security event taxonomy + no-secret-in-log | `tests/security/logging/` |
| **Failure-injection** | Sink failure, Redactor crash, collector exception | `tests/failure_injection/logging/` |
| **Contract** | Per Protocol (HealthCheck, DiagnosticCollector, ExternalReporter, Logger) | `tests/contract/logging/` |
| **Static / CI** | grep + AST + import-linter | `tests/static/logging/` |
| **Diagnostics snapshot** | Read-only verification + payload schema | `tests/diagnostics/` |
| **Client/server correlation smoke** | End-to-end correlation_id chain | `tests/integration/correlation/` |

### 29.2 Per-guarantee test matrix

| Guarantee | Test type | What it proves | Required before coding? |
|-----------|-----------|-----------------|--------------------------|
| Side-effect-free imports | Static | No file system / network on import | YES |
| Fail-loud bootstrap | Integration | LoggingSetupError raised on init failure | YES |
| At-least-one-observable sink | Integration | Bootstrap fails if all sinks fail | YES |
| No duplicate handlers | Concurrency | 100-thread `start()` race produces single handler set | YES |
| App / RPC log separation | Integration | RPC log message NOT in `app_jsonl` | YES |
| Rotation retry | Failure-injection | Simulate file lock; rotation succeeds within budget | YES |
| Structured schema validation | Unit + integration | Synthetic LogRecord passes validator | YES |
| No secrets in logs | Redaction + AST | Closed list applied; AST guard enforces | YES |
| Redactor recursive walk | Redaction | Nested dict/list/tuple all redacted | YES |
| `redact_text` public | Static / AST | Public surface preserved | YES |
| Sentry scrubber fail-closed | Failure-injection | Scrubber crash → minimal placeholder | YES |
| Tracebacks scrubbed | Redaction | Frame locals dropped; paths tokenized | YES |
| Correlation propagation | Smoke | client→server→job→event chain | YES |
| Diagnostic collectors read-only | Diagnostics + AST | State byte-equal pre/post | YES |
| Diagnostic bundle redacted | Redaction | Synthetic secret → `[redacted:*]` | YES |
| Health degraded when DB unavailable | Failure-injection | Mock DB collector → UNHEALTHY | YES |
| `init_error` atomicity | Concurrency | Concurrent set/clear/read consistent | YES |
| Metrics no PII labels | Static | Synthetic high-cardinality rejected | YES |
| Audit writes not done by Logging | Static | Zero `history_db` writes from Logging | YES |
| Change_log writes not done by Logging | Static | Zero `record_change` calls from Logging | YES |
| Event subscriber failure isolated | Failure-injection | One subscriber raises; others run | YES |
| Circuit breaker transition observed | Integration | Event → ERROR log + counter | YES |
| Retry exhaustion observed | Integration | Event → ERROR log | YES |
| DR result observed not executed | Integration | Logging records event; backup file unchanged | YES |
| F-008 logger mkdir | Integration | Import does not create LOGS_DIR | YES |
| F-008 sentry per-install salt | Static | Public-literal salt → AST guard fails | YES |
| F-008 redact_text public | Static | Public surface preserved | YES |
| F-002 / F-003 LoggingSetupError | Integration | Bootstrap failure → typed error → fatal handler | YES |
| F-044 atomic init_error | Concurrency | Consistent status+reason | YES |
| R6-13 init_error propagation | Integration | `/rpc` 503 + `/health` UNHEALTHY | YES |
| F-010 endpoint auth | Integration | Unauth → 401 | YES |
| R2-6 RPC channel separation | Integration | RPC NOT in app_jsonl | YES |
| R6-14 threadName | Integration | Multi-threaded records carry distinct threadName | YES |
| MAIN-12 idempotent setup | Integration | Second `setup_logging` no-op | YES |
| MAIN-13 Sentry threads frame scrub | Redaction | `event['threads']` frame locals overwritten | YES |
| SRV-04 metrics lock-pair | Concurrency | Concurrent scrape never observes `seq > log_size` | YES |
| LOG-01 rotation cooldown | Integration | Throttled at 10 s; emergency at 3× | YES |
| Snake.md 7.17 rotation resilience | Failure-injection | Windows file lock → succeeds within budget | YES |
| Snake.md 7.18 thread-safe init | Concurrency | 100 threads → single handler set | YES |
| Snake.md 7.14 frame-locals stripped | Redaction | Exception with `row` local → no row content | YES |
| Snake.md 7.15 defensive scrubber | Failure-injection | Scrubber raises → placeholder, NOT drop, NOT leak | YES |
| Snake.md 7.13 constant-memory copy | Integration | DR drill verifies `shutil.copyfile` | YES |
| Snake.md 7.12 WAL+SHM siblings | Integration | DR drill copies + checkpoint TRUNCATE | YES |
| F-13 monotonic_ts visibility | Integration | Missing `monotonic_ts` event → WARNING | YES |
| F-001 _persisted_seq read | Integration | `current_change_seq()` consistent | YES |
| F-01 R3 SHOW-SPY env-gated | Integration | `TRADEM_SHOW_SPY` unset → no SPY logs | YES |
| DIAG-INV-04 best-effort collectors | Failure-injection | One collector raises; snapshot complete | YES |
| DIAG-INV-05 no business data | Static + integration | Diagnostic payload contains no business field values | YES |
| DIAG-INV-06 recursive walking | Redaction | Nested all redacted | YES |
| DIAG-INV-07 non-string preservation | Redaction | Pass through unchanged | YES |
| AUD-INV-01..04 audit script | Integration | Process-level runs; main.py NOT exempt | YES |
| DRD-INV-01 read-only | Integration | DR drill leaves backup byte-equal | YES |
| HOOK-INV-01 two-stage excepthook | Integration | Module + main both work | YES |
| HOOK-INV-02 KeyboardInterrupt preserved | Integration | Original handler invoked | YES |
| HOOK-INV-03 Sentry forward safe | Failure-injection | Capture raises → no crash | YES |
| BUG-06 atomic latch | Concurrency | Concurrent failures → single alert | YES |
| H-06 reset on success | Integration | Audit success → latch reset | YES |
| F-07 cleanup skip alert | Integration | Streak ≥ 3 → DEGRADED | YES |
| Audit failure rollback display | Integration | BUG-02 / BUG-03 preserved | YES |

### 29.3 Test infrastructure

- **MockEventSubscriber**: records subscriptions; allows synthetic event publication.
- **MockExternalReporter**: records captured exceptions for assertion.
- **MockTypedView**: provides synthetic Database / Communication / etc. snapshot data.
- **JsonlSchemaValidator**: validates each emitted record.
- **AstGuardLibrary**: shared with current `tests/test_F008_*` patterns; extended for closed-list audits.
- **FuzzLibrary**: feeds randomized inputs to Redactor.
- **BootstrapTestHarness**: spawns subprocess with controlled environment.
- **DrDrillTestHarness**: temp directory + synthetic backup.

### 29.4 Per-test detail level

- Each test names the marker it verifies.
- Each test asserts a single invariant.
- MarkerRegistry `linked_test` field references the test.

### 29.5 Acceptance for testing blueprint

- [ ] Per row in §29.2: at least one passing test in appropriate category.
- [ ] MarkerRegistry `linked_test` field complete for active markers.
- [ ] Synthetic closed-list audit passes.
- [ ] Client/server correlation smoke runs in CI.
- [ ] Failure-injection suite covers each load-bearing failure mode.

---

## 30. Migration Sequencing Blueprint

> **Cross-references**: architecture §32.6 + §3.5. user's stored memory: `current/` is preserved; new code goes alongside old until per-step migration retires legacy.

### 30.1 Migration principles

1. **One concern at a time**. Don't refactor the entire Logging surface in one commit.
2. **Behavior preservation per step**. Each step ends with a test suite covering the migrated behavior; deviation = revert.
3. **Static checks per step**. CI rules added as each migrated component lands.
4. **Tests per step**. Per-component acceptance tests pass before next step starts.
5. **Backing implementation continuity**. Legacy paths gated behind `compatibility/` shims.
6. **Removal gates**. `compatibility/` retires once gate condition met.

### 30.2 Step order (high-level)

| Step | Component / change | Depends on | Behavior change? |
|------|--------------------|------------|---------------------|
| 0 | Build static check infrastructure | none | NO |
| 1 | Create `logging_diagnostics/` skeleton (empty packages + Protocol stubs) | Step 0 | NO |
| 2 | Define structured `LogRecord` dataclass + JSONL serializer | Step 1 | NO (additive) |
| 3 | Implement `Redactor` + `redact_text` + AST guards (re-export from compatibility wrapper for legacy callers) | Step 2 | NO (legacy `utils/diagnostic.redact_text` continues to work) |
| 4 | Define `Sink` Protocol + `JsonlFileSink` + `RotatingFilePolicy` | Step 3 | NO (sinks not yet attached) |
| 5 | Implement `LoggingBootstrap` + `InitState` + fatal handler | Steps 1–4 | NO (not yet invoked by Lifecycle) |
| 6 | Implement `LoggerFactory` + `StructuredLogger` (compatibility-bridged with existing `logging.getLogger`) | Steps 1–5 | NO (existing call sites unaffected) |
| 7 | Implement `CorrelationContext` + `DiagnosticIdGenerator` + ContextVar adapter | Step 6 | NO (additive) |
| 8 | Implement `ExcepthookInstaller` (two-stage) | Step 7 | NO (not yet installed) |
| 9 | Implement `ExternalReporter` Protocol + `SentryAdapter` (NOT yet invoked) | Step 8 | NO |
| 10 | Implement `DiagnosticCollector` Protocol + `CollectorRegistry` | Step 7 | NO |
| 11 | Implement `DiagnosticPayloadBuilder` + `DiagnosticBundleBuilder` (NOT yet wired to Communication) | Step 10 | NO |
| 12 | Implement `HealthCheck` Protocol + `HealthAssessor` + per-role component registration | Step 7 | NO |
| 13 | Implement `MetricRegistry` + `OpenMetricsRenderer` + `MetricsSnapshotConsumer` | Step 12 | NO |
| 14 | Implement `EventSubscriberRegistry` + audit / change_log / eventing observers | Steps 6 + 12 | NO |
| 15 | Implement `ReliabilityObserver` | Step 14 | NO |
| 16 | Implement `JobObserver` + `ImportExportObserver` | Step 15 | NO |
| 17 | Implement `SecurityEventLogger` | Step 16 | NO |
| 18 | Implement `DrObserver` + `DrDrillSummaryCollector` + `HttpsTraceLogger` | Step 17 | NO |
| 19 | Implement `MarkerRegistry` + populate first-impl LOG-NN entries | Step 1 | NO |
| 20 | Wire Lifecycle to invoke `LoggingBootstrap.start()` first; install excepthook; pass through to existing `setup_logging` for compat | Steps 5–8 | YES (Logging bootstrap path becomes authoritative) |
| 21 | Wire Communication to invoke Logging-owned payload builders for `/health`, `/metrics`, `/diagnostic`, `/diagnostic/bundle`; remove `_build_*` from `rpc_app.py` | Steps 11–13 + 20 | YES (route handler now invokes Logging) |
| 22 | Wire all Application Services + Repositories + Communication to publish typed events that Logging subscribes to | Step 14 | YES (Database publishes audit events; current inline `AUDIT_LOG_FAILURE` removed from `history_db.py`) |
| 23 | Remove `_global_excepthook` + `_maybe_initialize_sentry` + DIAG-HTTPS tracer + SHOW-SPY tracer from `main.py`; replace with Logging adapter invocations | Steps 8 + 9 + 18 + 20 | YES (main.py simplifies) |
| 24 | Migrate DR drill executor location per §33 open question (Operations / Lifecycle / MaintenanceService); Logging continues observing | Step 18 + open question resolution | YES (drill ownership moves) |
| 25 | Retire `compatibility/legacy_logger_bridge.py` + `legacy_diagnostic_bridge.py` + `legacy_sentry_bridge.py` once all consumers migrated | Steps 20–23 | YES (legacy retired) |
| 26 | Marker registry consolidation: replace inline marker comments with LOG-NN registry references | Step 19 | YES (comments updated; behavior unchanged) |
| 27 | Full redaction / security test suite + fuzz + closed-list audit baseline | Step 3 | NO (verification) |
| 28 | Client / server correlation smoke runs in CI | Steps 7 + 14 + 21 | NO (verification) |
| 29 | `app_log_legacy` text sink retirement (per §30.11) | Steps 4 + 20 + consumer migration | YES (sink retired) |
| 30 | Final removal of `utils/logger.py` + `utils/sentry_setup.py` + `utils/diagnostic.py` + `scripts/dr_drill.py`'s `logging.basicConfig` bypass | Steps 25–29 | YES (legacy files deleted) |

Each step is its own commit (or sequence of commits) with passing CI.

### 30.3 What must be proven before moving on

For each step:
- All acceptance tests for that step pass.
- All static checks added in that step pass.
- All previous step tests still pass (no regression).
- Visual check (where applicable; not for Logging which has no visuals) passes.
- Reviewer signs off.

### 30.4 Lifecycle ordering dependency

- Steps 20 + 21 + 22 + 23 require Lifecycle composition root to invoke Logging at the right point.
- If Lifecycle/future is not yet designed when these steps land: temporary scaffolding in `main.py` invokes `LoggingBootstrap.start()` directly (similar to current pattern); migrated to Lifecycle composition once Lifecycle/future lands.

### 30.5 Open question dependencies

- Step 24 depends on §33 open question (DR drill ownership).
- Step 9 depends on §33 open question (external reporting provider) — but `ExternalReporter` Protocol is provider-agnostic, so SentryAdapter can ship as first concrete and replaced later.

### 30.6 Backing implementation continuity

Per architecture §31.9:
- Current `utils/logger.py` etc. remain operational throughout migration.
- `compatibility/legacy_logger_bridge.py` re-exports `setup_logging`, `LOG_PATH`, `RPC_LOG_PATH`, `get_log_size_info`, `LoggingSetupError` to existing call sites — backed by the new `LoggingBootstrap` once it's wired (Step 20+).
- `compatibility/legacy_diagnostic_bridge.py` re-exports `redact_text`, `fetch` from new Redactor + DiagnosticGateway.
- `compatibility/legacy_sentry_bridge.py` re-exports `initialize`, `capture_exception` from new SentryAdapter.

### 30.7 Migration acceptance

- [ ] Each step lands as its own commit with passing CI.
- [ ] Per-step acceptance tests pass.
- [ ] Static checks added in each step active for next.
- [ ] No regression in previous-step tests.
- [ ] `compatibility/` retired (Step 25) after gate condition met.
- [ ] Final cleanup (Step 30) verified — no legacy modules remain.

---

## 31. Forbidden Implementation Patterns

> **Cross-references**: architecture §29 + Manifest §6 + per-component "Forbidden in X" subsections. Consolidated reference for CI rules.

### 31.1 Cross-layer boundary violations

- ❌ Logging writing audit rows (`history_db.log` / `history_log` SQL).
- ❌ Logging writing change_log rows (`record_change` / raw SQL).
- ❌ Logging opening DB transactions (`BEGIN` / `COMMIT` / `ROLLBACK`).
- ❌ Logging defining HTTP routes (`@app.get` / `@router.get`).
- ❌ Logging rendering UI (PyQt6 imports, dialogs, widgets).
- ❌ Logging calling BL (`business_logic.X(...)`).
- ❌ Logging implementing retry / circuit breaker.
- ❌ Logging owning scheduler / WorkerPool.
- ❌ Logging executing DR drill.

### 31.2 Diagnostic violations

- ❌ Diagnostic collector mutating state.
- ❌ Diagnostic bundle including raw `.db` files.
- ❌ Diagnostic bundle including raw Excel rows.
- ❌ Diagnostic bundle including raw attachment files.
- ❌ Diagnostic bundle bypassing Redactor.
- ❌ Collector without timeout.
- ❌ Collector running unbounded.

### 31.3 Redaction violations

- ❌ External reporter sending before redaction.
- ❌ Raw secrets in logs (token, password, salt, private key).
- ❌ Raw business field values in logs.
- ❌ Raw import rows in logs.
- ❌ Raw exception traceback in any sink without redaction.
- ❌ Sink that bypasses Redactor.
- ❌ Conditional skip ("if level == DEBUG, skip redaction").
- ❌ New `_SENSITIVE_KEYS` entry without AST guard update.

### 31.4 Metrics violations

- ❌ High-cardinality metrics labels.
- ❌ PII as metric label value (case_id, trademark_name, app_no, country, IP, user input).
- ❌ Adding metric without registry update.
- ❌ Metric value computed inside route handler.
- ❌ Reading source-layer internal locks.

### 31.5 Marker violations

- ❌ Duplicate marker IDs.
- ❌ Reusing retired marker ID.
- ❌ Adding marker without linked test.
- ❌ Comment-only invariants.
- ❌ Inventing `LOG-NN` for cross-layer concern (cite Manifest instead).

### 31.6 ContextVar violations

- ❌ ContextVars as identity authority.
- ❌ Reading ContextVars outside boundary middleware + Logging correlation adapter.

### 31.7 Module-level state violations

- ❌ Module-level globals as authoritative state (`_logger_initialized`, `_enabled`, `_release`, `_init_error`, `_SENTRY_INIT_LAST_OUTCOME`).
- ❌ `globals()['_logger_initialized'] = True` mutation.
- ❌ Manual `globals()[...]` writes.

### 31.8 Sink / retention violations

- ❌ Unbounded log retention.
- ❌ Silent logging setup failure.
- ❌ `mkdir LOGS_DIR` at module load.
- ❌ Hardcoded log paths.
- ❌ Direct `RotatingFileHandler` outside Logging.
- ❌ Sink retention deleting backup `.db` files.

### 31.9 External reporting violations

- ❌ Sentry enabled without opt-in.
- ❌ Sentry init at module import.
- ❌ Public-literal salt.
- ❌ `set_user(...)` without successful salt resolution.
- ❌ Sending without Redactor.
- ❌ Module-level `_enabled` mutation outside adapter.

### 31.10 Excepthook violations

- ❌ Excepthook that swallows KeyboardInterrupt.
- ❌ Excepthook that crashes (uncaught exception in handler).
- ❌ Excepthook double-installation (must be idempotent).
- ❌ Excepthook that does NOT delegate to original.
- ❌ Logging that re-raises typed `ServiceError` without redaction.
- ❌ Logging that sends raw stack trace to UI.

### 31.11 Endpoint violations

- ❌ Logging defining FastAPI / Flask / aiohttp route.
- ❌ Logging performing auth.
- ❌ Logging mutating state from a payload builder.
- ❌ Endpoint payload bypassing Redactor.

### 31.12 Audit violations

- ❌ Logging code that calls `history_db.log(...)`.
- ❌ Logging code that writes `history_log` rows.
- ❌ Logging code that defines or modifies `history_log` schema.
- ❌ Database code that owns the audit alert taxonomy (alert mechanism = Logging).

### 31.13 Change_log violations

- ❌ Logging code that calls `record_change(...)`.
- ❌ Logging code that reads or writes `_change_log` deque.
- ❌ Logging code that manages `_change_seq`.
- ❌ Logging code that acquires `_persist_lock` / `_changes_lock` directly.

### 31.14 Acceptance for forbidden patterns

- [ ] Each entry above mapped to a CI rule (§28).
- [ ] Each entry has at least one test demonstrating the rule fires.
- [ ] Each entry's rationale traceable to architecture / current/ historical lessons.

---

## 32. Decisions Made in This Blueprint

| Decision | Choice | Why | Risk | Acceptance test |
|----------|--------|-----|------|------------------|
| **Module layout** | `Code/logging_diagnostics/` package with 13 sub-packages (bootstrap/logging/sinks/redaction/correlation/diagnostics/health/metrics/external/observability/markers/endpoints_payloads/compatibility) | Maps cleanly to architecture §3.1 + §4.1 + §4.18 ownership; clear single-owner per package | Initial complexity | §4.10 acceptance |
| **LoggingBootstrap** | Single class with private `_initialized` + `_lock` | Replaces module-level globals; preserves LOG-INV-01..04 | Lifecycle wiring required | §5.12 acceptance |
| **Sink registry** | Closed-list registry (`app_jsonl`, `rpc_jsonl`, `console_human`, `external_reporter`, `legacy_text` transitional) | Preserves R2-6 separation; explicit composition; no implicit handlers | Migration for legacy text consumers | §6.13 acceptance |
| **JSONL structured logging** | Python `logging` foundation + `StructuredAdapter` producing JSONL machine sink + optional human console | Easier parse / test / redact / support; preserves ergonomics; minimal toolkit churn | Migration of existing call sites | §9.16 acceptance |
| **Python logging compatibility** | Existing `logging.getLogger(__name__)` continues; `LoggerFactory` is additive; static check escalates post-migration | Avoids breaking 50+ files in one step; backward compat | Compatibility burden until migration completes | §8.14 acceptance |
| **Redactor** | Single `Redactor` with secret patterns + path map + free-text scrub + traceback scrub + Sentry scrubber + AST guards | Single source of truth; defense-in-depth; preserves DIAG-INV / SENT-INV-NN | Closed list maintenance | §10.17 acceptance |
| **Diagnostics registry** | Typed `DiagnosticCollector` Protocol + `CollectorRegistry`; per-layer registration; read-only enforced | Removes V-LCH-01 (rpc_app dependency); collector failure isolation | Initial scaffolding for each layer | §11.15 acceptance |
| **Health assessor** | `HealthAssessor` aggregator + per-component `HealthCheck` Protocol + `InitState` adapter | Removes V-LCH-03; preserves F-044 atomic init_error; per-role registration | InitState lock coordination | §13.11 acceptance |
| **Metrics renderer** | `MetricRegistry` + `MetricsSnapshotConsumer` (calls source-layer snapshot Protocols) + `OpenMetricsRenderer` | Removes V-LCH-02; preserves SRV-04 lock-pair via snapshot Protocol | Closed metric list maintenance | §14.10 acceptance |
| **Exception reporting** | Two-stage `ExcepthookInstaller` + `ErrorClassifier` + diagnostic_id assignment | Preserves HOOK-INV-01..03 + Patch 1 #23 chain; consolidates `main.py` excepthook | Lifecycle integration | §15.9 acceptance |
| **External reporter / Sentry** | Provider-agnostic `ExternalReporter` Protocol; `SentryAdapter` is first concrete; opt-in; fail-closed if Redactor missing | Preserves SENT-INV-01..10; provider switch reversible (per §33 open question) | Sentry SDK still required for first impl | §16.13 acceptance |
| **Correlation context** | `CorrelationContext` dataclass + `CorrelationProvider` Protocol + boundary-only ContextVar adapter | Preserves Communication §11.10 corrected; explicit IdentityContext authority | Migration of ContextVar reads outside boundary | §9.11 acceptance |
| **Audit observability** | `AuditFailureSubscriber` with BUG-06 atomic latch + H-06 reset + F-07 streak | Removes V-LCH-04; Manifest §4.1 split preserved; Database publishes events | Database publishes typed events | §17.12 acceptance |
| **Change_log observability** | `ChangeLogObserver` subscribes to delivery / persistence / invariant events; metrics via Communication snapshot Protocol | Removes Logging from change_log writes; preserves SRV-04 / F-001 / F-13 | Communication implements snapshot Protocol | §18.9 acceptance |
| **Eventing observer** | `EventSubscriberRegistry` registers closed-list subscribers; Logging never publishes domain events | Single-direction consumption; subscriber failure isolation | Cross-layer events must be typed | §19.10 acceptance |
| **Reliability observer** | `ReliabilityObserver` subscribes to retry / breaker / timeout events; Logging never owns retry | Single-direction observation | Cross-Cutting Reliability publishes events | §20.9 acceptance |
| **Security event logger** | Closed `SecurityEvent` taxonomy + `SecurityEventLogger`; severity independent of operational severity; generic external messages | No brute-force timing leakage; closed list at type level | Source layers must emit per taxonomy | §23.10 acceptance |
| **DR observer** | `DrObserver` subscribes to drill-result events; `DrDrillSummaryCollector` exposes status; execution owner = open per §33 | Logging never executes drill; preserves DRD-INV-NN as observed fields | Drill executor location open | §24.12 acceptance |
| **Endpoint payload builders** | `HealthPayloadBuilder` / `MetricsPayloadBuilder` / `DiagnosticPayloadBuilder` / `DiagnosticBundleBuilder` invoked by Communication routes | Removes V-LCH-01..03; Manifest §4.13 split | Communication route wiring required | §25.9 acceptance |
| **Marker registry** | LOG-NN namespace + closed-list MarkerRegistry + cross-layer Manifest citation rule + deprecation | Removes marker chaos; uniqueness enforced; cross-layer cited not invented | Migration of inline marker comments | §27.11 acceptance |
| **Static checks** | Closed-list grep + AST + import-linter + audit script + AST guards on closed lists | Prevents boundary violations + secret leaks before code lands | CI scope grows | §28.10 acceptance |
| **Migration sequence** | 30-step sequence with `compatibility/` shims + per-step CI gates; backward-compat preserved | One concern at a time; behavior preservation per step; no big-bang | Step ordering must be respected | §30.7 acceptance |

---

## 33. Remaining Open Questions

> **Cross-references**: architecture §30. Only genuinely unresolved questions; each with why-not-decidable + what resolves + blocks-coding status + owner.

### 33.1 Exact external reporting provider

**Why not decidable now**: §16.1 retains Sentry as first-impl concrete. Whether Sentry remains long-term is a separate operational decision (cost, privacy, data residency).

**What resolves**: operational decision; Manifest §7.4 amendment when decided.

**Blocks coding?**: NO — `ExternalReporter` Protocol is provider-agnostic; SentryAdapter is first concrete; switch is reversible.

**Owner**: Operations + Logging.

### 33.2 Exact metrics backend

**Why not decidable now**: §14.8 keeps metrics in-process. Whether to add Prometheus / OpenTelemetry / custom collector is operational.

**What resolves**: scaling needs + operator preference + monitoring infrastructure.

**Blocks coding?**: NO — first impl exposes `/metrics` endpoint (text format); external collector can scrape.

**Owner**: Operations + Logging.

### 33.3 Diagnostic bundle format if not final

**Why not decidable now**: §12.6 specifies JSON. Whether to compress (gzip), bundle as zip, or use Protobuf / MessagePack is open.

**What resolves**: support workflow needs; operator feedback.

**Blocks coding?**: NO — JSON acceptable initial; format can evolve via schema_version.

**Owner**: Logging + Operations.

### 33.4 DR drill final execution owner — RESOLVED by Batch 16

**Resolution (Manifest §4.14 — confirmed by Batch 16)**: DR drill **execution / orchestration / scheduling integration / result classification** is owned by **Services & Jobs / MaintenanceService**. Multi-layer split:
- Database owns backup/restore/checkpoint verification primitives (consumed by MaintenanceService).
- Lifecycle owns wiring/start/stop of scheduled maintenance jobs (Task Scheduler entry registration).
- Configuration & Identity owns DR drill settings + schedule.
- Logging & Diagnostics owns reporting + diagnostics + observability output (verification/reporting flavor only, NOT execution).
- Standalone Task Scheduler entry-point script (current `scripts/dr_drill.py`) MAY invoke MaintenanceService directly as legitimate process boundary.

**Blocks coding?**: NO — owner confirmed. Logging's observability path is independent of executor and can be implemented per §24. Drill executor moves to Services & Jobs / MaintenanceService.

### 33.5 Health endpoint access level

**Why not decidable now**: §25.1 + Configuration future may surface different endpoints to different audiences. `/health` typically auth-gated; `/diagnostic/bundle` admin-only by default.

**What resolves**: operational policy + legal / privacy review.

**Blocks coding?**: NO — Configuration flag enables/disables per endpoint; defaults conservative.

**Owner**: Operations + Configuration.

### 33.6 Exact log retention duration

**Why not decidable now**: §17.6 specifies 30 days default. Server may retain longer (compliance); client shorter (disk space).

**What resolves**: operator policy + disk-space telemetry.

**Blocks coding?**: NO — 30 days acceptable initial; configurable.

**Owner**: Operations + Configuration.

### 33.7 Whether client logs can be uploaded to server

**Why not decidable now**: client-side error / diagnostic data may need centralized collection. Upload mechanism (Communication endpoint? Sentry? Manual support bundle?) open.

**What resolves**: support workflow design + privacy review.

**Blocks coding?**: NO — first impl: client logs stay local + per-user-consent diagnostic bundle export via UI; centralized upload future.

**Owner**: Operations + UI + Communication.

### 33.8 Automated screenshot capture in diagnostics

**Why not decidable now**: §11.11 excludes screenshots by default. Whether UI has a "send screenshot with bundle" feature requires UX + privacy review.

**What resolves**: UX decision + privacy review.

**Blocks coding?**: NO — first impl excludes screenshots.

**Owner**: UX + Logging + UI.

### 33.9 Marker registry global file vs per-layer section

**Why not decidable now**: §27.2 keeps registry in this file. Whether to consolidate into global `MARKER_REGISTRY.md` open.

**What resolves**: maintenance experience + reviewer feedback.

**Blocks coding?**: NO — per-layer section sufficient initially.

**Owner**: Governance + Logging.

### 33.10 Cross-process notification flow first-release timing

**Why not decidable now**: depends on Communication SSE landing + Services & Jobs cross-process emitter. Logging's audit / change_log / notification observer paths are independent of this. UI's cross-process notification timing note is a related cross-reference, not a Logging-owned decision.

**What resolves**: Communication SSE + Services emitter landing.

**Blocks coding?**: NO for Logging — observer paths land regardless of dispatch flow timing.

**Owner**: UI + Services & Jobs + Communication.

### 33.11 `app_log_legacy` text sink retirement

**Why not decidable now**: Step 29 sequencing depends on consumer migration progress.

**What resolves**: per-consumer migration audit.

**Blocks coding?**: NO — sink retirement is mechanical.

**Owner**: Logging implementation.

### 33.12 Whether `rpc.log` separate channel survives long-term

**Why not decidable now**: per Manifest §7.4 open. Separation preserved per R2-6, but whether it remains a separate sink or becomes a tagged subset open.

**What resolves**: operator preference + log-volume telemetry.

**Blocks coding?**: NO — separate sink known-good default.

**Owner**: Logging implementation + Operations.

---

## 34. Review Notes Before Coding

> **Cross-references**: architecture §31 + spec §34.

### 34.1 Logs are not audit

Do not write `history_log` rows from Logging. Audit storage = Database. Audit alert mechanism = Logging.

### 34.2 Diagnostics are read-only

A diagnostic collector that mutates state = architectural violation. Read-only via approved typed views only.

### 34.3 Redaction first

No sink, no external reporter, no diagnostic bundle receives unredacted payloads. Redaction happens BEFORE any output.

### 34.4 Correlation is explicit

Use `request_id` / `correlation_id` / `event_id` / `job_id` / `import_session_id` / `diagnostic_id`. Do NOT rely on hidden ContextVars as authority. ContextVars are migration-only at boundary middleware + Logging correlation adapter.

### 34.5 Logging observes; it does not decide

No business rules. No retry decisions. No scheduling. No UI rendering. No HTTP routing. No audit semantics decisions.

### 34.6 Communication exposes endpoints

Logging provides safe payloads via `HealthPayloadBuilder`, `MetricsPayloadBuilder`, `DiagnosticPayloadBuilder`, `DiagnosticBundleBuilder`. Communication owns HTTP routes + auth + transport.

### 34.7 Lifecycle invokes bootstrap

Logging defines `LoggingBootstrap.start()/.stop()`. Lifecycle controls when. Logging never owns boot ordering.

### 34.8 External reporting is gated

If Redactor / Configuration / consent is not safe, disable external reporting. Fail-closed > fail-leaky.

### 34.9 Markers are not tests

Every active marker has a linked test. Comment-only invariants are forbidden.

### 34.10 Backward compatibility during migration

Existing `logging.getLogger(__name__)` continues to work. `compatibility/` shims preserve current call sites until per-step migration retires them.

### 34.11 Static checks first

Step 0 of migration: build static check infrastructure. Each step adds CI rules.

### 34.12 Acceptance for review notes

- [ ] All review notes (§34.1–§34.11) read by implementation team before any code lands.
- [ ] Review notes referenced in PR templates / code review checklists.

---

## 35. Closure

### 35.1 Status

This Logging & Diagnostics Implementation Blueprint is **ready for review**.

### 35.2 What this blueprint produced

- Concrete package / module layout under `Code/logging_diagnostics/` with 13 sub-packages tied to architecture decisions.
- Concrete Protocol shapes for `LoggingBootstrap`, `Logger`, `Sink`, `Redactor`, `DiagnosticCollector`, `HealthCheck`, `MetricDescriptor`, `ExternalReporter`, `EventSubscriber-consumer`, `ReliabilityObserver`, `JobObserver`, `ImportExportObserver`, `SecurityEventLogger`, `DrObserver`, `HttpsTraceLogger`.
- Concrete LogRecord schema (closed-list standard fields + closed `event_name` taxonomy).
- Concrete `_SENSITIVE_KEYS` closed list + path token map + free-text scrub + Sentry 6-layer scrub with defensive wrapper.
- Concrete migration sequence (30 steps from Step 0 static-check infrastructure to Step 30 final cleanup).
- Concrete static / CI enforcement covering every architectural boundary.
- Concrete testing blueprint with categories + infrastructure + per-guarantee matrix.
- Concrete LOG-NN marker registry with first-impl set + deprecation rule + cross-layer Manifest citation rule.
- Concrete decisions made (§32) + explicit open questions (§33).

### 35.3 What is ready for coding after approval

After explicit user approval of this blueprint, the implementation team may immediately:
- Step 0: build static check infrastructure.
- Step 1: create skeleton packages + Protocol stubs.
- Step 2: define `LogRecord` dataclass + JSONL serializer.
- Step 3: implement `Redactor` + AST guards + fuzz tests.
- Step 4: define `Sink` Protocol + `JsonlFileSink` + rotation policy.
- Step 5: implement `LoggingBootstrap` + `InitState`.
- Step 6: implement `LoggerFactory` + `StructuredLogger` (compatibility-bridged).
- Step 7: implement `CorrelationContext` + `DiagnosticIdGenerator`.
- Step 8: implement `ExcepthookInstaller`.
- Step 9: implement `ExternalReporter` Protocol + `SentryAdapter`.
- Step 10: implement `DiagnosticCollector` Protocol + `CollectorRegistry`.
- Step 11: implement `DiagnosticPayloadBuilder` + `DiagnosticBundleBuilder`.
- Step 12: implement `HealthCheck` Protocol + `HealthAssessor`.
- Step 13: implement `MetricRegistry` + `OpenMetricsRenderer`.
- Step 14: implement event subscribers (audit / change_log / eventing).
- Step 15: implement Reliability observer.
- Step 16: implement Job + Import/Export observers.
- Step 17: implement Security event logger.
- Step 18: implement DR observer + DIAG-HTTPS tracer.
- Step 19: implement Marker registry.

Steps 20–30 depend on Lifecycle / Communication / Database wiring per §30.

### 35.4 What remains open / deferred

Per §33 open questions:
- §33.1 — Exact external reporting provider final selection.
- §33.2 — Exact metrics backend.
- §33.3 — Final diagnostic bundle format.
- §33.4 — DR drill execution owner.
- §33.5 — Diagnostic endpoint visibility policy.
- §33.6 — Exact retention duration.
- §33.7 — Client log centralized upload.
- §33.8 — Screenshot capture.
- §33.9 — Marker registry consolidation.
- §33.10 — Cross-process notification timing.
- §33.11 — `app_log_legacy` retirement timing.
- §33.12 — `rpc.log` separate channel long-term.

### 35.5 What depends on Lifecycle/future

- Step 20: Lifecycle invokes `LoggingBootstrap.start()`.
- Step 23: Lifecycle owns excepthook installation timing (Logging defines installer; Lifecycle invokes).
- Step 24: DR drill execution owner (per §33.4 open question).
- Health endpoint `STARTING` / `STOPPING` phases require Lifecycle phase state setter.

### 35.6 What depends on Communication implementation

- Step 21: Communication exposes routes + invokes Logging payload builders.
- `/health` + `/metrics` + `/diagnostic` + `/diagnostic/bundle` route definitions live in Communication.
- ChangeLogSnapshot Protocol implementation in Communication.

### 35.7 Logging local coding can start after approval?

**YES** — Steps 0–19 are independent of other layers (only consume Cross-Cutting Eventing + Reliability primitives + typed views from other layers, which are already approved).

Steps 20–30 require cross-layer wiring; can land incrementally as those layers' implementation progresses.

### 35.8 What must be verified before first coding step

Before Step 0:
- [ ] User explicit approval of this blueprint via the chat interface.
- [ ] Architecture file (`00_logging_diagnostics_future_architecture.md`) approval still valid.
- [ ] Manifest §4.1 + §4.13 + §4.14 + §4.15 + §6 + §8 still applicable.
- [ ] Cross-Cutting Primitives + Database + Configuration + BL + Services & Jobs + Communication + UI futures still applicable.

### 35.9 الخاتمَة الرَسمية

> **هذا الملف يَحوِّل approved Logging & Diagnostics Future Architecture إلى implementation blueprint قابِل للتَنفيذ بِخُطُوات صَغيرَة وقابِلَة للقِياس مع الحِفاظ المُطلَق على الـ 22+ load-bearing observability invariants.**
>
> **هو ليس code. ليس tests. ليس endpoint implementation. ليس logger implementation. ليس Sentry adapter implementation. ليس migration patches. ليس Architecture re-design.**
>
> **بَعد اعتِمادك، يَجوز بَدء Step 0 (static check infrastructure) ثُمَّ Steps 1–19 محلياً، ثُمَّ Steps 20–30 بالتَنسيق مع Lifecycle / Communication / Database wiring.**
>
> **REDACTION هي القاعِدَة الأَساسية: لا token، لا DB password، لا private key، لا raw import row، لا full traceback يَخرُج من العَمَلية قَبل Redactor (§10). لا استِثناءات.**
>
> **AUDIT vs LOGGING: الـ audit rows مَملوكَة Database؛ الـ alert mechanism مَملوك Logging (§17). Logging لا يَكتُب audit rows أَبَداً.**
>
> **CHANGE_LOG: مَملوك Database (storage) + Communication (orchestration). Logging يَستَهلِك snapshot Protocol فَقَط؛ لا يَكتُب أَبَداً (§18).**
>
> **DIAGNOSTICS read-only: أَيّ collector يُغَيِّر state = architectural violation (§11.7 + §28.6).**
>
> **CORRELATION explicit: ContextVars للـ migration / Logging correlation adapter فقط؛ كل decision authority عبر IdentityContext (§9.4).**
>
> **EXTERNAL REPORTING fail-closed: لو Redactor غير مُتاح، Sentry يَتَوَقَّف (§16.8). أَفضَل من إرسال data غَير مُنَقَّى.**
>
> **DR DRILL ownership confirmed by Batch 16: Logging يَستَهلِك verification result فَقَط؛ execution owner = Services & Jobs / MaintenanceService (Manifest §4.14 + §33.4).**

**هذا الملف لا يَفتَح implementation. يَنتَظِر اعتِماد المُستَخدِم الصَريح قَبل بَدء Step 0.**

---

**End of Logging & Diagnostics Implementation Blueprint (§35).**







