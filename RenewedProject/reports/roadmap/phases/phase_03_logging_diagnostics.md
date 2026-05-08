# Phase 3 — Logging & Diagnostics

> Source: `08_logging_and_diagnostics/future/01_logging_diagnostics_implementation_blueprint.md §30.2` — steps 0-19 (core).

---

## 1. Goal

كِتابَة Logging core: structured logging + Sentry adapter + diagnostic collectors + observability subscribers (Reliability + Eventing). Wiring steps (20-23) deferred to consumer phases (4, 6, 7, 9).

> **CRITICAL**: Phase 3 لا يَفرِض runtime ordering مع Phase 4. Phase 3 يُنشِئ Logging primitives + EventSubscriberRegistry. Phase 4 (Database) يَنشُر events via injected `EventPublisher` بدون imports من Logging. الـ wiring الفِعلي = Phase 9 composition root.

---

## 2. Source Citation

- **Primary**: `08_logging_and_diagnostics/future/01_logging_diagnostics_implementation_blueprint.md §30.2` (lines 4418-4454) — 31 steps.
- **Architecture**: `08_logging_and_diagnostics/future/00_logging_diagnostics_future_architecture.md` — full architecture.
- **Manifest**: §4.1 (audit alert event canonical name `audit_log.failure`), §4.13 (diagnostic endpoints), §4.14 (DR drill = MaintenanceService — Logging owns reporting only), §4.15 (DIAG-HTTPS).
- **Baselines**: `decisions/baseline/F16_sentry.md`.
- **Manifest closure**: `decisions/manifest_closures/03_sentry_closure.md`.

---

## 3. Coding-Time Dependencies

**Phase 1, Phase 2**.

- Phase 1: `EventSubscriber` Protocol للـ EventSubscriberRegistry (step 14).
- Phase 2: `SecretProvider` للـ Sentry DSN (step 9).

> **NO coding-time dependency on Phase 4 (Database)**. Logging subscribes to Database events via injected `EventSubscriber` Protocol — wiring في Phase 9 composition.

**Source**:
- `02_database/future/00_database_future_architecture.md §4.2` line 120: "Database publishes via injected `EventPublisher`".
- `02_phase_dependencies.md §4` (Why Phase 4 does NOT depend on Phase 3).

---

## 4. Deliverables

per `08_logging_and_diagnostics/future/01_*.md §4` (package structure):

| Component | File | Source Step |
|-----------|------|-------------|
| Static check baseline | (CI config in Phase 0 + Phase 1 static rules + Phase 3 additions) | Step 0 |
| Package skeleton + Protocol stubs | `src/logging_diagnostics/__init__.py` + sub-packages | Step 1 |
| Structured `LogRecord` dataclass + JSONL serializer | `src/logging_diagnostics/records/log_record.py` | Step 2 |
| `Redactor` + `redact_text` + AST guards | `src/logging_diagnostics/redaction/redactor.py` | Step 3 |
| `Sink` Protocol + `JsonlFileSink` + `RotatingFilePolicy` | `src/logging_diagnostics/sinks/*.py` | Step 4 |
| `LoggingBootstrap` + `InitState` + fatal handler | `src/logging_diagnostics/bootstrap/bootstrap.py` | Step 5 |
| `LoggerFactory` + `StructuredLogger` | `src/logging_diagnostics/loggers/factory.py` + `structured.py` | Step 6 |
| `CorrelationContext` + `DiagnosticIdGenerator` + ContextVar adapter | `src/logging_diagnostics/correlation/*.py` | Step 7 |
| `ExcepthookInstaller` (two-stage) | `src/logging_diagnostics/excepthook/installer.py` | Step 8 |
| `ExternalReporter` Protocol + `SentryAdapter` | `src/logging_diagnostics/external/*.py` | Step 9 |
| `DiagnosticCollector` Protocol + `CollectorRegistry` | `src/logging_diagnostics/diagnostics/*.py` | Step 10 |
| `DiagnosticPayloadBuilder` + `DiagnosticBundleBuilder` | `src/logging_diagnostics/diagnostics/builders.py` | Step 11 |
| `HealthCheck` Protocol + `HealthAssessor` | `src/logging_diagnostics/health/*.py` | Step 12 |
| `MetricRegistry` + `OpenMetricsRenderer` | `src/logging_diagnostics/metrics/*.py` | Step 13 |
| `EventSubscriberRegistry` + audit / change_log / eventing observers | `src/logging_diagnostics/observers/event_subscribers.py` | Step 14 |
| `ReliabilityObserver` | `src/logging_diagnostics/observers/reliability.py` | Step 15 |
| `JobObserver` + `ImportExportObserver` | `src/logging_diagnostics/observers/jobs_imports.py` | Step 16 |
| `SecurityEventLogger` | `src/logging_diagnostics/observers/security.py` | Step 17 |
| `DrObserver` + `DrDrillSummaryCollector` + `HttpsTraceLogger` | `src/logging_diagnostics/observers/dr_https.py` | Step 18 |
| `MarkerRegistry` + populate first-impl LOG-NN entries | `src/logging_diagnostics/markers/registry.py` | Step 19 |

> **Steps 20-23 = wiring**، deferred:
> - Step 20 (Wire Lifecycle to invoke `LoggingBootstrap.start()` first) → **Phase 9**.
> - Step 21 (Wire Communication to invoke Logging-owned payload builders) → **Phase 7**.
> - Step 22 (Wire Application Services + Repositories to publish typed events) → **Phase 4 + Phase 6**.
> - Step 23 (Remove `_global_excepthook` + DIAG-HTTPS + SHOW-SPY from `main.py`) → **N/A** (no legacy `main.py` في `src/` per II-08).

