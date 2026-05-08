# Sources Read

This file lists the most important files inspected. It is not a claim that only these files were searched; broad `rg` scans were also used across `RenewedProject/`.

## Project and configuration

- `RenewedProject/pyproject.toml`
- `RenewedProject/alembic.ini`
- `RenewedProject/docker-compose.test.yml`
- `RenewedProject/docs/database_runbook.md`

## Roadmap, execution reports, and decisions

- `RenewedProject/reports/execution/00_INDEX.md`
- `RenewedProject/reports/execution/phase_04/00_INDEX.md`
- `RenewedProject/reports/execution/phase_04/02_decisions_log.md`
- `RenewedProject/reports/execution/phase_04/03_files_created.md`
- `RenewedProject/reports/execution/phase_04/99_completion.md`
- `RenewedProject/reports/execution/phase_05/99_completion.md`
- `RenewedProject/reports/execution/phase_06/02_decisions_log.md`
- `RenewedProject/reports/execution/phase_06/99_completion.md`
- `RenewedProject/reports/decisions/new_findings/00_INDEX.md`
- `RenewedProject/reports/decisions/new_findings/02_tw06_f039_ux_policy.md`
- `RenewedProject/reports/decisions/new_findings/03_phase6_configuration_extension_for_bl_policies.md`
- `RenewedProject/reports/roadmap/06_acceptance_gates.md`

## Shared primitives and contracts

- `RenewedProject/src/shared_primitives/events/event_names.py`
- `RenewedProject/src/shared_primitives/events/event_registry.py`
- `RenewedProject/src/shared_primitives/events/event_bus.py`
- `RenewedProject/src/shared_primitives/reliability/retry_executor.py`
- `RenewedProject/src/shared_primitives/reliability/circuit_breaker.py`
- `RenewedProject/src/shared_primitives/reliability/timeouts.py`

## Configuration

- `RenewedProject/src/configuration/models/threshold_policy.py`
- `RenewedProject/src/configuration/models/notification_policy.py`
- `RenewedProject/src/configuration/models/notification.py`
- `RenewedProject/src/configuration/registry/definitions.py`
- `RenewedProject/src/configuration/registry/settings_registry.py`
- `RenewedProject/src/configuration/provider/config_provider.py`
- `RenewedProject/src/configuration/secrets/default_secret_provider.py`
- `RenewedProject/src/configuration/secrets/dpapi_backend.py`
- `RenewedProject/src/configuration/secrets/fernet_backend.py`

## Business logic

- `RenewedProject/src/business_logic/dates/dates.py`
- `RenewedProject/src/business_logic/notifications/notifications.py`
- `RenewedProject/src/business_logic/*`
- `RenewedProject/tests/unit/business_logic/dates/test_dates.py`
- `RenewedProject/tests/unit/business_logic/contracts/test_clock.py`

## Database

- `RenewedProject/src/database/connection/*`
- `RenewedProject/src/database/repositories/case_repository.py`
- `RenewedProject/src/database/audit/audit_event_publisher.py`
- `RenewedProject/src/database/audit/audit_failure_latch.py`
- `RenewedProject/src/database/migrations/env.py`
- `RenewedProject/tests/_db_harness/postgres_harness.py`
- `RenewedProject/tests/unit/database/conftest.py`

## Services

- `RenewedProject/src/services/application/case_service.py`
- `RenewedProject/src/services/application/import_service.py`
- `RenewedProject/src/services/application/export_service.py`
- `RenewedProject/src/services/application/file_service.py`
- `RenewedProject/src/services/application/maintenance_service.py`
- `RenewedProject/src/services/application/notification_cycle_service.py`
- `RenewedProject/src/services/contracts/audit.py`
- `RenewedProject/src/services/contracts/scheduler.py`
- `RenewedProject/src/services/eventing/registration.py`
- `RenewedProject/tests/unit/services/test_static_invariants.py`

## Logging and diagnostics

- `RenewedProject/src/logging_diagnostics/external/sentry_adapter.py`
- `RenewedProject/src/logging_diagnostics/redaction/envelope_scrubber.py`
- `RenewedProject/src/logging_diagnostics/redaction/sentry_scrubber.py`
- `RenewedProject/src/logging_diagnostics/observers/audit_failure.py`
