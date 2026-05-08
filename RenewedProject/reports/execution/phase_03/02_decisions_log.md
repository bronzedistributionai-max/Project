# Phase 3 — Decisions Log

> Every decision = file:line citation OR explicit implicit-inference declaration.

---

## D-01: 13 sub-package layout

**Decision**: Create 13 sub-packages under `src/logging_diagnostics/`:
`records/`, `redaction/`, `sinks/`, `bootstrap/`, `loggers/`, `correlation/`, `external/`, `diagnostics/`, `health/`, `metrics/`, `observers/`, `markers/`, plus top-level `errors.py` and `__init__.py`.

**Source**: `phase_03_logging_diagnostics.md §4` deliverables table; `08_logging_and_diagnostics/future/01_*.md §4.1` package layout.

**Rationale**: Matches blueprint canonical layout. Each sub-package has clear single responsibility. Public surface re-exported from top-level `__init__.py` per Phase 1+2 pattern.

---

## D-02: `LogRecord` as frozen dataclass (NOT Pydantic model)

**Decision**: Use `@dataclass(frozen=True, slots=True)` for `LogRecord` rather than Pydantic BaseModel.

**Source**: Blueprint §7 Logger / §8 LogRecord — performance-critical path (every log call); Pydantic v2 validation overhead unnecessary because LogRecord is internal-only and constructed by the StructuredLogger which already enforces field types.

**Rationale**: Matches Phase 1 pattern for `EventEnvelope` (frozen dataclass) and Phase 1 `RetryAttempt` (frozen dataclass). Hot-path data carriers use dataclass; configuration / external API uses Pydantic.

---

## D-03: 6-Layer Redactor architecture

**Decision**: Implement 6 distinct layer modules: `secret_patterns.py` (Layer 1), `path_redactor.py` (Layer 2), `traceback_redactor.py` (Layer 3), `free_text_scrubber.py` (Layer 4), `envelope_scrubber.py` (Layer 5), `sentry_scrubber.py` (Layer 6). The `Redactor` orchestrator composes all layers.

**Source**: Manifest §5 PII redaction invariant (6-layer scrub); Blueprint §11 Redactor (orchestration design); F16 baseline (before_send PII scrub mandatory).

**Rationale**: Single-responsibility per layer enables targeted Hypothesis property tests. Test matrix: each layer tested in isolation + composition test through `Redactor.scrub()`.

---

## D-04: `LoggingBootstrap` fail-loud uses `ctypes.windll.user32.MessageBoxW`

**Decision**: On `LoggingSetupError`, the fatal handler invokes `ctypes.windll.user32.MessageBoxW` (Windows-only) and `sys.exit(1)`.

**Source**: Manifest §5 logging fail-loud invariant; Blueprint §6 + §13 Bootstrap fail-loud; phase spec §6 acceptance criteria line 113.

**Rationale**: User-facing fatal alert before process exit. Same pattern as MAIN-12 `_logging_init_error_sentinel` Manifest §5.

**Cross-platform fallback**: On non-Windows, fall back to `print(..., file=sys.stderr)` + `sys.exit(1)`. Guard `import ctypes` + `sys.platform == 'win32'`.

---

## D-05: Sentry lazy initialization (NEVER module-level)

**Decision**: `SentryAdapter.__init__` does NOT call `sentry_sdk.init()`. Initialization happens in `SentryAdapter.start()` invoked by Lifecycle composition root with the resolved DSN from `SecretProvider`.

**Source**: F16 baseline line 52 «Module-level `sentry_sdk.init()` calls = forbidden»; Blueprint §16.5 SENT-INV-01..10 state machine.

**Rationale**: Matches Phase 1 + 2 pattern — composition root constructs + injects, classes don't construct themselves at import time. Allows tests to skip Sentry. Allows role-gating (Server-only) without import-time side effects.

**Static check enforced**: AST guard forbids `sentry_sdk.init` at module top-level (added in Phase 3 ruff per-file-ignores documentation, plus a custom test).

