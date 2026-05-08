# 04 — utils/diagnostic.py — Facade + Path Redaction

## 1. الغرض

تَوصيف utils/diagnostic.py — facade يَختار transport (in-process أم HTTP حَسب role) + path redaction map للـ structured payload + `redact_text` للـ UI manual reports.

## 2. الفكرة الأساسية

`utils/diagnostic.py` (141 سطر، قُرئ كاملاً) = thin abstraction:
- `fetch()` يَختار transport حَسب `app_config.role()`.
- `_build_redaction_map()` يَجمَع env vars + BASE_DIR إلى opaque tokens.
- `_redact_value()` recursive walker.
- `redact_text(text)` public helper للـ UI manual reports (F-008، 2026-04-24).

## 3. السلوكيات الفعلية (مع line numbers)

### 3.1 _build_redaction_map() (lines 26-50)

من قراءة فعلية:
```
def _build_redaction_map() -> list[tuple[str, str]]:
    entries: list[tuple[str, str]] = []
    try:
        from utils.helpers import BASE_DIR
        entries.append((str(Path(BASE_DIR).resolve()), "{BASE_DIR}"))
    except Exception:
        pass
    for env_var, token in (
        ("LOCALAPPDATA", "{LOCALAPPDATA}"),
        ("APPDATA", "{APPDATA}"),
        ("USERPROFILE", "{USERPROFILE}"),
        ("HOME", "{HOME}"),
    ):
        raw = os.environ.get(env_var)
        if raw:
            try:
                entries.append((str(Path(raw).resolve()), token))
            except Exception:
                entries.append((raw, token))
    entries.sort(key=lambda e: len(e[0]), reverse=True)
    return entries
```

**Sorted longest-first** (line 49) — nested prefixes (LOCALAPPDATA inside USERPROFILE) replaced before parents.

**Defensive try/except**:
- BASE_DIR import failure → silently skipped (lines 33-34).
- Path.resolve() failure → fall back to raw env value (lines 45-46).

### 3.2 _redact_value(value, mapping) (lines 53-79)

من قراءة فعلية:
```
def _redact_value(value: Any, mapping: list[tuple[str, str]]) -> Any:
    if isinstance(value, str):
        redacted = value
        for prefix, token in mapping:
            if prefix and prefix.lower() in redacted.lower():
                low = redacted.lower()
                idx = low.find(prefix.lower())
                while idx != -1:
                    redacted = (
                        redacted[:idx] + token + redacted[idx + len(prefix):]
                    )
                    low = redacted.lower()
                    idx = low.find(prefix.lower())
        return redacted
    if isinstance(value, dict):
        return {k: _redact_value(v, mapping) for k, v in value.items()}
    if isinstance(value, list):
        return [_redact_value(v, mapping) for v in value]
    if isinstance(value, tuple):
        return tuple(_redact_value(v, mapping) for v in value)
    return value
```

**Case-insensitive replace via splice loop** (lines 64-71):
- يَبني `low = redacted.lower()` كل iteration.
- `idx = low.find(prefix.lower())` — first occurrence.
- يَستَبدِل بـ slicing على original `redacted`.
- يُكَرِّر while-loop للـ multiple occurrences في نَفس الـ string.

**Recursive walking**: dict, list, tuple. Non-string values pass through (line 79).

### 3.3 _redact_payload(payload) (lines 82-86)

من قراءة فعلية:
```
def _redact_payload(payload: dict[str, Any]) -> dict[str, Any]:
    mapping = _build_redaction_map()
    if not mapping:
        return payload
    return _redact_value(payload, mapping)
```

empty mapping → unchanged.

### 3.4 redact_text(text) (lines 89-111)

من قراءة فعلية:
```
def redact_text(text: Any) -> Any:
    if not isinstance(text, str):
        return text
    mapping = _build_redaction_map()
    if not mapping:
        return text
    return _redact_value(text, mapping)
```

**F-008 (2026-04-24)** — exposed لـ UI manual reports.
- Pre-fix: settings_window built report manually + bypassed `_redact_payload`.
- Post-fix: `redact_text` reuses نَفس redaction map.

**Non-string graceful handling** (lines 106-107):
- Returns input unchanged for non-str.
- Pinned by `test_redact_text_accepts_non_string_gracefully` (None، int).

