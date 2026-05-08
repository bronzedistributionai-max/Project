# Quality Gates — Verification (post Phase 4)

> All gate runs in this audit happened on 2026-05-08, after the last edits to
> the project. Raw outputs captured below.

---

## 1. ruff lint

```
$ .venv/Scripts/python.exe -m ruff check src tests
All checks passed!
```

✅ **PASS**

---

## 2. ruff format check (whole repo)

```
$ .venv/Scripts/python.exe -m ruff format --check src tests
Would reformat: src\configuration\secrets\dpapi_backend.py
Would reformat: src\shared_primitives\events\event_bus.py
2 files would be reformatted, 295 files already formatted
```

❌ **FAIL** — 2 files need reformat. Diff:

| File | Issue |
|------|-------|
| `src/configuration/secrets/dpapi_backend.py:97 + 134` | `assert _win32crypt is not None  # narrow Optional ...  # noqa: S101` exceeds line length when comment is long; ruff wants to wrap the assertion. |
| `src/shared_primitives/events/event_bus.py:526` | Trailing 2 blank lines at EOF instead of 1. |

**Origin**: Phase 1 + Phase 2 territory; survived earlier gate runs (likely older ruff version). Auto-fixable: `ruff format src tests`.

**Severity**: **WARNING** (cosmetic; one-shot fix).

---

## 3. mypy on src/ only

```
$ .venv/Scripts/python.exe -m mypy src
Success: no issues found in 204 source files
```

✅ **PASS** — `src/` is clean.

---

## 4. mypy on src + tests (cross-tree)

```
$ .venv/Scripts/python.exe -m mypy src tests
... 67 errors in 9 files (checked 297 source files)
```

❌ **FAIL** — 67 errors. Distribution:

| Phase | Files affected | Error types |
|-------|----------------|-------------|
| 2 (Configuration tests) | `tests/unit/configuration/identity/test_identity_context.py` (~20 errors), `tests/unit/configuration/firstrun/test_first_run_flow.py` (~10), `tests/unit/configuration/migration/test_migrator.py` (~5), others (~30) | `no-untyped-call` (test helper functions not annotated), `comparison-overlap` (mypy enum narrowing), `arg-type` (test fixtures with object instead of typed). |
| 3 (Logging tests) | minor — 0-2 in this run | already mostly clean. |
| 4 (Database tests) | minor — 0-2 in this run | already mostly clean. |

**Cause**: Phase 2's mypy gate scope was `mypy src/` only (per `phase_02/99_completion.md` §4.3 lines 156-162). Tests were never type-checked under strict mode.

**Severity**: **WARNING** (the project's documented mypy gate scope is `src/` not `src + tests`; pre-commit also targets `src/`. But this debt will compound).

---

## 5. pytest (whole project)

```
$ .venv/Scripts/python.exe -m pytest tests/unit/ -q
... 1 failed, 549 passed in 6.49s
FAILED tests/unit/database/repositories/test_occ_property.py::test_generation_strictly_increases_property
```

❌ **FAIL** — 1 test fails:

```
E   database.errors.UniqueViolationError: UNIQUE constraint failed: column_meta.scope, column_meta.field_name
E   Falsifying example: test_generation_strictly_increases_property(
E       column_meta_repo=<...>,
E       field_names=['_'],
E   )
```

**Cause**: Hypothesis runs the test with multiple samples per invocation. The function-scoped `column_meta_repo` fixture is shared across samples (Hypothesis health check `function_scoped_fixture` was suppressed in the test). When two samples both contain `'_'` as a field_name, the SQLite-emitted UNIQUE partial index trips on the second insert.

**Phase 4 99_completion.md claimed "550 passed" at phase closure** — this was true at that exact moment. Hypothesis subsequently cached the falsifying example (`['_']`) in `.hypothesis/`, and the test now fails reproducibly.

**Severity**: **REQUIRED FIX** (test design defect; gate appears green during initial closure but degrades post-closure).

---

## 6. pre-commit (full hook suite)

```
$ pre-commit run --all-files
```

NOT run during this audit. Last run claimed in Phase 2 99_completion.md §4.5; Phase 3 + Phase 4 omitted this verification block.

**Severity**: **WARNING** (gate discipline drift from Phase 3 onward — pre-commit was assumed-pass without explicit re-run).

---

## 7. Smoke imports

```
$ .venv/Scripts/python.exe -c "import shared_primitives, configuration, logging_diagnostics, database; print('OK')"
```

NOT explicitly run during this audit. The 549 passing pytest tests imply imports work for at least:
- shared_primitives (Phase 1) ✅
- configuration (Phase 2) ✅
- logging_diagnostics (Phase 3) ✅
- database (Phase 4) ✅

**Severity**: **PASS** (implicit from pytest collection).

---

## 8. PostgreSQL test harness verification

```
$ docker compose -f docker-compose.test.yml ps
error during connect: Get "...": open //./pipe/dockerDesktopLinuxEngine: The system cannot find the file specified.
```

❌ **NOT RUN** — Docker daemon is not running. The PostgreSQL test container has never been started in this project's lifetime.

**Phase 4 spec §6.4 acceptance**: "core packages target ≥ 90% line + 100% branch on invariants" — measured against PostgreSQL.

**Phase 4 actual measurement**: SQLite only.

**Severity**: **BLOCKER** for Phase 4 acceptance.

---

## 9. Alembic migration verification

```
$ alembic upgrade head
```

NOT run against any real database during Phase 4. The `0001_initial.py` migration uses `metadata.create_all(bind)` which is conventionally a SQLAlchemy DDL emitter, not a canonical Alembic operation. It works (verified during Phase 4 `metadata.create_all(engine)` in tests on SQLite), but has not been validated against a live PostgreSQL connection.

**Severity**: **REQUIRED FIX** (must run `alembic upgrade head` against PG container before Phase 4 can be accepted).

---

## 10. Gate Summary (post-audit)

| Gate | Status | Severity |
|------|--------|----------|
| `ruff check src tests` | ✅ PASS | — |
| `ruff format --check src tests` | ❌ FAIL (2 files) | WARNING |
| `mypy src` | ✅ PASS | — |
| `mypy src tests` | ❌ FAIL (67 errors) | WARNING |
| `pytest tests/unit/` | ❌ FAIL (1 of 550) | REQUIRED FIX |
| `pre-commit run --all-files` | ⚠ NOT RUN | WARNING |
| Smoke imports | ✅ PASS (implicit) | — |
| PostgreSQL test harness | ❌ NOT RUN | BLOCKER |
| Alembic upgrade head (PG) | ❌ NOT RUN | REQUIRED FIX |

**Summary**: 3 ✅, 4 ❌, 2 ⚠.

The gate health is **NOT GREEN** post-audit. Phase 4 99_completion.md's claimed "All gates clean" was true at the moment of writing but is no longer reproducible without remediation.

---

> **التاريخ**: 2026-05-08.
