# 01 — Master Implementation Roadmap

> Roadmap لِبِناء **RenewedProject** من الصِفر بَناءً على دراسة موَثَّقَة لكل blueprints + governance.
> **كل قَرار له file:line citation**. **الاستِنتاجات الضِمنية مُعلَنَة في** [`research/11_implicit_inferences.md`](research/11_implicit_inferences.md).

---

## 1. النَهج: Rewrite-from-Scratch

### 1.1 القَرار

`RenewedProject/src/` يُكتَب من الصِفر. `Code/` legacy = read-only reference.

### 1.2 المَصادر

- `RenewedProject/reports/policies/01_legacy_code_policy.md` Rule-2 (لا copy-paste).
- `RenewedProject/reports/policies/01_legacy_code_policy.md` Rule-3 (legacy لا يَفرِض المستقبل).
- `layers/IDEA.md:80`: «الهدف: ليس اختراع نظام جديد، بل إعادة ترتيب نفس المعرفة بشكل أنظف».

### 1.3 المُبَرِّر

- Architecture stack مُختَلِف جَوهَرياً عن الـ legacy:
  - Database: SQLite → PostgreSQL 16 (per `decisions/baseline/A2_postgresql.md` + `layers/02_database/future/00_database_future_architecture.md §6.2`).
  - HTTP: ad-hoc → FastAPI (per `decisions/manifest_closures/01_fastapi_closure.md` + `decisions/baseline/C8_fastapi.md`).
  - DI: sys.modules monkey-patch (`_RemoteModule`) → typed Gateway pattern (per `layers/04_communication/future/00_communication_future_architecture.md §10.2`).
  - Config: ad-hoc DEFAULTS scattered → typed Registry (per `layers/06_configuration_and_identity/future/01_configuration_identity_implementation_blueprint.md §5`).
- Strangler Fig parallel-running غير مُجدٍ (architecture stack divergence).

---

## 2. Source-of-Truth Hierarchy

| Tier | المَصدر | السُلطة |
|------|---------|---------|
| Tier 1 | `layers/00_FUTURE_OWNERSHIP_MANIFEST.md` | ownership + cross-layer governance |
| Tier 1 | `layers/00_FUTURE_ARCHITECTURE_RULES.md` | قَواعِد كل future + dependency direction |
| Tier 1 | `layers/00_INITIAL_LAYER_MAP.md` | Closed by Default + 8 layers |
| Tier 1 | `layers/00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md` + `_IMPLEMENTATION_BLUEPRINT.md` | Eventing + Reliability + EventNames closed list |
| Tier 2 | `layers/[N]/future/00_*_future_architecture.md` | architecture لكل طبقة |
| Tier 2 | `layers/[N]/future/01_*_implementation_blueprint.md` | blueprint لكل طبقة |
| Tier 2 | `layers/[N]/current/[N]_*_preservation_summary.md` | invariants لِحفظها |
| Tier 3 | `layers/IDEA.md` | فلسفة |

**Source**: `layers/00_FUTURE_ARCHITECTURE_RULES.md §10.2` (lines 210-227).

---

## 3. Foundational Principles

### 3.1 Principle-1: Governance Precedence

كل قَرار في الـ Roadmap يَلتَزِم بـ Tier 1 سُلَّماً.

**Source**: `layers/00_FUTURE_ARCHITECTURE_RULES.md §10.3`.

### 3.2 Principle-2: Build Sequencing per Blueprint

كل phase تَتْبَع Build Sequencing من blueprint الـ relevant.

