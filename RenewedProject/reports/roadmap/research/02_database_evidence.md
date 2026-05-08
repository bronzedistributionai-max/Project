# 02 — Database Evidence

## المصدر

`layers/02_database/future/01_database_implementation_blueprint.md` — **§16 Build Sequencing** (lines 1342-1381).

## §16.1 Order — 11 Steps (verbatim)

| Step | Component | Source line |
|------|-----------|-------------|
| 1 | PostgreSQL test harness (CI + local) | 1346 |
| 2 | Connection / transaction foundation (pool، transaction context manager، **Configuration injection**) | 1347 |
| 3 | Schema baseline (canonical PostgreSQL schema، Alembic initial revision) | 1348 |
| 4 | Repository contracts (interfaces / abstract base classes per Repository) | 1349 |
| 5 | Audit transaction contract (`with_audit` boundary) | 1350 |
| 6 | Repository implementations (CaseRepository، StatusRepository، etc.) | 1351 |
| 7 | Dynamic fields (JSONB + column_meta + generated columns + tests) | 1352 |
| 8 | Search (pg_trgm setup + indexes + tests) | 1353 |
| 9 | Migration dry-run (SQLite → PostgreSQL on staging) | 1354 |
| 10 | Integration tests (full coverage of architecture §13 + this §15) | 1355 |
| 11 | Cutover readiness review (checklist + acceptance gates) | 1356 |

## §16.2 Why this Order (verbatim summary)

| Step | Depends on | Must be proven before next |
|------|-----------|--------------------------------|
| 1 | None | CI runs PostgreSQL container |
| 2 | 1 | Connection pool + Configuration injection test pass |
| 3 | 2 | Alembic migrations run cleanly on empty DB |
| 4 | 3 | Repository ABC defines all required methods |
| 5 | 4 | Audit-with-operation rollback test passes |
| 6 | 5 | Repository CRUD + OCC + soft delete tests pass |
| 7 | 6 | JSONB validation + generation guard tests pass |
| 8 | 7 | Search latency + Arabic/English tests pass |
| 9 | 8 | Staging migration row counts + checksums match |
| 10 | 9 | All architecture §13 acceptance criteria pass |
| 11 | 10 | Documented runbook + ops handoff |

## §16.3 What must NOT happen out of order (verbatim)

- ❌ Repository implementation before contract tests written.
- ❌ Migration dry-run before integration tests pass.
- ❌ Cutover before staging migration verified.
- ❌ Search index creation before schema baseline.
- ❌ Dynamic fields before audit-with-operation contract.

## Critical Dependency

Step 2: «Connection / transaction foundation (... **Configuration injection**)» — **يُؤَكِّد** أن **Configuration يَجِب أن يَكون قَبل Database**.

## استخلاص للـ Roadmap

- **Phase 4 = Database** (steps 1-11).
- **Phase 4 يَعتَمِد على Phase 2 (Configuration)** — مَدعوم صَراحَةً بـ §16.1 step 2.
- **Phase 4 يَعتَمِد على Phase 1 (Cross-Cutting)** — Database publishes events via injected `EventPublisher` (per `00_database_future_architecture.md §4.2`).
- **Phase 4 لا يَعتَمِد على Phase 3 (Logging)** — Database لا يَستورد Logging (per `00_database_future_architecture.md §4.2 line 120`).
- **Step 9 (Migration dry-run)** — N/A في rewrite-from-scratch لو لا data legacy. لو data legacy موجودة → step 9 يَنتَقِل إلى Phase 10 (per II-10 / Q-01).

## القَرارات المَدعومَة بهذا الـ Evidence

1. **Phase 4 ordering**: Cross-Cutting (Phase 1) + Configuration (Phase 2) قَبل Database.
2. **Repository contracts قبل implementations** (step 4 → step 6).
3. **Audit-with-operation قبل dynamic fields** (§16.3 forbidden).
4. **Phase 4 لا يَعتَمِد على Phase 3** (per II-05).
5. **Step 9 conditional on Q-01**.

## تاريخ القراءَة

2026-05-07 — Read lines 1342-1381 (verbatim) + §17 Forbidden Patterns + `00_database_future_architecture.md §4.2 line 120`.
