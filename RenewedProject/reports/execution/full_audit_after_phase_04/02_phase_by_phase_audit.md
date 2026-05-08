# Phase-by-Phase Audit

> Each phase: what I checked, files I read, what I found, severity.

---

## Phase 0 — Workspace Setup

### What was checked
- `pyproject.toml` pins vs baselines A1-J25.
- `docker-compose.test.yml` PostgreSQL 16 + extensions volume.
- `tests/_db_harness/init_extensions.sql` creates `pg_trgm` + `pgcrypto`.
- 10 `src/<layer>/__init__.py` skeletons with Manifest §3 ownership comments.
- pre-commit, CI workflow, .gitignore.

### Files read
- `reports/execution/phase_00/99_completion.md` (full).
- `pyproject.toml` (full — verified A1-J25 pins line by line).
- `docker-compose.test.yml` (full).
- `tests/_db_harness/init_extensions.sql` (full).

### Findings

| Severity | Finding | Evidence |
|----------|---------|----------|
| **PASS** | All baseline pins match A1-J25 verbatim. | `pyproject.toml` lines 50-109 — psycopg/SQLAlchemy/Alembic/Pydantic/cryptography/sentry-sdk/etc. all match `decisions/baseline/*.md` line 8 each. |
| **PASS** | docker-compose.test.yml uses `postgres:16-alpine` per A2 line 11. | `docker-compose.test.yml` line 22. |
| **PASS** | pg_trgm + pgcrypto auto-installed via init_extensions.sql. | `init_extensions.sql` lines 16, 21. |
| **PASS** | 10 src/ packages match Manifest §3 + Layer Map (§3.1: 8 layers + §3.2 Cross-Cutting + §4.6 File Safety). | `pyproject.toml` lines 152-165. |
| **PASS** | All 12 baseline-derived dev tools pinned. | pyproject.toml dev extras lines 117-144. |
| **WARNING** | `docker-compose.test.yml` line 17: `version: '3.8'` is obsolete in Docker Compose v2 — emits warning at runtime: «the attribute `version` is obsolete, it will be ignored». | Captured during this audit's `docker compose ps`. Cosmetic; non-blocking. |
| **INFO** | Docker daemon was NOT running during this audit. The PostgreSQL container has never been started in this project's lifetime. | `docker compose ps` failed with "cannot find docker engine pipe". |

### Verdict
🟢 **PASS with WARNING** — Phase 0 deliverables match baselines + Manifest. Single warning for obsolete `version:` key in docker-compose; non-blocking. Phase 0 stands as accepted.

---

## Phase 1 — Cross-Cutting Primitives

### What was checked
- 5 sub-packages under `src/shared_primitives/`: contracts, correlation, threading, events, reliability.
- `EventNames` constant count vs Phase 1 D-08 claim of "80+".
- `FailureCategory` enum count vs D-09 claim of 16.
- Layer-boundary purity: NO `from PyQt6 / fastapi / sqlalchemy / database / configuration / logging_diagnostics / etc.` imports.
- D-01 `cancellation/` + `progress/` merged into `threading/` (Blueprint §5.1) + roadmap drift recorded.

### Files read
- `reports/execution/phase_01/99_completion.md` (full).
- `src/shared_primitives/__init__.py` (full — 51 public symbols re-export).
- `src/shared_primitives/events/event_names.py` (counted lines: 92 constants).
- `src/shared_primitives/reliability/failure_classifier.py` (counted enum members: 16).
- `grep -r 'from PyQt6\|from fastapi\|from sqlalchemy' src/shared_primitives/` → only docstring mentions of "NOT imported"; zero real imports.
- `grep -r 'from configuration\|from database\|from logging_diagnostics' src/shared_primitives/` → no files found.

### Findings

