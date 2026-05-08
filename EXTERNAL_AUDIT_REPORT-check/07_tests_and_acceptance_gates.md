# Tests And Acceptance Gates

## Tests run in this audit

Executed from `RenewedProject/`:

```powershell
$env:PYTHONDONTWRITEBYTECODE='1'; .venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider
```

Result:

```text
1025 passed in 21.52s
```

This is a strong baseline signal. It is not enough to accept every phase.

## Database acceptance environment

Status: **mostly PASS**.

Evidence:

- `tests/_db_harness/postgres_harness.py` uses PostgreSQL and Alembic upgrade to head.
- `tests/unit/database/conftest.py` supports strict PostgreSQL mode with `REQUIRE_POSTGRES=1`.
- `docs/database_runbook.md` states SQLite is forbidden as acceptance proof or fallback.
- The pytest run produced no skips.

Residual risk:

- I did not rerun the database suite with `REQUIRE_POSTGRES=1` explicitly. The current run still passed without skips, which indicates the harness was available in this environment.

## Coverage gates

Status: **REQUIRED FIX**.

Evidence:

- `reports/roadmap/06_acceptance_gates.md` defines coverage expectations, including core line coverage and branch coverage for invariants.
- `reports/execution/phase_05/99_completion.md` claims Business Logic coverage >=95%.
- The same Phase 5 completion report says coverage measurement is deferred to Phase 9 and branch coverage is not enforced gate-side.

Conclusion:

Coverage is claimed but not proven. Passing pytest is not coverage evidence.

## Pre-commit

Status: **unverified by this audit**.

Reason:

I did not run pre-commit because hooks can mutate files. Any report claim that pre-commit passed remains report evidence only, not independent audit evidence.

## Test depth observations

PASS:

- Business Logic date clock restrictions have a real AST/token-aware test.
- Services static invariants test several architectural rules.
- PostgreSQL harness is present and appears active.

REQUIRED FIX:

- Event registry completeness is not tested for database/logging events.
- Services strict typing is not enforced by mypy configuration.
- Audit transaction semantics are not covered by tests; tests use no-op/stub audit ports.

