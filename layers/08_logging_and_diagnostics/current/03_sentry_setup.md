# 03 — utils/sentry_setup.py — Sentry Error Reporting + PII Scrub

## 1. الغرض

تَوصيف utils/sentry_setup.py — opt-in error reporting via Sentry SDK مع multi-layer PII scrub + per-install salt + defensive scrubber wrapper.

## 2. الفكرة الأساسية

`utils/sentry_setup.py` (344 سطر، قُرئ كاملاً) = opt-in Sentry integration. يَتَطَلَّب explicit consent (DSN + flag في app_config). PII scrub multi-layer لأن Sentry's structured fields لا تَلتَقِط free-text leaks.

## 3. السلوكيات الفعلية (مع line numbers)

### 3.1 Module-level state (lines 25-26)

```
_enabled: bool = False        (line 25)
_release: str = "unknown"     (line 26)
```

### 3.2 _SENSITIVE_KEYS frozenset (lines 31-37)

من قراءة فعلية، 21 key:
```
{'mark_text', 'trademark_name', 'trademark_ar', 'trademark_en',
 'client_name', 'client_name_ar', 'client_name_en',
 'applicant', 'owner', 'owner_name', 'agent_name', 'address',
 'app_no', 'reg_no', 'file_contents', 'attachment_bytes',
 'row', 'case', 'case_dict', 'payload'}
```

`row`, `case`, `case_dict`, `payload` = container hints — الـ scrubber يَكتَشِفهم كَـ structures حَتى لو الـ contents non-explicit.

### 3.3 _QUOTED_PAYLOAD_PATTERN (lines 50-52)

من قراءة فعلية:
```
_QUOTED_PAYLOAD_PATTERN = _re.compile(
    r"""(['"])([^'"\n]{0,256})\1"""
)
```

Bound `{0,256}` يَمنَع catastrophic regex على adversarial input.

### 3.4 _scrub_free_text(value) (lines 55-61)

من قراءة فعلية:
```
def _scrub_free_text(value: str) -> str:
    if not isinstance(value, str) or not value:
        return value
    return _QUOTED_PAYLOAD_PATTERN.sub(r"\1[redacted]\1", value)
```

