# 10 — Eventing, Reliability, Contracts (CRITICAL)

> هذا الملف هو القلب التقني للـ findings الكبيرة. كل ادعاء هنا = file:line.

---

## 1. EventNames — Closed-list ✅

**ملف**: `src/shared_primitives/events/event_names.py`.

92+ ثابت مُجمَّع في sections بحسب owner layer (Cases, Import, Export, Jobs, Notifications, Dead-letter, Settings, Token, Communication, Database health, Audit, Maintenance, Change log, Reliability, Backup, Lifecycle, Security, Eventing observability, Heartbeat).

Phase 6 D-09 أضاف 7 ثوابت جديدة:
- CASES_RESTORED (line 34) — wait, موجود.
- NOTIFICATION_CYCLE_COMPLETED (`:67`) — comment "Phase 6 D-09".
- NOTIFICATION_SUPPRESSED (`:71`).
- DEAD_LETTER_DISPOSED (`:79`).
- BACKUP_STARTED (`:155`).
- DR_DRILL_STARTED (`:158`).
- MIDNIGHT_RESET_REQUESTED (`:163`).

✅ EventNames closed-list مركزي وموثَّق.

---

## 2. EventDefinition Registration

**ملف**: `src/shared_primitives/events/event_registry.py`.

- `EventRegistry.register()` يرفض duplicate (`:131-135`).
- `EventRegistry.get()` يرفع `UnknownEventError` لو غير-مسجَّل (`:137-145`).
- Cross-Cutting self-published (Phase 1): 12 events (eventing observability + reliability + circuit breaker).

**Pending events**: domain events لكل layer تُسجَّل في layer init بـ `register_layer_events(registry, [...])`.

Phase 6 D-09 أنشأ `services/eventing/registration.py` مع `SERVICES_EVENT_DEFINITIONS` (24 events) + `register_services_events(registry)`.

✅ pattern صحيح.

### 2.1 W-AUD-EVT-01 — `_PendingPayloadSchema` detection فضفاضة

**Evidence**: `event_bus.py:307`:
```python
elif schema.__name__ == '_PendingPayloadSchema':
    pass
```

تطابق بالاسم النصي. لو أُعيدت تسمية الـ class في `event_registry.py` (مثلاً `_DeferredSchema`)، الـ check ينكسر بصمت.

**Recommendation**: استورد `_PendingPayloadSchema` صراحة وقارن `schema is _PendingPayloadSchema` (يحتاج معالجة circular import).

**Severity**: WARNING.

---

## 3. EventBus — `publish` vs `publish_after_commit`

### 3.1 EventBus implementation

```python
# event_bus.py:176-201
def publish(self, event_name, payload, correlation_context=None, causation_id=None) -> None:
    if self._closed:
        return
    envelope = self._build_envelope(
        event_name=event_name,
        payload=payload,
        correlation_context=correlation_context,
        causation_id=causation_id,
        committed=False,        # ← key flag
    )
    self._dispatch_envelope(envelope)
```

```python
# :203-244
def publish_after_commit(self, event_name, payload, commit_hook, ...) -> None:
    envelope = self._build_envelope(..., committed=True)
    def _post_commit_callback():
        if self._closed: return
        self._dispatch_envelope(envelope)
    commit_hook(_post_commit_callback)
```

### 3.2 `_build_envelope` enforces post-commit discipline

```python
# :291-295
if definition.is_committed_state and not committed:
    raise CommittedEventBypassError(
        f'event {event_name!r} is committed-state — must be published '
        f'via publish_after_commit(...) with a valid commit_hook'
    )
```

✅ **PASS** — Cross-Cutting Blueprint §11.2 honored.

---

## 4. Service-side EventPublisher Protocol

**ملف**: `src/services/contracts/eventing.py`.

### 4.1 الـ Protocol

```python
# :17-61
@runtime_checkable
class EventPublisher(Protocol):
    def publish(
        self,
        name: str,
        payload: dict[str, Any] | tuple[tuple[str, Any], ...],
        *,
        scope: str,
        correlation_id: str | None = None,
    ) -> None: ...
```

### 4.2 الفحص — تطابق مع InProcessEventBus.publish?

