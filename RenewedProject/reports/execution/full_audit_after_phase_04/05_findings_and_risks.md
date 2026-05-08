# Findings and Risks (consolidated)

> Aggregates every finding from `02_phase_by_phase_audit.md` +
> `03_cross_phase_consistency.md` + `04_quality_gates_verification.md`,
> classified by severity.

---

## 🔴 BLOCKERS (5)

| ID | Finding | Phase | Evidence |
|----|---------|-------|----------|
| **B-01** | **Phase 4 D-04 (SQLite-as-test-dialect) violates Blueprint §15.2 + §16.1 step 1**. The Blueprint mandates "PostgreSQL test instance per CI run (Docker container or pg_tmp)" + Step 1 "PostgreSQL test harness (CI + local)" + Architecture §13 acceptance gates measured against PostgreSQL. D-04 is an "implicit inference (II-PH4-01)" that cannot override Blueprint per Tier 1 governance. The user has now explicitly rejected this inference: «SQLite is NOT a source of truth». | 4 | Blueprint lines 1318, 1328, 1346, 1421, 1475; `phase_04/02_decisions_log.md` D-04 lines 40-56. |
| **B-02** | **All 87 Phase 4 tests run on SQLite only**. Docker daemon was never started; the PostgreSQL container has never been launched. Phase 4 acceptance gates (OCC, soft delete, tombstone exclusion, audit-with-operation, generation guard, JSONB structural CHECK, pg_trgm, advisory locks, SERIALIZABLE) cannot be considered verified. | 4 | `tests/unit/database/conftest.py:71` (`create_engine('sqlite:///:memory:')`); `docker compose ps` failed. |
| **B-03** | **`cases.user_fields` uses SQLAlchemy `JSON` instead of `JSONB`**. Blueprint §10.1 line 826 mandates `JSONB`. The `jsonb_typeof` CHECK constraint is gated behind a `dialect='postgresql'` DDL event listener — SQLite tests do not enforce it. Production semantics (binary indexable JSONB vs text JSON) differ. | 4 | `src/database/schema/tables/cases.py:32, 59` vs Blueprint line 826. |
| **B-04** | **`PortableBigInteger = BigInteger().with_variant(Integer(), 'sqlite')`** is a SQLite portability hack. Blueprint mandates `BIGSERIAL` PRIMARY KEY (PostgreSQL native). Used in 6 of 6 tables. Removes the hack → all tables collapse to plain `BigInteger`. | 4 | `src/database/schema/metadata.py:39-40`; consumed in every `tables/*.py`. |
| **B-05** | **Production code branches on `dialect_name == 'sqlite'`** (engine.transaction_context._effective_isolation_for_dialect; settings_storage_repository UPSERT branching; search_repository LIKE fallback). Couples production code to SQLite to satisfy tests, violates the user's directive «لا تعدّل الكود لإرضاء SQLite إذا كان PostgreSQL هو الهدف». | 4 | `engine/transaction_context.py:152-176`; `repositories/settings_storage_repository.py:60-94`; `repositories/search_repository.py` (whole file is dialect-aware). |

---

## 🟠 REQUIRED FIXES (5)

| ID | Finding | Phase | Evidence |
|----|---------|-------|----------|
| **R-01** | **`with_audit` does NOT pass the active connection to `history_repo.append`** — `history_repo.append()` opens its own `engine.begin()` block. On PostgreSQL with multiple pool connections this means business-write and audit-row are in DIFFERENT transactions, breaking the BUG-02 / BUG-03 atomicity guarantee that Phase 4 D-09 claims. | 4 | `audit/audit_transaction.py:65-92` accepts `transaction: TransactionContext` but never uses it; `repositories/history_repository.py:74` always opens a fresh `with self._engine.begin() as conn:`. |
| **R-02** | **`test_generation_strictly_increases_property` fails post-phase-closure**. Hypothesis cached a falsifying example. Test design is non-deterministic: the function-scoped fixture is shared across samples within a single test invocation; UNIQUE partial index on (scope, field_name) trips on duplicate samples. | 4 | This audit's pytest run; Hypothesis cache in `.hypothesis/`. |
| **R-03** | **`docs/database_runbook.md` doesn't document the SQLite-forbidden policy**. Per the user's 2026-05-08 directive, the runbook should explicitly state that SQLite is NEVER an acceptance harness for the Database layer. | 4 | `docs/database_runbook.md` lines 1-15. |
| **R-04** | **Phase 4 D-04, D-12, D-13 must be revoked** with a new decisions-log entry citing the user's 2026-05-08 directive. The "implicit inference (II-PH4-01)" was invalid governance per Tier 1 rules; Blueprint mandates win. | 4 | `phase_04/02_decisions_log.md`. |
| **R-05** | **Alembic `0001_initial.py` uses `metadata.create_all(bind)` instead of explicit `op.create_table(...)` calls**. This works for the initial baseline but is not canonical Alembic and prevents proper downgrade path. Future migrations must be explicit DDL. | 4 | `migrations/versions/0001_initial.py:51`. |

---

## 🟡 WARNINGS (8)

