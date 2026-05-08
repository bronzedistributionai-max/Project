# Database Operations Runbook

> Phase 4 deliverable per `phase_04_database.md §10` (Phase Completion Gate)
> + Database Blueprint §16 step 11 (Cutover readiness review).
>
> Audience: operators + on-call engineers responsible for the PostgreSQL
> deployment of the TrademarkMonitor application.

---

## 1. Stack Snapshot

| Component | Version | Source |
|-----------|---------|--------|
| PostgreSQL | 16.x (16-alpine recommended for Docker) | `decisions/baseline/A2_postgresql.md` |
| Driver | psycopg 3.2+ binary | `decisions/baseline/A3_psycopg.md` |
| ORM | SQLAlchemy 2.0.36+ Core (NO ORM) | `decisions/baseline/A4_sqlalchemy.md` |
| Migrations | Alembic 1.14+ | `decisions/baseline/A5_alembic.md` |

**Required PostgreSQL extensions** (created by initial Alembic revision):
- `pg_trgm` — substring search (Arabic + English).
- `pgcrypto` — server-side UUID generation if needed.

**Forbidden runtime configurations**:
- ❌ Running PostgreSQL on SMB share (anti-pattern from current code).
- ❌ Auto-migration on application startup (operator must run `alembic upgrade head`).
- ❌ PostgreSQL 15 or below (missing JSONB performance fixes); PostgreSQL 17+ (untested).

---

## 2. Initial Provisioning (Server-Local Disk)

### 2.1 Production server

1. Install PostgreSQL 16 from the official APT/YUM repository.
2. Initialize the cluster on a **server-local disk volume** (NOT SMB / NFS shared mount).
3. Configure `postgresql.conf`:
   - `shared_buffers = 256MB` (initial; tune by load test).
   - `max_connections = 100` (initial; matches DatabaseConfig pool_size headroom).
   - `wal_level = replica` (mandatory if streaming replication / PITR planned).
   - `archive_mode = on` + `archive_command = '...'` (PITR).
4. Configure `pg_hba.conf` for the application user with `scram-sha-256`.
5. Create the application database + user:

   ```sql
   CREATE USER tm_app WITH PASSWORD '<resolved-via-secret-provider>';
   CREATE DATABASE trademark OWNER tm_app;
   GRANT ALL PRIVILEGES ON DATABASE trademark TO tm_app;
   ```

6. Connect once as the new user and verify the connection.

### 2.2 Development / CI (Docker Compose)

```bash
# From the project root (alongside pyproject.toml + alembic.ini)
docker-compose -f docker-compose.test.yml up -d postgres-test
# Wait for health check (about 10 seconds).
docker-compose -f docker-compose.test.yml ps  # status = "healthy"
```

The test container exposes port 5433 (host) → 5432 (container). The
`tests/_db_harness/init_extensions.sql` script auto-creates `pg_trgm` +
`pgcrypto` on first start.

---

## 3. Schema Bootstrap (First Migration)

Per Phase 4 D-11 + Q-01 closure — the schema is the **canonical fresh
baseline**; no SQLite history is replayed.

```bash
# 1. Activate the venv.
source .venv/bin/activate           # POSIX
# or
.\.venv\Scripts\Activate.ps1        # Windows PowerShell

# 2. Verify the alembic.ini has the correct connection URL.
#    For dev:  postgresql+psycopg://testuser:testpass@localhost:5433/trademark_test
#    For prod: edit alembic.ini OR pass `-x url=...`

# 3. Run the initial revision.
alembic upgrade head

# 4. Confirm the alembic_version row exists.
psql -h <host> -p <port> -U <user> -d <db> -c "SELECT version_num FROM alembic_version"
```

Per A5 baseline: failure during migration → automatic rollback (PostgreSQL
DDL is transactional). Re-run after fixing root cause.

**Pre-migration backup** (mandatory per Blueprint §13.1):

```bash
pg_dump -F c -h <host> -p <port> -U <user> -d <db> -f pre-migrate-$(date -u +%Y%m%d-%H%M%S).dump
```

---

## 4. Lifecycle Behavior at Application Startup

Per Blueprint §6.3 + A5 line 44 — the application performs a **validate-only**
check of `alembic_version.version_num` against the head revision shipped
with the binary.

