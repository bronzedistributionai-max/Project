# Audit — Scope and Sources Read

> What I actually read during this audit. No memory. No "feels right".

---

## 1. Audit scope

| Phase | Goal of audit |
|-------|---------------|
| 0 — Workspace setup | Tooling pins match baselines; src/ skeleton matches Manifest §3 layout; CI + docker-compose valid. |
| 1 — Cross-Cutting Primitives | Reports vs Blueprint §5/§7/§8/§13/§14/§16/§17/§19/§20/§22/§25.2; layer boundary (no PyQt/fastapi/sqlalchemy in shared_primitives). |
| 2 — Configuration & Identity | Reports vs Blueprint §4-§16; layer boundary (no fastapi/sqlalchemy/PyQt/winreg in configuration); IdentityContext + AuditContext canonical (Batch 7); SecretProvider 3-tier; first-run flow MAIN-11 retired. |
| 3 — Logging & Diagnostics | Reports vs Blueprint §1-§31; 13 sub-package layout; 6-layer Redactor; SentryAdapter 10-state; HOOK-INV-01..03 two-stage excepthook; BUG-06 latch contract; layer boundary (no direct DB / Communication / UI imports). |
| 4 — Database | **Deep audit** — Phase 4 D-04 SQLite-as-test-dialect violation; Blueprint §15.2 + §16.1 step 1 mandate of PostgreSQL test instance; JSONB/jsonb_typeof CHECK; pg_trgm; production semantics not bent for SQLite. |

---

## 2. Reports read (full)

### 2.1 Per-phase reports (all 5 files × 5 phases)

| Phase | Files |
|-------|-------|
| 0 | `phase_00/00_INDEX.md`, `01_evidence_log.md`, `02_decisions_log.md`, `03_files_created.md`, `99_completion.md` |
| 1 | `phase_01/00_INDEX.md`, `01_evidence_log.md`, `02_decisions_log.md`, `03_files_created.md`, `99_completion.md` |
| 2 | `phase_02/00_INDEX.md`, `01_evidence_log.md`, `02_decisions_log.md`, `03_files_created.md`, `99_completion.md` |
| 3 | `phase_03/00_INDEX.md`, `01_evidence_log.md`, `02_decisions_log.md`, `03_files_created.md`, `99_completion.md` |
| 4 | `phase_04/00_INDEX.md`, `01_evidence_log.md`, `02_decisions_log.md`, `03_files_created.md`, `99_completion.md` |

### 2.2 Roadmap (relevant)

- `reports/roadmap/phases/00_INDEX.md` — phase status table.
- `reports/roadmap/phases/phase_03_logging_diagnostics.md` (full).
- `reports/roadmap/phases/phase_04_database.md` (full).

### 2.3 Architecture / Blueprints (key sections)

- `layers/02_database/future/00_database_future_architecture.md` — sections via deep-summary agent (was used during Phase 4 evidence gathering); independently re-checked §13.5 (acceptance) + §6.2 (PostgreSQL direction) + §10 (JSONB Direction A).
- `layers/02_database/future/01_database_implementation_blueprint.md` — re-grepped for `JSONB`, `PostgreSQL test`, `test instance`, `pg_trgm`, `JSON `; key lines 826, 860, 1318, 1328, 1346, 1421, 1475 confirmed below.
- `layers/08_logging_and_diagnostics/future/01_*.md` — relied on Phase 3 reports + spot-grep.

### 2.4 Manifest + governance

- `reports/decisions/baseline/A1_python.md` … `J25_psycopg_pool.md` — 25 baseline files (Phase 0 evidence log already captured).
- `reports/decisions/manifest_closures/01_fastapi_closure.md` … `04_msvcrt_closure.md` — 4 closures.
- `reports/decisions/user_overrides/01_q01_no_legacy_data.md` — Q-01 closure.
- `reports/decisions/user_overrides/02_q02_implicit_inferences_accepted.md` (full).

### 2.5 Code (full read or systematic grep)

**Workspace + tooling**:
- `pyproject.toml` (full — verified pins per A1-J25).
- `docker-compose.test.yml` (full — verified PostgreSQL 16-alpine + extensions + healthcheck).
- `tests/_db_harness/init_extensions.sql` (full — verifies pg_trgm + pgcrypto creation).
- `alembic.ini` (full — verifies script_location + sqlalchemy.url).

**Phase 1**:
- `src/shared_primitives/__init__.py` (full).
- `src/shared_primitives/events/event_names.py` (counted 92 EventNames constants — Phase 1 report claimed "80+" ✅).
- `src/shared_primitives/reliability/failure_classifier.py` (counted 16 FailureCategory members ✅ matches D-09 claim).

