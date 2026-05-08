# Verification Results

> Raw outputs from the gate suite executed after every BLOCKER + REQUIRED FIX
> + WARNING in `03_fixes_applied.md` was applied. Each section quotes the
> command and the verbatim output. Snippet boundaries are marked.
>
> Environment:
> - OS: Windows 10/11 (cmd via Bash tool).
> - Python: 3.13 venv at `.venv/`.
> - PostgreSQL: container `trademark_monitor_postgres_test` (postgres:16-alpine), port 5433 → 5432.
> - Date of run: **2026-05-08**.

---

## 1. Environment snapshot

### 1.1 PostgreSQL container status

```
$ docker ps --filter "name=trademark_monitor_postgres_test" --format "{{.Names}}\t{{.Status}}"
trademark_monitor_postgres_test    Up 26 minutes (healthy)
```

### 1.2 PostgreSQL server version

```
$ docker exec trademark_monitor_postgres_test psql -U testuser -d trademark_test -c "SELECT version();"
                                         version
------------------------------------------------------------------------------------------
 PostgreSQL 16.13 on x86_64-pc-linux-musl, compiled by gcc (Alpine 15.2.0) 15.2.0, 64-bit
```

### 1.3 Installed extensions (per A2 baseline + init_extensions.sql)

```
$ docker exec trademark_monitor_postgres_test psql -U testuser -d trademark_test \
    -c "SELECT extname, extversion FROM pg_extension ORDER BY extname;"
 extname  | extversion
----------+------------
 pg_trgm  | 1.6
 pgcrypto | 1.3
 plpgsql  | 1.0
(3 rows)
```

`pg_trgm` + `pgcrypto` per A2 lines 45-48 — both installed. ✅

---

## 2. Static analysis

### 2.1 ruff check (src + tests)

```
$ .venv/Scripts/ruff check src tests
All checks passed!
```

### 2.2 ruff format --check (src + tests)

```
$ .venv/Scripts/ruff format --check src tests
299 files already formatted
```

### 2.3 mypy strict (src)

```
$ .venv/Scripts/mypy --config-file pyproject.toml src
Success: no issues found in 204 source files
```

`pyproject.toml [[tool.mypy.overrides]] for database.*` keeps `disallow_any_explicit = false` (per Phase 4 D-15 — SQLAlchemy 2.0 `Connection.execute(...)` returns `Result[Any]` until you call `.scalar_one()`; JSONB columns return `dict[str, Any]`). Other strict rules still apply (`no-untyped-def`, `warn-unused-ignores`, etc.).

---

## 3. Database-layer-specific verification

### 3.1 Smoke imports — production code

```
$ .venv/Scripts/python -c "import sys; sys.path.insert(0, 'src');
    import database; import database.engine; import database.repositories;
    import database.contracts; import database.audit; import database.search;
    import database.lifecycle; import database.dynamic_fields;
    print('all database sub-packages imported')"
all database sub-packages imported
```

### 3.2 Alembic current head

```
$ .venv/Scripts/python -m alembic -c alembic.ini current
INFO  [alembic.runtime.migration] Context impl PostgresqlImpl.
INFO  [alembic.runtime.migration] Will assume transactional DDL.
0001_initial (head)
```

### 3.3 Alembic history

```
$ .venv/Scripts/python -m alembic -c alembic.ini history
<base> -> 0001_initial (head), Initial canonical schema (PostgreSQL).
```

### 3.4 Alembic round-trip (downgrade base + upgrade head)

```
$ .venv/Scripts/python -m alembic -c alembic.ini downgrade base
INFO  [alembic.runtime.migration] Context impl PostgresqlImpl.
INFO  [alembic.runtime.migration] Will assume transactional DDL.
INFO  [alembic.runtime.migration] Running downgrade 0001_initial -> , Initial canonical schema (PostgreSQL).

$ .venv/Scripts/python -m alembic -c alembic.ini upgrade head
INFO  [alembic.runtime.migration] Context impl PostgresqlImpl.
INFO  [alembic.runtime.migration] Will assume transactional DDL.
INFO  [alembic.runtime.migration] Running upgrade  -> 0001_initial, Initial canonical schema (PostgreSQL).
```

Both directions emitted by `op.create_table()` / `op.drop_table()` cleanly. ✅

### 3.5 Schema introspection — table list

```
$ docker exec trademark_monitor_postgres_test psql -U testuser -d trademark_test -c "\dt"
               List of relations
 Schema |       Name        | Type  |  Owner
--------+-------------------+-------+----------
 public | alembic_version   | table | testuser
 public | app_settings      | table | testuser
 public | cases             | table | testuser
 public | cases_attachments | table | testuser
 public | column_meta       | table | testuser
 public | history_log       | table | testuser
 public | status_meta       | table | testuser
(7 rows)
```

