# 16 — Cross-Check with Other Auditor (`EXTERNAL_AUDIT_REPORT-check/`)

> مقارنة مباشرة بين تقريري وتقرير المدقق الآخر.
> الهدف: إثبات ما اكتشفه كل واحد منا، وما تم اكتشافه بشكل مشترك، وما فاتني أو فاته.

---

## 1. ملخص في 30 ثانية

| المعيار | المدقق الآخر | تقريري |
|---------|---------------|--------|
| إجمالي findings | 16 | 30+ (12 deep + 18 in 12_findings_register) |
| BLOCKERS | 1 (F-004) | 4 (B-AUD-EVT-01, B-AUD-EVT-02, F-DEEP-DB-EVT-01, F-DEEP-DB-02) |
| Coverage focus | Eventing wiring + audit conflict + governance drift + coverage evidence + F-039 pipeline | Eventing wiring + audit conflict + governance drift + Service Protocol projections + canonical bus mismatch + post-commit pattern violation + Repository transaction blocking + DPAPI flag + module globals + CI/pre-commit scope |
| Phase 7 readiness verdict | NO — paused | NO — blocked |

**نسبة التداخل**: ~11 finding مشترك. كلا المدققَين توصلا لنفس الحكم النهائي (Phase 6 NOT ACCEPTED, Phase 7 NO-GO).

---

## 2. Findings المشتركة (We BOTH found)

| Other auditor | My finding | الحالة |
|---------------|------------|---------|
| **F-001** — execution/00_INDEX.md says Phase 5/6 pending vs 99_completion COMPLETED | **R-AUD-DRIFT-INDEX-01** | ✅ مشترك |
| **F-002** — new_findings #03 OPEN in INDEX vs CLOSED in Phase 6 99_completion | **R-AUD-DRIFT-FINDING-03** | ✅ مشترك |
| **F-004** (BLOCKER) — Database audit events not registered in EventRegistry | **F-DEEP-DB-EVT-01** (BLOCKER) | ✅ مشترك (Both BLOCKER) |
| **F-006** — `services.*` strict mypy missing in pyproject | **R-AUD-MYPY-01** | ✅ مشترك |
| **F-008** — Two audit models (Repository transactional + Service best-effort) conflict | **F-DEEP-CASE-AUDIT-DUP** | ✅ مشترك |
| **F-010** — Ruff per-file ignores too broad for services (BLE001/S110/SIM105/C901/PLR0911-15) | mentioned in `06_code_quality_and_static_checks.md §2.3` as rationale not standalone | ✅ partial overlap |
| **F-011** — No project-wide static check for EventNames-to-EventDefinition completeness | implicit in F-DEEP-DB-EVT-01 recommendation | ✅ partial overlap |
| **F-012** (PASS) — gates green (ruff/mypy/pytest 1025) | verified in `02_sources_read.md §1` | ✅ مشترك (Both ran the gates) |
| **F-013** (PASS) — PostgreSQL only acceptance harness | confirmed in `09_database_and_persistence.md` | ✅ مشترك |
| **F-014** (PASS) — BL purity statically enforced | confirmed in `03_phase_by_phase_audit.md Phase 5` | ✅ مشترك |
| **F-015** (PASS w/ caveat) — services static invariants narrower than claimed | confirmed in `06_code_quality.md §5.5` | ✅ مشترك |

**نتيجة الـ overlap**: 11 finding مشترك. كلا المدققين اتفقا على المواضيع الأكثر بروزاً.

---

## 3. Findings اكتشفها المدقق الآخر فقط (لم أكتشفها) — 4 findings جديدة

### 🆕 NEW-CHECK-01 — Phase 4 reports preserve revoked SQLite text (escalates W-AUD-D04)

**المدقق الآخر**: F-003 (REQUIRED FIX).
**أنا**: ذكرتها كـ W-AUD-D04 لكن قلت "غير مفحوص بدقة" لأنني لم أقرأ `phase_04/99_completion.md` ولا `phase_04/03_files_created.md`.

