# 13 — Required Fixes Before Phase 7 (MERGED)

> ترتيب الإصلاحات بحسب الأولوية + الـ dependencies + الجهد التقريبي.
>
> **MERGED 2026-05-08** — يَدمج findings من ثلاث مصادر:
> - جولتي الأولى (16 finding).
> - القراءة العميقة (7 findings جديدة).
> - المدقق الآخر `EXTERNAL_AUDIT_REPORT-check/` (4 findings جديدة + 11 مشترك).
>
> **post-merge**: 5 BLOCKERS + 10 REQUIRED FIX + 13 WARNING. الـ BLOCKERS تتبع pattern موحَّد: Eventing/Audit infrastructure incomplete.

---

## Group A — BLOCKERS (يجب حلّها قبل أي phase جديدة)

### A-1: B-AUD-EVT-01 — توثيق + قرار بشأن Service EventPublisher Protocol

**جهد**: قرار user + 0.5-1 يوم تنفيذ.

**خطوات**:
1. **قرار user** على أحد الخيارات:
   - (a) إعادة هندسة Service `EventPublisher` Protocol ليطابق `InProcessEventBus.publish` (يخفي scope في correlation_context).
   - (b) بناء adapter Phase 9 + توثيق D-NEW.
   - (c) إضافة `publish_after_commit` للـ Service Protocol (يحل B-AUD-EVT-02 أيضاً).
2. توثيق القرار في `phase_06/02_decisions_log.md` كـ `D-CARRY-FORWARD-01`.
3. (لو خيار b) كتابة spec للـ adapter في `roadmap/phases/phase_09_lifecycle.md`.
4. كتابة integration test (Phase 7 prerequisite).

**Severity**: BLOCKER.

### A-2: B-AUD-EVT-02 — حلّ post-commit publish للـ committed events

**جهد**: قرار user + 1-2 يوم تنفيذ + tests.

**خطوات**:
1. **قرار user** على أحد:
   - (a) إضافة `publish_after_commit` لـ Service Protocol + استخدامها في كل publish post-commit.
   - (b) إعادة تصنيف بعض events `is_committed_state=False` (لو فعلاً non-committed).
   - (c) Phase 9 adapter يلفّ كل publish بـ `publish_after_commit(commit_hook=lambda cb: cb())` (workaround بدون guarantee حقيقية).
2. تنفيذ:
   - لو خيار (a): إضافة method للـ Protocol + تحديث 22+ publish call sites + تحديث stubs في tests.
   - لو خيار (b): مراجعة كل event وتحديد committed vs non-committed.
   - لو خيار (c): لا تعديل لـ services، فقط Phase 9 adapter.
3. استبدال `try/except Exception: pass` بـ structured handling:
   ```python
   except CommittedEventBypassError:
       raise  # bug class
   except UnknownEventError:
       raise  # bug class
   except Exception as e:
       diagnostic_logger.warning('eventing.publish_failed', extra={...})
   ```
4. كتابة integration tests يبني bus + adapter + service ويُثبت events تصل.

**Severity**: BLOCKER. **Dependency**: A-1.

### A-3: F-DEEP-DB-EVT-01 / F-004 — Register Database events (BLOCKER — تأكيد مزدوج)

**جهد**: 1-2 ساعات + tests.

**خطوات**:
1. أنشئ `src/database/eventing/registration.py` analogous لـ `src/services/eventing/registration.py`.
2. سَجِّل DATABASE_EVENT_DEFINITIONS لـ:
   - AUDIT_LOG_FAILURE (Manifest §4.1 canonical).
   - AUDIT_WRITE_FAILED + AUDIT_WRITE_SUCCEEDED (Cross-Cutting §6.6).
   - AUDIT_CLEANUP_SKIPPED + AUDIT_CLEANUP_COMPLETED.
   - DB_HEALTH_DEGRADED + DB_HEALTH_RESTORED.
   - CHANGE_LOG_INVARIANT_VIOLATION + CHANGE_LOG_DELIVERY_FAILED + CHANGE_LOG_PERSISTENCE_FAILED.
3. أضف `register_database_events(registry: EventRegistry) -> None`.
4. **Project-wide test**: كل `EventNames.X` constant له matching `EventDefinition` registered after Lifecycle Phase 4 boot (per `event_registry.py:27` future check).
5. وَسِّع AST static checks لتَشمل `src/database/` و `src/logging_diagnostics/` (R-AUD-CHECK-NEW-02 fix).

