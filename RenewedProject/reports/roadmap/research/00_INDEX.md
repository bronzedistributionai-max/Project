# Research / Evidence Base Index

> الدراسة الموَثَّقَة لكل ملفات المستقبل قبل صياغة الـ Roadmap. كل ملف هنا يَحوي **الـ evidence المباشر** (file:line + اقتباسات حرفية).

---

## مَبدأ الـ Evidence

كل قَرار في الـ Roadmap **مَدعوم بـ file:line citation** من ملفات المستقبل. أَيّ خروج عن هذا الـ evidence = **implicit inference مُعلَن** صَراحَةً في `11_implicit_inferences.md`.

---

## الملفات (12)

| # | الملف | المصدر الموَثَّق |
|---|--------|--------------------|
| 01 | [01_cross_cutting_evidence.md](01_cross_cutting_evidence.md) | `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §25` (Migration Sequencing) — 33 steps |
| 02 | [02_database_evidence.md](02_database_evidence.md) | `02_database/future/01_*.md §16` (Build Sequencing) — 11 steps |
| 03 | [03_configuration_evidence.md](03_configuration_evidence.md) | `06_configuration_and_identity/future/01_*.md §20` (Build Sequencing) — 15 steps |
| 04 | [04_logging_evidence.md](04_logging_evidence.md) | `08_logging_and_diagnostics/future/01_*.md §30` (Migration Sequencing) — 31 steps |
| 05 | [05_business_logic_evidence.md](05_business_logic_evidence.md) | `03_business_logic/future/01_*.md §22` (Build Sequencing) — 14 steps |
| 06 | [06_services_evidence.md](06_services_evidence.md) | `05_services_and_jobs/future/01_*.md §28` (Build Sequencing) — 20 steps |
| 07 | [07_communication_evidence.md](07_communication_evidence.md) | `04_communication/future/01_*.md §28` (Migration Sequencing) — 20 steps |
| 08 | [08_ui_evidence.md](08_ui_evidence.md) | `01_ui/future/01_*.md §28` (Migration Sequencing) — 26 steps |
| 09 | [09_lifecycle_evidence.md](09_lifecycle_evidence.md) | `07_lifecycle/future/01_*.md §29` (Migration Sequencing) + `00_*.md §9` (Runtime boot) |
| 10 | [10_governance_evidence.md](10_governance_evidence.md) | Manifest §9 + Architecture Rules §2 + final_readiness_gate §6.5 |
| 11 | [11_implicit_inferences.md](11_implicit_inferences.md) | **الاستِنتاجات الضِمنية** غير المَذكورَة صَراحَةً |

---

## مَبدأ الـ Evidence Quality

كل ملف يَحوي:
- **الـ section** المُسْتَخرَج منه.
- **الـ line numbers** الفعلية.
- **اقتباسات حرفية** (verbatim) لكل قَرار حَرِج.
- **استخلاص** ما يَنطَبِق على الـ Roadmap.

> **لا paraphrase بدون citation. لا تخمين. لا "أَتَوَقَّع".**

---

## الاستِخدام

- عند قراءة قَرار في الـ Roadmap → ابحث عن citation يَنتَهي بـ `file:line`.
- لو القَرار عبارة عن "implicit" → ابحث في `11_implicit_inferences.md`.
- أَيّ قَرار **بدون evidence** = `decisions/new_findings/` للـ user decision.

---

> **التاريخ**: 2026-05-07.
> **الحالة**: 11 evidence files مَكتوبَة + implicit inferences مُعلَنَة.
