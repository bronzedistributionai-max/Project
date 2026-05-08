# 02 — Decisions Log: Phase 0

> كل قَرار في Phase 0 مَع citation + reasoning. لا قَرار بدون evidence.

---

## D-01: Project Distribution Name = `trademark-monitor`

### القَرار

`pyproject.toml [project] name = "trademark-monitor"`.

### السبب

- Legacy code identifies the app as "TrademarkMonitor" (Code/main.py line 184: `[TrademarkMonitor] app_config.json...`).
- Manifest §7.4 يَذكُر `LOCALAPPDATA/Trademark/logs/` كـ runtime app-data folder (per Batch 19I).
- `RenewedProject/` is a **workspace folder name**، NOT a product name.
- Continuity: distribution name يَتْبَع product identity، ليس workspace.

### Evidence

- `Code/main.py:184` — legacy app print signature.
- `audit/batch_19I_closure.md:74-76` — `LOCALAPPDATA/Trademark/logs/` runtime path preserved.

### البَدائل المرفوضة

| البديل | السبب |
|---------|--------|
| `renewed-project` | folder name only — لا product identity |
| `trademark` | غامض — يَتَعارَض مع legal "trademark" terminology |

### Implicit Inference

**II-PH0-01** — distribution name is implementation_detail. لا blueprint يَفرضه. هذا قَرار سَأُسَجِّله كـ implementation detail.

---

## D-02: Build Backend = `setuptools`

### القَرار

`pyproject.toml [build-system].build-backend = "setuptools.build_meta"` مع `setuptools>=68`.

### السبب

- Setuptools = الأَكثر استِخداماً + توثيقاً.
- لا dependency external في baseline يَفرض backend مُعَيَّن.
- Pydantic + SQLAlchemy + FastAPI all distribute via setuptools — توافُق ecosystem.
- Hatchling alternative أَسرع لكن يَزيد learning curve بدون benefit واضِح هنا.
- Poetry-core يَتَطَلَّب poetry installation — overhead إِضافي.

### Evidence

- لا baseline file يَذكُر backend.
- Setuptools standard per PEP 621.
- Cross-Cutting Blueprint §5.6 يَقول `shared_primitives/` is only new top-level package — لكن لا backend specified.

### Implicit Inference

**II-PH0-02** — build backend choice = implementation detail. سَأُسَجِّله في `decisions/implementation_details/`.

---

## D-03: src-layout (`packages/` تَحت `src/`)

### القَرار

`[tool.setuptools.packages.find] where = ["src"]` — استِخدام src-layout.

### السبب

- المستخدم أَنشَأ `RenewedProject/src/` يَدوياً قبل البَدء — يُؤَكِّد src-layout intent.
- src-layout = best practice لـ Python projects (يَمنَع accidental imports من cwd).
- All blueprints reference paths like `src/shared_primitives/`, `src/configuration/`, إلخ.

### Evidence

- `RenewedProject/src/` exists (verified via `find ... -maxdepth 2`).
- Blueprint Step 1 references implicitly assume src-layout (e.g., `src/shared_primitives/` per Cross-Cutting §5.6).

### Implicit Inference

**II-PH0-03** — src-layout vs flat layout = implementation detail. The folder existence + blueprint path conventions = strong signal for src-layout.

---

## D-04: 10 Top-Level Packages تَحت `src/`

### القَرار

```
src/
├── shared_primitives/       (Cross-Cutting)
├── file_safety/             (Shared Foundation Horizontal — Manifest §4.6)
├── configuration/           (Layer 06)
├── logging_diagnostics/     (Layer 08)
├── database/                (Layer 02)
├── business_logic/          (Layer 03)
├── services/                (Layer 05)
├── communication/           (Layer 04)
├── ui/                      (Layer 01)
└── lifecycle/               (Layer 07)
```

### السبب per Package