**Severity**: BLOCKER. **Cross-reference**: F-004 (other auditor). **Dependency**: لا — مستقل.

### A-4: F-DEEP-DB-02 — Repository connection threading (BLOCKER)

**جهد**: 1 يوم + tests.

**خطوات**:
1. **قرار user** على Phase 4 amendment.
2. تَعديل كل audit-bearing Repository method:
   ```python
   def insert(self, *, ..., audit_ctx: AuditContext, connection: Connection | None = None) -> int:
       if connection is not None:
           # Use caller's transaction (Service controls commit_hook).
           return self._insert_with_connection(connection, ...)
       with self._engine.begin() as conn:
           return self._insert_with_connection(conn, ...)
   ```
3. تَعديل CaseRepository, StatusRepository, ColumnMetaRepository, SettingsStorageRepository, HistoryRepository.
4. كتابة tests لكل من الـ patterns (internal-tx vs external-tx).
5. توثيق Phase 4 amendment في `phase_04/02_decisions_log.md` كـ `D-CARRY-FORWARD-01`.

**Severity**: BLOCKER. **Dependency**: لا — لكن enables A-2 (Service post-commit pattern).

### A-5: F-DEEP-RELIABILITY-PROJECTION-01 — Reconcile Service Reliability Protocols (BLOCKER)

**جهد**: قرار user + 0.5-1 يوم.

**خطوات**:
1. **قرار user** على:
   - (a) تَعديل Service Protocols لتُطابق Phase 1 signatures (clean — recommended).
   - (b) Phase 9 adapter spec واضح لكل من الـ 4 primitives (RetryExecutor, FailureClassifier, BreakerRegistry, TimeoutPolicy).
2. لو خيار (a): تَعديل `services/contracts/reliability.py` + Service consumers.
3. لو خيار (b): توثيق spec لكل adapter في `phase_09/02_decisions_log.md`.

**Severity**: BLOCKER. **Dependency**: لا.

---

## Group B — REQUIRED FIX (يجب حلّها قبل اعتماد Phase 5+6)

### B-1: R-AUD-DRIFT-INDEX-01 — تحديث execution INDEX

**جهد**: 5 دقائق (تحرير ملف).

**خطوات**:
1. تحرير `RenewedProject/reports/execution/00_INDEX.md` lines 28-29:
   ```
   | 5 | Business Logic | 🟢 COMPLETED CLEAN (2026-05-08) | [phase_05/](phase_05/) |
   | 6 | Services & Jobs | 🟢 COMPLETED CLEAN (2026-05-08) | [phase_06/](phase_06/) |
   ```

### B-2: R-AUD-DRIFT-FINDING-03 — تحديث new_findings #3

**جهد**: 10 دقائق.

**خطوات**:
1. تحرير `decisions/new_findings/00_INDEX.md:25` ليصبح `🟢 RESOLVED 2026-05-08`.
2. تحرير `decisions/new_findings/03_phase6_configuration_extension_for_bl_policies.md:3` ليصبح `🟢 RESOLVED — Phase 6 D-07 implementation`.
3. إضافة fragment يَذكُر `src/configuration/models/threshold_policy.py` + `notification_policy.py` كـ resolution evidence.

### B-3: R-AUD-MYPY-01 — إضافة services strict override في pyproject

**جهد**: 5 دقائق + اختبار.

**خطوات**:
1. تحرير `pyproject.toml`:
   ```toml
   [[tool.mypy.overrides]]
   module = ["services.*"]
   strict = true
   disallow_any_explicit = false
   warn_unused_ignores = true
   ```
2. تشغيل `mypy src` للتأكد لا regression.

### B-4: R-AUD-PRECOMMIT-01 — توسيع pre-commit mypy hook

**جهد**: 10 دقائق + اختبار.

**خطوات**:
1. تحرير `.pre-commit-config.yaml:33`:
   ```yaml
   files: ^src/(shared_primitives|configuration|database|business_logic|logging_diagnostics|services)/
   ```
   أو ببساطة:
   ```yaml
   files: ^src/
   ```
2. `pre-commit run --all-files` للتأكد.

### B-5: R-AUD-CI-01 — تحديث CI mypy step

**جهد**: 5 دقائق.

**خطوات**:
1. تحرير `.github/workflows/ci.yml:71`:
   ```yaml
   run: mypy src
   ```
