# 02 — Engine: إدارة الاتصالات

> **النطاق**: كل ما يخص إنشاء/إغلاق/إعادة فتح اتصالات SQLite.
> **الملف**: `modules/database.py`.
> **الدوال/الكلاسات**: `_ConnectionWrapper`, `get_connection`, `close_all`, `reopen`, `_local`, `_all_connections`, `_db_path`, `_is_shutting_down`, `_db_generation`, `_restore_in_progress`.

---

## 1. الـ State الجلوبال (module-level)

```python
_local = threading.local()             # database.py:118
_all_connections: set = set()          # database.py:119
_db_path: Path | None = None           # database.py:120
_lock = threading.Lock()               # database.py:131
_is_shutting_down: bool = False        # database.py:132
_db_generation: int = 0                # database.py:133
_restore_in_progress: bool = False     # database.py:162
_last_cleanup_time: float = 0.0        # database.py:223
```

| المتغير | الدور |
|---------|-------|
| `_local` | thread-local storage يحمل `_local.conn` و `_local.generation` و `_local.resolving_timeout` |
| `_all_connections` | regular `set` يتتبّع كل الـ wrappers الحيّة لإغلاقها عند shutdown |
| `_db_path` | يُملأ من `initialize()` فقط — يسمح للاختبارات بحقن `:memory:` |
| `_lock` | يحمي `_all_connections` و `_last_cleanup_time` من الـ race بين threads |
| `_is_shutting_down` | بوابة: لو True، `get_connection` يرفض فوراً |
| `_db_generation` | عداد يُزاد عند `reopen()` — كل thread يدرك أن connectionه stale ويعيد البناء |
| `_restore_in_progress` | بوابة أقوى من shutting_down: لو True، أي محاولة `get_connection` ترفع استثناء |
| `_last_cleanup_time` | تاريخ آخر cleanup — يفرض throttle على `_cleanup_dead_connections` كل 60 ثانية |

> **ملاحظة مهمة**: التعليق في `database.py:130` يقول "_ConnectionWrapper supports weakref — dead connections cleaned up automatically" — هذا التعليق **مضلِّل**. الكود فعلياً يستخدم `set` عادي، لا `WeakSet`. الـ `__weakref__` slot موجود في الـ class لكنه غير مُفَعَّل عبر `WeakSet`. الـ cleanup يدوي (انظر `_cleanup_dead_connections`).

---

## 2. كلاس `_ConnectionWrapper` (database.py:50-116)

غلاف رقيق حول `sqlite3.Connection`. سبب وجوده:

> `sqlite3.Connection` لا يدعم `weakref` بشكل مباشر. بإضافة `__weakref__` slot للكلاس، يمكن استخدام WeakSet (نظرياً، رغم أن الكود الحالي لا يستخدم WeakSet فعلاً).

### 2.1 `__slots__` (database.py:80-83)

```python
__slots__ = (
    '_conn', '__weakref__', '_owner_thread', '_owner_thread_obj',
    '_tainted',
)
```

| Slot | المعنى |
|------|--------|
| `_conn` | الـ `sqlite3.Connection` الحقيقية المُغَلَّفة |
| `__weakref__` | يسمح بـ weakref tracking |
| `_owner_thread` | `threading.current_thread().ident` للـ thread الذي أنشأ هذا الاتصال |
| `_owner_thread_obj` | الكائن `Thread` نفسه (يُستخدم بـ `is_alive()` لتجنّب reuse problem للـ idents) |
| `_tainted` | flag يُرفَع لو فشل استعادة PRAGMA حرج بعد `atomic_ddl_transaction` (Issue 004) |

### 2.2 Delegation للـ dunders

```python
def __getattr__(self, name: str):
    return getattr(object.__getattribute__(self, '_conn'), name)

def __setattr__(self, name: str, value) -> None:
    if name in ('_conn', '__weakref__', '_owner_thread',
                '_owner_thread_obj', '_tainted'):
        object.__setattr__(self, name, value)
    else:
        setattr(object.__getattribute__(self, '_conn'), name, value)
```

