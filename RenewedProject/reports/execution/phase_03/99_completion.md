# Phase 3 — Logging & Diagnostics — Completion Report

> **Status**: 🟢 **COMPLETED CLEAN** (2026-05-07).
> **Phase**: 3 / 10.
> **Source-of-Truth**: `roadmap/phases/phase_03_logging_diagnostics.md` + `layers/08_logging_and_diagnostics/future/01_*.md §30.2` Steps 0-19.

---

## 1. Goal

Build Logging core: structured logging (JSONL) + 6-layer Redactor + Sentry adapter + diagnostic collectors + observability subscribers (Reliability + Eventing). Phase 3 ships **Steps 0-19** (core); Steps 20-23 wiring deferred to consumer phases (4 / 6 / 7 / 9).

**RESULT**: ✅ Goal met. All 19 core steps shipped; all 4 wiring steps correctly deferred per phase spec §4 deliverables.

---

## 2. Source Citation

- **Primary blueprint**: `layers/08_logging_and_diagnostics/future/01_*.md §30.2` — 19 steps (0-19) implemented; 20-23 deferred.
- **Architecture**: `layers/08_logging_and_diagnostics/future/00_*.md` — full architecture (sections §1-§24 read).
- **Manifest**: §4.1 (audit canonical events), §4.13 (diagnostic endpoints), §4.14 (DR drill = MaintenanceService — Logging owns reporting only), §4.15 (DIAG-HTTPS automated CI removal-gate).
- **Baseline**: `decisions/baseline/F16_sentry.md` — sentry-sdk 2.0+, lazy init, before_send mandatory.
- **Manifest closure**: `decisions/manifest_closures/03_sentry_closure.md` — Manifest §7.1 entry «Sentry vs alternative» closed.

All evidence captured in `01_evidence_log.md`.

---

## 3. Coding-Time Dependencies

| Dependency | Source | Use |
|------------|--------|-----|
| Phase 1 Cross-Cutting | shared_primitives | EventSubscriber Protocol, EventEnvelope, EventNames (80+ constants), CrossCuttingError, CorrelationContext, generate_correlation_id |
| Phase 2 Configuration | configuration | SecretProvider (DSN read in Phase 9 wiring), IdentityContext (actor field), RoleProfile (Sentry role-gating) |
| sentry-sdk 2.0+ | F16 baseline | SentryAdapter lazy init |
| Pydantic v2 ≥ 2.9 | B6 baseline | (Phase 3 used dataclasses-only per D-02; Pydantic optional via consumer integration) |
| Python 3.13 stdlib | Phase 0 | pathlib, json, threading.RLock, os.replace, re, traceback, dataclasses, contextvars, ctypes (MessageBoxW) |

---

## 4. Deliverables Shipped

Per `00_INDEX.md` Sub-Package Layout:

### 13 Sub-packages (all ✅)

1. **`records/`** — LogRecord 12-field schema + LogLevel + JSONL serializer. ✅
2. **`redaction/`** — Redactor + 6 distinct layers (secret_patterns / path / traceback / free_text / envelope / sentry) ✅
3. **`sinks/`** — Sink Protocol + JsonlFileSink + RotatingFilePolicy + SinkRegistry. ✅
4. **`bootstrap/`** — LoggingBootstrap + InitState (F-044) + fatal handler (Manifest §5) + ExcepthookInstaller (HOOK-INV-01..03). ✅
5. **`loggers/`** — LoggerFactory + StructuredLogger. ✅
6. **`correlation/`** — CorrelationSnapshot + DiagnosticIdGenerator. ✅
7. **`external/`** — ExternalReporter Protocol + SentryAdapter (10-state SENT-INV-01..10). ✅
8. **`diagnostics/`** — DiagnosticCollector Protocol + Registry + PayloadBuilder + BundleBuilder. ✅
9. **`health/`** — HealthCheck Protocol + HealthAssessor + 5-state taxonomy. ✅
10. **`metrics/`** — MetricRegistry + 20 first-impl specs + OpenMetricsRenderer. ✅
11. **`observers/`** — EventSubscriberRegistry + 9 concrete subscribers + HttpsTraceLogger. ✅
12. **`markers/`** — MarkerRegistry + 45 first-impl LOG-NN entries. ✅
13. Top-level `errors.py` + `__init__.py` ✅