| Implementation Phase | Source Section | عَدَد steps |
|----------------------|----------------|-------------|
| Phase 0 (Workspace) | implicit (II-03) | n/a |
| Phase 1 (Cross-Cutting) | `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §25.2` lines 3538-3574 | steps **0-18** (19 steps) |
| Phase 2 (Configuration) | `06_configuration_and_identity/future/01_*.md §20.1` lines 1995-2011 | steps **1-15** (15 steps) |
| Phase 3 (Logging) | `08_logging_and_diagnostics/future/01_*.md §30.2` lines 4418-4454 | steps **0-19** (20 steps; 20-23 wiring deferred to Phases 4/6/7/9; 24-30 N/A in rewrite) |
| Phase 4 (Database) | `02_database/future/01_*.md §16.1` lines 1342-1381 | steps **1-11** (11 steps; step 9 conditional per Q-01) |
| Phase 5 (Business Logic) | `03_business_logic/future/01_*.md §22.1` lines 2183-2199 | steps **1-10** (step 11 → Phase 6; steps 12-14 cross-phase) |
| Phase 6 (Services & Jobs) | `05_services_and_jobs/future/01_*.md §28` lines 4084-4360 | 20 steps |
| Phase 7 (Communication) | `04_communication/future/01_*.md §28` lines 3925-4205 | 20 steps |
| Phase 8 (UI) | `01_ui/future/01_*.md §28.2` lines 4458-4488 | steps **0-22** (steps 23-25 N/A in rewrite per II-09) |
| Phase 9 (Lifecycle) | `07_lifecycle/future/01_*.md §29.2` lines 4034-4076 | steps **0-28** (steps 29-36 = legacy retirement N/A in rewrite) |
| Phase 10 (Cutover) | implicit (II-02) | end-to-end + cutover |

> **CRITICAL**: Cross-Cutting **Step 0** (Static check baseline in WARNING mode، per `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md:3542`) **يَتِم في Phase 0**، NOT Phase 1. تَفصيل في `phases/phase_00_workspace_setup.md`.

### 3.3 Principle-3: Behavior Preservation

كل phase تَنتَهي بـ tests تُثبِت أن invariants من `current/preservation_summary` مَحفوظَة.

**Source**:
- `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §25.1` (lines 3529-3537).
- `00_FUTURE_ARCHITECTURE_RULES.md §4.5` (Acceptance Criteria).

### 3.4 Principle-4: Static Checks WARNING → ERROR

كل static check يَبدَأ بـ **WARNING mode** + يُرَقَّى إلى **ERROR mode** بَعد consumer migration.

**Source**: `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §23` (full section).

### 3.5 Principle-5: Per-Step Commit + CI Green

كل step في phase = commit مستقل + CI passing قبل الانتقال.

**Source**: `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §25.3`.

### 3.6 Principle-6: Implementation Phases ≠ Runtime Boot Phases

| | Implementation (هذا الـ Roadmap) | Runtime Boot (`07_lifecycle/future/00_*.md §9`) |
|---|---------------------------------|----------------------------------------------|
| Phase numbering | 0-10 (11 phases) | 0-9 (10 phases) |
| المَعنى | "بأَيّ ترتيب نَكتُب الكود" | "كَيف يَبوت التطبيق في production" |
| Phase 1 معنى | نَكتُب Cross-Cutting code | Minimal Logging boots |
| Phase 4 معنى | نَكتُب Database code | Cross-Cutting `start()` |
| Phase 9 معنى | نَكتُب Lifecycle composition root | Readiness TRUE |

**Source**:
- Runtime: `07_lifecycle/future/00_lifecycle_future_architecture.md §9` (10 boot phases).
- Implementation: implicit inference II-01.

> **هذا تمييز جَوهَري**: مُجَلَّد `phases/` في هذا الـ Roadmap = Implementation phases. Runtime boot phases تُنَفَّذ كلها داخل Implementation Phase 9 (composition root).

### 3.7 Principle-7: Coding-Time Dependencies vs Runtime Wiring

dependency بين phases على coding-time = imports/contracts فقط. Runtime wiring (event subscription، dependency injection) يَتِم في Phase 9 composition root.

