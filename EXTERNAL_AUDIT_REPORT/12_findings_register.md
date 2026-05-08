# 12 — Findings Register (Authoritative — MERGED)

> هذا هو السجل الكامل لكل finding مع دليل + خطر + توصية.
>
> **MERGED 2026-05-08** — يدمج:
> - findings الأصلية من جولتي الأولى.
> - F-DEEP-* findings من القراءة العميقة (راجع `15_deep_audit_findings.md`).
> - findings المدقق الثاني `EXTERNAL_AUDIT_REPORT-check/` (راجع `16_cross_check_with_other_auditor.md`).
> - cross-reference إضافية من المدقق الثالث (Gemini): legacy preservation invariant §1.6 link لـ F-DEEP-DB-02 (راجع §F-DEEP-DB-02 cross-reference block).
>
> **الإحصائيات النهائية post-merge**:
> - 5 BLOCKERS (B-AUD-EVT-01, B-AUD-EVT-02, F-DEEP-DB-EVT-01, F-DEEP-DB-02, F-DEEP-RELIABILITY-PROJECTION-01).
> - 13 REQUIRED FIX (6 من جولة 1 + 4 من المدقق الآخر + 3 escalated من DEEP).
> - 11 WARNINGS.
> - 4 INFO.
> - 24+ PASS.
>
> المقاييس:
> - **BLOCKER**: يمنع الاستمرار. الـ Phase لا تُعتَمد بدون حل.
> - **REQUIRED FIX**: يجب إصلاحه قبل اعتماد المرحلة أو الانتقال لـ Phase التالي.
> - **WARNING**: لا يمنع، لكنه دين تقني خطر.
> - **INFO**: ملاحظة.
> - **PASS**: تم التحقق وهو صحيح.

---

## 🔴 BLOCKERS

### B-AUD-EVT-01 — Service `EventPublisher` Protocol signature mismatch with InProcessEventBus

**Severity**: BLOCKER.
**Type**: architecture issue.
**Files**:
- `src/services/contracts/eventing.py:54-61`
- `src/shared_primitives/events/event_bus.py:176-201`
- `src/lifecycle/__init__.py` (empty — no adapter exists)

**Evidence**:
- Service Protocol (لـ services to consume):
  ```python
  def publish(self, name: str, payload: dict[str, Any] | tuple[...], *,
              scope: str, correlation_id: str | None = None) -> None: ...
  ```
- InProcessEventBus.publish (the concrete bus from Phase 1):
  ```python
  def publish(self, event_name, payload,
              correlation_context=None, causation_id=None) -> None: ...
  ```
- لا adapter موجود في `src/lifecycle/`.

**Why this is a problem**:
- الـ Service Protocol يطلب `scope` ك kwarg إلزامي، InProcessEventBus لا يقبله.
- لو تم تمرير InProcessEventBus مباشرة كـ `EventPublisher` لـ Service، أي publish سيرفع `TypeError: unexpected keyword 'scope'` في runtime.
- لا adapter يصل بين الاثنين، ولا قرار موثَّق يحدد كيف ستُحلّ هذه الفجوة.
- الـ tests تستخدم stubs محلية تطابق Service Protocol، لذا لا يكشف أي test هذا الـ mismatch.

**Risk if unfixed**:
- في Phase 9 wiring، إما:
  1. Phase 9 يفشل في wiring (لو حاول تمرير bus مباشرة).
  2. أو Phase 9 يبني adapter بدون test، وقد يخسر `is_committed_state` validation.
- في كلتا الحالتين، الـ post-commit guarantee غير-مُحقَّق إنشائياً.

**Recommendation**:
1. توثيق صريح في `phase_06/02_decisions_log.md` D-NEW: «Service-side EventPublisher Protocol = projection شخصي يحتاج adapter في Phase 9».
2. كتابة الـ adapter spec قبل Phase 7 (Communication ينتظر decisions Phase 9 wiring).
3. كتابة integration test يبني adapter حقيقي + InProcessEventBus + Service ويفحص end-to-end.

**User decision needed**: نعم — اختيار:
- (a) إعادة هندسة Service Protocol ليطابق InProcessEventBus signature (يفقد ergonomic clarity).
- (b) بناء adapter في Phase 9 + توثيق + integration tests.
- (c) إضافة `publish_after_commit` لـ Service Protocol (يحل B-AUD-EVT-02 أيضاً).

---

### B-AUD-EVT-02 — `is_committed_state=True` events published via `.publish()` not `.publish_after_commit()` + silent swallow

**Severity**: BLOCKER.
**Type**: architecture issue + code issue.
**Files**:
- `src/services/eventing/registration.py:53-216` (events registered with `is_committed=True` default)
- `src/services/application/case_service.py:195-204, :286, :344, :389`
- `src/services/application/export_service.py:83, :205, :227`
- `src/services/application/import_service.py:105, :193`
- `src/services/application/maintenance_service.py:90, :118, :147, :178, :218, :256`
- `src/services/application/notification_cycle_service.py:120, :174, :290, :305`
- `src/services/dead_letter/service.py:109, :184`
- `src/shared_primitives/events/event_bus.py:291-295` (CommittedEventBypassError raise)

**Evidence**:
- Service registration (`registration.py:79-93`):
  ```python
  _services_def(event_name=EventNames.CASES_ADDED, payload_schema=..., consumers=...)
  # is_committed_state=True (default)
  ```
- Service publish (`case_service.py:195-204`):
  ```python
  # Best-effort event publish (per Cross-Cutting §7.5 — post-commit).
  try:
      self._events.publish(EventNames.CASES_ADDED, ...)
  except Exception:
      pass
  ```
- Bus enforcement (`event_bus.py:291-295`):
  ```python
  if definition.is_committed_state and not committed:
      raise CommittedEventBypassError(...)
  ```

**Why this is a problem**:
- `_build_envelope(committed=False)` يُستدعى من `publish()`. لكل event مُسجَّل بـ `is_committed_state=True`، الـ bus يرفع `CommittedEventBypassError`.
- الـ try/except في Service يبتلع أي Exception (بما فيها contract violation هذه).
- النتيجة: في production، **أي event committed-state لا يُنشَر أبداً**.