**الدليل الذي أعطاه** (لم أكن أمتلكه):
- `reports/execution/phase_04/99_completion.md:59, :81, :109, :110, :121, :217, :226` — ما زالت تدّعي SQLite fallback / SQLite-based test acceptance.
- `reports/execution/phase_04/03_files_created.md:30, :75, :117` — ما زالت تَدرج SQLite-oriented artifacts/fixtures.
- `reports/execution/phase_04/02_decisions_log.md:268` — D-24 يَنقض SQLite acceptance.
- `docs/database_runbook.md:257, :264, :265` — يحظر SQLite.

**لماذا هذا finding جديد علي**: قلت "غير مؤكد"، المدقق الآخر فحصها بدقة وأكد drift. هذا يرفع W-AUD-D04 من WARNING إلى REQUIRED FIX بدليل مُكتمل.

**الأثر**: Phase 4 documentation trail يُبقي guidance مَنقوض. أي مطور يقرأ Phase 4 99_completion قد يُعيد إدخال SQLite acceptance.

---

### 🆕 NEW-CHECK-02 — `AuditEventPublisher.publish_fine_grained` accepts `event_name: str` (escapes static check)

**المدقق الآخر**: F-005 (REQUIRED FIX).
**أنا**: لم ألاحظ هذا — هذا finding **جديد كلياً عندي**.

**الدليل**:
- `src/database/audit/audit_event_publisher.py:83` — `def publish_fine_grained(*, event_name: str, ...)`.
- `src/database/audit/audit_event_publisher.py:96` — `def publish_db_health(*, event_name: str, ...)`.
- `tests/unit/services/test_static_invariants.py:196-272` — `test_every_publish_call_uses_eventnames_attribute` يفحص فقط `src/services/`.
- `tests/unit/services/test_static_invariants.py:277-312` — `test_no_local_event_constant_classes` يفحص فقط `src/services/`.

**لماذا هذا مهم**:
- المشروع يدّعي centralized event naming via EventNames.
- `AuditEventPublisher.publish_fine_grained` يقبل `event_name: str` parameter — أي caller يمكنه تمرير raw string.
- الـ Phase 6 D-09 AST static checks تطبَّق على `src/services/` فقط، لذا هذا الـ pathway في `database/` غير-محمي.
- النتيجة: Database layer يمكنه (نظرياً) تمرير unregistered event_name → Bus يرفع UnknownEventError → caught silently.

**الأثر**: حتى لو Phase 6 D-09 fix EventNames usage في services، فإن Database layer يبقى غير-محمي بنفس الـ static checks.

---

### 🆕 NEW-CHECK-03 — pytest-cov coverage claims unsupported by command evidence

**المدقق الآخر**: F-007 (REQUIRED FIX).
**أنا**: لم ألاحظ هذا — هذا finding **جديد كلياً عندي**.

**الدليل**:
- `reports/roadmap/06_acceptance_gates.md:273-275` — يتطلب pytest-cov coverage thresholds.
- `reports/execution/phase_05/99_completion.md:113` — يَدَّعي BL coverage ≥95%.
- نفس السطر يقول: "coverage measurement is deferred to Phase 9 and branch coverage is not enforced gate-side."
- `reports/execution/phase_06/99_completion.md:239` — يَدَّعي comprehensive test coverage بدون coverage command evidence.

**لماذا هذا مهم**:
- الـ acceptance gates تتطلب coverage measurement.
- 99_completion يدّعي ≥95% لكن في نفس النص يقول "deferred to Phase 9".
- لا أحد شغَّل pytest --cov ليوثِّق الفعلي.
- ادعاء غير-مدعوم بدليل.

**الأثر**: Critical decision-table paths أو invariants قد تكون untested بينما reports تَدَّعي covered.

---

### 🆕 NEW-CHECK-04 — F-039 implementation in BL but NOT in Service import pipeline

**المدقق الآخر**: F-009 (REQUIRED FIX).
**أنا**: قلت في `12_findings_register.md PASS`: «F-039 يترك القرار للمستخدم بدون silent conversion» — هذا صحيح في BL، لكن لم أتحقق من Phase 6 wiring.

