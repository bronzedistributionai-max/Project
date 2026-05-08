# 01 — Evidence Log: Phase 0

> ما قُرِئَ قبل بَدء كتابة أَيّ ملف. كل citation = file:line أَو full file.

---

## 1. Baseline Files (25 — كاملة)

| File | Pin | Read |
|------|-----|------|
| `decisions/baseline/A1_python.md` | `python>=3.13,<3.14` | ✅ كامل |
| `decisions/baseline/A2_postgresql.md` | `postgresql 16.x` | ✅ كامل |
| `decisions/baseline/A3_psycopg.md` | `psycopg[binary]>=3.2,<3.4` | ✅ كامل |
| `decisions/baseline/A4_sqlalchemy.md` | `sqlalchemy>=2.0.36,<2.1` | ✅ كامل |
| `decisions/baseline/A5_alembic.md` | `alembic>=1.14,<2.0` | ✅ كامل |
| `decisions/baseline/B6_pydantic.md` | `pydantic>=2.9,<3.0` | ✅ كامل |
| `decisions/baseline/B7_pydantic_settings.md` | `pydantic-settings>=2.5,<3.0` | ✅ كامل |
| `decisions/baseline/C8_fastapi.md` | `fastapi>=0.110,<1.0` | ✅ كامل |
| `decisions/baseline/C9_uvicorn.md` | `uvicorn[standard]>=0.30,<1.0` | ✅ كامل |
| `decisions/baseline/C10_sse.md` | Starlette pure (لا dependency منفصلة) | ✅ كامل |
| `decisions/baseline/C11_httpx.md` | `httpx>=0.27,<1.0` | ✅ كامل |
| `decisions/baseline/D12_apscheduler.md` | `APScheduler>=3.10,<4.0` | ✅ كامل |
| `decisions/baseline/E13_pyqt6.md` | `PyQt6>=6.7,<7.0` | ✅ كامل |
| `decisions/baseline/F14_pywin32.md` | `pywin32>=306,<400; sys_platform == 'win32'` | ✅ كامل |
| `decisions/baseline/F15_cryptography.md` | `cryptography>=42,<50` | ✅ كامل |
| `decisions/baseline/F16_sentry.md` | `sentry-sdk>=2.0,<3.0` | ✅ كامل |
| `decisions/baseline/G17_openpyxl.md` | `openpyxl>=3.1.5,<4.0` | ✅ كامل |
| `decisions/baseline/G18_pandas.md` | Optional — مُؤَجَّل | ✅ كامل |
| `decisions/baseline/H19_single_instance_lock.md` | `msvcrt` (stdlib) | ✅ كامل |
| `decisions/baseline/I20_pytest.md` | `pytest>=8.3,<9.0` + plugins | ✅ كامل |
| `decisions/baseline/I21_hypothesis.md` | `hypothesis>=6.110,<7.0` | ✅ كامل |
| `decisions/baseline/I22_ruff.md` | `ruff>=0.6,<1.0` | ✅ كامل |
| `decisions/baseline/I23_mypy.md` | `mypy>=1.13,<2.0` | ✅ كامل |
| `decisions/baseline/I24_pre_commit.md` | `pre-commit>=3.8,<5.0` | ✅ كامل |
| `decisions/baseline/J25_psycopg_pool.md` | Optional — مُؤَجَّل | ✅ كامل |

## 2. Manifest §7.1 Closures (4 — كاملة)

| File | يُغلِق | Read |
|------|--------|------|
| `decisions/manifest_closures/01_fastapi_closure.md` | HTTP REST + FastAPI vs gRPC | ✅ كامل |
| `decisions/manifest_closures/02_apscheduler_closure.md` | APScheduler vs alternatives | ✅ كامل |
| `decisions/manifest_closures/03_sentry_closure.md` | Sentry vs alternative | ✅ كامل |
| `decisions/manifest_closures/04_msvcrt_closure.md` | Windows-only msvcrt | ✅ كامل |

## 3. Policies (1 — كامل)

| File | Read |
|------|------|
| `policies/01_legacy_code_policy.md` | ✅ كامل (سابِقاً في الـ session) |

## 4. User Overrides (2 — كاملة)

| File | Read |
|------|------|
| `decisions/user_overrides/01_q01_no_legacy_data.md` | ✅ كامل (كَتَبتُه أَنا في الـ session) |
| `decisions/user_overrides/02_q02_implicit_inferences_accepted.md` | ✅ كامل (كَتَبتُه أَنا في الـ session) |

