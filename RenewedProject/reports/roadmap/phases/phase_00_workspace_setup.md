# Phase 0 — Workspace Setup

> implicit (II-03) — workspace + Python + git + tooling + CI baseline + Cross-Cutting §25.2 step 0.

---

## 1. Goal

إنشاء workspace قابل للبَدء فيه coding Phase 1. لا code production في هذا الـ phase — بِنيَة + tooling + CI فقط.

---

## 2. Source Citation

- **Implicit**: `research/11_implicit_inferences.md II-03` (Workspace Setup ليس مَذكوراً في blueprints لكن لازم).
- **Cross-Cutting Step 0**: `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md:3542`: «| 0 | Static check baseline in WARNING mode (existing forbidden patterns) | none | NO |».
- **Baseline references**: `decisions/baseline/A1-J25` (25 baseline files).
- **Manifest closures**: `decisions/manifest_closures/01-04` (4 closures).
- **Legacy code policy**: `policies/01_legacy_code_policy.md`.

---

## 3. Coding-Time Dependencies

none — هذا Phase 0.

**Source**: implicit II-03.

---

## 4. Deliverables

| File / Directory | Purpose | Source |
|------------------|---------|--------|
| `RenewedProject/pyproject.toml` | dependencies + tooling config | per `decisions/baseline/A1-J25` pins |
| `RenewedProject/.gitignore` | git ignore (Python + IDE + build) | implicit |
| `RenewedProject/.pre-commit-config.yaml` | pre-commit hooks config | per `decisions/baseline/I24_pre_commit.md` |
| `RenewedProject/src/` | empty package skeleton | implicit |
| `RenewedProject/tests/` | empty test suite skeleton | per `decisions/baseline/I20_pytest.md` |
| `RenewedProject/tests/_strategies/` | Hypothesis strategies (empty) | per `decisions/baseline/I21_hypothesis.md` line 51 |
| `RenewedProject/.github/workflows/ci.yml` (أَو equivalent) | CI workflow | implicit + `decisions/baseline/I24_pre_commit.md` |
| `RenewedProject/README.md` | project overview + ops instructions | implicit |
| `docker-compose.test.yml` (أَو equivalent) | PostgreSQL 16 test harness | per R-01 mitigation + `02_database/future/01_*.md §16.1 step 1` |

> **مَلاحَظَة على git**: قَرار initial git init أَو merge مع existing repo = `decisions/implementation_details/`.

---

## 5. Steps

### Step 0.1 — Create `pyproject.toml` with all 25 baseline pins

**Source**: `decisions/baseline/A1_python.md` through `J25_psycopg_pool.md`.

**Content**:
- `[project]` with `requires-python = ">=3.13,<3.14"` (per A1).
- `[project.dependencies]` with all baseline pins (A3-A5, B6-B7, C8-C11, D12, E13, F14-F16, G17, H19 stdlib).
- `[project.optional-dependencies] dev = [...]` for I20-I24 + G18 (pandas optional).
- `[tool.ruff]` config per `decisions/baseline/I22_ruff.md`.
- `[tool.mypy]` config per `decisions/baseline/I23_mypy.md`.
- `[tool.pytest.ini_options]` config per `decisions/baseline/I20_pytest.md`.
- `[tool.hypothesis]` config per `decisions/baseline/I21_hypothesis.md`.

**Proven**: `pip install -e .[dev]` succeeds. `python -c "import sqlalchemy, pydantic, fastapi"` works.

### Step 0.2 — git init + .gitignore

**Source**: implicit (standard practice).

**Content**: standard Python .gitignore (`__pycache__/`, `*.pyc`, `.venv/`, `dist/`, `build/`, `.coverage`, `*.egg-info/`).

**Proven**: `git status` clean على empty src/.

### Step 0.3 — pre-commit config + install

**Source**: `decisions/baseline/I24_pre_commit.md`.

**Content** (`.pre-commit-config.yaml`):
- ruff + ruff-format hooks.
- mypy hook (core packages — to be expanded في Phase 1+).
- standard hooks: check-yaml, check-added-large-files, check-merge-conflict, detect-private-key, end-of-file-fixer, trailing-whitespace.

**Proven**: `pre-commit install` succeeds. `pre-commit run --all-files` passes (empty src/).

### Step 0.4 — Cross-Cutting §25.2 Step 0: Static check baseline in WARNING mode

**Source**: `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §23` (forbidden patterns) + `§25.2 step 0` (line 3542).

**Content**: ruff custom rules + import-linter config:
- Forbidden patterns from baseline files (A3 psycopg2, A4 SQLAlchemy ORM, E13 PyQt6 in non-UI, etc.).
- All rules **WARNING mode** initially (per `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §23`).

**Proven**: `ruff check src/` runs (no errors on empty src/).

### Step 0.5 — PostgreSQL 16 test harness

**Source**:
- `02_database/future/01_database_implementation_blueprint.md §16.1 step 1`: «PostgreSQL test harness (CI + local)».
- `decisions/baseline/A2_postgresql.md`.

**Content**:
- `docker-compose.test.yml` with `postgres:16-alpine` (per A2).
- Local dev integration test harness (with `pg_trgm` extension pre-installed per `02_database/future/00_*.md §9`).
- Bootstrap script for test DB.