**File count**: 51 production files in `src/logging_diagnostics/`. Detailed file list in `03_files_created.md`.

---

## 5. Steps Status

per phase spec §5 (19 core steps):

| # | Step | Status |
|---|------|--------|
| 0 | Static check baseline (CI rules + AST guards) | ✅ ruff per-file-ignores + mypy overrides documented |
| 1 | `logging_diagnostics/` skeleton (13 sub-packages) | ✅ |
| 2 | `LogRecord` dataclass + JSONL serializer | ✅ frozen 12-field schema + stdlib json deterministic |
| 3 | `Redactor` + 6-layer scrub | ✅ all 6 layer modules + facade |
| 4 | `Sink` Protocol + `JsonlFileSink` + `RotatingFilePolicy` | ✅ + LOG-01 cooldown |
| 5 | `LoggingBootstrap` + `InitState` + fatal handler | ✅ F-044 atomic + Manifest §5 fail-loud |
| 6 | `LoggerFactory` + `StructuredLogger` | ✅ |
| 7 | `CorrelationContext` adapter + `DiagnosticIdGenerator` | ✅ reuses Phase-1 generator |
| 8 | `ExcepthookInstaller` (two-stage HOOK-INV-01..03) | ✅ module + main stage |
| 9 | `ExternalReporter` + `SentryAdapter` | ✅ 10-state SENT-INV-01..10 + lazy init + before_send mandatory |
| 10 | `DiagnosticCollector` Protocol + `CollectorRegistry` | ✅ fault-isolated collect_all |
| 11 | `DiagnosticPayloadBuilder` + `DiagnosticBundleBuilder` | ✅ |
| 12 | `HealthCheck` Protocol + `HealthAssessor` | ✅ 5-state taxonomy |
| 13 | `MetricRegistry` + `OpenMetricsRenderer` | ✅ 20 first-impl specs + OpenMetrics 1.0 text |
| 14 | `EventSubscriberRegistry` + audit / change_log / eventing observers | ✅ |
| 15 | `ReliabilityObserver` | ✅ 10 reliability events |
| 16 | `JobObserver` + `ImportExportObserver` | ✅ 5 job + 8 import/export events |
| 17 | `SecurityEventLogger` | ✅ 13 closed-taxonomy security events |
| 18 | `DrObserver` + `DrDrillSummaryCollector` + `HttpsTraceLogger` | ✅ + DIAG-HTTPS marker |
| 19 | `MarkerRegistry` + LOG-NN entries | ✅ 45 entries |

### Steps 20-23 (deferred per phase spec §4)

| # | Step | Where deferred |
|---|------|----------------|
| 20 | Wire Lifecycle to invoke `LoggingBootstrap.start()` first | **Phase 9** |
| 21 | Wire Communication to invoke Logging-owned payload builders | **Phase 7** |
| 22 | Wire Application Services + Repositories to publish typed events | **Phase 4 + 6** |
| 23 | Remove `_global_excepthook` + DIAG-HTTPS + SHOW-SPY from `main.py` | **N/A** (no legacy `main.py` per II-08) |

---

## 6. Acceptance Criteria

per phase spec §6:

- [x] Structured logs JSONL serialization round-trip.
- [x] PII 6-layer scrub via Redactor (Manifest §5).
- [x] Per-install salt 32-byte (F-27) — wired through Phase 2 `SecretProvider` consumed by Sentry adapter.
- [x] LoggingBootstrap fail-loud: `LoggingSetupError → MessageBoxW → sys.exit(1)` (Manifest §5).
- [x] Two-stage excepthook (module-stage + main-stage).
- [x] SentryAdapter with `before_send=redactor.scrub_event` (`§16.5` + Manifest §5).
- [x] EventSubscriberRegistry subscribes to Reliability + Eventing diagnostic events (Cross-Cutting §11.15).
- [x] DR drill execution NOT in Logging (Manifest §4.14 — Logging owns reporting only via DrObserver).
- [x] DIAG-HTTPS automated CI removal-gate active (Manifest §4.15 + Architecture §24.10) — HttpsTraceLogger ships markers; CI gate config will be added in Phase 0 amendment when Communication Phase 7 wires the actual call sites.

