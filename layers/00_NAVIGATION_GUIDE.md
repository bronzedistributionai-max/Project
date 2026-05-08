# 00 — Navigation Guide (نقطة الدخول للوثائق)

> **الغَرَض**: من أَين أَبدأ القراءَة حَسَب السؤال؟
> ليس تَحليل جَديد. ليس فِهرِس مُكَرَّر. ليس preservation summary.
> هَدَفه الوَحيد: **توجيه القارئ الجَديد إلى المَكان الصَحيح في 4 خطوات أو أَقل**.

> **⚠️ Important — historical/superseded text inside docs (Updated 2026-05-07 / Batch 19I)**:
> Some sections inside `current/` reports + this Navigation Guide + helper docs (`00_current_quality_review.md`, etc.) contain text that was accurate when written but has been **superseded by later batches** (Batches 1-19I). Where a section makes a claim that contradicts the latest Manifest entry, Architecture Rules, layer future doc, or batch closure report, **the latest closure annotation wins**.
>
> **Source-of-truth priority** (per Architecture Rules §10 + this Navigation Guide §6):
> 1. **`layers/00_FUTURE_OWNERSHIP_MANIFEST.md`** — authoritative for ownership + cross-layer governance.
> 2. **`layers/00_FUTURE_ARCHITECTURE_RULES.md`** — authoritative for `future/` design rules.
> 3. **`layers/00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md` + `_IMPLEMENTATION_BLUEPRINT.md`** — authoritative for Eventing + Reliability primitives + supporting Protocol contracts + EventNames closed list.
> 4. **`layers/[layer]/future/`** — authoritative for layer-specific design + acceptance criteria.
> 5. **`audit/batch_*_closure.md`** — authoritative for closure decisions (latest closure supersedes earlier closures + earlier inline text).
> 6. **`current/` reports** — descriptive of current behavior (not future-state authority).
> 7. **`IDEA.md`** — philosophy (consulted when higher tiers are silent).
>
> If you read inline text inside any doc that contradicts a later closure, treat the inline text as historical and consult the closure annotation.

---

## 1. اِقرأ هذه أَوَّلاً (الـ 6 ملفات العُليا — post-Batch-19I)

```
1. IDEA.md                                                      ← الفلسفة العامَّة
2. layers/00_INITIAL_LAYER_MAP.md                               ← خريطة الطبقات + Closed by Default
3. layers/00_FUTURE_OWNERSHIP_MANIFEST.md                       ← قَواعِد ownership (authoritative — Tier 1)
4. layers/00_FUTURE_ARCHITECTURE_RULES.md                       ← قَواعِد الـ future/ design (authoritative — Tier 1)
5. layers/00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md    ← Eventing + Reliability primitives architecture
6. layers/00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md ← Cross-Cutting blueprint + EventNames closed list (§7.4.1)
```

**Optional (historical context only — superseded for governance per the warning block above)**:
```
- layers/00_current_quality_review.md  ← `current/` quality baseline at review time (HISTORICAL — pre-Batch-1)
```

> **القراءَة بهذا الترتيب** تُعطيك الفِكرَة الكامِلَة في حَوالي 45-75 دَقيقَة post-Batch-19I (was 30-45 dقيقة pre-Batch-1 when only 4 files existed).
>
> **Then layer-specific reading**: `layers/[N]_[name]/future/00_*_future_architecture.md` + `01_*_implementation_blueprint.md` for the layer you're working on.

---

## 2. حَسَب الهَدَف — ابدأ من هنا