| Severity | Finding | Evidence |
|----------|---------|----------|
| **PASS** | 92 EventNames constants — Phase 1 D-08 said "80+" ✅. | `event_names.py` line count via grep `^    [A-Z_]+ =`. |
| **PASS** | 16 FailureCategory members — D-09 ✅. | `failure_classifier.py`. |
| **PASS** | Layer boundary clean — no imports from concrete-stack libraries (PyQt6, fastapi, sqlalchemy, sentry_sdk) and no imports from sibling layers. | grep verified zero hits. |
| **PASS** | D-01 roadmap-vs-Blueprint drift documented + resolved (Blueprint §5.1 followed). | `phase_01/02_decisions_log.md` D-01. |
| **PASS** | D-02 Step 8 SKIPPED (legacy_event_bus_adapter) per II-07 rewrite-from-scratch. | Documented. |
| **PASS** | D-03 Step 10 (Qt concrete dispatcher) DEFERRED to Phase 8. | Documented. |
| **PASS** | 134 tests passing per phase report. | Phase 1 §4.4. |
| **WARNING** | `roadmap/phases/phase_01_cross_cutting_primitives.md` lines 44-45 still list `cancellation/` + `progress/` directories that don't exist. Phase 1 §3.1 flagged this as a follow-up but NEVER fixed. | Roadmap drift open since Phase 1 closure (2026-05-07). |

### Verdict
🟢 **PASS with WARNING** — Phase 1 fully matches Blueprint. Single roadmap-doc drift open (cancellation/progress paths still in roadmap file). Phase 1 stands as accepted; roadmap doc fix is non-blocking but should land before Phase 8.

---

## Phase 2 — Configuration & Identity

### What was checked
- 11 sub-packages under `src/configuration/`.
- IdentityContext + AuditContext canonical Batch 7 fields (per Blueprint §8 + §8a).
- Single canonical `AuditContext.from_identity(identity_ctx, operation)` constructor (per RCG-003 / F-013).
- SecretProvider 3-tier (DPAPI / Fernet / plaintext PROHIBITED for required).
- F-004 entropy lock + F-27 32-byte + F-027 cache integrity.
- Layer-boundary purity: NO `from PyQt6 / fastapi / sqlalchemy / winreg` imports.
- D-22 plaintext dev-mode override.
- D-26 strict import boundary.

### Files read
- `reports/execution/phase_02/99_completion.md` (full).
- `src/configuration/identity/identity_context.py` (full — verified Batch 7 fields + factories).
- `src/configuration/identity/audit_context.py` (full — verified single `from_identity` constructor).
- `src/configuration/models/database_config.py` (full — verified `db_schema` rename).
- `src/configuration/secrets/secret_provider.py` (full — verified Protocol shape).
- `grep -r 'from PyQt6\|from fastapi\|from sqlalchemy\|import winreg' src/configuration/` → no files found.

### Findings

| Severity | Finding | Evidence |
|----------|---------|----------|
| **PASS** | IdentityContext fields match Blueprint §8 Batch 7 canonical: actor / actor_kind / scope / ip / request_id / correlation_id / role / token_id / source. | `identity_context.py` lines 97-115. |
| **PASS** | AuditContext has ONLY `from_identity(identity_ctx, *, operation)` constructor — RCG-003 / F-013 satisfied. | `audit_context.py` lines 51-92. |
| **PASS** | DatabaseConfig `db_schema` rename to avoid Pydantic `BaseModel.schema()` shadow — documented in finding 3.3. | `database_config.py` line 41. |
| **PASS** | Layer boundary clean — no imports of fastapi/sqlalchemy/PyQt/winreg or sibling layers. | grep verified. |
| **PASS** | 192 Phase 2 tests + 326 combined tests passing. | Phase 2 §4.4. |
| **WARNING** | Phase 2 mypy gate scope was `mypy src/configuration/` + `mypy src/` ONLY — never run against `tests/`. As a result, **Phase 2 tests have 60+ accumulated mypy errors that are documented-as-passed but actually fail**. | This audit's `mypy src tests` shows 67 errors, most in `tests/unit/configuration/`. |
| **WARNING** | `pre-commit` hook only runs mypy on `src/` (not `tests/`) per `.pre-commit-config.yaml` design — confirms gate scope was intentional, but the gap is now substantial. | `.pre-commit-config.yaml`. |

### Verdict
🟢 **PASS with WARNING** — Phase 2 src/ is clean. Tests have inherited mypy debt because the project's mypy gate scope is `src/` only. **Required fix**: either expand mypy scope to `tests/` and clean up, OR document the scope policy explicitly. Phase 2 stands as accepted; mypy-test-debt is a separate cross-phase concern (see `03_cross_phase_consistency.md`).

