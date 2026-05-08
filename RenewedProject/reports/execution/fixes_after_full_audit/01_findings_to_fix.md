# Findings To Fix (catalog)

> Verbatim from `reports/execution/full_audit_after_phase_04/05_findings_and_risks.md`.
> One table per severity. Every row carries an ID that the fix plan + applied
> reports reference.

---

## 🔴 BLOCKER (5)

| ID | Title | Phase | Source-of-truth |
|----|-------|-------|-----------------|
| **B-01** | Phase 4 D-04 (SQLite-as-test-dialect) violates Blueprint §15.2 + §16.1 step 1 + user directive 2026-05-08. | 4 | Blueprint lines 1318/1328/1346/1421/1475 + user directive. |
| **B-02** | All 87 Phase 4 tests run on SQLite only; PostgreSQL container has never been started. | 4 | `tests/unit/database/conftest.py:71` + audit `docker compose ps` failed. |
| **B-03** | `cases.user_fields` uses SQLAlchemy `JSON` instead of `JSONB`; `jsonb_typeof` CHECK gated behind a `dialect='postgresql'` DDL event listener (SQLite tests bypass it). | 4 | Blueprint §10.1 line 826 (`JSONB`); §10.4 line 860 (CHECK as plain table-level constraint). |
| **B-04** | `PortableBigInteger = BigInteger().with_variant(Integer(), 'sqlite')` downgrades primary key types to support SQLite autoincrement. Used in 6 of 6 tables. | 4 | Blueprint mandates `BIGSERIAL` PRIMARY KEY (PostgreSQL native). |
| **B-05** | Production code branches on `dialect_name == 'sqlite'` in `engine/transaction_context.py`, `repositories/settings_storage_repository.py`, and `repositories/search_repository.py`. | 4 | User directive: «لا تعدّل الكود لإرضاء SQLite إذا كان PostgreSQL هو الهدف». |

---

## 🟠 REQUIRED FIX (5)

| ID | Title | Phase | Source-of-truth |
|----|-------|-------|-----------------|
| **R-01** | `with_audit` accepts `transaction: TransactionContext` parameter but never uses it; `history_repo.append()` opens its own `engine.begin()` block. On PostgreSQL with multiple pool connections, business-write and audit-row land in DIFFERENT transactions, breaking BUG-02 / BUG-03 atomicity that Phase 4 D-09 claims. | 4 | Blueprint §9.1 + §9.2; Architecture §5 row 17. |
| **R-02** | `tests/unit/database/repositories/test_occ_property.py::test_generation_strictly_increases_property` fails reproducibly (Hypothesis cached falsifying example). Test design shares the function-scoped fixture across Hypothesis samples → UNIQUE partial index trips on duplicate `(scope, field_name)`. | 4 | Hypothesis docs on `function_scoped_fixture`; this audit's pytest run. |
| **R-03** | `docs/database_runbook.md` does NOT document SQLite-forbidden policy. | 4 | User directive 2026-05-08. |
| **R-04** | Phase 4 D-04 + D-12 + D-13 must be REVOKED with new decisions-log entry. The "implicit inference (II-PH4-01)" violated Tier 1 governance. | 4 | User directive 2026-05-08; Tier 1 governance rule. |
| **R-05** | `0001_initial.py` migration uses `metadata.create_all(bind)` instead of explicit `op.create_table(...)` calls. Non-canonical Alembic; prevents proper downgrade. | 4 | A5 baseline + Blueprint §13. Alembic best practice. |

---

## 🟡 WARNING (8)

| ID | Title | Phase | Source-of-truth |
|----|-------|-------|-----------------|
| **W-01** | `docker-compose.test.yml` line 17: `version: '3.8'` is obsolete in Docker Compose v2 — emits warning. | 0 | Docker Compose v2 docs. |
| **W-02** | `roadmap/phases/phase_01_cross_cutting_primitives.md` lines 44-45 still list `cancellation/` + `progress/` directories that don't exist (Blueprint §5.1 merged them into `threading/`). | 1 | `02_database/...` (wrong) — actually `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §5.1`. |
| **W-03** | Phase 2 tests have ~60 mypy errors that are documented-as-passed because Phase 2's mypy gate was `mypy src/` only (not `src + tests`). | 2 | `phase_02/99_completion.md §4.3`. |
| **W-04** | `ruff format --check` fails on 2 files: `src/configuration/secrets/dpapi_backend.py` + `src/shared_primitives/events/event_bus.py`. | 1, 2 | This audit's `ruff format --check` run. |
| **W-05** | Phase 3 + Phase 4 99_completion.md omitted the `pre-commit run --all-files` block that Phase 0/1/2 included. | 3, 4 | Comparison of completion reports. |
| **W-06** | `AuditFailureLatch` resets the consecutive-failures counter on threshold trip; Blueprint §9.4 wording «The latch prevents duplicate alert events» is ambiguous; current behavior may over-publish on sustained outages. | 4 | Blueprint §9.4. |
| **W-07** | `tests/unit/database/lifecycle/test_lifecycle.py:_sqlite_engine_factory` is hard-coded; DatabaseLifecycle test never exercises a real PostgreSQL Engine factory. | 4 | Blueprint §6.3. |
| **W-08** | `phase_04_database.md §6.4` says "core packages target ≥ 90% line + 100% branch on invariants" — branch coverage is not measured by the project; doc drift. | 4 | Phase 4 spec vs reality. |

---

## 🔵 INFO (4)

| ID | Title | Action |
|----|-------|--------|
| **I-01** | Docker daemon never run in this project lifetime. | Will surface during fix verification — start Docker. |
| **I-02** | Phase 4 D-11 (canonical schema baseline; no SQLite history replay per Q-01) is correct. | Keep as-is. |
| **I-03** | Phase 4 D-08 (explicit AuditContext fail-close) implementation is correct. | Keep as-is. |
| **I-04** | DIAG-HTTPS CI removal-gate config "to be added when Communication Phase 7 wires call sites" — open follow-up but documented. | Defer to Phase 7. |

---

> **التاريخ**: 2026-05-08.
> **مَجموع**: 5 BLOCKER + 5 REQUIRED FIX + 8 WARNING + 4 INFO.