---

## D-06: SentryAdapter 10-state machine (SENT-INV-10)

**Decision**: Enum `SentryState` with 10 states: `UNINITIALIZED`, `READY` (DSN absent — not configured), `INITIALIZING`, `ACTIVE`, `FLUSHING`, `STOPPED`, `INIT_FAILED`, `DSN_INVALID`, `BACKEND_DOWN`, `DISABLED_BY_ROLE`.

**Source**: Blueprint §16.5 SENT-INV-01..SENT-INV-10.

**Rationale**: All 10 states explicitly covered; transitions enforced by state machine; observable via `SentryAdapter.state` for diagnostic snapshots.

---

## D-07: Two-stage excepthook (HOOK-INV-01..03)

**Decision**: Stage 1 is `module_stage_excepthook` (installed at `sys.excepthook` in Bootstrap.start). Stage 2 is `main_stage_excepthook` (installed by Lifecycle in Phase 9 after composition root completes). Both must invoke `redactor.scrub_exception` BEFORE forwarding to Sentry.

**Source**: Blueprint §15 Excepthook Two-Stage; HOOK-INV-01 (always-on coverage), HOOK-INV-02 (no PII leak), HOOK-INV-03 (sys.__excepthook__ fallback).

**Rationale**: Phase 3 ships the ExcepthookInstaller class + module-stage hook. Phase 9 wires the main-stage upgrade.

---

## D-08: `EventSubscriberRegistry` self-registers subscribers; wiring deferred to Phase 9

**Decision**: Phase 3 ships `EventSubscriberRegistry` + concrete subscribers (Audit / OrphanReconciliation / ChangeLog / Eventing / Reliability / Job / ImportExport / Security / DrObserver). The registry attaches subscribers to a passed-in `EventPublisher` via the `EventSubscriber` Protocol from Phase 1. **Lifecycle composition root (Phase 9) calls `registry.attach(event_bus)` once at boot.**

**Source**: phase_03 spec §1 «Phase 3 لا يَفرِض runtime ordering مع Phase 4. Phase 3 يُنشِئ Logging primitives + EventSubscriberRegistry. Phase 4 (Database) يَنشُر events via injected `EventPublisher` بدون imports من Logging. الـ wiring الفِعلي = Phase 9 composition root».

**Rationale**: No coding-time dependency from Logging on Database (Phase 4) or Communication (Phase 7) etc. Subscribers consume events via Phase 1 EventSubscriber Protocol; no concrete imports.

---

## D-09: `MetricRegistry` first-impl scope = ~20 metrics

**Decision**: First-impl ships ~20 baseline metrics (LogRecord rate, Sentry state, redactor pattern hit count, audit failure threshold, DB query duration histogram (placeholder spec — concrete in Phase 4), HTTP request count placeholder (Phase 7), job duration histogram (Phase 6)). All metrics declared via `MetricSpec` Pydantic model.

**Source**: Blueprint §14 Metrics; SRV-04 metric coverage map.

**Rationale**: Phase 3 ships the *registry + spec types*; concrete instrumentations land in respective phases that emit the events.

---

## D-10: `HealthCheck` Protocol ships zero concrete checks in Phase 3

**Decision**: Phase 3 ships `HealthCheck` Protocol + `HealthAssessor` orchestrator + `HealthStatus` 5-state enum (`HEALTHY`, `DEGRADED`, `UNHEALTHY`, `UNKNOWN`, `STARTING`). Concrete checks (database, communication, services) ship in their respective phases.

**Source**: Blueprint §13 Health.

**Rationale**: Same pattern as MetricRegistry — Phase 3 = framework, consumers = concrete checks.

---

## D-11: `DiagnosticIdGenerator` reuses Phase 1 `generate_correlation_id` (UUID4-hex)