| إذا تُريد فَهم... | اِبدأ من |
|---|---|
| فلسفة المشروع | `IDEA.md` |
| مَسؤوليات الطبقات + ما لا تَفعَله كل طبقة | `layers/00_INITIAL_LAYER_MAP.md` |
| هل `current/` جاهز؟ ما المشاكل العابِرَة؟ | `layers/00_current_quality_review.md` |
| ownership قَبل بَدء future/ | `layers/00_FUTURE_OWNERSHIP_MANIFEST.md` |
| طبقة مُحَدَّدَة | `layers/[N]_[name]/current/00_index.md` ثم preservation summary |
| **import pipeline** | Services + Database + UI + Business Logic (انظر §3 Route C) |
| **notifications** | Business Logic + Services + UI + Database |
| **audit / forensics** | Database + Logging + Ownership Manifest §4.1 |
| **scope / identity / RPC isolation** | Configuration + Communication + Database |
| **health / metrics / diagnostics** | Logging + Communication + Lifecycle |
| **boot / shutdown / single-instance** | Lifecycle (07) |
| **logging + Sentry + redaction** | Logging & Diagnostics (08) |
| **secrets + token at-rest** | Configuration §1.2 + Communication §1.7 + Manifest §4.4 |
| **RPC server + client + pairing + TLS** | Communication (04) |
| **soft delete + tombstones + undo** | Database §1.1-1.4 |
| **circuit breaker** | Manifest §4.2 (Reliability primitive، owner مَفتوح) |

---

## 3. طُرُق القراءَة حَسَب المُهِمَّة (Routes)

### Route A — أُريد كِتابَة `future/`
1. `00_FUTURE_OWNERSHIP_MANIFEST.md` ← أَوَّلاً (canonical ownership rules).
2. `00_current_quality_review.md` ← لِفَهم الفَجوات.
3. preservation summary للطبقة المُستَهدَفَة (آخِر تَقرير في كل `[layer]/current/`).
4. `[layer]/current/boundary_violations.md` (تَقرير الحُدود).
5. `[layer]/current/weaknesses.md`.
6. `[layer]/current/invariants_and_contracts.md` (إن وُجِد).

### Route B — أُريد إِصلاح bug
1. `[layer]/current/known_issues_active.md` ← هل المُشكِلَة مَعروفَة؟
2. `[layer]/current/known_issues_fixed.md` ← هل سَبَقَت إِصلاحها (regression)؟
3. التَقرير السلوكي الـ relevant (مَثَلاً `06_daily_reset_flow.md` لو bug في daily reset).
4. preservation summary للتَأَكُّد من invariants.
5. الكود نَفسه (مَصدَر الحَقيقَة عند الخِلاف).

### Route C — أُريد فَهم feature يَعبُر طبقات
1. `[primary_layer]/current/00_index.md` ← خريطة الطبقة.
2. `consumers.md` في كل طبقة مُتَأَثِّرَة ← من يَستَهلِك من؟
3. التَقارير السلوكية الـ relevant.
4. `invariants_and_contracts.md` لِفَهم الـ contracts.
5. `boundary_violations.md` لِمَعرِفَة الكَسور التَاريخية.

### Route D — أُريد التَنقُّل بَين الطبقات لـ cross-layer concern
1. `00_FUTURE_OWNERSHIP_MANIFEST.md §4` ← ownership decision لكل cross-layer item.
2. `00_FUTURE_OWNERSHIP_MANIFEST.md §5` ← cross-layer invariants table.
3. `00_current_quality_review.md §4` ← consistency check.

### Route E — أُريد فَهم سَريع لطبقة (لا تَفصيل)
1. `[layer]/current/00_index.md` (5 دَقائق).
2. `[layer]/current/01_overview.md` (10 دَقائق).
3. preservation summary §1 (invariants فقط).

---

## 4. خريطة الطبقات السَريعَة

| الطبقة | المُجَلَّد | preservation summary |
|--------|----------|----------------------|
| UI | `01_ui/current/` | `31_ui_current_preservation_summary.md` |
| Database | `02_database/current/` | `29_database_current_preservation_summary.md` |
| Business Logic | `03_business_logic/current/` | `15_business_logic_current_preservation_summary.md` |
| Communication | `04_communication/current/` | `17_communication_current_preservation_summary.md` |
| Services & Jobs | `05_services_and_jobs/current/` | `20_services_and_jobs_current_preservation_summary.md` |
| Configuration & Identity | `06_configuration_and_identity/current/` | `19_configuration_and_identity_current_preservation_summary.md` |
| Lifecycle | `07_lifecycle/current/` | `16_lifecycle_current_preservation_summary.md` |
| Logging & Diagnostics | `08_logging_and_diagnostics/current/` | `16_logging_and_diagnostics_current_preservation_summary.md` |