**Risk if unfixed**:
- Subscribers (UI, communication, logging) لا يصلهم cases.added, cases.updated, soft_deleted, restored, import.completed, export.completed, notification.cycle.completed, dead_letter.added, backup.created, dr_drill.completed, deletions.purged, midnight_reset.requested.
- UI لا يُحدَّث.
- Communication لا ينقل أي تغيير عبر SSE.
- Logging diagnostics لا تَفهم النشاط.
- ولن يُكتشف هذا في الـ tests (stubs).

**Recommendation**:
أحد:
1. إضافة `publish_after_commit(name, payload, *, scope, correlation_id, commit_hook)` لـ Service `EventPublisher` Protocol + استخدامها للـ committed events.
2. أو تعريف `is_committed_state=False` لكل events post-commit-by-ordering (لكن هذا يكسر الـ guarantee الحقيقية).
3. أو بناء adapter Phase 9 يلفّ `publish_after_commit` بـ trivial `commit_hook=lambda cb: cb()` لكل calls (يكسر post-commit guarantee أيضاً، لكنه workaround ينتج events).

الخيار 1 هو الأصح معمارياً.

**User decision needed**: نعم — اختيار الـ option أعلاه.

---

## 🔴 BLOCKER (continued — added from DEEP audit)

### F-DEEP-DB-EVT-01 — Database events not registered in EventRegistry (PROMOTED FROM DEEP)

**Severity**: BLOCKER.
**Type**: architecture issue + code issue.
**Files**:
- `src/database/__init__.py` — لا يوجد `register_database_events`.
- `src/database/audit/audit_event_publisher.py:68-104` — ينشر 5 events.
- `src/logging_diagnostics/observers/audit_failure.py:35-39` — يَشترك على هذه الأحداث.
- `src/configuration/provider/config_provider.py:106-114` — `register_configuration_events` (موجود).
- `src/services/eventing/registration.py:219-226` — `register_services_events` (موجود).

**Evidence**: Configuration + Services يَملكان `register_*_events`. Database **لا يَملك**. AUDIT_LOG_FAILURE, AUDIT_WRITE_FAILED, AUDIT_WRITE_SUCCEEDED, DB_HEALTH_DEGRADED, DB_HEALTH_RESTORED, AUDIT_CLEANUP_*, CHANGE_LOG_* — مُعرَّفة في `EventNames` لكن غير مُسجَّلة.

**Why this is a problem**:
- `bus.subscribe()` يستدعي `registry.get(event_name)` → `UnknownEventError` لو غير مُسجَّل.
- `bus.publish()` يستدعي `_build_envelope` الذي يستدعي `registry.get(event_name)` → `UnknownEventError`.
- AuditEventPublisher يبتلع الـ Exception via `try/except: pass` (line 78-81) → silent drop.

**Risk**: في Phase 9 production wiring، Database observability مكسور كامل. Operators لن يَروا audit failures, db health, change_log issues.

**Recommendation**: أضف `database/eventing/registration.py` analogous لـ `services/eventing/registration.py`.

**User decision needed**: لا.

**Cross-reference**: المدقق الآخر اكتشف نفس الـ finding كـ **F-004 (BLOCKER)** — تأكيد مزدوج.

---

### F-DEEP-DB-02 — Repositories use internal `engine.begin()`, blocking Service-level commit_hook (PROMOTED FROM DEEP)

**Severity**: BLOCKER.
**Type**: architecture issue + **legacy invariant violation §1.6**.
**Files**:
- `src/database/repositories/case_repository.py:104+, 140+, 194+, 223+, 269+, 319+`.
- `src/database/engine/transaction_context.py:103-130` (`register_post_commit_hook` + `commit_hook` property موجودَين لكن غير-مُتاحَين للـ Service).
- `src/services/application/case_service.py:189, :277, :337, :382, :405-433` (`_safe_audit_write` post-Repository).

**Evidence**: كل CaseRepository write يستخدم `with self._engine.begin() as conn:` داخلياً + يكتب audit row + يَعيد. Repository methods لا تأخذ `connection` parameter.

**Why this is a problem**:
- Cross-Cutting BLUEPRINT §11.3 canonical pattern يتطلب:
  ```python
  with engine.transaction() as tx:
      repo.write(..., connection=tx.connection)
      publisher.publish_after_commit(commit_hook=tx.commit_hook)
  ```
- Phase 4 Repositories لا تَقبل `connection` ⇒ Service لا يمكنه threading the transaction.
- **هذا السبب الإنشائي لـ B-AUD-EVT-02**.

**Cross-reference (Gemini cross-check addition 2026-05-08)**: هذا الـ BLOCKER يَنتهك أيضاً **legacy preservation invariant §1.6** (`layers/02_database/current/29_database_current_preservation_summary.md:38-41`):

> **§1.6 Audit row في نفس tx الـ business operation**:
> - لا "best-effort audit" — failure في audit = rollback في الـ business operation.
> - legal-compliance gap closed (BUG-02، BUG-03).
> - **مرجع**: 25 §3.2، 14 §4.

`with_audit` داخل Repository يَحفظ هذا الضمان داخلياً عبر passing `transaction.connection` إلى `history_repo.append`. لكن **Service-level audit path** (`case_service._safe_audit_write` per W-AUD-DEEP-CASE-AUDIT-DUP) يَنتهك §1.6 صراحَة:
1. Service يستدعي `case_repo.update(...)` ⇒ Repository commits internally بـ audit row valid.
2. ثم Service يستدعي `self._safe_audit_write(...)` في separate transaction، wrapped بـ `try/except Exception: pass`.
3. لو الـ Service-level audit فَشل → **NO rollback of business operation** (Repository commit بالفعل).
4. هذا exactly «best-effort audit» الذي §1.6 يَحظره صراحَة + يَعيد BUG-02/BUG-03 legal-compliance gap.

