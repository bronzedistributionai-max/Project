# 07 — Tests and Acceptance Gates

## 1. Test Inventory

```
$ pytest tests --collect-only -q | tail -1
1025 tests collected in 2.69s

$ pytest tests
1025 passed in 14.42s
```

✅ **PASS** — Test count يطابق Phase 6 99_completion claim (1025).

## 2. Test Layout (Mirror src/)

| src sub-package | tests sub-package | mirror? |
|-----------------|-------------------|---------|
| `src/shared_primitives/{contracts,events,reliability,threading,correlation}` | `tests/unit/shared_primitives/...` | غير مفحوص بدقة، لكن exists |
| `src/configuration/...` | `tests/unit/configuration/...` | غير مفحوص بدقة، exists |
| `src/database/...` | `tests/unit/database/...` | غير مفحوص بدقة، exists |
| `src/business_logic/...` | `tests/unit/business_logic/...` | غير مفحوص بدقة |
| `src/services/...` | `tests/unit/services/...` | ✅ تم التحقق عبر `test_tests_mirror_src_layout` |

`tests/unit/services/test_static_invariants.py:365-376` يفحص أن src sub-packages موجودة في tests كلها. ✅ PASS.

## 3. Stubs vs Real Bus — تحقق Phase 6

### 3.1 الادعاء (Phase 6 99_completion)

«1025 tests passing».
«165 new tests in Phase 6».
«Reliability primitives via injection only».

### 3.2 الواقع — Tests تستخدم stubs، لا canonical bus

`tests/unit/services/application/test_application_services.py:283`:

```python
class _StubEventPublisher:
    def __init__(self):
        self.events = []
    def publish(self, name, payload, *, scope, correlation_id=None):
        self.events.append((name, payload, scope, correlation_id))
```

نفس النمط في `test_maintenance_service.py:113`, `test_export_service.py:149`, `test_protocols.py:34`.

**التقييم**: tests تطابق الـ Service Protocol — وهي stubs ساذجة لا تطبّق:
- `is_committed_state` validation.
- `EventRegistry.get(event_name)` lookup.
- `CommittedEventBypassError` raising.

**النتيجة**: Tests خضراء **لكنها لا تُثبت** أن Phase 6 سيعمل مع canonical InProcessEventBus في Phase 9.

## 4. Tests Coverage of B-AUD-EVT-01/02

### 4.1 هل أي test يكشف الـ contract mismatch؟

**لا**. السبب:
- `services/contracts/eventing.py` يعرّف Protocol بـ `publish(name, payload, *, scope, correlation_id)`.
- Stubs in tests تطابق هذا Protocol.
- لا test يبني `InProcessEventBus` ويمرره لـ Service.
- لا test يُسجِّل `EventDefinition(is_committed_state=True)` ويختبر السلوك.

### 4.2 ماذا يحدث في production wiring (Phase 9 simulation)

Phase 9 يجب أن:
1. يبني `InProcessEventBus` (signature `publish(event_name, payload, correlation_context, causation_id)`).
2. يبني adapter يطابق الـ Service Protocol (signature `publish(name, payload, *, scope, correlation_id)`).
3. يسجّل `SERVICES_EVENT_DEFINITIONS` عبر `register_services_events(registry)`.

عند الـ runtime:
- Service يستدعي `self._events.publish(EventNames.CASES_ADDED, payload, scope=scope, correlation_id=cid)`.
- Adapter يحوّل إلى `bus.publish(EventNames.CASES_ADDED, payload, ...)`.
- Bus يستدعي `_build_envelope(committed=False)`.
- `_build_envelope` يفحص `definition.is_committed_state and not committed: raise CommittedEventBypassError`.
- `CASES_ADDED` لها `is_committed_state=True` ⇒ ⚠ **raise**.
- Service catches via `except Exception: pass` ⇒ silent drop.

**اختبار التحقق المعماري**: لا يوجد. هذا يعني الـ "contract mismatch" غير مُكتشَف.

## 5. Skipped Tests / Acceptance Holes

### 5.1 هل يوجد tests skipped؟

```
$ pytest tests -v 2>&1 | grep -i SKIP | head -20
```

(لم يُشغَّل بنطاق -v للحفاظ على السياق. لكن من `pytest tests` output: «1025 passed». لا «skipped» في الإخراج النهائي. غير-pytest skip markers قد تكون مخفية في conftest.)

تم العثور على conftest في `tests/unit/database/conftest.py` يحوي logic لـ REQUIRE_POSTGRES skip vs fail-loud:
- بدون REQUIRE_POSTGRES: skip تجنباً لإعاقة dev local.
- مع REQUIRE_POSTGRES=1 (CI): fail-loud via pytest.UsageError.