أي attribute ليس slot يُفَوَّض إلى `_conn`. لكن **dunder methods** (مثل `__enter__`, `__exit__`, `__bool__`, `__hash__`) Python يبحث عنها على الـ type، لا الـ instance — لذا `__getattr__` لا يلتقطها.

الكود يُفَوِّض صراحةً ما يُحتاج فعلاً:

| Dunder | Delegation | السبب |
|--------|-----------|-------|
| `__enter__` | `database.py:101-103` | استخدام `with conn:` كـ context manager |
| `__exit__` | `database.py:105-106` | يُكمل الـ context manager |
| `backup` | `database.py:108-116` | C-level method تتحقق من نوع `self`؛ لو لم نُفوّض صراحةً، الـ wrapper يُمَرَّر ويُكسر |

التعليق في `database.py:60-73` يوضّح: "Other dunder methods (__bool__, __hash__, __repr__, __del__, etc.) are NOT delegated because no code path invokes them."

> **هذا قرار dقيق**: لو احتاج كود مستقبلي مثلاً `bool(conn)` أو `repr(conn)`، سيحصل على سلوك Python الافتراضي للـ wrapper، لا للـ connection — قد يفاجئ المطور.

---

## 3. `get_connection()` (database.py:426-658)

الدالة الأهم في الطبقة. حياة الاتصال + كل الحماية. تُستدعى مئات المرات لكل جلسة.

### 3.1 البوابات قبل أي شيء (lines 444-460)

```python
if _is_shutting_down:
    raise sqlite3.ProgrammingError('Database is shutting down — connection refused')
if _restore_in_progress:
    raise sqlite3.ProgrammingError(
        'Database restore in progress — get_connection refused. ...'
    )
```

| البوابة | السبب |
|---------|-------|
| `_is_shutting_down` | بعد `close_all()`، أي طلب جديد للاتصال يجب أن يرفض — `atexit` ربما لم يُكتمل |
| `_restore_in_progress` | F-005 — `restore_from_backup` تعمل rename/replace على الملف. لو فُتح اتصال أثناء ذلك → file lock يمنع الـ rename → corruption |

### 3.2 Throttled cleanup (lines 461-473)

```python
global _last_cleanup_time
now = time.monotonic()
with _lock:
    _run_cleanup = (now - _last_cleanup_time >= _CLEANUP_INTERVAL_SECONDS)
    if _run_cleanup:
        _last_cleanup_time = now
if _run_cleanup:
    _cleanup_dead_connections()
```

- `_CLEANUP_INTERVAL_SECONDS = 60.0` (D-01 hardening, line 170).
- بدون الـ throttle، كل `get_connection` (200+ مرة في الجلسة) يَفحص كل threads — مكلِف.
- التحديث `_last_cleanup_time = now` يحدث **قبل** الـ cleanup، لمنع double-cleanup عند concurrent calls.

### 3.3 Tainted check (lines 477-498) — Issue 004 FIX (2026-04-18)

```python
if conn is not None and getattr(conn, '_tainted', False):
    logger.warning('get_connection: replacing tainted connection ...')
    conn.close()
    with _lock:
        _all_connections.discard(conn)
    _local.conn = None
    conn = None
```

**سياق Issue 004**: لو `atomic_ddl_transaction` فشل في استعادة `PRAGMA foreign_keys = ON` بعد migration، الاتصال بصرياً سليم (`SELECT 1` يعمل) لكن FK enforcement مُغلَق. ينتج عن ذلك: INSERTs مستقبلية قد تخلق orphan rows صامتة.

الحل: `atomic_ddl_transaction` يُعلّم الاتصال `_tainted=True`، و `get_connection` يستبدله في الاستدعاء التالي.

### 3.4 Generation drift check (lines 500-510) — F-03

```python
if conn is not None and getattr(_local, 'generation', 0) != _db_generation:
    conn.close()
    with _lock:
        _all_connections.discard(conn)
    _local.conn = None
    conn = None
```