**الدليل**:
- `reports/decisions/new_findings/02_tw06_f039_ux_policy.md:37, :60-70` — Application Service must wire user-prompt flow + confirmation flag + re-validation stage.
- `src/business_logic/dates/dates.py:418-422, :497-504` — BL exposes `column_confirmed_as_date` + emits `SUSPICIOUS_F039_MEDIAN_PRE_1970` warning.
- `src/services/application/import_service.py:81-97` — `execute_plan(...)` يَستهلك pre-parsed rows فقط، **لا يطبق Stage 1 analysis or user prompt flow**.
- `reports/execution/phase_06/99_completion.md:70` — يَدَّعي `ImportApplicationService.execute_plan accepts pre-confirmed plan and Stage 1/user-confirmed flags`.

**لماذا هذا مهم**:
- BL preserves boundary (user choice). ✅
- لكن Service لا ينفّذ user-facing flow.
- Report يَدَّعي wired through import pipeline — broader than what code shows.

**الأثر**: Phase 7 (Communication) أو Phase 8 (UI) قد يَفترضون أن confirmation flow موجود → لن يضيفون خطوة Stage 1 → user يحصل على silent conversion (انتهاك F-039).

---

## 4. Findings اكتشفتها أنا فقط (لم يكتشفها المدقق الآخر) — 12+ findings جديدة

### 🔴 BLOCKER — B-AUD-EVT-01 / F-DEEP-EVT-01 — Service EventPublisher Protocol signature mismatch

**فحصي**: `src/services/contracts/eventing.py:54-61` يعرّف Protocol بـ `publish(name, payload, *, scope, correlation_id)`. لكن canonical Phase 1 `src/shared_primitives/events/event_publisher.py:62-124` يعرّف `publish(event_name, payload, correlation_context, causation_id)`. الـ Phase 6 Protocol يفتقد `publish_after_commit` و `close`.

**لماذا المدقق الآخر فاته**: لم يقرأ شامل لـ services/contracts/eventing.py + لم يقارنها مع canonical Phase 1 Protocol. اكتشفها أنا عند قراءة `event_publisher.py` بـ deep read.

**الأثر**: في Phase 9 wiring، Service Protocol لا يمكن تنفيذه مباشرة من InProcessEventBus — يحتاج adapter layer غير-موثَّق.

---

### 🔴 BLOCKER — B-AUD-EVT-02 / F-DEEP-EVT-02 — case_service uses .publish() not .publish_after_commit() for committed events

**فحصي**:
- `services/eventing/registration.py:53-216` — كل services events مُسجَّلة بـ `is_committed=True` (default).
- `services/application/case_service.py:188-204` — `try: self._events.publish(EventNames.CASES_ADDED, ...) except Exception: pass`.
- مع canonical bus (event_bus.py:291-295): `if definition.is_committed_state and not committed: raise CommittedEventBypassError`.
- `try/except: pass` يبتلع الـ Exception → **events تُسقَط صامتاً في production**.

**لماذا المدقق الآخر فاته**: المدقق الآخر اكتشف F-008 (duplicate audit) و F-004 (events not registered) لكن لم يلاحظ أن حتى مع registration ناجحة، الـ events ستُسقَط بسبب post-commit discipline violation.

**الأثر**: حتى لو fixed F-DEEP-DB-EVT-01 (registered events)، الـ events لن تُنشَر لأن Service يستخدم `publish()` بدل `publish_after_commit()`.

---

### 🔴 BLOCKER — F-DEEP-DB-02 — Repositories use internal `engine.begin()`, blocking Service-level commit_hook

**فحصي**:
- `case_repository.py:104+, 140+, 194+, 223+, 269+, 319+` — كل write يستخدم `with self._engine.begin() as conn:` داخلياً.
- Repository methods لا تأخذ `connection` parameter.
- `TransactionContext.commit_hook` موجود في Phase 4 لكن غير-قابل-للاستخدام من Service لأن Repository لا يكشف الـ transaction.
- Cross-Cutting BLUEPRINT §11.3 canonical pattern يتطلب: `with engine.transaction() as tx: repo.write(connection=tx.connection); publisher.publish_after_commit(commit_hook=tx.commit_hook)`. Phase 4 يَمنع هذا.

**لماذا المدقق الآخر فاته**: ركّز على audit-write atomicity (F-008) لكن لم يلاحظ أن الـ Repository design نفسه يَمنع الـ canonical post-commit pattern.