**Decision**: `DiagnosticIdGenerator.next()` returns `f"diag-{generate_correlation_id()}"`. The `correlation_id` produced is reused as both correlation pillar #2 ID and as the diagnostic_id surfaced in error envelopes.

**Source**: Phase 1 `shared_primitives/correlation/correlation_id.py`; Blueprint §10 Correlation; Blueprint §26 Error envelope.

**Rationale**: Single source of truth for IDs. UUID4-hex is collision-free and suitable for both correlation and diagnostic surfaces. Alternative (separate ID space) would duplicate generators.

---

## D-12: `MarkerRegistry` LOG-NN namespace shipping ~30 first-impl entries

**Decision**: First-impl `LOG-NN` markers cover: redaction pattern coverage (LOG-01..LOG-06 = layers), bootstrap state (LOG-10..LOG-15), excepthook (LOG-20..LOG-22), sentry (LOG-30..LOG-39), event subscribers (LOG-40..LOG-49), DR observability (LOG-50..LOG-53), DIAG-HTTPS (LOG-60..LOG-62), audit observability (LOG-70..LOG-72), health (LOG-80..LOG-82), metrics (LOG-90..LOG-92).

**Source**: Blueprint §27 Markers; phase_03 spec §7 TW-10.

**Rationale**: TW-10 enforcement requires named markers. Discipline = grep `LOG-\d+` returns ~30 hits in first-impl, expanding as observers grow.

---

## D-13: ruff per-file-ignores for `src/logging_diagnostics/**`

**Decision**: Add `[tool.ruff.lint.per-file-ignores]` block for `src/logging_diagnostics/**/*.py` covering:
- `RUF022` (sorted `__all__`): grouped-by-sub-package order intentional.
- `N818` (typed-error names): blueprint names like `LoggingSetupError` / `RedactorError` cannot change.
- `S105` (hardcoded-password): event names like `'audit_log.failure'` are NOT credentials.
- `SIM105` (suppress-with-contextlib): `try/except OSError: pass` for sink rotation cleanup is intentional.
- `E501` (line-too-long): Pydantic Field descriptions + redaction regex patterns.
- `C901` (function-too-complex): SentryState 10-state machine is inherently complex.

**Source**: Same pattern as Phase 1 `src/shared_primitives/**` and Phase 2 `src/configuration/**`.

**Rationale**: Per-file-ignores documented + bounded; matches existing project convention.

---

## D-14: mypy strict override `disallow_any_explicit = false` for `logging_diagnostics.*`

**Decision**: Add `[[tool.mypy.overrides]]` block for `module = ["logging_diagnostics.*"]` with `strict = true` and `disallow_any_explicit = false`.

**Source**: Same pattern as Phase 2 D-28 for `configuration.*`.

**Rationale**: `LogRecord.payload` and `LogRecord.extra` are `dict[str, Any]` by design (carry arbitrary structured payloads). `MetricRegistry.snapshot` returns `dict[str, Any]`. Allowing explicit `Any` here is intentional + matches Phase 2 precedent.

---

## D-15: `JsonlFileSink` rotation policy uses LOG-01 cooldown

**Decision**: `RotatingFilePolicy` rotates by size (default 10 MiB) AND time (daily at 00:00 local). On rotation failure, LOG-01 marker fires and sink enters a 60-second cooldown (default) where it skips rotation attempts.

**Source**: Blueprint §6 Sinks; LOG-01 marker convention.

**Rationale**: Prevents rotation thrash on disk-full / permission errors. Cooldown configurable.

---

## D-16: Standard library only (NO ujson / orjson dependency)

**Decision**: Use stdlib `json` for JSONL serialization (with `default=` callback for unsupported types like `datetime`, `Path`, `SecretStr`).

**Source**: Phase 0 baseline — no ujson/orjson in `pyproject.toml dependencies`.

**Rationale**: Avoids adding a dependency just for serialization speed. Stdlib `json` performance is adequate for log volumes <10K records/sec; can be revisited if profiling shows bottleneck.

---

