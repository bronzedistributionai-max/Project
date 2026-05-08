# Phase 4 — Database

> Source: `02_database/future/01_database_implementation_blueprint.md §16.1` — 11 steps.
>
> **🟢 STATUS (2026-05-07)**: **Step 9 = N/A** per Q-01 closure (لا توجد legacy data — see `decisions/user_overrides/01_q01_no_legacy_data.md`).

---

## 1. Goal

كِتابَة Database layer: PostgreSQL + SQLAlchemy 2.0 Core + Alembic + Repository contracts + audit-with-operation + JSONB dynamic fields + pg_trgm search.

---

## 2. Source Citation

- **Primary**: `02_database/future/01_database_implementation_blueprint.md §16.1` (lines 1342-1381) — 11 steps.
- **Architecture**: `02_database/future/00_database_future_architecture.md` — full architecture.
- **Manifest**: §4.1 (audit), §4.5 (settings_db split), §5 (cross-layer invariants).
- **Baselines**: `decisions/baseline/A2_postgresql.md` + `A3_psycopg.md` + `A4_sqlalchemy.md` + `A5_alembic.md`.

---

## 3. Coding-Time Dependencies

**Phase 1, Phase 2** — NOT Phase 3.

- Phase 1: `EventPublisher` Protocol للـ publishing (`audit_log.failure`, `db.health_degraded`, `change_log.*`, `audit.*`). `BreakerRegistry` for connection-level breakers if needed.
- Phase 2: `DatabaseConfig` injection (per `§16.1 step 2`). `IdentityContext` + `AuditContext` DTOs.

> **Phase 4 لا يَعتَمِد على Phase 3 (Logging) عند coding-time**. Database publishes events via injected `EventPublisher` Protocol (Phase 1). Logging subscribes via injected `EventSubscriber` Protocol (Phase 1). Wiring في Phase 9 composition root.

**Source**:
- `02_database/future/00_database_future_architecture.md §4.2` line 120: «Database publishes via injected `EventPublisher`; Logging consumes via injected `EventSubscriber`. Database does NOT call `event_bus.publish(...)` directly».
- `02_phase_dependencies.md §4`.

---

## 4. Deliverables

| Component | File | Source Step |
|-----------|------|-------------|
| PostgreSQL test harness | `tests/database/_harness/postgres_harness.py` + `docker-compose.test.yml` (from Phase 0) | Step 1 |
| Connection / transaction foundation + Configuration injection | `src/database/engine/connection.py` + `transaction.py` | Step 2 |
| Schema baseline + Alembic initial revision | `src/database/migrations/env.py` + `versions/0001_initial.py` | Step 3 |
| Repository contracts (Protocols / ABCs) | `src/database/contracts/*_repository.py` | Step 4 |
| Audit transaction contract (`with_audit` boundary) | `src/database/audit/audit_transaction.py` | Step 5 |
| Repository implementations (CaseRepository, StatusRepository, ColumnMetaRepository, SettingsStorageRepository, HistoryRepository) | `src/database/repositories/*.py` | Step 6 |
| Dynamic fields (JSONB + column_meta + generated columns) | `src/database/dynamic_fields/*.py` | Step 7 |
| Search (pg_trgm setup + indexes) | `src/database/search/*.py` | Step 8 |
| ~~Migration dry-run (SQLite → PostgreSQL on staging)~~ | **N/A** — `decisions/user_overrides/01_q01_no_legacy_data.md` | Step 9 — **N/A (Q-01 = لا legacy data)** |
| Integration tests (per Architecture §13) | `tests/database/integration/*.py` | Step 10 |
| Cutover readiness review (checklist + ops handoff) | `docs/database_runbook.md` | Step 11 |

---

## 5. Steps

per `02_database/future/01_database_implementation_blueprint.md §16.1`:

| Step | Component | Citation |
|------|-----------|----------|
| 1 | PostgreSQL test harness (CI + local) | line 1346 |
| 2 | Connection / transaction foundation (pool, transaction context manager, Configuration injection) | line 1347 |
| 3 | Schema baseline (canonical PostgreSQL schema, Alembic initial revision) | line 1348 |
| 4 | Repository contracts (interfaces / abstract base classes per Repository) | line 1349 |
| 5 | Audit transaction contract (`with_audit` boundary) | line 1350 |
| 6 | Repository implementations (CaseRepository, StatusRepository, etc.) | line 1351 |
| 7 | Dynamic fields (JSONB + column_meta + generated columns + tests) | line 1352 |
| 8 | Search (pg_trgm setup + indexes + tests) | line 1353 |
| 9 | **N/A** Migration dry-run — Q-01 closed: لا legacy data (`decisions/user_overrides/01_q01_no_legacy_data.md`) | line 1354 |
| 10 | Integration tests (full coverage of architecture §13 + this §15) | line 1355 |
| 11 | Cutover readiness review (checklist + acceptance gates) | line 1356 |

### 5.1 Forbidden Orderings (per `§16.3`)