**الأثر**: هذا الـ **السبب الإنشائي** لـ B-AUD-EVT-02. Phase 4 يجب أن يُعدَّل ليقبل `connection` كمعامل اختياري، أو Phase 9 adapter يصبح workaround مُعقَّد.

---

### 🟡 WARNING — F-DEEP-RELIABILITY-PROJECTION-01 — Service-side Reliability Protocols incompatible with Phase 1

**فحصي**:
- `src/services/contracts/reliability.py` — `RetryExecutor.run(operation, *, classify=None, breaker=None) -> T`.
- `src/shared_primitives/reliability/retry_executor.py:148-183` — `RetryExecutor.execute(operation, policy_name, operation_name, cancel_token=None) -> T`.
- Different method names. Different parameters. Different semantics. Phase 6 inlines classify/breaker; Phase 1 uses named policy lookup.
- نفس النمط ينطبق على FailureClassifier (str vs FailureCategory enum), BreakerRegistry (Handle Protocol vs concrete CircuitBreaker), TimeoutPolicy (Protocol method vs frozen dataclass).

**لماذا المدقق الآخر فاته**: لم يقرأ `services/contracts/reliability.py` ويقارنه مع `shared_primitives/reliability/retry_executor.py`.

**الأثر**: Phase 9 wiring يحتاج adapter layer لكل Reliability primitive (4 أنواع) — same pattern as EventPublisher. يضاعف عبء Phase 9.

---

### 🟡 WARNING — F-DEEP-CC-01 — Architecture §5.2 vs BLUEPRINT §8.1 internal contradiction

**فحصي**:
- `layers/00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md:287-300` — `def publish(self, event: EventInstance) -> PublishResult`.
- `layers/00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md:1319-1349` — `def publish(self, event_name, payload, ...)`.
- Tier-1 Architecture vs Tier-2 Blueprint signatures don't match!

**لماذا المدقق الآخر فاته**: لم يقرأ Architecture cross-cutting بشكل عميق ويقارنها مع Blueprint.

**الأثر**: ambiguity في governance docs. Phase 1 implementation تَتبع Blueprint (الأصح)، لكن any future review يَستخدم Architecture قد يستنتج خطأً.

---

### 🟡 WARNING — F-DEEP-CC-02 — Phase 6 D-09 added 6 EventNames without architecture amendment

**فحصي**:
- `src/shared_primitives/events/event_names.py:67, 71, 79, 155, 158, 163` — Phase 6 D-09 additions: NOTIFICATION_CYCLE_COMPLETED, NOTIFICATION_SUPPRESSED, DEAD_LETTER_DISPOSED, BACKUP_STARTED, DR_DRILL_STARTED, MIDNIGHT_RESET_REQUESTED.
- `BLUEPRINT §7.4.1:1066-1188` — closed list. لا يَذكر هذه الـ 6.
- BLUEPRINT يقول: «Adding / removing / renaming a constant requires architecture amendment + Manifest update».

**لماذا المدقق الآخر فاته**: لم يقارن Phase 1 EventNames بـ BLUEPRINT §7.4.1 closed list.

**الأثر**: governance drift. Phase 6 D-09 added without proper amendment process.

---

### 🟡 WARNING — F-DEEP-DPAPI-FLAG-01 — DPAPI Flags=0 contradicts SS-01 LOCAL_MACHINE invariant

**فحصي**:
- `src/configuration/secrets/dpapi_backend.py:94` (comment): `# Flags = 0x4 (CRYPTPROTECT_LOCAL_MACHINE) per SS-01 scope.`
- `:105` (actual code): `0,  # Flags (default: per-user, not LOCAL_MACHINE — matches current)`.
- التعليقان يتناقضان. SS-01 invariant يقول LOCAL_MACHINE scope; Code uses per-user.

**لماذا المدقق الآخر فاته**: قرأ secrets بشكل سطحي (لم يَفحص internal constants vs docstring).

**الأثر**: per-user DPAPI scope مقبول لـ single-user installs لكن لا يطابق invariant موثَّق. أي hardening pass قد يَستنتج LOCAL_MACHINE من docstring بشكل خاطئ.

---

