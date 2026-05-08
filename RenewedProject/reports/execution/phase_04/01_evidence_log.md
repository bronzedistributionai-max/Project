# Phase 4 — Evidence Log

> ما قُرِئ قَبل بَدء التَنفيذ. كل قَرار يَستَنِد إلى مَصدَر مُتَحَقَّق منه.

---

## 1. Roadmap

| Document | Lines Read | Findings |
|----------|-----------|----------|
| `reports/roadmap/phases/phase_04_database.md` | 1-176 (full) | 11 steps; Step 9 = N/A per Q-01; deliverables map; acceptance criteria; tripwires TW-08/09; risks R-01/03/05/06/07/08/12 |
| `reports/roadmap/phases/00_INDEX.md` | refreshed | Phase 4 status pending; runtime vs implementation phase numbering |
| `reports/decisions/user_overrides/01_q01_no_legacy_data.md` | full | Step 9 (Migration dry-run) = N/A; user confirmed «لا يوجد بيانات في المشروع القَديم»; Schema baseline (Alembic upgrade head) STILL required |

## 2. Database Architecture (`layers/02_database/future/00_database_future_architecture.md`)

Read via deep-summary agent + spot-checks. Full summary stored as agent output; key findings:

| Section | Key Finding |
|---------|-------------|
| §3 — Database OWNS | Storage primitives only; transaction lifecycle; OCC; soft delete; case_id_snapshot; BUG-06 atomic-latch + canonical event publication; column_meta storage; generation counter |
| §4.1 — Database does NOT own | Business validation (BL); UI rendering; Communication transport; file-system ops (Services); Settings DEFAULTS+meaning (Configuration); audit semantics (Logging); import orchestration (Services); notification dispatch decisions (BL+Services) |
| §4.2 — Cross-layer touchpoints | Database publishes via injected `EventPublisher`; Database does NOT call `event_bus.publish(...)` directly; ContextVars NOT future input source — explicit `AuditContext` parameter only (RCG-003 / F-013); committed-state events use `publish_after_commit(...)` with `tx.commit_hook` (RCG-003 / F-012) |
| §5 — Critical invariants table (lines 124-147) | 17 numbered invariants: soft delete + Undo; tombstone-aware reads/writes/search; audit survives hard delete (case_id_snapshot); atomic import (CR-01); pre-import safety net (F-038); transaction boundaries; OCC version; scope isolation; dynamic columns; generation guard (F-017); status FK; search behavior; backup/recovery; migration safety; cleanup/purge safety; mark_notified atomicity (F-011); history audit + BUG-02/03 + BUG-06 |
| §6.2 — PostgreSQL direction | MVCC eliminates global write_lock; server-side eliminates SMB-on-SQLite; native FTS via pg_trgm + GIN; declarative partitioning for history_log; mature Alembic |
| §7.4 — Dynamic fields | Direction A (JSONB) APPROVED Batch 6.5; column_meta = metadata authority; generation column auto-increments on metadata changes |
| §7.5 — history_log | Declarative partitioning by month on `changed_at`; case_id_snapshot denormalized (no FK; survives cascade); BUG-06 atomic-latch counter lives in Database; canonical event = lowercase `audit_log.failure` |
| §7.8 — Migration version tracking | **`alembic_version` is the canonical** Alembic-managed table. Custom `schema_versions (...)` is **NOT** part of first impl |
| §9 — Search | pg_trgm + GIN partial index `WHERE deleted_at IS NULL` for tombstone exclusion |
| §12.1 — Database EXPOSES | Repository contract (insert/update/delete_soft/restore/get/find/batch_update); Transaction contract with `register_post_commit_hook` (canonical RCG-003 / F-012); Generation counter; Recovery; Search; Settings storage; Audit storage; AuditContext input contract |
| §12.2 — Database REQUIRES | DatabaseConfig from Configuration; initialize/dispose from Lifecycle; injected EventPublisher; explicit AuditContext from Application Services |
| §13 — Acceptance criteria | 6 sub-sections; behavioral preservation (15 checkboxes); anti-pattern absence (10); cross-layer contracts (5); performance/ops (5); migration acceptance (6 — N/A per Q-01); documentation (5) |