| Aspect | Service Protocol | InProcessEventBus | تطابق؟ |
|--------|------------------|---------------------|---------|
| arg name 1 | `name` | `event_name` | ✅ (positional ⇒ kw irrelevant) |
| arg name 2 | `payload` | `payload` | ✅ |
| arg type 2 | `dict[str, Any] \| tuple[tuple[str, Any], ...]` | `object` | ✅ (object accepts more) |
| kwarg `scope` | required | **مفقود** | 🔴 **MISMATCH** |
| kwarg `correlation_id` | optional | `correlation_context: CorrelationContext \| None` | 🔴 **MISMATCH** (different type + name) |
| `causation_id` | غير-موجود | optional | ✅ (consumer doesn't need) |
| return type | `None` | `None` | ✅ |

**النتيجة**: `InProcessEventBus` **does NOT structurally satisfy** Service `EventPublisher` Protocol.

### 4.3 لا adapter موجود

```
$ ls src/lifecycle/
__init__.py __pycache__
```

`src/lifecycle/` فارغة — Phase 9 deferred. لا adapter يصل بين Service Protocol و InProcessEventBus.

### 4.4 ماذا عن tests؟

Tests تستخدم stubs محلية:
```python
# tests/unit/services/application/test_application_services.py:283
class _StubEventPublisher:
    def publish(self, name, payload, *, scope, correlation_id=None):
        ...
```

Stubs تطابق Service Protocol (NOT InProcessEventBus). لذا tests تمر دون كشف الـ mismatch.

### 4.5 الـ verdict — B-AUD-EVT-01 BLOCKER

**Severity**: BLOCKER.

**Why**: في Phase 9 wiring، أحد سيناريوهين:
1. **يُبنى adapter صراحةً** يطابق الـ Service Protocol على InProcessEventBus (يحوّل `scope` إلى `correlation_context.scope`، يُسقط أو يحوّل `correlation_id`). هذا يحتاج توثيق + tests + قرار صريح. **غير موثَّق الآن.**
2. **يُمرَّر InProcessEventBus مباشرة كـ EventPublisher**. حينها أي خدمة تستدعي `self._events.publish(EventNames.X, payload, scope=scope, ...)` ستفشل بـ `TypeError: unexpected keyword argument 'scope'` — runtime error.

كلا السيناريوهين يحتاجان قرار. ولا اختبار يثبت أن خيار-1 سيعمل.

---

## 5. is_committed_state + publish() = Silent Drop

### 5.1 events مسجَّلة بـ is_committed=True (default)

`services/eventing/registration.py:53-74`:
```python
def _services_def(*, ..., is_committed: bool = True, ...):
    return EventDefinition(
        ...,
        is_committed_state=is_committed,
        ...
    )
```

Default = True. الـ events المُسجَّلة بـ True (لم تُمَرَّر `is_committed=False`):
- CASES_ADDED (`:79-83`)
- CASES_UPDATED (`:84-88`)
- CASES_SOFT_DELETED (`:89-93`)
- CASES_RESTORED (`:94-98`)
- IMPORT_COMPLETED, IMPORT_FAILED, IMPORT_CANCELLED (`:106-120`)
- EXPORT_COMPLETED, EXPORT_FAILED (`:128-137`)
- NOTIFICATION_CYCLE_COMPLETED, NOTIFICATION_DISPATCH_COMPLETED (`:145-154`)
- DEAD_LETTER_ADDED, DEAD_LETTER_DISPOSED (`:163-172`)
- BACKUP_CREATED, BACKUP_FAILED (`:180-189`)
- DR_DRILL_COMPLETED, DR_DRILL_FAILED (`:196-205`)
- DELETIONS_PURGED (`:206-210`)
- MIDNIGHT_RESET_REQUESTED (`:211-215`)

(events بـ `is_committed=False` لها flag صريح: IMPORT_STARTED, EXPORT_STARTED, NOTIFICATION_CYCLE_STARTED, NOTIFICATION_SUPPRESSED, BACKUP_STARTED, DR_DRILL_STARTED — كلها started/notification events).

### 5.2 Service uses `.publish()` not `.publish_after_commit()`

عينة من `services/application/case_service.py`:

```python
# :195-204 (CASES_ADDED)
# Best-effort event publish (per Cross-Cutting §7.5 — post-commit).
try:
    self._events.publish(
        EventNames.CASES_ADDED,
        {'case_id': case_id, 'scope': scope, 'version': version},
        scope=scope,
        correlation_id=context.correlation_id,
    )
except Exception:
    pass
```

نفس النمط في:
- `case_service.py:286, :344, :389` (cases.updated, soft_deleted, restored).
- `export_service.py:83, :205, :227`.
- `import_service.py:105, :193`.
- `maintenance_service.py:90, :118, :147, :178, :218, :256`.
- `notification_cycle_service.py:120, :174, :290, :305`.
- `dead_letter/service.py:109, :184`.

### 5.3 السلوك المُتوقَّع مع canonical bus

عند Phase 9 wiring (لو تم بناء adapter يطابق صحيحاً):
1. Service: `self._events.publish(EventNames.CASES_ADDED, payload, scope=..., correlation_id=...)`.
2. Adapter: يحوّل إلى `bus.publish(EventNames.CASES_ADDED, payload, correlation_context=..., causation_id=None)`.
3. Bus: `_build_envelope(committed=False)`.
4. `_build_envelope` line 291-295: `if definition.is_committed_state and not committed: raise CommittedEventBypassError(...)`.
5. Service catches: `except Exception: pass`.

**النتيجة**: كل event من النوع committed-state **يُبتَلَع صامتاً**. Subscribers (UI, communication, logging) لن يصل لها أي event من cases.added, cases.updated, import.completed, export.completed, notification.cycle.completed, dead_letter.added, backup.created, dr_drill.completed.

### 5.4 ما الذي يجب أن يحدث

Phase 6 يجب أن:
- إما يستخدم `publish_after_commit(commit_hook=lambda cb: cb())` للـ events المُمَرَّرة بعد transaction commit.
- أو يضيف method `publish_after_commit` للـ Service `EventPublisher` Protocol.
- أو يُسقط `is_committed_state=True` للـ events التي تُنشَر post-commit-by-ordering (لكن هذا يكسر post-commit guarantee الحقيقية).

**الموجود الآن**: لا واحدة من الثلاث. الـ events مُسجَّلة كـ committed، ويُحاوَل publish() مباشرة، والفشل يُبتلع.

### 5.5 الـ verdict — B-AUD-EVT-02 BLOCKER

**Severity**: BLOCKER.

**Why**: التصميم المُوصَّل في Cross-Cutting §11.2 + Phase 6 D-05 D-09 يُكسَر صامتاً عند wiring الإنتاج. tests على stubs لا تكشف هذا لأن stubs لا تُطبِّق `is_committed_state` validation.

---

## 6. try/except Exception: pass — Anti-pattern

عينة:
```python
try:
    self._events.publish(...)
except Exception:
    pass
```

**التبرير المُعلَن**: "best-effort event publish" per pyproject.toml:392-403:
> «BLE001 / S110: best-effort event publish + audit write blocks per Architecture §6.3 (history/event best-effort) + Cross-Cutting §7.5 (post-commit event delivery failure does NOT fail business state). Phase 9 wiring will route these through diagnostic logging.»

**التقييم**:
- pyproject يُقرّ بأن Phase 9 سيضيف diagnostic logging routing. حالياً لا logging.
- ابتلاع `CommittedEventBypassError` ≠ ابتلاع network failure. الأول bug class، الثاني transient.

**Severity**: WARNING (مذكور في pyproject + Phase 9 deferred). لكن **REQUIRED FIX** لو أراد المشروع فعلاً post-commit guarantee.

---

## 7. Reliability Primitives — Verification

### 7.1 الادعاء (Phase 6 D-04)

«Reliability primitives via injection only.»
«No nested retry loops.»
«No module-level CircuitBreaker globals.»

### 7.2 الـ static check verification

`tests/unit/services/test_static_invariants.py`:
- `test_no_module_level_circuit_breaker_globals` PASS (line 133-136).
- `test_no_for_attempt_in_range_retry_pattern` PASS (line 138-141).

### 7.3 الـ injection verification

عينة من Service constructors:
- `services/dead_letter/service.py` (غير-مفحوص-بدقة لكن expected to receive injected RetryExecutor).

غير-مفحوص-بدقة. لم أعدّ كل service وأتأكد من injection. لكن الـ static checks تفرض ما يقابلها.

🟡 **W-AUD-REL-01**: غير-مفحوص-بدقة. الـ static checks تكفي كـ acceptance proxy لكن inspection بشري للـ constructors يُؤكِّد.

---

## 8. NestedRetryGuard

**ملف**: `src/shared_primitives/reliability/nested_retry_guard.py`.

تواجد الملف ✅. logic غير-مفحوص.

🟡 **W-AUD-REL-02**: غير-مفحوص-بدقة.

---

## 9. RetryExecutor + RetryPolicy

**ملفات**: `src/shared_primitives/reliability/retry_executor.py` + `retry_policy.py`.

تواجد ✅. logic غير-مفحوص بدقة.

🟡 **W-AUD-REL-03**: غير-مفحوص-بدقة.

---

## 10. خلاصة Eventing + Reliability + Contracts

| البند | النتيجة |
|--------|---------|
| EventNames closed-list | ✅ |
| EventDefinition + EventRegistry | ✅ |
| InProcessEventBus.publish vs publish_after_commit | ✅ correctness inside primitive |
| `_PendingPayloadSchema` detection | 🟡 (hash by name) |
| Service EventPublisher Protocol vs InProcessEventBus signature | 🔴 **B-AUD-EVT-01 MISMATCH** |
| Phase 9 adapter موجود؟ | 🔴 لا |
| `is_committed_state` + Service `publish()` (not after_commit) | 🔴 **B-AUD-EVT-02** |
| `try/except Exception: pass` يخفي contract violations | 🔴 |
| Tests تختبر Real bus وليس فقط stubs | 🔴 لا |
| Static checks (no global breaker, no manual retry) | ✅ |
| Reliability primitives existence | ✅ (logic غير-مفحوص-بدقة) |