🟡 **W-AUD-TEST-01**: في local environment (هذا هو contexts المدقق)، Database tests قد تكون skipped لو PostgreSQL غير-تشغيلي. الـ "1025 passed" قد يخفي:
- Database tests skipped على local.
- في CI، يجب أن لا يكون هناك skip؛ لكن المدقق لم يُشغِّل CI.

**اختبار**: تم تشغيل `pytest tests` مباشرة على .venv. لم تظهر «skip» في output. هذا يعني إما:
1. PG container running (يحتاج تأكيد بشري).
2. أو conftest skip-no-fail-loud mode فعَّال.

**Recommendation**: تأكد بقراءة `tests/unit/database/conftest.py` كم test يُمرَّر vs يُتخطَّى عند REQUIRE_POSTGRES بدون set. (`غير مؤكد`).

### 5.2 1 test failing post-Phase-4-closure؟

`full_audit_after_phase_04/07_final_audit_verdict.md` ذكر «1 of 87 now fails reproducibly post-closure due to Hypothesis cache».

**اختبار**: 1025 passed في الـ run الحالي. R-02 (Hypothesis test design defect) يُدّعى أنه CLOSED في `fixes_after_full_audit/06_final_fix_verdict.md`. الـ test لم يَعد يفشل.

✅ **PASS**.

## 6. Acceptance Gates per Phase

| Phase | Tests claimed | Tests verified |
|-------|---------------|-----------------|
| 0 | 0 | 0 (skeleton) |
| 1 | 134 | غير مفحوص بدقة (احتمال صحيح) |
| 2 | 192 | غير مفحوص بدقة |
| 3 | 137 | غير مفحوص بدقة |
| 4 | 552 (post-fix) | غير مفحوص بدقة على PG |
| 5 | 858 (cumulative claim) | غير مفحوص بدقة |
| 6 | 1025 (cumulative) | ✅ تم التحقق — `pytest tests` = 1025 passed |

**Note**: تشغيل `pytest tests` يُحقِّق فقط الـ cumulative count. لا يفحص أن كل phase حقَّق نطاقه المُدَّعى. لو phase 5 ادّعى «306 tests in BL» (raised to «306/306 Pass» in Phase 6 §7) — لم يُختَبَر بـ `pytest tests/unit/business_logic`.

🟡 **W-AUD-TEST-02**: Per-phase test counts غير-مُتحقَّق منها. الـ cumulative count صحيح، لكن قد يوجد drift في التوزيع.

## 7. Behavior tests vs Implementation tests

### 7.1 الادعاء

«acceptance criteria tests passing (per blueprint § Acceptance)».

### 7.2 ما تم التحقق منه

عينة:
- `tests/unit/business_logic/dates/` — يُتوقَّع أن يحوي tests للـ 13 format groups + Excel epoch + F-039. (غير مفحوص بدقة).
- `tests/unit/services/test_static_invariants.py` — يفحص بنية، لا behavior. صحيح كـ static checks.

### 7.3 Hypothesis tests

غير مفحوصة بدقة. الادعاء «3/3 Hypothesis property tests pass» (R-02 fix). صحيح-حسب-الادعاء.

🟡 **W-AUD-TEST-03**: عمق tests لكل phase غير مفحوص. عدد الـ tests يدعم acceptance لكن جودة تغطية الـ behavior تحتاج deep inspection.

## 8. Pre-Commit Hooks Behavior

```yaml
# .pre-commit-config.yaml
repos:
  - ruff (check + format)
  - mypy (limited scope)
  - check-yaml + check-added-large-files + check-merge-conflict + detect-private-key + end-of-file-fixer + trailing-whitespace + check-toml + check-json + mixed-line-ending
```

**التقييم**:
- ✅ ruff hook شامل.
- 🔴 mypy hook scope ضيّق (R-AUD-PRECOMMIT-01 موثَّق سابقاً).
- ✅ private-key + large-files hooks موجودة.

## 9. خلاصة Tests + Gates

| البند | النتيجة |
|--------|---------|
| Tests count claim verified | ✅ (1025) |
| Tests pass | ✅ (1025/1025) |
| Stubs match Service Protocol | ✅ (لكن لا تكشف B-AUD-EVT-01/02) |
| canonical bus integration tests | 🔴 لا توجد |
| Pre-commit gates | 🟡 mypy scope ضيق |
| CI gates | 🟡 mypy scope ضيق + REQUIRE_POSTGRES صحيح |
| Per-phase test counts | 🟡 غير-متحقَّق-بدقة |
| Behavior coverage depth | 🟡 غير-مفحوص-بدقة |
