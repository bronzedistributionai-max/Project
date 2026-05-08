# 10 — Messages (`messages.py`) — Touched-by

> **ملاحظة الملكية**: `utils/messages.py` (95 سطر) **ليس مَملوكاً لـ Configuration & Identity**. مَلكيته الأساسية = **UI / Error Reporting**. حُلِّل هنا لأنه يُسْتَخدَم لتَحويل ConfigError + LocalSettingsError + DataDirectoryError إلى Arabic للـ user-facing display.

## 1. الغرض

Tiny per-app Arabic message catalog. Mapping internal error keys → Arabic user-facing strings. **NOT a full i18n framework** — just a dict + formatter.

## 2. الفكرة الأساسية

### 2.1 Single-language hardcoded
Arabic only. لو English fallback مَطلوب → code change.

### 2.2 Stringly-typed keys
لا enum. caller passes string. typo silently returns key as-is.

### 2.3 Graceful fallback
- Missing key → returns key (developer-readable identifier).
- Format error → returns template.

## 3. السلوكيات الفعلية

### 3.1 Public surface

```python
def msg(key: str, **kwargs) → str
def has_key(key: str) → bool
def all_keys() → list[str]

MESSAGES: dict[str, str]  # 27 keys
```

### 3.2 MESSAGES dict (lines 22-72)

27 error/info messages في 7 categories:
- **RPC errors**: connection failed، token invalid، version mismatch، إلخ.
- **Concurrency**: import in progress، scheduler busy.
- **Staging**: share unreachable، subfolder missing.
- **Import**: validation failed، fixable items present.
- **Database**: locked، corrupted.
- **Config**: missing required field، malformed.
- **Generic**: unknown error.

### 3.3 msg() flow

```python
def msg(key, **kwargs):
    template = MESSAGES.get(key, key)  # missing → return key as-is
    if kwargs:
        try:
            return template.format(**kwargs)
        except (KeyError, IndexError, ValueError):
            return template  # graceful fallback
    return template
```

### 3.4 has_key() / all_keys()

Simple dict introspection helpers. Used by tests + dev tools.

## 4. القواعد والضمانات

### 4.1 Missing key → returns key
**الضمان**: لا KeyError raised. dev sees identifier في UI.

### 4.2 Format error → returns template
**الضمان**: malformed kwargs لا تُحَطِّم.

### 4.3 No imports من project
**الضمان**: standalone primitive.
**Role model** للـ utility modules.

### 4.4 Hardcoded Arabic
**Trade-off**: simple، no i18n framework cost.
**Limitation**: language switching = code change.

## 5. الـ Edge cases المُعالَجة

- `msg('')` → returns `''` (empty key fallback to empty key).
- `msg('unknown_key', key='value')` → returns `'unknown_key'` (kwargs unused).
- Double braces في template → format may fail → graceful fallback.
- Extra kwargs not in template → ignored (Python format default).

## 6. التَعقيدات

- 95 سطر — minimal.
- Stringly-typed keys (no IDE autocomplete).
- Silent format failure (could mask typos).
- No pluralization.
- No context-aware messages.
- Hardcoded Arabic (no language switching).

## 7. كسور الحدود

### 7.1 messages → no imports
- pure stdlib (typing).
- **Role model** للـ utility modules.

### 7.2 Used by:
- api_client error handler (RPC error display).
- UI error dialogs.
- form validation.
- Configuration error reporting (catches ConfigError + maps to Arabic).

### 7.3 Cross-layer
- Configuration & Identity raises ConfigError → UI / Error Reporting catches + maps via msg().
- Communication raises AuthenticationError + RPCError → same flow.

## 8. الدليل المختصر

**File**: `utils/messages.py` (95 سطر).

**Public**: msg، has_key، all_keys، MESSAGES (dict).

**Markers**: R4-3 (architecture context).

**Categories of messages**: RPC، Concurrency، Staging، Import، Database، Config، Generic (27 keys total).

## 9. ملاحظات للمستقبل

### 9.1 ما يَنتقل سلوكياً
- Error key → user-facing string mapping.
- Missing key fallback to key (dev visibility).
- Format graceful fallback.
- No project imports.

### 9.2 ما لا يَنتقل بشكله الحالي
- Hardcoded Arabic only.
- Stringly-typed keys.
- 95-line single dict.
- No pluralization / context-aware logic.

### 9.3 ما هو غير مَحسوم
- شَكل الـ i18n (gettext vs Babel vs custom).
- شَكل الـ keys (string vs Enum vs dataclass).
- شَكل الـ language switching (config vs runtime).
- هل English fallback يُضاف للـ developer logs؟

### 9.4 Ownership Note
messages.py **ليس مَملوكاً لـ Configuration & Identity**. مَلكيته:
- **UI / Error Reporting primitive**.
- استخدامه في Configuration & Identity = consumer (Configuration raises errors، UI maps via messages).

في `future/`، يَنتقل إلى UI layer أو يَكون standalone i18n service.