**سياق F-03**: لو `reopen()` يُستَدعى (بعد rollback من restore فاشل)، يَزيد `_db_generation`. كل thread يَلزم أن يُلاحظ أن الاتصال المُخزَّن في thread-local "stale" ويعيد البناء.

### 3.5 Health check (lines 512-544) — F-003

```python
if conn is not None:
    try:
        conn.execute('SELECT 1')
        return conn
    except (sqlite3.ProgrammingError, sqlite3.OperationalError) as health_exc:
        logger.warning('Database connection is stale — creating a new one (%s: %s)', ...)
        _local.conn = None
        conn.close()
        with _lock:
            _all_connections.discard(conn)
        conn = None
```

- `SELECT 1` يكشف الاتصالات الميتة.
- F-003: `OperationalError` (database locked, disk I/O hiccup, briefly malformed file) سابقاً كان يُمَرَّر uncaught ويُثبّت الـ connection على handle مكسور للـ thread حتى نهاية حياته. الآن نعالجه مثل ProgrammingError.
- ملاحظة دقيقة: drop `_local.conn` **قبل** `close()` ليمنع re-entrant call (مثلاً `settings_db` lookup في cleanup) من استرجاع الـ dead connection.

### 3.6 Recursive re-check (lines 583-598) — F-03 INVARIANT

بعد الـ health check وقبل بناء اتصال جديد:

```python
_existing = getattr(_local, 'conn', None)
if _existing is not None:
    try:
        _existing.execute('SELECT 1')
        return _existing
    except (sqlite3.ProgrammingError, sqlite3.OperationalError):
        # Recursive-path connection broken — clean up
        _existing.close()
        ...
```

**لماذا مرة ثانية؟** بسبب الـ recursion: `_resolve_connection_timeout` → `settings_db.get_int` → `get_connection` → (recursive call ينشئ connection ويُخزّنه في `_local.conn`) → unwind → نعود للـ outer call → الـ outer call على وشك أن ينشئ connection ثانياً.

الـ re-check يلتقط الـ connection الذي أنشأه الـ recursive path ويستخدمه، فيمنع leak لـ connection ثانٍ.

> التعليق `database.py:570-582` يصف هذا كـ "F-03 INVARIANT" ويحذّر: لو future refactor حرّك الـ assignment `_local.conn = conn` قبل اكتمال PRAGMAs، الـ invariant ينكسر.

### 3.7 إنشاء اتصال جديد (lines 600-657)

```python
if _db_path is None:
    raise sqlite3.ProgrammingError(
        'database.initialize() must be called before get_connection()'
    )
_raw = sqlite3.connect(_db_path, timeout=timeout, check_same_thread=False)
_raw.row_factory = sqlite3.Row
_raw.execute('PRAGMA journal_mode=WAL')
_raw.execute('PRAGMA synchronous=NORMAL')
_raw.execute('PRAGMA foreign_keys=ON')
# WAL config from app_config (M5)
_raw.execute(f'PRAGMA journal_size_limit={_wal_size_cap}')
_raw.execute(f'PRAGMA wal_autocheckpoint={_wal_autocp_pages}')
conn = _ConnectionWrapper(_raw)
conn._owner_thread = threading.current_thread().ident
conn._owner_thread_obj = threading.current_thread()
_local.conn = conn
_local.generation = _db_generation
with _lock:
    _all_connections.add(conn)
```

نقاط مهمة:

| النقطة | التفصيل |
|--------|---------|
| `check_same_thread=False` | DB-09 FIX (2026-04-17). يسمح لـ `close_all` من main thread بإغلاق connections owned من worker threads. آمن لأن الكتابة موَرَّقة على `write_lock`. |
| `row_factory = sqlite3.Row` | يسمح بـ `row['col']` بدلاً من `row[0]` |
| WAL config from app_config | إذا فشل قراءة config، defaults: `_wal_size_cap=67_108_864` (64MB)، `_wal_autocp_pages=200` |
| `_owner_thread_obj` | F-003: ident reuse problem — Python قد يعيد استخدام thread ident بعد moot. الكائن نفسه أكثر موثوقية لـ `is_alive()` |
| الترتيب | الـ assignment لـ `_local.conn` آخر شيء — يضمن الـ F-03 INVARIANT |

