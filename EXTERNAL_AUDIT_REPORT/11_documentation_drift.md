# 11 — Documentation Drift

## 1. التعريف

أي حالة فيها التقرير يقول شيء والكود/الوضع الفعلي يقول شيء آخر = drift. هنا قائمة مقاسة بالدليل.

---

## 2. R-AUD-DRIFT-INDEX-01 — execution INDEX يقول phases pending وهي مكتملة

**الموقع**: `RenewedProject/reports/execution/00_INDEX.md`.

**الـ INDEX حالياً**:
```
| 5 | Business Logic | ⏳ pending | — |
| 6 | Services & Jobs | ⏳ pending | — |
```

**الواقع الفعلي**:
- `RenewedProject/reports/execution/phase_05/99_completion.md` exists, موقَّع 2026-05-08، 19KB.
- `RenewedProject/reports/execution/phase_06/99_completion.md` exists, موقَّع 2026-05-08، 14KB، يقول 🟢 FINAL ACCEPTANCE.

**Severity**: REQUIRED FIX (documentation).

---

## 3. R-AUD-DRIFT-FINDING-03 — new_findings INDEX يقول OPEN لكن Phase 6 يدّعي CLOSED

**الموقع**: `RenewedProject/reports/decisions/new_findings/00_INDEX.md:25`.

**الـ INDEX حالياً**:
```
| 03 | Phase 6 Configuration extension required for BL Policies | 6 | Phase 6 prerequisite | 🟡 OPEN — Phase 6 prerequisite |
```

**Phase 6 99_completion §8 (line 220-222)**:
```
| `new_findings/03` | Phase 6 Configuration extension prerequisite | CLOSED by D-07 implementation |
| ... |
The `new_findings/03_phase6_configuration_extension_for_bl_policies.md` finding can be marked CLOSED (per Phase 6 D-07 implementation).
```

**Finding body** (`03_phase6_configuration_extension_for_bl_policies.md:3`):
```
> **🟡 OPEN — Phase 6 Prerequisite**
```

**اختبار التحقق**: implementation موجود فعلاً:
- `src/configuration/models/threshold_policy.py` exists.
- `src/configuration/models/notification_policy.py` exists.
- `src/business_logic/contracts/policies.py:51-90` يستهلك Protocols structurally.

→ Implementation تمت + Phase 6 يدّعي CLOSED، لكن INDEX + Finding body **لم يُحدَّثا**.

**Severity**: REQUIRED FIX.

---

## 4. R-AUD-DRIFT-CI-01 — CI mypy step يقول core packages لكن النطاق Phase 0

**الموقع**: `RenewedProject/.github/workflows/ci.yml:68-71`.

```yaml
- name: Run mypy on core packages
  # I23 lines 50-54: strict on core packages only.
  # Phase 0: empty packages, so this is fast.
  run: mypy src/shared_primitives src/configuration src/database
```

**التعليق**: «# Phase 0: empty packages» — هذا حقيقة عند Phase 0. عند Phase 6:
- `src/business_logic/` (200+ tests، strict in pyproject).
- `src/logging_diagnostics/` (137 tests، strict in pyproject).
- `src/services/` (200 tests، **NO strict override** in pyproject).

CI يفحص 3 من 6 packages المملوءة. الادعاء «mypy.....Passed» في Phase 6 99_completion §7 صحيح بالعنوان (الـ hook يمر) لكن **scope غير-مكتمل**.

**Severity**: REQUIRED FIX.

---

## 5. R-AUD-DRIFT-PRECOMMIT-01 — pre-commit hook scope مماثل

**الموقع**: `.pre-commit-config.yaml:30-33`.

```yaml
- id: mypy
  files: ^src/(shared_primitives|configuration|database)/
```

نفس مشكلة §4. Phase 6 99_completion يدّعي «pre-commit run --all-files (12 hooks, every file) Passed» — صحيح بالعنوان لكن mypy hook يفحص 3 packages فقط.

**Severity**: REQUIRED FIX.

---

## 6. R-AUD-DRIFT-MYPY-01 — pyproject لا يحوي services strict override

**الموقع**: `pyproject.toml`.

**الموجود**:
```toml
[[tool.mypy.overrides]] module = ["shared_primitives.*"] strict = true
[[tool.mypy.overrides]] module = ["database.*"] strict = true
[[tool.mypy.overrides]] module = ["configuration.*"] strict = true
[[tool.mypy.overrides]] module = ["logging_diagnostics.*"] strict = true
[[tool.mypy.overrides]] module = ["business_logic.*"] strict = true
```

**المفقود**: `services.*`.

Phase 6 99_completion يدّعي «mypy src — Success: no issues found in 281 source files» — صحيح، لكن `services.*` يمر بـ `strict = false` (default). أي regression strict-typing-violation في services يمر.

**Severity**: REQUIRED FIX.