---

## Phase 3 — Logging & Diagnostics

### What was checked
- 13 sub-packages under `src/logging_diagnostics/`.
- 6-layer Redactor: secret_patterns, path, traceback, free_text, envelope, sentry.
- SentryAdapter 10-state machine (SENT-INV-01..10) + lazy init + before_send=scrub_event.
- F-27 32-byte salt: pre-hashed user_id passed in via `user_id_hashed` parameter (hashing externalized).
- HOOK-INV-01..03 two-stage excepthook.
- BUG-06 latch contract: Logging owns SUBSCRIBER for `audit_log.failure`, Database owns mechanism + publish.
- Layer-boundary purity: only imports from `shared_primitives` (Phase 1).
- 137 Phase 3 tests + 8 Hypothesis property tests.

### Files read
- `reports/execution/phase_03/99_completion.md` (full, 220 lines read).
- `src/logging_diagnostics/__init__.py` (full).
- `src/logging_diagnostics/external/sentry_adapter.py` (full — verified before_send, lazy init, role gating, user_id_hashed parameter).
- `grep -r 'from PyQt6\|from fastapi\|from sqlalchemy\|from database\|from communication\|from services\|from ui\|from lifecycle\|from business_logic' src/logging_diagnostics/` → no files found.
- `grep -r 'from configuration\|from shared_primitives' src/logging_diagnostics/` → only `from shared_primitives.contracts/correlation/events` (Phase 1 deps only).

### Findings

| Severity | Finding | Evidence |
|----------|---------|----------|
| **PASS** | 13 sub-packages match Blueprint §4.1. | `src/logging_diagnostics/` ls. |
| **PASS** | Redactor 6 layers all present. | `src/logging_diagnostics/redaction/__init__.py`. |
| **PASS** | SentryAdapter lazy init: NO module-level `sentry_sdk.init()`; init only inside `start()` per F16 baseline + Blueprint §16.5. | `sentry_adapter.py` lines 117-138. |
| **PASS** | `before_send=self._redactor.scrub_event` mandatory parameter — F16 baseline + Manifest §5 satisfied. | `sentry_adapter.py` line 125. |
| **PASS** | Layer boundary clean — only imports from shared_primitives (Phase 1). | grep verified. Configuration's SecretProvider read happens at Phase 9 wiring, not at Phase 3 import. |
| **PASS** | 45 LOG-NN markers shipped (Phase 3 D-12 said "30+" ✅). | `markers/registry.py`. |
| **PASS** | 20 first-impl metric specs (D-09 ✅). | `metrics/metric_registry.py FIRST_IMPL_METRIC_SPECS`. |
| **PASS** | F-27 salt hashing externalized: SentryAdapter accepts `user_id_hashed: str | None` — hashing is the caller's responsibility (Phase 9 wires Phase 2's EntropyManager). Clean Protocol boundary. | `sentry_adapter.py` line 74, line 134. |
| **PASS** | 463 tests including Phase 1 + Phase 2 + Phase 3 — green at phase closure. | Phase 3 §4. |
| **INFO** | Phase 3 reports DIAG-HTTPS CI removal-gate as "config will be added in Phase 0 amendment when Communication Phase 7 wires the actual call sites". This is an open follow-up but documented. | Phase 3 99_completion.md §6 line 115. |

### Verdict
🟢 **PASS** — Phase 3 fully matches Blueprint + Manifest §4.1 / §4.13 / §4.14 / §4.15 + F16 baseline. No drift. Phase 3 stands as accepted.

---

## Phase 4 — Database

### What was checked

Phase 4 is the largest layer. The audit focused on:
- Phase 4 D-04 (SQLite-as-test-dialect) vs Blueprint §15.2 + §16.1 step 1 + §13.5.
- Whether SQLite portability has bled into `src/database/` production code.
- Whether tests actually exercise PostgreSQL semantics.
- Whether Phase 4 99_completion.md gate claims are still valid post-edit.
- Whether the test suite is deterministic.