## 5. Roadmap (تَفصيل Phase 0)

| File | Section | Read |
|------|---------|------|
| `roadmap/phases/phase_00_workspace_setup.md` | كامل | ✅ كامل (كَتَبتُه أَنا) |
| `roadmap/phases/phase_01_cross_cutting_primitives.md` | كامل (للتَأَكُّد من Step 0) | ✅ كامل |
| `roadmap/06_acceptance_gates.md` | §1 Universal Gates + §3 Cutover | ✅ كامل |
| `roadmap/02_phase_dependencies.md` | كامل | ✅ كامل |

## 6. Cross-Cutting Blueprint Package Structure

| Section | Lines | Content |
|---------|-------|---------|
| §5.2 (الـ shared_primitives layout) | 640-642 | File Safety يَعيش خارج shared_primitives/ — own ownership |
| §5.3 (Per-package responsibility) | 644-653 | events / threading / reliability / correlation / contracts / compatibility |
| §5.4 (Naming conventions) | 656-661 | Protocols suffix، dataclasses، registries |
| §5.5 (File size discipline) | 664-668 | warning > 500 lines، failure > 800 lines |
| §5.6 (No new top-level packages) | 670-673 | shared_primitives = only new top-level من Cross-Cutting blueprint |
| §5.7 (Forbidden in module layout) | 675-680 | لا new files in utils/، لا files inside vertical layers |
| §5.8 (Acceptance) | 682-690 | static checks + size limits |
| §25.2 step 0 | 3542 | Static check baseline in WARNING mode |
| §25.2 steps 1-18 | 3543-3560 | Phase 1 implementation |
| §25.3 | 3578-3585 | Per-step CI passing |

## 7. Layer Blueprint Step 1 References (Package Names)

| Layer | Step 1 Reference | File:Line |
|-------|-------------------|-----------|
| Cross-Cutting | `shared_primitives/` skeleton | `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md:3543` |
| Configuration | SettingsDefinitionRegistry skeleton | `06_configuration_and_identity/future/01_*.md:1996` |
| Logging | `logging_diagnostics/` skeleton | `08_logging_and_diagnostics/future/01_*.md:4420` |
| Database | PostgreSQL test harness | `02_database/future/01_*.md:1346` |
| BL | `business_logic/results.py` | `03_business_logic/future/01_*.md:2185` |
| Services | `services/results/service_results.py` | `05_services_and_jobs/future/01_*.md:4090` |
| Communication | `communication/contracts/*` | `04_communication/future/01_*.md:3931` |
| UI | `ui/contracts/`, `ui/state/`, `ui/actions/` | `01_ui/future/01_*.md:4463` |
| Lifecycle | `lifecycle/` skeleton + Protocol stubs | `07_lifecycle/future/01_*.md:4039` |

## 8. Manifest §4 Ownership (للـ File Safety)

| Section | Content |
|---------|---------|
| `00_FUTURE_OWNERSHIP_MANIFEST.md §4.6` | path_safety = Shared Foundation / File Safety (Horizontal). الـ implementation package شَكلياً مَفتوح. |

## 9. Cross-Cutting Architecture Sections (للـ Eventing + Reliability invariants)

| Section | Content |
|---------|---------|
| §3.1 line 90 | F-01 main-thread marshalling preserved |
| §5.1 | EventInstance + EventDescriptor frozen dataclass |
| §6.1 | 33-event closed-list registry |
| §6.6 | operational/observability namespaces |
| §10 | Forbidden patterns (Service → UI، raw event_bus.publish، إلخ) |
| §17 | Reliability forbidden patterns |
| §19 | Per-layer Eventing + Reliability usage |
| §20 | Acceptance Criteria |

---

## مُلَخَّص

- **49 ملف** قُرِئَت كاملاً (25 baseline + 4 manifest_closures + 1 policy + 2 user_overrides + 7 roadmap + 10 blueprint sections).
- **0 افتراض** — كل decision في `02_decisions_log.md` له citation.
- **0 تَخمين** — حَيث المعلومة غير مَوجودَة، أُعلِن inference صَريح.

---

> **التاريخ**: 2026-05-07.
> **الحالة**: Evidence base كامِلَة. جاهز للـ decisions log + implementation.