### 3.5 fetch() (lines 114-141)

من قراءة فعلية:
```
def fetch() -> dict[str, Any]:
    try:
        from utils import app_config
        role = app_config.role() if app_config.exists() else "standalone"
    except Exception:
        role = "standalone"

    if role == "client":
        try:
            from modules import api_client
            if api_client.is_configured():
                return _redact_payload(api_client.get_diagnostic(timeout=10))
            return {"error": "api_client not configured"}
        except Exception as exc:
            return {"error": f"{type(exc).__name__}: {exc}"}

    # server / standalone — call the helper directly (in-process, no HTTP)
    try:
        from server import rpc_app
        return _redact_payload(rpc_app._build_diagnostic_payload())
    except Exception as exc:
        return {"error": f"{type(exc).__name__}: {exc}"}
```

**Transport selection**:
- role unavailable → fallback to "standalone" (lines 122-125).
- role == "client" → HTTP via api_client.get_diagnostic (10s timeout).
- role == server / standalone → in-process call to rpc_app._build_diagnostic_payload.

**Error packaging**: any exception from transport → `{"error": "Type: msg"}`.

## 4. القواعد والضمانات

### 4.1 Transport-agnostic payload
**الضمان**: نَفس payload shape في كل modes.

**التَطبيق الحالي**: `fetch()` facade selects + redacts uniformly.

### 4.2 Path redaction
**الضمان**: لا absolute paths مع Windows username تَظهَر في diagnostic.

**التَطبيق الحالي**: longest-first map + case-insensitive splice + idempotent.

### 4.3 redact_text exposed for UI
**الضمان**: UI manual reports تَمُرّ عبر نَفس redaction engine.

**التَطبيق الحالي**: F-008 (2026-04-24) — `redact_text` public function. Pinned by `test_settings_window_diagnostic_report_invokes_redact_text` (AST guard).

### 4.4 Idempotent redaction
**الضمان**: pre-redacted text لا يُعَدَّل ثانية.

**التَطبيق الحالي**: tokens مثل `{BASE_DIR}` لا تَتَطابَق مع env vars الفِعليَّة. Pinned by `test_redact_text_is_idempotent`.

### 4.5 Case-insensitive matching
**الضمان**: Windows mixed-case paths (C:\Users vs c:\users) كِلاهُما mapped.

**التَطبيق الحالي**: lower() in find loop. Pinned by `test_redact_text_case_insensitive`.

### 4.6 Multi-line support
**الضمان**: app.log tail مع multiple paths line-by-line كُلّها redacted.

**التَطبيق الحالي**: regex-free splice loop يَعمَل على substring في entire string. Pinned by `test_redact_text_handles_multiline_log_tail`.

### 4.7 Recursive walking
**الضمان**: nested structures كُلّها مَحمِيَّة.

**التَطبيق الحالي**: `_redact_value` recursive on dict/list/tuple.

### 4.8 Non-string graceful
**الضمان**: ints, floats, None, bools pass through.

**التَطبيق الحالي**: type-check first. Pinned by `test_redact_text_accepts_non_string_gracefully`.

### 4.9 No mapping = pass-through
**الضمان**: لو لا env vars + لا BASE_DIR → return input unchanged.

**التَطبيق الحالي**: `if not mapping: return payload/text`. Pinned by `test_redact_text_no_map_returns_input_unchanged`.

## 5. الـ Edge cases المُعالَجة (من قراءة فعلية + tests)

- **role() raises** → fallback to "standalone" (line 125).
- **app_config.exists() False** → role = "standalone" (line 123).
- **api_client not configured** → `{"error": "api_client not configured"}` (line 132).
- **api_client raises** → `{"error": "Type: msg"}` (lines 133-134).
- **rpc_app raises** → `{"error": "Type: msg"}` (lines 140-141).
- **Empty redaction map** → return payload/text unchanged (lines 84-85، 109-110).
- **BASE_DIR import failure** → skip + try env vars (lines 32-34).
- **Path.resolve() failure** → fall back to raw env value (lines 45-46).
- **Mixed-case paths** → case-insensitive match.
- **Multi-line text** → splice loop processes substring across lines.
- **Pre-redacted text** → idempotent (tokens لا تَتَطابَق مع paths).
- **Nested structures** → recursive walking.
- **Tuple containers** → preserved as tuple (line 78).

