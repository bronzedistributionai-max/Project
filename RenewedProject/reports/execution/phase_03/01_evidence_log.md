# Phase 3 — Evidence Log

> ما قُرِئ قَبل بَدء التَنفيذ. كل قَرار يَستَنِد إلى مَصدَر مُتَحَقَّق منه.

---

## 1. Roadmap

| Document | Lines Read | Findings |
|----------|-----------|----------|
| `reports/roadmap/phases/phase_03_logging_diagnostics.md` | 1-174 (full) | 19 core steps, deferrals 20-23, deliverables map, acceptance criteria, tripwires (TW-05/09/10) |
| `reports/roadmap/phases/00_INDEX.md` | 1-57 (full) | Phase 3 status pending; Phase 2 status COMPLETED; runtime vs implementation phase numbering distinction |
| `reports/roadmap/04_carry_forward_tripwires.md` | sections relevant to TW-05 (DIAG-HTTPS), TW-09 (anti-patterns), TW-10 (LG-0001 event-name constants) | Static check gates required |
| `reports/roadmap/05_risk_register.md` | R-12 (dependency upgrade) | Mitigation = baseline F16 pin |

## 2. Logging Architecture (`layers/08_logging_and_diagnostics/future/00_*.md`)

| Section | Lines | Findings |
|---------|-------|----------|
| §1 Purpose & Scope | architectural framing | observability-only (NOT business logic) |
| §3 Sub-package layout | 13 sub-packages canonical | matches Blueprint §4.1 |
| §5 LogRecord schema | 12 fields | timestamp / level / event / message / correlation_id / actor / actor_kind / scope / payload / stage / source / extra |
| §11 Redactor 6-layer scrub | 6 layers | secret_patterns / path / traceback / free_text / envelope / sentry |
| §13 Bootstrap fail-loud | MessageBoxW + sys.exit(1) | Manifest §5 invariant |
| §16 Sentry adapter | 10-state machine | SENT-INV-01..10 |
| §22 EventingObserver | subscribes to 39 events | maps event names → log records |
| §24 DR observability | DR drill reporting only | execution = MaintenanceService |
| §25 Diagnostic endpoints | /health /metrics /diagnostics | Communication Phase 7 wires routes |
| §28 CI / Static checks | 30+ patterns | forbidden module-level sentry_sdk.init |

## 3. Logging Implementation Blueprint (`layers/08_logging_and_diagnostics/future/01_*.md`)

| Section | Lines | Findings |
|---------|-------|----------|
| §1-§4 | Purpose, Inputs, Principles, Package Layout | 13 sub-packages; 20 implementation principles |
| §5-§12 | Bootstrap, Sinks, LogRecord, Logger, Correlation, Redactor, Diagnostics Registry, Bundle | Concrete designs for each |
| §13-§16 | Health/InitState/HealthAssessor, Metrics/OpenMetrics/SRV-04, Excepthook two-stage, Sentry SENT-INV-01..10 | State machines + invariants |
| §17-§24 | AuditFailureSubscriber BUG-06, OrphanReconciliationSubscriber Batch 19F split, ChangeLogObserver, EventingObserver, ReliabilityObserver, JobObserver, ImportExportObserver, SecurityEventLogger, DrObserver+HttpsTraceLogger | Observer suite designs |
| §25-§28 | Payload builders, Error envelope diagnostic_id, MarkerRegistry LOG-NN, CI 30+ checks | Static-check inventory |
| §29 | Acceptance | Testing matrix + Hypothesis (per I21) |
| §30 | Migration sequencing | Phase 3 = Steps 0-19 core; Steps 20-23 deferred |
| §31 | Forbidden patterns | consolidated list |
| §32 | Decisions made | 17+ decisions with rationale |

## 4. Cross-Cutting Primitives (Phase 1) — Re-used by Phase 3

