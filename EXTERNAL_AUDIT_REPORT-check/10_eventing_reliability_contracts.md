# Eventing Reliability Contracts

## EventNames centralization

Status: **partially PASS, materially incomplete**.

Evidence:

- `src/shared_primitives/events/event_names.py` centralizes event name constants.
- Services publish via `EventNames` and are checked by `tests/unit/services/test_static_invariants.py`.

Failure:

- Database event publishing is outside the Services-only static check.
- Database audit publisher methods accept `event_name: str`, allowing variable event names to be forwarded to the event bus.

## Event registry completeness

Status: **BLOCKER**.

Evidence:

- `src/shared_primitives/events/event_bus.py` validates events through `EventRegistry.get(...)` on publish and subscribe.
- `src/database/audit/audit_event_publisher.py` publishes audit events such as audit failure/success events.
- `src/logging_diagnostics/observers/audit_failure.py` subscribes to audit failure/success events.
- No `EventDefinition` registration for these database audit events was found.

Consequence:

Real bus wiring will fail when these implemented components are connected.

## Local event constants

Status: **PASS for Services only**.

Evidence:

- `tests/unit/services/test_static_invariants.py` checks for local event constant classes such as `_CaseEvents` / `_MaintenanceEvents`.

Limit:

- This is not a project-wide check.

## Post-commit semantics

Status: **not fully proven**.

Evidence:

- Service repositories expose post-commit patterns in some places.
- However, database audit event publishing is independent of repository transaction semantics and missing registry definitions prevent integrated validation.

Conclusion:

Post-commit event correctness is not fully established by current tests.

## Reliability primitives

Status: **mostly PASS for Services**.

Evidence:

- Services use injected reliability primitives and services static tests check for no module-level CircuitBreaker and no obvious manual retry loop.
- `src/shared_primitives/reliability/retry_executor.py` owns retry behavior centrally.

Risk:

- Static checks are narrow and do not prove absence of every nested retry pattern outside Services.
