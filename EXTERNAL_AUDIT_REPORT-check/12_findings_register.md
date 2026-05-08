# Findings Register

## F-001

Severity: **REQUIRED FIX**

Affected files:

- `reports/execution/00_INDEX.md`
- `reports/execution/phase_05/99_completion.md`
- `reports/execution/phase_06/99_completion.md`

Evidence:

- `reports/execution/00_INDEX.md:28` lists Phase 5 as pending.
- `reports/execution/00_INDEX.md:29` lists Phase 6 as pending.
- `reports/execution/phase_05/99_completion.md:3` and `:259` claim Phase 5 completed clean.
- `reports/execution/phase_06/99_completion.md:3` claims Phase 6 final acceptance.

Why this is a problem:

The roadmap source of truth is stale and contradicts phase completion evidence.

Risk if not fixed:

Future work may start from the wrong phase state, skip prerequisites, or repeat already claimed work.

Recommendation:

Update the central execution index or downgrade the completion reports. One governance source must become authoritative.

Needs user decision: **No**

Type: **documentation issue / governance issue**

## F-002

Severity: **REQUIRED FIX**

Affected files:

- `reports/decisions/new_findings/00_INDEX.md`
- `reports/decisions/new_findings/03_phase6_configuration_extension_for_bl_policies.md`
- `reports/execution/phase_06/99_completion.md`

Evidence:

- `reports/decisions/new_findings/00_INDEX.md:25` lists finding 03 as open.
- `reports/decisions/new_findings/03_phase6_configuration_extension_for_bl_policies.md:3`, `:68`, and `:85` say open / Phase 6 prerequisite.
- `reports/execution/phase_06/99_completion.md:221` says `new_findings/03` is closed by D-07.
- `reports/execution/phase_06/99_completion.md:231` says the finding can be marked closed.

Why this is a problem:

The same prerequisite is both open and closed.

Risk if not fixed:

Phase 7 may proceed while an official Phase 6 prerequisite remains open in the decisions system.

Recommendation:

Either close the finding everywhere with evidence, or reopen Phase 6 closure.

Needs user decision: **No**

Type: **documentation issue / governance issue**

## F-003

Severity: **REQUIRED FIX**

Affected files:

- `reports/execution/phase_04/99_completion.md`
- `reports/execution/phase_04/03_files_created.md`
- `reports/execution/phase_04/02_decisions_log.md`
- `docs/database_runbook.md`

Evidence:

- `reports/execution/phase_04/02_decisions_log.md:268` introduces D-24 as PostgreSQL-only and revokes D-04/D-12/D-13.
- `reports/execution/phase_04/02_decisions_log.md:270` says SQLite is not an acceptance test/proof/fallback.
- `docs/database_runbook.md:257`, `:264`, and `:265` forbid SQLite as source of truth, acceptance proof, or fallback.
- `reports/execution/phase_04/99_completion.md:59`, `:81`, `:109`, `:110`, `:121`, `:217`, and `:226` still claim SQLite fallback/test behavior.
- `reports/execution/phase_04/03_files_created.md:30`, `:75`, and `:117` still list SQLite-oriented artifacts/fixtures.

Why this is a problem:

The documentation trail preserves revoked architectural guidance.

Risk if not fixed:

SQLite can be reintroduced as an acceptance proof by someone following stale Phase 4 docs.

Recommendation:

Amend Phase 4 completion/files reports with explicit supersession notes pointing to D-24 and the runbook.

Needs user decision: **No**

Type: **documentation issue / architecture issue**

## F-004

Severity: **BLOCKER**

Affected files:

- `src/database/audit/audit_event_publisher.py`
- `src/database/audit/audit_failure_latch.py`
- `src/logging_diagnostics/observers/audit_failure.py`
- `src/shared_primitives/events/event_registry.py`
- `src/shared_primitives/events/event_bus.py`

Evidence:

- `src/database/audit/audit_event_publisher.py:72` publishes `EventNames.AUDIT_LOG_FAILURE`.
- `src/database/audit/audit_failure_latch.py:77` and `:100` publish `AUDIT_WRITE_SUCCEEDED` / `AUDIT_WRITE_FAILED`.
- `src/logging_diagnostics/observers/audit_failure.py:36-38` subscribes to `AUDIT_WRITE_FAILED`, `AUDIT_WRITE_SUCCEEDED`, and `AUDIT_LOG_FAILURE`.
- `src/shared_primitives/events/event_bus.py:250` defines subscription, `:260` validates descriptors with `self._registry.get(...)`, and `:288` validates publish with `self._registry.get(event_name)`.
- `src/shared_primitives/events/event_registry.py:137-144` raises `UnknownEventError` for unregistered names.
- `src/services/eventing/registration.py:77-219` registers Services-owned events, while the audit events above only appear in Database/Logging/test references, not in a database event registration module.

Why this is a problem:

Implemented components cannot be wired to the real event bus because their events are not registered.

Risk if not fixed:

Runtime event subscription/publish failures when logging/database audit components are integrated.

Recommendation:

Add database audit event definitions in the appropriate layer registration module and add a project-wide test that every used `EventNames` value has a registered `EventDefinition`.

Needs user decision: **No**

Type: **code issue / architecture issue / test issue**

## F-005

Severity: **REQUIRED FIX**

Affected files:

- `src/database/audit/audit_event_publisher.py`
- `tests/unit/services/test_static_invariants.py`

Evidence:

- `src/database/audit/audit_event_publisher.py:83` defines `publish_fine_grained(..., event_name: str, ...)`.
- `src/database/audit/audit_event_publisher.py:96` defines `publish_db_health(..., event_name: str, ...)`.
- `tests/unit/services/test_static_invariants.py:196-272` checks `.publish(...)` calls only for Services.
- `tests/unit/services/test_static_invariants.py:277-312` bans local `_XEvents` classes only for Services.

Why this is a problem:

The project claims centralized event names, but a non-service layer can pass unregistered/raw event names.

Risk if not fixed:

Raw event strings or invalid event names can enter the bus outside Services.

Recommendation:

Use typed/central event descriptors or restrict database publisher methods to explicit `EventNames` constants, and extend static checks beyond Services.

Needs user decision: **No**

Type: **code issue / test issue**

## F-006

Severity: **REQUIRED FIX**

Affected files:

- `pyproject.toml`
- `src/services/**`

Evidence:

- `pyproject.toml:430` sets global `strict = false`.
- `pyproject.toml:445`, `:461`, `:474`, `:493`, and `:509` add strict overrides for `shared_primitives.*`, `database.*`, `configuration.*`, `logging_diagnostics.*`, and `business_logic.*`.
- No `module = ["services.*"]` strict override exists in the mypy override section.

Why this is a problem:

Phase 6 Services rely on Protocol contracts but are not protected by strict mypy settings.

Risk if not fixed:

Type holes in service orchestration can pass the advertised `mypy src` gate.

Recommendation:

Add a strict mypy override for `services.*`, then fix or explicitly document any required exceptions.

Needs user decision: **Only if the team wants to intentionally keep Services non-strict**

Type: **code quality issue / test issue**

## F-007

Severity: **REQUIRED FIX**

Affected files:

- `reports/roadmap/06_acceptance_gates.md`
- `reports/execution/phase_05/99_completion.md`
- `reports/execution/phase_06/99_completion.md`

Evidence:

- `reports/roadmap/06_acceptance_gates.md:273-275` requires pytest-cov coverage thresholds.
- `reports/execution/phase_05/99_completion.md:113` claims BL coverage >=95%.
- The same line says coverage measurement is deferred to Phase 9 and branch coverage is not enforced gate-side.
- `reports/execution/phase_06/99_completion.md:239` claims comprehensive test coverage without coverage command evidence.

Why this is a problem:

Coverage claims are not supported by executed coverage evidence.

Risk if not fixed:

Critical decision-table or invariant paths may be untested while reports claim they are covered.

Recommendation:

Run and record coverage/branch coverage gates, or remove coverage acceptance claims until measured.

Needs user decision: **No**

Type: **test issue / documentation issue**

## F-008

Severity: **REQUIRED FIX**

Affected files:

- `src/database/repositories/case_repository.py`
- `src/services/application/case_service.py`
- `src/services/contracts/audit.py`