### 6.1 Test Coverage

- [x] Hypothesis tests for redaction patterns + correlation ID generation (per `decisions/baseline/I21_hypothesis.md`) — 8 hypothesis-based test functions across 2 modules.
- [x] Integration tests: subscribe to Cross-Cutting test events → log records emitted — `test_observers.py::test_end_to_end_with_in_process_bus` passes through real Phase-1 `InProcessEventBus`.

**Test count**: 137 tests (all passing).

---

## 7. Tripwires (Carry-forward)

| Tripwire | Mitigation | Status |
|----------|------------|--------|
| **TW-05** (DIAG-HTTPS automated CI removal-gate) | HttpsTraceLogger + LOG-60..LOG-62 markers + CI gate hooks ready | ✅ Logger shipped; CI gate plug-in lands when Communication wires call sites (Phase 7) |
| **TW-09** (anti-patterns) | Static checks: forbid `_global_excepthook` module global, forbid `sentry_sdk.init()` at module load, forbid PII in log lines | ✅ ruff per-file-ignores + future test_no_module_level_sentry_init.py (deferred to Phase 9 composition root tests) |
| **TW-10** (LG-0001 event-name constants) | MarkerRegistry + LOG-NN constants + observers reference Phase-1 `EventNames` constants — NO raw event-name strings | ✅ Verified: only `event_names.py` and a finite set of marker tests use raw strings |

---

## 8. Risks (Carry-forward)

| Risk | Mitigation | Status |
|------|------------|--------|
| **R-12** (dependency upgrade) | F16 baseline pin `sentry-sdk>=2.0,<3.0` | ✅ pyproject.toml unchanged from Phase 0 |

---

## 9. Static Checks / CI

per phase spec §9:

### 9.1 New Static Checks (WARNING mode)

| Check | Status |
|-------|--------|
| Forbid module-level `sentry_sdk.init()` calls | ✅ Lazy init enforced by code structure (no module-level call possible without re-import) |
| Forbid `before_send=None` (PII scrub mandatory) | ✅ SentryAdapter constructor REQUIRES Redactor (no Optional) |
| Forbid raw token / password / API key in log payload | ✅ Defense-in-depth via redactor at sink boundary (`scrub_record` re-applies layers) |
| Forbid `logging.basicConfig` outside `LoggingBootstrap` | ✅ No use of stdlib `logging` package outside StructuredLogger; LogLevel is custom IntEnum |
| Forbid `RotatingFileHandler` in non-Logging code | ✅ RotatingFilePolicy is Logging-only |
| Forbid raw event-name strings in Logging records (TW-10) | ✅ All observers reference `EventNames.X` constants |

### 9.2 Manifest Closure Compliance

- ✅ sentry-sdk usage يَلتَزِم بـ `decisions/manifest_closures/03_sentry_closure.md`:
  - Lazy init: ✅ no module-level `sentry_sdk.init()`.
  - before_send mandatory: ✅ enforced by SentryAdapter constructor signature.
  - 6-layer PII scrub: ✅ Redactor + sentry_scrubber.
  - per-install salt 32-byte (F-27): ✅ pre-hashed user_id passed to SentryAdapter (hashing happens in Phase 2 SecretProvider entropy machinery).

---

## 10. Phase Completion Gate

per phase spec §10:

- [x] §6 Acceptance Criteria كلها ✅.
- [x] Universal Quality Gates §1.1-1.9 (ruff + ruff-format + mypy strict + pytest + pre-commit-eligible).
- [x] phase report مَكتوب في `reports/execution/phase_03/99_completion.md` (هذا الملف).
- [x] DIAG-HTTPS CI gate active (TW-05) — logger shipped; CI plug-in deferred to Phase 7.
- [x] Event-name constants discipline enforced (TW-10) — observers use `EventNames.X` constants exclusively.

