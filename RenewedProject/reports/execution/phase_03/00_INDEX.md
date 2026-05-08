# Phase 3 — Logging & Diagnostics — Index

> **Status**: 🟡 IN PROGRESS (started 2026-05-07).
> **Source**: `roadmap/phases/phase_03_logging_diagnostics.md` + `layers/08_logging_and_diagnostics/future/00_*` + `01_*` (full read).
> **Goal**: Build Logging core: structured logging (JSONL) + 6-layer Redactor + Sentry adapter + diagnostic collectors + observability subscribers (Reliability + Eventing). Steps 0-19 (core); Steps 20-23 wiring deferred to consumer phases (4 / 6 / 7 / 9).

---

## القاعِدَة الذَهَبية

> **كل شيء بدون دليل فهو باطل**.
> **كل قَرار = file:line citation أَو implicit inference مُعلَن**.
> **لا تَخمين. لا اعتِماد على الذاكرة.**

---

## Files in this Phase Folder

| File | Purpose |
|------|---------|
| `00_INDEX.md` | فهرس phase (هذا الملف). |
| `01_evidence_log.md` | ما قُرِئ من Logging future + Manifest + baselines قبل التَنفيذ. |
| `02_decisions_log.md` | كل قَرار اتَّخَذتُه مع citation + reasoning. |
| `03_files_created.md` | log لكل ملف أُنشِئَ مع reasoning + citations. |
| `99_completion.md` | تقرير الإنجاز النهائي (10-section template). |

---

## Steps Map (per Logging Blueprint §30.2)

| Blueprint Step | Phase 3 task | الحالة | Citation |
|----------------|---------------|---------|----------|
| 0 | Static check baseline (CI rules + AST guards) | ⏳ | line 4419 |
| 1 | `logging_diagnostics/` skeleton (13 sub-packages) | ⏳ | line 4420 |
| 2 | `LogRecord` dataclass + JSONL serializer | ⏳ | line 4421 |
| 3 | `Redactor` + 6-layer scrub + AST guards | ⏳ | line 4422 |
| 4 | `Sink` Protocol + `JsonlFileSink` + `RotatingFilePolicy` | ⏳ | line 4423 |
| 5 | `LoggingBootstrap` + `InitState` + fatal handler | ⏳ | line 4424 |
| 6 | `LoggerFactory` + `StructuredLogger` | ⏳ | line 4425 |
| 7 | `CorrelationContext` adapter + `DiagnosticIdGenerator` | ⏳ | line 4426 |
| 8 | `ExcepthookInstaller` (two-stage HOOK-INV-01..03) | ⏳ | line 4427 |
| 9 | `ExternalReporter` + `SentryAdapter` (10-state SENT-INV-01..10) | ⏳ | line 4428 |
| 10 | `DiagnosticCollector` Protocol + `CollectorRegistry` | ⏳ | line 4429 |
| 11 | `DiagnosticPayloadBuilder` + `DiagnosticBundleBuilder` | ⏳ | line 4430 |
| 12 | `HealthCheck` Protocol + `HealthAssessor` (5-state taxonomy) | ⏳ | line 4431 |
| 13 | `MetricRegistry` + `OpenMetricsRenderer` | ⏳ | line 4432 |
| 14 | `EventSubscriberRegistry` + audit / change_log / eventing observers | ⏳ | line 4433 |
| 15 | `ReliabilityObserver` | ⏳ | line 4434 |
| 16 | `JobObserver` + `ImportExportObserver` | ⏳ | line 4435 |
| 17 | `SecurityEventLogger` (closed taxonomy) | ⏳ | line 4436 |
| 18 | `DrObserver` + `DrDrillSummaryCollector` + `HttpsTraceLogger` | ⏳ | line 4437 |
| 19 | `MarkerRegistry` + LOG-NN entries | ⏳ | line 4438 |

---

## Excluded from Phase 3 (per Roadmap deferrals)

### Deferred to consumer phases (wiring)
- **Step 20**: Lifecycle invokes `LoggingBootstrap.start()` first → **Phase 9** (Lifecycle composition root).
- **Step 21**: Communication invokes Logging-owned payload builders → **Phase 7** (Communication).
- **Step 22**: Application Services + Repositories publish typed events → **Phase 4 + Phase 6**.
- **Step 23**: Remove `_global_excepthook` + DIAG-HTTPS + SHOW-SPY from `main.py` → **N/A** (no legacy `main.py` per II-08 rewrite-from-scratch).

