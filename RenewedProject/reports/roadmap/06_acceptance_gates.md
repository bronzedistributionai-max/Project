# 06 — Acceptance Gates

> Universal gates (لكل phase) + per-phase gates (في phase files) + final cutover gate. كل criterion = test قابل للتنفيذ، ليس "وصف فقط".

---

## 1. Universal Quality Gates (تنطبق على كل phase)

### 1.1 Code Quality

- [ ] كل ملف source يَجتاز `ruff check` بـ 0 errors.
- [ ] كل ملف source يَجتاز `ruff format --check` بدون diff.
- [ ] core packages تَجتاز `mypy strict` (per `decisions/baseline/I23_mypy.md`).
- [ ] لا `# type: ignore` بدون تَعليق محدد + سَبَب.
- [ ] لا `Any` في public APIs (محصور في internal helpers).

**Source**:
- `decisions/baseline/I22_ruff.md`.
- `decisions/baseline/I23_mypy.md`.

### 1.2 Architecture Rules Compliance

- [ ] لا forbidden direct calls (per `00_FUTURE_ARCHITECTURE_RULES.md §3`).
- [ ] لا hidden globals authoritative (per `00_FUTURE_ARCHITECTURE_RULES.md §7.1`).
- [ ] لا comment-only invariants كآلية حماية وَحيدَة (per `00_FUTURE_ARCHITECTURE_RULES.md §7.2`).
- [ ] markers تَلتَزِم بـ Manifest §8 naming convention (`UI-NN`, `DB-NN`, `BL-NN`, `COMM-NN`, `SVC-NN`, `CFG-NN`, `LCH-NN`, `LOG-NN`, `REL-NN`, `FS-NN`, `SEC-NN`, `EVT-NN`).

**Source**:
- `layers/00_FUTURE_ARCHITECTURE_RULES.md §3 + §7 + §8`.
- `layers/00_FUTURE_OWNERSHIP_MANIFEST.md §6 + §8`.

### 1.3 Cross-Cutting Compliance

- [ ] كل event reference يَستَخدِم `EventNames.X` constant (لا raw strings).
- [ ] كل publish via injected `EventPublisher` (لا direct `event_bus.publish` import).
- [ ] كل subscribe via injected `EventSubscriber` (لا direct `event_bus.subscribe` import).
- [ ] كل retry via injected `RetryExecutor` (لا inline `for attempt in range(N)`).
- [ ] كل breaker via injected `BreakerRegistry.get(...)` (لا module-level `breaker = CircuitBreaker(...)`).
- [ ] كل timeout via named `TimeoutPolicy` (لا hardcoded `timeout=N` في business code).

**Source**:
- `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §23` (forbidden patterns enforcement).
- `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md §10` (Eventing forbidden patterns).
- `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md §17` (Reliability forbidden patterns).

### 1.4 Tooling Compliance

- [ ] لا `from sqlalchemy.orm import Session` (per `decisions/baseline/A4_sqlalchemy.md`).
- [ ] لا `relationship()` / `backref()` / `mapper()` (per `decisions/baseline/A4_sqlalchemy.md`).
- [ ] لا `import psycopg2` / `psycopg2-binary` (per `decisions/baseline/A3_psycopg.md`).
- [ ] لا `from PyQt6` خارج UI layer (per `decisions/baseline/E13_pyqt6.md`).
- [ ] لا `from apscheduler` خارج `services/jobs/scheduler_adapter_apscheduler.py` (per `decisions/baseline/D12_apscheduler.md`).
- [ ] لا module-level `sentry_sdk.init()` (per `decisions/baseline/F16_sentry.md`).
- [ ] لا `from pydantic import BaseSettings` (use `pydantic-settings` per `decisions/baseline/B7_pydantic_settings.md`).
- [ ] لا `@validator` / `@root_validator` Pydantic v1 patterns (per `decisions/baseline/B6_pydantic.md`).

**Source**: Each baseline file's "ما المَمنوع" section.

### 1.5 Manifest §7.1 Closures Compliance

