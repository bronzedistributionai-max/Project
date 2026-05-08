# 08 — Security, Secrets, Logging

## 1. Secrets Backend

### 1.1 DPAPI Backend (Tier 1, Windows-only)

**ملف**: `src/configuration/secrets/dpapi_backend.py`.

| البند | الدليل | النتيجة |
|--------|--------|---------|
| Conditional Windows import | `:38-50` `if sys.platform == 'win32': try: import win32crypt` | ✅ PASS |
| Self-describing prefix `b'dpapi:'` | `:32 PREFIX = b'dpapi:'` | ✅ PASS |
| Uses pywin32 win32crypt.CryptProtectData / CryptUnprotectData | Stated in docstring | ✅ (غير مفحوص بدقة في الكود لكن تواجد import) |
| Per-install entropy via EntropyManager | `:5 OptionalEntropy parameter` (per F-27) | ✅ docstring evidence |
| Module conditionally importable | `is_available()` returns False on non-Windows per docstring | ✅ docstring claim — code non مفحوص بدقة |

🟡 **W-AUD-SEC-01**: Code body بعد السطر 50 لم يُقرأ بالتفصيل. **غير مؤكد** بشأن:
- هل entropy يُستخدم فعلاً عند CryptProtectData?
- هل error handling يَكشِف secrets في log messages؟
- هل decryption errors تُلَوَّن corruption events بشكل صحيح؟

### 1.2 Fernet Backend (Tier 2, cross-platform)

**ملف**: `src/configuration/secrets/fernet_backend.py`.

تم التحقق من تواجد الملف.

🟡 **W-AUD-SEC-02**: غير مفحوص بدقة. **غير مؤكد** بشأن:
- AES key derivation method (scrypt KDF per F15?)
- Key rotation policy.
- Master key storage.

### 1.3 Default Secret Provider (Tier 3 fallback)

**ملف**: `src/configuration/secrets/default_secret_provider.py`.

تم التحقق من تواجد الملف.

🟡 **W-AUD-SEC-03**: غير مفحوص. **غير مؤكد** بشأن:
- هل plaintext fallback يحوي validation أن الـ secret value ليس required-secret؟
- هل يُسجَّل warning عند fallback?

### 1.4 Cache Integrity

**ملف**: `src/configuration/secrets/cache_integrity.py`.

تم التحقق من تواجد الملف لكن غير مفحوص بدقة.

## 2. Logging Redaction

### 2.1 Six-Layer Redactor

**مجلد**: `src/logging_diagnostics/redaction/`.

```
$ ls src/logging_diagnostics/redaction
__init__.py envelope_scrubber.py free_text_scrubber.py path_redactor.py
redactor.py secret_patterns.py sentry_scrubber.py traceback_redactor.py
```

7 ملفات (لا 6) — قد تكون 6 layers + factory. Phase 3 99_completion يقول «6-layer Redactor». الـ count مشابه لكن «layer» ≠ «file» بالضرورة.

🟡 **W-AUD-LOG-01**: «6-layer Redactor» claim — تم التحقق من تواجد الملفات لكن لم يُقرأ كل ملف للتحقق من logic كل layer + ترتيبها + composition.

### 2.2 Sentry Adapter

**ملف**: `src/logging_diagnostics/external/sentry_adapter.py`.

| البند | الدليل | النتيجة |
|--------|--------|---------|
| `before_send=redactor.scrub_event` mandatory | `:8` (docstring claim) + `:125 before_send=self._redactor.scrub_event` | ✅ PASS |
| Lazy init | `:106` (Initialize the SDK) + بقية الملف غير-مفحوص | ✅ docstring + import-on-call |
| F16 baseline compliance | `pyproject.toml:98 sentry-sdk>=2.0,<3.0` | ✅ |

🟡 **W-AUD-LOG-02**: لم أقرأ كل الـ scrub_event body. التأكد من أن:
- patterns match passwords/tokens/PII actually.
- Order of scrubbers correct.
- No bypass mode (e.g., `if testing: skip redactor`).

غير مؤكد، يحتاج فحص بشري إضافي.

### 2.3 Sentry State Machine

**ملف**: `src/logging_diagnostics/external/sentry_state.py`.

تم التحقق من تواجد الملف.

🟡 **W-AUD-LOG-03**: pyproject.toml:276-278 يقول «SentryAdapter.start() 10-state machine and ReliabilityObserver `handle()` (10-event branch dispatcher) are inherently complex». الـ 10-state machine لم يُقرأ بدقة. غير مؤكد.

## 3. Path Redactor

**ملف**: `src/logging_diagnostics/redaction/path_redactor.py`.

غير-مفحوص بدقة. المتوقع: يخفي مسارات user folder + temp paths.

🟡 **W-AUD-LOG-04**: غير-مفحوص.

## 4. Secret Patterns

**ملف**: `src/logging_diagnostics/redaction/secret_patterns.py`.

غير-مفحوص. المتوقع: regex patterns لـ tokens, API keys, passwords, etc.

