# Roadmap Index

> Master Implementation Roadmap لـ RenewedProject، مَبني على دراسة موَثَّقَة لكل blueprints و governance docs. كل قَرار له file:line citation. الاستِنتاجات الضِمنية مُعلَنَة صَراحَةً في `research/11_implicit_inferences.md`.

---

## 1. هَيكَل المُجَلَّد

| الملف | المُحتَوى |
|--------|----------|
| `00_INDEX.md` | هذا الفهرس |
| `01_master_roadmap.md` | الـ Roadmap الرئيسي — phases + governance hierarchy + reading order |
| `02_phase_dependencies.md` | dependency graph + parallel-eligibility + forbidden orderings |
| `03_migration_strategy.md` | rewrite-from-scratch + atomic cutover Phase 10 |
| `04_carry_forward_tripwires.md` | 10 tripwires من `audit/final_readiness_gate.md §6.5` |
| `05_risk_register.md` | 12 risks + mitigation citations |
| `06_acceptance_gates.md` | universal + per-phase + final cutover gates |
| `phases/00_INDEX.md` | فهرس phase files |
| `phases/phase_NN_<name>.md` | تَفصيل لكل phase (11 ملف، Phase 0 إلى Phase 10) |
| `research/00_INDEX.md` | فهرس evidence base |
| `research/0N_<layer>_evidence.md` | evidence لكل layer/blueprint |
| `research/11_implicit_inferences.md` | الاستِنتاجات الضِمنية المُعلَنَة |

---

## 2. مَبدأ التَوثيق

> **كل قَرار في الـ Roadmap = file:line citation أَو implicit inference مُعلَن**.
> **لا claim بدون evidence**.
> **لا paraphrase ينقل القَرار** — verbatim quotes حيث ممكن.

---

## 3. ترتيب القراءة

1. `01_master_roadmap.md` — الـ overview + Source-of-Truth hierarchy.
2. `research/11_implicit_inferences.md` — الـ inferences الضِمنية المُعلَنَة (يجب موافقة المستخدم عليها).
3. `02_phase_dependencies.md` — dependency map.
4. `04_carry_forward_tripwires.md` — 10 tripwires من Final Readiness Gate.
5. `05_risk_register.md` — 12 risks.
6. `06_acceptance_gates.md` — universal + per-phase + cutover gates.
7. `03_migration_strategy.md` — Cutover plan.
8. `phases/phase_NN_*.md` — حسب phase الـ relevant.

---

## 4. مَصادر القَرار خارج هذا المُجَلَّد

| المصدر | السُلطة |
|---------|---------|
| `layers/00_FUTURE_OWNERSHIP_MANIFEST.md` | Tier 1 — ownership + cross-layer governance |
| `layers/00_FUTURE_ARCHITECTURE_RULES.md` | Tier 1 — قَواعِد كل future + dependency direction |
| `layers/00_INITIAL_LAYER_MAP.md` | Tier 1 — Closed by Default + 8 layers |
| `layers/00_CROSS_CUTTING_PRIMITIVES_*` | Tier 1 — Eventing + Reliability primitives |
| `layers/[N]/future/00_*_future_architecture.md` | Tier 2 — architecture لكل طبقة |
| `layers/[N]/future/01_*_implementation_blueprint.md` | Tier 2 — blueprint لكل طبقة |
| `audit/batch_*_closure.md` + `audit/final_readiness_gate.md` | Closures + verdicts |
| `RenewedProject/reports/decisions/baseline/A1-J25` | 25 baseline tooling decisions |
| `RenewedProject/reports/decisions/manifest_closures/01-04` | 4 Manifest §7.1 closures |
| `RenewedProject/reports/policies/01_legacy_code_policy.md` | Legacy code read-only policy |

> أَيّ تَعارُض بين هذه الـ reports وأَيّ من المصادر أعلاه يُحْسَم بحَسَب `Architecture Rules §10`.

---

## 5. الحالة

| العنصر | الحالة |
|--------|--------|
| Roadmap structure | ✅ مُنجَز |
| Master Roadmap | ✅ مَكتوب |
| Phase Dependencies | ✅ مَكتوب |
| Migration Strategy | ✅ مَكتوب |
| Carry-Forward Tripwires | ✅ مَكتوب |
| Risk Register | ✅ مَكتوب |
| Acceptance Gates | ✅ مَكتوب |
| 11 Phase files | ✅ مَكتوبَة |
| Research evidence files | ✅ مَكتوبَة |

---

## 6. القَرارات — كلها مُغلَقَة ✅

| # | السؤال | الحالة | Resolution |
|---|--------|--------|------------|
| Q-01 | legacy SQLite data في Phase 10؟ | 🟢 CLOSED 2026-05-07 | لا — `decisions/user_overrides/01_q01_no_legacy_data.md` |
| Q-02 | acceptance لـ II-01..II-13؟ | 🟢 CLOSED 2026-05-07 | نعم — `decisions/user_overrides/02_q02_implicit_inferences_accepted.md` |

> **Phase 0 جاهز للبَدء**.

---

> **التاريخ**: 2026-05-07.
> **الكاتِب**: Auditor (تَفويض من المستخدم لكِتابَة الـ Roadmap بَعد رفض النسخة السابِقَة).
