# 05 — Decisions and Governance Audit

## 1. هرم الـ Source-of-Truth (per Master Roadmap §2)

| Tier | المصدر | السلطة |
|------|---------|---------|
| 1 | `layers/00_FUTURE_OWNERSHIP_MANIFEST.md` | ownership + cross-layer governance |
| 1 | `layers/00_FUTURE_ARCHITECTURE_RULES.md` | قواعد كل future + dependency direction |
| 1 | `layers/00_INITIAL_LAYER_MAP.md` | Closed by Default + 8 layers |
| 1 | `layers/00_CROSS_CUTTING_PRIMITIVES_*.md` | Eventing + Reliability + EventNames closed list |
| 2 | `layers/[N]/future/00_*` | architecture لكل طبقة |
| 2 | `layers/[N]/future/01_*` | blueprint لكل طبقة |
| 3 | `layers/IDEA.md` | فلسفة |

## 2. Baseline Decisions (A1..J25)

تم التحقق من وجود 25 ملفّاً في `reports/decisions/baseline/`:
A1, A2, A3, A4, A5, B6, B7, C8, C9, C10, C11, D12, E13, F14, F15, F16, G17, G18, H19, I20, I21, I22, I23, I24, J25.

✅ **PASS** — 25 baseline files exist.

تم التحقق من تطابق pyproject deps مع baseline (sample):

| Baseline | pyproject | تطابق |
|----------|-----------|---------|
| A1 line 8: Python 3.13 | `pyproject.toml:33 requires-python = ">=3.13,<3.14"` | ✅ |
| A3: psycopg[binary]>=3.2,<3.4 | `:54 "psycopg[binary]>=3.2,<3.4"` | ✅ |
| A4: SQLAlchemy 2.0.36+ | `:58 "sqlalchemy[mypy]>=2.0.36,<2.1"` | ✅ |
| A5: Alembic 1.14+ | `:61 "alembic>=1.14,<2.0"` | ✅ |
| B6: Pydantic 2.9+ | `:65 "pydantic>=2.9,<3.0"` | ✅ |
| C8: FastAPI 0.110+ | `:72 "fastapi>=0.110,<1.0"` | ✅ |
| D12: APScheduler 3.10+ | `:84 "APScheduler>=3.10,<4.0"` | ✅ |
| E13: PyQt6 6.7+ | `:88 "PyQt6>=6.7,<7.0"` | ✅ |
| F15: cryptography 42+ | `:95 "cryptography>=42,<50"` | ✅ |
| F16: sentry-sdk 2.0+ | `:98 "sentry-sdk>=2.0,<3.0"` | ✅ |

## 3. Manifest §7.1 Closures

تم التحقق من وجود 4 closures في `reports/decisions/manifest_closures/`:
- 01_fastapi_closure.md
- 02_apscheduler_closure.md
- 03_sentry_closure.md
- 04_msvcrt_closure.md

✅ **PASS** — 4 closures exist، مذكورة في pyproject.

## 4. User Overrides

- 01_q01_no_legacy_data.md (Q-01: no legacy SQLite data في Phase 10).
- 02_q02_implicit_inferences_accepted.md (Q-02: II-01..II-13 accepted).

✅ **PASS** — موثقة + مغلقة.

## 5. New Findings

### 5.1 الادعاء (`new_findings/00_INDEX.md`)

| # | Finding | Phase | Severity | الحالة |
|---|---------|-------|----------|--------|
| 01 | Python 3.13 not installed locally | 0 | ~~BLOCKER~~ | 🟢 RESOLVED 2026-05-07 |
| 02 | TW-06 F-039 1970 false-positive UX policy | 5 | ~~BLOCKER~~ | 🟢 RESOLVED 2026-05-08 (Option A) |
| 03 | Phase 6 Configuration extension required | 6 | Phase 6 prerequisite | 🟡 OPEN |

### 5.2 ما تَحَقَّقَ منه المدقق

#### Finding #01

✅ تم إصلاحه: `pyproject.toml:33 requires-python = ">=3.13,<3.14"` valid + `mypy + pytest + ruff` تعمل في `.venv`.

#### Finding #02 (F-039)

✅ تم احترام Option A: `business_logic/dates/dates.py:497-505` يُعيد `DateParseResult(success=False, parse_reason=ReasonCode.SUSPICIOUS_F039_MEDIAN_PRE_1970, ...)` بدل silent conversion. القرار يُترك للـ Application Service (Phase 6).

تم التحقق من Phase 6 honoring this:
- `services/application/import_service.py` يستخدم `ImportApplicationService.execute_plan(...)` الذي يقبل pre-confirmed `ImportPlan` (Stage 1 statistics + user-confirmed F-039 column flags).

#### Finding #03

🔴 **DOCUMENTATION DRIFT — R-AUD-DRIFT-FINDING-03**

- `new_findings/00_INDEX.md:25` يقول 🟡 OPEN.
- لكن `phase_06/99_completion.md:221` يقول CLOSED + «The `new_findings/03_phase6_configuration_extension_for_bl_policies.md` finding can be marked CLOSED (per Phase 6 D-07 implementation).»
- المحتوى الفعلي للـ finding في `03_phase6_configuration_extension_for_bl_policies.md:3` ما زال يقول «🟡 OPEN — Phase 6 Prerequisite».

**Verification**: `configuration/models/threshold_policy.py` + `notification_policy.py` موجودين فعلاً في src.

→ Implementation تمت، لكن الـ Finding INDEX + الـ Finding body لم يُحدَّثا. **Documentation Drift**.

## 6. Implementation Details (Implicit Inferences)