### Files read
- `reports/execution/phase_04/99_completion.md` (full).
- `reports/execution/phase_04/02_decisions_log.md` (full — D-04 violation analyzed).
- `src/database/__init__.py` (full).
- `src/database/errors.py` (full).
- `src/database/engine/transaction_context.py` (full — including `_effective_isolation_for_dialect` SQLite branch lines 161-176).
- `src/database/engine/database_engine.py` (full).
- `src/database/schema/metadata.py` (full — `PortableBigInteger = BigInteger().with_variant(Integer(), 'sqlite')` line 40).
- `src/database/schema/tables/cases.py` (full — `JSON` instead of `JSONB`; `jsonb_typeof` CHECK behind a DDL `event.listen(..., 'after_create', ...)` filtered to `dialect='postgresql'`).
- `src/database/schema/tables/status_meta.py`, `column_meta.py`, `history_log.py`, `app_settings.py`, `attachments.py` (full).
- `src/database/repositories/case_repository.py` (full).
- `src/database/repositories/settings_storage_repository.py` (full — explicit `from sqlalchemy.dialects.sqlite import insert as sqlite_insert` + dialect detection).
- `src/database/repositories/search_repository.py` (full — SQLite LIKE fallback in production code).
- `src/database/audit/audit_failure_latch.py` (full).
- `src/database/audit/audit_transaction.py` (full).
- `src/database/migrations/versions/0001_initial.py` (full).
- `src/database/lifecycle/database_lifecycle.py` (full).
- `tests/unit/database/conftest.py` (full — `create_engine('sqlite:///:memory:')` line 71).
- `tests/unit/database/lifecycle/test_lifecycle.py` (full — `_sqlite_engine_factory` line 16).
- `tests/unit/database/repositories/test_occ_property.py` (full).
- `grep` for `sqlite|SQLite|sqlite3` in src/database/: 17 files match.
- `docker compose ps` — daemon NOT running. Container never started.

### Findings