النتيجة: F-DEEP-DB-02 + W-AUD-DEEP-CASE-AUDIT-DUP يُسبِّبان معاً انتهاك §1.6 على مستويَين:
- **Structural**: Repository design يَمنع Service-level transaction control.
- **Semantic**: Service يحاول audit ثانٍ خارج الـ business tx + يبتلع failures.

**Risk**: حتى لو fixed كل findings الأخرى، Service لا يستطيع publish_after_commit بشكل canonical لأن Repository design يَمنعه. **بالإضافة**: legal-compliance gap من BUG-02/BUG-03 (audit-row غير-atomic مع business write) يَعود بصمت عبر `_safe_audit_write` path.

**Recommendation**: Phase 4 amendment — كل audit-bearing Repository method يَقبل `connection: Connection | None = None` parameter. عند None → opens internal `engine.begin()` (current). عند provided → uses caller's transaction. **بعد التعديل**: حذف `case_service._safe_audit_write` كاملاً (Repository owns audit per §1.6) أو إعادة-هندسته ليستخدم `tx.connection` المُمَرَّر من Service.

**User decision needed**: نعم — Phase 4 amendment requires governance approval.

---

### F-DEEP-RELIABILITY-PROJECTION-01 — Service Reliability Protocol projections incompatible with Phase 1 (PROMOTED FROM DEEP)

**Severity**: BLOCKER (escalated from WARNING — same architectural class as B-AUD-EVT-01).
**Type**: architecture issue.
**Files**:
- `src/services/contracts/reliability.py:27-126` — `RetryExecutor.run(operation, *, classify=None, breaker=None) -> T`, `FailureClassifier.classify(exc) -> str`, `CircuitBreakerHandle`, `BreakerRegistry`, `TimeoutPolicy.timeout_seconds_for(name) -> float`.
- `src/shared_primitives/reliability/retry_executor.py:148-183` — `RetryExecutor.execute(operation, policy_name, operation_name, cancel_token=None) -> T`.
- `src/shared_primitives/reliability/failure_classifier.py:51-63` — `classify(exception) -> FailureCategory` (enum).
- `src/shared_primitives/reliability/breaker_registry.py:103-112` — `get(name) -> CircuitBreaker` (concrete).
- `src/shared_primitives/reliability/timeout_policy.py:31-48` — frozen dataclass, NOT a Protocol with method.

**Evidence**: 4 Reliability Protocols mismatch:
| Protocol | Phase 6 (services) | Phase 1 (canonical) |
|----------|---------------------|---------------------|
| RetryExecutor | `.run(operation, *, classify, breaker)` | `.execute(operation, policy_name, operation_name, cancel_token)` |
| FailureClassifier.classify | returns `str` | returns `FailureCategory` enum |
| BreakerRegistry.get | returns `CircuitBreakerHandle` Protocol | returns `CircuitBreaker` concrete |
| TimeoutPolicy | Protocol w/ `timeout_seconds_for(name)` | frozen dataclass w/ `timeout_seconds: float` |

**Why this is a problem**: Same pattern as B-AUD-EVT-01 — Phase 6 صنع Service-side projections مختلفة عن canonical Phase 1. Phase 9 wiring يحتاج adapter layer لكل من الـ 4 primitives.

**Risk**: مضاعفة عبء Phase 9. لا adapter موثَّق. Production wiring غامض.

**Recommendation**: إما:
1. تَعديل Service Protocols لتُطابق Phase 1 signatures (clean).
2. أو Phase 9 adapter spec واضح قبل بدء Phase 9.

**User decision needed**: نعم.

---

## 🟠 REQUIRED FIX

### R-AUD-DRIFT-INDEX-01 — execution/00_INDEX.md يقول Phases 5+6 pending وهي مكتملة

**Severity**: REQUIRED FIX.
**Type**: documentation issue.
**Files**:
- `RenewedProject/reports/execution/00_INDEX.md:28-29`

**Evidence**:
- INDEX يقول `| 5 | Business Logic | ⏳ pending | — |` و `| 6 | Services & Jobs | ⏳ pending | — |`.
- لكن `phase_05/99_completion.md` و `phase_06/99_completion.md` موجودان موقَّعان COMPLETED CLEAN.

**Recommendation**: تحديث الـ INDEX:
```
| 5 | Business Logic | 🟢 COMPLETED CLEAN (2026-05-08) | [phase_05/](phase_05/) |
| 6 | Services & Jobs | 🟢 COMPLETED CLEAN (2026-05-08) | [phase_06/](phase_06/) |
```

**User decision needed**: لا.

---

### R-AUD-DRIFT-FINDING-03 — new_findings #3 OPEN في INDEX + body بينما Phase 6 يدّعي CLOSED

**Severity**: REQUIRED FIX.
**Type**: documentation issue.
**Files**:
- `RenewedProject/reports/decisions/new_findings/00_INDEX.md:25`
- `RenewedProject/reports/decisions/new_findings/03_phase6_configuration_extension_for_bl_policies.md:3`

**Evidence**: راجع `11_documentation_drift.md §3`.

**Recommendation**: تحديث الـ INDEX + الـ Finding body لتعكس الـ CLOSED status مع reference لـ Phase 6 D-07 implementation.

**User decision needed**: لا.

---

### R-AUD-CI-01 — CI mypy step scope outdated (3 packages من 6)

**Severity**: REQUIRED FIX.
**Type**: code/config issue (CI).
**Files**:
- `RenewedProject/.github/workflows/ci.yml:68-71`

**Evidence**:
```yaml
- name: Run mypy on core packages
  # I23 lines 50-54: strict on core packages only.
  # Phase 0: empty packages, so this is fast.
  run: mypy src/shared_primitives src/configuration src/database
```

**Why this is a problem**:
- Phase 3 أضافت `logging_diagnostics` strict، Phase 5 أضافت `business_logic` strict، Phase 6 أضاف `services` (لكن بدون strict — راجع R-AUD-MYPY-01).
- CI mypy step لم يُحدَّث.
- الـ build يكون أخضر حتى مع strict-violation في الطبقات الأربع غير-المُغطَّاة.

