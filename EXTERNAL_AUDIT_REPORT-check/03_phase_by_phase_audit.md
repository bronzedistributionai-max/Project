# Phase By Phase Audit

## Phase 0

Verdict: **conditionally acceptable**.

Evidence:

- Current local gates pass: Ruff, Ruff format check, mypy over `src`, pytest.
- The project has the expected package skeletons under `src/`.

Risk:

- Later governance files drift from the central execution index. Phase 0 itself is not the source of the drift, but the governance system created in early phases is not being maintained consistently.

## Phase 1

Verdict: **conditionally acceptable, but event registry completeness is not yet true**.

Evidence:

- `src/shared_primitives/events/event_names.py` provides a central `EventNames` class.
- `src/shared_primitives/events/event_bus.py` validates event definitions on publish and subscribe via `EventRegistry.get(...)`.
- Reliability primitives exist under `src/shared_primitives/reliability/`.

Blocking carry-forward:

- Implemented database/logging paths use `EventNames.AUDIT_WRITE_FAILED`, `AUDIT_WRITE_SUCCEEDED`, and `AUDIT_LOG_FAILURE`, but no database event registration was found. Real bus wiring will fail. See `12_findings_register.md`, F-004.

## Phase 2

Verdict: **mostly acceptable after Phase 6 extension, but governance closure is stale**.

Evidence:

- `src/configuration/models/threshold_policy.py` and `src/configuration/models/notification_policy.py` exist.
- `src/configuration/registry/definitions.py` and `src/configuration/registry/settings_registry.py` contain settings definitions/registry behavior.
- `src/configuration/provider/config_provider.py` registers configuration events.

Failure:

- `reports/decisions/new_findings/03_phase6_configuration_extension_for_bl_policies.md` still says `OPEN - Phase 6 Prerequisite`, while Phase 6 completion says the same finding is closed. This is governance drift, not a code failure.

## Phase 3

Verdict: **not cleanly acceptable for integrated event wiring**.

Evidence:

- Logging redaction exists and Sentry receives scrubbed events through `before_send`.
- `src/logging_diagnostics/observers/audit_failure.py` subscribes to audit events using `EventNames`.

Failure:

- The subscribed audit events are not registered in the event registry. Since `InProcessEventBus.subscribe(...)` validates descriptors, the observer cannot be wired to a real bus until the missing definitions are added.

## Phase 4

Verdict: **code direction is PostgreSQL-only, but Phase 4 is not acceptable as documented**.

Evidence supporting current code:

- `tests/_db_harness/postgres_harness.py` uses PostgreSQL and Alembic.
- `tests/unit/database/conftest.py` uses strict PostgreSQL mode via `REQUIRE_POSTGRES=1`.
- `docs/database_runbook.md` forbids SQLite as an acceptance fallback.
- The full pytest run in this audit reported `1025 passed` with no skips.

Failures:

- Phase 4 completion/index/files-created docs still claim SQLite fallback and SQLite-based test acceptance in multiple places.
- Phase 4 decision log revokes SQLite acceptance under D-24, but old decision text remains nearby and the completion docs were not corrected.

## Phase 5

Verdict: **not fully acceptable until coverage evidence and F-039 scope are corrected**.

Evidence supporting implementation:

- Business Logic package passed mypy through global project mypy.
- Tests include static enforcement against `date.today`, `datetime.now`, `datetime.utcnow`, `time.time`, and `time.monotonic`.
- F-039 user-choice behavior is implemented in `src/business_logic/dates/dates.py` with tests.

Failures:

- Phase 5 completion claims Business Logic coverage >=95% but also says coverage measurement is deferred to Phase 9. The acceptance gate requires coverage evidence.
- Reports state F-039 is wired into the Phase 6 import pipeline, but the Phase 6 service consumes already parsed rows and does not implement the user-choice analysis/prompt flow.

## Phase 6

Verdict: **not acceptable for closure**.

Evidence supporting implementation:

- Services source exists under subpackages.
- `tests/unit/services/test_static_invariants.py` enforces several service-layer invariants.
- Local `ruff`, `ruff format --check`, `mypy src`, and `pytest` all pass.

Failures:

- `pyproject.toml` has no strict mypy override for `services.*`.
- Services per-file Ruff ignores are broad.
- Service audit path conflicts with repository audit transaction semantics.
- Eventing static checks only cover `src/services`, not database/logging event publish/subscribe paths.
- Central execution index still says Phase 6 is pending while Phase 6 completion says complete.

## Phase 7 readiness

Verdict: **not ready**.

Minimum required before Phase 7:

1. Register all implemented event names used by database/logging paths.
2. Put `services.*` under a strict mypy override or explicitly document and approve the exception.
3. Resolve the duplicate/non-atomic service audit path.
4. Correct stale governance docs and finding statuses.
5. Produce real coverage evidence for the gates that claim coverage.
