# Implementation Details Index

> قَرارات implementation صَغيرة اتَّخَذَها المُنَفِّذ بنَفسه (لا تُخالف أَيّ قاعِدَة).
> كل قَرار = small + بَدائل + reasoning.

---

## القاعِدَة

implementation_detail = قَرار:
- لا يُخالف baseline / manifest_closure / user_override / governance.
- يَخصّ "كيف نُنَفِّذ" بَدَلاً من "ماذا نُنَفِّذ".
- يَستَوفي شُروط implementation_details فقط (بَدَلاً من user_override أَو new_finding).

لو قَرار يُؤَثِّر على governance أَو architecture → user_override أَو new_finding.

---

## القَرارات

| # | الموضوع | Phase | الموقع |
|---|---------|-------|--------|
| 01 | Phase 0 implicit inferences (8 inferences from Phase 0 decisions log) | 0 | [01_phase_00_inferences.md](01_phase_00_inferences.md) |

---

> **آخر تحديث**: 2026-05-07.
