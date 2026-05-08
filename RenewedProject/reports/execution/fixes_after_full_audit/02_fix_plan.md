# Fix Plan (per finding)

> Per-finding plan: problem / file / source-of-truth / proposed fix / impact /
> user decision needed?
>
> No code edited at the time of writing this plan.

---

## Foundational decision (governing every Phase-4 fix)

**Constitutional rule for the Database layer (per user directive 2026-05-08)**:

- PostgreSQL is the **only** source of truth.
- SQLite is **not** an acceptance test, **not** a proof of correctness for any
  Database invariant (schema / transactions / isolation / JSONB / Alembic /
  repositories / post-commit hooks).
- If SQLite remains anywhere, it must be **optional local smoke** only,
  explicitly documented as such, **never an acceptance gate**, and never
  allowed to bend PostgreSQL production semantics.
- Any code added solely to satisfy SQLite is removed or downgraded.

This rule overrides Phase 4 D-04 (which is hereby revoked — see R-04).

---

## 🔴 BLOCKERS

### B-01 / B-02 — Tests run on SQLite only; PG container never started

**Problem**: `tests/unit/database/conftest.py:71` constructs an in-memory SQLite
engine. All 87 Phase 4 tests run on SQLite. The PG container has never been
started — so the acceptance criteria measured against PostgreSQL (Blueprint
§13 + §15.2) are unverified.

**Source-of-truth**: Blueprint §15.2 lines 1318/1328/1346: «PostgreSQL test
instance per CI run (Docker container or pg_tmp)». Blueprint §16.1 step 1:
«PostgreSQL test harness (CI + local)».

**Files affected**:
- `tests/unit/database/conftest.py` (rewrite engine + db_transaction fixtures).
- `tests/unit/database/lifecycle/test_lifecycle.py` (drop `_sqlite_engine_factory`).

**Proposed fix**:
1. New helper `tests/_db_harness/postgres_harness.py` that:
   - Reads env `POSTGRES_TEST_URL` (default
     `postgresql+psycopg://testuser:testpass@localhost:5433/trademark_test`).
   - Tries to connect; returns `(engine, reachable: bool)`.
2. `conftest.py` `engine` fixture (session-scoped):
   - If `reachable=False`, `pytest.skip` the entire database test session with
     a clear message + the SQLite-forbidden policy citation.
   - If `reachable=True`, run Alembic upgrade head (programmatic) on the
     fresh test DB; create extensions (pg_trgm + pgcrypto are auto-created
     via init_extensions.sql); yield engine.
3. New per-test fixture `db_session` (function-scoped): wraps each test in a
   nested transaction that is rolled back, so tests don't pollute each other.

**Production behavior change?** No — only test infrastructure.

**User decision required?** No — operator may need to keep Docker Desktop
running OR set `POSTGRES_TEST_URL` to a remote PG. This is documented.

**Cross-phase impact?** None (tests only).

---

### B-03 — `JSON` instead of `JSONB`; CHECK behind DDL event

**Problem**: `src/database/schema/tables/cases.py` declares
`Column('user_fields', JSON, ...)` and the structural CHECK is wrapped in a
`DDL(...)` listener gated to `dialect='postgresql'`. SQLite tests bypass the
check entirely; production schema differs from Blueprint.