| Package | Source citation |
|---------|------------------|
| `shared_primitives/` | `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §5.6` line 672 — "only new top-level package proposed by this blueprint" |
| `file_safety/` | `00_FUTURE_OWNERSHIP_MANIFEST.md §4.6` — Shared Foundation Horizontal، NOT sub-package of shared_primitives (per Cross-Cutting §5.2 line 641: "It lives at `Code/utils/file_safety/` — a distinct Shared Foundation contract package, NOT a sub-package of `shared_primitives/`"). Implementation path في rewrite = `src/file_safety/`. |
| `configuration/` | `06_configuration_and_identity/future/01_*.md §20.1 step 1` line 1996 — implies `configuration/` package |
| `logging_diagnostics/` | `08_logging_and_diagnostics/future/01_*.md §30.2 step 1` line 4420 — "Create `logging_diagnostics/` skeleton" |
| `database/` | `02_database/future/01_*.md §16.1 step 2` line 1347 — Connection foundation implies `database/` package |
| `business_logic/` | `03_business_logic/future/01_*.md §22.1 step 1` line 2185 — "`business_logic/results.py`" |
| `services/` | `05_services_and_jobs/future/01_*.md §28 step 1` line 4090 — "`services/results/service_results.py`" |
| `communication/` | `04_communication/future/01_*.md §28 step 1` line 3931 — "`communication/contracts/*`" |
| `ui/` | `01_ui/future/01_*.md §28.2 step 1` line 4463 — "`ui/contracts/`, `ui/state/`, `ui/actions/`" |
| `lifecycle/` | `07_lifecycle/future/01_*.md §29.2 step 1` line 4039 — "Create `lifecycle/` package skeleton" |

### Implicit Inference

**II-PH0-04** — `file_safety/` location في rewrite = `src/file_safety/` (top-level). Manifest §4.6 يَترُك implementation package open، لكن:
- Cross-Cutting §5.2 صَراحَة يَقول "NOT a sub-package of `shared_primitives/`".
- Project rewrite needs explicit location.
- Top-level placement parallel to `shared_primitives/` يَحفَظ horizontal foundation discipline.

---

## D-05: Empty Skeletons في Phase 0

### القَرار

Phase 0 يُنشِئ **EMPTY** `__init__.py` files لكل sub-package — **لا code production**.

### السبب

- Phase 0 = workspace + tooling setup. **NOT** primitive implementation.
- Cross-Cutting §25.2 Step 1 (Phase 1) يَكتُب `shared_primitives/` skeleton — لذلك Step 0 (Phase 0) لا يَكتُب primitives.
- Implementation Phase mapping (per Master Roadmap §3.2):
  - Phase 0 = Workspace + CI baseline + empty skeletons.
  - Phase 1 = Cross-Cutting primitives implementation.

### Evidence

- `roadmap/phases/phase_00_workspace_setup.md §5 step 0.7` — "Empty package skeleton".
- `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md:3543` — Step 1 (Phase 1) creates skeleton.
- Logical: skeleton = empty `__init__.py`، primitives = filled later.

---

## D-06: Lockfile = `uv.lock` (Recommended) vs `requirements.lock`

### القَرار

**لا lockfile في Phase 0**. سَأُسَجِّل قَرار في `decisions/implementation_details/` لاحِقاً عند الحاجَة.

### السبب

- `decisions/baseline/I24_pre_commit.md` لا يَفرِض lockfile.
- Phase 0 = bootstrap. lockfile generation = secondary concern.
- لو احتيج، نُضيفه بَعد `pip install` يَنجَح.

### Evidence

- Risk Register R-12 line 148: "lockfile (`uv.lock` أَو `requirements.lock`) — قَرار مَفتوح".
- Roadmap لا يَفرض lockfile-tool.

### Implicit Inference

**II-PH0-05** — lockfile choice = future `decisions/implementation_details/` decision. Phase 0 يَستَخدِم `pyproject.toml` constraints only.

---

## D-07: CI = GitHub Actions

### القَرار

`.github/workflows/ci.yml` — GitHub Actions كـ CI tooling.

### السبب

- لا baseline file يَفرِض CI tool.
- GitHub Actions = الأَكثر شُيوعاً + free for public/private repos with limits.
- Phase 0 spec (`roadmap/phases/phase_00_workspace_setup.md §4`): "GitHub Actions (أَو equivalent)".

### Evidence

- `roadmap/phases/phase_00_workspace_setup.md §4` Deliverables table: "`.github/workflows/ci.yml` (أَو equivalent)".
- لا blueprint يَفرض GitLab CI / Jenkins / CircleCI.