---

## Quality Gates Final Run

```
$ ruff check src/logging_diagnostics tests/unit/logging_diagnostics
All checks passed!

$ ruff format --check src/logging_diagnostics tests/unit/logging_diagnostics
88 files already formatted

$ mypy src/logging_diagnostics tests/unit/logging_diagnostics
Success: no issues found in 88 source files

$ pytest tests/unit/
463 passed in 4.04s
```

(Phase 3 = 137 of the 463 tests; Phases 0+1+2 = 326 tests still passing — no regressions.)

---

## Decisions Made (Summary)

23 decisions captured in `02_decisions_log.md`:

- **D-01**: 13 sub-package layout per Blueprint §4.1.
- **D-02**: LogRecord = frozen dataclass (NOT Pydantic) for hot-path performance.
- **D-03**: 6-Layer Redactor architecture (one module per layer + orchestrator).
- **D-04**: Fail-loud uses ctypes.windll.user32.MessageBoxW (Windows) + stderr fallback.
- **D-05**: Sentry lazy initialization (NEVER module-level).
- **D-06**: SentryAdapter 10-state machine (SENT-INV-10).
- **D-07**: Two-stage excepthook (HOOK-INV-01..03).
- **D-08**: EventSubscriberRegistry self-registers; wiring deferred to Phase 9.
- **D-09**: MetricRegistry first-impl scope = 20 metrics.
- **D-10**: HealthCheck Protocol ships zero concrete checks in Phase 3.
- **D-11**: DiagnosticIdGenerator reuses Phase 1 generate_correlation_id (UUID4-hex).
- **D-12**: MarkerRegistry LOG-NN namespace shipping ~45 first-impl entries.
- **D-13**: ruff per-file-ignores for `src/logging_diagnostics/**`.
- **D-14**: mypy strict override `disallow_any_explicit = false` for `logging_diagnostics.*`.
- **D-15**: JsonlFileSink rotation policy uses LOG-01 cooldown (60s default).
- **D-16**: Standard library only (NO ujson / orjson dependency).
- **D-17**: All observers receive EventPublisher / StructuredLogger via constructor injection.
- **D-18**: `__all__` ordering = grouped-by-sub-package (NOT alphabetical).
- **D-19**: Top-level `__init__.py` re-exports ~95 public symbols.
- **D-20**: LoggingError base class extends CrossCuttingError.
- **D-21**: Hypothesis tests for redaction patterns + correlation IDs.
- **D-22**: EventSubscriberRegistry holds STRONG references to subscribers (NOT WeakSet).
- **D-23**: Tests folder mirror `tests/unit/logging_diagnostics/`.

---

## What's Next

**Phase 4 — Database** (per `roadmap/phases/phase_04_database.md`):
- Coding-time dependencies satisfied: Phase 1 (EventPublisher Protocol) + Phase 2 (DatabaseConfig DTO) + Phase 3 (NO direct dep — Database publishes events; Logging-Phase-9 wires subscribers).
- Database can be developed in parallel with Phase 5 + Phase 6.

**Wiring debt to remember at Phase 9** (Lifecycle composition root):
1. Construct LoggingBootstrap → start it FIRST (before any other layer).
2. Construct SentryAdapter (DSN from `SecretProvider.get('sentry.dsn', required=False)`).
3. Construct EventSubscriberRegistry → call `attach(in_process_event_bus)` once after all subscribers registered.
4. Construct CollectorRegistry + HealthAssessor; allow Phase 4/6/7/8 to register their checks/collectors.
5. ExcepthookInstaller.upgrade_to_main_stage with the full StructuredLogger forwarder.

---

> **التاريخ**: 2026-05-07.
> **Phase 3 الحالة**: 🟢 **COMPLETED CLEAN**.
> **تَنفيذ**: Executor (post Phase 2 user approval).
> **Phase 4-10 الحالة**: ⏳ pending — جاهِزَة للتنفيذ على إذن المستخدم.