> **Steps 24-30 = N/A** (rewrite-from-scratch per II-08).

---

## 5. Steps

per `08_logging_and_diagnostics/future/01_*.md §30.2`:

| Step | Component | Citation |
|------|-----------|----------|
| 0 | Build static check infrastructure | line 4419 |
| 1 | Create `logging_diagnostics/` skeleton | line 4420 |
| 2 | Define structured `LogRecord` + JSONL serializer | line 4421 |
| 3 | Implement `Redactor` + AST guards | line 4422 |
| 4 | Define `Sink` Protocol + `JsonlFileSink` + `RotatingFilePolicy` | line 4423 |
| 5 | Implement `LoggingBootstrap` + `InitState` + fatal handler | line 4424 |
| 6 | Implement `LoggerFactory` + `StructuredLogger` | line 4425 |
| 7 | Implement `CorrelationContext` + `DiagnosticIdGenerator` | line 4426 |
| 8 | Implement `ExcepthookInstaller` (two-stage) | line 4427 |
| 9 | Implement `ExternalReporter` + `SentryAdapter` | line 4428 |
| 10 | Implement `DiagnosticCollector` + `CollectorRegistry` | line 4429 |
| 11 | Implement `DiagnosticPayloadBuilder` + `DiagnosticBundleBuilder` | line 4430 |
| 12 | Implement `HealthCheck` + `HealthAssessor` | line 4431 |
| 13 | Implement `MetricRegistry` + `OpenMetricsRenderer` | line 4432 |
| 14 | Implement `EventSubscriberRegistry` + observers | line 4433 |
| 15 | Implement `ReliabilityObserver` | line 4434 |
| 16 | Implement `JobObserver` + `ImportExportObserver` | line 4435 |
| 17 | Implement `SecurityEventLogger` | line 4436 |
| 18 | Implement `DrObserver` + `DrDrillSummaryCollector` + `HttpsTraceLogger` | line 4437 |
| 19 | Implement `MarkerRegistry` + LOG-NN entries | line 4438 |

---

## 6. Acceptance Criteria

per `08_logging_and_diagnostics/future/01_*.md §29` (Acceptance) + `§30.3 + §30.7`:

- [ ] Structured logs JSONL serialization round-trip.
- [ ] PII 6-layer scrub via Redactor (per Manifest §5 PII redaction invariant).
- [ ] Per-install salt 32-byte (F-27 — per Manifest §4.4 + §4.13).
- [ ] LoggingBootstrap fail-loud: `LoggingSetupError → MessageBoxW → sys.exit(1)` (per Manifest §5 logging fail-loud invariant).
- [ ] Two-stage excepthook (module-stage + main-stage).
- [ ] SentryAdapter with `before_send=redactor.scrub_event` (per `§16.5` + Manifest §5).
- [ ] EventSubscriberRegistry subscribes to Reliability + Eventing diagnostic events (per Cross-Cutting §11.15).
- [ ] DR drill execution NOT in Logging (per Manifest §4.14 — Logging owns reporting only).
- [ ] DIAG-HTTPS automated CI removal-gate active (per Manifest §4.15 + Architecture §24.10).

### 6.1 Test Coverage

- [ ] Hypothesis tests for redaction patterns + correlation ID generation (per `decisions/baseline/I21_hypothesis.md`).
- [ ] Integration tests: subscribe to Cross-Cutting test events → log records emitted.

---

## 7. Tripwires

| Tripwire | Mitigation in Phase 3 |
|----------|------------------------|
| **TW-05** (DIAG-HTTPS automated CI removal-gate) | Step 18 (HttpsTraceLogger) + CI gate `diag_https_removal_gate` per `§28.11`. 3 rules: WARNING + ERROR + quarterly review. Retirement marker `DIAG-HTTPS-RETIRED-<date>` reserved. |
| **TW-09** (anti-patterns) | static checks: forbid `_global_excepthook` module global, forbid `sentry_sdk.init()` at module load, forbid PII in log lines. |
| **TW-10** (LG-0001 event-name constants) | Step 19 (MarkerRegistry) + event-name constants discipline for log-record-only events. لا raw event-name strings في Logging code. |

---

## 8. Risks

| Risk | Mitigation in Phase 3 |
|------|------------------------|
| **R-12** (dependency upgrade) | baseline pin F16 (sentry-sdk 2.0+ via Pydantic compatibility). |

---

## 9. Static Checks / CI

### 9.1 New Static Checks (WARNING mode)

- Forbid module-level `sentry_sdk.init()` calls (per F16 + `§30.4`).
- Forbid `before_send=None` (PII scrub mandatory per Manifest §5).
- Forbid raw token / password / API key in log payload.
- Forbid `logging.basicConfig` outside `LoggingBootstrap`.
- Forbid `RotatingFileHandler` in non-Logging code (per `§30.4`).
- Forbid raw event-name strings في Logging records (TW-10).

### 9.2 Manifest Closure Compliance

- sentry-sdk usage يَلتَزِم بـ `decisions/manifest_closures/03_sentry_closure.md`.

---

## 10. Phase Completion Gate

- [ ] §6 Acceptance Criteria كلها ✅.
- [ ] Universal Quality Gates §1.1-1.9.
- [ ] phase report مَكتوب في `reports/execution/phase_03_logging_diagnostics_completion.md`.
- [ ] DIAG-HTTPS CI gate active (TW-05).
- [ ] Event-name constants discipline enforced (TW-10).

---

> **التاريخ**: 2026-05-07.
> **الحالة**: Phase 3 spec مَكتوبَة. تَنفيذ parallel-eligible مع Phase 4 + Phase 5.