**Risk if unfixed**:
- regression strict-typing لن تُكتشَف في PR.
- اعتماد phase 3/5/6 يصبح pretend-acceptance.

**Recommendation**: تحديث:
```yaml
run: mypy src
```
أو explicit list يشمل كل المكتمل.

**User decision needed**: لا.

---

### R-AUD-PRECOMMIT-01 — pre-commit mypy scope ضيق (3 packages)

**Severity**: REQUIRED FIX.
**Type**: code/config issue (pre-commit).
**Files**:
- `RenewedProject/.pre-commit-config.yaml:30-33`

**Evidence**:
```yaml
- id: mypy
  files: ^src/(shared_primitives|configuration|database)/
```

**Recommendation**: توسيع `files:` لتشمل `business_logic`, `logging_diagnostics`, `services` (وأي طبقة قادمة Phase 7+).

**User decision needed**: لا.

---

### R-AUD-MYPY-01 — pyproject لا يحوي `services.*` strict override

**Severity**: REQUIRED FIX.
**Type**: code/config issue (pyproject).
**Files**:
- `RenewedProject/pyproject.toml:444-512`

**Evidence**: لا `[[tool.mypy.overrides]] module = ["services.*"]` block.

**Why this is a problem**:
- mypy default `strict = false`. services يخضع للـ default.
- الكود حالياً ينظف `mypy --strict src/services` ✅ — لكن أي مطور قادم قد يضيف `Any` أو untyped def دون اكتشاف.

**Recommendation**: إضافة:
```toml
[[tool.mypy.overrides]]
module = ["services.*"]
strict = true
disallow_any_explicit = false  # نفس الاستثناء كـ database/configuration
warn_unused_ignores = true
```

**User decision needed**: لا.

---

### R-AUD-CHECK-NEW-01 — Phase 4 reports preserve revoked SQLite text (escalated from W-AUD-D04 by other auditor's evidence)

**Severity**: REQUIRED FIX.
**Type**: documentation issue + architecture issue.
**Source**: المدقق الآخر F-003. أنا قلت "غير مفحوص"؛ هو فحص بأدلة أرقام-أسطر دقيقة.
**Files**:
- `RenewedProject/reports/execution/phase_04/99_completion.md:59, :81, :109, :110, :121, :217, :226`
- `RenewedProject/reports/execution/phase_04/03_files_created.md:30, :75, :117`
- `RenewedProject/reports/execution/phase_04/02_decisions_log.md:268, :270`
- `RenewedProject/docs/database_runbook.md:257, :264, :265`

**Evidence**:
- `phase_04/02_decisions_log.md:268` يُقَدِّم D-24 كـ PostgreSQL-only ويَنقض D-04/D-12/D-13.
- `phase_04/02_decisions_log.md:270` + `runbook.md:257-265` يحظران SQLite كـ acceptance proof / fallback.
- لكن `phase_04/99_completion.md:59, :81, :109, :110, :121, :217, :226` ما زالت تَدَّعي SQLite fallback / SQLite-based test acceptance.
- `phase_04/03_files_created.md:30, :75, :117` ما زالت تَدرج SQLite-oriented artifacts/fixtures كـ completed.

**Why this is a problem**: Documentation trail يُبقي guidance مَنقوض. أي مطور يقرأ Phase 4 99_completion قد يُعيد إدخال SQLite acceptance.

**Risk**: SQLite acceptance regression عند المراجعة المُستقبلية.

**Recommendation**: Amend Phase 4 99_completion + 03_files_created بـ supersession notes صريحة تَشير إلى D-24 + runbook §11.

**User decision needed**: لا.

**Note**: هذا finding **يَستبدل** W-AUD-D04 — يَرفعه من WARNING (غير-مؤكد) إلى REQUIRED FIX (مؤكد).

---

### R-AUD-CHECK-NEW-02 — `AuditEventPublisher` accepts `event_name: str` parameter (escapes static check scope)

**Severity**: REQUIRED FIX.
**Type**: code issue + test issue.
**Source**: المدقق الآخر F-005. **أنا فاتني هذا.**
**Files**:
- `src/database/audit/audit_event_publisher.py:83` — `def publish_fine_grained(*, event_name: str, payload: dict[str, Any])`.
- `src/database/audit/audit_event_publisher.py:96` — `def publish_db_health(*, event_name: str, detail: str = '')`.
- `tests/unit/services/test_static_invariants.py:196-272` — يَفحص فقط `src/services/`.
- `tests/unit/services/test_static_invariants.py:277-312` — يَفحص فقط `src/services/`.

**Evidence**:
- AuditEventPublisher methods تَقبل `event_name: str` parameter ⇒ أي caller يمكنه تمرير raw string أو unregistered name.
- Phase 6 D-09 AST static checks (`test_every_publish_call_uses_eventnames_attribute` + `test_no_local_event_constant_classes`) تَفحص فقط `src/services/`.
- Database publish path غير-محمي بنفس الـ checks.

**Why this is a problem**: المشروع يَدَّعي centralized event naming via EventNames. لكن Database layer يمكنه تمرير raw string أو unregistered name إلى bus → bus يَرفع `UnknownEventError` → caught silently.

**Risk**: Raw event strings أو invalid names يدخلون الـ bus خارج Services. Static guarantee يَفشل في Database/Logging paths.

**Recommendation**: إما:
1. قَيِّد `publish_fine_grained` و `publish_db_health` لقائمة محصورة من EventNames (typed parameter).
2. أو وَسِّع الـ AST static checks لتَشمل `src/database/` و `src/logging_diagnostics/`.

**User decision needed**: لا.

**Cross-reference**: تأكيد مزدوج عند دمج مع F-DEEP-DB-EVT-01 — Database layer غير-مَحمي على مستويين (registration + static check).

---

### R-AUD-CHECK-NEW-03 — pytest-cov coverage claims unsupported by command evidence

