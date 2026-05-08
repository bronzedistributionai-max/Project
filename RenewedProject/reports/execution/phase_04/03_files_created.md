# Phase 4 — Files Created

> Every file shipped in Phase 4 with citation + reasoning.

---

## src/database/ (production code — 41 files)

### Top-level

| File | Reasoning | Citation |
|------|-----------|----------|
| `src/database/__init__.py` | Public surface re-exports (~50 symbols, grouped by sub-package per D-18). | Phase 4 D-19 |
| `src/database/errors.py` | 28 typed errors inheriting CrossCuttingError. | Blueprint §7 + §14; D-18 |

### `engine/` — Step 2

| File | Reasoning | Citation |
|------|-----------|----------|
| `engine/__init__.py` | Sub-package re-exports. | — |
| `engine/isolation_level.py` | Three-state IsolationLevel enum. | Blueprint §8.2 |
| `engine/transaction_context.py` | TransactionContext + register_post_commit_hook + commit_hook property (RCG-003 / F-012 canonical). | Architecture §12.1.2; D-05 |
| `engine/database_engine.py` | Private DatabaseEngine singleton owned by Lifecycle. | Blueprint §6.1; D-07 |

### `schema/` — Step 3

| File | Reasoning | Citation |
|------|-----------|----------|
| `schema/__init__.py` | Sub-package re-exports. | — |
| `schema/metadata.py` | Canonical MetaData + naming convention + PortableBigInteger. | D-04 (SQLite primary-key portability) |
| `schema/enums.py` | ChangeType / DataType / IndexStrategy / ActorKind enums. | Blueprint §10.4 + §12 |
| `schema/tables/__init__.py` | FK-ordered ALL_TABLES tuple. | — |
| `schema/tables/cases.py` | Cases table + PG-only JSONB CHECK via DDL event. | Blueprint §10.1 + §12.1 + §10.4 |
| `schema/tables/status_meta.py` | Status table + per-scope unique-name partial index. | Blueprint §12.2 |
| `schema/tables/column_meta.py` | Column metadata + generation counter (F-017). | Blueprint §10.2 + §12.3 |
| `schema/tables/history_log.py` | Audit row + case_id_snapshot survival. | Blueprint §12.4 + Architecture §7.5 |
| `schema/tables/app_settings.py` | Settings storage adapter. | Blueprint §12.5 + Manifest §4.5 |
| `schema/tables/attachments.py` | File path metadata only (no BLOB). | Blueprint §12.7 + Architecture §7.7 |

### `contracts/` — Step 4

| File | Reasoning | Citation |
|------|-----------|----------|
| `contracts/__init__.py` | Sub-package re-exports. | — |
| `contracts/audit_payload.py` | Frozen AuditPayload DTO. | Blueprint §9.3; D-08 |
| `contracts/dtos.py` | 5 read-DTOs (Pydantic frozen) — CaseDTO/StatusDTO/etc. | D-16 |
| `contracts/case_repository.py` | CaseRepositoryProtocol. | Blueprint §7.1; D-06 |
| `contracts/status_repository.py` | StatusRepositoryProtocol. | Blueprint §7.5 |
| `contracts/column_meta_repository.py` | ColumnMetaRepositoryProtocol + generation counter. | Blueprint §7.2 + §10.10 |
| `contracts/history_repository.py` | HistoryRepositoryProtocol. | Blueprint §7.3 + Architecture §12.1.7 |
| `contracts/settings_storage_repository.py` | SettingsStorageRepositoryProtocol. | Blueprint §7.4 + Architecture §12.1.6 |
| `contracts/search_repository.py` | SearchRepositoryProtocol. | Blueprint §11; Architecture §12.1.5 |

### `audit/` — Step 5

| File | Reasoning | Citation |
|------|-----------|----------|
| `audit/__init__.py` | Sub-package re-exports. | — |
| `audit/audit_event_publisher.py` | Wraps injected EventPublisher; publishes `audit_log.failure` + fine-grained events. | Blueprint §9.4 + Manifest §4.1 |
| `audit/audit_failure_latch.py` | BUG-06 atomic-latch counter + threshold trip. | Architecture §5 row 17; D-10 |
| `audit/audit_payload_builder.py` | Pure-function builder for AuditPayload + fail-close validation. | Blueprint §9.3 |
| `audit/audit_transaction.py` | `with_audit` boundary — atomic business+audit. | Blueprint §9.1; D-09 |

### `repositories/` — Step 6

| File | Reasoning | Citation |
|------|-----------|----------|
| `repositories/__init__.py` | Sub-package re-exports. | — |
| `repositories/base_repository.py` | _BaseRepository + SQLAlchemy error → typed error translation. | Blueprint §7.1 failure modes |
| `repositories/case_repository.py` | OCC + tombstones + audit-with-operation atomicity (BUG-02/03). | Blueprint §7.1 + §8.4 + §8.5 + §8.6 |
| `repositories/status_repository.py` | Status CRUD + per-scope UNIQUE. | Blueprint §7.5 |
| `repositories/column_meta_repository.py` | Field metadata + atomic generation increment. | Blueprint §7.2 + §10.10 |
| `repositories/history_repository.py` | INSERT-only audit storage. | Blueprint §7.3 + §9.5 |
| `repositories/settings_storage_repository.py` | UPSERT + dialect-aware ON CONFLICT. | Blueprint §7.4 |
| `repositories/search_repository.py` | pg_trgm + SQLite LIKE fallback. | Blueprint §11; D-13 |