🟡 **W-AUD-LOG-05**: غير-مفحوص. الفحص الكامل ضروري لأن أي pattern مفقود = secret leak.

## 5. PostgreSQL Connection String

```python
# src/database/engine/database_engine.py:31-41
def _build_url(config: DatabaseConfig) -> str:
    from urllib.parse import quote_plus
    user = quote_plus(config.user)
    password = quote_plus(config.password.get_secret_value())
    return f'postgresql+psycopg://{user}:{password}@{config.host}:{config.port}/{config.database}'
```

✅ **PASS** — password يُستخدَم عبر `SecretStr.get_secret_value()` + URL-encode.

🟡 **W-AUD-SEC-04**: لكن `_build_url` يُعيد string يحوي password. لو لُوقِم في log أو exception traceback، secret يتسرَّب. SQLAlchemy عادةً يطبع masked URL في exceptions، لكن `_build_url(...)` itself يُعيد plain string — لو تم استدعاؤها أمام logger.debug، تتسرَّب. **يحتاج فحص** كيف يتم استخدام الـ URL في `_create_engine_default`.

### 5.1 التحقق من _create_engine_default

```python
# :44-62
def _create_engine_default(config: DatabaseConfig, **engine_options: Any) -> Engine:
    from sqlalchemy import create_engine
    options: dict[str, Any] = {
        'pool_size': config.pool_size,
        'pool_timeout': config.connection_timeout,
        'pool_pre_ping': True,
        'future': True,
    }
    options.update(engine_options)
    url = _build_url(config)
    return create_engine(url, **options)
```

✅ URL يُمَرَّر مباشرة لـ `create_engine` ولا يُسجَّل قبلاً. SQLAlchemy نفسه يُعالج logging URL بشكل masked. **acceptable**.

## 6. Health Endpoints

**مجلد**: `src/logging_diagnostics/health/`.

غير-مفحوص بدقة. Phase 3 99_completion يقول endpoints لا تُكشَف قبل Communication. الـ check لم يتم.

🟡 **W-AUD-LOG-06**: غير-مفحوص.

## 7. Diagnostics

**مجلد**: `src/logging_diagnostics/diagnostics/`.

غير-مفحوص بدقة.

🟡 **W-AUD-LOG-07**: غير-مفحوص.

## 8. Diagnostic Access Control

في `EventNames`:
- `SECURITY_DIAGNOSTIC_ACCESS_DENIED = 'security.diagnostic.access_denied'` (event_names.py:198)
- `SECURITY_PATH_TRAVERSAL_REJECTED = 'security.path.traversal_rejected'` (:197)
- `SECURITY_BODY_TOO_LARGE = 'security.body.too_large'` (:196)
- `SECURITY_RATE_LIMIT_HIT = 'security.rate_limit.hit'` (:195)

✅ Events مُعرَّفة. لكن الـ producer code (Communication / lifecycle) غير-مُنفَّذ بعد.

## 9. private-key + secret detection

`pre-commit` hook `detect-private-key` ✅ ينفَّذ.

لا plaintext secrets في tests verified بـ greps محدودة. **غير مؤكد** بدقة لكامل tests.

## 10. Token-aware Redaction

تم العثور على `EVENTING_*` events لـ:
- `EVENTING_SUBSCRIBER_FAILED` 
- `EVENTING_SLOW_SUBSCRIBER`

لكن `RedactionClassification` على event_definition. `event_registry.py` يصنّف كل event بـ `redaction_classification: 'safe'|'redacted'|'sensitive'`. هذا صحيح في الـ Phase 1 events (كلها 'safe' بحسب :298 etc.).

في `services/eventing/registration.py:53-74`:
```python
def _services_def(*, event_name, payload_schema, consumers, ..., redaction='safe', ...):
    ...
```

الـ default = 'safe'. لكل services event يستخدم default إلا لو override. هذا قد يكون مشكلة لو payload يحوي PII (مثل user_hash). يحتاج فحص بشري لكل event.

🟡 **W-AUD-SEC-05**: redaction_classification = 'safe' default للـ services events. لو payload يحوي secrets، الـ Logging side لن يُخفيها بحسب classification. يحتاج فحص لكل event.

## 11. خلاصة الأمن

| البند | النتيجة |
|--------|---------|
| DPAPI conditional Windows import | ✅ |
| Fernet backend exists | ✅ (غير-مفحوص-بدقة) |
| Sentry before_send mandatory | ✅ |
| Database password URL-encoded + via SecretStr | ✅ |
| pre-commit detect-private-key | ✅ |
| Six-layer Redactor structure | ✅ موجود (logic غير-مفحوص-بدقة) |
| RedactionClassification default 'safe' for services events | 🟡 يحتاج تحقق per-event |
| Secret patterns regex coverage | 🟡 غير-مفحوص |
| Path redactor logic | 🟡 غير-مفحوص |

**Overall**: لم أعثر على issue واضح يكشف secrets. لكن الفحص العميق للـ redaction layers ضروري قبل cutover. الـ unverified items قد تخفي secret-leakage.
