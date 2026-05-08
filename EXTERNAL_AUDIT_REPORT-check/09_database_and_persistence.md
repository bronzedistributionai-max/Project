# Database And Persistence

## PostgreSQL source of truth

Status: **PASS in current code, FAIL in stale docs**.

Evidence supporting current code:

- `tests/_db_harness/postgres_harness.py` uses PostgreSQL and Alembic.
- `tests/unit/database/conftest.py` provides strict PostgreSQL behavior through `REQUIRE_POSTGRES=1`.
- `docs/database_runbook.md` forbids SQLite as acceptance proof or fallback.
- The audit pytest run reported `1025 passed` and no skips.

Contradicting stale docs:

- `reports/execution/phase_04/99_completion.md` still claims SQLite fallback and SQLite acceptance behavior.
- `reports/execution/phase_04/03_files_created.md` still lists SQLite harness artifacts.

## Alembic and schema

Status: **mostly PASS**.

Evidence:

- Alembic config is present.
- PostgreSQL test harness runs Alembic upgrade to head.
- Database tests passed in the audit environment.

Limit:

- This audit did not separately inspect every generated DDL object against every blueprint claim. The passing PostgreSQL test suite is evidence, not complete proof.

## Audit transaction semantics

Status: **REQUIRED FIX**.

Evidence:

- `src/database/repositories/case_repository.py` uses `self._engine.begin()` and writes audit through `_append_audit_or_fail(..., connection=conn)` before the transaction closes.
- `src/services/application/case_service.py` performs repository writes, then separately calls `_safe_audit_write(...)`.
- `_safe_audit_write(...)` catches `Exception` and suppresses it.
- `src/services/contracts/audit.py` describes audit writes as atomic with the active transaction.

Conclusion:

There are two incompatible audit models:

1. Repository audit is transactional and fail-closed.
2. Service audit is post-repository, best-effort, and fail-open.

Both cannot be treated as the same invariant.

## Repository SQL leakage

Status: **PASS in inspected service paths**.

Evidence:

- Services consume repository/contracts and do not directly embed SQL in inspected application service files.

## Soft delete, OCC, generation counters, audit trail

Status: **partially verified**.

Evidence:

- Case repository contains soft-delete/restore/update paths and audit append calls.
- Database tests passed.

Limit:

- Full blueprint-by-blueprint verification of every persistence invariant would require an additional schema-level checklist. No direct contradiction was found beyond audit/eventing/doc drift.

