# 02 — Phase Dependencies

> dependency graph للـ 11 Implementation phases. كل dependency مَدعوم بـ file:line citation. parallel-eligibility + forbidden orderings مُحَدَّدَة.

---

## 1. التَمييز الجَوهَري: Coding-Time vs Runtime

### 1.1 Coding-Time Dependency

phase X يَعتَمِد على phase Y عند coding-time **إذا**:
- Phase X يَستورِد contract/Protocol/DTO من phase Y، **أَو**
- Phase X يُنَفِّذ implementation يَتَطَلَّب type defined في phase Y.

### 1.2 Runtime Dependency

phase X يَعتَمِد على phase Y عند runtime **إذا**:
- في production، instance من Phase Y يَجِب أن يَكون "started" قبل instance من Phase X.

### 1.3 الفَرق العَمَلي

> **Roadmap dependencies = coding-time فقط**. Runtime ordering = composition root في Phase 9 (per `07_lifecycle/future/00_*.md §9` 10 boot phases).

**مثال**:
- Database (Phase 4) **runtime**-depends على Eventing primitive boot (Runtime Phase 4 per Lifecycle §9.5).
- Database (Phase 4) **coding-time**-depends على `EventPublisher` Protocol من Cross-Cutting (Phase 1).
- Database **لا coding-time-depends** على Logging (Phase 3) لأن لا import مُباشَر.
- Logging (Phase 3) **runtime**-subscribes على Database events — wiring في Phase 9 composition.

**Source**:
- `02_database/future/00_database_future_architecture.md §4.2` (lines 117-122): "Database publishes via injected `EventPublisher`; Logging consumes via injected `EventSubscriber`. Database does NOT call `event_bus.publish(...)` directly".
- `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md §6.5` (publishers per layer).

---

## 2. Visual Dependency Graph (Coding-Time)

```
Phase 0 — Workspace Setup
    │
    ▼
Phase 1 — Cross-Cutting Primitives (steps 1-18 of §25.2)
    │
    ▼
Phase 2 — Configuration & Identity (foundation steps 1-6 of §20.1)
    │
    ├─────────────────┬─────────────────┐
    ▼                 ▼                 ▼
Phase 3            Phase 4            Phase 5
Logging core       Database           Business Logic
(steps 0-19)       (steps 1-11)       (steps 1-10)
    │                 │                 │
    │                 └────────┬────────┘
    │                          │
    │ (no coding-time          ▼
    │  dependency)         Phase 6 — Services & Jobs (steps 1-19 of §28)
    │                          │
    │                          ▼
    │                      Phase 7 — Communication (steps 1-20 of §28)
    │                          │
    │                          ▼
    │                      Phase 8 — UI (steps 0-22 of §28.2)
    │                          │
    └──────────────────────────┤
                               ▼
                        Phase 9 — Lifecycle Composition (steps 0-28 of §29.2)
                               │
                               ▼
                        Phase 10 — Cutover
```

> **Phase 3, Phase 4, Phase 5 = parallel-eligible** بَعد Phase 2.

---

## 3. Detailed Dependency Table