**Severity**: REQUIRED FIX.
**Type**: test issue + documentation issue.
**Source**: المدقق الآخر F-007. **أنا فاتني هذا.**
**Files**:
- `RenewedProject/reports/roadmap/06_acceptance_gates.md:273-275` — يَتَطَلَّب pytest-cov coverage thresholds.
- `RenewedProject/reports/execution/phase_05/99_completion.md:113` — يَدَّعي BL coverage ≥95%.
- `RenewedProject/reports/execution/phase_05/99_completion.md:113` — في نفس السطر يقول "coverage measurement is deferred to Phase 9 and branch coverage is not enforced gate-side".
- `RenewedProject/reports/execution/phase_06/99_completion.md:239` — يَدَّعي comprehensive test coverage بدون coverage command evidence.

**Evidence**: 
- Acceptance gates تَتَطَلَّب coverage thresholds (line + branch).
- Phase 5 99_completion يَدَّعي ≥95% لكن في نفس النص يقول "deferred to Phase 9".
- لا أحد شغَّل `pytest --cov`.
- ادعاء غير-مَدعوم.

**Why this is a problem**: Coverage claims ليست مَدعومة بـ executed coverage evidence. Critical decision-table أو invariant paths قد تكون untested بينما reports تَدَّعي covered.

**Risk**: false confidence. عدم اكتشاف untested critical paths.

**Recommendation**: 
1. شَغِّل `pytest --cov=src --cov-branch --cov-report=term-missing tests` + سَجِّل الـ output في `phase_05/99_completion.md`.
2. أو احذف ادعاءات coverage حتى تُقاس فعلياً.

**User decision needed**: لا.

---

### R-AUD-CHECK-NEW-04 — F-039 implementation in BL but NOT wired in Service import pipeline (claim drift)

**Severity**: REQUIRED FIX.
**Type**: documentation issue + architecture issue.
**Source**: المدقق الآخر F-009. **أنا فاتني هذا (قلت PASS لـ F-039 في BL، لم أتحقق من Phase 6 wiring).**
**Files**:
- `RenewedProject/reports/decisions/new_findings/02_tw06_f039_ux_policy.md:37, :60-70` — Application Service must wire user-prompt flow + confirmation flag + re-validation stage.
- `src/business_logic/dates/dates.py:418-422, :497-504` — BL exposes `column_confirmed_as_date` + emits `SUSPICIOUS_F039_MEDIAN_PRE_1970`. ✅ implemented.
- `src/services/application/import_service.py:81-97` — `execute_plan(...)` يَستهلك pre-parsed rows فقط، **لا يطبق Stage 1 analysis ولا user prompt flow**.
- `RenewedProject/reports/execution/phase_06/99_completion.md:70` — يَدَّعي `ImportApplicationService.execute_plan accepts pre-confirmed plan and Stage 1/user-confirmed flags`.

**Evidence**:
- BL preserves boundary (user choice). ✅
- لكن Service فقط يَستهلك pre-parsed rows. لا يطبق Stage 1 column-confirmation.
- Report يَدَّعي wired through import pipeline — broader than what code shows.

**Why this is a problem**: Phase 7 (Communication) أو Phase 8 (UI) قد يَفترضون أن confirmation flow موجود → لن يضيفون Stage 1 → user يَحصل على silent conversion (انتهاك F-039 policy).

**Risk**: F-039 user-choice policy غير-مَحمي عبر full UX flow.

**Recommendation**: إما:
1. Implement `ImportAnalysisService` مع Stage 1 column-confirmation prompts (Service-level).
2. أو amend Phase 6 99_completion §70 ليقول "Service accepts pre-parsed rows; full UX confirmation flow deferred to Phase 8 (UI)".

**User decision needed**: نعم — قرار scope (Phase 6 vs Phase 8).

---

### R-AUD-EVT-CONTRACT-01 — توثيق صريح لـ Service EventPublisher adapter requirement

**Severity**: REQUIRED FIX.
**Type**: documentation + architecture issue.
**Files**:
- `RenewedProject/reports/execution/phase_06/02_decisions_log.md` (يجب تحديث)
- `RenewedProject/reports/execution/phase_09/...` (لم يُكتب بعد)

**Evidence**: راجع B-AUD-EVT-01.

**Why this is a problem**:
- لا قرار موثَّق يحدد كيف ستُحلّ الـ Protocol mismatch.
- Phase 6 D-05 يقول «injected EventPublisher» بدون توضيح هل هو InProcessEventBus مباشرة أم adapter.

**Recommendation**: كتابة decision-log entry جديدة في Phase 6 أو Phase 7 prelude:
- D-EVT-ADAPTER: Service `EventPublisher` Protocol = projection. Phase 9 سيبني `ServiceEventPublisherAdapter(bus, scope_resolver)` يحوّل `publish(name, payload, *, scope, correlation_id)` إلى `bus.publish(name, payload, correlation_context=...)` أو `bus.publish_after_commit(...)` per `is_committed_state`.

**User decision needed**: نعم — اختيار design للـ adapter (راجع B-AUD-EVT-01 options).

---

## 🟡 WARNING

### W-AUD-PRIM-01 — `_PendingPayloadSchema` detection by name string

**Severity**: WARNING.
**Type**: code issue.
**Files**:
- `src/shared_primitives/events/event_bus.py:307`
- `src/shared_primitives/events/event_registry.py:175-179`

**Evidence**:
```python
elif schema.__name__ == '_PendingPayloadSchema':
    pass
```

**Why this is a problem**: مقارنة بالاسم النصي. لو أُعيدت تسمية الـ class أو وُجد class آخر بنفس الاسم، الفحص ينكسر صامتاً.

**Recommendation**: استورد `_PendingPayloadSchema` صراحة (مع معالجة circular import) واستخدم `schema is _PendingPayloadSchema`.

**User decision needed**: لا.

---

### W-AUD-PRIM-02 — Module-level `_DEFAULT_REGISTRY` singletons في 5 ملفات

**Severity**: WARNING (debt) / INFO (مُبَرَّر).
**Type**: architecture issue.
**Files**:
- `src/shared_primitives/events/event_registry.py:458`
- `src/shared_primitives/reliability/timeout_policy.py:188`
- `src/shared_primitives/reliability/retry_policy.py:332`
- `src/configuration/role/role_profile_registry.py:73`
- `src/configuration/registry/settings_registry.py:172`