| Condition | Application behavior |
|-----------|----------------------|
| `alembic_version.version_num == expected_head` | Continue boot. |
| `alembic_version` row missing or table missing | **Fail-loud** at boot — operator runs `alembic upgrade head`. |
| `alembic_version.version_num != expected_head` | **Fail-loud** at boot — operator runs `alembic upgrade head`. |

**Auto-migration at startup is FORBIDDEN** under the future architecture
(Blueprint §6.3 line 295). The operator runs migrations during a planned
maintenance window.

---

## 5. Connection Pool Sizing

Defaults from `DatabaseConfig` (Phase 2):
- `pool_size = 10` (max connections in pool).
- `connection_timeout = 5.0s`.
- `statement_timeout = 30.0s`.

Per Blueprint §14.6 (open question): final pool sizing depends on
production load. Tune via `DatabaseConfig` injection at Lifecycle boot.

**Load-test indicator**: pool exhaustion → either upsize the pool OR add
PgBouncer. Current scope = simple desktop deployment, so PgBouncer is
**not** included in the initial baseline.

---

## 6. Backup + Recovery

### 6.1 Full backup

```bash
pg_basebackup -h <host> -p <port> -U <replication_user> -D /var/lib/postgresql/backups/$(date -u +%Y%m%d) -Ft -z -P
```

### 6.2 Point-in-Time Recovery (PITR)

Pre-conditions:
- `wal_level = replica` (or `logical`).
- `archive_mode = on`.
- `archive_command` writes WAL segments to durable storage.
- Periodic `pg_basebackup` snapshots stored alongside WAL.

Procedure (high level):
1. Stop the application.
2. Restore the latest base backup to a fresh data directory.
3. Configure `recovery_target_time = '<UTC ISO 8601>'` in `postgresql.conf`.
4. Start PostgreSQL — recovery completes when the target is reached.
5. Verify `alembic_version.version_num` matches the head revision the
   application binary expects.
6. Restart the application.

Per Blueprint §14: PITR + 4-layer recovery preserves F-005 invariant
from current code.

---

## 7. Pre-Cutover Verification Checklist

Per Architecture §13.5 (Migration acceptance) — even though Q-01 closed
data migration as N/A, schema acceptance still applies pre-go-live:

- [ ] `alembic upgrade head` completes cleanly on a fresh DB.
- [ ] Schema introspection matches the canonical SQLAlchemy MetaData.
- [ ] All required extensions (`pg_trgm`, `pgcrypto`) installed.
- [ ] Connection pool sustains load test (≥ 50 concurrent connections;
      Blueprint §13.4).
- [ ] pg_trgm-backed substring search returns expected rows for Arabic +
      English queries (Blueprint §11.9 acceptance test).
- [ ] OCC concurrent UPDATE conflict produces exactly 1 winner +
      `OptimisticLockError` for the loser (Blueprint §15 line 1299).
- [ ] Audit row written atomically with case INSERT/UPDATE/DELETE
      (Blueprint §15 line 1298).
- [ ] BUG-06 atomic-latch counter publishes `audit_log.failure` after
      configured threshold consecutive failures.
- [ ] Tombstones (`deleted_at IS NOT NULL`) excluded from search +
      regular reads (Blueprint §15 line 1295).
- [ ] `case_id_snapshot` survives hard delete (Blueprint §15 line 1296).
- [ ] Generation guard (`column_meta.generation`) trips on mid-import
      metadata mutation (Blueprint §15 line 1300).

---

## 8. Operational Anti-Patterns (Never Do)

- Run application + PostgreSQL on the same SMB share.
- Auto-run migrations on startup.
- Store secrets in `alembic.ini` (use environment override or pass `-x url=...`).
- Skip pre-migration backup.
- Disable `pg_trgm` after schema baseline (search will silently regress).
- Use `psycopg2` (legacy) — only `psycopg` 3.x.
- Use `from sqlalchemy.orm import Session` — Core only.

---

## 9. Diagnostic Queries

### 9.1 Schema-version check

```sql
SELECT version_num FROM alembic_version;
```

### 9.2 Audit-failure threshold tracker

```sql
-- Consecutive audit-write failures by scope (last 1h).
SELECT scope, COUNT(*) AS failures
FROM history_log
WHERE change_type = 'INSERT'
  AND changed_at > now() - interval '1 hour'
GROUP BY scope
ORDER BY failures DESC;
```

