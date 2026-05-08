# 02 — Q-02: Implicit Inferences II-01 to II-13 Accepted

## القَرار

**كل الـ 13 implicit inferences (II-01 إلى II-13) في `research/11_implicit_inferences.md` مَقبولَة كَما هي**.

---

## المصدر

- **السؤال**: `roadmap/research/11_implicit_inferences.md` — كل inference له «الأَثَر إذا رُفِض» مُعلَن.
- **رد المستخدم**: 2026-05-07 — «نعم مقبولة».

---

## الـ Inferences المَقبولَة

| # | Title | Acceptance |
|---|-------|------------|
| II-01 | Implementation Phase Numbering Scheme (0-10) | ✅ مَقبول |
| II-02 | Phase 10 (Cutover) منفصلة | ✅ مَقبول |
| II-03 | Phase 0 (Workspace Setup) منفصلة | ✅ مَقبول |
| II-04 | Phase 5 (BL) parallel-eligible مع Phase 4 + Phase 3 | ✅ مَقبول |
| II-05 | Logging Phase 3 لا يَفرِض ordering مع Database Phase 4 (coding-time) | ✅ مَقبول |
| II-06 | Cross-Cutting Steps 19-23 يُؤَجَّلون | ✅ مَقبول |
| II-07 | Cross-Cutting Steps 24-32 N/A (rewrite-from-scratch) | ✅ مَقبول |
| II-08 | Logging Steps 25-30 N/A | ✅ مَقبول |
| II-09 | UI Steps 23-25 N/A | ✅ مَقبول |
| II-10 | Database step 9 cutover-dependent | ✅ مَقبول + **Resolved by user_overrides/01** (Path B: N/A) |
| II-11 | Lifecycle Steps 29-36 N/A | ✅ مَقبول |
| II-12 | Services Step 20 N/A | ✅ مَقبول |
| II-13 | Communication Steps 16-17 N/A | ✅ مَقبول |

---

## الأَثَر على الـ Roadmap

### Files المُتَأَثِّرَة + التَعديلات

| File | التَعديل |
|------|---------|
| `roadmap/research/11_implicit_inferences.md` | إِضافَة header note: "**Status: ALL 13 ACCEPTED by user 2026-05-07** — see `decisions/user_overrides/02_q02_implicit_inferences_accepted.md`". |
| `roadmap/01_master_roadmap.md` | **§11 Q-02 = closed**. لا حاجَة لِبَدائل II-01..II-13. |
| `roadmap/00_INDEX.md` | **Q-02 status = answered**. |

### Files غير المُتَأَثِّرَة

- كل phase files + supporting docs الذي يَستَنِد إلى implicit inferences = unchanged. الـ inference نَفسه = canonical الآن.

---

## ما هذا القَرار يَعني

### للـ Phase numbering (II-01)

- 11 phases مُرَقَّمَة 0-10 = canonical.
- لا re-naming لـ "Wave" أَو غيره.

### للـ Phase 10 (II-02)

- Phase منفصلة لـ Cutover = canonical.
- لا دمج في Phase 9.

### للـ Phase 0 (II-03)

- Phase منفصلة لـ Workspace Setup = canonical.
- لا دمج في Phase 1.

### للـ Parallel Phases 3-4-5 (II-04 + II-05)

- Phase 3 (Logging) + Phase 4 (Database) + Phase 5 (BL) **parallel-eligible** بَعد Phase 2.
- لا coding-time dependency بَينها.
- Wiring في Phase 9 composition root.

### للـ Cross-Cutting integration (II-06)

- Steps 19-23 من Cross-Cutting §25.2 = distributed across Phases 3, 6, 7, 8, 9.
- Phase 1 يَكتَمِل بـ Steps 1-18 only.

### للـ rewrite-from-scratch N/A items (II-07 + II-08 + II-09 + II-11 + II-12 + II-13)

- 7 step ranges N/A بسَبَب لا legacy في `src/`:
  - Cross-Cutting steps 24-32.
  - Logging steps 25-30.
  - UI steps 23-25.
  - Lifecycle steps 29-36.
  - Services step 20.
  - Communication steps 16-17.
  - (Database step 9 — covered by user_overrides/01).

---

## ما هذا القَرار **ليس**

- ❌ ليس "blanket approval لأَيّ inference مستقبلية" — أَيّ inference جَديدَة تُكتَب أَثناء التَنفيذ تَحتاج user_override جَديد.
- ❌ ليس "تَجاوُز Manifest Tier 1" — implicit inferences تَخضَع لِـ Manifest Tier 1 + Architecture Rules §10.3 (Manifest يَعلو).

---

## القَرارات الـ pending الأخرى

بَعد Q-01 + Q-02 مَقبولان، الـ pending items الباقية للـ Roadmap:
- **TW-07** (cross_reference_audit.md filesystem path mismatch) — Phase 0 يَرفع finding في `decisions/new_findings/`.
- **TW-06** (F-039 1970 false-positive UX policy) — Phase 5 يَنتَظِر UX policy decision قبل Step 5.

> هذان مَفتوحان لكن **لا يَحجُبان بَدء Phase 0**. يُحَلّان أَثناء التَنفيذ.

---

> **التاريخ**: 2026-05-07.
> **الحالة**: مُعتَمَد + إِلزامي. **13 implicit inferences canonical الآن**.