**مثال**:
- Database (Phase 4) **تَنشُر** `audit_log.failure` event عبر injected `EventPublisher` Protocol من Cross-Cutting Phase 1.
- Logging (Phase 3) **تَستَهلِك** الـ event عبر `EventSubscriber` Protocol.
- لكن **لا coding-time import** من Database → Logging أو العكس.
- Wiring الفِعلي (subscription) = Lifecycle composition root (Phase 9).

→ هذا يَعني Phase 4 **لا يَعتَمِد على Phase 3** عند coding-time. Phase 4 يَعتَمِد فقط على Phase 1 (Cross-Cutting) + Phase 2 (Configuration).

**Source**:
- `02_database/future/00_database_future_architecture.md §4.2` (Database publishes via injected EventPublisher).
- `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md §6.5` (Per-layer publisher restrictions).
- `07_lifecycle/future/01_lifecycle_implementation_blueprint.md §29.2` (composition root wires subscribers at Phase 9 step 11+).

### 3.8 Principle-8: Sub-Package Layout Convention (Mandatory Indexing)

> 🚨 **قاعِدَة حاكِمَة على كل phase — flat modules تحت `src/<layer>/` مَمنوعَة.**

كل layer في `src/` تُنَظَّم في **sub-packages مُسَمَّاة بالمَفهوم** — ليس flat modules تحت root الطبقة. كل sub-package = مَفهوم (concern) واحِد، حتى لو احتَوى ملفّاً واحِداً فقط. `src/<layer>/__init__.py` يُجَمِّع الـ public API من sub-packages لتَكون قَنَواة وَحيدَة لـ consumers خارِج الطبقة.

`tests/unit/<layer>/` يُطابِق نَفس البِنية (mirror).

**النَّمَط المُعتَمَد عبر Phases 1-5**:

| Phase | Layer | عَدَد sub-packages |
|-------|-------|---------------------|
| 1 | `shared_primitives/` | 5 (`contracts/` + `correlation/` + `events/` + `reliability/` + `threading/`) |
| 2 | `configuration/` | 10 (`cache/` + `contracts/` + `firstrun/` + `identity/` + `migration/` + `models/` + `provider/` + `registry/` + `role/` + `secrets/`) |
| 3 | `logging_diagnostics/` | 10+ (`bootstrap/` + `correlation/` + `diagnostics/` + `external/` + `health/` + `loggers/` + `markers/` + `metrics/` + `observers/` + `records/` + ...) |
| 4 | `database/` | 9 (`audit/` + `contracts/` + `dynamic_fields/` + `engine/` + `lifecycle/` + `migrations/` + `repositories/` + `schema/` + `search/`) |
| **5** | **`business_logic/`** | **8** (`contracts/` + 7 rule sub-packages) |

**سَبَب القاعِدَة**:
- مَسح `ls src/<layer>/` يَجِب أن يَكشِف **المَفاهيم** (concerns)، وليس **الملفّات**. الملفّات قابِلَة لِلنُمو؛ المَفاهيم ثابِتَة.
- مُطَوِّر يَنتَقِل بَين طَبقات يَتَوَقَّع نَفس النَّمَط.
- `tests/unit/<layer>/` يُطابِق src structure → pytest discovery + failures تُشير إلى المَكان الصَّحيح.
- Public API stable عند top-level → تَعديل internal layout لا يَكسِر consumers.

**Source**:
- المستخدم — رسالة 2026-05-08 (verbatim): «عملك جيد لكن لدي مشكلة مع الفهرسة. انظر باقي الفيزات كيف تمت فهرست ملفات الكود في اماكن مخصصة لها».
- `reports/policies/02_layer_layout_policy.md` (الصياغَة الكامِلَة + 7 قَواعِد + الاستِثناءات).
- `reports/roadmap/06_acceptance_gates.md §1.10` (الـ Universal Quality Gate الذي يَفرِض الفَحص).
- precedent: Phase 1 + Phase 2 + Phase 3 + Phase 4 (انظر الجَدول أَعلاه).