### 🟡 WARNING — W-AUD-PRIM-01 — `_PendingPayloadSchema` detected by `__name__` string

**فحصي**:
- `event_bus.py:307`: `elif schema.__name__ == '_PendingPayloadSchema':`. مقارنة بالاسم النصي. لو أُعيدت تسمية الـ class أو وُجد class آخر بنفس الاسم → الفحص ينكسر صامتاً.

**لماذا المدقق الآخر فاته**: لم يَقرأ `event_bus.py` بـ deep level.

---

### 🟡 WARNING — W-AUD-PRIM-02 — 5 module-level `_DEFAULT_REGISTRY` singletons

**فحصي**:
- `event_registry.py:458`, `timeout_policy.py:188`, `retry_policy.py:332`, `role_profile_registry.py:73`, `settings_registry.py:172` — 5 singletons.
- Manifest §6 anti-pattern «module-level globals as authoritative state».

**لماذا المدقق الآخر فاته**: لم يَلاحظ النمط عبر الـ files.

---

### 🟠 REQUIRED FIX — R-AUD-PRECOMMIT-01 — pre-commit mypy hook scope ضيق

**فحصي**:
- `.pre-commit-config.yaml:30-33`: `files: ^src/(shared_primitives|configuration|database)/`.
- 3 packages من 6 مكتملة. لا يَشمل business_logic, logging_diagnostics, services.

**لماذا المدقق الآخر فاته**: لم يَفحص `.pre-commit-config.yaml`.

---

### 🟠 REQUIRED FIX — R-AUD-CI-01 — CI mypy step scope ضيق

**فحصي**:
- `.github/workflows/ci.yml:71`: `run: mypy src/shared_primitives src/configuration src/database`.
- التعليق: «# Phase 0: empty packages, so this is fast.» — outdated.

**لماذا المدقق الآخر فاته**: لم يَفحص `.github/workflows/ci.yml`.

---

### 🟡 WARNING — W-AUD-EVT-CLASSIFICATION — services events RedactionClassification = 'safe' default

**فحصي**:
- `services/eventing/registration.py:53-74` — `def _services_def(*, ..., redaction='safe', ...)`.
- لا event يُحدِّد classification 'redacted' أو 'sensitive'. كل services events تُسجَّل 'safe'.
- لو payload يحوي PII (مثل user_hash)، لن يخضع لـ redaction.

**لماذا المدقق الآخر فاته**: لم يَفحص services/eventing/registration.py per-event classification.

---

## 5. Findings المدقق الآخر discovered + I missed (رفع severity)

أَرفع شكر للمدقق الآخر — اكتشف 4 findings مهمة لم أكتشفها:

### 🔼 R-AUD-CHECK-NEW-01 (escalates W-AUD-D04)

**Original W-AUD-D04 status**: غير مفحوص.
**Updated severity**: REQUIRED FIX.
**Action**: قراءة phase_04/99_completion.md + 03_files_created.md لتأكيد drift، ثم amend بـ supersession notes تشير لـ D-24 + runbook.

### 🆕 R-AUD-CHECK-NEW-02 — AuditEventPublisher event_name str parameter

**جديد**: يجب توثيقها كـ REQUIRED FIX.
**Action**:
- إما قَيِّد `publish_fine_grained` و `publish_db_health` لقائمة محصورة من EventNames.
- أو وَسِّع الـ Phase 6 D-09 AST static checks لتشمل `src/database/` و `src/logging_diagnostics/`.

### 🆕 R-AUD-CHECK-NEW-03 — Coverage claims unsupported

**جديد**: REQUIRED FIX.
**Action**: شغّل `pytest --cov=src --cov-branch tests` + سجِّل النتائج. أو احذف ادعاءات coverage حتى تُقاس.

### 🆕 R-AUD-CHECK-NEW-04 — F-039 wired claim broader than implementation

**جديد**: REQUIRED FIX.
**Action**:
- إما implement `ImportAnalysisService` مع Stage 1 column-confirmation prompts.
- أو amend Phase 6 99_completion §70 ليقول "Service accepts pre-parsed rows; full UX flow deferred to Phase 8".

---

## 6. الخلاصة الصارمة

### Findings المُجمَّعة post-cross-check:

| Severity | Mine only | Both | Other only | Total |
|----------|-----------|------|------------|-------|
| **BLOCKER** | 4 (B-AUD-EVT-01, B-AUD-EVT-02, F-DEEP-DB-02, F-DEEP-RELIABILITY-PROJECTION-01) | 1 (F-DEEP-DB-EVT-01 = F-004) | 0 | **5** |
| **REQUIRED FIX** | 4+ (R-AUD-DRIFT-INDEX-01, R-AUD-DRIFT-FINDING-03, R-AUD-MYPY-01, R-AUD-PRECOMMIT-01, R-AUD-CI-01) | 5 (F-001, F-002, F-006, F-008, F-011) | 4 (F-003, F-005, F-007, F-009) | **13** |
| **WARNING** | 7+ (F-DEEP-CC-01, F-DEEP-CC-02, F-DEEP-DPAPI-FLAG-01, W-AUD-PRIM-01, W-AUD-PRIM-02, W-AUD-EVT-CLASSIFICATION, W-AUD-LOG-NN) | 1 (F-010) | 0 | **8+** |
| **PASS** | covered | 4 (F-012, F-013, F-014, F-015) | 0 | **4+** |

### Phase 7 readiness — كلا المدققين متفقان: **NO-GO**.

### مخاطر إضافية بعد cross-check:

أعلى 3 مخاطر تظهر بقوة بعد دمج التقريرَين:

1. **Eventing wiring يفشل** — البلوكر التوافقي (F-DEEP-DB-EVT-01 = F-004) + signature mismatch (F-DEEP-EVT-01 missed by other) + post-commit violation (F-DEEP-EVT-02 missed by other) + Repository design block (F-DEEP-DB-02 missed by other) + AuditEventPublisher str pathway (F-005 missed by me). كلها مُجتَمعة تعني أن Phase 9 wiring يحتاج إعادة تصميم.

2. **Audit trail correctness غير-موثوق** — F-008 (duplicate models) + F-DEEP-CASE-AUDIT-DUP confirm + F-005 (raw event_name) — في production audit_log قد يحوي rows مكرَّرة، أو CHECK constraint failures مكتومة، أو silent failures.

3. **Documentation drift عميق ومُتكرِّر** — F-001 + F-002 + F-003 + F-007 + F-009 — 5 من 13 REQUIRED FIX هي documentation drift. الـ governance system نفسه غير-موثوق.

### نقاط القوة المُؤكَّدة (PASS بكلا المدققَين):

- ✅ Local gates green (1025 tests, mypy, ruff).
- ✅ PostgreSQL only acceptance harness.
- ✅ BL purity statically enforced.
- ✅ Services have real static invariants (narrower than claimed).

---

## 7. التوصية النهائية

**كلا التقريرين متفقان**: Phase 7 يجب أن يَتوقَّف. إصلاحات يجب أن تُنفَّذ بالترتيب:

1. **F-004 + F-005 + F-DEEP-DB-EVT-01**: Register Database events + extend static checks.
2. **B-AUD-EVT-01 + F-DEEP-DB-02**: Decide canonical EventPublisher + Repository connection threading.
3. **B-AUD-EVT-02**: Replace `.publish()` with `.publish_after_commit(commit_hook=tx.commit_hook)`.
4. **F-008**: Resolve audit ownership (Repository OR Service, not both).
5. **F-006**: Add `services.*` strict mypy override.
6. **F-001 + F-002 + F-003**: Fix governance drift across INDEX + finding statuses + Phase 4 reports.
7. **F-007**: Run pytest --cov + record results.
8. **F-009**: Implement F-039 user prompt flow OR amend report.
9. **F-DEEP-RELIABILITY-PROJECTION-01**: Reconcile Service Reliability Protocols with Phase 1.
10. **F-DEEP-CC-01 + F-DEEP-CC-02**: Update Cross-Cutting docs to remove contradictions.

After all 10 are closed, re-audit Phase 6, then proceed to Phase 7.

---

> **القاعدة الذهبية تتحقق**: «كل شيء بدون دليل فهو باطل». التقريران دعَّما بعضهما البعض. الفجوات حقيقية وقابلة للإصلاح.