### Implicit Inference

**II-PH0-06** — CI tool choice = implementation detail. Documented في `decisions/implementation_details/` after Phase 0 commits.

---

## D-08: تَنظيم `pyproject.toml` Sections

### القَرار

`pyproject.toml` يَحوي:
- `[build-system]` — setuptools backend.
- `[project]` — name, version, requires-python, dependencies, optional-dependencies (dev).
- `[project.scripts]` — لا scripts في Phase 0 (entrypoint = Phase 9 Lifecycle).
- `[tool.setuptools.packages.find]` — src layout.
- `[tool.ruff]` + `[tool.ruff.lint]` + `[tool.ruff.format]` — per I22.
- `[tool.mypy]` + per-module overrides — per I23.
- `[tool.pytest.ini_options]` — per I20.
- `[tool.hypothesis]` — per I21.

### السبب

- يُجَمِّع كل tooling configs في ملف واحد (best practice).
- I20 + I21 + I22 + I23 + B6 + B7 baselines يَطلُبون configs في `pyproject.toml`.

### Evidence

- I22 line 13: "Config location: `[tool.ruff]` في `pyproject.toml`".
- I23 line 15: "Config location: `[tool.mypy]` في `pyproject.toml`".
- I20 line 13: "Config location: `[tool.pytest.ini_options]` في `pyproject.toml`".
- I21 lines 47-52: `[tool.hypothesis]` config block.

---

## D-09: Project Version = `0.1.0` ابتدائياً

### القَرار

`[project] version = "0.1.0"` — pre-MVP.

### السبب

- لا blueprint يَفرض version.
- Semantic versioning convention: `0.x.y` = pre-MVP / unstable API.
- بَعد Phase 10 Cutover ناجح + 24-hour monitoring → version 1.0.0.

### Implicit Inference

**II-PH0-07** — version "0.1.0" = arbitrary starting point، documented في implementation_details.

---

## D-10: pytest plugins = جَميعها optional في `[project.optional-dependencies] dev`

### القَرار

كل pytest plugins (`pytest-asyncio`, `pytest-cov`, `pytest-mock`, `pytest-xdist`, `pytest-timeout`) في `dev` extras.

### السبب

- I20 line 28-34: pytest plugins recommended.
- Production install (لـ end-user) لا يَحتاج plugins.
- `pip install -e .[dev]` لـ development.

### Evidence

- `decisions/baseline/I20_pytest.md` lines 28-34: "Plugins موصى بها" table.

---

## D-11: PostgreSQL test harness = `docker-compose.test.yml`

### القَرار

`docker-compose.test.yml` في `RenewedProject/` root، يَستَخدِم `postgres:16-alpine`.

### السبب

- A2 line 11: Docker image مقترح "postgres:16-alpine".
- A2 line 47: "pg_trgm — substring search" extension — يَجِب pre-installed في image.
- Phase 0 step 0.5 يَنشئ test harness قبل Phase 4.

### Evidence

- `decisions/baseline/A2_postgresql.md` lines 11 + 45-48.
- `roadmap/phases/phase_00_workspace_setup.md §5 Step 0.5`.
- `02_database/future/01_*.md §16.1 step 1` — "PostgreSQL test harness (CI + local)".

### Test DB Init Script

PostgreSQL 16 image لا يَتَضَمَّن pg_trgm pre-installed كـ extension. لكنه ضِمن standard PostgreSQL distribution. `CREATE EXTENSION pg_trgm;` يُنفَّذ في init script.

---

## D-12: PostgreSQL Image = `postgres:16-alpine`

### القَرار

`docker-compose.test.yml` يَستَخدِم `image: postgres:16-alpine`.

### السبب

- A2 line 11 صَراحَة: "Docker image مقترح: `postgres:16-alpine`".
- alpine variant = أَصغَر حجماً + أَسرع pull في CI.

### Evidence

- `decisions/baseline/A2_postgresql.md` line 11.

---

## D-13: pre-commit hooks في `.pre-commit-config.yaml`

### القَرار

نُسخَة I24 line 54-77 verbatim مع تَعديل minimal:
- ruff hooks: `astral-sh/ruff-pre-commit` rev `v0.6.0` (per I24 line 59).
- mypy hooks: `pre-commit/mirrors-mypy` rev `v1.13.0` (per I24 line 64).
- standard hooks: `pre-commit/pre-commit-hooks` rev `v5.0.0` (per I24 line 69).

