# RenewedProject — Reports Index

> الفهرس الرئيسي لكل وثائق المشروع. كل sub-folder له `00_INDEX.md` خاص.

---

## المُجَلَّدات

| # | المُجَلَّد | الغَرَض | فهرس |
|---|----------|---------|-------|
| 1 | `policies/` | السياسات الحاكِمَة لِكل المشروع | [→ policies/00_INDEX.md](policies/00_INDEX.md) |
| 2 | `decisions/` | كل القرارات الموَثَّقَة (baseline + manifest closures + user overrides + new findings + implementation details) | [→ decisions/00_INDEX.md](decisions/00_INDEX.md) |
| 3 | `roadmap/` | Master Implementation Roadmap + 11 phases + research evidence | [→ roadmap/00_INDEX.md](roadmap/00_INDEX.md) |

---

## الحالة الحالية

- ✅ `policies/` — 1 policy (legacy code).
- ✅ `decisions/baseline/` — 25 baseline decisions (A1-J25).
- ✅ `decisions/manifest_closures/` — 4 closures لـ Manifest §7.1 open questions.
- ✅ `decisions/user_overrides/` — 2 overrides (Q-01 + Q-02 closed).
- ✅ `roadmap/` — Master + 6 supporting docs + 11 phase files + 11 research evidence files = 31 ملفات.
- ⏳ `decisions/new_findings/` — تُكتَب أَثناء التَنفيذ.
- ⏳ `decisions/implementation_details/` — تُكتَب أَثناء التَنفيذ.
- ⏳ `execution/` — تُكتَب per phase (10-section template).

---

## القَرارات — كلها مُغلَقَة ✅

| # | السؤال | الحالة | Resolution |
|---|--------|--------|------------|
| Q-01 | legacy SQLite data في Phase 10؟ | 🟢 CLOSED 2026-05-07 | **لا** — `decisions/user_overrides/01_q01_no_legacy_data.md` |
| Q-02 | acceptance لـ II-01..II-13؟ | 🟢 CLOSED 2026-05-07 | **نعم** — `decisions/user_overrides/02_q02_implicit_inferences_accepted.md` |

> **Phase 0 جاهز للبَدء**.

---

> **آخر تحديث**: 2026-05-07.