Evidence:

- `src/database/repositories/case_repository.py:105`, `:141`, `:196`, `:225`, `:280`, and `:333` open repository transactions with `self._engine.begin()`.
- `src/database/repositories/case_repository.py:119-125`, `:179`, `:215`, `:242`, `:311`, and `:348` append audit rows inside those transaction scopes.
- `src/database/repositories/case_repository.py:402-410` documents `_append_audit_or_fail(...)` as atomic with the business write.
- `src/services/application/case_service.py:189`, `:277`, `:337`, and `:382` call `_safe_audit_write(...)` after repository operations.
- `src/services/application/case_service.py:405-433` defines `_safe_audit_write(...)`, calls `self._audit.write_event(...)`, catches `Exception`, and suppresses it.
- `src/services/contracts/audit.py:22-25` says the port is responsible for using the active transaction context so audit rows are atomic with the domain change.

Why this is a problem:

The code contains two audit models with incompatible failure and transaction semantics.

Risk if not fixed:

Duplicate audit rows, missing audit rows, or false assumptions about atomic audit guarantees.

Recommendation:

Choose one audit ownership model. If repository owns transactional audit, remove or redefine service audit. If service audit owns it, make transaction context explicit and tested.

Needs user decision: **Yes, if audit ownership is a product/architecture policy**

Type: **architecture issue / code issue / test issue**

## F-009

Severity: **REQUIRED FIX**

Affected files:

- `reports/decisions/new_findings/02_tw06_f039_ux_policy.md`
- `reports/execution/phase_06/99_completion.md`
- `src/business_logic/dates/dates.py`
- `src/services/application/import_service.py`

Evidence:

- `reports/decisions/new_findings/02_tw06_f039_ux_policy.md:37` says Application Service must wire the user-prompt flow correctly.
- `reports/decisions/new_findings/02_tw06_f039_ux_policy.md:60-70` describes the confirmation flag and re-validation stage.
- `src/business_logic/dates/dates.py:418-422` exposes `column_confirmed_as_date`.
- `src/business_logic/dates/dates.py:497-504` returns `SUSPICIOUS_F039_MEDIAN_PRE_1970` when numeric values are unconfirmed.
- `src/services/application/import_service.py:81-97` defines `execute_plan(...)` over pre-parsed rows and documents "pre-parsed rows".
- `reports/execution/phase_06/99_completion.md:70` claims `ImportApplicationService.execute_plan` accepts a pre-confirmed plan and Stage 1/user-confirmed flags.

Why this is a problem:

The report claim is broader than the implemented service behavior.

Risk if not fixed:

Future UI/Communication phases may assume the confirmation flow already exists and fail to add it.

Recommendation:

Either implement the import analysis/confirmation service boundary or amend reports to say Phase 6 only preserves the pre-parsed contract.

Needs user decision: **No**

Type: **documentation issue / architecture issue**

## F-010

Severity: **WARNING**

Affected files:

- `pyproject.toml`
- `src/services/**`

Evidence:

- `pyproject.toml:392-407` ignores broad exception, silent exception, and complexity lint rules for `src/services/**/*.py`.

Why this is a problem:

Services are where orchestration complexity accumulates. Broad ignores reduce the value of Ruff as a guardrail.

Risk if not fixed:

God services and swallowed failures can grow without static friction.

Recommendation:

Narrow per-file ignores to explicit files/functions with justification, or replace broad exceptions with typed exception handling.

Needs user decision: **No**

Type: **code quality issue**

## F-011

Severity: **WARNING**

Affected files:

- `src/shared_primitives/events/event_names.py`
- `src/shared_primitives/events/event_registry.py`
- `src/services/eventing/registration.py`

Evidence:

- `src/shared_primitives/events/event_names.py:118-120` defines audit events.
- `src/shared_primitives/events/event_registry.py:291-439` builds the default registry with cross-cutting reliability/eventing events, not database audit events.
- `src/services/eventing/registration.py:77-219` registers service events only.
- `src/shared_primitives/events/event_registry.py:27-28` documents a future static check for matching `EventNames` to `EventDefinition`.

Why this is a problem:

Central event naming can drift faster than registry definitions.

Risk if not fixed:

Future integrations fail at runtime instead of during static gates.

Recommendation:

Add a static completeness test now for implemented packages, even if future phases add more event groups later.

Needs user decision: **No**

Type: **architecture issue / test issue**

## F-012

Severity: **PASS**

Affected files:

- `src/**`
- `tests/**`

Evidence:

- Audit-run command evidence: Ruff check passed.
- Audit-run command evidence: Ruff format check reported `426 files already formatted`.
- Audit-run command evidence: mypy over `src` reported success over 281 source files.
- Audit-run command evidence: pytest reported `1025 passed in 21.52s`.

Why this matters:

The current repository has a clean local baseline for the configured gates.

Risk if ignored:

None; this is positive evidence, but not sufficient for phase acceptance.

Recommendation:

Keep these gates as minimum gates, not final proof.

Needs user decision: **No**

Type: **test issue / PASS**

## F-013

Severity: **PASS**

Affected files:

- `tests/_db_harness/postgres_harness.py`
- `tests/unit/database/conftest.py`
- `docs/database_runbook.md`

Evidence:

- `tests/_db_harness/postgres_harness.py:1-21` says PostgreSQL is the only acceptance harness and SQLite fallback is forbidden.
- `tests/_db_harness/postgres_harness.py:72-110` recreates schema and runs Alembic `upgrade head`.
- `tests/unit/database/conftest.py:17-20` says `REQUIRE_POSTGRES=1` fails instead of skipping.
- `tests/unit/database/conftest.py:123-160` implements fail/skip modes and says SQLite is not fallback.
- `docs/database_runbook.md:342` defines Phase-4 approval as pytest exit 0 with `REQUIRE_POSTGRES=1` and DB tests passed.
- Audit-run pytest reported no skips.

Why this matters:

The current code/test harness has moved toward PostgreSQL-only acceptance.

Risk if ignored:

Stale Phase 4 docs may still mislead future work.

Recommendation:

Preserve PostgreSQL-only harness and fix stale docs.

Needs user decision: **No**

Type: **PASS / documentation issue**

## F-014

Severity: **PASS**

Affected files:

- `src/business_logic/dates/dates.py`
- `tests/unit/business_logic/dates/test_dates.py`
- `tests/unit/business_logic/contracts/test_clock.py`

Evidence:

- `tests/unit/business_logic/contracts/test_clock.py:77-103` scans Business Logic for forbidden direct clock calls.
- `src/business_logic/dates/dates.py:418-504` implements F-039 confirmation behavior.
- `tests/unit/business_logic/dates/test_dates.py:369-384` tests unconfirmed warning and confirmed conversion.

Why this matters:

The core Business Logic purity and user-choice policy are supported by code and tests.

Risk if ignored:

The remaining risk is integration, not this Business Logic function.

Recommendation:

Keep the BL behavior and wire the user-facing flow explicitly in later layers.

Needs user decision: **No**

Type: **PASS**

## F-015

Severity: **PASS**

Affected files:

- `src/services/**`
- `tests/unit/services/test_static_invariants.py`

Evidence:

- `tests/unit/services/test_static_invariants.py:196-272` checks service publish calls use `EventNames.X`.
- `tests/unit/services/test_static_invariants.py:277-312` forbids local `_XEvents` service constants.
- `tests/unit/services/test_static_invariants.py` also contains services layout/static invariant checks for the package.

Why this matters:

Phase 6 did add real structural checks.

Risk if ignored:

The checks are useful but narrower than claimed.

Recommendation:

Extend the checks; do not remove them.

Needs user decision: **No**

Type: **PASS / test issue**

## F-016

Severity: **INFO**

Affected files:

- `.pre-commit-config.yaml`
- phase completion reports claiming pre-commit execution

Evidence:

- This audit did not run pre-commit to avoid mutation.

Why this is a problem:

It is not a project defect, but it is an audit limitation.

Risk if not fixed:

Pre-commit claims remain report-only evidence.

Recommendation:

Run pre-commit in a controlled disposable copy and record output.

Needs user decision: **No**

Type: **test issue / audit limitation**