2. حذف التعليق `# Phase 0: empty packages, so this is fast.` (لم يَعد دقيق).

### B-6: R-AUD-EVT-CONTRACT-01 — توثيق صريح لـ adapter requirement

**جهد**: 30 دقيقة.

**خطوات**:
1. كتابة decision-log entry في `phase_06/02_decisions_log.md` أو نقل لـ `phase_09/02_decisions_log.md` لاحقاً.
2. spec للـ adapter (signature + behavior + tests).

**Dependency**: A-1 (المختار من خيارات).

### B-7: R-AUD-CHECK-NEW-01 — Phase 4 reports SQLite drift cleanup (escalated W-AUD-D04)

**جهد**: 30 دقيقة.
**Source**: المدقق الآخر F-003.

**خطوات**:
1. قراءة `phase_04/99_completion.md:59, :81, :109, :110, :121, :217, :226` + إضافة supersession notes تَشير إلى D-24.
2. قراءة `phase_04/03_files_created.md:30, :75, :117` + amend SQLite-oriented entries مع supersession notes.
3. التأكد من اتساق مع `docs/database_runbook.md §11` + D-24.

**User decision needed**: لا.

### B-8: R-AUD-CHECK-NEW-02 — AuditEventPublisher event_name protection

**جهد**: 1-2 ساعات.
**Source**: المدقق الآخر F-005.

**خطوات** (اختر واحدة):
1. **Tighten Protocol**: قَيِّد `publish_fine_grained` و `publish_db_health` لتقبل `event_name: Literal[EventNames.AUDIT_WRITE_FAILED, ...]` بدل `str`.
2. **Extend static checks**: وَسِّع `tests/unit/services/test_static_invariants.py:196-272` و `:277-312` لـ `src/database/` و `src/logging_diagnostics/` (انقلها إلى `tests/static/` بنطاق project-wide).

**User decision needed**: لا.

**Dependency**: A-3 (database events registered first).

### B-9: R-AUD-CHECK-NEW-03 — Coverage evidence

**جهد**: 30 دقيقة.
**Source**: المدقق الآخر F-007.

**خطوات**:
1. شَغِّل: `cd RenewedProject && .venv/Scripts/pytest.exe --cov=src --cov-branch --cov-report=term-missing --cov-report=html tests`.
2. سَجِّل النتائج في `phase_05/99_completion.md:113` + `phase_06/99_completion.md:239` بدلاً من ادعاءات بدون evidence.
3. لو coverage < 95%، إما:
   - أَكتُب tests إضافية للوصول للحد.
   - أو احذف الادعاء («BL coverage ≥95%») واستبدله بـ measured value.

**User decision needed**: لا.

### B-10: R-AUD-CHECK-NEW-04 — F-039 wired claim correction

**جهد**: قرار user + 0-2 يوم تنفيذ.
**Source**: المدقق الآخر F-009.

**خطوات** (قرار user):
1. **Option A — Implement Stage 1 confirmation**: 
   - أَنشئ `services/application/import_analysis_service.py` يأخذ raw rows + يُنتج column statistics + يُعيد per-column F-039 confirmation prompts.
   - عَدِّل `import_service.execute_plan` ليستهلك pre-confirmed plan من analysis service.
2. **Option B — Defer to Phase 8**:
   - amend `phase_06/99_completion.md:70` ليقول «Service accepts pre-parsed rows; full UX confirmation flow deferred to Phase 8 (UI)».
   - أضف Phase 8 prerequisite في `roadmap/phases/phase_08_ui.md`.

**User decision needed**: نعم — scope decision.

---

## Group C — WARNINGS (لا تمنع، لكن يجب حلّها قبل Phase 9)

### C-1: W-AUD-PRIM-01 — تحسين `_PendingPayloadSchema` detection

**جهد**: 30 دقيقة.

**خطوات**:
1. نقل `_PendingPayloadSchema` لـ submodule مستقل (لتجنب circular).
2. استورده في event_bus.py + استخدم `is` بدل `__name__` comparison.

### C-2: W-AUD-PRIM-02 — Phase 9 wiring للـ registries

**جهد**: ضمن Phase 9 work.

**خطوات**: كل registry تُبنى في composition root + تُحقن. الـ `_DEFAULT_REGISTRY + get_default_registry()` تُسحَب تدريجياً.

### C-3: W-AUD-EVT-SILENT — استبدال silent swallow

**جهد**: 1 يوم (Phase 9).