## 3. Database Implementation Blueprint (`layers/02_database/future/01_database_implementation_blueprint.md`)

Read directly + via deep-summary agent. Key findings:

| Section | Lines | Findings |
|---------|-------|----------|
| §1-§4 | 8-181 | Purpose, approved architecture inputs, 12 implementation principles (3.1-3.12), recommended DB access stack: SQLAlchemy 2.0 Core + psycopg3 |
| §5 | 183-249 | Migration tooling = Alembic; transactional DDL; pre-migration backup hook; manual `alembic upgrade head` |
| §6 | 251-403 | Engine + pool ownership rules; Lifecycle initializes; Configuration injects `DatabaseConfig`; Database singleton **private** (no global service locator); §6.5 canonical AuditContext; ContextVars FORBIDDEN as Database input; §6.8 acceptance tests for F-012 + F-013 |
| §7 | 405-569 | Repository boundary blueprint per entity (Case/ColumnMeta/History/Audit/SettingsStorage/Status); transaction expectations; failure modes; tests required |
| §8 | 571-695 | Transaction Blueprint: isolation defaults table; import strategy SERIALIZABLE candidate; OCC update pattern with `WHERE id=:id AND version=:expected`; generation guard pattern; mark-notified rollback; purge rollback; advisory lock policy |
| §9 | 697-815 | Audit-With-Operation: atomic boundary; audit failure → ROLLBACK; AuditContext.from_identity(...) pattern; BUG-06 atomic-latch in Database; canonical `audit_log.failure` event published via injected EventPublisher; Logging owns event contract / subscriber action |
| §10 | 816-938 | JSONB Discipline: cases.user_fields JSONB; column_meta metadata; CHECK (jsonb_typeof = 'object'); generated column promotion policy; per-scope independence; F-017 generation guard |
| §11 | 940-1016 | Search: pg_trgm + GIN partial indexes; substring search Arabic/English; tombstone exclusion at index level; ranking deferred (open question §14.2) |
| §12 | 1018-1120 | Schema Direction Blueprint per table (cases/status_meta/column_meta/history_log/app_settings/alembic_version/cases_attachments); search indexes; audit partitioning |
| §13 | 1122-1257 | Migration Blueprint: pre-migration backup; export/transform/import/verification (offline only); rollback/cutover; preservation guarantees; data checksums; dry-run/staging |
| §15 | 1290-1339 | Testing Blueprint: 20-row test matrix; PostgreSQL test instance per CI; Alembic fixture; pytest db_engine + db_transaction fixtures |
| §16.1 | 1342-1356 | 11 build steps (canonical sequencing); Step 9 N/A per Q-01 |
| §17 | 1384-1404 | Forbidden patterns table: 16 patterns + detection mechanism (mostly CI grep + AST checks) |
| §18 | 1408-1421 | Decisions Made (10 items): SQLAlchemy Core + psycopg3, Alembic, Lifecycle initializes, Thin Repositories, Explicit transactions, Atomic audit, JSONB Direction A, pg_trgm, no dual-write, PostgreSQL-test-instance |

## 4. Manifest (Database-relevant rows)

Confirmed via Phase 1+2+3 evidence (already encoded in EventNames + IdentityContext factories):

| Manifest § | Finding |
|-----------|---------|
| §4.1 | `audit_log.failure` event canonical name (lowercase); BUG-06 threshold mechanism = Database; alert subscriber action = Logging |
| §4.5 | Settings split: Configuration owns key namespace + DEFAULTS + meaning; Database owns storage adapter (`app_settings` table) |
| §4.7 | change_log = Database storage + Communication orchestration; events `change_log.invariant_violation` / `change_log.delivery_failed` / `change_log.persistence_failed` already in EventNames |
| §4.11 | Eventing primitive = Cross-Cutting (`shared_primitives/events`); Database publishes via injected EventPublisher |
| §4.12 | IdentityContext + AuditContext owned by Configuration & Identity (already shipped Phase 2) |
| §4.14 | DR drill = Services / MaintenanceService; Database provides backup primitives only |
| §5 | Cross-layer invariants list (atomic import / soft delete / OCC / generation guard / etc.) |