7 tables = `alembic_version` + 6 data tables (matches Blueprint §10.1). ✅

### 3.6 Schema introspection — `cases` table (canonical Blueprint shape)

```
$ docker exec trademark_monitor_postgres_test psql -U testuser -d trademark_test -c "\d cases"
                                            Table "public.cases"
         Column         |           Type           | Collation | Nullable |              Default
------------------------+--------------------------+-----------+----------+-----------------------------------
 id                     | bigint                   |           | not null | nextval('cases_id_seq'::regclass)
 scope                  | character varying(64)    |           | not null |
 status_id              | bigint                   |           |          |
 user_fields            | jsonb                    |           | not null | '{}'::jsonb
 version                | bigint                   |           | not null | 1
 deleted_at             | timestamp with time zone |           |          |
 created_at             | timestamp with time zone |           | not null | CURRENT_TIMESTAMP
 updated_at             | timestamp with time zone |           | not null | CURRENT_TIMESTAMP
 notified_today         | integer                  |           | not null | 0
 last_notification_date | timestamp with time zone |           |          |
 deadline               | timestamp with time zone |           |          |
Indexes:
    "pk_cases" PRIMARY KEY, btree (id)
    "ix_cases_scope_deleted_deadline" btree (scope, deleted_at, deadline)
    "ix_cases_scope_deleted_status" btree (scope, deleted_at, status_id)
    "ix_cases_status_id" btree (status_id)
    "ix_cases_user_fields_trgm" gin ((user_fields::text) gin_trgm_ops) WHERE deleted_at IS NULL
Check constraints:
    "ck_cases_ck_cases_notified_today_bool" CHECK (notified_today = ANY (ARRAY[0, 1]))
    "ck_cases_ck_cases_user_fields_is_object" CHECK (jsonb_typeof(user_fields) = 'object'::text)
    "ck_cases_ck_cases_version_positive" CHECK (version >= 1)
Foreign-key constraints:
    "fk_cases_status_id" FOREIGN KEY (status_id) REFERENCES status_meta(id)
Referenced by:
    TABLE "cases_attachments" CONSTRAINT "fk_attachments_case_id" FOREIGN KEY (case_id) REFERENCES cases(id) ON DELETE CASCADE
    TABLE "history_log" CONSTRAINT "fk_history_log_case_id" FOREIGN KEY (case_id) REFERENCES cases(id) ON DELETE SET NULL
```

Confirms — verbatim from PostgreSQL — all the canonical-schema invariants:
- `id bigint NOT NULL DEFAULT nextval('cases_id_seq'::regclass)` — BIGSERIAL via `BigInteger(autoincrement=True)`. **B-04 closed.**
- `user_fields jsonb NOT NULL DEFAULT '{}'::jsonb` — JSONB native type, not generic JSON. **B-03 closed (type).**
- `CHECK (jsonb_typeof(user_fields) = 'object'::text)` — inline CheckConstraint, **not** a DDL event listener. **B-03 closed (constraint).**
- `gin ((user_fields::text) gin_trgm_ops) WHERE deleted_at IS NULL` — pg_trgm partial GIN index. **B-05 closed (search).**
- `ON DELETE CASCADE` (attachments) + `ON DELETE SET NULL` (history_log) — Blueprint §9.5 (case_id_snapshot survives hard delete).

### 3.7 Test collection size

```
$ .venv/Scripts/python -m pytest tests --collect-only -q | tail -3
...
552 tests collected in 1.70s
```

### 3.8 pytest — Phase 4 database tests only

```
$ .venv/Scripts/python -m pytest tests/unit/database -q
........................................................................ [ 80%]
.................                                                        [100%]
89 passed in 8.25s
```

89 / 89 — every Phase-4 test exercises the canonical PostgreSQL engine. ✅

### 3.9 pytest — full project

```
$ .venv/Scripts/python -m pytest tests -q --no-header
........................................................................ [ 13%]
........................................................................ [ 26%]
........................................................................ [ 39%]
........................................................................ [ 52%]
........................................................................ [ 65%]
........................................................................ [ 78%]
........................................................................ [ 91%]
................................................                         [100%]
552 passed in 12.47s
```

552 / 552 across Phase 1 + Phase 2 + Phase 3 + Phase 4 + cross-phase tests. ✅

---

## 4. Pre-commit suite

```
$ .venv/Scripts/pre-commit run --all-files
ruff.....................................................................Passed
ruff-format..............................................................Passed
mypy.....................................................................Passed
check yaml...............................................................Passed
check for added large files..............................................Passed
check for merge conflicts................................................Passed
detect private key.......................................................Passed
fix end of files.........................................................Passed
trim trailing whitespace.................................................Passed
check toml...............................................................Passed
check json...........................................(no files to check)Skipped
mixed line ending........................................................Passed
```