---

## 7. W-AUD-DRIFT-COMMENT-01 — تعليق CI mypy متخلف

**الموقع**: `.github/workflows/ci.yml:70`.

```yaml
# Phase 0: empty packages, so this is fast.
```

التعليق فاضح أن المشروع تطوَّر منذ Phase 0 بدون تحديث الـ comment. ليس bug بحد ذاته، لكن يدل على عدم مراجعة الـ CI خلال phases.

**Severity**: WARNING.

---

## 8. W-AUD-DRIFT-AUDIT-FOLDER — audit/ folder خارج RenewedProject

**الموقع**: `c:/Users/Aliodeh/Desktop/refactor - Antigravity/audit/`.

يحوي `batch_*_closure.md` files + `final_readiness_gate.md` + `lg_0001_logging_event_name_constants.md`.

هذه تقارير batches تطوير قديمة. بعضها أُعتُمد كـ source في master_roadmap (مثلاً `audit/final_readiness_gate.md §6.5` cited في carry-forward tripwires).

**التقييم**: لو المشروع نُسِخ كـ audit copy، هذه الـ folder يجب أن تُعَلَّم بوضوح:
- إما داخل `RenewedProject/reports/` (موَحَّد) أو
- خارج `RenewedProject/` كـ legacy audit history.

تواجدها هنا (خارج RenewedProject) قد يخلق ambiguity حول source-of-truth. لكنها ليست drift بحد ذاتها — إذا الـ master_roadmap يستشهد بها، فهي مُعتَمدة.

**Severity**: INFO.

---

## 9. W-AUD-DRIFT-PLAN — `00_cross_reference_audit.md` و `plan.md` في root

**الموقع**: `c:/Users/Aliodeh/Desktop/refactor - Antigravity/00_cross_reference_audit.md` (207KB) + `plan.md` (32KB).

ملفّان كبيران في root الـ audit copy. غير مذكورين في `RenewedProject/reports/00_INDEX.md` كـ source-of-truth. 

**التقييم**: قد يكونا planning documents قديمة. لو متعلقة بـ governance، يجب أن تُمرَّر لـ `reports/decisions/` بدلاً من root. **status**: غير مؤكد ما إذا كانا authoritative.

**Severity**: INFO.

---

## 10. لا drift في أوامر acceptance gates

تم تشغيل الـ gates يدوياً. جميعها تطابق ادعاءات Phase 6 99_completion §7:

| Phase 6 claim | Verified? |
|---------------|-----------|
| `ruff check src tests` → "All checks passed!" | ✅ |
| `ruff format --check src tests` → "426 files already formatted" | ✅ |
| `mypy src` → "Success: no issues found in 281 source files" | ✅ |
| `pytest tests/` → "1025 passed in 17.52s" | ✅ (run took 14.42s) |

✅ الـ gates لا تكذب على المخرجات. لكن **scope الـ gates** drift كما في §4-§6.

---

## 11. Phase claim "Phase 4 D-04/D-12/D-13 banner-stamped" — غير مؤكد

`fixes_after_full_audit/06_final_fix_verdict.md §1 R-04` يدّعي «Revoke Phase 4 D-04 + D-12 + D-13 — CLOSED — phase_04/02_decisions_log.md D-04/D-12/D-13 banner-stamped».

🟡 **غير مفحوص**: لم أقرأ `phase_04/02_decisions_log.md` للتحقق من banner-stamping. الادعاء قد يكون صحيحاً، لكن لو لم يُطبَّق أو طُبِّق جزئياً، أي قارئ مستقبلي قد يتبع D-04 كقاعدة سارية.

**Severity**: WARNING.

---

## 12. خلاصة الـ Drift

| # | Drift | Severity |
|---|-------|----------|
| R-AUD-DRIFT-INDEX-01 | execution INDEX يقول pending phases | REQUIRED FIX |
| R-AUD-DRIFT-FINDING-03 | new_findings #3 OPEN vs CLOSED claim | REQUIRED FIX |
| R-AUD-DRIFT-CI-01 | CI mypy scope ضيق | REQUIRED FIX |
| R-AUD-DRIFT-PRECOMMIT-01 | pre-commit mypy scope ضيق | REQUIRED FIX |
| R-AUD-DRIFT-MYPY-01 | pyproject services strict missing | REQUIRED FIX |
| W-AUD-DRIFT-COMMENT-01 | CI mypy comment outdated | WARNING |
| W-AUD-DRIFT-AUDIT-FOLDER | audit/ external | INFO |
| W-AUD-DRIFT-PLAN | plan.md / 00_cross_reference unclear | INFO |
| W-AUD-DRIFT-D04 | D-04 banner-stamping غير مفحوص | WARNING |

**Total**: 5 REQUIRED FIX + 2 WARNING + 2 INFO documentation drifts.
