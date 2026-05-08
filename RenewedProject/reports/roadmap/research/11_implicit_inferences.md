# 11 — Implicit Inferences (الاستِنتاجات الضِمنية)

> **🟢 STATUS (2026-05-07): ALL 13 INFERENCES (II-01 → II-13) ACCEPTED BY USER**.
>
> See [`decisions/user_overrides/02_q02_implicit_inferences_accepted.md`](../../decisions/user_overrides/02_q02_implicit_inferences_accepted.md).
>
> **II-10 specifically resolved Path B (no legacy data)** — see [`decisions/user_overrides/01_q01_no_legacy_data.md`](../../decisions/user_overrides/01_q01_no_legacy_data.md).
>
> هذا الملف الآن = **historical record of inferences** (canonical post-acceptance).

---

> **هذا الملف الأَهم في `research/`**.
>
> كل قَرار في الـ Roadmap **لم يُذكَر صَراحَةً** في ملفات المستقبل، لكن استَنتَجته من تَركيب أَدِلَّة، **مُعلَن هنا**.

---

## ما هو "Implicit Inference"؟

استنتاج يَستوفي شَرطَين:
1. **ليس مَذكوراً صَراحَةً** في ملفات المستقبل / governance / baseline.
2. **استَنتَجته** من تَركيب أَدِلَّة من ملفات مُتَعَدِّدَة.

كل inference قابل للنقد + يَحتاج موافَقَة المستخدم لو يُؤَثِّر على الـ Roadmap.

---

## II-01: Implementation Phase Numbering Scheme (0-10)

### الاستِنتاج

تَقسيم الـ Implementation Roadmap إلى **11 phases** مُرَقَّمَة 0-10:
- Phase 0: Workspace Setup
- Phase 1: Cross-Cutting Primitives
- Phase 2: Configuration & Identity
- Phase 3: Logging & Diagnostics
- Phase 4: Database
- Phase 5: Business Logic
- Phase 6: Services & Jobs
- Phase 7: Communication
- Phase 8: UI
- Phase 9: Lifecycle Composition
- Phase 10: Cutover

### لماذا ضِمني؟

- **Manifest §9** يَستَخدِم ترتيب future docs (NOT implementation).
- **Architecture Rules §2** يُحَدِّد dependency direction (NOT phase numbering).
- **plan.md §2.1** يَستَخدِم Wave naming (للـ review، NOT للـ code).
- **Lifecycle §9** يَستَخدِم Phase 0-9 لِلـ **runtime boot**، NOT implementation.

### الأَدِلَّة الداعِمَة

- `00_FUTURE_ARCHITECTURE_RULES.md §2.2` (Cross-Cutting قَبل verticals).
- `00_FUTURE_OWNERSHIP_MANIFEST.md §9.1` (Database/Configuration first).
- `plan.md §2.1` Wave 1-6.
- Each blueprint's Build Sequencing.

### البَدائل

- استِخدام Wave naming (W1-W6) بَدَلاً من Phase numbering.
- استِخدام Lifecycle's Phase 0-9 numbering (يُسَبِّب اِلتِباس بَين runtime + implementation).

### الأَثَر إذا رُفِض

سأُعيد تَسمية الـ Roadmap (مَثَلاً Wave-based) دون تَغيير الترتيب الفِعلي.

---

## II-02: Phase 10 (Cutover) ليس مَذكوراً في أَيّ blueprint

### الاستِنتاج

Phase 10 = end-to-end verification + legacy `Code/` disposition.

### لماذا ضِمني؟

لا blueprint يَحوي "Cutover" كـ phase. كل blueprint يَنتَهي بـ:
- Database §16.1 step 11: «Cutover readiness review».
- Services §28: لا "Cutover" step (Step 20 = "Migration cutover" but specifically per-Services).
- Communication §28: لا "Cutover".
- UI §28: steps 23-25 = compatibility retirement (مُختَلِف عن cutover).
- Lifecycle §29: لا "Cutover".

### الأَدِلَّة الداعِمَة

- `policies/01_legacy_code_policy.md` Rule-1 (Code/ read-only forever).
- `audit/final_readiness_gate.md §6.5` (10 tripwires يَحتاجون verification نهائي).
- `06_acceptance_gates.md §3` (Final Cutover Gate).

### البَدائل

- Cutover = جزء من Phase 9 (Lifecycle) بَدَلاً من phase منفصلة.

### الأَثَر إذا رُفِض

سأَدمج Cutover في Phase 9 (Lifecycle integration). لكن أَنصَح بـ phase منفصلة لأنه يَحتاج end-to-end verification + 24-hour monitoring.