- [ ] FastAPI usage يَلتَزِم بـ `decisions/manifest_closures/01_fastapi_closure.md`.
- [ ] APScheduler 3.x usage يَلتَزِم بـ `decisions/manifest_closures/02_apscheduler_closure.md`.
- [ ] sentry-sdk 2.x usage يَلتَزِم بـ `decisions/manifest_closures/03_sentry_closure.md`.
- [ ] msvcrt single-instance lock يَلتَزِم بـ `decisions/manifest_closures/04_msvcrt_closure.md`.

### 1.6 Behavioral Preservation

- [ ] preservation tests passing (per `layers/[N]/current/[N]_*_preservation_summary.md` invariants).
- [ ] acceptance criteria tests passing (per `layers/[N]/future/00_*.md` § Acceptance section).

**Source**:
- `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §25.1` step 2 (preservation tests).
- `00_FUTURE_ARCHITECTURE_RULES.md §4.5` (Acceptance Criteria mandatory).

### 1.7 Legacy Code Policy

- [ ] لم يُلمَس أَيّ ملف داخل `Code/` (per `policies/01_legacy_code_policy.md` Rule-1).
- [ ] لم يُنسَخ كود من `Code/` إلى `RenewedProject/src/` (per `policies/01_legacy_code_policy.md` Rule-2).
- [ ] لو phase استَشار `Code/` لِفَهم سُلوك → موَثَّق صَريحاً في phase report مع `file:line` + clarification "consulted as behavioral evidence، NOT used as basis" (per `policies/01_legacy_code_policy.md §الأَثَر`).

**Source**: `policies/01_legacy_code_policy.md` Rules 1-5.

### 1.8 Per-Step CI Discipline

- [ ] كل step في phase = commit مستقل (أَو sequence) + CI passing.
- [ ] لا step يَدمُج multiple concerns بدون تَوثيق.

**Source**: `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §25.3`.

### 1.9 Documentation

- [ ] phase report مَكتوب في `reports/execution/phase_NN_*.md` بـ 10-section template (per `reports/execution/00_INDEX.md`).
- [ ] قَرارات جَديدَة موَثَّقَة في:
  - `decisions/user_overrides/` لو override للـ canonical decision.
  - `decisions/new_findings/` لو اكتِشاف جَديد لم يُذكَر في governance/blueprints.
  - `decisions/implementation_details/` لو قَرار صَغير لا يُخالف القَواعد.

**Source**: `decisions/00_INDEX.md`.

### 1.10 Sub-Package Layout (Mandatory Indexing Convention)

> 🚨 **قاعِدَة حاكِمَة على كل phase — flat modules تحت `src/<layer>/` مَمنوعَة. مُخالَفَتها تَمنَع إغلاق الـ phase.**

- [ ] `src/<layer>/` مُنَظَّمَة في **sub-packages مُسَمَّاة بالمَفهوم** (لا flat modules تحت root الطبقة، باستِثناء `__init__.py`).
- [ ] كل sub-package = concern واحِد (حتى لو احتَوى ملفّاً واحِداً).
- [ ] `src/<layer>/__init__.py` يُعيد تَصدير الـ public API من sub-packages في `__all__`.
- [ ] `tests/unit/<layer>/` يُطابِق نَفس البِنية (mirror src — كل sub-package في src له sub-package مُماثِل في tests، حتى لو فارِغ).
- [ ] Hypothesis property tests (لو مَوجودَة) تَعيش في `tests/unit/<layer>/property/` sub-package مُسْتَقِلّ.
- [ ] phase report `99_completion.md §4` يَحوي عَدَد sub-packages في src + tests.
- [ ] لا consumer خارِج الطبقة يَستَورِد من deep paths (`from <layer>.<sub_package>.<module> import X`) — يَستَورِد من top-level (`from <layer> import X`). الاستِثناء الوَحيد: tests داخِل نَفس الطبقة + داخِل الطبقة نَفسها.

**فَحص سَريع** (يُنَفَّذ قَبل phase closure):