### السبب

- I24 يُحَدِّد versions صَريحاً.
- AST guards (per I24 lines 41-50) = phase-by-phase additions، NOT Phase 0.

### Evidence

- `decisions/baseline/I24_pre_commit.md` lines 54-77.

---

## D-14: README + docs/ skeleton

### القَرار

- `README.md` في root مع: project overview + setup instructions + reference إلى `reports/`.
- `docs/` skeleton يَحوي placeholder `runbook.md` (per Database step 11).

### السبب

- `roadmap/phases/phase_00_workspace_setup.md §4` Deliverables: "README.md" + "`docs/` skeleton للـ runbook + ops handoff (per `02_database/future/01_*.md §16.1 step 11`)".

### Evidence

- `02_database/future/01_*.md §16.1 step 11` — "Cutover readiness review (checklist + acceptance gates)" — runbook + ops handoff.

---

## D-15: تَجَنُّب Cross-Cutting §25.2 Step 0 Static Checks في Phase 0 (deferred)

### القَرار

Phase 0 يُنشِئ ruff config مع rules selection فقط (per I22 §Rules مُفَعَّلَة).
**Custom forbidden-pattern rules** (forbid `psycopg2`, forbid `from PyQt6` outside UI, إلخ) = **deferred to Phase 1+ per layer**.

### السبب

- Phase 0 = workspace setup. لا code production في `src/` بَعد.
- Custom rules تَحتاج files-to-check — لا فائدة بدون code.
- I22 line 60-67: custom rules per CI guards — لكن هذه تُضاف phase-by-phase.

### Evidence

- I22 line 60: "Custom Rules (per CI Guards)".
- Phase 0 spec §9.1: "Forbidden patterns from baseline files (A3, A4, B6, E13, etc.). All rules **WARNING mode** initially".

### Implicit Inference

**II-PH0-08** — distinction بَين:
- **standard ruff rules** (E، W، F، I، B، UP، N، C90، S، RUF، ASYNC، SIM، TID) — **ON in Phase 0**.
- **custom forbidden-pattern rules** (psycopg2 ban، PyQt6 boundary، إلخ) — **deferred to phase الـ relevant**.

---

## D-16: Source-of-Truth = baseline files + manifest_closures + user_overrides

### القَرار

كل قَرار في Phase 0 = citation من واحد من:
1. `decisions/baseline/AN_*.md` (25 files).
2. `decisions/manifest_closures/0N_*.md` (4 files).
3. `decisions/user_overrides/0N_*.md` (2 files).
4. `policies/01_legacy_code_policy.md`.
5. Layer blueprint section لـ package structure.
6. Implicit inference مُعلَن (II-PH0-01 إلى II-PH0-08 أَعلاه).

### Evidence

- `roadmap/01_master_roadmap.md §2` Source-of-Truth Hierarchy.
- `00_FUTURE_ARCHITECTURE_RULES.md §10`.

---

## مُلَخَّص: 8 Implicit Inferences في Phase 0

| ID | Title | الأَثَر |
|----|-------|---------|
| II-PH0-01 | Distribution name = `trademark-monitor` | implementation_details |
| II-PH0-02 | Build backend = setuptools | implementation_details |
| II-PH0-03 | src-layout choice | implicit (folder existence) |
| II-PH0-04 | `file_safety/` = top-level `src/file_safety/` | Manifest §4.6 implementation |
| II-PH0-05 | Lockfile deferred | Phase 0 — TBD |
| II-PH0-06 | CI = GitHub Actions | implementation_details |
| II-PH0-07 | Version = "0.1.0" | implementation_details |
| II-PH0-08 | Custom forbidden-pattern rules deferred to phase الـ relevant | Phase 1+ static checks |

كل هذه inferences سَتُسَجَّل في `decisions/implementation_details/01_phase_00_inferences.md` بَعد إِنجاز Phase 0.

---

> **التاريخ**: 2026-05-07.
> **الحالة**: 16 decisions موَثَّقَة + 8 inferences مُعلَنَة. جاهز للـ implementation.