---

## II-03: Phase 0 (Workspace Setup) ليس مَذكوراً في blueprints

### الاستِنتاج

Phase 0 = `pyproject.toml` + git init + dependencies install + tooling + skeleton + CI baseline.

### لماذا ضِمني؟

- لا blueprint يَتَحَدَّث عن `pyproject.toml`.
- baseline 25 ملفات تَفترِض `pyproject.toml` موجود لكن لا تُحَدِّد متى يُنشَأ.
- Cross-Cutting §25.2 step 0 = "Static check baseline in WARNING mode" — يَفتَرِض workspace.

### الأَدِلَّة الداعِمَة

- baseline A1-J25 (كل واحد يَحوي pin format `>=X,<Y` يَفتَرِض pyproject.toml).
- `decisions/baseline/I24_pre_commit.md` يَفتَرِض `.pre-commit-config.yaml` في root.
- `02_database/future/01_*.md §16.1 step 1`: «PostgreSQL test harness» — يَفتَرِض CI موجود.

### البَدائل

- Phase 0 = جزء من Phase 1 (Cross-Cutting) بَدَلاً من phase منفصلة.

### الأَثَر إذا رُفِض

سأَدمج Workspace Setup في Phase 1.

---

## II-04: Phase 5 (BL) parallel-eligible مع Phase 4 (Database) و Phase 3 (Logging)

### الاستِنتاج

BL Phase + Database Phase + Logging Phase **parallel-eligible** بَعد Phase 2 (Configuration).

### لماذا ضِمني؟

- لا blueprint يَقول "BL parallel-eligible".
- ضمني من `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md §3.11` («BL لا يَستَهلِك primitives مباشرة»).
- ضمني من `03_business_logic/future/01_*.md §22.1 step 11` («Application Service composition بَعد BL + Repository»).
- ضمني من `02_database/future/00_*.md §4.2` line 120 (Database لا يَستورد Logging).

### الأَدِلَّة الداعِمَة