### Excluded (architecturally never)
- **DR drill execution** — owned by Services / `MaintenanceService` per Manifest §4.14. Logging owns *reporting only*.
- **Audit log persistence** — owned by Database (`audit_log` table). Logging owns *audit failure observability* (BUG-06 threshold).
- **DIAG-HTTPS removal-gate enforcement runtime** — Logging ships the trace logger + CI gate config. Actual removal-gate fires at Phase 0 CI level.

---

## Coding-Time Dependencies (verified)

| Dependency | Source | Phase 3 use |
|------------|--------|-------------|
| Phase 1 Cross-Cutting primitives | Phase 1 | `EventSubscriber` Protocol (registry), `EventEnvelope`, `EventNames` constants, `CrossCuttingError` typed-error base, `CorrelationContext` (correlation pillar #2 reuse) |
| Phase 2 Configuration | Phase 2 | `SecretProvider` (Sentry DSN read), `IdentityContext` (actor field for log records), `RoleProfile` (server-only Sentry init) |
| sentry-sdk 2.0+ | F16 baseline | `SentryAdapter` lazy init (NO module-level `sentry_sdk.init()`); `before_send=redactor.scrub_event` mandatory |
| cryptography 42+ | F15 baseline | per-install user salt 32-byte (F-27) |
| Pydantic v2 ≥ 2.9 | B6 baseline | Frozen dataclasses for `LogRecord` + Pydantic models for `MetricSpec` / `HealthSpec` (read-only) |
| Python 3.13 stdlib | Phase 0 | `pathlib.Path`, `json`, `threading.RLock`, `os.replace`, `re`, `traceback`, `dataclasses`, `contextvars`, `sys`, `ctypes` (MessageBoxW fail-loud) |

---

## Architecturally-required Protocols (Step 4 + 9 + 10 + 12 = contracts)

| # | Protocol | Owner | Concrete in |
|---|----------|-------|-------------|
| 4 | `Sink` | Logging | `JsonlFileSink` (Phase 3); future `StderrSink` |
| 9 | `ExternalReporter` | Logging | `SentryAdapter` (Phase 3) |
| 10 | `DiagnosticCollector` | Logging declares; collectors implemented across phases | Phase 3 (`DrDrillSummaryCollector`); Phase 4 (DB collectors); Phase 6 (Service collectors); Phase 7 (Communication collectors) |
| 12 | `HealthCheck` | Logging declares; health checks implemented across phases | Phase 4 (DB); Phase 7 (Communication); Phase 9 (Lifecycle) |
| 14 | `EventSubscriber` (consumed) | Cross-Cutting (Phase 1) declares; Logging consumes | Phase 9 wires |

---

## Sub-Package Layout (per Blueprint §4.1 — 13 sub-packages target)

```
src/logging_diagnostics/
├── __init__.py                                  # Public surface re-exports
├── records/                                     # Step 2: LogRecord schema
│   ├── __init__.py
│   ├── log_record.py                            # frozen dataclass (12-field schema)
│   ├── log_level.py                             # 6-level enum
│   └── json_serializer.py                       # ujson-free deterministic JSONL
├── redaction/                                   # Step 3: 6-layer scrub
│   ├── __init__.py
│   ├── redactor.py                              # Redactor (orchestrates 6 layers)
│   ├── secret_patterns.py                       # Layer 1: secret regex patterns (token/api_key/...)
│   ├── path_redactor.py                         # Layer 2: path normalization
│   ├── traceback_redactor.py                    # Layer 3: traceback frame variable scrub
│   ├── free_text_scrubber.py                    # Layer 4: free-text trigger words
│   ├── envelope_scrubber.py                     # Layer 5: structured envelope key allowlist
│   └── sentry_scrubber.py                       # Layer 6: sentry_sdk.before_send hook
├── sinks/                                       # Step 4: Sink Protocol + JSONL file
│   ├── __init__.py
│   ├── sink_protocol.py                         # Sink Protocol
│   ├── jsonl_file_sink.py                       # Concrete JSONL sink
│   ├── rotating_file_policy.py                  # Size + time rotation + LOG-01 cooldown
│   └── sink_registry.py                         # SinkRegistry composition
├── bootstrap/                                   # Step 5: LoggingBootstrap + Excepthook
│   ├── __init__.py
│   ├── init_state.py                            # InitState (F-044 atomic init_error)
│   ├── logging_bootstrap.py                     # LoggingBootstrap fail-loud
│   ├── fatal_handler.py                         # MessageBoxW + sys.exit(1) (Manifest §5)
│   └── excepthook_installer.py                  # Step 8: Two-stage HOOK-INV-01..03
├── loggers/                                     # Step 6: LoggerFactory + StructuredLogger
│   ├── __init__.py
│   ├── factory.py                               # LoggerFactory
│   └── structured.py                            # StructuredLogger (12-field schema)
├── correlation/                                 # Step 7: Correlation adapter + DiagnosticId
│   ├── __init__.py
│   ├── context_adapter.py                       # Adapter to shared_primitives.correlation
│   └── diagnostic_id.py                         # DiagnosticIdGenerator (UUID4-hex)
├── external/                                    # Step 9: ExternalReporter + SentryAdapter
│   ├── __init__.py
│   ├── external_reporter_protocol.py            # ExternalReporter Protocol
│   ├── sentry_adapter.py                        # SentryAdapter (10-state SENT-INV)
│   └── sentry_state.py                          # 10-state machine enum
├── diagnostics/                                 # Step 10 + 11: Collectors + Builders
│   ├── __init__.py
│   ├── collector_protocol.py                    # DiagnosticCollector Protocol
│   ├── collector_registry.py                    # Registry of collectors
│   ├── payload_builder.py                       # DiagnosticPayloadBuilder
│   └── bundle_builder.py                        # DiagnosticBundleBuilder
├── health/                                      # Step 12: HealthCheck + Assessor
│   ├── __init__.py
│   ├── health_check_protocol.py                 # HealthCheck Protocol
│   ├── status_taxonomy.py                       # HealthStatus 5-state enum
│   └── health_assessor.py                       # HealthAssessor (composes checks)
├── metrics/                                     # Step 13: MetricRegistry + OpenMetrics
│   ├── __init__.py
│   ├── metric_spec.py                           # MetricSpec / Counter / Gauge / Histogram
│   ├── metric_registry.py                       # MetricRegistry
│   └── openmetrics_renderer.py                  # text/plain rendering
├── observers/                                   # Step 14-18: Cross-cutting observers
│   ├── __init__.py
│   ├── event_subscriber_registry.py             # EventSubscriberRegistry (Step 14)
│   ├── audit_failure.py                         # AuditFailureSubscriber (BUG-06)
│   ├── orphan_reconciliation.py                 # OrphanReconciliationSubscriber (Batch 19F)
│   ├── change_log.py                            # ChangeLogObserver
│   ├── eventing.py                              # EventingObserver
│   ├── reliability.py                           # ReliabilityObserver (Step 15)
│   ├── jobs.py                                  # JobObserver (Step 16)
│   ├── import_export.py                         # ImportExportObserver (Step 16)
│   ├── security.py                              # SecurityEventLogger (Step 17)
│   ├── dr_observer.py                           # DrObserver + DrDrillSummaryCollector (Step 18)
│   └── https_trace.py                           # HttpsTraceLogger (DIAG-HTTPS)
├── markers/                                     # Step 19: MarkerRegistry
│   ├── __init__.py
│   └── registry.py                              # MarkerRegistry + LOG-NN entries
└── errors.py                                   # Logging-specific typed errors
```

---

## Universal Quality Gates (per `06_acceptance_gates.md`)

- ruff + ruff-format clean
- mypy strict on `logging_diagnostics/*`
- pytest passing (Hypothesis property tests on redaction patterns + correlation IDs)
- pre-commit suite passing (12 hooks)

---

> **التاريخ**: 2026-05-07.
> **Phase**: 3 / 10.
> **التَنفيذ**: Executor (post Phase 2 user approval + roadmap alignment).
