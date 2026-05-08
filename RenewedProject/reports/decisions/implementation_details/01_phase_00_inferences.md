# 01 — Phase 0 Implementation Inferences

> 8 implicit inferences اتَّخَذتُها أَثناء Phase 0 execution. كل inference:
> - **لم يُذكَر صَراحَةً** في governance / blueprints / baselines.
> - **لا يُخالف** أَيّ قاعِدَة.
> - **قابل للتَعديل** عبر `user_overrides/` لاحقاً.

---

## II-PH0-01: Distribution Name = `trademark-monitor`

### القَرار

`pyproject.toml [project] name = "trademark-monitor"`.

### Evidence

- `Code/main.py:184`: legacy print signature `[TrademarkMonitor]`.
- `audit/batch_19I_closure.md:74-76`: `LOCALAPPDATA/Trademark/logs/` runtime path preserved.

### البَدائل

| البديل | السبب الذي رُفِض |
|---------|------------------|
| `renewed-project` | folder name only — لا product identity |
| `trademark` | غامض — يَتَعارَض مع legal "trademark" terminology |

### الأَثَر

- Distribution name = `trademark-monitor` في pip.
- Workspace folder name = `RenewedProject/` (development-only).

---

## II-PH0-02: Build Backend = `setuptools`

### القَرار

`[build-system].build-backend = "setuptools.build_meta"` مع `setuptools>=68`.

### Evidence

- لا baseline file يَذكُر backend صَراحَةً.
- Setuptools = الأَكثر استِخداماً + standard PEP 621.

### البَدائل

| البديل | السبب الذي رُفِض |
|---------|------------------|
| Hatchling | أَسرع لكن learning curve إِضافي بدون benefit |
| Poetry-core | يَتَطَلَّب poetry installation |
| PDM-backend | أَقَلّ شُيوعاً |

---

## II-PH0-03: src-layout

### القَرار

`[tool.setuptools.packages.find] where = ["src"]` — استِخدام src-layout.

### Evidence

- المستخدم أَنشَأ `RenewedProject/src/` يَدوياً قَبل البَدء (folder existence verified at session start).
- جميع blueprint references تَفترِض paths مثل `src/shared_primitives/`، `src/configuration/`.

### البَدائل

| البديل | السبب الذي رُفِض |
|---------|------------------|
| Flat layout | folder existence + blueprint paths يَدفَعان نَحو src-layout |

---

## II-PH0-04: `file_safety/` Location = `src/file_safety/` (Top-Level)

### القَرار

`src/file_safety/` كـ top-level package، parallel to `shared_primitives/`.

### Evidence

- `00_FUTURE_OWNERSHIP_MANIFEST.md §4.6`: File Safety = Shared Foundation Horizontal، implementation package شَكلياً مَفتوح.
- `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §5.2 line 641`: "NOT a sub-package of `shared_primitives/`".
- `policies/01_legacy_code_policy.md` Rule-2: لا copy-paste من Code/.

### البَدائل

| البديل | السبب الذي رُفِض |
|---------|------------------|
| `src/shared_primitives/file_safety/` | يُخالف blueprint §5.2 line 641 صَريحاً |
| `src/utils/file_safety/` | لا `utils/` package في rewrite (Cross-Cutting §5.7: لا new files in utils/) |
| `Code/utils/file_safety/` | يُخالف `policies/01_legacy_code_policy.md` Rule-2 |

### Implementation Phase

- `file_safety/` consumers: Services + Configuration + Database.
- Optimal implementation timing: قَبل Phase 6 (Services consumes it). Possibly Phase 1 (extension of Cross-Cutting primitives) أَو Phase 2 (Configuration extension).
- Phase 0 = empty placeholder skeleton فقط.

---

## II-PH0-05: Lockfile Deferred

### القَرار

لا lockfile (`uv.lock` / `requirements.lock`) في Phase 0.

### Evidence

- `decisions/baseline/I24_pre_commit.md` لا يَفرِض lockfile.
- Risk Register R-12 line 148: "lockfile (uv.lock أَو requirements.lock) — قَرار مَفتوح".