### 9.3 Tombstone backlog

```sql
-- Tombstones older than 30 days (purge candidates).
SELECT scope, COUNT(*) AS purgeable
FROM cases
WHERE deleted_at IS NOT NULL
  AND deleted_at < now() - interval '30 days'
GROUP BY scope;
```

### 9.4 Pool stats (PostgreSQL 16+)

```sql
SELECT count(*) AS active, state
FROM pg_stat_activity
WHERE datname = current_database()
GROUP BY state;
```

---

## 10. References

- `reports/decisions/baseline/A2_postgresql.md` — pinned PG version.
- `reports/decisions/baseline/A3_psycopg.md` — driver decisions.
- `reports/decisions/baseline/A4_sqlalchemy.md` — Core-only mandate.
- `reports/decisions/baseline/A5_alembic.md` — manual `upgrade head` rule.
- `reports/decisions/user_overrides/01_q01_no_legacy_data.md` — Q-01 closure.
- `layers/02_database/future/00_database_future_architecture.md` — full architecture.
- `layers/02_database/future/01_database_implementation_blueprint.md` — implementation blueprint.

---

## 11. SQLite is forbidden as a source of truth for this layer

> 🔴 **Hard constitutional rule** for the Database layer (per user directive 2026-05-08).
> Recorded as `reports/execution/phase_04/02_decisions_log.md` D-24, which **revokes** D-04 + D-12 + D-13.

### 11.1 The rule

- **PostgreSQL is the only source of truth** for this layer's schema, transaction semantics, isolation, JSONB structure, Alembic migrations, repositories, and post-commit hooks.
- **SQLite is not an acceptance test** for any Database invariant. It is not a proof of correctness. It is not a fallback. If any future code path or test is added that requires SQLite to validate it, that path is wrong and must be removed.
- The Database layer does not «aim for portability». Portability is a documentation antipattern when the production target is fixed. We target PostgreSQL 16-alpine (or any operator-supplied PG ≥ 14) and only PostgreSQL.

### 11.2 What this looks like in production code

- Primary keys: plain `BigInteger(autoincrement=True)` — emits `BIGSERIAL` on PostgreSQL. There is **no** `with_variant(Integer(), 'sqlite')` shim.
- JSONB columns: `from sqlalchemy.dialects.postgresql import JSONB` directly. Generic `sqlalchemy.JSON` is forbidden in this layer.
- IP address columns: `from sqlalchemy.dialects.postgresql import INET`.
- Structural CHECKs: inline `CheckConstraint("jsonb_typeof(user_fields) = 'object'", ...)` — **not** a `DDL(...)` event listener.
- Search: `pg_trgm` operators (`func.similarity(...)`) directly. There is **no** `LIKE`/`ilike` fallback in `SearchRepository`.
- UPSERT: `from sqlalchemy.dialects.postgresql import insert as pg_insert`; `pg_insert.on_conflict_do_update`. There is **no** `sqlite_insert` branch.
- Isolation: pass `IsolationLevel.value` (the canonical PostgreSQL wire-string) directly to `connection.execution_options(isolation_level=...)`. No dialect re-mapping.

### 11.3 What this looks like in tests

- The pytest harness (`tests/_db_harness/postgres_harness.py`) connects to PostgreSQL on `POSTGRES_TEST_URL` (or the docker-compose default `postgresql+psycopg://testuser:testpass@localhost:5433/trademark_test`).
- If PostgreSQL is unreachable, the entire database test session is **skipped** with a clear operator message. There is **no SQLite fallback**.
- `tests/unit/database/conftest.py` enforces this skip-not-fallback policy (`pytest_collection_modifyitems`).

### 11.4 If you find SQLite anywhere in this layer

1. Stop. Do not extend it.
2. Treat it as a regression. File it as a finding (severity = **BLOCKER**).
3. Replace it with the canonical PostgreSQL form. Run the gate suite (ruff + ruff format check + mypy + pytest against the PG test container).
4. Document the removal under a new entry in `phase_04/02_decisions_log.md` citing user directive 2026-05-08 + this section.

### 11.5 Sources of truth

