# Phase 3 — Files Created

> Every file shipped in Phase 3 with citation + reasoning. Phase 3 layout per `00_INDEX.md` Sub-Package Layout.

---

## src/logging_diagnostics/ (production code)

### Top-level

| File | Reasoning | Citation |
|------|-----------|----------|
| `src/logging_diagnostics/__init__.py` | Public surface re-exports — ~95 symbols grouped by sub-package (D-18 + D-19) | Phase 3 D-18, D-19 |
| `src/logging_diagnostics/errors.py` | Typed errors inheriting CrossCuttingError (Phase 1) | D-20; Blueprint §6 + §13 + §16 + §27 |

### `records/` — Step 2: LogRecord schema

| File | Reasoning | Citation |
|------|-----------|----------|
| `records/__init__.py` | Sub-package re-exports | — |
| `records/log_level.py` | 6-level IntEnum (TRACE/DEBUG/INFO/WARNING/ERROR/CRITICAL) | Architecture §5 + Blueprint §7 |
| `records/log_record.py` | Frozen dataclass 12-field schema (D-02) | Blueprint §8 + D-02 |
| `records/json_serializer.py` | stdlib json with `default=` callback (D-16); deterministic sort_keys+separators | Blueprint §8 + D-16 |

### `redaction/` — Step 3: 6-Layer PII scrub

| File | Reasoning | Citation |
|------|-----------|----------|
| `redaction/__init__.py` | Sub-package re-exports | — |
| `redaction/secret_patterns.py` | Layer 1 — 8 closed-list secret regex patterns + idempotent apply | Architecture §11.1 + D-03 |
| `redaction/path_redactor.py` | Layer 2 — `<HOMEDIR>` / `<TEMPDIR>` substitution | Architecture §11.2 + D-03 |
| `redaction/traceback_redactor.py` | Layer 3 — line-by-line scrub of traceback frames | Architecture §11.3 + D-03 |
| `redaction/free_text_scrubber.py` | Layer 4 — passphrase / email / IPv4 trigger words | Architecture §11.4 + D-03 |
| `redaction/envelope_scrubber.py` | Layer 5 — recursive dict scrub + FORBIDDEN_KEYS allow-list | Architecture §11.5 + D-03 |
| `redaction/sentry_scrubber.py` | Layer 6 — Sentry `before_send` hook | F16 + Blueprint §16.5 + D-03 |
| `redaction/redactor.py` | Stateless facade composing Layers 1-6 | Blueprint §11 + D-03 |

### `sinks/` — Step 4: Sink Protocol + JsonlFileSink

| File | Reasoning | Citation |
|------|-----------|----------|
| `sinks/__init__.py` | Sub-package re-exports | — |
| `sinks/sink_protocol.py` | `Sink` Protocol (write/flush/close) | Blueprint §6 |
| `sinks/rotating_file_policy.py` | Size + time rotation + LOG-01 cooldown (D-15) | Blueprint §6 + D-15 |
| `sinks/jsonl_file_sink.py` | Append-only JSONL sink with rotation + RLock | Blueprint §6 |
| `sinks/sink_registry.py` | Composite that fans out write_all + per-sink failure isolation | Blueprint §6 |

### `bootstrap/` — Steps 5 + 8: LoggingBootstrap + Excepthook

| File | Reasoning | Citation |
|------|-----------|----------|
| `bootstrap/__init__.py` | Sub-package re-exports | — |
| `bootstrap/init_state.py` | F-044 atomic InitState 5-state machine | Blueprint §13 + Manifest §5 + F-044 |
| `bootstrap/fatal_handler.py` | MessageBoxW (Windows) + stderr fallback + sys.exit(1) (D-04) | Manifest §5 + D-04 |
| `bootstrap/excepthook_installer.py` | Two-stage HOOK-INV-01..03 (D-07) | Blueprint §15 + D-07 |
| `bootstrap/logging_bootstrap.py` | Fail-loud orchestrator (start/stop) | Blueprint §6 + §13 |

### `loggers/` — Step 6: LoggerFactory + StructuredLogger

| File | Reasoning | Citation |
|------|-----------|----------|
| `loggers/__init__.py` | Sub-package re-exports | — |
| `loggers/structured.py` | Scope-bound StructuredLogger with redactor + sink dispatch | Blueprint §7 |
| `loggers/factory.py` | Cached factory per scope+stage | Blueprint §7 |

### `correlation/` — Step 7: CorrelationContext adapter + DiagnosticIdGenerator