**Phase 2**:
- `src/configuration/__init__.py` (full).
- `src/configuration/identity/identity_context.py` (full — Batch 7 canonical fields ✅).
- `src/configuration/identity/audit_context.py` (full — single canonical `from_identity` constructor ✅).
- `src/configuration/models/database_config.py` (full — `db_schema` rename per finding 3.3 ✅).
- `src/configuration/secrets/secret_provider.py` (full — Protocol + SecretBackend Protocol).

**Phase 3**:
- `src/logging_diagnostics/__init__.py` (full — 95 public symbols).
- `src/logging_diagnostics/external/sentry_adapter.py` (full — F-27 hashing externalized as `user_id_hashed` parameter ✅, lazy init ✅, before_send=redactor.scrub_event ✅).
- Cross-package import grep: `from sqlalchemy|from fastapi|from PyQt6|from configuration|from database` — only `from shared_primitives.contracts/correlation/events` ✅.

**Phase 4**:
- `src/database/__init__.py` (full — public surface).
- `src/database/errors.py` (full — 28 typed errors).
- `src/database/engine/transaction_context.py` (full — TransactionContext + commit_hook + SQLite isolation mapping).
- `src/database/engine/database_engine.py` (full — DatabaseEngine + URL builder).
- `src/database/schema/metadata.py` (full — `PortableBigInteger = BigInteger().with_variant(Integer(), 'sqlite')`).
- `src/database/schema/tables/cases.py` (full — JSON instead of JSONB; jsonb_typeof CHECK behind DDL event).
- `src/database/schema/tables/status_meta.py`, `column_meta.py`, `history_log.py`, `app_settings.py`, `attachments.py` (full).
- `src/database/repositories/case_repository.py` (full).
- `src/database/repositories/settings_storage_repository.py` (full — pg_insert + sqlite_insert dialect detection).
- `src/database/repositories/search_repository.py` (full — SQLite LIKE fallback).
- `src/database/audit/audit_failure_latch.py` (full).
- `src/database/audit/audit_transaction.py` (full — with_audit boundary).
- `src/database/migrations/versions/0001_initial.py` (full).
- `src/database/lifecycle/database_lifecycle.py` (full).
- `tests/unit/database/conftest.py` (full — SQLite engine fixture).
- `tests/unit/database/lifecycle/test_lifecycle.py` (full — uses `_sqlite_engine_factory`).
- `tests/unit/database/repositories/test_occ_property.py` (full — Hypothesis tests; one fails).

### 2.6 Quality gate runs (post-last-edit, this audit)

- `ruff check src tests` → All checks passed.
- `ruff format --check src tests` → 2 files would be reformatted (Phase 1 + Phase 2 territory).
- `mypy src` → 204 source files clean.
- `mypy src tests` → 67 errors (Phase 2 tests).
- `pytest tests/unit/` → 549 passed, **1 failed** (`test_generation_strictly_increases_property`).
- `docker compose ps` → daemon NOT running. Container has never been started.

---

## 3. Citation map (key Blueprint lines used)

| Citation | Subject |
|----------|---------|
| `02_database/future/01_*.md` line 826 | `cases.user_fields JSONB NOT NULL DEFAULT '{}'` (Blueprint mandates JSONB, NOT JSON). |
| line 860 | `CHECK (jsonb_typeof(user_fields) = 'object')` — Blueprint puts the CHECK as a plain table-level constraint. |
| line 176 | `ephemeral PostgreSQL test instance` (acceptance test phrase). |
| line 1318 | `Integration with PostgreSQL: real PostgreSQL test instance, tests run against fresh DB per test`. |
| line 1328 | `PostgreSQL test instance per CI run (Docker container or pg_tmp)`. |
| line 1346 | `Step 1: PostgreSQL test harness (CI + local)`. |
| line 1421 | `Testing approach: PostgreSQL test instance per CI run + acceptance criteria mapped 1:1`. |
| line 1475 | `أَوَّل خَطوَة في §16 (PostgreSQL test harness setup) يُمكِن البَدء بها`. |
| `02_database/future/00_database_future_architecture.md` §13.4 | `pg_trgm-based substring search ≤ 2× current SQLite FTS5 latency on equivalent dataset` — acceptance test against PG. |
| `00_FUTURE_OWNERSHIP_MANIFEST.md` §4.1 | `audit_log.failure` canonical event name (lowercase). |
| `decisions/user_overrides/01_q01_no_legacy_data.md` | Step 9 N/A — schema baseline canonical (no SQLite history replay). |

---

> **التاريخ**: 2026-05-08.
> **مَجموع الملفات المَقروءَة**: 25 reports + 4 governance + ~30 production source + ~15 test source + 4 quality-gate runs.
