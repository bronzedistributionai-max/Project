# 04 — Architecture and Layer Boundaries

## 1. مصفوفة الـ Imports المُسموحة (per Master Roadmap §4)

| Layer | Allowed dependencies (coding-time) | Phase |
|-------|--------------------------------------|-------|
| `shared_primitives` | None (foundation) | 1 |
| `configuration` | None (foundation) | 2 |
| `logging_diagnostics` | shared_primitives + configuration (Protocols only) | 3 |
| `database` | shared_primitives + configuration | 4 |
| `business_logic` | configuration (types only) | 5 |
| `services` | shared_primitives + configuration + database (contracts) + business_logic | 6 |
| `communication` | shared_primitives + configuration + database (contracts) + services | 7 (pending) |
| `ui` | shared_primitives + configuration + services (+ communication stubs) | 8 (pending) |
| `lifecycle` | All (composition root) | 9 (pending) |

## 2. ما تم التحقق منه

### 2.1 shared_primitives — clean

```
$ grep -rn '^from (database|services|business_logic|configuration|logging_diagnostics|...)' src/shared_primitives
No matches found
```

✅ **PASS** — لا imports خارج Cross-Cutting.

### 2.2 configuration — clean

```
$ grep -rn '^from (database|services|business_logic|logging_diagnostics|...)' src/configuration
No matches found
```

✅ **PASS** — Configuration foundational، لا تستورد من غيرها.

### 2.3 logging_diagnostics — clean

```
$ grep -rn '^from (database|services|business_logic|configuration|...)' src/logging_diagnostics
No matches found
```

✅ **PASS** — Logging قائم على shared_primitives و Python stdlib فقط (Sentry SDK + cryptography).

> **ملاحظة**: لو كان يُتوقع من Logging أن يستهلك `configuration.models.LoggingConfig`، فهذا غير ظاهر هنا — يحتاج تحقق Phase 9 wiring. (`غير مؤكد`)

### 2.4 database — clean (إلا حدود configuration المتوقعة)

```
$ grep -rn '^from (configuration\|...)' src/database
src/database/engine/database_engine.py:19: from configuration.models.database_config import DatabaseConfig
src/database/contracts/case_repository.py:29: from configuration.identity import AuditContext
src/database/contracts/audit_payload.py:22: from configuration.identity import AuditContext
```

✅ **PASS** — كل imports من `configuration.models` أو `configuration.identity`، وهذا مسموح بحسب roadmap §4.

### 2.5 business_logic — clean (إلا configuration types)

```
$ grep -rn '^from (database\|services\|...)' src/business_logic
src/business_logic/contracts/policies.py:45: from configuration.models.date_policy import ExcelDateHandling, MonthLocale
src/business_logic/dates/dates.py:61: from configuration.models.date_policy import ExcelDateHandling
```

✅ **PASS** — BL يستورد فقط الـ enums (`ExcelDateHandling`, `MonthLocale`) من configuration. لا Repo، لا Eventing، لا Reliability imports.

### 2.6 services — clean (يستهلك contracts فقط)

```
$ grep -rn '^from (database\|business_logic\|configuration\|...)' src/services
[summary]
- business_logic.contracts.{clock,policies,...} — multiple imports
- database.contracts.dtos.{CaseDTO, AuditRowDTO, ColumnMetaDTO, ...} — في services/contracts/repositories.py
- configuration.identity (TYPE_CHECKING في services/identity/context_models.py)
- configuration.provider (TYPE_CHECKING في services/policies/policy_provider.py)
```

✅ **PASS** — Services يستهلك:
- `business_logic.contracts.*` → Protocols + dataclasses (مسموح).
- `database.contracts.dtos` → DTOs فقط، لا concrete repositories (مسموح).
- `configuration.*` → فقط داخل `TYPE_CHECKING` blocks → safe.

### 2.7 communication / ui / lifecycle — empty placeholders

```
$ ls src/communication
__init__.py __pycache__
$ ls src/ui
__init__.py __pycache__
$ ls src/lifecycle
__init__.py __pycache__
```

✅ هذه الطبقات لم تُنفَّذ بعد (Phase 7/8/9 pending). لا violations.

### 2.8 file_safety — empty placeholder

```
$ ls src/file_safety
__init__.py __pycache__
```

🟡 **INFO**: Phase 0 خَلق `file_safety` كطبقة horizontal. Phase 6 يستخدم `services.contracts.FileSafetyPort` Protocol. لكن `src/file_safety/` ما زالت فارغة. الـ concrete `FileSafetyAdapter` متوقع في Phase 9 (Lifecycle composition root). هذه ليست violation الآن، لكن phase debt: لو Phase 6 ادّعى أن «File Safety موجودة» فهذا تضليل — موجودة كـ Protocol فقط، concrete implementation deferred.

## 3. الحدود غير المفحوصة بدقة (لكن مذكورة هنا للتوثيق)

### 3.1 Logging → Configuration (متوقع لاحقاً)

Phase 3 99_completion يقول «Layer-boundary clean (only Phase 1 deps)». لكن من الـ blueprint، Logging يحتاج LoggingConfig من Configuration. لم أرَ هذا الـ import في src — قد يكون Phase 9 wiring يستخدم adapter pattern. **غير مؤكد**.

