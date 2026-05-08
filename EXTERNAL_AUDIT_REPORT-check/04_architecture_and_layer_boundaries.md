# Architecture And Layer Boundaries

## Layer boundary status

The project generally uses clear packages under `src/`:

- `shared_primitives`
- `configuration`
- `logging_diagnostics`
- `database`
- `business_logic`
- `services`
- placeholder packages such as `communication`, `ui`, `lifecycle`, and `file_safety`

The broad package layout is consistent with a phased architecture, but several implemented boundaries are not yet trustworthy.

## Business Logic purity

Status: **PASS with evidence**.

Evidence:

- `tests/unit/business_logic/contracts/test_clock.py` statically scans Business Logic for forbidden direct clock calls, including `date.today`, `datetime.now`, `datetime.utcnow`, `time.time`, and `time.monotonic`.
- `src/business_logic/dates/dates.py` and `src/business_logic/notifications/notifications.py` do not depend on Database, Eventing, or Reliability packages.
- F-039 date conversion keeps a `column_confirmed_as_date` control path instead of silently coercing unconfirmed numeric values.

Risk:

- Business Logic imports Configuration model types. This is consistent with the Phase 5 report's "Configuration types-only" rule, but it should remain tightly controlled.

## Services boundary

Status: **REQUIRED FIX**.

Evidence:

- `src/services/application/case_service.py` calls a repository method, then separately calls `_safe_audit_write(...)`.
- `src/database/repositories/case_repository.py` already appends audit rows inside the same database transaction through `_append_audit_or_fail(..., connection=conn)`.
- `src/services/contracts/audit.py` describes audit writes as atomic with the active transaction, but the service call happens after the repository transaction has already returned.

Conclusion:

Services are not merely orchestrating in the case audit path. They introduce a second audit write path with different transactional semantics.

## Eventing boundary

Status: **BLOCKER**.

Evidence:

- `src/database/audit/audit_event_publisher.py` publishes database audit events.
- `src/logging_diagnostics/observers/audit_failure.py` subscribes to the same audit events.
- `src/shared_primitives/events/event_bus.py` validates event names against `EventRegistry` on publish and subscribe.
- No database event registration function or `EventDefinition` entries for those audit events were found.

Conclusion:

The event boundary looks centralized on paper, but real publish/subscribe wiring for implemented database/logging events is incomplete.

## Configuration boundary

Status: **mostly PASS**.

Evidence:

- `ThresholdPolicy` and `NotificationPolicy` exist under Configuration models.
- `SettingsDefinitionRegistry` has policy definitions.
- Configuration event registration is isolated in `src/configuration/provider/config_provider.py`.

Risk:

- `NotificationConfig` remains a transitional aggregate. The current shape is understandable, but the project needs explicit follow-up to prevent duplicate policy sources.

## Logging boundary

Status: **PASS for redaction design; WARNING for event registration**.

Evidence:

- `src/logging_diagnostics/external/sentry_adapter.py` configures Sentry with `before_send=self._redactor.scrub_event`.
- `src/logging_diagnostics/redaction/sentry_scrubber.py` delegates to the envelope scrubber before external reporting.

Risk:

- Logging observers subscribe to audit events that are not currently registered, so the design cannot be considered integration-ready.

## Subpackage layout

Status: **mostly PASS for implemented Phase 6 Services**.

Evidence:

- `tests/unit/services/test_static_invariants.py` enforces services subpackage layout and mirrored tests for services.

Risk:

- Several future-phase packages are placeholders only. That is not a Phase 6 defect, but Phase 7 must not treat placeholders as completed implementation.