## 5. Baselines Read (in full)

| File | Findings |
|------|----------|
| `decisions/baseline/A2_postgresql.md` | PostgreSQL 16 (16-alpine Docker image); server-local disk NOT SMB; required extensions: pg_trgm + pgcrypto; features: JSONB, jsonb_path_query, generated columns STORED, declarative partitioning, advisory locks, MERGE (PG 15+); forbidden: PG 15- / PG 17+ / SMB share |
| `decisions/baseline/A3_psycopg.md` | psycopg 3.2-3.3 [binary]; driver `postgresql+psycopg://`; CI guards against psycopg2 / asyncpg / aiopg |
| `decisions/baseline/A4_sqlalchemy.md` | SQLAlchemy 2.0.36+ Core only; NO ORM, NO Session, NO `relationship()`, NO `declarative_base()`; CI guards forbid `from sqlalchemy.orm import Session/sessionmaker/relationship/backref/mapper`; `<2.1` (beta excluded) |
| `decisions/baseline/A5_alembic.md` | Alembic 1.14+; `alembic_version` is canonical version table; manual `alembic upgrade head` (NO auto-startup); transactional DDL; pre-migration backup hook; CI forbids raw SQL migration files / custom migration runner / hybrid Alembic+manual / auto-migration on startup |

## 6. Phase 0 Existing Database Assets

| Asset | Status |
|-------|--------|
| `docker-compose.test.yml` | ✅ shipped Phase 0 — PostgreSQL 16-alpine on port 5433; volumes for init_extensions.sql; healthcheck pg_isready |
| `tests/_db_harness/init_extensions.sql` | ✅ shipped Phase 0 — `CREATE EXTENSION pg_trgm` + `pgcrypto` + verification |
| `src/database/__init__.py` | ✅ stub only — Phase 4 expands |
| `pyproject.toml` deps | ✅ psycopg[binary]>=3.2,<3.4 + sqlalchemy[mypy]>=2.0.36,<2.1 + alembic>=1.14,<2.0 already pinned |
| `pyproject.toml` mypy | ✅ `module = ["database.*"]` strict + `disallow_any_explicit = true` already declared (Phase 0) |

## 7. Existing src/ State (Phases 1+2+3 already shipped)

| Package | Status | Phase 4 use |
|---------|--------|-------------|
| `src/shared_primitives/` | ✅ Phase 1 | EventPublisher Protocol, CrossCuttingError, Result[T,E], BreakerRegistry, generate_correlation_id, EventNames |
| `src/configuration/` | ✅ Phase 2 | DatabaseConfig (Pydantic frozen), IdentityContext, AuditContext.from_identity, RoleProfile, SecretProvider |
| `src/logging_diagnostics/` | ✅ Phase 3 | NO direct Phase 4 dep at coding time — Database publishes events; Logging subscribes (Phase 9 wiring) |
| `src/database/` | ⚠️ stub only | Phase 4 builds 11 sub-packages |

## 8. RCG-003 / F-012 + F-013 Reconciliation (canonical wording)

- **F-012**: canonical method = `TransactionContext.register_post_commit_hook(callback)`; canonical attribute = `tx.commit_hook`. Legacy `register_post_write_hook(callable)` renamed.
- **F-013**: Database does NOT read ContextVars as authority. Canonical input = explicit `AuditContext` parameter on every audit-bearing Repository write.

---

> **التاريخ**: 2026-05-08.
> **مَجموع المَصادِر**: 30+ ملف باكتمال + agent-mediated deep summaries لـ Architecture (822 lines) + Blueprint (1724 lines).