## D-17: All observers receive `EventPublisher` for re-emission (NOT direct logger access)

**Decision**: Each observer (e.g., `AuditFailureSubscriber`, `EventingObserver`) receives the `StructuredLogger` instance via constructor injection. Observers DO NOT import a global logger.

**Source**: II-04 dependency injection principle (across all phases); Phase 1 + 2 pattern.

**Rationale**: Testability — each observer testable with a mock logger.

---

## D-18: `__all__` ordering = grouped-by-sub-package (NOT alphabetical)

**Decision**: Top-level `__init__.py` exports re-grouped by sub-package origin (records, redaction, sinks, bootstrap, etc.) with `# ---- <sub-package> ----` comments. RUF022 ignored.

**Source**: Phase 1 + 2 pattern.

**Rationale**: Easier to reason about provenance + matches existing project convention.

---

## D-19: Structured `__all__` size cap

**Decision**: Top-level `logging_diagnostics/__init__.py` re-exports ~50 public symbols (Protocols + key concrete classes + factories + enums). Heavy machinery (concrete observer classes) accessed via sub-package imports.

**Source**: Phase 1 `shared_primitives/__init__.py` pattern (~50 re-exports for ~80 internal types).

**Rationale**: Lean public surface; sub-packages always reachable via explicit `from logging_diagnostics.observers import AuditFailureSubscriber`.

---

## D-20: `LoggingError` base class extends `CrossCuttingError`

**Decision**: All Logging-specific errors (`LoggingSetupError`, `RedactorError`, `SinkWriteError`, `MarkerRegistryError`, `SentryAdapterError`, etc.) inherit from `CrossCuttingError` (Phase 1).

**Source**: Phase 1 `shared_primitives/contracts/cross_cutting_error.py`; Phase 2 `configuration/errors.py` inheritance pattern.

**Rationale**: Uniform error hierarchy across all horizontal layers; allows top-level `except CrossCuttingError` catch.

---

## D-21: Hypothesis tests for redaction patterns + correlation IDs

**Decision**: Per Blueprint §29 acceptance + I21 baseline, write Hypothesis property tests:
- `test_redactor_secret_patterns_property`: every regex layer scrubs synthetic secret strings.
- `test_redactor_path_property`: paths normalized to `<HOMEDIR>/...` regardless of OS.
- `test_redactor_idempotent_property`: `scrub(scrub(x)) == scrub(x)` for all inputs.
- `test_correlation_id_uniqueness_property`: 1000 IDs all distinct; format matches UUID4-hex.
- `test_diagnostic_id_format_property`: all IDs match `f"diag-[a-f0-9]{32}"`.

**Rationale**: Property tests catch edge cases that example-based tests miss (Phase 1 precedent).

---

## D-22: `event_subscriber_registry` weakrefs + WeakSet (NO strong references to subscribers)

**Decision**: `EventSubscriberRegistry` stores subscribers as a list of strong references (NOT WeakSet) because Logging owns its own subscribers' lifetime — Phase 1 SubscriberRegistry uses WeakSet for arbitrary subscribers; Logging-owned subscribers live until Logging shutdown.

**Source**: Phase 1 `subscriber_registry.py` uses WeakSet for in-process bus; Logging's registry is a separate concept (it OWNS subscribers).

**Rationale**: Logging shut-down semantics own subscriber lifecycle. WeakSet would cause subscribers to be GC'd if no other reference holds them.

---

## D-23: Tests folder mirror `tests/unit/logging_diagnostics/`

**Decision**: All tests live under `tests/unit/logging_diagnostics/` mirroring the package structure (`tests/unit/logging_diagnostics/redaction/`, `tests/unit/logging_diagnostics/observers/`, etc.).

**Source**: Phase 1 + 2 pattern.

**Rationale**: Convention; pytest auto-discovery; `tests/unit/configuration/` already follows this.

---

> **التاريخ**: 2026-05-07.
> **عَدَد القَرارات**: 23.