**الأَثَر على Phase 6+**: Services & Jobs / Communication / UI / Lifecycle / Cutover كلها تَلتَزِم. أَيّ phase تَكسِر القاعِدَة = phase لا تَستَطيع الإغلاق نَظيفاً (per `06_acceptance_gates.md §1.10`).

---

## 4. Phase Map (11 Implementation Phases)

| # | Phase | Source (file + section) | Coding-time deps |
|---|--------|--------------------------|---------------------|
| 0 | [Workspace Setup](phases/phase_00_workspace_setup.md) | implicit II-03 + `decisions/baseline/A1-J25` | none |
| 1 | [Cross-Cutting Primitives](phases/phase_01_cross_cutting_primitives.md) | `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §25.2` steps 1-18 | Phase 0 |
| 2 | [Configuration & Identity](phases/phase_02_configuration_identity.md) | `06_configuration_and_identity/future/01_*.md §20.1` steps 1-6 (foundation); steps 7-15 = cross-phase | Phase 1 |
| 3 | [Logging & Diagnostics](phases/phase_03_logging_diagnostics.md) | `08_logging_and_diagnostics/future/01_*.md §30.2` steps 0-19 | Phase 1 + Phase 2 |
| 4 | [Database](phases/phase_04_database.md) | `02_database/future/01_*.md §16.1` steps 1-11 | Phase 1 + Phase 2 |
| 5 | [Business Logic](phases/phase_05_business_logic.md) | `03_business_logic/future/01_*.md §22.1` steps 1-10 | Phase 2 |
| 6 | [Services & Jobs](phases/phase_06_services_jobs.md) | `05_services_and_jobs/future/01_*.md §28` steps 1-19 | Phase 1, 2, 4, 5 |
| 7 | [Communication](phases/phase_07_communication.md) | `04_communication/future/01_*.md §28` steps 1-20 | Phase 1, 2, 4, 6 |
| 8 | [UI](phases/phase_08_ui.md) | `01_ui/future/01_*.md §28.2` steps 0-22 | Phase 1, 2, 6 (+ Phase 7 stubs) |
| 9 | [Lifecycle Composition](phases/phase_09_lifecycle.md) | `07_lifecycle/future/01_*.md §29.2` steps 0-28 | Phase 1-8 |
| 10 | [Cutover](phases/phase_10_cutover.md) | implicit II-02 | Phase 1-9 |

> **Phase 3 (Logging) و Phase 4 (Database) و Phase 5 (BL) parallel-eligible** بَعد Phase 2 (Configuration) — لأن لا coding-time dependency بَينها (per Principle-7 + II-04).

> **CRITICAL**: Phase 4 **لا يَعتَمِد على Phase 3** عند coding-time. تَفصيل في `02_phase_dependencies.md §3` + `research/11_implicit_inferences.md II-05`.

تَفصيل dependency rationale + parallel rules + forbidden orderings في [`02_phase_dependencies.md`](02_phase_dependencies.md).

---

## 5. Universal Quality Gates

كل phase يَنتَهي بـ Universal Quality Gates التَفصيلية في [`06_acceptance_gates.md §1`](06_acceptance_gates.md).

ملخص:
- ✅ ruff check + ruff format passing.
- ✅ mypy strict على core packages.
- ✅ preservation tests passing (per `current/preservation_summary`).
- ✅ acceptance criteria tests passing (per blueprint § Acceptance).
- ✅ static checks per blueprint forbidden patterns.
- ✅ لم يُلمَس `Code/` legacy (per `policies/01_legacy_code_policy.md` Rule-1).
- ✅ phase report مَكتوب في `reports/execution/phase_NN_*.md`.

---

## 6. Manifest §7.1 Closures

4 قَرارات تِكنولوجية أُغلقَت في batches خاصَّة:

| Closure | يُغلِق Manifest §7.1 entry | الموقع |
|---------|------------------------------|--------|
| FastAPI | "HTTP REST + FastAPI vs gRPC" | `decisions/manifest_closures/01_fastapi_closure.md` |
| APScheduler 3.x | "APScheduler vs alternatives" + "APScheduler يَبقى" | `decisions/manifest_closures/02_apscheduler_closure.md` |
| Sentry SDK | "Sentry vs alternative" | `decisions/manifest_closures/03_sentry_closure.md` |
| msvcrt (Windows-only) | "Windows-only msvcrt.locking" | `decisions/manifest_closures/04_msvcrt_closure.md` |

**كل closure مَطلوب prerequisite قبل phase الـ relevant**:
- FastAPI → قبل Phase 7.
- APScheduler → قبل Phase 6 (Services).
- Sentry SDK → قبل Phase 3 (Logging).
- msvcrt → قبل Phase 9 (Lifecycle).

---

## 7. Carry-Forward Tripwires

10 tripwires من `audit/final_readiness_gate.md §6.5`. تَفصيل + per-phase mapping في [`04_carry_forward_tripwires.md`](04_carry_forward_tripwires.md).

---

## 8. Risk Register

12 risks + mitigations + per-phase distribution في [`05_risk_register.md`](05_risk_register.md).

---

## 9. Migration Strategy

`Code/` legacy → `RenewedProject/src/` rewrite-from-scratch + atomic cutover (Phase 10). تَفصيل في [`03_migration_strategy.md`](03_migration_strategy.md).

---

## 10. Acceptance Gates

universal + per-phase + final cutover gates في [`06_acceptance_gates.md`](06_acceptance_gates.md).

---

## 11. Open Questions — RESOLVED ✅

| # | السؤال | الحالة | Resolution |
|---|---------|--------|------------|
| Q-01 | هل توجد legacy SQLite data تَحتاج migration إلى PostgreSQL في Phase 10؟ | **🟢 CLOSED 2026-05-07** | **لا** — `decisions/user_overrides/01_q01_no_legacy_data.md` (Path B) |
| Q-02 | هل تَقبل II-01 إلى II-13 implicit inferences كَما هي؟ | **🟢 CLOSED 2026-05-07** | **نعم** — `decisions/user_overrides/02_q02_implicit_inferences_accepted.md` |

> **النَتائج**:
> - Phase 10 = Schema baseline + Smoke + 24h monitoring + Code disposition (لا data migration).
> - 11 Implementation phases (0-10) canonical.
> - Phase 3, 4, 5 parallel-eligible بَعد Phase 2.
> - Phase 4 لا يَعتَمِد على Phase 3 عند coding-time.
> - 7 step-range groups N/A عبر Cross-Cutting / Logging / UI / Lifecycle / Services / Communication / Database (rewrite-from-scratch).

---

## 12. Reading Order

1. هذا الملف (Master).
2. [`research/11_implicit_inferences.md`](research/11_implicit_inferences.md) → 10 implicit inferences معلَنَة.
3. [`02_phase_dependencies.md`](02_phase_dependencies.md) → dependency map + parallel rules.
4. [`04_carry_forward_tripwires.md`](04_carry_forward_tripwires.md) → 10 tripwires.
5. [`05_risk_register.md`](05_risk_register.md) → 12 risks.
6. [`06_acceptance_gates.md`](06_acceptance_gates.md) → universal + per-phase + cutover.
7. [`03_migration_strategy.md`](03_migration_strategy.md) → Cutover strategy.
8. [`research/00_INDEX.md`](research/00_INDEX.md) → evidence base index.
9. `phases/phase_NN_*.md` → per phase تَفصيل.

---

> **التاريخ**: 2026-05-07.
> **الحالة**: Master Roadmap مَكتوب + **Q-01 + Q-02 CLOSED**. **Phase 0 جاهز للبَدء**.