| Severity | Finding | Evidence |
|----------|---------|----------|
| **BLOCKER** | **Phase 4 D-04 directly violates Blueprint §15.2 + §16.1 step 1**. Blueprint mandates "PostgreSQL test instance per CI run (Docker container or pg_tmp)" + "Step 1: PostgreSQL test harness (CI + local)" + Architecture §13 acceptance criteria measured against PostgreSQL — NOT SQLite. D-04 is an "implicit inference (II-PH4-01) declared here" — implicit inferences cannot override Blueprint per project Tier 1 governance. The user has now explicitly rejected this inference: «SQLite is NOT a source of truth». | Blueprint lines 1318, 1328, 1346, 1421; `phase_04/02_decisions_log.md` D-04 lines 40-56. |
| **BLOCKER** | **All 87 Phase 4 tests run on SQLite only**. Docker daemon was never started in this project's lifetime. Phase 4 acceptance gates (OCC, soft delete, tombstone exclusion, audit-with-operation, generation guard, JSONB structural CHECK, pg_trgm search, advisory locks, SERIALIZABLE) cannot be considered verified because they were measured against SQLite, not PostgreSQL. | `tests/unit/database/conftest.py` line 71 + `docker compose ps` failed. |
| **BLOCKER** | **`cases.user_fields JSON` instead of `JSONB`**. Blueprint §10.1 line 826 mandates `cases.user_fields JSONB NOT NULL DEFAULT '{}'`. Phase 4 used SQLAlchemy's portable `JSON` type to satisfy SQLite. Production semantics differ: `JSONB` is binary + indexable; `JSON` is text + slower; the JSONB structural CHECK `jsonb_typeof(user_fields) = 'object'` only fires on PostgreSQL (via DDL event), so SQLite tests don't enforce it. | `src/database/schema/tables/cases.py` line 32 (`JSON,` import) + line 59 (`Column('user_fields', JSON, ...)`); compared to Blueprint line 826. |
| **BLOCKER** | **`PortableBigInteger = BigInteger().with_variant(Integer(), 'sqlite')`** is a SQLite portability hack that downgrades primary-key types to support SQLite's `INTEGER PRIMARY KEY` autoincrement quirk. Blueprint mandates `BIGSERIAL` PRIMARY KEY (PostgreSQL native). Production schema should be `BIGINT` everywhere; the variant exists solely to satisfy SQLite tests. | `src/database/schema/metadata.py` lines 39-40. Used in 6 of 6 tables. |
| **BLOCKER** | **Production code branches on `dialect_name == 'sqlite'`** in `engine/transaction_context.py` (`_effective_isolation_for_dialect` lines 152-176) and `repositories/settings_storage_repository.py` (lines 60-94, dialect detection for UPSERT). This couples production code to SQLite to make tests pass. | grep verified — 17 files in `src/database/` mention SQLite. |
| **BLOCKER** | **`SearchRepository` ships a SQLite-LIKE fallback in production code** (lines 1, 8, 33, 71-78). Blueprint §11.1 mandates pg_trgm + GIN indexes; SQLite fallback is documented as Phase 4 D-13 (D-13 inherits the same II-PH4-01 invalidity). | `src/database/repositories/search_repository.py`. |
| **REQUIRED FIX** | **`test_generation_strictly_increases_property` fails post-phase-closure**. Hypothesis cached a falsifying example (`['_']`) and now reproduces the failure on every run. The test design is flawed: the function-scoped fixture is shared across Hypothesis samples within a single test invocation, so column_meta UNIQUE constraint trips on duplicate (scope, field_name). Phase 4 99_completion.md claimed "550 passed" — this was true at the moment of writing but is no longer reproducible. | This audit's pytest run: `1 failed, 549 passed`. |
| **REQUIRED FIX** | **`docs/database_runbook.md` is dialect-agnostic but doesn't say SQLite is forbidden**. The runbook describes operating PostgreSQL; it should explicitly state that SQLite is NEVER an acceptance harness for this layer. | `docs/database_runbook.md` lines 1-15. |
| **REQUIRED FIX** | **D-04 + D-12 + D-13 + D-04 limitations table** explicitly enumerates SQLite portability tradeoffs. These decisions should be REVOKED with a new decisions-log entry citing the user's directive 2026-05-08. | `phase_04/02_decisions_log.md`. |
| **WARNING** | `_sqlite_engine_factory` is hard-coded into `tests/unit/database/lifecycle/test_lifecycle.py` line 16. The DatabaseLifecycle test never exercises a real PostgreSQL Engine factory. | Same file. |
| **WARNING** | `0001_initial.py` migration calls `metadata.create_all(bind)` instead of explicit `op.create_table(...)` calls. This works but is non-canonical Alembic pattern; future migrations need explicit DDL ops, not metadata.create_all. | `migrations/versions/0001_initial.py` line 51. |
| **WARNING** | The `audit/audit_transaction.py` `with_audit` helper opens a separate transaction via `history_repo.append()` (which itself calls `self._engine.begin()`). Per Blueprint §9.1, the audit row must be in **the same transaction** as the business operation. On PostgreSQL with proper nesting this still atomically commits, but the current `with_audit` does NOT pass the active connection through to history_repo — they are independently-begun engine.begin() blocks. The atomicity claim is stronger than what the code actually delivers. | `audit_transaction.py` lines 67-79 + `repositories/history_repository.py` line 71 (`with self._engine.begin() as conn:`). |
| **INFO** | Phase 4 D-11 (canonical schema baseline, no SQLite history replay) is correct per Q-01. ✅ | `phase_04/02_decisions_log.md` D-11. |
| **INFO** | Phase 4 D-08 (explicit AuditContext fail-close) implementation is correct: `audit_payload_builder._validate_audit_context` raises `MissingAuditContextError` on empty actor. ✅ | `audit/audit_payload_builder.py`. |

### Verdict
🔴 **NOT ACCEPTED — BLOCKERS PRESENT**.

Phase 4 has multiple BLOCKER findings that all share a single root cause:
**Phase 4 D-04 (SQLite-as-test-dialect) is invalid per the user's 2026-05-08 directive and per Blueprint §15.2 + §16.1.**

Until Phase 4 is re-verified against a real PostgreSQL test instance, the layer cannot be considered accepted. The implementation is mostly correct in shape, but the verification is invalid because the test surface (SQLite) does not preserve PostgreSQL production semantics.

See `06_required_fixes_before_next_phase.md` for the actionable remediation plan.

---

> **التاريخ**: 2026-05-08.