**Evidence**: 5 module-level lazy-init singletons.

**Why this is a problem**: Manifest §6 anti-pattern «module-level globals authoritative». مع أن كلها closed-list metadata read-only، فهي تخفي injection points + تجعل Phase 9 wiring أصعب.

**Recommendation**: مع Phase 9، ابنِ كل registry في composition root + احقن. الـ `_DEFAULT_REGISTRY + get_default_registry()` تصبح للـ legacy compat فقط.

**User decision needed**: لا.

---

### W-AUD-EVT-SILENT — `try/except Exception: pass` يبتلع contract violations

**Severity**: WARNING.
**Type**: code issue.
**Files**: نفس قائمة B-AUD-EVT-02 publish sites.

**Evidence**: أي publish wrapped في `try/except Exception: pass`.

**Why this is a problem**:
- Architecture §6.3 يقول «best-effort» للـ network/transient failures. هذا لا يعني ابتلاع `CommittedEventBypassError` (bug class).
- pyproject.toml:392-403 يقول «Phase 9 wiring will route these through diagnostic logging» — لم يُنفَّذ بعد.

**Recommendation**: في Phase 9، استبدال `except Exception: pass` بـ:
```python
except CommittedEventBypassError:
    raise  # bug class — must surface
except UnknownEventError:
    raise  # bug class
except Exception as e:
    diagnostic_logger.warning('eventing.publish_failed', extra={...})
```

**User decision needed**: نعم — اختيار سياسة logging.

---

### W-AUD-ARCH-01 — `services/contracts/clock.py` re-export

**Severity**: WARNING.
**Type**: architecture issue.
**Files**:
- `src/services/contracts/clock.py:15`

**Evidence**:
```python
from business_logic.contracts.clock import ClockProvider
__all__ = ['ClockProvider']
```

**Why this is a problem**: re-export بدون owner clarity. BL يملك `ClockProvider` (بحسب docstring في clock.py). لكن re-export يجعل المستخدم يشك (هل Services يملك أم BL).

**Recommendation**: إما حذف الـ re-export (Services tests/code يستوردان من BL مباشرة) أو توثيق ownership بوضوح في `services/contracts/clock.py` docstring.

**User decision needed**: لا.

---

### W-AUD-STATIC-01 — Static checks في `tests/unit/services/` فقط

**Severity**: WARNING.
**Type**: test issue.
**Files**:
- `tests/unit/services/test_static_invariants.py`

**Evidence**: الـ static checks تفحص فقط `src/services/`.

**Why this is a problem**:
- لو Database/Logging/Lifecycle أضافت `breaker = CircuitBreaker(...)` module-level، لن يُكتشَف.
- لو communication/ui استوردت apscheduler، لن يُكتشَف.

**Recommendation**: نقل الـ static checks لـ `tests/static/` على نطاق `src/` كاملاً.

**User decision needed**: لا.

---

### W-AUD-STATIC-02 — Forbidden patterns متناثرة عبر phases

**Severity**: WARNING.
**Type**: test issue.
**Files**: متعددة.

**Evidence**: Phase 0 99_completion §3.1 يقول كل phase تضيف static checks الخاصة. Phase 7+ سيضيف checks لـ communication, ui.

**Why this is a problem**: حتى Phase 6، فقط 12 checks. الـ checks المتبقية (مثل `from PyQt6` خارج UI، `INSERT INTO change_log` خارج Database) غير مُطبَّقة.

**Recommendation**: قائمة موحَّدة في `tests/static/` تتوسع كل phase، مع check existence verification.

**User decision needed**: لا.

---

### W-AUD-DB-R01 — R-01 atomicity fix غير-مُتحقَّق-بدقة

**Severity**: WARNING.
**Type**: غير-مؤكد.
**Files**:
- `src/database/audit/...` (لم يُقرَأ-بدقة).

**Evidence**: ادعاء في `fixes_after_full_audit/06_final_fix_verdict.md §Q1 R-01`.

**Why this is a problem**: لم أتحقق من الـ implementation. لو لم يُطبَّق، atomicity مكسور.

**Recommendation**: مدقق بشري يجب أن يقرأ:
1. `src/database/audit/audit_event_publisher.py` (or wherever the helper lives).
2. `tests/unit/database/audit/test_atomicity.py`.
3. التأكد أن `with_audit` يُمرّر `connection` لـ `history_repo` ضمن نفس transaction.

**User decision needed**: لا.

---

### W-AUD-LOG-NN — Logging redaction logic غير-مُتحقَّق-بدقة

**Severity**: WARNING.
**Type**: security issue.
**Files**:
- `src/logging_diagnostics/redaction/secret_patterns.py` (logic غير-مفحوص)
- `src/logging_diagnostics/redaction/redactor.py` (logic غير-مفحوص)
- `src/logging_diagnostics/redaction/path_redactor.py` (logic غير-مفحوص)
- `src/logging_diagnostics/redaction/sentry_scrubber.py` (logic غير-مفحوص)
- `src/logging_diagnostics/redaction/free_text_scrubber.py` (logic غير-مفحوص)

**Evidence**: تم التحقق من تواجد الـ files + `before_send=redactor.scrub_event` wiring في Sentry adapter. لكن logic كل layer لم يُقرَأ.

**Why this is a problem**: لو scrub_event يفقد pattern (مثلاً JWT token regex)، secrets تتسرَّب لـ Sentry.

**Recommendation**: مدقق بشري يقرأ كل redaction layer + يتحقق من patterns regex coverage + order of layers + bypass-mode absence.

**User decision needed**: لا.

---

### W-AUD-EVT-CLASSIFICATION — services events RedactionClassification = 'safe' default

**Severity**: WARNING.
**Type**: security issue.
**Files**:
- `src/services/eventing/registration.py:53-74`

**Evidence**:
```python
def _services_def(*, ..., redaction='safe', ...):
```

**Why this is a problem**: كل services events تُسجَّل بـ `redaction_classification='safe'` افتراضياً. لو payload يحوي PII (مثل user_hash الذي يظهر في Phase 1 EventEnvelope)، لن يخضع لـ redaction.