**Dependency**: A-2 (المختار من خيارات).

### C-4: W-AUD-STATIC-01 + W-AUD-STATIC-02 — توحيد static checks

**جهد**: 0.5 يوم.

**خطوات**:
1. إنشاء `tests/static/` على نطاق `src/` كاملاً.
2. نقل forbidden patterns إلى ملف موحَّد.

### C-5: W-AUD-DB-R01 — التحقق من R-01 atomicity fix بشرياً

**جهد**: 30 دقيقة قراءة + اختبار.

**خطوات**:
1. قراءة `src/database/audit/...py`.
2. قراءة `tests/unit/database/audit/test_atomicity.py`.
3. توثيق التحقق في audit log.

### C-6: W-AUD-LOG-NN — التحقق من redaction layers

**جهد**: 1 يوم قراءة + معايرة tests.

**خطوات**:
1. قراءة كل redaction layer.
2. التأكد من patterns regex (sample real PII/tokens).
3. التأكد من order + composition.

### C-7: W-AUD-EVT-CLASSIFICATION — مراجعة redaction_classification per-event

**جهد**: 0.5 يوم.

**خطوات**:
1. لكل event في `services/eventing/registration.py`، قرر `safe` vs `redacted` vs `sensitive`.

### C-8: W-AUD-D04 — التحقق من D-04/D-12/D-13 banner-stamping

**جهد**: 15 دقيقة.

**خطوات**:
1. قراءة `phase_04/02_decisions_log.md`.
2. التأكد من banner على D-04 + D-12 + D-13 + reference لـ D-24.

### C-9: W-AUD-ARCH-01 — توثيق Services/BL Clock ownership

**جهد**: 10 دقائق.

**خطوات**:
1. تحرير `services/contracts/clock.py` docstring لتوضيح:
   «BL يملك ClockProvider per BL Blueprint §16. Services يُعيد التصدير للـ ergonomic clarity فقط.»

---

## Group D — INFO (تنظيف اختياري)

### D-1: I-AUD-AUDIT-FOLDER — قرار بشأن `audit/` folder

**خطوات**: انقل لـ `RenewedProject/reports/legacy_batches/` أو ضع README يوضح أنها history.

### D-2: I-AUD-PLAN — قرار بشأن `plan.md` + `00_cross_reference_audit.md`

**خطوات**: انقل لـ `RenewedProject/reports/planning_archive/` أو حذف لو غير-authoritative.

### D-3: I-AUD-FILE-SAFETY — placeholder ينتظر Phase 9

**خطوات**: لا فعل الآن.

---

## ترتيب التنفيذ المقترح

### المرحلة 1 — Documentation cleanup (1-2 ساعات)

1. B-1 (execution INDEX) — 5 min.
2. B-2 (new_findings #3) — 10 min.
3. C-8 (D-04 banner verification) — 15 min.
4. C-9 (clock ownership doc) — 10 min.

### المرحلة 2 — Gates scope fix (30 دقيقة)

5. B-3 (services strict override) — 5 min.
6. B-4 (pre-commit scope) — 10 min.
7. B-5 (CI mypy scope) — 5 min.
8. اختبار: `pre-commit run --all-files` + `mypy src` — 10 min.

### المرحلة 3 — User decisions (تحتاج حوار)

9. **قرار user على B-AUD-EVT-01 design** (A-1).
10. **قرار user على B-AUD-EVT-02 design** (A-2).

### المرحلة 4 — Implementation (1-3 أيام)

11. A-1: تنفيذ المختار + tests.
12. A-2: تنفيذ المختار + integration tests.
13. C-3: استبدال silent swallow.
14. B-6: توثيق D-CARRY-FORWARD.

### المرحلة 5 — Optional cleanup قبل Phase 9

15. C-1, C-2, C-4, C-5, C-6, C-7.
16. D-1, D-2.

---

## ما لا يجب فعله

- ❌ **لا تبدأ Phase 7 (Communication)** بدون حل A-1 + A-2.
- ❌ **لا تطبع "Phase 6 ACCEPTED"** في documentation حتى يُحلّ A-1 + A-2 وتعمل integration tests.
- ❌ **لا تفترض tests الخضراء = production correctness**. Tests على stubs لا تكفي للـ eventing.
- ❌ **لا تنشئ Phase 9 wiring قبل** كتابة spec للـ adapter (A-1) + قرار post-commit (A-2).
