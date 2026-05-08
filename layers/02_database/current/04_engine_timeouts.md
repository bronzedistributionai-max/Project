# 04 — Engine: Timeouts

> **النطاق**: كيف يُحَدَّد الـ `timeout` لكل `sqlite3.connect`؟
> **الملف**: `modules/database.py`.
> **الدالة**: `_resolve_connection_timeout(is_main: bool) -> int`.

---

## 1. لماذا timeouts؟

عند فتح اتصال SQLite، `timeout` يُحدّد كم ثانية ينتظر الـ caller إذا الـ DB مقفل (busy) قبل أن يَرفع `OperationalError: database is locked`.

في هذا المشروع:
- **main thread** = UI. لا يجب أن يَتجمَّد طويلاً، لكن يجب أن يَتحمّل writer holds the lock during a large import (~6-8s).
- **background threads** = scheduler, notifier, worker pool. يمكن أن ينتظروا أكثر.

---

## 2. الثوابت (database.py:176-179)

```python
_DB_MAIN_TIMEOUT_DEFAULT: int = 15
_DB_BG_TIMEOUT_DEFAULT: int = 30
_DB_MAIN_TIMEOUT_RANGE = (5, 60)
_DB_BG_TIMEOUT_RANGE = (10, 120)
```

| الثابت | القيمة | المعنى |
|--------|-------|--------|
| `_DB_MAIN_TIMEOUT_DEFAULT` | 15 ثانية | افتراضي main thread |
| `_DB_BG_TIMEOUT_DEFAULT` | 30 ثانية | افتراضي background |
| `_DB_MAIN_TIMEOUT_RANGE` | (5, 60) | clamp range main |
| `_DB_BG_TIMEOUT_RANGE` | (10, 120) | clamp range background |

> **الفلسفة**: حتى لو settings DB أعطت قيمة مجنونة (0 أو 9999)، الـ clamp يَحفَظ الأمان.

---

## 3. الدالة `_resolve_connection_timeout` (database.py:182-222)

```python
def _resolve_connection_timeout(is_main: bool) -> int:
    default = _DB_MAIN_TIMEOUT_DEFAULT if is_main else _DB_BG_TIMEOUT_DEFAULT
    lo, hi = _DB_MAIN_TIMEOUT_RANGE if is_main else _DB_BG_TIMEOUT_RANGE
    # Re-entrancy guard
    if getattr(_local, 'resolving_timeout', False):
        return default
    _local.resolving_timeout = True
    try:
        from modules import settings_db
        key = 'DB_MAIN_THREAD_TIMEOUT' if is_main else 'DB_BACKGROUND_TIMEOUT'
        raw = settings_db.get_int(key, default=default)
        value = int(raw)
    except Exception:
        return default
    finally:
        _local.resolving_timeout = False
    if value < lo:
        return lo
    if value > hi:
        return hi
    return value
```

### 3.1 منطق الدالة

1. حدّد الـ default + range حسب نوع الـ thread.
2. لو re-entrancy (داخل recursive call) → ارجع default فوراً.
3. اقرأ من `settings_db` (lazy import).
4. أي exception → ارجع default.
5. clamp إلى الـ range.

### 3.2 المفاتيح في `app_settings`

| المفتاح | للـ thread |
|---------|-----------|
| `DB_MAIN_THREAD_TIMEOUT` | main |
| `DB_BACKGROUND_TIMEOUT` | background |

(يَنبغي أن تكون في `utils/setting_keys.py` كـ constants — يُتَحَقَّق في تقرير 12.)

---

## 4. الـ Re-entrancy Guard (F-001)

شرح كامل في تقرير 03 §4. ملخّص:

```
get_connection [outer]
  → _resolve_connection_timeout
    → settings_db.get_int
      → get_connection [inner]
        → _resolve_connection_timeout  ← guard فعّال، يرجع default
        → ينشئ connection
        → يُخزّنه في _local.conn
      → settings_db يَقرأ من inner connection
    → يُعيد القيمة
  → outer continues
  → get_connection يُعيد _local.conn (الـ inner-created)
```

بدون الـ guard: `_resolve_connection_timeout` الـ inner يَستدعي `settings_db.get_int` ثانية → recursion لانهائية.

### F-001: المشكلة الأصلية

التعليق في `database.py:122-129`:

