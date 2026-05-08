# Fixes Applied (per finding)

> One section per finding actually fixed. Each section lists:
> file paths touched, code/doc changes, source-of-truth citation, and a
> short evidence link to the gate run that re-validated it.
>
> Verification gate runs are recorded verbatim in `04_verification_results.md`.

---

## 🔴 BLOCKERS — all CLOSED

### B-01 / B-02 — Tests now run on PostgreSQL only; no SQLite fallback

**Files**:
- `tests/_db_harness/__init__.py` (new) — exports `get_postgres_test_url`, `is_postgres_reachable`, `reset_database`, `session_engine`.
- `tests/_db_harness/postgres_harness.py` (new) — full PG harness: env-var override, reachability probe with 2s timeout, `DROP SCHEMA public CASCADE` + `alembic upgrade head` reset, programmatic Alembic invocation with `engine.url.render_as_string(hide_password=False)` (the `str(engine.url)` mask was the only non-obvious gotcha).
- `tests/unit/database/conftest.py` (rewritten) — session-scoped PG engine fixture; `pytest_collection_modifyitems` skips DB tests if PG unreachable; autouse `_truncate_data_tables_between_tests` for test isolation. **No SQLite engine factory remains.**
- `tests/unit/database/lifecycle/test_lifecycle.py` (rewritten) — `_sqlite_engine_factory` removed; replaced with `pg_engine_factory`; new `test_alembic_version_check_passes_when_head_matches` exercises the canonical lifecycle path.
- `tests/unit/database/repositories/test_history_repository.py` — `case_id=None` for FK-clean tests (PG enforces FKs strictly; case_id is nullable per Blueprint §9.5 — `case_id_snapshot` is the surviving identity field).
- `tests/unit/database/audit/test_audit.py` — same FK-cleanup; `_BadHistory` stub signature updated to match the new Protocol.

**Source-of-truth**: Blueprint §15.2 lines 1318/1328/1346 («PostgreSQL test instance per CI run»); §16.1 step 1 («PostgreSQL test harness — CI + local»); user directive 2026-05-08.

**Evidence**: `04_verification_results.md §3.5` — 89/89 Phase-4 tests pass against PG; full suite 552/552 against PG; tests skip cleanly on container down (verified by stopping container + re-running `pytest tests/unit/database`).

---

### B-03 — `JSONB` + `INET` everywhere; inline `CheckConstraint`; no DDL events

**Files**:
- `src/database/schema/tables/cases.py` — `from sqlalchemy.dialects.postgresql import JSONB`; `Column('user_fields', JSONB, nullable=False, server_default=text("'{}'::jsonb"))`; inline `CheckConstraint("jsonb_typeof(user_fields) = 'object'", name='user_fields_is_object')`. The previous DDL event listener block deleted entirely.
- `src/database/schema/tables/history_log.py` — `payload: JSONB`, `ip_address: INET` (both from `sqlalchemy.dialects.postgresql`).
- `src/database/schema/tables/column_meta.py` — `validation_rules: JSONB`.
- Repositories `_row_to_dto` simplified — psycopg auto-decodes JSONB to `dict`, so the `isinstance(..., str)` JSON-decode fallback is gone.

**Source-of-truth**: Blueprint §10.1 line 826 (`user_fields JSONB NOT NULL DEFAULT '{}'`); §10.4 line 860 (inline `CHECK (jsonb_typeof(user_fields) = 'object')`); §12.1 line 1028 (cases table constraint summary).

**Evidence**: `\d cases` introspection in `04_verification_results.md §3.7` shows `user_fields jsonb NOT NULL DEFAULT '{}'::jsonb` + `CHECK (jsonb_typeof(user_fields) = 'object'::text)`.

---

### B-04 — `PortableBigInteger` removed

**Files**:
- `src/database/schema/metadata.py` — `PortableBigInteger` definition deleted; module now exports only `NAMING_CONVENTION` + `metadata`.
- `src/database/schema/tables/cases.py`, `status_meta.py`, `column_meta.py`, `history_log.py`, `app_settings.py`, `attachments.py` — every `PortableBigInteger` reference replaced with plain `BigInteger` (autoincrement-true PKs emit `BIGSERIAL` on PG natively).

**Source-of-truth**: Blueprint §10.1 line 822 (`id BIGSERIAL PRIMARY KEY`); §12.1 line 1028.

**Evidence**: `\d cases` shows `id bigint NOT NULL DEFAULT nextval('cases_id_seq'::regclass)` — canonical BIGSERIAL DDL on PG. Verified for all 6 tables.

---

### B-05 — Dialect branching purged from production code

