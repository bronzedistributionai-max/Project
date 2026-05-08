# Required Fixes Before Next Phase

> Concrete actionable plan to clear the BLOCKERs + REQUIRED FIX items in
> `05_findings_and_risks.md` so Phase 4 can be re-accepted and Phase 5
> can begin.

---

## Phase 4 — re-acceptance prerequisites (BLOCKER + REQUIRED FIX)

### Group A — Strip SQLite from production code (B-03 / B-04 / B-05)

**Goal**: Remove every SQLite branch / abstraction from `src/database/`. Production layer must speak PostgreSQL only.

#### A.1 — Use real PostgreSQL types
- `src/database/schema/tables/cases.py`:
  - Replace `from sqlalchemy import JSON` with `from sqlalchemy.dialects.postgresql import JSONB`.
  - `Column('user_fields', JSON, ...)` → `Column('user_fields', JSONB, ...)`.
  - Add the structural CHECK back as a plain `CheckConstraint("jsonb_typeof(user_fields) = 'object'", name='user_fields_is_object')` (no DDL event hack).
  - Remove the `event.listen(cases_table, 'after_create', _pg_jsonb_check)` block.
- `src/database/schema/tables/history_log.py`: `payload` JSON → JSONB; `ip_address` String(64) → consider `INET` (PG-native).
- `src/database/schema/tables/column_meta.py`: `validation_rules` JSON → JSONB.

#### A.2 — Drop PortableBigInteger
- `src/database/schema/metadata.py`: delete `PortableBigInteger` definition.
- All 6 tables: replace `PortableBigInteger` with plain `BigInteger`.
- Remove the import line + the SQLite docstring note in metadata.py.

#### A.3 — Remove dialect branching in production code
- `src/database/engine/transaction_context.py`:
  - Delete `_effective_isolation_for_dialect` method.
  - Pass `connection.execution_options(isolation_level=self._isolation.value)` directly. No SQLite branch.
- `src/database/repositories/settings_storage_repository.py`:
  - Remove `from sqlalchemy.dialects.sqlite import insert as sqlite_insert`.
  - Use only `pg_insert` from `sqlalchemy.dialects.postgresql`.
  - Delete the `elif dialect_name == 'sqlite':` branch and the generic fallback branch (or document that the generic fallback only fires on test databases that are NOT supported).
- `src/database/repositories/search_repository.py`:
  - Remove the SQLite LIKE fallback. Use pg_trgm `similarity()` + `gin_trgm_ops` operators directly.
  - Update the contract docstring to remove SQLite mention.

#### A.4 — Update `0001_initial.py` to canonical Alembic
- Replace `metadata.create_all(bind)` with explicit `op.create_table(...)` calls per table.
- Add `op.create_index(...)` calls for indexes + partial indexes (with `postgresql_where=...`).
- Add `op.create_check_constraint(...)` calls for CHECK constraints (including the JSONB one).
- Provide a working `downgrade()` that drops in reverse order.
- Verify `alembic upgrade head` AND `alembic downgrade base && alembic upgrade head` round-trip on the PostgreSQL container.

### Group B — Convert tests to PostgreSQL (B-01 / B-02 / W-07)

**Goal**: 87 Phase 4 tests run against a PostgreSQL test instance. SQLite eliminated from tests.

#### B.1 — PostgreSQL test fixture
- Decision needed (operator): Docker container always-on locally + CI, OR `pg_tmp` (testing.postgresql) per-session ephemeral instance.
- Recommended: Docker Compose locally + GitHub Actions service container in CI. The `docker-compose.test.yml` already exists.

#### B.2 — Refactor `tests/unit/database/conftest.py`
- Change `engine` fixture to:
  - Read `POSTGRES_TEST_URL` env var (default `postgresql+psycopg://testuser:testpass@localhost:5433/trademark_test`).
  - On session-start: connect, drop all tables, run `alembic upgrade head` to recreate schema (+ `pg_trgm` + `pgcrypto` extensions).
  - Per-test: open a fresh transaction; rollback at teardown (using nested `SAVEPOINT` if needed).
- Mark the test session with `pytest.mark.skipif(not is_postgres_reachable(), reason='PG harness unreachable')` so dev iteration without Docker just skips the suite cleanly.

#### B.3 — Remove SQLite-engine factory test
- `tests/unit/database/lifecycle/test_lifecycle.py:_sqlite_engine_factory` → delete; rewrite to use the PG fixture.
- Lifecycle alembic_version validate test (`test_alembic_version_check_raises_on_missing_table`) → after Group A.4, this becomes a real validation against the PG schema.

#### B.4 — Fix Hypothesis test determinism (R-02)
- `tests/unit/database/repositories/test_occ_property.py::test_generation_strictly_increases_property`:
  - Either use `min_size=1, max_size=5, unique=True` AND `function_scoped_fixture` health check OFF + the test resets the column_meta table at start of each Hypothesis sample;
  - OR convert to plain pytest test with explicit duplicate-rejection via `@settings(deadline=None, suppress_health_check=...)` AND wrap inserts in a try/except that resets state per-sample;
  - OR move to `test_occ_only_one_succeeds_property` style where each sample uses fresh isolation (per-sample `engine.dispose()` + recreate).
  - Easiest fix: change scope from `'guard_test'` (shared) to `f'guard_test_{uuid.uuid4().hex[:8]}'` per-sample.