**Proven**: `docker compose -f docker-compose.test.yml up -d` succeeds. `psql` connection test passes.

### Step 0.6 — CI workflow skeleton

**Source**: implicit + `decisions/baseline/I24_pre_commit.md`.

**Content**: GitHub Actions (أَو equivalent) workflow:
- `python 3.13` setup.
- `pip install -e .[dev]`.
- `pre-commit run --all-files`.
- `pytest` (empty pass).
- `mypy src/` (empty pass).

**Proven**: CI runs green على empty src/ + tests/.

### Step 0.7 — Empty package skeleton

**Source**: implicit.

**Content**:
```
src/
├── shared_primitives/__init__.py
├── configuration/__init__.py
├── logging_diagnostics/__init__.py
├── database/__init__.py
├── business_logic/__init__.py
├── services/__init__.py
├── communication/__init__.py
├── ui/__init__.py
└── lifecycle/__init__.py
tests/
├── __init__.py
└── _strategies/__init__.py
```

> **CRITICAL**: لا code في الـ `__init__.py` files — empty stubs only.

**Proven**: `python -c "import shared_primitives; import configuration; ..."` succeeds.

### Step 0.8 — README + operational docs skeleton

**Source**: implicit.

**Content**:
- README.md with project overview + setup instructions.
- `docs/` skeleton للـ runbook + ops handoff (per `02_database/future/01_*.md §16.1 step 11`).

---

## 6. Acceptance Criteria

- [ ] `pyproject.toml` with all 25 baseline pins valid + tested.
- [ ] `pip install -e .[dev]` succeeds في clean venv.
- [ ] `python --version` returns `3.13.x`.
- [ ] `git init` done + `.gitignore` valid.
- [ ] `pre-commit install` + `pre-commit run --all-files` passes on empty src/.
- [ ] `ruff check src/ tests/` returns 0 errors.
- [ ] `mypy src/` returns 0 errors (empty).
- [ ] `pytest` runs (0 tests، 0 failures).
- [ ] `docker compose -f docker-compose.test.yml up -d` starts PostgreSQL 16.
- [ ] CI workflow runs green.
- [ ] Empty package skeleton importable.
- [ ] README.md + docs/ skeleton present.

**Source**: implicit (standard workspace acceptance) + `decisions/baseline/A1_python.md` line 35 (CI matrix) + `decisions/baseline/A2_postgresql.md` line 31 (CI dev environment).

---

## 7. Tripwires

| Tripwire | Mitigation in Phase 0 |
|----------|------------------------|
| **TW-07** (`cross_reference_audit.md` filesystem path mismatch) | Phase 0 يَرفع finding في `decisions/new_findings/` للمستخدم: قَرار حَول move file أَو update Manifest §15. **لا fix في Phase 0** — قَرار user. |
| **TW-08** (Manifest §7.1/§7.3 open choices) | Phase 0 يُؤَكِّد الـ 25 baseline + 4 manifest_closures موجودة + readable. |

**Source**: `04_carry_forward_tripwires.md TW-07 + TW-08`.

---

## 8. Risks

| Risk | Mitigation in Phase 0 |
|------|------------------------|
| **R-01** (PostgreSQL stack drift) | Step 0.5 يُنشِئ test harness قبل Phase 4. |
| **R-12** (dependency upgrade breakage) | Step 0.1 يَستَخدِم exact pins من baseline. lockfile قَرار في `decisions/implementation_details/`. |

**Source**: `05_risk_register.md R-01 + R-12`.

---

## 9. Static Checks / CI

### 9.1 WARNING Mode Rules (Phase 0)

كل ruff custom rule يَبدأ بـ WARNING. Rules:
- Forbidden imports per baseline files (A3, A4, B6, E13, etc.).
- Module-level globals warnings (per `00_FUTURE_ARCHITECTURE_RULES.md §7.1`).
- Comment-only invariants warnings (per `00_FUTURE_ARCHITECTURE_RULES.md §7.2`).

### 9.2 ERROR Mode Promotion

WARNING → ERROR promotion يَتِم في **Phase الـ relevant** (per Cross-Cutting Blueprint §25.2 step 29).

---

## 10. Phase Completion Gate

كل ما يَلي passing قَبل بَدء Phase 1:

- [ ] §6 Acceptance Criteria كلها ✅.
- [ ] Universal Quality Gates §1.1-1.9 (per `06_acceptance_gates.md`).
- [ ] phase report مَكتوب في `reports/execution/phase_00_workspace_setup_completion.md` (per template).
- [ ] لو `Code/` لُمِسَ → finding في `decisions/new_findings/` (لا يَجب أَن يَحدُث).
- [ ] Q-01 + Q-02 من `01_master_roadmap.md §11` answered (preferable قبل Phase 1، لكن Phase 0 لا يُحْجَب على Q-01 لأن Phase 10 only).

---

> **التاريخ**: 2026-05-07.
> **الحالة**: Phase 0 spec مَكتوبَة. **في انتظار بَدء التَنفيذ بَعد user approval لِـ Q-02**.