```bash
# 1. ls src/<layer>/ يَجِب أن يُظهِر مُجَلَّدات (sub-packages)، ليس ملفّات .py.
ls src/<layer>/ | grep -v "\.py$"  # المُتَوَقَّع: قائمة مُجَلَّدات + __pycache__

# 2. تَأكَّد أن لا ملفّ .py مَنشور flat تحت root الطبقة (إلا __init__.py).
find src/<layer>/ -maxdepth 1 -name "*.py" -not -name "__init__.py"
# المُتَوَقَّع: لا نَتائج (output فارِغ).

# 3. تَأكَّد من mirror لـ tests.
diff <(find src/<layer> -type d -not -path "*/__pycache__*" | sed "s|src/<layer>|.|") \
     <(find tests/unit/<layer> -type d -not -path "*/__pycache__*" | sed "s|tests/unit/<layer>|.|" | grep -v "/property$")
# المُتَوَقَّع: لا فُروقات (output فارِغ).
```

**Sources**:
- `reports/policies/02_layer_layout_policy.md` (السياسة الكامِلَة + 7 قَواعِد + الاستِثناءات + الأَثَر على Phase 6+).
- `reports/roadmap/01_master_roadmap.md §3.8` (Principle-8).
- المستخدم — رسالة 2026-05-08 (verbatim): «عملك جيد لكن لدي مشكلة مع الفهرسة. انظر باقي الفيزات كيف تمت فهرست ملفات الكود في اماكن مخصصة لها».
- precedent: Phase 1 (`shared_primitives/` 5 sub-packages) + Phase 2 (`configuration/` 10 sub-packages) + Phase 3 (`logging_diagnostics/` 10+) + Phase 4 (`database/` 9) + Phase 5 (`business_logic/` 8 — post Phase 5 D-11) + Phase 6 (`services/` 13 — post Phase 6 D-09; D-02 originally fixed 12, extended by D-09 to add `services/eventing/` for canonical EventNames registration).

**Failure handling**: لو phase تَكسِر هذه القاعِدَة، الـ Universal Quality Gate يَفشَل. الـ phase **لا تَستَطيع الإغلاق** نَظيفاً. الإصلاح المَطلوب: refactor إلى sub-packages قَبل closure (انظر Phase 5 D-11 كَنَموذَج للـ refactor pattern).

---

## 2. Per-Phase Acceptance Gates

كل phase يَحوي قسم Acceptance Criteria في `phases/phase_NN_*.md`. ملخص للمَصادر:

| Phase | Per-Phase Acceptance Source |
|-------|--------------------------------|
| 0 | implicit (II-03) + baseline 25 ملفات + manifest_closures 4 ملفات present و readable |
| 1 | `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §25.4` (Acceptance for migration) |
| 2 | `06_configuration_and_identity/future/00_*.md` § Acceptance + `01_*.md §19` (Implementation Acceptance) + `01_*.md §20.2` |
| 3 | `08_logging_and_diagnostics/future/00_*.md` § Acceptance + `01_*.md §29` (Acceptance) + `01_*.md §30.3` (Migration acceptance) |
| 4 | `02_database/future/00_*.md §13` (Acceptance Criteria) + `01_*.md §13` (Acceptance) + `01_*.md §16.2` |
| 5 | `03_business_logic/future/00_*.md` § Acceptance + `01_*.md §22.2` |
| 6 | `05_services_and_jobs/future/01_*.md §28` (per-step proven sections) |
| 7 | `04_communication/future/01_*.md §28` (per-step proven sections) |
| 8 | `01_ui/future/01_*.md §10-23` (per-component acceptance) + `01_*.md §28.2` |
| 9 | `07_lifecycle/future/00_*.md §9` (per runtime-phase acceptance) + `01_*.md §29.2` (per implementation step) |
| 10 | Final Cutover Gate (§3 below) |

---

## 3. Final Cutover Gate (Phase 10)

كل ما يَلي يَجِب أن يَكون passing قَبل cutover.

### 3.1 Per-Phase Gates Verified