تم التحقق من وجود مجلد `decisions/implementation_details/`:
- `00_INDEX.md`
- `01_phase_00_inferences.md` (8 inferences)
- (غير مفحوصة بشكل تفصيلي بعد ذلك)

🟡 **غير مؤكد**: هل كل phase موثق inferences الخاصة به في `implementation_details/`؟ لم أتحقق بالتفصيل من Phase 1-6 inferences. Phase 0 موثق بـ 8 inferences. حسب principle-2 + Q-02 user override، كل II معلن مقبول. لكن inferences غير-معلنة = خرق.

**Recommendation**: مدقق يجب أن يتحقق من `implementation_details/` لكل phase بالكامل.

## 7. قرارات مفصَّلة (sample audit)

### 7.1 Phase 4 D-04 (revoked) + D-12 + D-13 (revoked) + D-24

تم العثور على banner-stamping في `phase_04/02_decisions_log.md` لـ D-04 + D-12 + D-13 (per `fixes_after_full_audit/03_fixes_applied.md` claim).

🟡 **غير مؤكد**: لم أقرأ `phase_04/02_decisions_log.md` كاملاً. الادعاء أن D-04 (SQLite-as-test-dialect) revoked + D-24 (PostgreSQL-only constitutional rule) added. **يحتاج فحص بشري للتأكد من banner-stamping الكامل** + أن لا نسخة قديمة من D-04 ما زالت مرجعاً.

### 7.2 Phase 6 D-09 — Reviewer-audit cleanup

✅ تم التحقق من وجود `services/eventing/registration.py` + `services/eventing/payloads.py` + الإضافة لـ EventNames (CASES_RESTORED, NOTIFICATION_CYCLE_COMPLETED, NOTIFICATION_SUPPRESSED, DEAD_LETTER_DISPOSED, BACKUP_STARTED, DR_DRILL_STARTED, MIDNIGHT_RESET_REQUESTED — 7 جديدة، يقول تقرير 6 لكن العدد يحتاج عدّ دقيق).

### 7.3 Phase 6 D-07 — Configuration extension Option α

✅ `configuration/models/threshold_policy.py` + `notification_policy.py` exist.
🟡 **غير مفحوص بدقة**: لم أقرأ محتواهما الكامل للتحقق من Pydantic v2 frozen + جميع الحقول. لكن BL Protocols (`policies.py:51-90`) صحيحة وتطابقها duck-typing.

## 8. القرارات غير الموثَّقة (silent decisions)

### 8.1 D-AUD-SILENT-01: Service-side EventPublisher Protocol

**القرار غير الموثق صراحة**: إنشاء Protocol مستقل في `services/contracts/eventing.py` بـ signature مختلفة عن `shared_primitives.events`.

**أين كان يجب أن يُوثَّق**: إما في Phase 1 02_decisions_log أو Phase 6 02_decisions_log كـ implicit inference.

**التقييم**: Phase 6 D-05 يقول «Eventing via EventNames constants + injected EventPublisher» — لكن لم يُحدِّد أن EventPublisher = Protocol مستقل (vs re-export shared_primitives Protocol).

**Risk**: Phase 9 wiring يحتاج adapter غير مذكور في governance. لو لم يُبنَ adapter، production wiring ينكسر.

**Severity**: REQUIRED FIX (يجب توثيق + تنفيذ أو إعادة هندسة).

### 8.2 D-AUD-SILENT-02: try/except Exception: pass للـ event publishes

**القرار غير الموثق صراحة**: ابتلاع كل Exception من publish() — بما في ذلك `CommittedEventBypassError` و `UnknownEventError`.

**أين كان يجب أن يُوثَّق**: Phase 6 D-05 يقول «Eventing via EventNames constants + injected EventPublisher (enforced by D-09)» — ولكن سياسة معالجة الفشل (silent vs logged vs propagated) غير محددة.

Cross-Cutting Architecture §6.3 يقول «history/event best-effort» — هذا قد يكون التبرير. لكن:
- «best-effort» ≠ «swallow all exceptions including bug-class errors».
- `CommittedEventBypassError` ليس runtime failure — هو contract violation (developer bug).
- ابتلاعها يعني أن المطور لن يُعلَم بأن publishes فشلت بشكل بنيوي.

**Severity**: WARNING (سياسي معماري) → REQUIRED FIX قبل Phase 9 (لتجنب debugging hell في production).

### 8.3 D-AUD-SILENT-03: Pre-commit + CI mypy gate scope

**القرار غير الموثق**: عدم توسيع `.pre-commit-config.yaml` mypy hook + `.github/workflows/ci.yml` mypy step عند إضافة layers جديدة في Phase 3/5/6.

**أين كان يجب أن يُوثَّق**: في كل من Phase 3 + Phase 5 + Phase 6 02_decisions_log.

**Risk**: Phase 6 99_completion يدّعي «pre-commit Passed» = يمر فقط لأنه يفحص نطاقاً ضيقاً. لو أضاف مطور كود strict-typing-violation في `services/`، pre-commit + CI يمران، والكشف يحتاج `mypy src` يدوياً.

**Severity**: REQUIRED FIX.

## 9. خلاصة الحوكمة

| البند | النتيجة |
|--------|---------|
| Tier 1 governance documents — موجودة | ✅ |
| 25 baseline files — موجودة + تطابق pyproject | ✅ |
| 4 manifest closures — موجودة + مذكورة | ✅ |
| 2 user overrides — موجودة + مغلقة | ✅ |
| New findings — 2 closed, 1 OPEN with implementation done = drift | 🔴 |
| Implementation_details inferences — غير مفحوص بالتفصيل | 🟡 |
| Silent decisions غير موثقة (D-AUD-SILENT-01..03) | 🔴 |