| ID | Finding | Phase | Evidence |
|----|---------|-------|----------|
| **W-01** | `docker-compose.test.yml` line 17: `version: '3.8'` is obsolete in Docker Compose v2 — emits warning at runtime. Cosmetic. | 0 | `docker compose ps` output. |
| **W-02** | `roadmap/phases/phase_01_cross_cutting_primitives.md` lines 44-45 still list `cancellation/` + `progress/` directories that don't exist. Phase 1 §3.1 acknowledged this but never fixed. Documentation drift. | 1 | Roadmap file. |
| **W-03** | **Phase 2 tests have 60+ accumulated mypy errors** that are documented-as-passed because Phase 2's mypy gate scope was `mypy src/` only (not `src + tests`). Pre-commit also targets `src/` only. Debt will compound as more tests accumulate. | 2 | `mypy src tests` in this audit; `phase_02/99_completion.md §4.3`. |
| **W-04** | **`ruff format --check`** fails on 2 files (`src/configuration/secrets/dpapi_backend.py` + `src/shared_primitives/events/event_bus.py`). Likely older ruff version at phase closure. Auto-fixable. | 1, 2 | This audit's `ruff format --check`. |
| **W-05** | **Phase 3 + Phase 4 99_completion.md omitted the `pre-commit run --all-files` block** that Phase 0/1/2 closures included. Gate-discipline drift. | 3, 4 | Comparison of completion reports. |
| **W-06** | **AuditFailureLatch resets the counter on threshold trip**. Blueprint §9.4 wording «The latch prevents duplicate alert events» is ambiguous; current behavior re-trips on every N consecutive failures. May over-publish during sustained outages. | 4 | `audit/audit_failure_latch.py:71-86`. |
| **W-07** | **`_sqlite_engine_factory` is hard-coded into `tests/unit/database/lifecycle/test_lifecycle.py:16`**. The DatabaseLifecycle test never exercises a real PostgreSQL Engine factory. | 4 | `tests/unit/database/lifecycle/test_lifecycle.py:16`. |
| **W-08** | `phase_04_database.md §6.4` claims "core packages target ≥ 90% line + 100% branch on invariants" — the project does not measure branch coverage; the 87 tests are unit, not coverage-targeted. Documentation drift. | 4 | `roadmap/phases/phase_04_database.md`. |

---

## 🔵 INFO (4)

| ID | Finding | Phase | Notes |
|----|---------|-------|-------|
| **I-01** | Docker daemon never run in this project. PostgreSQL container has zero startup history. | 0, 4 | `docker compose ps` failed. |
| **I-02** | Phase 4 D-11 (canonical schema baseline, no SQLite history replay) is correct per Q-01 closure. ✅ | 4 | — |
| **I-03** | Phase 4 D-08 (explicit AuditContext fail-close) implementation is correct. ✅ | 4 | — |
| **I-04** | DIAG-HTTPS CI removal-gate config is "to be added in Phase 0 amendment when Communication Phase 7 wires actual call sites" — open follow-up but documented. | 3 | `phase_03/99_completion.md §6 line 115`. |

---

## ✅ PASS (representative confirmations)

- Phase 0 baseline pins: 25/25 baseline files match `pyproject.toml`. ✅
- Phase 1: 92 EventNames + 16 FailureCategory members + zero forbidden imports. ✅
- Phase 2: 22 typed errors + Batch 7 IdentityContext + canonical AuditContext.from_identity. ✅
- Phase 3: 13 sub-packages + 6-layer Redactor + SentryAdapter lazy init + before_send mandatory + zero direct DB/Communication imports. ✅
- RCG-003 / F-012 (canonical post-commit hook name): satisfied across Phase 1/4. ✅
- RCG-003 / F-013 (no ContextVar in Database): satisfied; AuditContext flows via explicit parameter. ✅
- TW-10 (event-name constants): only `event_names.py` has raw event-name strings. ✅
- 549 of 550 tests pass. Only the Hypothesis non-determinism issue (R-02) failing. ✅ (mostly)

---

## Risk register (post-audit)

| Risk | Likelihood | Impact | Mitigation |
|------|-----------|--------|-----------|
| Phase 4 PG-only re-verification reveals semantic differences (e.g., MVCC vs SQLite serialized writes catching new bugs) | HIGH | HIGH | Re-run all 87 tests + 3 Hypothesis property tests against PG container; expect new failures. |
| `with_audit` atomicity bug (R-01) leaks audit row out of business transaction on PG with concurrent writers | MEDIUM | HIGH | Pass `transaction.connection` to `history_repo.append(payload, *, connection=...)`; refactor signature. |
| `metadata.create_all` vs Alembic op.create_table divergence (R-05) blocks future schema changes | MEDIUM | MEDIUM | Rewrite `0001_initial.py` with explicit op.create_table calls; verify `alembic downgrade base && upgrade head` round-trip. |
| Phase 4 PortableBigInteger removal (B-04) requires migration of test fixtures | LOW | LOW | Replace `PortableBigInteger` with plain `BigInteger`; tests on PG will Just Work; SQLite tests will be removed entirely. |
| Cumulative mypy debt on tests/ (W-03) hides real type bugs | LOW | LOW | Optional fix; project's mypy gate is documented as src/ only. Defer or expand scope explicitly. |

---

> **التاريخ**: 2026-05-08.
> **مَجموع**: 5 BLOCKER + 5 REQUIRED FIX + 8 WARNING + 4 INFO + (many) PASS.