## 6. التَعقيدات

من قراءة فعلية:

- 3-component split: redaction map + recursive walker + facade.
- Case-insensitive replace = manual lower() + find() + splice loop.
- Manual loop بَدَلاً من `re.sub` لأن tokens لا يَجِب أن تُهرَب regex-style.
- `_redact_value` بَدَلاً من `_redact_payload` يُستَدعى من `redact_text` لـ string-only handling — لا duplicate map building.

## 7. كسور الحدود

من قراءة فعلية:

### 7.1 يَستورد BASE_DIR من utils.helpers (line 31)
نِقطة تماس مع Configuration & Identity.

### 7.2 يَستورد app_config + api_client + rpc_app (lines 122، 129، 138)
Direction reverse — utility يَستورد server module + business module:
```
from utils import app_config        (utility → utility — OK)
from modules import api_client      (utility → modules — boundary cross)
from server import rpc_app          (utility → server — boundary cross)
```

**Defer-loading** — imports داخل function bodies بَدَلاً من module top، لـ تَأخير الـ coupling لـ runtime.

### 7.3 Reads os.environ مُباشَرَة (lines 41-43)
direct env access. لا abstraction.

### 7.4 redact_text consumed by ui/settings_window.py (line 921)
UI imports public function. Boundary acceptable لأن `redact_text` purposely public.

### 7.5 _redact_payload only used internally
inside `fetch()`. لا public API.

## 8. الدَليل المُختَصَر

**File**: `utils/diagnostic.py` (141 سطر).

**Public surface**:
- `fetch() -> dict` — entry point.
- `redact_text(text) -> str` — UI helper.

**Internal**:
- `_build_redaction_map() -> list[tuple[str, str]]`.
- `_redact_value(value, mapping)` — recursive.
- `_redact_payload(payload) -> dict`.

**Markers**:
- R7-5 (transport selector — header docstring line 4).
- F-008 (redact_text exposed، 2026-04-24، lines 89-100).
- Batch 05 / Snake.md 7.19 (path redaction map، lines 11-16).

**Tests** (قُرئ كاملاً):
- `tests/test_F008_diagnostic_redaction.py` (188 سطر) — 9 tests + AST guard.

**Consumers**:
- `ui/settings_window.py:_on_diagnostic_report` (line 921 — `from utils.diagnostic import redact_text`).
- HTTP `/diagnostic` endpoint (rpc_app:1416-1420) — يُعَرِّض `_build_diagnostic_payload` لكنه لا يَستَدعي `_redact_payload` (الـ redaction يَحدُث في caller، utils.diagnostic.fetch).

## 9. مَلاحظات للمستقبل

### 9.1 ما يَنتَقِل سلوكياً
- transport-agnostic payload.
- path redaction (longest-first، case-insensitive، idempotent).
- recursive walking.
- non-string preservation.
- redact_text exposed لـ manual reports.
- defensive imports (try/except حول BASE_DIR + role()).
- error packaging via dict (`{"error": "..."}`).

### 9.2 ما لا يَنتَقِل بشَكله الحالي

- direct cross-layer imports (utils → server، utils → modules).
- module-level role detection داخل `fetch()` (redundant with caller knowledge).
- hardcoded sensitive env var list.
- case-insensitive splice loop (manual implementation).
- redact via inplace mutation (`extra[k] = '[redacted]'` في sentry_setup) vs returning new dict (نَمَطان مُختَلِفان في codebase).

### 9.3 ما هو غير مَحسوم

- ownership نِهائية لـ /diagnostic endpoint (Logging أم Communication؟).
- شَكل payload schema (نَفسه أم formal contract؟).
- هل redact_text + _redact_payload يَتَوَحَّدوا في abstraction واحدة؟
- هل client mode يَتَلَقَّى نَفس payload أم subset (server-only state hidden)؟ [يَحتاج تحقق].
- هل path redaction يَكفي أم layered (path + IP + timestamps + IDs)؟
- هل `fetch()` redacts أم client-side caller (api_client) يَمُرّ أيضاً عبر redact؟ من قراءة الكود، الـ HTTP path يَستَدعي `_redact_payload` بَعد `api_client.get_diagnostic` — أي يَتَم redaction client-side. [قُرئ كاملاً].