---

## 4. `close_all()` (database.py:661-830)

تُسجَّل بـ `atexit.register(close_all)` (line 862)، وتُستدعى أيضاً من `_quit_app` صراحةً.

### 4.1 Idempotency

```python
if _is_shutting_down:
    return  # already called — avoid double checkpoint
_is_shutting_down = True
```

- آمن للنداء عدة مرات.
- لو نُودي مرتين، الثانية = no-op.

### 4.2 إغلاق كل الاتصالات

```python
with _lock:
    for wrapper in list(_all_connections):
        try:
            wrapper.close()
        except sqlite3.ProgrammingError:
            pass  # cross-thread close — connection will be freed by GC
        except Exception as exc:
            logger.warning('close_all: failed to close a connection: %s', exc)
    _all_connections.clear()
```

> **ملاحظة جانبية**: الـ `pass` على `ProgrammingError` يقابل حالة "اتصال أُنشئ في thread آخر و thread main يحاول إغلاقه بـ `check_same_thread=True`" — ولكن DB-09 FIX جعل كل الاتصالات `check_same_thread=False`، فلن يحدث هذا فعلياً. الـ `pass` احتياطي.

### 4.3 WAL Checkpoint TRUNCATE — DB-13 FIX (2026-04-17)

بعد إغلاق كل الـ connections، يتم checkpoint منفصل:

```python
_chk = sqlite3.connect(str(_target_db), timeout=30)
_row = _chk.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchone()
# _row = (busy, pages_log, pages_ckpt)
```

**لماذا منفصل؟** الـ checkpoint TRUNCATE يحتاج صفر readers. لو حاولناه على connection حيّ، الـ TRUNCATE يفشل (busy=1).

**التحقق بعد الـ checkpoint** (lines 744-783):
- `busy != 0` → CRITICAL: process آخر يحمل read lock، WAL لن يَتقلَّص → next launch سيُعيد replay → ربما corruption.
- يَنشُر `DB_HEALTH_DEGRADED` event عبر `event_bus`.
- يَطبع إلى stderr لو الـ event bus غير متاح.

**سياق DB-13 FIX**: قبل هذا الإصلاح، الكود كان يقارن WAL file size بعد الـ checkpoint بحدّ tعسفي (1MB). كانت المقارنة "noisy" — كتابة كبيرة شرعية في الجلسة قد تنتج WAL > 1MB ويُولَّد CRITICAL spurious. الآن نقرأ النتيجة الفعلية لـ PRAGMA.

### 4.4 الحالة الخاصة: `initialize` لم يُستدعَ هذا الـ run

(lines 693-707, F-08)

لو `_db_path is None` (فشل startup مبكّر)، لكن `DB_PATH` موجود على القرص (من جلسة سابقة force-killed)، نُحاول الـ checkpoint على `DB_PATH` لتنظيف WAL متبقّي.

> هذا حماية قبل الـ next launch من replay كبير.

### 4.5 Best-effort: لا يرفع استثناءات

كل الـ exceptions في `close_all` تُلتَقط وتُلَسَّن. الفلسفة: shutdown يجب أن يكتمل بأي ثمن — partial cleanup أفضل من crash أثناء الإغلاق.

---

## 5. `reopen()` (database.py:833-859) — F-012

```python
def reopen() -> None:
    global _is_shutting_down, _db_generation
    _is_shutting_down = False
    _db_generation += 1  # all threads will see stale on next get_connection
    try:
        _local.conn = None
    except Exception:
        pass
```

**السياق**: settings window يقدّم خيار "restore database from backup". هذا يُستَدعَى:
1. `close_all()` لإغلاق كل connections.
2. نسخ الـ backup فوق الملف الحالي.
3. (لو فشل step 2) إعادة الـ rollback إلى الملف القديم.