| Phase | Coding-Time Deps | Citation |
|-------|------------------|----------|
| **0** | none | implicit (II-03) — workspace + Python + git قبل code |
| **1** | Phase 0 | Cross-Cutting Blueprint §25.2 step 0 (`Static check baseline`) — depends on workspace |
| **2** | Phase 1 | Configuration §20.1 step 13 (Cache invalidation uses Eventing) — لكن foundation steps 1-6 only need Phase 0 + 1 minimal |
| **3** | Phase 1, Phase 2 | Logging §30.2 step 9 (`SentryAdapter` يَحتاج SecretProvider DSN); step 14 (`EventSubscriberRegistry` يَحتاج Eventing Protocols من Phase 1) |
| **4** | Phase 1, Phase 2 | Database §16.1 step 2 «Connection / transaction foundation (... Configuration injection)»; Database publishes events via `EventPublisher` Protocol from Phase 1 |
| **5** | Phase 2 | BL §22.1 step 2 (Policy Protocol contracts — يَستَهلِك Configuration's Pydantic models). Note: BL has zero Repository imports per BL §3 |
| **6** | Phase 1, 2, 4, 5 | Services §28 step 4 (Worker/Cancellation/Progress = Cross-Cutting); step 6 (CaseApplicationService = BL + Repository); step 9 (NotificationDispatcher port consumes Cross-Cutting Eventing) |
| **7** | Phase 1, 2, 4, 6 | Communication §28 step 3 (IdentityContext from Configuration); step 4 (auth from SecretProvider); step 6 (app factory injects Application Services); §15.4 (ChangeLogReader contract from Database) |
| **8** | Phase 1, 2, 6 (+ Phase 7 stubs) | UI §28.2 step 3 (StandaloneGateway → Services Application Service surface); step 4 (ClientGateway → Communication ApiClient — **may raise NotImplementedError until Communication §10 lands** per UI Blueprint line 4466) |
| **9** | Phase 1-8 | Lifecycle §29.2 steps 8-22 (per-component adapters require all components to exist); §29.2 step 23-25 (compose_server / compose_client / compose_standalone) |
| **10** | Phase 1-9 | implicit (II-02) — Cutover = end-to-end verification + legacy disposition |

---

## 4. Why Phase 4 (Database) does NOT depend on Phase 3 (Logging)

**التَوضيح** (per Principle-7 of Master Roadmap):

| Concern | Coding-time | Runtime |
|---------|-------------|---------|
| Database imports Logging? | NO (per `02_database/future/00_*.md §4.2` line 120) | N/A |
| Logging imports Database? | NO (per `08_logging_and_diagnostics/future/00_*.md §4.2`) | N/A |
| Database publishes `audit_log.failure`? | YES via injected `EventPublisher` Protocol from Phase 1 | YES |
| Logging subscribes to `audit_log.failure`? | YES via injected `EventSubscriber` Protocol from Phase 1 | YES |
| Where is publisher↔subscriber wired? | nowhere (contracts only) | Phase 9 composition root |

→ Phase 4 (Database) coding-time deps = **Phase 1 + Phase 2 only**.
→ Phase 3 (Logging) wiring of Database events = Phase 9 composition root step 11+ (`EventingComponent` + post-Database `ServicesComponent`).

**Source**:
- `02_database/future/00_database_future_architecture.md §4.2` (Database does NOT call event_bus.publish).
- `02_database/future/01_database_implementation_blueprint.md §16.1 step 2` (Configuration injection — لا ذكر لـ Logging).
- `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md §6.5` (Per-layer publisher restrictions).
- `07_lifecycle/future/01_lifecycle_implementation_blueprint.md §29.2 step 11` (`EventingComponent` wired at Phase 4 of runtime).

---

## 5. Parallel Eligibility

### 5.1 Phase 3 + Phase 4 + Phase 5 (parallel-eligible)

**الحُجَّة**:
- Phase 3 (Logging core) coding-time deps = Phase 1 + Phase 2.
- Phase 4 (Database) coding-time deps = Phase 1 + Phase 2.
- Phase 5 (BL) coding-time deps = Phase 2 only.
- لا واحدَة تَستورد من الأخرى.

**Source**:
- BL Architecture §3 (BL pure functions، zero state، zero I/O).
- Cross-Cutting §3.11 (BL لا يَستَهلِك primitives مباشرة).
- Database Architecture §4.2 (Database does NOT import Logging).
- Logging Architecture §4 (Logging subscribes via Cross-Cutting Eventing — لا direct Database/BL imports).

**التَطبيق**:
- إذا فريقاً واحداً: نَفِّذ بالترتيب 3 → 4 → 5 (أو 5 → 4 → 3).
- إذا فِرَق متعدِّدة: parallel ممكن.

### 5.2 Configuration Step 13 (Cache invalidation)

Configuration step 13 يَستَخدِم Cross-Cutting Eventing — لكن Configuration foundation (steps 1-6) يَستَطيع البَدء بَعد Phase 1 minimal.

→ Phase 2 = Configuration foundation steps 1-6.
→ Configuration step 13 (Cache invalidation) = يَنتَهي ضِمن Phase 2 لكن بَعد Phase 1 step 5 (InProcessEventBus موجود).

### 5.3 UI Phase 8 + Communication Phase 7

UI Blueprint §28.2 step 4 يَسمَح صَريحاً بـ ClientGateway skeleton يَرفَع `NotImplementedError` until Communication §10 lands.

→ UI core (steps 1-3 + 5-22) يُمكِن البَدء بَعد Phase 6 (Services).
→ ClientGateway concretes (step 4 + integration with Communication) يُكْتَمَل بَعد Phase 7.

**Source**: `01_ui/future/01_ui_implementation_blueprint.md §28.2 step 4` (line 4466).

### 5.4 ما هو **ليس** parallel

| Combination | Parallel? | السبب |
|-------------|-----------|-------|
| Phase 0 + Phase 1 | ❌ NO | Phase 1 يَتَطَلَّب workspace |
| Phase 1 + Phase 2 | ❌ NO | Configuration step 13 يَحتاج Eventing من Phase 1 |
| Phase 6 + Phase 5 | ❌ NO | Services step 6 يَستَهلِك BL functions |
| Phase 7 + Phase 6 | ❌ NO | Communication step 6 (app factory) يَحقُن Application Services |
| Phase 9 + أَيّ phase | ❌ NO | Lifecycle composition يَحتاج كل components |
| Phase 10 + Phase 9 | ❌ NO | Cutover = post-implementation |

---

## 6. Critical Forbidden Orderings

| ❌ Forbidden | Citation |
|--------------|----------|
| Vertical layer قبل Cross-Cutting | `00_FUTURE_ARCHITECTURE_RULES.md §2.2` (Horizontal foundations لا تَستَورِد من verticals) |
| Database قبل Configuration | `02_database/future/01_*.md §17` Forbidden Patterns: «Engine importing Configuration» (CI grep `from utils import app_config`) |
| SecretProvider قبل LocalMachineConfig | `06_configuration_and_identity/future/01_*.md §20.3` line 27: «SecretProvider before LocalMachineConfig store (entropy depends on local path)» |
| DatabaseConfig injection قبل SecretProvider | `06_configuration_and_identity/future/01_*.md §20.3` line 28: «DatabaseConfig injection before SecretProvider (DB password needs SecretProvider)» |
| UI boundary قبل Registry | `06_configuration_and_identity/future/01_*.md §20.3` line 29 |
| Migration framework قبل Registry | `06_configuration_and_identity/future/01_*.md §20.3` line 30 |
| Cross-process invalidation قبل single-process invalidation | `06_configuration_and_identity/future/01_*.md §20.3` line 31 |
| First-run flow قبل all dependencies | `06_configuration_and_identity/future/01_*.md §20.3` line 32 |
| Repository implementation قبل contract tests | `02_database/future/01_*.md §16.3` Forbidden line 39 |
| Migration dry-run قبل integration tests | `02_database/future/01_*.md §16.3` |
| Cutover قبل staging migration verified | `02_database/future/01_*.md §16.3` |
| Search index قبل schema baseline | `02_database/future/01_*.md §16.3` |
| Dynamic fields قبل audit-with-operation contract | `02_database/future/01_*.md §16.3` |
| Pure BL functions قبل result models | `03_business_logic/future/01_*.md §22.3` |
| Application Service composition قبل BL + Repository contracts | `03_business_logic/future/01_*.md §22.3` (step 11 explicitly under Services) |
| Integration tests قبل unit tests | `03_business_logic/future/01_*.md §22.3` |
| Coding قبل static checks enforced | `03_business_logic/future/01_*.md §22.3` |
| Dead-letter queue orchestration قبل Services queue lifecycle | `03_business_logic/future/01_*.md §22.3` |
| Import validation قبل date parsing + dedup + status rules | `03_business_logic/future/01_*.md §22.3` |
| Services قبل Database | Services §28 step 6 (CaseApplicationService = BL + Repository) |
| Communication قبل Services | Communication §28 step 6 (app factory injects Application Services) |
| UI قبل Services | UI §28.2 step 3 (StandaloneGateway → Services Application Service surface) |
| MainWindow shell قبل sub-screens | UI §28.2 step 22 («Migrate MainWindow shell (last; depends on all sub-screens)») |
| Lifecycle composition قبل verticals | `00_FUTURE_ARCHITECTURE_RULES.md §2.3` (Lifecycle orchestrates verticals) |
| Cutover قبل verification | `02_database/future/01_*.md §16.3` («Cutover before staging migration verified») |

---

## 7. Cross-Cutting Steps Distribution

Cross-Cutting Blueprint §25.2 يَحوي 33 steps (0-32). Distribution per implementation phase:

| Cross-Cutting Step | Implementation Phase | Source |
|---------------------|------------------------|--------|
| Step 0 (Static check baseline) | **Phase 0** | implicit — workspace activity |
| Steps 1-18 (primitives) | **Phase 1** | direct mapping |
| Step 19 (Logging observer hooks) | **Phase 3** | "Step 7 + Logging implementation" — needs Phase 3 |
| Step 20 (Lifecycle bootstrap hooks) | **Phase 9** | "Step 5 + 16 + Lifecycle implementation" |
| Step 21 (Services integration hooks) | **Phase 6** | "Step 7 + 14 + 16 + Services implementation" |
| Step 22 (Communication SSE hooks) | **Phase 7** | "Step 3 + 7 + Communication implementation" |
| Step 23 (UI event subscription hooks) | **Phase 8** | "Step 7 + 10 + UI implementation" |
| Steps 24-28 (consumer migration from raw event_bus) | **N/A** | rewrite-from-scratch — لا legacy event_bus consumers في `src/` (per implicit II-07) |
| Step 29 (WARNING → ERROR) | **distributed** | per blueprint static check section in each phase |
| Steps 30-32 (compatibility shim removal) | **N/A** | rewrite-from-scratch (II-07) |

**Source**:
- `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §25.2` (lines 3538-3574) — dependencies columns.
- `policies/01_legacy_code_policy.md` Rule-2 (لا copy-paste).

---

## 8. Logging Steps Distribution

Logging Blueprint §30.2 يَحوي 31 steps (0-30). Distribution:

| Logging Step | Implementation Phase | Source |
|--------------|------------------------|--------|
| Step 0 (Build static check infrastructure) | **Phase 3 start** | direct |
| Steps 1-19 (core Logging) | **Phase 3** | self-contained |
| Step 20 (Wire Lifecycle to invoke `LoggingBootstrap.start()` first) | **Phase 9** | "Steps 5-8 + Lifecycle implementation" |
| Step 21 (Wire Communication to invoke Logging-owned payload builders) | **Phase 7** | "Steps 11-13 + 20 + Communication implementation" |
| Step 22 (Wire Application Services + Repositories to publish typed events) | **Phase 4 + 6** | per layer publishing |
| Step 23 (Remove `_global_excepthook` + DIAG-HTTPS + SHOW-SPY from `main.py`) | **N/A** in rewrite (no `main.py` legacy in `src/`) | per II-08 |
| Step 24 (Migrate DR drill executor location) | **Phase 6** | per Manifest §4.14 = MaintenanceService (closed Batch 16) |
| Steps 25-30 (compatibility shim retirement) | **N/A** | rewrite-from-scratch (II-08) |

**Source**:
- `08_logging_and_diagnostics/future/01_logging_diagnostics_implementation_blueprint.md §30.2` (lines 4418-4454).
- `08_logging_and_diagnostics/future/01_logging_diagnostics_implementation_blueprint.md §30.4` (Lifecycle ordering dependency, line 4465).

---

## 9. UI Steps Distribution

UI Blueprint §28.2 يَحوي 26 steps (0-25). Distribution:

| UI Step | Implementation Phase | Source |
|---------|------------------------|--------|
| Steps 0-22 (skeleton + screens + MainWindow) | **Phase 8** | self-contained |
| Step 23 (`compatibility/legacy_remote_module.py` removal gate) | **N/A** | rewrite-from-scratch (no `_RemoteModule` legacy في `src/`) per II-09 |
| Step 24 (Delete `compatibility/`) | **N/A** | per II-09 |
| Step 25 (Decommission old `theme.py`) | **N/A** | per II-09 |

**Source**:
- `01_ui/future/01_ui_implementation_blueprint.md §28.2` (lines 4458-4488).
- `policies/01_legacy_code_policy.md` Rule-2.

---

## 10. Lifecycle Steps Distribution

Lifecycle Blueprint §29.2 يَحوي 37 steps (0-36). Distribution:

| Lifecycle Step | Implementation Phase | Source |
|----------------|------------------------|--------|
| Steps 0-28 (composition + per-role compose) | **Phase 9** | self-contained |
| Steps 29-36 (legacy retirement gates + delete `compatibility/`) | **N/A** | rewrite-from-scratch (no legacy `main.py` في `src/`) |

**Source**:
- `07_lifecycle/future/01_lifecycle_implementation_blueprint.md §29.2` (lines 4034-4076).

---

## 11. Acceptance: Dependency Violations CI

كل phase يَفرِض static checks per Architecture Rules §3 forbidden direct calls + per blueprint forbidden patterns.

**CI tools**:
- `import-linter` (per Cross-Cutting §23 forbidden direct imports rules).
- `ruff` custom rules (per blueprint forbidden patterns).
- `mypy strict` على core packages (per `decisions/baseline/I23_mypy.md`).

**Source**:
- `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §23` (forbidden patterns enforcement).
- Each blueprint's "Forbidden Implementation Patterns" section.

---

## 12. Summary

```
DEPS LEGEND: (→) coding-time | (~~>) runtime-only

Phase 0  →  Phase 1
Phase 1  →  Phase 2
Phase 2  →  Phase 3, Phase 4, Phase 5  (parallel-eligible)
Phase 4  →  Phase 6
Phase 5  →  Phase 6
Phase 6  →  Phase 7
Phase 6  →  Phase 8
Phase 7  ~~> Phase 8  (UI ClientGateway can stub until Phase 7 ready)
Phase 1-8 →  Phase 9
Phase 9  →  Phase 10

NO CODING-TIME DEPS (runtime only):
Phase 3 ~~> Phase 4  (Logging subscribes to Database events, but no import)
Phase 3 ~~> Phase 6  (Logging subscribes to Services events, but no import)
Phase 3 ~~> Phase 7  (Logging subscribes to Communication events, but no import)
```

---

> **التاريخ**: 2026-05-07.
> **الحالة**: dependencies موَثَّقَة + parallel rules + 24 forbidden orderings + cross-phase distribution لـ Cross-Cutting/Logging/UI/Lifecycle.
