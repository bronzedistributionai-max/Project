# 01 — Q-01: No Legacy SQLite Data

## القَرار

**لا توجد legacy SQLite data في المشروع القَديم تَحتاج migration إلى PostgreSQL في Phase 10.**

---

## المصدر

- **السؤال**: `roadmap/research/11_implicit_inferences.md II-10` — "هل توجد legacy SQLite data تَحتاج migration؟"
- **رد المستخدم**: 2026-05-07 — «لا، لا يوجد بيانات في المشروع القَديم».

---

## الـ Inference الأَصلي (II-10)

> **Verbatim من `research/11_implicit_inferences.md II-10`**:
> «Database Blueprint §16.1 step 9 = «Migration dry-run (SQLite → PostgreSQL on staging)».
> في rewrite-from-scratch:
> - لو **توجد legacy data** → step 9 يَنتَقِل إلى Phase 10 (Cutover) كـ data migration.
> - لو **لا توجد legacy data** → step 9 N/A.»

---

## الحَلّ المُختار

**Path B**: `step 9 N/A` (per II-10 alternative).

---

## الأَثَر على الـ Roadmap

### Files المُتَأَثِّرَة + التَعديلات

| File | التَعديل |
|------|---------|
| `roadmap/phases/phase_04_database.md` | **Step 9 (Migration dry-run) = N/A**. الـ phase يَنتَهي بـ Step 10 (Integration tests) + Step 11 (Cutover readiness review) فقط. |
| `roadmap/phases/phase_10_cutover.md` | **Section §5.3 (Data Migration S6.A-S6.D) = N/A**. كل §5.3 يُحذَف. Cutover يَكتَفي بـ §5.2 (Schema Baseline) + §5.4 (Cutover Execution) + §5.5 (Legacy Disposition). |
| `roadmap/03_migration_strategy.md` | **§3.3.A = N/A**. §3.3.B (لا data migration) = الـ path الـ canonical. كل reference إلى Q-01 = closed. |
| `roadmap/06_acceptance_gates.md` | **§3.7 (Data Migration Conditional) = N/A**. الـ Final Cutover Gate يَنتَهي بـ §3.6 (Schema Baseline) + §3.8 (Operator Verification) + §3.9 (Legacy Disposition). |
| `roadmap/05_risk_register.md` | **R-09 (Migration data fidelity) = N/A**. الـ probability يَصير "N/A" + impact "N/A". |
| `roadmap/01_master_roadmap.md` | **§11 Q-01 = closed** (per this override). |
| `roadmap/00_INDEX.md` | **Q-01 status = answered**. |

### Files غير المُتَأَثِّرَة

- `roadmap/research/11_implicit_inferences.md II-10` يَبقى كـ historical record + يُضاف note "Resolved by user_overrides/01_q01".

---

## المُبَرِّر

- المستخدم أَكَّد صَراحَة "لا يوجد بيانات في المشروع القَديم".
- `policies/01_legacy_code_policy.md` Rule-1 (Code/ read-only) لا يَتَأَثَّر — هذا قَرار عن **data**، ليس عن **code**.
- Schema baseline migration (Alembic upgrade head) يَبقى مَطلوب — يُنشِئ schema جَديد على PostgreSQL 16 بدون data import.

---

## ما هذا القَرار **ليس**

- ❌ ليس "لا migration على الإطلاق" — Schema baseline (Alembic) يَبقى مَطلوب.
- ❌ ليس "Phase 10 N/A" — Phase 10 يَبقى للـ end-to-end verification + legacy code disposition (Code/ folder).
- ❌ ليس "لا backup" — `Code/` folder يَبقى read-only كـ historical reference (per `policies/01_legacy_code_policy.md`).

---

> **التاريخ**: 2026-05-07.
> **الحالة**: مُعتَمَد + إِلزامي. **يَعلو على II-10 implicit inference**.