| File | Reasoning | Citation |
|------|-----------|----------|
| `correlation/__init__.py` | Sub-package re-exports | — |
| `correlation/context_adapter.py` | CorrelationSnapshot frozen view of Phase-1 CorrelationContext | Blueprint §10 + Phase 1 D-04 |
| `correlation/diagnostic_id.py` | DiagnosticIdGenerator (D-11: reuses Phase-1 generator with `diag-` prefix) | Blueprint §10 + §26 + D-11 |

### `external/` — Step 9: ExternalReporter + SentryAdapter

| File | Reasoning | Citation |
|------|-----------|----------|
| `external/__init__.py` | Sub-package re-exports | — |
| `external/external_reporter_protocol.py` | ExternalReporter Protocol | Blueprint §16 |
| `external/sentry_state.py` | 10-state machine enum (D-06) | Blueprint §16.5 + D-06 |
| `external/sentry_adapter.py` | Lazy-init SentryAdapter (D-05) — before_send mandatory PII scrub | F16 + manifest_closures/03 + Blueprint §16 + D-05 + D-06 |

### `diagnostics/` — Steps 10 + 11: Collectors + Builders

| File | Reasoning | Citation |
|------|-----------|----------|
| `diagnostics/__init__.py` | Sub-package re-exports | — |
| `diagnostics/collector_protocol.py` | DiagnosticCollector Protocol + CollectorResult | Blueprint §12 |
| `diagnostics/collector_registry.py` | Composite registry with per-collector fault isolation | Blueprint §12 |
| `diagnostics/payload_builder.py` | Builds `DiagnosticPayload` for `GET /diagnostics/payload` | Blueprint §12 + Manifest §4.13 |
| `diagnostics/bundle_builder.py` | Builds `DiagnosticBundle` for `GET /diagnostics/bundle` | Blueprint §12 + Manifest §4.13 |

### `health/` — Step 12: HealthCheck + HealthAssessor

| File | Reasoning | Citation |
|------|-----------|----------|
| `health/__init__.py` | Sub-package re-exports | — |
| `health/status_taxonomy.py` | 5-state HealthStatus enum (worst → best severity) | Blueprint §13 |
| `health/health_check_protocol.py` | HealthCheck Protocol + HealthCheckResult | Blueprint §13 |
| `health/health_assessor.py` | Composite assessor; aggregate = worst-of-all | Blueprint §13 + D-10 |

### `metrics/` — Step 13: MetricRegistry + OpenMetrics

| File | Reasoning | Citation |
|------|-----------|----------|
| `metrics/__init__.py` | Sub-package re-exports | — |
| `metrics/metric_spec.py` | MetricSpec + Counter / Gauge / Histogram instances + label normalization | Blueprint §14 |
| `metrics/metric_registry.py` | MetricRegistry + 20 first-impl specs (D-09) | Blueprint §14 + D-09 |
| `metrics/openmetrics_renderer.py` | OpenMetrics 1.0 text renderer with deterministic ordering | Blueprint §14 |

### `observers/` — Steps 14-18: Cross-cutting subscribers + DIAG-HTTPS

| File | Reasoning | Citation |
|------|-----------|----------|
| `observers/__init__.py` | Sub-package re-exports | — |
| `observers/event_subscriber_registry.py` | EventSubscriberRegistry (D-08, D-22 strong refs) | Blueprint §17 + D-08 + D-22 |
| `observers/audit_failure.py` | AuditFailureSubscriber (BUG-06 + AUDIT_LOG_FAILURE) | Blueprint §17 + Manifest §4.1 |
| `observers/orphan_reconciliation.py` | OrphanReconciliationSubscriber (Batch 19F split) | Blueprint §18 |
| `observers/change_log.py` | ChangeLogObserver (3 events) | Blueprint §19 + Manifest §4.7 |
| `observers/eventing.py` | EventingObserver (3 self-observability events) | Blueprint §20 |
| `observers/reliability.py` | ReliabilityObserver (10 reliability events) | Blueprint §21 + Phase 1 |
| `observers/jobs.py` | JobObserver (5 job lifecycle events) | Blueprint §22 |
| `observers/import_export.py` | ImportExportObserver (8 events) | Blueprint §22 |
| `observers/security.py` | SecurityEventLogger (13 closed-taxonomy events) | Blueprint §23 |
| `observers/dr_observer.py` | DrObserver + DrDrillSummaryCollector (6 DR events) | Blueprint §24 + Manifest §4.14 |
| `observers/https_trace.py` | HttpsTraceLogger (DIAG-HTTPS removal-gate) | Blueprint §24.10 + Manifest §4.15 + TW-05 |