### 3.2 Database event publishing → Cross-Cutting (Phase 9 wiring)

Database يجب أن ينشر `audit_log.failure`, `db.health_degraded`, `change_log.invariant_violation` events.
- `EventNames.AUDIT_LOG_FAILURE` موجود في `event_names.py:120`.
- لم أتحقق من injection point لـ EventPublisher داخل database/audit/. هذا يحتاج Phase 9.

## 4. مخاوف Architectural

### 4.1 W-AUD-ARCH-01 — `services/contracts/clock.py` re-export

`services/contracts/clock.py:15` re-exports `ClockProvider` من `business_logic.contracts.clock`.

```python
from business_logic.contracts.clock import ClockProvider
__all__ = ['ClockProvider']
```

السبب الموثق: «for ergonomic clarity».

**التقييم**: re-export عبر طبقات يخلق غموض ownership (Services أم BL يملك ClockProvider؟). الكلتاهما تستخدمان نفس Protocol ولكن المستخدم لا يعرف من أين يستورد بدون قراءة كل ملف.

**Severity**: WARNING (لا يكسر شيئاً، فقط أسلوب).

### 4.2 W-AUD-ARCH-02 — Module-level singletons في primitives

```
src/shared_primitives/reliability/timeout_policy.py:188 _DEFAULT_REGISTRY: TimeoutPolicyRegistry | None = None
src/shared_primitives/reliability/retry_policy.py:332 _DEFAULT_REGISTRY: RetryPolicyRegistry | None = None
src/configuration/role/role_profile_registry.py:73 _DEFAULT_REGISTRY: RoleProfileRegistry | None = None
src/configuration/registry/settings_registry.py:172 _DEFAULT_REGISTRY: SettingsDefinitionRegistry | None = None
src/shared_primitives/events/event_registry.py:458 _DEFAULT_REGISTRY: EventRegistry | None = None
```

**التقييم**: 5 module-level singletons مع `_DEFAULT_REGISTRY` lazy-init. كلها closed-list metadata read-only بعد init. Cross-Cutting Blueprint §3.4 يسمح بهذا للـ closed-list registries.

**لكن**: هذا ليس متوافق تماماً مع manifest §6 anti-pattern «module-level globals authoritative». لو فُسِّرت القاعدة بصرامة، هذه violations.

**Severity**: INFO (مُبرَّرة بـ blueprint clause). لكنها سَطح سؤال للـ Phase 9: كيف ستُحقن في composition root؟ لو حُقنت بشكل صحيح، الـ globals تصبح غير ضرورية.

### 4.3 W-AUD-ARCH-03 — `_PendingPayloadSchema` هش

`shared_primitives/events/event_bus.py:307`:

```python
elif schema.__name__ == '_PendingPayloadSchema':
    # Owning layer hasn't registered the real schema yet.
    pass
```

مقارنة بالاسم النصي بدل النوع. أي class بنفس الاسم في أي مكان آخر سيمر هذا الفحص. لو أعاد أحد تسمية `_PendingPayloadSchema` لاحقاً (إعادة تسمية للوضوح)، الفحص ينكسر.

**Recommendation**: استورد `_PendingPayloadSchema` بشكل صريح + قارن `schema is _PendingPayloadSchema`. لكن هذا يُحدِث circular import؛ الحل البديل: ضع marker class في base module واستورده.

**Severity**: WARNING (هش لكن غير مكسور حالياً).

## 5. أسئلة عمارة مفتوحة

### 5.1 Q-AUD-ARCH-01 — هل Services تملك EventPublisher Protocol أم تستهلك واحداً موجوداً؟

`services/contracts/eventing.py` يُعرّف Protocol جديد بـ signature مختلفة عن `shared_primitives.events.EventPublisher`. هذا يعني:
- Services تملك "view of" EventPublisher.
- Phase 9 يجب أن يبني adapter يطابق الاثنين.
- في الـ blueprint Cross-Cutting §19 «Services row — PRIMARY publisher» — يجب أن يكون شريك في Cross-Cutting Protocol.

**التقييم**: قرار Phase 6 إنشاء Protocol مستقل = inferring an architectural decision دون توثيق صريح. هذا قد يُعتبر «implicit inference غير معلنة» (مخالفة لـ Principle-1 Governance Precedence).

### 5.2 Q-AUD-ARCH-02 — `services/identity/` يكرر AuditContext؟

`services/identity/context_models.py:33: from configuration.identity import AuditContext, IdentityContext`

ليست مكررة — هي re-export. لكن: هل هناك `ServiceIdentityContext` يحوي AuditContext؟ نعم، تم export من `services/__init__.py:55 from services.identity import ServiceIdentityContext`. هذا composition pattern صحيح، لكن يستحق التحقق من ownership.

**Severity**: INFO.

---

## 6. خلاصة Architecture

✅ Layer boundaries نظيفة فعلياً (لا imports ممنوعة).
🟡 Module-level singletons مقبولة بـ blueprint exception لكنها سطح dependency injection لـ Phase 9.
🔴 Service-level EventPublisher Protocol غير متوافق مع canonical bus (راجع `10_eventing_reliability_contracts.md`).
🟡 `file_safety/` empty — concrete implementation deferred لـ Phase 9.
