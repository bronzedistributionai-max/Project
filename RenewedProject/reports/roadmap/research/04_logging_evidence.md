# 04 — Logging & Diagnostics Evidence

## المصدر

`layers/08_logging_and_diagnostics/future/01_logging_diagnostics_implementation_blueprint.md` — **§30 Migration Sequencing Blueprint** (lines 4405-4488).

## §30.2 Step Order — 31 Steps (verbatim)

| Step | Component | Source line |
|------|-----------|-------------|
| 0 | Build static check infrastructure | 4419 |
| 1 | Create `logging_diagnostics/` skeleton (empty packages + Protocol stubs) | 4420 |
| 2 | Define structured `LogRecord` dataclass + JSONL serializer | 4421 |
| 3 | Implement `Redactor` + `redact_text` + AST guards | 4422 |
| 4 | Define `Sink` Protocol + `JsonlFileSink` + `RotatingFilePolicy` | 4423 |
| 5 | Implement `LoggingBootstrap` + `InitState` + fatal handler | 4424 |
| 6 | Implement `LoggerFactory` + `StructuredLogger` | 4425 |
| 7 | Implement `CorrelationContext` + `DiagnosticIdGenerator` + ContextVar adapter | 4426 |
| 8 | Implement `ExcepthookInstaller` (two-stage) | 4427 |
| 9 | Implement `ExternalReporter` Protocol + `SentryAdapter` | 4428 |
| 10 | Implement `DiagnosticCollector` Protocol + `CollectorRegistry` | 4429 |
| 11 | Implement `DiagnosticPayloadBuilder` + `DiagnosticBundleBuilder` | 4430 |
| 12 | Implement `HealthCheck` Protocol + `HealthAssessor` | 4431 |
| 13 | Implement `MetricRegistry` + `OpenMetricsRenderer` | 4432 |
| 14 | Implement `EventSubscriberRegistry` + audit / change_log / eventing observers | 4433 |
| 15 | Implement `ReliabilityObserver` | 4434 |
| 16 | Implement `JobObserver` + `ImportExportObserver` | 4435 |
| 17 | Implement `SecurityEventLogger` | 4436 |
| 18 | Implement `DrObserver` + `DrDrillSummaryCollector` + `HttpsTraceLogger` | 4437 |
| 19 | Implement `MarkerRegistry` + populate first-impl LOG-NN entries | 4438 |
| 20 | Wire Lifecycle to invoke `LoggingBootstrap.start()` first | 4439 |
| 21 | Wire Communication to invoke Logging-owned payload builders | 4440 |
| 22 | Wire Application Services + Repositories to publish typed events | 4441 |
| 23 | Remove `_global_excepthook` + DIAG-HTTPS + SHOW-SPY from `main.py` | 4442 |
| 24 | Migrate DR drill executor location (per §33 open question — closed by Manifest §4.14 = MaintenanceService) | 4443 |
| 25-30 | Retire compatibility shims + final cleanup | 4444+ |

## §30.4 Lifecycle Ordering Dependency (verbatim line 4465-4467)

> «Steps 20 + 21 + 22 + 23 require Lifecycle composition root to invoke Logging at the right point. If Lifecycle/future is not yet designed when these steps land: temporary scaffolding in `main.py` invokes `LoggingBootstrap.start()` directly (similar to current pattern); migrated to Lifecycle composition once Lifecycle/future lands.»

## استخلاص للـ Roadmap

- **Phase 3 = Logging core** = **Steps 0-19**.
- **Step 20 → Phase 9** (Wire Lifecycle to invoke `LoggingBootstrap.start()`).
- **Step 21 → Phase 7** (Wire Communication to invoke Logging-owned payload builders).
- **Step 22 → Phase 4 + Phase 6** (Wire Application Services + Repositories to publish typed events).
- **Step 23 N/A** (no `main.py` legacy في `src/` — per II-08).
- **Step 24 = Phase 6** (DR drill = MaintenanceService per Manifest §4.14).
- **Steps 25-30 N/A** (rewrite-from-scratch per II-08).

## القَرارات المَدعومَة بهذا الـ Evidence

1. **Phase 3 = Logging steps 0-19**.
2. **Phase 3 يَعتَمِد على Phase 1** (Eventing Protocol — step 14) + **Phase 2** (SecretProvider — step 9).
3. **Phase 3 لا يَفرِض ordering مع Phase 4** (per II-05 — Database publishes via injected `EventPublisher` Protocol).
4. **DR drill placement (step 24)**: per Manifest §4.14 = Services & Jobs / MaintenanceService (closed Batch 16) — `final_readiness_gate.md §6.5 row 1` carry-forward.
5. **DIAG-HTTPS automated CI removal-gate** (step 18 + §28.11) — TW-05.

## تاريخ القراءَة

2026-05-07 — Read lines 4405-4488 (verbatim).