### `markers/` — Step 19: MarkerRegistry

| File | Reasoning | Citation |
|------|-----------|----------|
| `markers/__init__.py` | Sub-package re-exports | — |
| `markers/registry.py` | LOG-NN closed list (45 first-impl entries — D-12) | Blueprint §27 + TW-10 + D-12 |

---

## tests/unit/logging_diagnostics/ (test code)

### Per-sub-package test files

| File | Reasoning | Tests |
|------|-----------|-------|
| `tests/unit/logging_diagnostics/__init__.py` + 12 sub-folder `__init__.py` | Test module hierarchy mirroring `src/` (D-23) | — |
| `tests/unit/logging_diagnostics/records/test_log_record.py` | LogLevel enum + LogRecord frozen + JSONL round-trip + SecretStr defense | 12 tests |
| `tests/unit/logging_diagnostics/redaction/test_redactor.py` | All 6 layers + Redactor facade end-to-end | 22 tests |
| `tests/unit/logging_diagnostics/redaction/test_redactor_property.py` | **Hypothesis property tests** — secret idempotency + envelope key drop + Sentry header scrub (D-21) | 5 hypotheses |
| `tests/unit/logging_diagnostics/sinks/test_sinks.py` | RotatingFilePolicy + JsonlFileSink + SinkRegistry fault isolation | 11 tests |
| `tests/unit/logging_diagnostics/bootstrap/test_bootstrap.py` | InitState transitions + Excepthook install/upgrade + LoggingBootstrap fail-loud | 13 tests |
| `tests/unit/logging_diagnostics/loggers/test_loggers.py` | StructuredLogger emit + redactor + correlation/actor resolvers + LoggerFactory cache | 8 tests |
| `tests/unit/logging_diagnostics/correlation/test_correlation.py` | DiagnosticId format + uniqueness + CorrelationSnapshot capture | 5 tests |
| `tests/unit/logging_diagnostics/correlation/test_diagnostic_id_property.py` | **Hypothesis** — N IDs all match pattern + all unique | 3 hypotheses |
| `tests/unit/logging_diagnostics/external/test_sentry_adapter.py` | 10-state machine transitions (READY/DSN_INVALID/DISABLED_BY_ROLE/STOPPED) | 6 tests |
| `tests/unit/logging_diagnostics/diagnostics/test_diagnostics.py` | Collector registry + payload + bundle builders + redaction | 6 tests |
| `tests/unit/logging_diagnostics/health/test_health.py` | 5-state taxonomy + worst-of-all aggregation | 5 tests |
| `tests/unit/logging_diagnostics/metrics/test_metrics.py` | MetricSpec validation + Counter/Gauge/Histogram + OpenMetrics rendering | 11 tests |
| `tests/unit/logging_diagnostics/observers/test_observers.py` | All 9 observer concrete classes + EventSubscriberRegistry + end-to-end with InProcessEventBus | 18 tests |
| `tests/unit/logging_diagnostics/markers/test_markers.py` | Marker registry size + uniqueness + format pattern | 7 tests |

**Total: 137 tests** (all passing).

---

## Modified files (existing, edited in Phase 3)

| File | Change |
|------|--------|
| `pyproject.toml` | Added `[tool.ruff.lint.per-file-ignores]` block for `src/logging_diagnostics/**` + `tests/unit/logging_diagnostics/**` (D-13) |
| `pyproject.toml` | Added `[[tool.mypy.overrides]]` block for `module = ["logging_diagnostics.*"]` (D-14) |

---

## Quality Gates Final State

| Gate | Result |
|------|--------|
| `ruff check src/logging_diagnostics tests/unit/logging_diagnostics` | ✅ All checks passed |
| `ruff format --check src/logging_diagnostics tests/unit/logging_diagnostics` | ✅ 88 files already formatted |
| `mypy src/logging_diagnostics tests/unit/logging_diagnostics` | ✅ Success: no issues found in 88 source files |
| `pytest tests/unit/` (FULL) | ✅ 463 passed (137 are new Phase 3 tests) |

---

> **التاريخ**: 2026-05-07.
> **عَدَد الملفات الجديدة في src/**: 51.
> **عَدَد الملفات الجديدة في tests/**: 27 (12 test modules + 13 `__init__.py` + 2 Hypothesis property test modules).
> **مَجموع تَعديلات pyproject.toml**: 2 blocks (per-file-ignores + mypy override).
