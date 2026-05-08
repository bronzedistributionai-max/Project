# Phase 4 — Database — Index

> **Status**: 🟡 IN PROGRESS (started 2026-05-08).
> **Source**: `roadmap/phases/phase_04_database.md` + `layers/02_database/future/00_*.md` + `01_*.md §16.1` (full read).
> **Goal**: Build Database layer: PostgreSQL 16 + SQLAlchemy 2.0 Core + Alembic + Repository contracts + audit-with-operation atomicity (BUG-02/03) + JSONB dynamic fields + pg_trgm search.

---

## القاعِدَة الذَهَبية

> **كل شيء بدون دليل فهو باطل**.
> **كل قَرار = file:line citation أَو implicit inference مُعلَن**.
> **لا تَخمين. لا اعتِماد على الذاكرة.**

---

## Files in this Phase Folder

| File | Purpose |
|------|---------|
| `00_INDEX.md` | فهرس phase (هذا الملف). |
| `01_evidence_log.md` | ما قُرِئ من Database future + Manifest + baselines قبل التَنفيذ. |
| `02_decisions_log.md` | كل قَرار اتَّخَذتُه مع citation + reasoning. |
| `03_files_created.md` | log لكل ملف أُنشِئَ مع reasoning + citations. |
| `99_completion.md` | تقرير الإنجاز النهائي (10-section template). |

---

## Steps Map (per Database Blueprint §16.1)

| # | Step | الحالة | Citation |
|---|------|---------|----------|
| 1 | PostgreSQL test harness (CI + local) | ✅ شُحِنَت في Phase 0 (`docker-compose.test.yml` + `tests/_db_harness/init_extensions.sql`) | line 1346 |
| 2 | Connection / transaction foundation (Engine + pool + Configuration injection + TransactionContext + commit_hook) | ⏳ | line 1347 |
| 3 | Schema baseline (canonical PostgreSQL schema + Alembic env + initial revision 0001) | ⏳ | line 1348 |
| 4 | Repository contracts (Protocols + ABCs per entity) | ⏳ | line 1349 |
| 5 | Audit transaction (`with_audit` boundary + BUG-06 latch + canonical event publish via injected EventPublisher) | ⏳ | line 1350 |
| 6 | Repository implementations (Case + Status + ColumnMeta + SettingsStorage + History) | ⏳ | line 1351 |
| 7 | Dynamic fields (JSONB + column_meta integration + generation guard F-017) | ⏳ | line 1352 |
| 8 | Search (pg_trgm extensions + GIN partial indexes + tombstone exclusion) | ⏳ | line 1353 |
| 9 | **N/A** Migration dry-run (Q-01 closure: `decisions/user_overrides/01_q01_no_legacy_data.md`) | 🚫 | line 1354 |
| 10 | Integration tests (full coverage of architecture §13 + Blueprint §15) | ⏳ | line 1355 |
| 11 | Cutover readiness review (runbook + ops handoff) | ⏳ | line 1356 |

---

## Coding-Time Dependencies (verified per phase spec §3)

| Dependency | Source | Phase 4 use |
|------------|--------|-------------|
| Phase 1 Cross-Cutting primitives | shared_primitives | `EventPublisher` Protocol (publishes `audit_log.failure`, `db.health_degraded`, `change_log.*`, `audit.*`); `BreakerRegistry` (connection-level breakers); `CrossCuttingError` typed-error base; `Result[T, E]` |
| Phase 2 Configuration | configuration | `DatabaseConfig` Pydantic model (host/port/database/user/password/pool_size/timeouts); `IdentityContext` + `AuditContext` DTOs; `from_identity` factory |
| Phase 3 Logging | NONE at coding time | Database publishes events via injected EventPublisher; Logging subscribes via injected EventSubscriber. Wiring = Phase 9. |
| psycopg 3.2+ | A3 baseline | DB driver (`postgresql+psycopg://`). Binary extras. |
| SQLAlchemy 2.0.36+ Core | A4 baseline | Engine + MetaData + Table + Column + Insert/Update/Select; explicit Connection lifecycle. NO ORM/Session. |
| Alembic 1.14+ | A5 baseline | Migrations runner (`alembic upgrade head`); `alembic_version` table. Manual run, NOT auto-startup. |
| PostgreSQL 16 | A2 baseline | Server (production); test harness via Docker Compose. Extensions: pg_trgm + pgcrypto. |

---

## Architectural Boundaries (per Architecture §4.1 + §4.2)

| Database OWNS | Database does NOT own |
|---------------|----------------------|
| Storage CRUD operations | Business validation rules (BL) |
| Transaction lifecycle | UI rendering / formatting |
| OCC version field | Communication transport (HTTP/RPC) |
| Tombstone (soft delete) machinery | File system operations (Services) |
| `case_id_snapshot` denormalized | Settings KEY namespace + DEFAULTS (Configuration) |
| BUG-06 atomic-latch counter + canonical event publication | Audit/forensics SEMANTICS / alert subscriber (Logging) |
| Generation counter + F-017 verification | Import orchestration (Services) |
| pg_trgm search storage | Notification dispatch decisions (BL + Services) |
| `column_meta` storage | Path safety primitives (File Safety horizontal) |
| Alembic migration tooling integration | Engine consuming Configuration runtime |

---

## Sub-Package Layout (per Blueprint §5 + targeted reading of §6-§13)