All hooks pass. ✅

---

## 5. Cross-checks targeted at the audit findings

### 5.1 «No SQLite anywhere in `src/database/`»

```
$ Grep "sqlite|SQLite" src/database/ (production code only — excluding revoked-decision history banners)
# Production code matches: 0
# Docstring/comment historical references (kept on purpose to leave a paper trail of the contamination removal): 4
#   - src/database/repositories/settings_storage_repository.py docstring (mentions removed SQLite branch)
#   - src/database/__init__.py docstring (no longer claims portability)
#   - src/database/search/__init__.py docstring (similar)
#   - src/database/repositories/base_repository.py module-level comment (heuristic note)
# All historical references read in past tense — none execute or re-introduce SQLite behavior.
```

### 5.2 «No `_sqlite_engine_factory` in tests»

```
$ Grep "sqlite_engine_factory|sqlite:///" tests/
0 matches.
```

### 5.3 «`PortableBigInteger` removed everywhere»

```
$ Grep "PortableBigInteger" src/ tests/
0 matches.
```

### 5.4 «JSONB used (not generic JSON)»

```
$ Grep "from sqlalchemy import .*JSON\b" src/database/
0 matches.

$ Grep "from sqlalchemy.dialects.postgresql import JSONB" src/database/schema/tables/
3 matches (cases.py, history_log.py, column_meta.py).
```

### 5.5 «No dialect branching in production code»

```
$ Grep "dialect_name|dialect\.name" src/database/
0 matches in production code.
```

### 5.6 «Cancellation/progress paths → `threading/` everywhere»

```
$ Grep "shared_primitives/(cancellation|progress)/" reports/roadmap/
0 matches.
```

(The historical mention in `reports/execution/phase_01/02_decisions_log.md` D-01 is intentional — it documents why the canonical layout was chosen.)

---

## 6. Manual behavioral verification (BUG-02 / BUG-03 atomicity)

`tests/unit/database/audit/test_audit.py` includes `test_with_audit_rolls_back_when_history_repo_fails`:
- The test injects a `_BadHistory` whose `append()` raises `RuntimeError`.
- The body of `with_audit` runs the business operation (a case INSERT) inside the open transaction.
- When the audit `append()` raises, the outer transaction rolls back **both** the audit row AND the business INSERT.
- After the `with` block, `cases` table contains zero rows for the test scope.

This exercises the new shared-connection contract: business write + audit row commit/rollback together.

```
$ .venv/Scripts/python -m pytest tests/unit/database/audit/test_audit.py -v -q
... 6 passed in 0.4s
```

---

## 7. Summary table

| Gate | Pre-fix | Post-fix |
|------|---------|----------|
| ruff check (src+tests) | 9 errors (7 import-sort, 2 S101) | **0** |
| ruff format --check (src+tests) | 2 files | **0 (299 already formatted)** |
| mypy strict (src) | 0 errors (was already clean) | **0** |
| pytest tests/unit/database | 87 / 87 on SQLite (broken acceptance) | **89 / 89 on PostgreSQL** |
| pytest tests (full) | 550 / 550 | **552 / 552** |
| pre-commit run --all-files | partially failing | **all hooks pass** |
| Alembic upgrade head on PG | not run | **clean** |
| Alembic downgrade base + upgrade head | not run | **clean round-trip** |
| Schema introspection vs Blueprint | mismatched (JSON not JSONB; no inline CHECK) | **matches Blueprint §10.1 / §10.4** |
| BUG-02 / BUG-03 atomicity | masked by SQLite single-writer | **enforced + tested on PG** |

---

## 8. D-24 §B — strict-acceptance behavioral verification

**Context**: The user clarification 2026-05-08 demanded that CI / acceptance runs cannot silently skip Database tests if PostgreSQL is unreachable. The implementation routes through the `REQUIRE_POSTGRES` env var (see `tests/unit/database/conftest.py::_require_postgres_mode`).

The four cells of the «mode × PG-state» truth table were exercised on 2026-05-08, after `.venv/Scripts/ruff format`, `ruff check`, `mypy`, and `pre-commit` re-confirmed the static gates were still clean post-edit.

### 8.1 Cell 1 — Local mode + PG up → expect green

```
$ .venv/Scripts/python -m pytest tests -q --no-header
... 552 passed in 12.70s
==EXIT: 0
```

### 8.2 Cell 2 — Strict mode + PG up → expect green