> "F-001: per-thread re-entrancy guard for `_resolve_connection_timeout`. settings_db.get_int → settings_db.get → get_connection. On the very first get_connection() in any thread, `_local.conn` is still None, so naively calling `_resolve_connection_timeout` would recurse until RecursionError — leaking ~1000 SQLite connections (one per unwinding frame) before the broad `except Exception` in the resolver catches it. The guard makes the resolver return the default immediately on re-entry, breaking the cycle without any leaked connections."

**التداعيات قبل الإصلاح**:
- ~1000 SQLite connections مُسَرَّبة في أول call لأي thread.
- الـ connections لا تَموت تلقائياً (تظل في memory حتى GC، وقد لا يحدث).

---

## 5. كيف يُستَخدَم في `get_connection`

```python
# database.py:555-556
is_main = threading.current_thread() is threading.main_thread()
timeout = _resolve_connection_timeout(is_main)
# ...
_raw = sqlite3.connect(_db_path, timeout=timeout, check_same_thread=False)
```

- يَفحص لو الـ thread الحالي هو main.
- يطلب timeout مناسب.
- يمرّره إلى `sqlite3.connect`.

> **ملاحظة**: في worker threads (uvicorn, scheduler)، `is_main` = False → 30 ثانية افتراضي.

---

## 6. ملاحظة على القيم

التعليق في `database.py:546-554`:

> "Main thread gets a shorter timeout than workers to keep the UI responsive, but it must still be long enough to outlast a typical writer-held lock during a large import batch. The previous 5 s value was too aggressive: a writer holding the lock for ~6–8 s caused the main thread to mis-detect the connection as stale and recreate it, corrupting transaction isolation. 15 s is the safer floor."

### تاريخ القيمة 15 ثانية

- **قبل**: 5 ثوانٍ (default SQLite).
- **مشكلة**: write batch كبير يَحجز الـ DB لـ 6-8 ثوانٍ، الـ main thread health check يفشل بـ `OperationalError: database is locked`، الـ main thread يَعتبر الـ connection stale ويُعيد بناءه — وأثناء ذلك، الـ active transaction يُكسَر.
- **بعد**: 15 ثانية. يَتحمّل writers طويلة بدون misdetect.

---

## 7. تأثير الـ timeout على الـ user experience

### 7.1 main thread timeout قصير = UI سريع لكن fragile

لو 5 ثوانٍ، أي writer طويل يكسر الـ UI's connections. كان مشكلة قبل F-003.

### 7.2 main thread timeout طويل = UI متجمد

لو 60 ثانية (الحد الأعلى)، writer hung يُجمّد الـ UI لـ 60 ثانية. ليس مثالياً.

### 7.3 الـ default 15 = compromise

يُتيح للـ writers الكبيرة أن تنتهي، ويُحَدّ الـ UI freeze إلى 15 ثانية كحد أقصى لكل query.

---

## 8. تكامل مع write_lock

`write_lock` (تُفَصَّل في تقرير 17) لها timeout مستقل. الـ chain:
1. الـ thread يُطلب `write_lock.acquire(timeout=X)`.
2. لو حصل على الـ lock، يفتح اتصال SQLite (أو يُعيد استخدام الـ thread-local).
3. الـ SQLite connection نفسه له timeout.

في الواقع، الـ lock الفعلي على الـ DB هو SQLite's `BEGIN IMMEDIATE` lock، **ليس** الـ `write_lock`. الـ `write_lock` يَمنع threads متعددة من محاولة `BEGIN IMMEDIATE` معاً، فيَختصر الـ contention على الـ DB.

---

## 9. الخلاصة

- `_resolve_connection_timeout` = هيكلية بسيطة لكن مع 3 طبقات حماية:
  1. defaults آمنة لو settings_db فشل.
  2. clamp إلى range معقول.
  3. re-entrancy guard لمنع recursion.
- main thread = 15s default، background = 30s default.
- يُستَدعى عند كل إنشاء اتصال جديد فقط (ليس في كل query).
- F-001 fix جوهري — قبله، أول call لأي thread كان يُسَرّب ~1000 connection.
- التكامل مع write_lock يَجعل الـ contention الفعلي يحدث على الـ Python lock، ليس الـ SQLite lock — لذا الـ timeout الفعلي للـ DB lock نادراً ما يُستهلَك.