يُحافِظ على نَوع الـ quote (' أو ").

### 3.5 _scrub_event_core(event, hint) (lines 64-117)

من قراءة فعلية، 6 خطوات:

**Step 1 — drop request body + query string (lines 67-70)**:
```
req = event.get('request') or {}
req.pop('data', None)
req.pop('query_string', None)
```

**Step 2 — redact extra keys في _SENSITIVE_KEYS (lines 72-76)**:
```
extra = event.get('extra') or {}
for k in list(extra.keys()):
    if k in _SENSITIVE_KEYS:
        extra[k] = '[redacted]'
```

**Step 3 — redact breadcrumb data + scrub message (lines 78-88)**:
```
for bc in event.get('breadcrumbs', {}).get('values', []) or []:
    data = bc.get('data') or {}
    for k in list(data.keys()):
        if k in _SENSITIVE_KEYS:
            data[k] = '[redacted]'
    if 'message' in bc and isinstance(bc['message'], str):
        bc['message'] = _scrub_free_text(bc['message'])
```

**Step 4 — _scrub_frames helper (lines 99-102)**:
```
def _scrub_frames(frames_container) -> None:
    for frame in frames_container or []:
        if 'vars' in frame:
            frame['vars'] = {'_': '[redacted by batch 05]'}
```

closure داخلية — يَكتُب `'_'` key بَدَلاً من حذف vars كاملاً.

**Step 5 — scrub exception value + frames (lines 104-107)**:
```
for exc_entry in event.get('exception', {}).get('values', []) or []:
    if 'value' in exc_entry and isinstance(exc_entry['value'], str):
        exc_entry['value'] = _scrub_free_text(exc_entry['value'])
    _scrub_frames(exc_entry.get('stacktrace', {}).get('frames', []))
```

**Step 6 — MAIN-13: scrub threads frames (lines 109-111)**:
```
for thread_entry in event.get('threads', {}).get('values', []) or []:
    _scrub_frames(thread_entry.get('stacktrace', {}).get('frames', []))
```

Pre-MAIN-13: only exception branch scrubbed. Legacy SDK attaching thread dump leaked frame locals.

**Step 7 — scrub logentry message (lines 113-115)**:
```
logentry = event.get('logentry') or {}
if 'message' in logentry and isinstance(logentry['message'], str):
    logentry['message'] = _scrub_free_text(logentry['message'])
```

### 3.6 _scrub_event(event, hint) — defensive wrapper (lines 120-146)

من قراءة فعلية:
```
def _scrub_event(event: dict, hint: dict) -> dict | None:
    try:
        return _scrub_event_core(event, hint)
    except Exception as scrubber_exc:
        logger.warning(
            'sentry_setup._scrub_event: scrubber crashed (%s) — '
            'returning minimal event',
            scrubber_exc, exc_info=True,
        )
        safe: dict = {
            'level': event.get('level', 'error'),
            'platform': event.get('platform', 'python'),
            'tags': {'scrubber_failed': 'true'},
            'message': 'Sentry scrubber failed — see server logs',
        }
        return safe
```

**Batch 05 / Snake.md 7.15** — Sentry SDK's documented behavior لو `before_send` raises = drop event entirely. الـ defensive wrapper يَتَجَنَّب فِقْدان الـ crash المُراد التِقاطه.

### 3.7 _SENTRY_SALT_LOCAL_SETTING_KEY (line 155)

```
_SENTRY_SALT_LOCAL_SETTING_KEY = 'sentry_user_salt'
```

per-install salt key في local_settings.json (per-machine).

### 3.8 _resolve_user_salt() (lines 158-226)

من قراءة فعلية، resolution order:

**Step 1 — env var (lines 185-187)**:
```
env_salt = os.environ.get('TRADEM_SENTRY_SALT', '').strip()
if env_salt and len(env_salt) >= 16:
    return env_salt
```

**Step 2 — local_settings.json (lines 195-219)**:
```
try:
    from utils import local_settings
    existing = local_settings.get(_SENTRY_SALT_LOCAL_SETTING_KEY)
    if isinstance(existing, str) and len(existing) >= 16:
        return existing

    import secrets
    new_salt = secrets.token_hex(32)            # 256 bits
    try:
        local_settings.set(_SENTRY_SALT_LOCAL_SETTING_KEY, new_salt)
    except Exception as write_exc:
        logger.warning(...)                    # F-008 invariant
        return None
    return new_salt
except Exception as read_exc:
    logger.warning(...)
    return None
```

**Step 3 — None (skip set_user)**:
ContractM: caller MUST treat None as "skip set_user" (lines 235-236).

**F-008 audit fix**: pre-fix defaulted to `'trademarkmonitor-v1'` public-literal. Pinned by `test_F008_no_public_literal_salt_path_remains` (AST guard).

**ملاحظة على fail-to-None vs random**: lines 211-218 explicitly explain — random salt = non-correlatable user.id across runs = no value for support correlation. Better explicit skip.

### 3.9 _hash_user(raw) (lines 229-240)

من قراءة فعلية:
```
def _hash_user(raw: str) -> str | None:
    salt = _resolve_user_salt()
    if salt is None:
        return None
    return hashlib.sha256(f"{salt}:{raw}".encode('utf-8')).hexdigest()[:16]
```

16-hex-char digest (= 64 bits).

### 3.10 initialize(dsn, release, environment, user_identifier=None) (lines 243-323)

من قراءة فعلية، 7 خطوات:

**Step 1 — Empty DSN check (lines 254-257)**:
```
if not dsn:
    logger.info('sentry_setup: DSN empty — error reporting disabled')
    return
```

**Step 2 — Try import sentry_sdk (lines 258-263)**:
```
try:
    import sentry_sdk
    from sentry_sdk.integrations.logging import LoggingIntegration
except ImportError:
    logger.warning('sentry_setup: sentry-sdk not installed — skipping')
    return
```

**Step 3 — LoggingIntegration (lines 265-268)**:
```
logging_integration = LoggingIntegration(
    level=logging.INFO,        # breadcrumbs from INFO+
    event_level=logging.ERROR, # events from ERROR+
)
```

**Step 4 — init kwargs (lines 278-287)**:
```
_init_kwargs = dict(
    dsn=dsn,
    release=release,
    environment=environment,
    integrations=[logging_integration],
    traces_sample_rate=0.1,
    send_default_pii=False,
    before_send=_scrub_event,
    max_breadcrumbs=30,
)
```

**Step 5 — sentry_sdk.init مع include_local_variables=False (lines 290-298)**:
```
try:
    sentry_sdk.init(**_init_kwargs, include_local_variables=False)
except TypeError:
    sentry_sdk.init(**_init_kwargs)
    logger.warning('sentry_setup: installed sentry-sdk does not support '
                   'include_local_variables — frame-local scrubbing in '
                   '_scrub_event is the only defence.')
```

**Step 6 — set_user (lines 300-318)**:
```
if user_identifier:
    _user_id = _hash_user(user_identifier)
    if _user_id:
        sentry_sdk.set_user({'id': _user_id})
    else:
        logger.info('sentry_setup: per-install user-salt unavailable; '
                    'omitting set_user() rather than emitting a weakly '
                    'pseudonymised id (F-008).')
```

**Step 7 — Latch state (lines 320-323)**:
```
_enabled = True
_release = release
logger.info('sentry_setup: initialized release=%s env=%s', release, environment)
```

### 3.11 is_enabled() (lines 326-327)

```
def is_enabled() -> bool:
    return _enabled
```

### 3.12 capture_exception(exc, **context) (lines 330-344)

من قراءة فعلية:
```
def capture_exception(exc: BaseException, **context: Any) -> None:
    if not _enabled:
        return
    try:
        import sentry_sdk
        with sentry_sdk.push_scope() as scope:
            for k, v in context.items():
                scope.set_extra(k, v)
            sentry_sdk.capture_exception(exc)
    except Exception as scope_exc:
        logger.warning('sentry_setup.capture_exception failed: %s', scope_exc)
```

best-effort — Sentry لا يَكسِر التَطبيق.

## 4. القواعد والضمانات

### 4.1 Opt-in
**الضمان**: لا data يُرسَل بدون explicit consent.

**التَطبيق الحالي**: empty DSN → no-op (line 254). Caller (main.py:2278-2288) يَتَحَقَّق من `error_reporting_enabled: true` أيضاً.

### 4.2 Multi-layer PII scrub
**الضمان**: case_text، client_name، إلخ لا تَصِل إلى Sentry.

**التَطبيق الحالي**: 6 layers في `_scrub_event_core` + `include_local_variables=False`.

### 4.3 Free-text protection
**الضمان**: quoted substrings في exception messages تُسَكَت.

**التَطبيق الحالي**: regex `(['"])([^'"\n]{0,256})\1` → `\1[redacted]\1`.

### 4.4 Per-install salt (256-bit)
**الضمان**: user.id غير قابل للـ dictionary recovery + غير correlatable عبر deployments.

**التَطبيق الحالي**: `secrets.token_hex(32)` في local_settings.json (per-machine).

### 4.5 Skip set_user على salt failure
**الضمان**: لا weak pseudonyms.

**التَطبيق الحالي**: `_hash_user` returns None → caller skips set_user.

### 4.6 Defensive scrubber
**الضمان**: scrubber bug لا يُسَبِّب event drop.

**التَطبيق الحالي**: try/except في `_scrub_event` → minimal placeholder.

### 4.7 Best-effort capture
**الضمان**: Sentry SDK errors لا تُكسِر التَطبيق.

**التَطبيق الحالي**: try/except في `capture_exception` + `initialize`.

### 4.8 No PII in URLs
**الضمان**: query strings + request bodies dropped.

**التَطبيق الحالي**: pop `data` + `query_string` من event.request.

### 4.9 Threads frames scrubbed (MAIN-13)
**الضمان**: legacy SDK attaching thread dump لا يَتَخَطّى scrub.

**التَطبيق الحالي**: `_scrub_frames` على threads + exception branches معاً.

### 4.10 Newer SDK feature graceful fallback
**الضمان**: older sentry-sdk بدون `include_local_variables` لا يَكسِر init.

**التَطبيق الحالي**: TypeError catch + logger.warning.

## 5. الـ Edge cases المُعالَجة (من قراءة فعلية + tests)

- **DSN empty** → no-op (line 254). Pinned by `test_initialize_empty_dsn_is_noop`.
- **sentry_sdk not installed** → no-op (line 262).
- **older SDK without include_local_variables** → fallback init (lines 292-298).
- **scrubber crash** → minimal placeholder. Batch 05 / Snake.md 7.15.
- **legacy SDK with thread dumps** → MAIN-13 scrubs threads frames.
- **TRADEM_SENTRY_SALT < 16 chars** → ignore + try local_settings (line 186-187 + Pinned by `test_F008_resolve_user_salt_rejects_short_env_var`).
- **local_settings missing** → generate fresh salt (line 202-203 + Pinned by `test_F008_resolve_user_salt_generates_persistent_per_install_value`).
- **local_settings.json write fails** → return None (lines 204-218 + Pinned by `test_F008_hash_user_returns_none_when_no_salt_available`).
- **local_settings.json read corrupt** → return None (lines 220-225).
- **user_identifier=None** → skip set_user entirely (line 300).
- **Sensitive extras** → redacted. Pinned by `test_scrub_event_redacts_sensitive_extras`.
- **Request body** → dropped. Pinned by `test_scrub_event_drops_request_body`.
- **Breadcrumbs** → cleaned. Pinned by `test_scrub_event_cleans_breadcrumbs`.
- **Hash deterministic + non-reversible** — Pinned by `test_hash_user_is_deterministic_and_opaque`.
- **capture_exception when disabled** — Pinned by `test_capture_exception_when_disabled_is_silent`.

## 6. التَعقيدات

- 6-layer scrub orchestration.
- per-install vs per-config salt distinction (privacy-critical، documented في docstring lines 158-183).
- regex bound (256 chars) lifelong-monitor for new leak vectors.
- conditional init kwargs (older SDK fallback).
- session-scoped state (module globals) — testing requires `reset_sentry_state` fixture (test_sentry_setup.py:19-24).
- KNOWN LIMITATION inline (test_main_role_branching consumer + main.py:2304-2322): failed→initialized transition لا يُتَحَقَّق من partial SDK state.

## 7. كسور الحدود

من قراءة فعلية:

### 7.1 Reads from utils.local_settings (line 195)
```
from utils import local_settings
```
نِقطة تماس مع Configuration & Identity (per-install state ownership).

### 7.2 logger = logging.getLogger(__name__) (line 23)
يَستَهلِك Logging surface — recursion-safe via best-effort try/except.

### 7.3 hashlib + secrets imports
crypto primitives = privacy concern crossing into Logging.

### 7.4 Direct sentry_sdk import + manipulation
deep coupling to specific SDK API.

### 7.5 os.environ.get('TRADEM_SENTRY_SALT')
direct env access — لا يَمُرّ عبر app_config.

### 7.6 Reads `os.environ.get('TRADEM_ENV', 'development')` indirectly via caller (main.py:2295)
Logging consumer (main.py) يُقَرِّر environment label.

## 8. الدَليل المُختَصَر

**File**: `utils/sentry_setup.py` (344 سطر).

**Public surface**:
- `initialize(dsn, release, environment, user_identifier=None)` — entry.
- `is_enabled() -> bool`.
- `capture_exception(exc, **context)`.

**Internal**:
- `_scrub_event` (defensive wrapper).
- `_scrub_event_core` (real logic، 6 layers).
- `_scrub_free_text(value)`.
- `_scrub_frames` (closure داخل _scrub_event_core).
- `_resolve_user_salt()`.
- `_hash_user(raw)`.

**Globals**: `_enabled`, `_release`.

**Constants**:
- `_SENSITIVE_KEYS` (frozenset of 21 keys).
- `_QUOTED_PAYLOAD_PATTERN` (regex).
- `_SENTRY_SALT_LOCAL_SETTING_KEY = 'sentry_user_salt'`.

**Markers**:
- F-008 (per-install salt + audit fix).
- MAIN-13 (Sentry context — scrub threads frames).
- Batch 05 / Snake.md 7.14 (free-text scrubber + include_local_variables=False).
- Batch 05 / Snake.md 7.15 (defensive wrapper).
- Patch 1 (#23) (initial introduction، docstring).

**Tests** (قُرئت كاملاً):
- `tests/test_sentry_setup.py` (89 سطر) — 6 tests.
- `tests/test_F008_sentry_salt_per_install.py` (177 سطر) — 7 tests + AST guard.

**Consumers**:
- `main.py:_maybe_initialize_sentry` (lines 2250-2301).
- `main.py:_global_excepthook` (lines 2978-2989).
- `modules/scheduler.py:_capture_scheduler_exception` (lines 86-103).

## 9. مَلاحظات للمستقبل

### 9.1 ما يَنتَقِل سلوكياً
- opt-in design (DSN + flag).
- multi-layer PII scrub (keys + free-text + locals + frames + threads + breadcrumbs).
- per-install salt (256-bit، per-machine).
- defensive scrubber wrapper.
- skip set_user على salt failure (لا weak pseudonyms).
- best-effort capture.
- request body + query string drop.
- 256-char regex bound.
- KNOWN LIMITATION (failed→initialized).

### 9.2 ما لا يَنتَقِل بشَكله الحالي

- Module-level globals (`_enabled`, `_release`).
- Direct `sentry_sdk` import + manipulation.
- Hashlib SHA256 + 16-hex truncation (specific algorithm choice).
- `_SENSITIVE_KEYS` frozenset hard-coded list.
- Regex pattern (لو schema لـ free-text changes).
- `getpass.getuser()` source for user_identifier (Windows-specific behavior، main.py:2296).
- env vars (`TRADEM_SENTRY_SALT`، `TRADEM_ENV`).

### 9.3 ما هو غير مَحسوم

- شَكل error reporting backend في future (Sentry نَفسه أم بَديل؟).
- شَكل PII scrub layers (declarative schema أم imperative؟).
- شَكل user identity correlation (per-install hash يَبقى أم session token؟).
- شَكل opt-in mechanism (config flag يَبقى أم explicit consent UI؟).
- هل scrubber نَفسه يُختَبَر تحت adversarial inputs (fuzz tests)؟ [يَحتاج تحقق — لم أَرَ fuzz tests].
- KNOWN LIMITATION: SDK partial-state verification — هل يَدخُل scope في future؟
- ownership نِهائية لـ DIAG-HTTPS tracer (مُشتَرَك مع api_client) — Logging أم Communication؟