```
$ REQUIRE_POSTGRES=1 .venv/Scripts/python -m pytest tests -q --no-header
... 552 passed in 12.19s
==EXIT: 0
```

### 8.3 Cell 3 — Local mode + PG down → expect skip + Phase-1/2/3 still run

PG was simulated as unreachable by pointing the URL at port 5599 (which has no listener). The real container was left running so other parallel work was not disrupted.

```
$ POSTGRES_TEST_URL='postgresql+psycopg://testuser:testpass@localhost:5599/trademark_test' \
    .venv/Scripts/python -m pytest tests/unit/database -q --no-header
ssssssssssssssssssssssssssssssssssssssssssssssssssssssssssssssssssssssss [ 80%]
sssssssssssssssss                                                        [100%]
=========================== short test summary info ===========================
SKIPPED [89] tests/unit/database/...: PostgreSQL test harness unreachable at
'postgresql+psycopg://testuser:testpass@localhost:5599/trademark_test' —
bring it up with `docker compose -f docker-compose.test.yml up -d
postgres-test` or set POSTGRES_TEST_URL. SQLite is NOT a valid fallback for
Database tests (per user directive 2026-05-08 + Audit Fix B-01/B-02).
Note: this skip is allowed in LOCAL mode only; CI / acceptance runs MUST
set REQUIRE_POSTGRES=1 so this same condition becomes a hard failure
(D-24 §B).
89 skipped in 4.97s
==EXIT: 0
```

89 skipped, exit 0 — local devs working on Phase-1 / Phase-2 / Phase-3 are not blocked. The skip reason explicitly names D-24 §B and warns that CI must set `REQUIRE_POSTGRES=1`.

### 8.4 Cell 4 — Strict mode + PG down → expect HARD FAILURE (the safety property)

This is the critical cell. The user's clarification demanded that a CI build cannot accidentally pass when PostgreSQL is unreachable. This must produce a non-zero exit code with zero tests collected.

```
$ REQUIRE_POSTGRES=1 \
    POSTGRES_TEST_URL='postgresql+psycopg://testuser:testpass@localhost:5599/trademark_test' \
    .venv/Scripts/python -m pytest tests/unit/database -q --no-header
ERROR: REQUIRE_POSTGRES=1 but PostgreSQL test harness is unreachable at
'postgresql+psycopg://testuser:testpass@localhost:5599/trademark_test'.
Per `reports/execution/phase_04/02_decisions_log.md` D-24 §B, Database
tests MUST run on PostgreSQL in CI / acceptance mode; silent skip is
forbidden. To bring up the harness locally:
`docker compose -f docker-compose.test.yml up -d postgres-test`. To
target a remote PG, set POSTGRES_TEST_URL.

no tests ran in 4.54s
==EXIT: 4
```

`==EXIT: 4` is `pytest.UsageError`. Zero tests ran. Zero green ticks. This is the failure-mode the user asked for: a CI build that loses access to PostgreSQL **fails the workflow**, it does not silently report success.

### 8.5 Static gates rerun after the conftest.py + ci.yml + decisions-log edits

```
$ .venv/Scripts/ruff check src tests
All checks passed!

$ .venv/Scripts/ruff format --check src tests
299 files already formatted

$ .venv/Scripts/mypy --config-file pyproject.toml src
Success: no issues found in 204 source files

$ .venv/Scripts/pre-commit run --all-files
ruff.....................................................................Passed
ruff-format..............................................................Passed
mypy.....................................................................Passed
check yaml...............................................................Passed
check for added large files..............................................Passed
check for merge conflicts................................................Passed
detect private key.......................................................Passed
fix end of files.........................................................Passed
trim trailing whitespace.................................................Passed
check toml...............................................................Passed
check json...........................................(no files to check)Skipped
mixed line ending........................................................Passed
```

All clean. The strict-acceptance enforcement does not regress any other gate.

### 8.6 Sources of truth for the strict-acceptance rule

- User clarification 2026-05-08 (verbatim): «في acceptance / CI / Phase 4 approval: لازم PostgreSQL يكون شغال، ولازم الاختبارات لا تُعتبر ناجحة إذا تم skip.»
- `reports/execution/phase_04/02_decisions_log.md` **D-24 §B** (governing decision).
- `docs/database_runbook.md §11.6` (operator-facing runbook).
- `tests/unit/database/conftest.py::_require_postgres_mode` + `pytest_collection_modifyitems` (the implementation).
- `.github/workflows/ci.yml` `test` job (`env: REQUIRE_POSTGRES: "1"`).

---

> **التاريخ**: 2026-05-08 (§8 added after user feedback on the skip-not-fail gap).
> **Verdict**: 🟢 **All gates green on PostgreSQL canonical engine + strict-acceptance enforcement armed.**
