# 12 — Repository: settings_db.py

> **النطاق**: قراءة وكتابة `app_settings` table.
> **الملف**: `modules/settings_db.py` — 684 سطر.
> **الـ table**: `app_settings (key TEXT PK, value TEXT, label, category, input_type)`.

---

## 1. ما يَفعَل

تَخزين key-value pairs لإعدادات التطبيق (thresholds، colors، DB timeouts، history retention، إلخ). كل القيم محفوظة كـ `TEXT`؛ typed getters يُحوّلون.

---

## 2. الـ APIs الرئيسية

### 2.1 Typed getters

```python
get(key, default=None) -> str | None
get_int(key, default=0) -> int
get_bool(key, default=False) -> bool
get_color(key, default='#AAAAAA') -> str  # validates hex format
```

### 2.2 Writers

```python
set_value(key, value) -> None      # single key
set_many(updates: dict) -> None    # batch
upsert(key, value, label, category, input_type) -> None  # full row
```

### 2.3 Lifecycle

```python
insert_defaults() -> None  # عند first run
```

### 2.4 Cache + Generation (DB-02 FIX)

```python
get_generation() -> int  # monotonic counter
register_post_write_hook(hook: Callable[[set[str]], None]) -> None
```

---

## 3. In-Process Cache + Generation Counter (DB-02 FIX, 2026-04-17)

### 3.1 المشكلة قبل DB-02

`get()` كان يَضرب DB في كل استدعاء. مشكلتان:

1. **Stale snapshots**: caller يَخزِّن النتيجة في local variable. لو UI كتب قيمة جديدة، الـ caller الآخر (scheduler thread مثلاً) يَستمر بالقيمة القديمة. الـ `post_write_hooks` كانت حلاً جزئياً (لـ subscribers فقط).
2. **Hot path overhead**: `classify() → get_color()` per row في table render → SQL query لكل خلية.

### 3.2 الحل

```python
_settings_cache: dict[str, str | None] = {}
_settings_cache_lock: threading.RLock = threading.RLock()
_settings_cache_generation: int = 0
```

- الـ cache يُدار تحت `_settings_cache_lock` (RLock).
- `_settings_cache_generation` counter يَزيد عند كل invalidate.
- الـ invalidation يَحدث **synchronously** تحت `write_lock` — نفس الـ lock الذي يُسلسل الـ DB writes — فلا يوجد window حيث reader يَرى new DB + old cache.

### 3.3 `get_generation()` للـ external consumers

```python
gen_at_compute = settings_db.get_generation()
my_derived_value = compute(...)
# لاحقاً:
if settings_db.get_generation() != gen_at_compute:
    my_derived_value = compute(...)  # recompute
```

نمط "did anything change since I computed?" بلا اشتراك في hooks.

### 3.4 Issue 006 — debug-mode precondition

`_invalidate_cache` تَفحص `write_lock._is_owned()` في debug mode. لو caller ينسى `with write_lock:`، الـ AssertionError يَفجَر.

---

## 4. Post-Write Hooks (HI-2)

```python
_post_write_hooks: list[Callable[[set[str]], None]] = []
_post_write_hooks_lock = threading.Lock()  # F-19

def register_post_write_hook(hook):
    with _post_write_hooks_lock:
        if hook not in _post_write_hooks:
            _post_write_hooks.append(hook)

def _fire_post_write_hooks(keys: set[str]) -> None:
    with _post_write_hooks_lock:
        _hooks_snapshot = list(_post_write_hooks)
    for hook in _hooks_snapshot:
        try:
            hook(keys)
        except Exception:
            logger.exception(...)
```

### 4.1 السبب

- `event_bus.publish(SETTINGS_CHANGED)` يُنفَّذ عبر `QTimer.singleShot(0)` على main thread.
- بين الـ DB write والـ event delivery، scheduler thread قد يَقرأ stale cache → bug.
- Hooks تَعمَل **synchronously** على الـ writer thread، **بعد** commit، **قبل** return — يَسد الـ race window.

### 4.2 F-19 — Lock-safe iteration
الـ snapshot المأخوذ تحت lock، ثم iterate snapshot بدون lock — يَسمَح للـ hooks باستدعاء settings_db بدون deadlock.

### 4.3 الـ subscribers الحاليون

- `logic.py` — يُحَدّث `DANGER_THRESHOLD` و `ALERT_THRESHOLD` cache.
- (آخرون قد يكونون موجودين في codebase).

---

## 5. الاعتماد العكسي على Engine

`settings_db` يَستورد `from modules.database import get_connection`.

لكن... `database._resolve_connection_timeout` يَستدعي `settings_db.get_int`! → دائرة استيراد محتملة.

الحل: lazy import + re-entrancy guard (انظر تقرير 04 §4).

---

## 6. الـ writes تَأخذ write_lock

```python
def set_value(key, value) -> None:
    from utils.write_lock import write_lock
    with write_lock:
        conn = get_connection()
        conn.execute('INSERT OR REPLACE INTO app_settings ...', (...))
        conn.commit()
        _invalidate_cache({key})  # under write_lock!
        _fire_post_write_hooks({key})
```

- Lock atomically: write + cache invalidate + hooks.
- لا window للـ readers لرؤية new DB + old cache.

---

## 7. الـ hex color validation

```python
_HEX_COLOR_PATTERN = re.compile(r'^#[0-9A-Fa-f]{6}$')
_DEFAULT_COLOR: str = '#AAAAAA'

def get_color(key, default='#AAAAAA') -> str:
    val = get(key, default)
    if not _HEX_COLOR_PATTERN.match(val):
        return default
    return val
```

Defense ضد قيم تالفة (mistyped hex).

---

## 8. ملاحظات على التصميم

### 8.1 الـ cache + generation = نمط ممتاز
DB-02 FIX يُوازن بين أداء (cache) و correctness (generation counter + write_lock-serialized invalidation).

### 8.2 Post-write hooks يَكمل event_bus
event_bus async (cross-thread)، hooks sync (same thread). هما complement.

### 8.3 settings_db مُستَهلَك من كل مكان
- Engine (timeouts).
- logic.py (thresholds).
- main.py (last_reset_date).
- UI (theme، preferences).
- scheduler (history_retention_days).

تحوُّل أي شيء فيه = تأثير واسع.

### 8.4 لا يَستخدم optimistic locking
على عكس `cases_db`، settings لا تَستخدم version field. الـ writes آخر-كاتب-يفوز.

---

## 9. الخلاصة

- 684 سطر — يُغَطّي key-value settings بـ typed getters و setters.
- Cache + generation counter (DB-02) لتسريع hot paths.
- Post-write hooks (HI-2) لـ synchronous notifications.
- F-19، Issue 006 لتقوية thread safety.
- اعتماد متبادل مع Engine (timeouts) — يُحَل بـ lazy import + re-entrancy guard.
- لا OCC — last writer wins.