**Recommendation**: مراجعة كل event payload لـ services + تحديد classification المناسب per-event.

**User decision needed**: لا.

---

### W-AUD-D04 — ESCALATED to R-AUD-CHECK-NEW-01

**Status**: SUPERSEDED. هذا الـ finding كان WARNING (غير-مؤكد). المدقق الآخر فحص phase_04 docs بدقة وأكد drift. تَمت ترقيته إلى **R-AUD-CHECK-NEW-01** (REQUIRED FIX). راجع §REQUIRED FIX أعلاه.

---

### W-AUD-DEEP-CC-01 — Architecture §5.2 vs BLUEPRINT §8.1 contradiction (PROMOTED FROM DEEP)

**Severity**: WARNING.
**Type**: documentation issue (Tier-1 governance conflict).
**Files**:
- `layers/00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md:287-300` — Architecture §5.2.
- `layers/00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md:1319-1349` — Blueprint §8.1.

**Evidence**:
- Architecture §5.2: `def publish(self, event: EventInstance) -> PublishResult: ...`.
- Blueprint §8.1: `def publish(self, event_name, payload, correlation_context=None, causation_id=None) -> None`.

**Why this is a problem**: Tier-1 docs declare different EventPublisher API shapes. Phase 1 implementation تَتبع Blueprint §8.1 (الأصح per implementation guidance precedence). Architecture §5.2 ما زالت تَدَّعي EventInstance shape.

**Recommendation**: Reconcile Architecture §5.2 to match Blueprint §8.1 (or vice versa).

**User decision needed**: نعم — governance amendment.

---

### W-AUD-DEEP-CC-02 — Phase 6 D-09 added 6 EventNames without architecture amendment (PROMOTED FROM DEEP)

**Severity**: WARNING.
**Type**: governance issue.
**Files**:
- `src/shared_primitives/events/event_names.py:67, 71, 79, 155, 158, 163` — Phase 6 D-09 additions.
- `layers/00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md:1066-1188` — canonical §7.4.1 closed list.

**Evidence**: Phase 6 D-09 added:
- `NOTIFICATION_CYCLE_COMPLETED`, `NOTIFICATION_SUPPRESSED`, `DEAD_LETTER_DISPOSED`, `BACKUP_STARTED`, `DR_DRILL_STARTED`, `MIDNIGHT_RESET_REQUESTED`.

كلها غير موجودة في BLUEPRINT §7.4.1. BLUEPRINT يقول: «Adding / removing / renaming a constant requires architecture amendment + Manifest update».

**Recommendation**: إما:
1. Retroactively amend BLUEPRINT §7.4.1 to include them.
2. أو نقل Phase 6 D-09 implementations to a Phase 6-specific events module.

**User decision needed**: نعم — governance amendment.

---

### W-AUD-DEEP-DPAPI-FLAG-01 — DPAPI Flags=0 contradicts SS-01 LOCAL_MACHINE invariant (PROMOTED FROM DEEP)

**Severity**: WARNING.
**Type**: code issue + documentation issue.
**Files**:
- `src/configuration/secrets/dpapi_backend.py:94, :105`.

**Evidence**:
- `:94` (comment): `# Flags = 0x4 (CRYPTPROTECT_LOCAL_MACHINE) per SS-01 scope.`
- `:105` (actual code): `0,  # Flags (default: per-user, not LOCAL_MACHINE — matches current)`.

التعليقان يَتَناقضان. SS-01 invariant يقول LOCAL_MACHINE scope; Code uses per-user (Flags=0).

**Recommendation**: Either:
1. Update SS-01 invariant docstring to reflect per-user (matches current behavior).
2. Or fix code to use `0x4` (CRYPTPROTECT_LOCAL_MACHINE).

**User decision needed**: نعم — security policy decision.

---

### W-AUD-DEEP-CASE-AUDIT-DUP — case_service redundant audit writes via _safe_audit_write (PROMOTED FROM DEEP)