**Source-of-truth**: Blueprint §10.1 line 826 (`user_fields JSONB NOT NULL DEFAULT '{}'`); §10.4 line 860 (`CHECK (jsonb_typeof(user_fields) = 'object')` listed inline as a table-level constraint, NOT a DDL event); §12.1 line 1028 («`CHECK (jsonb_typeof(user_fields) = 'object')`» as part of the cases table's important constraints).

**Files affected**:
- `src/database/schema/tables/cases.py`.
- `src/database/schema/tables/history_log.py` (`payload` JSON → JSONB).
- `src/database/schema/tables/column_meta.py` (`validation_rules` JSON → JSONB).
- `src/database/repositories/case_repository.py` (`_row_to_dto` no longer needs to JSON-decode strings on SQLite).
- `src/database/repositories/column_meta_repository.py` (same).
- `src/database/repositories/history_repository.py` (same).
- `src/database/repositories/search_repository.py` (`cast(user_fields, String)` → use JSONB-aware operators on PG).

**Proposed fix**:
1. `from sqlalchemy.dialects.postgresql import JSONB` in each table module.
2. Replace `JSON` column types with `JSONB`.
3. Remove the `DDL(...)`+`event.listen(..., 'after_create', ...)` block from
   `cases.py`.
4. Add inline `CheckConstraint("jsonb_typeof(user_fields) = 'object'", name='user_fields_is_object')`.
5. Repositories: psycopg auto-decodes JSONB to `dict` — simplify `_row_to_dto`
   functions (drop the `isinstance(..., str)` JSON-decode fallback).

**Production behavior change?** Aligns to Blueprint. No semantic regression on
PostgreSQL; the `JSON` type was only a portability hack.

**User decision required?** No.

**Cross-phase impact?** None outside Phase 4.

---

### B-04 — `PortableBigInteger` SQLite hack

**Problem**: `src/database/schema/metadata.py:39-40` declares
`PortableBigInteger = BigInteger().with_variant(Integer(), 'sqlite')` to make
SQLite's `INTEGER PRIMARY KEY AUTOINCREMENT` work. Blueprint mandates plain
`BIGSERIAL` (PostgreSQL native).

**Source-of-truth**: Blueprint §10.1 line 822 (`id BIGSERIAL PRIMARY KEY`);
§12.1 line 1028 («`id BIGSERIAL PK`»).

**Files affected**:
- `src/database/schema/metadata.py` (delete `PortableBigInteger`).
- All 6 tables: `cases.py`, `status_meta.py`, `column_meta.py`,
  `history_log.py`, `app_settings.py`, `attachments.py`.

**Proposed fix**:
1. Delete `PortableBigInteger` definition + its export from `metadata.py`.
2. Each table: replace `PortableBigInteger` with plain `BigInteger`.
3. `app_settings_table` does not have an autoincrement key (PK is `key TEXT`),
   only `generation BIGINT` — replace with `BigInteger`.

**Production behavior change?** Same as Blueprint. PostgreSQL's `BIGINT` PK
with `autoincrement=True` produces `BIGSERIAL` DDL.

**User decision required?** No.

**Cross-phase impact?** None.

---

### B-05 — Dialect branching in production code

**Problem**: 3 files in `src/database/` branch on `dialect_name == 'sqlite'`:
1. `engine/transaction_context.py:_effective_isolation_for_dialect` (lines 152-176).
2. `repositories/settings_storage_repository.py` (lines 60-94 — pg_insert vs sqlite_insert).
3. `repositories/search_repository.py` (whole file is dialect-aware).

Plus `repositories/base_repository.py` line 34: comment says heuristic works
on both dialects (the heuristic itself is harmless — string-matching on error
messages).

**Source-of-truth**: User directive 2026-05-08 + Blueprint §11 (pg_trgm only) +
§8.2 (PostgreSQL isolation levels native).

**Files affected**:
- `src/database/engine/transaction_context.py`
- `src/database/repositories/settings_storage_repository.py`
- `src/database/repositories/search_repository.py`
- `src/database/__init__.py` docstring + `src/database/search/__init__.py`
  docstring (remove SQLite mentions).

**Proposed fix**:
1. `transaction_context.py`: delete `_effective_isolation_for_dialect`. Pass
   `connection.execution_options(isolation_level=self._isolation.value)`
   directly (PostgreSQL native).
2. `settings_storage_repository.py`: keep ONLY the `pg_insert(...)` path with
   `on_conflict_do_update`. Drop the `sqlite_insert` import and the dialect
   branch + the generic fallback.
3. `search_repository.py`: rewrite to use `pg_trgm` operators
   (`func.similarity(...)`, `column.op('%%')(query)`) directly. Drop the
   `cast(..., String).ilike(...)` LIKE fallback.
4. Update docstrings to remove «SQLite fallback» mentions.
5. `base_repository.py`: keep the error-message heuristic (it's still valid
   for both dialects when SQLite is used as an optional smoke). Remove the
   "and SQLite" comment to make the canonical-dialect-is-PG stance clear.

**Production behavior change?** Aligns to Blueprint §11.1 (pg_trgm + GIN
indexes for search) and §8.2 (READ COMMITTED native).

**User decision required?** No.

**Cross-phase impact?** None.

---

## 🟠 REQUIRED FIX

### R-01 — `with_audit` + `history_repo` share transaction

**Problem**: `audit/audit_transaction.py::with_audit` accepts
`transaction: TransactionContext` but never threads it into
`history_repo.append(...)`. `history_repository.py:74` does
`with self._engine.begin() as conn:` — a separate transaction from the
business-write. On PostgreSQL with multiple pool connections, the audit row
and business row land in DIFFERENT transactions. BUG-02 / BUG-03 atomicity is
violated.

**Source-of-truth**: Blueprint §9.1 line 702-708 (atomic boundary —
`history_repo.append(..., transaction=txn)`); §9.2 (audit failure → ROLLBACK
whole transaction).

**Files affected**:
- `src/database/contracts/history_repository.py` (Protocol signature +
  parameter name).
- `src/database/repositories/history_repository.py` (use the passed
  connection).
- `src/database/audit/audit_transaction.py` (thread `transaction.connection`
  into the call).
- `src/database/repositories/case_repository.py` (`_append_audit_or_fail`:
  thread the active transaction).
- All Phase 4 tests that call `history_repo.append(...)` directly (none
  outside test fixtures so far).

**Proposed fix**:
1. `HistoryRepositoryProtocol.append` signature → `append(payload, *, connection: Connection)`.
2. Concrete `HistoryRepository.append` uses the passed `connection.execute(...)`
   directly — does NOT open a new `engine.begin()`.
3. `with_audit(transaction, ..., history_repo)` calls
   `history_repo.append(audit_payload, connection=transaction.connection)`.
4. `CaseRepository._append_audit_or_fail`: needs the active connection. Since
   each Repository write currently opens its own `with self._engine.begin() as conn:`,
   we change the pattern: each write method opens **one** transaction, runs
   the business statement, then calls `self._history_repo.append(payload, connection=conn)`
   while the connection is still open.
5. Tests: existing tests call `case_repo.insert(...)` etc. which still works
   (insert opens its own transaction internally, both rows commit atomically);
   `with_audit` direct callers thread the connection.

**Production behavior change?** **Yes** — fixes a correctness bug. The audit
row and business row will now atomically commit/rollback together on
PostgreSQL. On the previous (broken) implementation, a business INSERT could
commit while a subsequent audit INSERT in a separate transaction failed —
leaving an unaudited row.

**User decision required?** No — this is the correct fix for an existing bug
that was masked by SQLite's lack of true concurrency.

**Cross-phase impact?** None outside Phase 4.

---

### R-02 — Hypothesis test design defect

**Problem**: `test_generation_strictly_increases_property` shares the
function-scoped `column_meta_repo` fixture across Hypothesis samples. When two
samples produce the same `field_name`, the partial UNIQUE index trips. Hypothesis
cached `['_']` as falsifying example; reproducible failure.

**Source-of-truth**: Hypothesis docs on `function_scoped_fixture` health check;
Blueprint §15.1 «Unit tests… isolated test data per test» (line 1332).

**Files affected**: `tests/unit/database/repositories/test_occ_property.py`.

**Proposed fix**: Generate a unique scope per Hypothesis sample so duplicate
field_names land in disjoint scopes:

```python
@given(...)
def test_generation_strictly_increases_property(field_names, ...):
    scope = f'guard_test_{uuid.uuid4().hex[:12]}'  # per-sample scope
    ...
```

**Production behavior change?** None.

**User decision required?** No.

---

### R-03 — `database_runbook.md` SQLite-forbidden policy

**Problem**: Operator-facing runbook does not state that SQLite is forbidden as
a Database acceptance harness. Operators reading the runbook might assume the
project is portable.

**Source-of-truth**: User directive 2026-05-08 + Blueprint §15.2.

**Files affected**: `docs/database_runbook.md`.

**Proposed fix**: Add a section §11 «SQLite is forbidden as a source of truth
for this layer» with:
- Statement that SQLite is never an acceptance test.
- Citation to user directive + Blueprint §15.2.
- Listing of areas where SQLite was previously misused (B-01…B-05) and the
  corrective decisions log entry (D-24 from R-04).

---

### R-04 — Revoke Phase 4 D-04 + D-12 + D-13

**Problem**: Phase 4 02_decisions_log.md D-04 (SQLite-as-test-dialect) +
D-12 (generated columns + JSONB CHECK via DDL events) + D-13 (pg_trgm helpers
+ SQLite fallback) all derive from the same invalid II-PH4-01 inference.

**Source-of-truth**: User directive 2026-05-08; Blueprint Tier 1 governance
rule that implicit inferences cannot override Blueprint.

**Files affected**: `reports/execution/phase_04/02_decisions_log.md`.

**Proposed fix**:
1. Append a new entry **D-24 — REVOKED: D-04, D-12, D-13** with:
   - Source: user directive 2026-05-08 (cited verbatim).
   - Replacement: PostgreSQL is the only source of truth; tests run on PG
     container; `JSONB` + native `BIGSERIAL` + pg_trgm in production code.
   - Cross-references: this audit + the corrective fixes (B-01 … B-05).
2. Edit existing D-04 / D-12 / D-13 entries to add a banner at the top:
   «🔴 REVOKED 2026-05-08 per D-24. See …».

**Production behavior change?** Documentation only.

**User decision required?** No (the user already directed this).

---

### R-05 — Rewrite `0001_initial.py` to canonical Alembic

**Problem**: `migrations/versions/0001_initial.py:51` calls
`metadata.create_all(bind)` instead of explicit `op.create_table(...)` calls.
Works for the initial baseline but is non-canonical Alembic; breaks proper
downgrade, makes future revisions inconsistent.

**Source-of-truth**: A5 baseline + Blueprint §13 «Alembic + JSONB + generated
columns — manual review لكل revision + explicit migration scripts للـ JSONB
schema changes».

**Files affected**: `src/database/migrations/versions/0001_initial.py`.

**Proposed fix**: Rewrite the revision with explicit
`op.create_table(...)` + `op.create_index(...)` + `op.create_check_constraint(...)`
for each of the 6 tables. Implement `downgrade()` with explicit
`op.drop_table(...)` in reverse FK order. Verify both directions:
`alembic upgrade head` + `alembic downgrade base` + `alembic upgrade head`.

**Production behavior change?** Same final schema; canonical migration shape.

**User decision required?** No.

---

## 🟡 WARNINGS

### W-01 — Remove obsolete `version: '3.8'` from docker-compose

**Files affected**: `docker-compose.test.yml`.

**Proposed fix**: Delete line 17 (`version: '3.8'`).

**User decision required?** No.

---

### W-02 — Roadmap phase_01 still lists deleted `cancellation/` + `progress/` paths

**Files affected**: `reports/roadmap/phases/phase_01_cross_cutting_primitives.md`.

**Proposed fix**: Update lines 44-45 to point to `threading/cancel_token.py`
and `threading/progress_callback.py` (matching the Blueprint §5.1 layout that
Phase 1 actually shipped). Add a note that the change reflects Blueprint §5.1
canonical layout.

**User decision required?** No.

---

### W-04 — `ruff format --check` fails on 2 files

**Files affected**:
- `src/configuration/secrets/dpapi_backend.py` (lines 97, 134 — long
  `assert _win32crypt is not None  # ...  # noqa: S101` need wrapping).
- `src/shared_primitives/events/event_bus.py` (line 526 — trailing 2 blank
  lines at EOF).

**Proposed fix**: Run `ruff format src tests` (auto-fix). Re-verify with
`ruff format --check`.

**User decision required?** No.

---

### W-08 — Branch coverage claim in roadmap phase_04

**Files affected**: `reports/roadmap/phases/phase_04_database.md` §6.4.

**Proposed fix**: Edit the bullet «core packages target ≥ 90% line + 100%
branch on invariants» to «core packages target ≥ 90% line coverage on
invariants; branch coverage tracked but not enforced». Reflects current
project policy.

**User decision required?** No.

---

## ⏸ DEFERRED (will land in `05_remaining_risks_or_deferred_items.md`)

### W-03 — Phase 2 tests have ~60 mypy errors

**Why deferred**: The project's documented mypy gate scope is `src/` only
(per `phase_02/99_completion.md §4.3`). Pre-commit also targets `src/`.
Expanding to `tests/` is a project-wide policy decision, not a Phase-4 fix.
Will be tracked as a future cross-cutting concern; not a blocker for Phase 4.

### W-05 — Phase 3 + Phase 4 99_completion.md missing pre-commit block

**Why deferred**: This is documentation drift on completed phases. The
remediation will append a footer to `phase_04/99_completion.md` confirming
post-fix gate runs, which implicitly addresses this. Phase 3 99_completion.md
was correct at the time of writing.

### W-06 — `AuditFailureLatch` reset semantics ambiguous

**Why deferred**: Blueprint §9.4 wording is genuinely ambiguous. The current
behavior («trip on every N consecutive failures, reset on threshold trip») is
defensible. A definitive decision needs Logging architecture re-read +
possibly a clarifying decisions-log entry. Tracked as a Phase-9-pre-cutover
question (when Logging composition is finalized).

### W-07 — `_sqlite_engine_factory` in `test_lifecycle.py`

**Why deferred**: This file will be refactored entirely as part of B-01/B-02.
After the refactor, `_sqlite_engine_factory` is removed (covered by B-01/B-02).

### I-01 / I-02 / I-03 / I-04 — INFO

**Why deferred**: Informational only; no action required.

---

## Order of operations (for the upcoming code edits)

| Step | Group | Why this order |
|------|-------|---------------|
| 1 | B-04 (PortableBigInteger) | Non-controversial type swap; touches every table. |
| 2 | B-03 (JSONB) | Builds on B-04; finalizes schema types per Blueprint. |
| 3 | B-05 (dialect branching) | After schema is canonical, repositories simplify. |
| 4 | R-01 (atomic audit) | Repository methods refactored once for both B-05 + R-01. |
| 5 | R-05 (Alembic canonical) | Once schema + types are final, regenerate revision. |
| 6 | B-01 + B-02 (tests → PG) | Test infrastructure pivot — depends on schema being final. |
| 7 | R-02 (Hypothesis test fix) | Inside the new PG test infrastructure. |
| 8 | R-04 / R-03 (decisions / runbook docs) | Documentation; happens in parallel with code. |
| 9 | W-01 / W-02 / W-04 / W-08 (warnings) | Cosmetic / doc fixes — last. |
| 10 | Verification | Full gate run on PostgreSQL. |

---

> **التاريخ**: 2026-05-08.
> **الحالة**: 🟢 PLAN COMPLETE — ready to execute.