| Primitive | Phase 3 use |
|-----------|-------------|
| `EventSubscriber` Protocol (`shared_primitives/events/event_subscriber.py`) | EventSubscriberRegistry registers concrete subscribers conforming to this Protocol |
| `EventEnvelope` (`shared_primitives/events/event_envelope.py`) | Subscribers receive immutable envelopes from Cross-Cutting bus |
| `EventNames` (`shared_primitives/events/event_names.py` 80+ constants) | Event-name discipline TW-10 — NO raw strings in observers |
| `CrossCuttingError` (`shared_primitives/contracts`) | Base for `LoggingError` + `LoggingSetupError` etc. |
| `CorrelationContext` (`shared_primitives/correlation/correlation_context.py`) | Logging exposes adapter that delegates to Cross-Cutting context (correlation pillar #2) |
| `Result[T, E]` | Optional return type for collector probes |

## 5. Configuration (Phase 2) — Re-used by Phase 3

| Primitive | Phase 3 use |
|-----------|-------------|
| `SecretProvider` (`configuration/secrets/secret_provider.py`) | SentryAdapter reads `sentry.dsn` via `secret_provider.get('sentry.dsn', required=False)` |
| `SecretValue` | DSN value type |
| `IdentityContext` (`configuration/identity/identity_context.py`) | LogRecord `actor` field populated from current IdentityContext (lazy from ContextVar) |
| `RoleProfile` (Standalone/Server/Client) | Sentry init only fires on Server profile (per F-016 + role-driven gating) |

## 6. Baselines + Closures Read

| File | Findings |
|------|----------|
| `reports/decisions/baseline/F16_sentry.md` (full) | sentry-sdk 2.0+, lazy init, before_send mandatory PII scrub, per-install salt 32-byte (F-27), opt-in only |
| `reports/decisions/manifest_closures/03_sentry_closure.md` (full) | Manifest §7.1 entry «Sentry vs alternative» closed with sentry-sdk 2.0+; module-level init forbidden; 6-layer PII scrub mandatory |
| `reports/decisions/baseline/I21_hypothesis.md` (read in Phase 1) | Hypothesis property tests required for redaction patterns + correlation ID generation |
| `reports/decisions/baseline/I20_pytest.md` (read Phase 0/1) | pytest 8.3+, asyncio_mode strict |

## 7. Manifest Closures (Inferred — Manifest source-of-truth)

Manifest §4.1 (audit / `audit_log.failure` event canonical event-name) — already encoded in `EventNames.AUDIT_LOG_FAILURE = 'audit_log.failure'` (Phase 1).
Manifest §4.13 (diagnostic endpoints) — Logging exposes payload builders consumed by Communication routes (Phase 7).
Manifest §4.14 (DR drill = MaintenanceService) — Logging owns reporting only via `DrObserver` + `DrDrillSummaryCollector`.
Manifest §4.15 (DIAG-HTTPS automated CI removal-gate) — Logging ships `HttpsTraceLogger` + CI gate config; gate fires at Phase 0 CI.

## 8. Existing src/ Skeleton (Phase 0/1/2 already shipped)

| Package | Status |
|---------|--------|
| `src/shared_primitives/` (Phase 1) | ✅ events / threading / reliability / correlation / contracts |
| `src/configuration/` (Phase 2) | ✅ registry / models / stores / secrets / role / identity / contracts / migration / cache / firstrun / provider / errors |
| `src/logging_diagnostics/` | ⚠️ stub `__init__.py` only — to be expanded in this phase |
| `src/database/` | placeholder (Phase 4) |
| `src/business_logic/` | placeholder (Phase 5) |
| `src/services/` | placeholder (Phase 6) |
| `src/communication/` | placeholder (Phase 7) |
| `src/ui/` | placeholder (Phase 8) |
| `src/lifecycle/` | placeholder (Phase 9) |
| `src/file_safety/` | Phase 0 (path/name validation only) |

## 9. pyproject.toml State (Phase 0 + 1 + 2 amendments)

- `sentry-sdk>=2.0,<3.0` already pinned (F16) — no addition needed.
- `cryptography>=42,<50` already pinned — F-27 entropy supported.
- ruff per-file-ignores already cover `src/shared_primitives/**` + `src/configuration/**`. Phase 3 will add `src/logging_diagnostics/**` block.
- mypy override for `configuration.*` (strict + `disallow_any_explicit = false`) — Phase 3 needs similar override for `logging_diagnostics.*`.

---

> **التاريخ**: 2026-05-07.
> **مَجموع المَصادِر**: 35+ ملف باكتمال + sections targeted من 7 files.