### البَدائل

| البديل | السبب الذي رُفِض |
|---------|------------------|
| `uv.lock` | requires `uv` adoption decision |
| `requirements.lock` | older convention، less ecosystem support |

### الأَثَر

Phase 0 يَستَخدِم `pyproject.toml` constraints only. Lockfile قَرار مُؤَجَّل لِما بَعد `pip install -e .[dev]` يَنجَح.

---

## II-PH0-06: CI = GitHub Actions

### القَرار

`.github/workflows/ci.yml` كـ CI tooling.

### Evidence

- `roadmap/phases/phase_00_workspace_setup.md §4` Deliverables: "GitHub Actions (أَو equivalent)".
- لا baseline يَفرِض CI tool محدد.

### البَدائل

| البديل | السبب الذي رُفِض |
|---------|------------------|
| GitLab CI | requires GitLab hosting — غير مُؤَكَّد |
| Jenkins | overhead إِضافي + self-hosted requirement |
| CircleCI | paid for private repos |

---

## II-PH0-07: Project Version = `0.1.0`

### القَرار

`[project] version = "0.1.0"` ابتدائياً.

### Evidence

- لا blueprint يَفرِض version.
- Semantic versioning: `0.x.y` = pre-MVP / unstable API.

### الأَثَر

- بَعد Phase 10 Cutover ناجح + 24-hour monitoring → version 1.0.0.

---

## II-PH0-08: Custom Forbidden-Pattern Rules Deferred

### القَرار

Phase 0 ruff config يَحوي rule sets قياسية فقط (E، W، F، I، B، UP، N، C90، S، RUF، ASYNC، SIM، TID).

Custom forbidden-pattern rules (forbid `psycopg2`, forbid `from PyQt6` outside UI، إلخ) **deferred** to phase الـ relevant.

### Evidence

- `decisions/baseline/I22_ruff.md` line 60: "Custom Rules (per CI Guards)" — هذه phase-by-phase additions.
- `roadmap/phases/phase_00_workspace_setup.md §9.1`: "Forbidden patterns from baseline files. All rules **WARNING mode** initially".
- `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §25.2 step 0`: "Static check baseline in WARNING mode".

### Why Deferred

- Phase 0 لا يَحوي code production في `src/`. لا files للـ check.
- Custom rules تَحتاج files-to-check لِيَكون لها معنى.
- Phase 1+ سَتُضيف rules per blueprint forbidden patterns.

### الأَثَر

- Phase 0 ruff config = standard rules only.
- Phase 1: يُضيف forbid `event_bus.publish('` raw strings + `breaker = CircuitBreaker(...)` module-level.
- Phase 2: يُضيف forbid `@validator(` Pydantic v1 + forbid `from pydantic import BaseSettings`.
- Phase 4: يُضيف forbid `from sqlalchemy.orm import Session` + forbid `import psycopg2`.
- Phase 6: يُضيف forbid `from apscheduler` خارج adapter.
- Phase 7: يُضيف forbid `_RemoteModule` + forbid `INSERT INTO change_log`.
- Phase 8: يُضيف forbid `from PyQt6` في non-UI layers.

---

## مُلَخَّص

| ID | Inference | Future Phase Impact |
|----|-----------|---------------------|
| II-PH0-01 | Distribution name = `trademark-monitor` | None (cosmetic) |
| II-PH0-02 | Build backend = setuptools | None |
| II-PH0-03 | src-layout | All phases use `src/X/` paths |
| II-PH0-04 | `file_safety/` = top-level | Phase 1+ implementation |
| II-PH0-05 | Lockfile deferred | Future phase decision |
| II-PH0-06 | CI = GitHub Actions | All phases use this CI |
| II-PH0-07 | Version = "0.1.0" | Phase 10 bumps to 1.0.0 |
| II-PH0-08 | Custom forbidden rules deferred | Phase 1+ adds per layer |

---

> **التاريخ**: 2026-05-07.
> **Phase**: 0.
> **الحالة**: 8 inferences مُعلَنَة. قابِلَة للتَعديل عبر user_overrides/.