- [ ] Phase 1 acceptance passing.
- [ ] Phase 2 acceptance passing.
- [ ] Phase 3 acceptance passing.
- [ ] Phase 4 acceptance passing.
- [ ] Phase 5 acceptance passing.
- [ ] Phase 6 acceptance passing.
- [ ] Phase 7 acceptance passing.
- [ ] Phase 8 acceptance passing.
- [ ] Phase 9 acceptance passing.

### 3.2 Cross-Layer Invariants (Manifest §5)

19 invariants من `layers/00_FUTURE_OWNERSHIP_MANIFEST.md §5` (lines 376-399):

- [ ] **atomic import** — single transaction wraps validate-write-audit (Manifest §5).
- [ ] **pre-import safety net** — backup قَبل أَيّ write (F-38).
- [ ] **soft delete + 30-day Undo** — `deleted_at IS NOT NULL` tombstone.
- [ ] **tombstone-aware reads/writes/search** — invisible في user-facing.
- [ ] **audit survives hard delete** — `case_id_snapshot` denormalised.
- [ ] **metadata generation guard** — F-017 atomic snapshot.
- [ ] **active/current scope isolation** — UI singleton vs RPC ContextVar distinct.
- [ ] **write/lock ordering** — F-001 / F-6 canonical chain (PostgreSQL MVCC removes need per `02_database/future/00_*.md §6.2`).
- [ ] **main-thread UI dispatch** — `QtMainThreadDispatcher` + `QMetaObject.invokeMethod`.
- [ ] **logging fail-loud** — `LoggingSetupError → MessageBoxW → sys.exit(1)`.
- [ ] **PII redaction** — 6-layer scrub + per-install salt.
- [ ] **single-instance lifecycle** — msvcrt.locking + show-signal IPC + stale-lock takeover.
- [ ] **graceful shutdown** — should_exit + drain + write_lock probe + force_exit.
- [ ] **change_log persist-first** — seq → SQLite/PG → deque → notify_all.
- [ ] **token encryption** — DPAPI / Fernet / plaintext+WARN + entropy lock (F-004).
- [ ] **config atomic update** — read-merge-write under single lock (F-29).
- [ ] **eventing/main-thread marshalling** — safe cross-thread event dispatch.
- [ ] **file safety / path containment** — sanitization + traversal protection.
- [ ] **circuit breaker state machine** — 3-state + dual-clock + atomic snapshot.

**Source**: `layers/00_FUTURE_OWNERSHIP_MANIFEST.md §5` table (19 entries).

### 3.3 Carry-Forward Tripwires Verified

- [ ] TW-01 .. TW-10 verified (per [`04_carry_forward_tripwires.md`](04_carry_forward_tripwires.md)).

### 3.4 Risk Register Mitigations Verified

- [ ] R-01 .. R-12 mitigation verified (per [`05_risk_register.md`](05_risk_register.md)).

### 3.5 Final Readiness Gate v2

- [ ] Final Readiness Gate refresh post-implementation passes **CLEAN** (not "PASS WITH WARNINGS").

**Source**: `audit/final_readiness_gate.md §6.3` + post-Batch-19I refresh.

### 3.6 Schema Baseline Migration (دائماً مطلوب)

- [ ] PostgreSQL 16 instance ready على production server.
- [ ] Alembic baseline revision (`alembic upgrade head`) succeeded على production schema.
- [ ] `alembic_version` table يَحوي expected head revision.
- [ ] Schema validation passes against expected schema (per `02_database/future/01_*.md §13` acceptance).

**Source**:
- `decisions/baseline/A5_alembic.md` (Alembic responsibilities).
- `02_database/future/01_database_implementation_blueprint.md §5` (Migration tooling).

### 3.7 Data Migration — N/A (Q-01 Closed)

> **🟢 STATUS (2026-05-07)**: Q-01 RESOLVED — لا توجد legacy data (per `decisions/user_overrides/01_q01_no_legacy_data.md`).

