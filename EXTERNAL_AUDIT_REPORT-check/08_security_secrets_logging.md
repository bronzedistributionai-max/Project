# Security Secrets Logging

## Secrets

Status: **mostly PASS with test-only caveat**.

Evidence:

- Secret provider implementations exist under `src/configuration/secrets/`.
- DPAPI and Fernet backends exist.
- No production plaintext secret was identified in the inspected source paths.

Caveat:

- `alembic.ini` and `docker-compose.test.yml` contain test database credentials such as `testuser` / `testpass`. These are test-environment credentials, not production secrets, but the runbook should keep warning that production URLs must not be stored there.

## Sentry and external reporting

Status: **PASS for redaction-before-send design**.

Evidence:

- `src/logging_diagnostics/external/sentry_adapter.py` initializes Sentry with `before_send=self._redactor.scrub_event`.
- `src/logging_diagnostics/redaction/sentry_scrubber.py` delegates to envelope scrubbing.
- `src/logging_diagnostics/redaction/envelope_scrubber.py` includes secret-like keys such as tokens, passwords, authorization, and database URL patterns.

Conclusion:

The intended external-reporting path scrubs before sending to Sentry.

## Diagnostics exposure

Status: **PASS for current phase; future risk**.

Evidence:

- No Communication endpoints were found for health/metrics exposure in current implemented packages.

Risk:

- Once Communication opens endpoints, diagnostics must be re-audited for secret leakage and redaction consistency.

## Logging boundary risk

Status: **WARNING**.

Evidence:

- Logging observers subscribe to audit events that are not currently registered in the event registry.

Conclusion:

Logging redaction is designed well, but event integration is not ready.