```
src/database/
├── __init__.py                                 # Public surface re-exports
├── errors.py                                   # Typed errors (DatabaseError + family)
├── engine/                                     # Step 2: Engine + Connection + Transaction
│   ├── __init__.py
│   ├── database_engine.py                      # DatabaseEngine (private singleton, owned by Lifecycle)
│   ├── connection_pool.py                      # Pool factory (SQLAlchemy QueuePool wrapper)
│   ├── transaction_context.py                  # TransactionContext + register_post_commit_hook (canonical RCG-003 / F-012)
│   └── isolation_level.py                      # IsolationLevel enum (READ_COMMITTED, SERIALIZABLE, REPEATABLE_READ)
├── schema/                                     # Step 3: SQLAlchemy MetaData + tables
│   ├── __init__.py
│   ├── metadata.py                             # canonical SQLAlchemy MetaData
│   ├── tables/                                 # one module per table
│   │   ├── __init__.py
│   │   ├── cases.py                            # cases table (id, scope, status_id, user_fields JSONB, version, deleted_at, ...)
│   │   ├── status_meta.py                      # status_meta
│   │   ├── column_meta.py                      # column_meta
│   │   ├── history_log.py                      # history_log (declarative partitioning by month on changed_at)
│   │   ├── app_settings.py                     # app_settings (storage adapter; Configuration owns meaning)
│   │   └── attachments.py                      # cases_attachments (path metadata only)
│   └── enums.py                                # SQL ENUMs (change_type, data_type, essential_role, index_strategy)
├── contracts/                                  # Step 4: Repository Protocols + ABCs
│   ├── __init__.py
│   ├── case_repository.py                      # CaseRepositoryProtocol
│   ├── status_repository.py                    # StatusRepositoryProtocol
│   ├── column_meta_repository.py               # ColumnMetaRepositoryProtocol
│   ├── history_repository.py                   # HistoryRepositoryProtocol
│   ├── settings_storage_repository.py          # SettingsStorageRepositoryProtocol
│   ├── search_repository.py                    # SearchRepositoryProtocol
│   ├── transaction_protocol.py                 # TransactionContext Protocol (consumer-facing)
│   └── audit_payload.py                        # AuditPayload frozen dataclass
├── audit/                                      # Step 5: Audit transaction + BUG-06 latch
│   ├── __init__.py
│   ├── audit_transaction.py                    # with_audit boundary
│   ├── audit_failure_latch.py                  # BUG-06 atomic-latch counter + threshold
│   ├── audit_payload_builder.py                # AuditPayload from AuditContext + business event
│   └── audit_event_publisher.py                # Wraps EventPublisher for canonical events
├── repositories/                               # Step 6: Repository implementations
│   ├── __init__.py
│   ├── base_repository.py                      # _BaseRepository (shared internals: connection, OCC helpers)
│   ├── case_repository.py                      # CaseRepository concrete
│   ├── status_repository.py                    # StatusRepository concrete
│   ├── column_meta_repository.py               # ColumnMetaRepository concrete (generation guard F-017)
│   ├── history_repository.py                   # HistoryRepository concrete (audit storage)
│   ├── settings_storage_repository.py          # SettingsStorageRepository concrete
│   └── search_repository.py                    # SearchRepository concrete (pg_trgm queries)
├── dynamic_fields/                              # Step 7: JSONB + column_meta + generated columns
│   ├── __init__.py
│   ├── jsonb_validators.py                     # CHECK constraint helpers
│   ├── generation_guard.py                     # F-017 atomic snapshot + verify
│   └── promotion.py                            # Future field-promotion API (typed/generated columns)
├── search/                                     # Step 8: pg_trgm helpers
│   ├── __init__.py
│   ├── pgtrgm_helpers.py                       # similarity, trigram operators
│   └── search_query.py                         # SearchQuery DTO + builder
├── migrations/                                 # Step 3 Alembic env + Step 6/7/8 schema migrations
│   ├── __init__.py
│   ├── alembic.ini                             # (root, separate from this dir)
│   ├── env.py                                  # Alembic env
│   ├── script.py.mako                          # Alembic template
│   └── versions/
│       └── 0001_initial.py                     # Initial revision: all tables + indexes + extensions
└── lifecycle/                                  # Database Startable/Stoppable composition surface
    ├── __init__.py
    └── database_lifecycle.py                   # initialize/dispose + alembic_version validate-only check
```

---

## Test Strategy (per Blueprint §15)

**Critical decision (D-XX in 02_decisions_log.md): use SQLite-with-SQLAlchemy as the dev/CI fallback dialect for unit + integration tests.**

Reason:
- Real PostgreSQL container in CI = heavyweight; user's environment may not have Docker available.
- SQLAlchemy 2.0 Core abstracts dialect; **most invariants (OCC, soft delete, tombstone exclusion, transaction atomicity, audit-with-operation, generation guard, JSONB-as-JSON-on-SQLite, generated columns simulated) are testable on SQLite**.
- pg_trgm-specific tests are gated to PostgreSQL test harness (Docker Compose) and skipped on SQLite.
- Production deployment + acceptance gate uses real PostgreSQL.

This pattern is canonical in SQLAlchemy projects: test with SQLite for fast iteration, validate with PostgreSQL pre-cutover.

---

## Universal Quality Gates (per `06_acceptance_gates.md`)

- ruff + ruff-format clean
- mypy strict on `database/*` (per pyproject.toml)
- pytest passing (Hypothesis property tests on OCC + tombstone exclusion + generation guard)
- pre-commit suite passing (12 hooks)

---

> **التاريخ**: 2026-05-08.
> **Phase**: 4 / 10.
> **التَنفيذ**: Executor (post Phase 3 user approval).