- `03_business_logic/future/00_*.md §3` (BL pure functions، لا Repository imports).
- `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md §3.11` (BL doesn't consume primitives).
- `00_FUTURE_ARCHITECTURE_RULES.md §2.1` (BL → Database one-direction، NOT BL ← Logging).

### البَدائل

- Sequential ordering (3 → 4 → 5) — أَبسَط لكن أَطوَل.
- Sequential ordering (5 → 4 → 3) — لا dependency on order between Logging/Database/BL at coding time.

### الأَثَر إذا رُفِض

سأَجعَل Phases 3, 4, 5 sequential — لا تَأثير على correctness، فقط total time-to-market.

---

## II-05: Logging Phase 3 لا يَفرِض ordering مع Database Phase 4 (coding-time)

### الاستِنتاج

Logging Phase 3 + Database Phase 4 = **parallel-eligible** عند coding-time. **NOT sequential**.

### لماذا ضِمني؟

- Database `audit_log.failure` يُنشَر عبر injected `EventPublisher` Protocol من Phase 1 (Cross-Cutting).
- Logging يَشترك عبر injected `EventSubscriber` Protocol من Phase 1.
- لا coding-time import من Database → Logging أَو العَكس.
- Wiring الفِعلي = Phase 9 composition root (per `07_lifecycle/future/01_*.md §29.2 step 11+`).

### الأَدِلَّة الداعِمَة

- `02_database/future/00_database_future_architecture.md §4.2` line 120: «Database publishes via injected `EventPublisher`; Logging consumes via injected `EventSubscriber`. Database does NOT call `event_bus.publish(...)` directly».
- `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md §6.5` (Per-layer publisher restrictions — Database publishes ONLY db.health_degraded + audit_log.failure + change_log events; Logging is sink only).
- `07_lifecycle/future/01_lifecycle_implementation_blueprint.md §29.2 step 11` (`EventingComponent` wired at runtime Phase 4).

### البَدائل

- Sequential: Logging Phase 3 قبل Database Phase 4 (forces sequential — adds latency بدون coding-time benefit).
- Sequential: Database Phase 4 قبل Logging Phase 3 (alternative order — same lack of coding-time dependency).

### الأَثَر إذا رُفِض

سأَفرِض sequential ordering — total time-to-market أَطوَل بدون coding-time benefit.

> **مَلاحَظَة**: المنفذ السابِق ادَّعى "Logging Phase 3 قبل Database Phase 4" بناءً على runtime requirement (subscriber existence). لكن runtime ≠ coding-time. هذا الـ inference يُصَحِّح الادعاء.

---

## II-06: Cross-Cutting Steps 19-23 يُؤَجَّلون

### الاستِنتاج

Cross-Cutting Blueprint §25.2 steps 19-23 (integration hooks) **لا تُنَفَّذ في Phase 1**، بل تُؤَجَّل لِلـ phases الـ relevant:
- Step 19 (Logging hooks) → Phase 3.
- Step 20 (Lifecycle hooks) → Phase 9.
- Step 21 (Services hooks) → Phase 6.
- Step 22 (Communication hooks) → Phase 7.
- Step 23 (UI hooks) → Phase 8.

### لماذا ضِمني؟

- Cross-Cutting Blueprint §25.2 يُحَدِّد steps 19-23 dependencies على «Logging implementation» / «Lifecycle implementation» / «Services implementation» / «Communication implementation» / «UI implementation».
- لكن لا يَقول صَراحَة «هذه steps تُنَفَّذ في phase الـ layer الـ relevant».

### الأَدِلَّة الداعِمَة

- `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §25.2` lines 3561-3565 — dependencies columns صَراحَة تَذكُر «X implementation».
- Each layer's blueprint يَتَحَدَّث عن «consume Cross-Cutting» — يَفتَرِض Cross-Cutting موجود.

### البَدائل

- جَعل steps 19-23 جزءاً من Phase 1 — لكن Phase 1 لن يَنتَهي بدون كل verticals (cycle). غير قابل.

### الأَثَر إذا رُفِض

inference قابل بدون choice — Phase 1 لا يَستَطيع إكمال steps 19-23 بدون verticals.

---

## II-07: Cross-Cutting Steps 24-32 N/A (rewrite-from-scratch)

### الاستِنتاج

Cross-Cutting Blueprint §25.2 steps 24-32 (consumer migration + shim retirement) **N/A** في rewrite-from-scratch.

### لماذا ضِمني؟

- Cross-Cutting Blueprint §22.7: «No shim is target architecture».
- لكن Blueprint يَفتَرِض legacy code موجود يَحتاج migration. في rewrite-from-scratch، لا legacy في `src/`.

### الأَدِلَّة الداعِمَة

- `policies/01_legacy_code_policy.md` Rule-2 (لا copy-paste من Code/).
- `03_migration_strategy.md §5` (Cross-Cutting / Logging / UI / Lifecycle Compatibility Steps N/A).

### البَدائل

- لا بَدائل — هذا فِعلياً consequence مباشر للـ rewrite-from-scratch (per `policies/01_legacy_code_policy.md` Rule-2).

### الأَثَر إذا رُفِض

لا أَثَر (rewrite-from-scratch مُؤَكَّد بـ user policy).

---

## II-08: Logging Steps 25-30 N/A (rewrite-from-scratch)

### الاستِنتاج

Logging Blueprint §30.2 steps 25-30 (compatibility shim retirement + utils/logger.py removal) **N/A** في rewrite-from-scratch.

### لماذا ضِمني؟

نَفس II-07 — لا legacy في `src/`.

### الأَثَر إذا رُفِض

لا أَثَر.

---

## II-09: UI Steps 23-25 N/A (rewrite-from-scratch)

### الاستِنتاج

UI Blueprint §28.2 steps 23-25 (compatibility/legacy_remote_module removal + delete compatibility + decommission old theme) **N/A** في rewrite-from-scratch.

### لماذا ضِمني؟

نَفس II-07.

### الأَثَر إذا رُفِض

لا أَثَر.

---

## II-10: Database step 9 (SQLite → PostgreSQL migration) قابل للتَكييف

> **✅ RESOLVED 2026-05-07**: Path B (لا legacy data) — Step 9 N/A.
> See `decisions/user_overrides/01_q01_no_legacy_data.md`.

### الاستِنتاج

Database Blueprint §16.1 step 9 = «Migration dry-run (SQLite → PostgreSQL on staging)».

**في rewrite-from-scratch**:
- لو **توجد legacy data** → step 9 يَنتَقِل إلى Phase 10 (Cutover) كـ data migration. **(Path A — REJECTED by user 2026-05-07)**.
- لو **لا توجد legacy data** (مَشروع جَديد) → step 9 N/A. **(Path B — CHOSEN by user 2026-05-07)**.

### لماذا ضِمني؟

- Blueprint يَفتَرِض legacy data موجودة.
- في rewrite-from-scratch، قد يَكون أَو لا يَكون legacy data.
- `policies/01_legacy_code_policy.md` يَتَحَدَّث عن Code/ ولكن **لا يَذكُر legacy data خاصَّة**.

### الأَدِلَّة الداعِمَة

- `02_database/future/01_database_implementation_blueprint.md §16.1 step 9`.
- `02_database/future/01_database_implementation_blueprint.md §13.6` (Migration Phase 2: offline verification window).

### البَدائل

سؤال للمستخدم: هل توجد legacy data تَحتاج migration من SQLite إلى PostgreSQL؟

→ **هذا Q-01 المُعلَن في `01_master_roadmap.md §11`**.

### الأَثَر إذا رُفِض

سأُعَدِّل Phase 10 لِيَشمل أَو يَستَثني data migration حسب الجَواب.

---

## II-11: Lifecycle Steps 29-36 N/A (rewrite-from-scratch)

### الاستِنتاج

Lifecycle Blueprint §29.2 steps 29-36 (legacy `main.py` extraction + retirement gates + delete `compatibility/`) **N/A** في rewrite-from-scratch.

### لماذا ضِمني؟

- Lifecycle Blueprint §29.2 steps 29-36 تَفتَرِض legacy `main.py` موجود في `src/` ويَحتاج retirement.
- في rewrite-from-scratch، لا legacy `main.py` في `src/`.

### الأَدِلَّة الداعِمَة

- `policies/01_legacy_code_policy.md` Rule-2.
- `03_migration_strategy.md §5`.

### الأَثَر إذا رُفِض

لا أَثَر (rewrite-from-scratch مُؤَكَّد).

---

## II-12: Services Step 20 N/A (rewrite-from-scratch)

### الاستِنتاج

Services Blueprint §28 step 20 (Migration cutover) **N/A** في rewrite-from-scratch.

### لماذا ضِمني؟

- Services §28 step 20 = legacy migration step (per blueprint).
- في rewrite-from-scratch، لا legacy Services migration needed.

### الأَدِلَّة الداعِمَة

- `policies/01_legacy_code_policy.md` Rule-2.

### الأَثَر إذا رُفِض

لا أَثَر.

---

## II-13: Communication Steps 16-17 N/A (rewrite-from-scratch)

### الاستِنتاج

Communication Blueprint §28 step 16 (Legacy /rpc compatibility shim) + step 17 (_RemoteModule removal gate) **N/A** في rewrite-from-scratch.

### لماذا ضِمني؟

- Step 16 = legacy /rpc shim — لا /rpc legacy في `src/`.
- Step 17 = _RemoteModule removal — لا _RemoteModule في `src/`.

### الأَدِلَّة الداعِمَة

- `policies/01_legacy_code_policy.md` Rule-2.
- `04_communication/future/00_*.md §10.2` (_RemoteModule REMOVED from future).

### الأَثَر إذا رُفِض

لا أَثَر.

---

## مُلَخَّص

| # | Inference | الأَثَر إذا رُفِض |
|---|-----------|--------------------|
| II-01 | Phase numbering 0-10 | إعادة تَسمية فقط |
| II-02 | Phase 10 منفصلة | دمج في Phase 9 |
| II-03 | Phase 0 منفصلة | دمج في Phase 1 |
| II-04 | Phase 5 parallel مع Phase 4 + Phase 3 | sequential — لا أَثَر correctness |
| II-05 | Logging Phase 3 لا يَفرِض ordering مع Database 4 | force sequential — أَطوَل بدون benefit |
| II-06 | Cross-Cutting steps 19-23 مُؤَجَّلَة | inference قابل بدون choice |
| II-07 | Cross-Cutting steps 24-32 N/A | لا أَثَر (rewrite confirmed) |
| II-08 | Logging steps 25-30 N/A | لا أَثَر |
| II-09 | UI steps 23-25 N/A | لا أَثَر |
| II-10 | Database step 9 cutover-dependent | يَتَطَلَّب جَواب من المستخدم (Q-01) |
| II-11 | Lifecycle steps 29-36 N/A | لا أَثَر |
| II-12 | Services step 20 N/A | لا أَثَر |
| II-13 | Communication steps 16-17 N/A | لا أَثَر |

**✅ Q-01 + Q-02 ANSWERED 2026-05-07** — see `decisions/user_overrides/01_q01_no_legacy_data.md` + `02_q02_implicit_inferences_accepted.md`.

---

> **التاريخ**: 2026-05-07.
> **الحالة**: 13 implicit inferences **CANONICAL** (all accepted by user). II-10 resolved Path B (no legacy data).