- ❌ Repository implementation قبل contract tests written.
- ❌ Migration dry-run قبل integration tests pass.
- ❌ Cutover قبل staging migration verified.
- ❌ Search index creation قبل schema baseline.
- ❌ Dynamic fields قبل audit-with-operation contract.

---

## 6. Acceptance Criteria

per `02_database/future/00_*.md §13` (Acceptance Criteria) + `01_*.md §13` + `01_*.md §16.2`:

### 6.1 Cross-Layer Invariants (Manifest §5)

- [ ] **Atomic import**: single transaction wraps validate-write-audit per import session.
- [ ] **Soft delete + tombstone-aware**: `deleted_at IS NOT NULL` + partial index + FTS conditional.
- [ ] **Audit survives hard delete**: `case_id_snapshot` denormalised.
- [ ] **OCC version field**: every UPDATE checks + increments.
- [ ] **Generation guard (F-017)**: `column_meta.version` atomic snapshot.
- [ ] **Audit-with-operation atomicity**: BUG-02/03 — audit failure → whole rollback.
- [ ] **Persist-first change_log**: seq → persist → notify ordering.

### 6.2 PostgreSQL Direction (per Architecture §6.2)

- [ ] PostgreSQL 16+ في production (per `decisions/baseline/A2_postgresql.md`).
- [ ] SQLAlchemy 2.0 Core only (NO ORM/Session — per A4).
- [ ] psycopg 3.2+ driver (per A3).
- [ ] Alembic for migrations (per A5).
- [ ] JSONB dynamic fields (per Direction A in `§7.4`).
- [ ] pg_trgm + GIN for search (per `§9.2`).
- [ ] Declarative partitioning for `history_log` (per `§7.5`).
- [ ] Streaming replication + PITR (per `§6.2` line 183).

### 6.3 Repository Pattern

- [ ] Repository contracts before implementations (per `§16.3`).
- [ ] No business logic in repositories (validation moved to BL per Manifest §6).
- [ ] No direct SQL outside repositories (per Manifest §6 anti-pattern).

### 6.4 Test Coverage

- [ ] core packages target ≥ 90% line coverage on invariants; branch coverage tracked but not enforced (per `06_acceptance_gates.md §4.2` — branch-coverage gate deferred until phase-9 cutover so that the project-wide policy stays consistent with Phase 1 + Phase 2 + Phase 3 99_completion reports). Adjusted 2026-05-08 per audit fix W-08 (`reports/execution/fixes_after_full_audit/03_fixes_applied.md`).
- [ ] Hypothesis tests for OCC + tombstone exclusion + generation guard.

---

## 7. Tripwires

| Tripwire | Mitigation in Phase 4 |
|----------|------------------------|
| **TW-08** (Manifest §7.1 open) | baseline A2 (PostgreSQL 16) + A3-A5 (driver/ORM/migration). |
| **TW-09** (anti-patterns) | static checks: forbid `relationship()` (A4), forbid `psycopg2` (A3), forbid raw SQL outside repositories. |

---

## 8. Risks

| Risk | Mitigation in Phase 4 |
|------|------------------------|
| **R-01** (PostgreSQL stack drift) | Step 1 (test harness) + Step 11 (runbook + ops handoff). |
| **R-03** (Atomic import CR-01) | Step 5 (audit transaction contract) + integration test rollback. |
| **R-05** (Lock chain ordering) | PostgreSQL MVCC removes global write_lock; advisory locks where needed. |
| **R-06** (Audit failure → rollback) | Step 5 + preservation test simulated audit failure. |
| **R-07** (Tombstone leakage) | Step 6 partial index `WHERE deleted_at IS NULL`. |
| **R-08** (Persist-first change_log) | F-022 ordering preserved. |
| **R-12** (dependency upgrade) | baseline pins A2-A5. |

---

## 9. Static Checks / CI

### 9.1 New Static Checks (WARNING → ERROR after step 6)

- Forbid `from sqlalchemy.orm import Session` (per A4).
- Forbid `relationship()`, `backref()`, `mapper()` (per A4).
- Forbid `import psycopg2` / `psycopg2-binary` (per A3).
- Forbid raw SQL strings outside repository implementations (per Manifest §6 + Architecture Rules §3).
- Forbid `from utils import app_config` in Database (per `§17` Forbidden Patterns).
- Forbid Database importing Logging (per Architecture §4.2).
- Forbid Database calling `event_bus.publish(...)` directly (use injected `EventPublisher`).

### 9.2 ERROR Mode Promotion

WARNING → ERROR بَعد Step 6 (Repository implementations complete) per Cross-Cutting §25.2 step 29.

---

## 10. Phase Completion Gate

- [ ] §6 Acceptance Criteria كلها ✅.
- [ ] Universal Quality Gates §1.1-1.9.
- [ ] phase report مَكتوب في `reports/execution/phase_04_database_completion.md`.
- [ ] Step 9 (Migration dry-run) marked N/A per Q-01 closure (لا legacy data).
- [ ] Database runbook + ops handoff documented (Step 11).

---

> **التاريخ**: 2026-05-07.
> **الحالة**: Phase 4 spec مَكتوبَة. parallel-eligible مع Phase 3 + Phase 5.