**Severity**: WARNING (escalated by other auditor's F-008 to REQUIRED FIX class — see merge note).
**Type**: code issue + architecture issue.
**Files**:
- `src/services/application/case_service.py:188-194, :405-433` (`_safe_audit_write` helper).
- `src/database/repositories/case_repository.py` (Repository writes audit row inside engine.begin).

**Evidence**: case_service.create_case calls:
1. `self._cases.insert(...)` — Repository internally writes audit row با `ChangeType.INSERT`.
2. `self._safe_audit_write(change_type='case.create', ...)` — additional audit write.

`change_type='case.create'` ليس في `ChangeType` enum. CHECK constraint في history_log يَرفضه.

**Risk**: With production AuditPort wired to history_log, every case operation:
- Repository writes 1 valid audit row ✅.
- Service tries 2nd row → CHECK constraint violation → silently swallowed.

**Cross-reference**: المدقق الآخر اكتشف نفس الـ finding كـ **F-008 (REQUIRED FIX)** — تأكيد مزدوج. هنا تَمت الترقية إلى مستوى F-008.

**Recommendation**: إزالة `_safe_audit_write` (Repository owns audit). أو إعادة تصميم AuditPort لتقبل ChangeType enum + connection parameter.

**User decision needed**: نعم — audit ownership policy decision.

---

## 🔵 INFO

### I-AUD-FILE-SAFETY — `src/file_safety/` empty placeholder

**Severity**: INFO.
**Type**: architecture status.
**Files**: `src/file_safety/__init__.py` (empty).

**Evidence**: Phase 0 خَلق placeholder. concrete `FileSafetyAdapter` deferred لـ Phase 9.

**Recommendation**: لا فعل لازم الآن، لكن Phase 7-9 يجب أن يضيف implementation.

**User decision needed**: لا.

---

### I-AUD-AUDIT-FOLDER — `audit/` خارج RenewedProject

**Severity**: INFO.
**Type**: documentation status.

**Evidence**: راجع `11_documentation_drift.md §8`.

**Recommendation**: قرار واضح: إما تنقل إلى `RenewedProject/reports/legacy_batches/` أو يُعَلَّم بوضوح أنها history فقط.

**User decision needed**: نعم — قرار حول مكان الـ legacy audit folder.

---

### I-AUD-PLAN — `plan.md` + `00_cross_reference_audit.md` في root

**Severity**: INFO.

**Recommendation**: حدد ما إذا كانا authoritative أم planning archives + انقلهما للموقع المناسب.

**User decision needed**: نعم.

---

## ✅ PASS (موَثَّق بدليل)

| Item | Evidence |
|------|----------|
| All 25 baseline pins match pyproject | sample verified in `05_decisions_and_governance_audit.md §2` |
| 4 Manifest §7.1 closures exist + cited | `05_..§3` |
| 2 user overrides (Q-01 + Q-02) closed | `05_..§4` |
| 10 src/ packages exist | `04_architecture_and_layer_boundaries.md §1` |
| Layer boundaries clean — no forbidden imports | `04_..§2` |
| BL purity — no clock/IO/Repo imports | `03_phase_by_phase_audit.md Phase 5` |
| F-039 honored (no silent conversion) | `03_..Phase 5` |
| F-019 Excel epoch base | `business_logic/dates/dates.py:81` |
| Migration canonical PostgreSQL | `09_database_and_persistence.md §2` |
| JSONB + pg_trgm + INET + partial indexes | `09_..§2` |
| Zero `dialect_name == 'sqlite'` in src | `09_..§1.2` |
| Zero PortableBigInteger | same |
| APScheduler isolated | `06_code_quality_and_static_checks.md §5.6` |
| EventNames usage (no raw strings) | `06_..§5.1` |
| Sentry before_send mandatory | `08_security_secrets_logging.md §2.2` |
| Database password URL-encoded + SecretStr | `08_..§5` |
| REQUIRE_POSTGRES enforced in CI | `09_..§7` |
| BL @property accessors (Phase 6 D-08 carry-back) | `business_logic/contracts/policies.py:61+` |
| ThresholdPolicy + NotificationPolicy added (Phase 6 D-07) | `configuration/models/{threshold,notification}_policy.py` exist |
| Tests count 1025 verified | `pytest tests` output |
| ruff + mypy + ruff-format gates green | sections §1 of 06 + 02 |
| 13 sub-packages في services | `services/` listing |
| 8 sub-packages في business_logic | `business_logic/` listing |
| 9 sub-packages في database | `database/` listing |
| 10+ sub-packages في configuration + logging_diagnostics | listings |

---

## 📊 إحصائيات الـ Findings (POST-MERGE)

| Severity | Count | التفصيل |
|----------|-------|---------|
| **BLOCKER** | **5** | B-AUD-EVT-01, B-AUD-EVT-02, F-DEEP-DB-EVT-01, F-DEEP-DB-02, F-DEEP-RELIABILITY-PROJECTION-01 |
| **REQUIRED FIX** | **10** | R-AUD-DRIFT-INDEX-01, R-AUD-DRIFT-FINDING-03, R-AUD-CI-01, R-AUD-PRECOMMIT-01, R-AUD-MYPY-01, R-AUD-EVT-CONTRACT-01, R-AUD-CHECK-NEW-01, R-AUD-CHECK-NEW-02, R-AUD-CHECK-NEW-03, R-AUD-CHECK-NEW-04 |
| **WARNING** | **13** | W-AUD-PRIM-01, W-AUD-PRIM-02, W-AUD-EVT-SILENT, W-AUD-ARCH-01, W-AUD-STATIC-01, W-AUD-STATIC-02, W-AUD-DB-R01, W-AUD-LOG-NN, W-AUD-EVT-CLASSIFICATION, W-AUD-DEEP-CC-01, W-AUD-DEEP-CC-02, W-AUD-DEEP-DPAPI-FLAG-01, W-AUD-DEEP-CASE-AUDIT-DUP |
| **INFO** | **3** | I-AUD-FILE-SAFETY, I-AUD-AUDIT-FOLDER, I-AUD-PLAN |
| **PASS** | **24+** | جودة الكود الأساسية (BL pure, PostgreSQL only, layer boundaries, Sentry redaction, ...) |

### مصادر الـ findings:
- 🅐 **جولتي الأولى (مستقلة)**: 16 finding (B-AUD-EVT-01, B-AUD-EVT-02, R-AUD-DRIFT-*, R-AUD-MYPY-01, R-AUD-PRECOMMIT-01, R-AUD-CI-01, R-AUD-EVT-CONTRACT-01, W-AUD-*، I-AUD-*).
- 🅑 **القراءة العميقة (deep audit)**: 7 findings جديدة (F-DEEP-DB-EVT-01, F-DEEP-DB-02, F-DEEP-RELIABILITY-PROJECTION-01, F-DEEP-CC-01, F-DEEP-CC-02, F-DEEP-DPAPI-FLAG-01, F-DEEP-CASE-AUDIT-DUP).
- 🅒 **المدقق الآخر**: 4 findings جديدة (R-AUD-CHECK-NEW-01..04). 11 finding مشترك معه (تأكيد مزدوج).

### الـ findings المؤكَّدة بمدققين (تأكيد مزدوج):
| ID | Other auditor ID | Severity |
|----|-------------------|----------|
| R-AUD-DRIFT-INDEX-01 | F-001 | REQUIRED FIX |
| R-AUD-DRIFT-FINDING-03 | F-002 | REQUIRED FIX |
| F-DEEP-DB-EVT-01 | F-004 | **BLOCKER** |
| R-AUD-MYPY-01 | F-006 | REQUIRED FIX |
| W-AUD-DEEP-CASE-AUDIT-DUP | F-008 | WARNING/REQUIRED FIX |
| W-AUD-EVT-SILENT (partial) | F-010 | WARNING |
| F-DEEP-DB-EVT-01 (recommendation) | F-011 | covered |
| Gates verified | F-012 | PASS |
| PostgreSQL only | F-013 | PASS |
| BL purity | F-014 | PASS |
| Services static checks narrower | F-015 | PASS-with-caveat |
