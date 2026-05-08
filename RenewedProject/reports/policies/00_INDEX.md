# 📋 Policies Index

> السياسات الحاكِمَة لِكل المشروع — قَواعِد عامَّة تَنطَبِق على كل phase تالٍ.

---

## السياسات (2 ملفّ)

| # | الملف | الموضوع | تَطبيق |
|---|--------|---------|--------|
| 01 | [01_legacy_code_policy.md](01_legacy_code_policy.md) | التَعامُل مع `Code/` (الكود القَديم) — read-only forever | كل phase |
| 02 | [02_layer_layout_policy.md](02_layer_layout_policy.md) | **Sub-package indexing convention** — كل layer في `src/` تَلتَزِم بـ sub-packages مُسَمَّاة بالمَفهوم؛ flat modules مَمنوعَة | كل phase |

---

## مَتى يَكون قَرار **policy** (وليس implementation_detail / new_finding / user_override)؟

- ينطبِق على **كل phase** (ليس phase واحِدَة).
- لا يَتَغَيَّر بَناءً على implementation choice.
- مُخالَفَته = block للـ phase closure.
- يَحتاج تَوثيق صَريح + cross-link من Master Roadmap + Acceptance Gates.

---

> **آخر تحديث**: 2026-05-08 (إضافَة `02_layer_layout_policy.md` بَعد Phase 5 D-11).
> **الحالة**: 2 policies.