**§3.7 = N/A**. Phase 10 cutover يَنتَهي بـ:
- §3.6 (Schema Baseline Migration — Alembic upgrade head، دائماً مطلوب).
- §3.8 (Operator Verification — 24-hour monitoring).
- §3.9 (Legacy Disposition — Code/ archive).

**ما هذا القَرار يَعني**:
- لا pre-migration backup للـ legacy SQLite (لا data).
- لا row counts / checksums verification (لا data).
- لا offline verification window (لا data).
- Database Blueprint §16.1 step 9 (Migration dry-run) = N/A في Phase 4.

**Source**:
- `decisions/user_overrides/01_q01_no_legacy_data.md` (canonical).
- `research/11_implicit_inferences.md II-10 Path B`.

### 3.8 Operator Verification

- [ ] 24-hour post-cutover monitoring completed.
- [ ] لا critical errors في Logging.
- [ ] لا user-facing regression reports.
- [ ] Runbook + ops handoff documented (per `02_database/future/01_*.md §16.1 step 11`).

### 3.9 Legacy Disposition

- [ ] `Code/` legacy لَم يُلمَس (per `policies/01_legacy_code_policy.md` Rule-1).
- [ ] لا references إلى `Code/` في `RenewedProject/src/` imports.
- [ ] لا `Code/` في `pyproject.toml` source paths.
- [ ] قَرار التَخزين النِهائي للـ Legacy موَثَّق (per `03_migration_strategy.md §3.4`).

---

## 4. Acceptance Test Discipline

### 4.1 Test Categories

- **Unit tests**: pure logic، per function/class.
- **Preservation tests**: invariants من `current/preservation_summary` mapped 1:1.
- **Acceptance tests**: شُروط من `future/00_*.md § Acceptance` mapped 1:1.
- **Integration tests**: cross-layer flows (Application Service ↔ Repository ↔ Database).
- **Smoke tests**: end-to-end happy path.
- **Property-based tests**: Hypothesis للأَجزاء الحَسَّاسَة (per `decisions/baseline/I21_hypothesis.md`).

### 4.2 Coverage

- coverage يُقاس بـ `pytest-cov` (per `decisions/baseline/I20_pytest.md` plugins).
- core packages: target ≥ 90% line coverage + 100% branch coverage على invariants.
- non-core packages: target ≥ 80% line coverage.

### 4.3 Mandatory Tests per Cross-Layer Invariant

كل invariant من Manifest §5 = ≥ 1 acceptance test مُسَمَّى صَراحَةً:

| Invariant | Test naming convention |
|-----------|--------------------------|
| atomic import | `test_atomic_import_*` |
| pre-import safety net | `test_pre_import_backup_*` |
| soft delete + Undo | `test_soft_delete_*` |
| tombstone-aware reads/writes/search | `test_tombstone_*` |
| audit survives hard delete | `test_audit_survives_purge_*` |
| metadata generation guard | `test_generation_guard_*` |
| (etc., 19 invariants) | (mapping كامل في each phase file) |

**Source**:
- `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §24` (Test Strategy Blueprint).
- `decisions/baseline/I20_pytest.md` + `decisions/baseline/I21_hypothesis.md`.

---

## 5. Gate Failure Behavior

| Gate Type | Failure Behavior |
|-----------|-------------------|
| Universal Quality Gate | Phase **does NOT complete**. Fix + re-run. |
| Per-Phase Gate | Phase **does NOT complete**. Fix + re-run. |
| Final Cutover Gate | Cutover **postponed**. Fix + re-run all upstream gates. |

**لا "warning override"** على الـ Cutover Gate. كل criterion إِما ✅ أَو ❌.

---

## 6. CI Integration

- pre-commit hooks per `decisions/baseline/I24_pre_commit.md`.
- per-step CI on commit (per Cross-Cutting §25.3).
- nightly full-suite CI (preservation + acceptance + integration + smoke).
- pre-cutover full-suite + 24-hour staging soak.

---

> **التاريخ**: 2026-05-07.
> **الحالة**: 9 universal gates + per-phase mappings + 9-section cutover gate موَثَّقَة. كل criterion له citation.