### `dynamic_fields/` — Step 7

| File | Reasoning | Citation |
|------|-----------|----------|
| `dynamic_fields/__init__.py` | Sub-package re-exports. | — |
| `dynamic_fields/jsonb_validators.py` | JSONB shape + data_type validators. | Blueprint §10.4 |
| `dynamic_fields/generation_guard.py` | F-017 wrapper helper. | Blueprint §8.5 + §10.10 |

### `search/` — Step 8

| File | Reasoning | Citation |
|------|-----------|----------|
| `search/__init__.py` | Sub-package re-exports. | — |
| `search/pgtrgm_helpers.py` | pg_trgm extension + similarity expressions. | Blueprint §11.1 |
| `search/search_query.py` | SearchQuery DTO. | Blueprint §11.5 |

### `migrations/` — Alembic scaffold

| File | Reasoning | Citation |
|------|-----------|----------|
| `migrations/__init__.py` | Package marker. | — |
| `migrations/env.py` | Alembic env (online + offline modes). | A5 baseline + Blueprint §5 |
| `migrations/script.py.mako` | Alembic revision template (modern Python typing). | A5 |
| `migrations/versions/__init__.py` | Versions package marker. | — |
| `migrations/versions/0001_initial.py` | Canonical schema (single revision; Q-01 closure). | Blueprint §13.2; D-11 |

### `lifecycle/` — Step 11 supporting

| File | Reasoning | Citation |
|------|-----------|----------|
| `lifecycle/__init__.py` | Sub-package re-exports. | — |
| `lifecycle/database_lifecycle.py` | Startable/Stoppable composition surface; alembic_version validate-only check. | Architecture §12.2.2 + Blueprint §6.3 |

---

## tests/unit/database/ (test code — 16 files)

| File | Reasoning |
|------|-----------|
| `tests/unit/database/__init__.py` + 8 sub-folder `__init__.py` | Test module hierarchy mirroring src/. |
| `tests/unit/database/conftest.py` | Shared fixtures: SQLite engine + Repository instances + AuditContext + StubEventPublisher. |
| `tests/unit/database/engine/test_transaction.py` | TransactionContext: commit / rollback / hooks / hook failure / isolation. |
| `tests/unit/database/repositories/test_case_repository.py` | OCC + tombstones + soft delete + restore + mark_notified_batch + scope isolation + purge. |
| `tests/unit/database/repositories/test_status_repository.py` | Status CRUD + per-scope UNIQUE + tombstones. |
| `tests/unit/database/repositories/test_column_meta_repository.py` | Generation counter + verify_generation + per-scope independence + with_generation_guard helper. |
| `tests/unit/database/repositories/test_history_repository.py` | Audit append + case_id_snapshot survival + find_by_case + find_by_scope + purge. |
| `tests/unit/database/repositories/test_settings_repository.py` | UPSERT + generation increment + global generation. |
| `tests/unit/database/repositories/test_search_repository.py` | Substring + tombstone exclusion + scope isolation. |
| `tests/unit/database/repositories/test_occ_property.py` | **Hypothesis** property tests: OCC only-1-wins + tombstone-exclusion + generation strictly increases. |
| `tests/unit/database/audit/test_audit.py` | AuditPayloadBuilder fail-close + BUG-06 latch threshold + with_audit boundary. |
| `tests/unit/database/dynamic_fields/test_jsonb_validators.py` | JSONB shape + data_type validators. |
| `tests/unit/database/lifecycle/test_lifecycle.py` | DatabaseLifecycle initialize/dispose + alembic_version check. |

**Total: 87 tests** (all passing).

---

## Other modified files

| File | Change |
|------|--------|
| `pyproject.toml` | Added `[tool.ruff.lint.per-file-ignores]` for `src/database/**` + `tests/unit/database/**` (D-14). Relaxed `[[tool.mypy.overrides]] module = ["database.*"]` to `disallow_any_explicit = false` (D-15). |
| `alembic.ini` | New file at project root — Alembic configuration per A5 baseline. |
| `docs/database_runbook.md` | New file — Step 11 cutover-readiness runbook. |

---

## Quality Gates Final State

| Gate | Result |
|------|--------|
| `ruff check src/database tests/unit/database` | ✅ All checks passed |
| `ruff format --check src/database tests/unit/database` | ✅ 71 files formatted |
| `mypy src/database tests/unit/database` | ✅ Success: no issues found in 71 source files |
| `mypy src` (whole project) | ✅ Success: no issues found in 204 source files |
| `pytest tests/unit/` (FULL) | ✅ 550 passed (87 new from Phase 4 + 463 from Phases 0-3) |

---

## Step 9 Status

**Step 9 (Migration dry-run) = N/A** per
`reports/decisions/user_overrides/01_q01_no_legacy_data.md` — user
confirmed «لا يوجد بيانات في المشروع القَديم». No SQLite → PostgreSQL
data migration is required; schema baseline (Alembic `0001_initial`) is
the canonical fresh schema.

---

> **التاريخ**: 2026-05-08.
> **عَدَد الملفات الجديدة في src/**: 41.
> **عَدَد الملفات الجديدة في tests/**: 13 test modules + 9 `__init__.py`.
> **مَجموع تَعديلات pyproject.toml**: 2 blocks (per-file-ignores + mypy override).
> **ملفات جديدة خارج src/**: alembic.ini + docs/database_runbook.md.