في حالة الفشل، الـ DB في حالته السابقة، **لكن** `_is_shutting_down=True` مفعَّل من `close_all`. بدون `reopen`، أي `get_connection` لاحق سيرفع `Database is shutting down`. التطبيق "ميت في مكانه".

`reopen()` يُلغِي الـ shutdown flag ويزيد generation (لإجبار كل threads على إعادة بناء connectionها).

**التحذير في الكود**: "Safe to call ONLY after every tracked connection has been closed (which `close_all` already guarantees)".

---

## 6. خلاصة التدفق الزمني

### إقلاع
```
helpers.ensure_dirs()
↓
check_recovery_needed()       ← قبل initialize، DB ربما فارغ
↓
[لو needs_recovery: مستخدم يقرر، إن وافق → restore_from_backup]
↓
initialize()                   ← يضع _db_path + يفحص schema_version + يطبّق migrations
↓
[الآن get_connection() يعمل]
```

### وقت تشغيل
```
أي thread يستدعي get_connection():
  1. shutdown / restore guards
  2. throttled dead-thread cleanup
  3. tainted check
  4. generation drift check
  5. health check (SELECT 1)
  6. recursive re-check
  7. [إن لم يوجد] أنشئ اتصالاً جديداً
```

### إيقاف
```
_quit_app() → close_all()
  1. _is_shutting_down = True
  2. close كل الاتصالات
  3. WAL checkpoint TRUNCATE + verify
  4. log/event على فشل
atexit يستدعي close_all مرة ثانية → no-op (idempotent)
```

### Recovery من فشل restore
```
close_all()
↓
[محاولة restore تفشل]
↓
reopen()                       ← يُلغي _is_shutting_down + يَزيد _db_generation
↓
get_connection()               ← يعمل من جديد
```

---

## 7. ملاحظات تخص هذا التقرير

### 7.1 تعليق مضلِّل (database.py:130)
> "_ConnectionWrapper supports weakref — dead connections cleaned up automatically"

الكود يستخدم `set` عادي، لا WeakSet. الـ cleanup يدوي عبر `_cleanup_dead_connections`. هذا التعليق يحتاج تصحيحاً.

### 7.2 Lazy import خطير (database.py:209-213)
```python
from modules import settings_db
key = 'DB_MAIN_THREAD_TIMEOUT' if is_main else 'DB_BACKGROUND_TIMEOUT'
raw = settings_db.get_int(key, default=default)
```

يُؤسّس دائرة استيراد شرطية بين Engine و Repository. تُحَلّ عبر re-entrancy guard `_local.resolving_timeout`. لكنها تظل **اعتماد عكسي** بين Engine و Repos.

### 7.3 الاعتماد على `app_config` من Engine (database.py:631-637)
```python
from utils import app_config as _ac
_wal_size_cap = int(_ac.get("db_wal_size_limit_bytes", 67_108_864))
_wal_autocp_pages = int(_ac.get("db_wal_autocheckpoint_pages", 200))
```

كل اتصال جديد يقرأ من `app_config`. هذا اعتماد من Engine إلى Configuration & Identity — كسر معماري معكوس بسيط.

---

## 8. خلاصة هذا التقرير

- `_ConnectionWrapper` يَلفّ `sqlite3.Connection` لإضافة weakref support + tainted flag + thread tracking.
- `get_connection` تَمرّ بـ 7 بوابات/فحوصات قبل أن تُعيد اتصالاً.
- 4 إصلاحات تاريخية مهمّة موثَّقة (F-03, F-005, DB-09, DB-13, Issue 004).
- `close_all` فيها الكثير من البراغماتية: idempotent + best-effort + post-checkpoint verification.
- `reopen` نقطة نادرة الاستخدام لكن حرجة لـ rollback من restore فاشل.
- اعتمادان معكوسان من Engine: على `settings_db.get_int` (محلول بـ guard) وعلى `app_config.get` (غير محلول).