- User directive 2026-05-08 (verbatim): «PostgreSQL is the only source of truth for the Database layer. SQLite is forbidden as an acceptance test.»
- User clarification 2026-05-08 (verbatim, applies to §11.6 below): «في acceptance / CI / Phase 4 approval: لازم PostgreSQL يكون شغال، ولازم الاختبارات لا تُعتبر ناجحة إذا تم skip.»
- `02_database/future/01_database_implementation_blueprint.md §15.2` lines 1318 / 1328 / 1346 (PG test instance per CI run).
- `02_database/future/01_database_implementation_blueprint.md §16.1` step 1 (PostgreSQL test harness — CI + local).
- `reports/execution/phase_04/02_decisions_log.md` **D-24** + **D-24 §B** (strict-acceptance enforcement).
- `reports/execution/fixes_after_full_audit/01_findings_to_fix.md` (BLOCKERS B-01 … B-05 + REQUIRED FIX R-01 + R-05) + `03_fixes_applied.md` (per-fix evidence) + `04_verification_results.md` (gate runs against PG).

### 11.6 Strict-acceptance vs local-developer mode for the test harness

The pytest harness has **two modes**, controlled by the `REQUIRE_POSTGRES` environment variable. The distinction is small but critical:

| Mode | Set env var? | If PostgreSQL is unreachable |
|------|-------------|-----------------------------|
| **Local developer** | Leave `REQUIRE_POSTGRES` unset (or set to `0` / `false` / `no` / `off`) | The `tests/unit/database` items are **skipped** with a loud reason; the Phase 1 / 2 / 3 / cross-cutting tests still run. **Database acceptance is NOT claimed** in this run. |
| **Acceptance / CI / Phase-4 approval** | Set `REQUIRE_POSTGRES=1` (or `true` / `yes` / `on`) | The whole pytest session is **failed** at collect-time via `pytest.UsageError` with a clear operator message. Skipping is forbidden. |

**Why two modes?** A blanket "always skip if PG is down" would silently let CI mark a build green without ever exercising the Database layer — which is the failure mode `D-24 §B` exists to prevent. A blanket "always fail if PG is down" would block local developers who need to run unrelated tests without starting Docker. The env-var flip lets the operator who runs the gate (CI workflow, release-engineer, on-call) choose the correct mode for the context.

**Concrete operator instructions**:

```bash
# ── Local dev (skip Database tests if PG is down — Phase-1/2/3 still run) ──
pytest                                # REQUIRE_POSTGRES unset → local mode

# ── Local dev with full Database acceptance (require PG to be up) ──
REQUIRE_POSTGRES=1 pytest             # POSIX
$env:REQUIRE_POSTGRES = "1"; pytest   # Windows PowerShell

# ── CI / acceptance gate (always strict — set in the workflow file) ──
# Already configured in .github/workflows/ci.yml `test` job:
#   env:
#     REQUIRE_POSTGRES: "1"
#     POSTGRES_TEST_URL: postgresql+psycopg://testuser:testpass@localhost:5433/trademark_test
```

**What you'll see when REQUIRE_POSTGRES=1 and PG is down** (taken from a real session-level abort):

```
ERROR: REQUIRE_POSTGRES=1 but PostgreSQL test harness is unreachable at
'postgresql+psycopg://testuser:testpass@localhost:5433/trademark_test'.
Per `reports/execution/phase_04/02_decisions_log.md` D-24 §B, Database
tests MUST run on PostgreSQL in CI / acceptance mode; silent skip is
forbidden. To bring up the harness locally:
`docker compose -f docker-compose.test.yml up -d postgres-test`.
To target a remote PG, set POSTGRES_TEST_URL.
```

This is **collect-time** failure (no test items are collected, no green ticks, no false positives). The CI run exits non-zero.

**Phase-4 approval rule (final)**: an "acceptance pass" for the Database layer requires `pytest` exit 0 with `REQUIRE_POSTGRES=1` set AND with the canonical 89/89 Database tests reporting PASSED (not SKIPPED). Anything less is **not** Phase-4 acceptance.

---

> **التاريخ**: 2026-05-08 (§11 added per audit fix R-03; §11.6 added per D-24 §B post-feedback fix).
> **Phase**: 4 / 10.
> **Step**: 11 (Cutover readiness — runbook + ops handoff).