### Group C — Fix `with_audit` atomicity (R-01)

**Goal**: BUG-02 / BUG-03 actually preserved on PostgreSQL.

#### C.1 — Pass connection through
- Change `HistoryRepositoryProtocol.append(payload)` → `append(payload, *, transaction)` where `transaction: TransactionContext`.
- Concrete `HistoryRepository.append`: use `transaction.connection.execute(...)` instead of `with self._engine.begin() as conn:`.
- `audit/audit_transaction.py::with_audit`: pass `transaction` through to `history_repo.append(audit_payload, transaction=transaction)`.
- `repositories/case_repository.py::_append_audit_or_fail`: similarly accept + thread the transaction.
- Update all 9+ Phase 4 tests that call audit-bearing methods to wrap them in `with engine.transaction() as tx:` blocks.

### Group D — Documentation + decisions revocation (R-03 / R-04)

#### D.1 — Revoke Phase 4 D-04 + D-12 + D-13
- Add `phase_04/02_decisions_log.md` D-24 (or new D-24 onwards):
  - Title: «D-04 / D-12 / D-13 REVOKED — SQLite is not a source of truth».
  - Source: User directive 2026-05-08.
  - Replacement: Phase 4 tests run against PostgreSQL container exclusively; SQLite-portability code removed from src/.
  - Cross-reference: this audit (`reports/execution/full_audit_after_phase_04/`).

#### D.2 — Update `docs/database_runbook.md`
- Add §11: «SQLite is forbidden as a source of truth for this layer. Production deployment, CI gates, and acceptance tests all use PostgreSQL only.»
- Reference: this audit + Blueprint §15.2.

#### D.3 — Update Phase 4 99_completion.md
- Append a footer: «Phase 4 acceptance was contingent on PostgreSQL test verification (Audit 2026-05-08, BLOCKER B-01/B-02). Status updated post-remediation.»

### Group E — Other warnings (low-priority but worth doing now)

- **W-01**: Remove `version: '3.8'` line from `docker-compose.test.yml` (one-line fix).
- **W-04**: Run `ruff format src tests` (auto-fix the 2 files).
- **W-08**: Edit `roadmap/phases/phase_04_database.md` §6.4 to remove the unsupported branch-coverage claim.

---

## Phase 5 — go/no-go

| Question | Answer |
|----------|--------|
| Can Phase 5 (Business Logic) start while Phase 4 is fixed? | **YES, technically** — Phase 5 has no coding-time dependency on Phase 4 (per Phase 5 spec; BL operates on DTOs / typed dataclasses). |
| Should it? | **NO**. The user's directive says «هدف هذا الفحص أن نثبت أن أساس المشروع سليم قبل أن نكمل» — Phase 5 should wait until Phase 4 is re-accepted. Otherwise Phase 5 builds on an unverified Database layer. |

**Recommendation**: Block Phase 5 until at least Group A + Group B + Group C are completed and `pytest` against PostgreSQL container is green.

---

## Estimated effort

| Group | Effort estimate |
|-------|-----------------|
| A (strip SQLite from src/) | ~4-6 hours of methodical edits + grep verification. |
| B (convert tests to PG) | ~3-5 hours including Docker setup verification + Alembic upgrade test + per-test transaction cleanup. |
| C (with_audit atomicity) | ~2-3 hours including Protocol signature change + 6+ test rewrites. |
| D (docs + decisions) | ~30 minutes. |
| E (warnings) | ~15 minutes. |

**Total**: ~10-15 hours of focused work. No tight time pressure since Phase 5 is gated.

---

## Acceptance criteria for Phase 4 re-closure

After remediation, the following must all be true:

- [ ] `grep -r 'sqlite\|SQLite\|sqlite3' src/database/` returns **zero** matches (only the line in `docs/database_runbook.md` listing it as forbidden).
- [ ] `docker compose -f docker-compose.test.yml up -d` starts cleanly + healthcheck passes.
- [ ] `alembic upgrade head` against the PG container completes; `alembic_version.version_num = '0001_initial'`.
- [ ] `alembic downgrade base && alembic upgrade head` round-trip succeeds.
- [ ] `psql -c "SELECT extname FROM pg_extension"` shows `pg_trgm` + `pgcrypto`.
- [ ] `pytest tests/unit/database/` runs against PG container; all 87 tests pass deterministically.
- [ ] `with_audit` end-to-end test verifies that simulated audit failure rolls back the business write (forced via constraint violation in `history_log` row).
- [ ] `mypy src` clean; `mypy src/database tests/unit/database` clean.
- [ ] `ruff check src tests` + `ruff format --check src tests` both clean.
- [ ] New `phase_04/02_decisions_log.md` entry revoking D-04 + D-12 + D-13.
- [ ] Updated `phase_04/99_completion.md` referencing this audit + remediation evidence.
- [ ] Audit report `07_final_audit_verdict.md` updated with «Phase 4 RE-ACCEPTED» status.

---

> **التاريخ**: 2026-05-08.
> **حالَة Phase 4 الحالية**: 🔴 NOT ACCEPTED — pending remediation.
> **حالَة Phase 5**: 🚫 BLOCKED — wait for Phase 4 re-acceptance.