كل طبقة تَحوي:
- `00_index.md` — فِهرِس داخلي.
- `01_overview.md` — overview.
- 02-N — تَقارير ملفات + behavioral.
- `consumers.md` — من يَستَهلِك.
- `boundary_violations.md` — الكَسور.
- `known_issues_active.md` + `known_issues_fixed.md`.
- `strengths.md` + `weaknesses.md`.
- preservation summary (آخِر تَقرير، يَحوي Closure Note).

---

## 5. أَين لا تَنظُر

> **⚠️ Updated 2026-05-07 (BIR-MINOR-008 / Batch 19H)**: the original line below stated `[layer]/future/` was empty. **This is no longer true** — all 8 layers' `future/` directories now contain authoritative architecture + implementation blueprint documents (Cross-Cutting + Database + Business Logic + Communication + Services & Jobs + Configuration & Identity + Lifecycle + Logging & Diagnostics). Future docs ARE decision-bearing per Manifest §9 ordering. The stale "all empty" wording is preserved below for historical record + replaced by the corrected guidance.

- ~~**`[layer]/future/`** — كُلّها فارِغَة. لم يُبدَأ أَيّ تَصميم future. لا تَتَوَقَّع وُجود قَرارات architecture فيها.~~ **(SUPERSEDED 2026-05-07)** — `[layer]/future/` directories are now populated and authoritative. Specifically: `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md` + `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md` + `[layer]/future/00_*_future_architecture.md` + `[layer]/future/01_*_implementation_blueprint.md` for each of the 8 layers. These are decision-bearing post-Batch-1 through post-Batch-19H. Consult them for canonical future-state contracts, ownership decisions, and acceptance criteria.
- **`03_business_logic/current/_drafts/`** — مُسَوَّدات قَديمَة، **غير-مُعتَمَدَة**. المُحتَوى المفيد دُمِجَ في الـ canonical `03_business_logic/current/00_index.md` … `15_business_logic_current_preservation_summary.md`. **لا تَستَخدِمها كمَصدَر canonical تحت أي ظرف**. **Tooling / audit / glob exclusion (Batch 19I — F-007)**: any tool, glob pattern, AI-driven audit, or canonical-content scan MUST exclude `layers/03_business_logic/current/_drafts/**` from results. The folder is preserved on disk for historical reference only — NOT for content consumption. If a glob matches files inside `_drafts/`, the glob is misconfigured. Recommended exclusion patterns: `--exclude '**/03_business_logic/current/_drafts/**'` or equivalent for the tool in use.
- **مُجَلَّد `Code/build/`** (legacy: `Trademark/build/` pre-rename) — PyInstaller artifacts، لا توثيق.
- **مُجَلَّد `Code/dist/`** (legacy: `Trademark/dist/` pre-rename) — مَنتَجات بِناء.

---

## 6. عند الخِلاف — مَصدَر الحَقيقَة

> **⚠️ Updated 2026-05-07 (BIR-MAJOR-006 + BIR-MINOR-008 / Batch 19H)**: this hierarchy was authored before `future/` directories were populated. Post-Batch-19H, the canonical hierarchy below distinguishes (1) current behavior verification (code + current/ describe reality), (2) future governance (Manifest + Architecture Rules + Layer Map + future/ designs decide future state), and (3) interpretation aids (IDEA.md). The 6-tier hierarchy in `00_FUTURE_ARCHITECTURE_RULES.md §10` is the canonical source-of-truth ranking for `future/` design conflicts; the rules below are operational shortcuts that align with §10.

التَرتيب الهَرَمي عند تَناقُض المَصادر (post-Batch-19H — aligned with Architecture Rules §10):