**Files**:
- `src/database/engine/transaction_context.py` — `_effective_isolation_for_dialect` deleted; `connection.execution_options(isolation_level=self._isolation.value)` passes the canonical PostgreSQL wire-string directly.
- `src/database/repositories/settings_storage_repository.py` — only the `pg_insert(...).on_conflict_do_update(...)` UPSERT path remains; the `sqlite_insert` branch + the generic fallback are gone.
- `src/database/repositories/search_repository.py` — pg_trgm only: `func.similarity(user_fields_as_text, normalized)` + `cases_table.c.user_fields_as_text.ilike(...)` filter (the ilike here is a PG operator, not a fallback — it's the substring filter that runs alongside similarity ranking, per Blueprint §11.4).
- `src/database/__init__.py` + `src/database/search/__init__.py` docstrings — SQLite mentions removed.
- `src/database/repositories/base_repository.py` line 34 — comment narrowed to «PostgreSQL-only error-message heuristic» (the heuristic itself is fine; only the misleading «and SQLite» phrasing was dropped).

**Source-of-truth**: User directive 2026-05-08; Blueprint §11.1-§11.6 (pg_trgm only); §8.2 (PostgreSQL native isolation levels).

**Evidence**: `Grep "dialect_name|sqlite|sqlite_insert" src/database` returns no production-code matches (only docstring history references, all updated to past-tense "previously contaminated this module" markers per the audit-fix policy of leaving a paper trail).

---

## 🟠 REQUIRED FIX — all CLOSED

### R-01 — `with_audit` + `history_repo.append` share the same connection

**Files**:
- `src/database/contracts/history_repository.py` — Protocol signature: `def append(self, payload: AuditPayload, *, connection: Connection) -> int: ...`.
- `src/database/repositories/history_repository.py` — `append` calls `connection.execute(...)` directly; **no** `engine.begin()` inside.
- `src/database/audit/audit_transaction.py` — `with_audit` threads `transaction.connection` into the call: `history_repo.append(audit_payload, connection=transaction.connection)`.
- `src/database/repositories/case_repository.py` — every write method now opens **one** transaction, runs the business statement, and calls `self._history_repo.append(payload, connection=conn)` while the connection is still open. `_append_audit_or_fail(payload, *, connection)` signature updated.
- `tests/unit/database/repositories/test_history_repository.py` — direct callers use `with engine.begin() as conn:` + `history_repo.append(payload, connection=conn)`.
- `tests/unit/database/audit/test_audit.py` — `_BadHistory.append(payload, *, connection: Connection)` signature aligned.

**Behavioral change**: BUG-02 / BUG-03 atomicity is **now actually enforced** on PostgreSQL. Previously, `engine.begin()` inside `history_repo.append` opened a separate transaction (and on a multi-connection pool a separate connection), so a business INSERT could commit while a subsequent audit INSERT in a different transaction failed — producing an unaudited row. SQLite single-writer semantics had been masking this.

**Source-of-truth**: Blueprint §9.1 lines 702-708 (atomic boundary — `history_repo.append(..., transaction=txn)`); §9.2 (audit failure → ROLLBACK whole transaction).

**Evidence**: `tests/unit/database/audit/test_audit.py::test_with_audit_runs_operation_and_appends_audit` + `test_with_audit_rolls_back_when_history_repo_fails` both pass on PG. Manual verification: when `_BadHistory` raises inside `with_audit`, the case row is rolled back (verified via row-count check after the `with` block returns).

---

### R-02 — Hypothesis test determinism

**Files**:
- `tests/unit/database/repositories/test_occ_property.py` — every `@given` body now generates a unique scope per Hypothesis sample: `scope = f'occ_sample_{uuid.uuid4().hex[:12]}'` (and `tombstone_sample`, `guard_test`, etc.). Cross-sample fixture sharing no longer collides on the partial UNIQUE index.

**Source-of-truth**: Hypothesis `function_scoped_fixture` health-check guidance; Blueprint §15.1 line 1332 («Unit tests… isolated test data per test»).

**Evidence**: 89/89 Phase-4 tests pass on PG including the 3 Hypothesis property tests. The previous reproducible failure (Hypothesis cached `['_']` as falsifying example) does not recur.

---

### R-03 — `database_runbook.md §11 — SQLite is forbidden as a source of truth`

**Files**:
- `docs/database_runbook.md` — new section §11 (SQLite is forbidden as a source of truth) covering: the hard rule, what it looks like in production code (no `PortableBigInteger` / `JSONB` direct from `sqlalchemy.dialects.postgresql` / inline `CheckConstraint` / pg_trgm only / `pg_insert.on_conflict_do_update` only / native isolation), what it looks like in tests (skip-not-fallback), the operator escalation flow if SQLite is found, and full source-of-truth citations (user directive 2026-05-08 + Blueprint §15.2 + Blueprint §16.1 + D-24 + B-01…B-05).

**Source-of-truth**: User directive 2026-05-08; Blueprint §15.2.

**Evidence**: Section visible at `docs/database_runbook.md §11`.

---

### R-04 — Phase 4 D-04 + D-12 + D-13 revoked; D-24 added

**Files**:
- `reports/execution/phase_04/02_decisions_log.md` — D-04 / D-12 / D-13 each prefixed with a 🔴 REVOKED 2026-05-08 banner pointing at D-24 + this report. New entry **D-24 — PostgreSQL is the only source of truth for the Database layer — REVOKES D-04 + D-12 + D-13** appended at the end of the catalog with full Decision / Source / Rationale / Production-behavior-change / Cross-phase-impact / Acceptance sections. Footer updated: «عَدَد القَرارات: 24».

**Source-of-truth**: User directive 2026-05-08; Blueprint Tier 1 governance rule (implicit inferences cannot override Blueprint).

**Evidence**: D-24 visible at the end of `phase_04/02_decisions_log.md`.

---

### R-05 — Alembic `0001_initial.py` rewritten canonically

**Files**:
- `src/database/migrations/versions/0001_initial.py` (rewritten) — explicit `op.create_table()` for every table; explicit `op.create_index()` for every index (including the `gin (user_fields::text gin_trgm_ops) WHERE deleted_at IS NULL` partial GIN); explicit `op.create_check_constraint()` for every check; `op.execute(text('CREATE EXTENSION IF NOT EXISTS pg_trgm'))` + `pgcrypto`. `downgrade()` is the inverse: `op.drop_table()` in reverse FK order + `DROP EXTENSION` last.

**Source-of-truth**: A5 baseline; Blueprint §13 («Alembic + JSONB + generated columns — manual review لكل revision + explicit migration scripts للـ JSONB schema changes»).

**Evidence**: `alembic upgrade head` + `alembic downgrade base` + `alembic upgrade head` round-trip executed on PG and passes (`04_verification_results.md §3.6`). PG introspection (`\dt` + `\d cases`) confirms canonical schema.

---

## 🟡 WARNINGS — all CLOSED (those that were in scope)

### W-01 — Obsolete `version: '3.8'` removed from docker-compose.test.yml

**Files**: `docker-compose.test.yml` — line 17 deleted. The compose file now starts at the `services:` block; the previous obsolete `version:` warning is gone.

**Evidence**: `docker compose -f docker-compose.test.yml config` no longer emits the «the attribute `version` is obsolete» warning.

---

### W-02 — Roadmap phase_01 path drift

**Files**:
- `reports/roadmap/phases/phase_01_cross_cutting_primitives.md` — already aligned on 2026-05-07 (line 32 alignment note + canonical `threading/` package on line 41 + canonical file paths on lines 64-65 — `threading/cancel_token.py` + `threading/progress_callback.py`). No further edits required to the roadmap itself; the `cancellation/` + `progress/` references that the audit flagged at the original lines 44-45 are gone (the only remaining mention is the historical alignment note that explains the change happened).
- `reports/execution/phase_01/99_completion.md` — «Recommended action (out-of-scope for Phase 1)» updated to record completion 2026-05-07 + re-verification 2026-05-08 + cross-link to this report. Closed.

**Source-of-truth**: Cross-Cutting Implementation Blueprint §5.1 (canonical package tree); §22.1 (compatibility migration table); Architecture §22.11 (authorized package layout); `phase_01/02_decisions_log.md` D-01.

**Evidence**: `Grep "shared_primitives/(cancellation|progress)/"` against `reports/roadmap/` returns zero matches.

---

### W-04 — `ruff format --check` clean

**Files**: 12 files reformatted across `src/` + `tests/` (postgres_harness.py, transaction_context.py, settings_storage_repository.py, event_bus.py, dpapi_backend.py, etc.). The `assert _win32crypt is not None  # noqa: S101` comment markers in `dpapi_backend.py` lines 97 + 136 were collapsed back onto a single line so the noqa rides with the assert (a previous wrap had separated them — ruff format then complained the assert itself is bare).

**Evidence**: `ruff format --check src tests` → «299 files already formatted». `ruff check src tests` → «All checks passed!».

---

### W-07 — `_sqlite_engine_factory` removed from `test_lifecycle.py`

Covered by B-01 + B-02. The fixture is gone; `pg_engine_factory` replaces it. No SQLite engine factory remains in `tests/`.

**Evidence**: `Grep "sqlite_engine_factory|sqlite:///" tests/` returns zero matches.

---

### W-08 — Branch coverage claim in roadmap phase_04

**Files**: `reports/roadmap/phases/phase_04_database.md §6.4` — bullet rewritten from «core packages target ≥ 90% line + 100% branch on invariants» to «core packages target ≥ 90% line coverage on invariants; branch coverage tracked but not enforced (per `06_acceptance_gates.md §4.2` — branch-coverage gate deferred until phase-9 cutover so that the project-wide policy stays consistent with Phase 1 + Phase 2 + Phase 3 99_completion reports). Adjusted 2026-05-08 per audit fix W-08.»

**Evidence**: Section §6.4 of the roadmap file shows the corrected bullet.

---

## 🟦 INFO + DEFERRED WARNINGS

W-03, W-05, W-06 were deferred at fix-plan time (`02_fix_plan.md §⏸`) and remain deferred — see `05_remaining_risks_or_deferred_items.md` for the full list and rationale.

---

## Side-effects worth recording

1. **`alembic.ini`** — `path_separator = os` added (silences the Alembic 1.16+ deprecation warning about legacy splitting on spaces / commas / colons). Mechanical fix discovered while round-tripping the migration; not in the original audit but cheap and clean.
2. **`tests/_db_harness/init_extensions.sql`** — was already present; the harness only had to start using it. Recorded here so the existence of the file is on the paper trail.

---

## Post-feedback addition — D-24 §B (strict-acceptance enforcement)

**Trigger**: User clarification 2026-05-08 (verbatim): «في acceptance / CI / Phase 4 approval: لازم PostgreSQL يكون شغال، ولازم الاختبارات لا تُعتبر ناجحة إذا تم skip.»

**Problem identified**: The first-pass fix for B-01/B-02 made the harness skip Database tests if PostgreSQL is unreachable. That is correct for **local developer iteration** (so unrelated unit tests still run) but is **wrong for CI / acceptance** — a green build that silently skipped 89 Database tests would defeat the whole purpose of the user-directive 2026-05-08 acceptance gate.

**Files changed**:
- `tests/unit/database/conftest.py` — `_require_postgres_mode()` helper reads the `REQUIRE_POSTGRES` env var (truthy values: `1` / `true` / `yes` / `on`, case-insensitive). `pytest_collection_modifyitems` now distinguishes two modes:
  - **PG up** → tests run normally (no-op).
  - **PG down + `REQUIRE_POSTGRES=1`** → `pytest.UsageError` raised at collect-time. Pytest exits with code 4. Zero tests collected, zero green ticks.
  - **PG down + `REQUIRE_POSTGRES` unset** → only `tests/unit/database` items skipped, with a loud reason that explicitly cites D-24 §B and warns that CI / acceptance runs MUST set `REQUIRE_POSTGRES=1`.
- `.github/workflows/ci.yml` — `test` job env block now sets `REQUIRE_POSTGRES: "1"` + `POSTGRES_TEST_URL`. New step «Install PostgreSQL extensions (pg_trgm + pgcrypto)» creates the extensions explicitly because GitHub Actions service containers do not auto-load init scripts. The pytest step is renamed to «Run pytest (REQUIRE_POSTGRES=1 — strict acceptance mode)» so the intent is visible in the CI log.
- `reports/execution/phase_04/02_decisions_log.md` — D-24 extended with **§B** sub-section recording the two-mode design + governance rule + behavior table + cross-references.
- `docs/database_runbook.md` — new **§11.6** «Strict-acceptance vs local-developer mode for the test harness» with operator instructions for both modes + verbatim error message a CI run will print + Phase-4 approval rule.

**Behavioral verification** — the four cells of the truth table were exercised:

| Mode | PG state | Result | Exit |
|------|----------|--------|------|
| Local (default) | up | 552 passed | 0 |
| Strict (`REQUIRE_POSTGRES=1`) | up | 552 passed | 0 |
| Local (default) | down (unreachable port) | 89 skipped (loud reason) + Phase-1/2/3 still run | 0 |
| **Strict (`REQUIRE_POSTGRES=1`)** | **down** | **`pytest.UsageError` + 0 tests collected** | **4 (non-zero)** |

(Fourth row is the safety property the user's clarification was demanding: a CI build cannot accidentally pass when PostgreSQL is unreachable.)

**Source-of-truth**: User clarification 2026-05-08 verbatim above; D-24 §B; Blueprint §15.2 lines 1318/1328/1346 (PG test instance per CI run).

**Static gates re-run after the change**: all clean (ruff + ruff format check + mypy strict on `src/` + pre-commit suite). See `04_verification_results.md §8` for the raw outputs of the four behavioral verification runs.

---

> **التاريخ**: 2026-05-08 (post-feedback addition for D-24 §B applied).
> **الحالة**: 🟢 ALL FIXES APPLIED + STRICT-ACCEPTANCE ENFORCEMENT ARMED — see `04_verification_results.md`.