**For "what is the CURRENT behavior?" questions**:
1. **الكود الفِعلي** في `Code/` (the actual code is the arbiter for current behavior).
2. **`current/` reports + preservation summaries** (descriptive of current behavior; subordinate to code if mismatch found).

**For "what is the FUTURE-state design / ownership / contract?" questions**:
3. **`00_FUTURE_OWNERSHIP_MANIFEST.md`** — **authoritative for ownership and cross-layer governance** (per Architecture Rules §6 "Manifest يَعلو" + §10 Tier 1).
4. **`00_FUTURE_ARCHITECTURE_RULES.md`** — authoritative for architecture rules every `future/` must follow (Tier 1).
5. **`00_INITIAL_LAYER_MAP.md`** — layer responsibilities + Closed by Default (Tier 1, subordinate to Manifest on ownership).
6. **`[layer]/future/00_*_future_architecture.md`** + **`[layer]/future/01_*_implementation_blueprint.md`** — authoritative for the layer's own design + acceptance criteria (Tier 2 — cannot override Manifest ownership).

**For interpretation / philosophy**:
7. **`IDEA.md`** — project philosophy (Tier 3; consulted when higher tiers are silent).

> لو `current/` يَدَّعي شَيئاً يُخالِف الكود → الكود أَولى (current behavior verification).
> لو طبقتان تَختَلفان حَول ownership → Manifest §4 يَحسِم (future-state governance authority).
> لو وَظيفَة لا تَدخُل صَراحَة في مَسؤولية طبقة → خارج الطبقة افتِراضياً (Closed by Default).
> لو layer's own future design appears to override Manifest ownership → Manifest wins; reframe the layer's design OR propose Manifest amendment first (per Architecture Rules §6 + §10.3 + §10.4 example A).

---

## 7. أَسئِلَة شائِعَة سَريعَة

**س: من أَين أَبدأ لو لم أَعمَل على المشروع من قَبل؟**
ج: اِقرأ §1 (4 ملفات عُليا) بالترتيب. ثم اختَر طبقة مُهِمَّة لِسؤالك من §2.

**س: لِماذا 171 ملف توثيق؟**
ج: 8 طبقات × ~20 تَقريراً متوسط. الفِهرس الداخلي لكل طبقة (`00_index.md`) يُحَدِّد ما تَحتاج قِراءَته.

**س: لو أُريد تَعديل feature، أَين أَبدأ؟**
ج: Route B (bug fix) أو Route C (cross-layer feature) في §3.

**س: ما الـ `_drafts/` في 03_business_logic؟**
ج: مُسَوَّدات قَديمَة. **لا تَستَخدِمها**. الـ canonical في 00-15.

**س: هل يَجوز بَدء `future/` الآن؟**
ج: ~~لا — ينتظر اعتِماد `00_FUTURE_OWNERSHIP_MANIFEST.md` صَريحاً.~~ **(SUPERSEDED 2026-05-07 — BIR-MINOR-008 / Batch 19H)**: Manifest was approved + Batches 1 through 19H executed. `future/` directories are populated and authoritative for all 8 layers. The original answer applies only to the historical pre-Manifest state. Current canonical future-state contracts live in `[layer]/future/00_*_future_architecture.md` + `[layer]/future/01_*_implementation_blueprint.md` files.

**س: ownership غامِض لِملف مُحَدَّد؟**
ج: تَحَقَّق من Manifest §4 (18 ownership decisions) ثم §5 (invariants table).

---

## 8. الخُلاصَة

```
4 ملفات عُليا  →  ابدأ هنا
8 طبقات       →  كل طبقة لها 00_index + preservation summary
5 routes      →  حَسَب المُهِمَّة (future / bug / feature / cross-layer / overview)
1 hierarchy   →  الكود > current/ > Manifest > Layer Map > IDEA
```

> **هذا الملف لا يَحوي تَحليلاً جَديداً. يَحوي تَوجيهاً فقط.**
> لو احتَجت تَفصيلاً، اتَّبِع الروابط أعلاه.
