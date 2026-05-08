# 03 — Engine: Threading Model

> **النطاق**: كيف يُدير المحرّك التوازي بين الـ threads؟ كيف تُنظَّف الاتصالات الميتة؟ ما الـ contract مع uvicorn worker threads؟
> **الملف**: `modules/database.py`.
> **الدوال**: `_cleanup_dead_connections`, owner-thread tagging in `get_connection`.

---

## 1. النموذج الأساسي

### 1.1 Per-thread connection (Thread-Local Storage)

كل thread يحصل على اتصاله الخاص.

```python
_local = threading.local()             # database.py:118
# ...
conn = getattr(_local, 'conn', None)   # في get_connection
```

التداعيات:
- لا يحدث race condition على cursor أو على استعلام داخل خيط واحد.
- اتصالات متعددة على نفس الـ DB في وقت واحد (one per thread) — SQLite يدعم هذا تحت WAL.
- لو thread يموت وthread آخر يبدأ، قد لا يحصلان على نفس الـ connection.

### 1.2 Tracking عبر `_all_connections: set` (line 119)

```python
_all_connections: set = set()
```

هدفها: عند `close_all()`، نريد إغلاق **كل** الاتصالات حتى لو بعضها خاص بـ threads أخرى.

> **ملاحظة دقيقة**: نوعها `set` عادية، **ليست** `WeakSet`. التعليق في `database.py:130` يقول "dead connections cleaned up automatically" — هذا التعليق **مضلِّل**. الـ cleanup يدوي عبر `_cleanup_dead_connections`.

### 1.3 الحماية بـ `_lock = threading.Lock()` (line 131)

كل وصول لـ `_all_connections` و `_last_cleanup_time` يجب أن يكون داخل `with _lock:`. السبب: عمليات `add` / `discard` على `set` ليست atomic عبر الـ threads بشكل مضمون (CPython GIL يضمن atomicity لبعضها لكن ليس كلها).

---

## 2. Owner-Thread Tagging

عند إنشاء اتصال جديد:

```python
# database.py:647-651
conn._owner_thread = threading.current_thread().ident
conn._owner_thread_obj = threading.current_thread()
```

| الحقل | المعنى |
|------|--------|
| `_owner_thread` | `int` — ident الخيط الذي أنشأ الاتصال |
| `_owner_thread_obj` | `Thread` — الكائن نفسه |

**سبب وجود الاثنين** (F-003 fix):

> ident الخيوط في Python يمكن أن **يُعاد استخدامه** بعد موت الخيط. لو ثبتنا فقط على `_owner_thread = ident`، قد نلتقط ident جديد لـ thread حيّ ونحسبه مساوياً لـ ident خيط ميت — فلا نُنَظّف اتصاله.
>
> الحل: نخزّن الكائن `Thread` نفسه ونستدعي `is_alive()` عليه — موثوق 100%.

`_owner_thread` يبقى للـ **backward compatibility** فقط (legacy fallback في `_cleanup_dead_connections`).

---

## 3. `_cleanup_dead_connections()` (database.py:385-423)

```python
def _cleanup_dead_connections() -> None:
    with _lock:
        dead = []
        for c in _all_connections:
            owner = getattr(c, '_owner_thread_obj', None)
            if owner is not None and not owner.is_alive():
                dead.append(c)
            elif owner is None:
                # Legacy connection — fall back to ident check
                alive_idents = {t.ident for t in threading.enumerate()}
                if getattr(c, '_owner_thread', None) not in alive_idents:
                    dead.append(c)
        for c in dead:
            try:
                c.close()
            except Exception:
                logger.debug('_cleanup_dead_connections: close failed', exc_info=True)
            _all_connections.discard(c)
        count = len(_all_connections)
    if count > 0:
        logger.debug('_cleanup_dead_connections: %d active connection(s) tracked', count)
```

### 3.1 المنطق

1. مرور على كل اتصال في `_all_connections`.
2. لكل واحد:
   - **Path الأساسي**: إذا له `_owner_thread_obj`، فحص `is_alive()`. لو False → ميت.
   - **Path الـ legacy**: إذا ليس له `_owner_thread_obj` (اتصالات قديمة قبل F-003 fix؟ غير واضح)، نقارن `_owner_thread` ident مع `threading.enumerate()`.
3. إغلاق الاتصالات الميتة وإزالتها من `_all_connections`.

### 3.2 لماذا throttled كل 60 ثانية؟

التعليق في `database.py:165-170`:

> "_cleanup_dead_connections() scans all active threads and compares them to _all_connections. Running it on every get_connection() call (200+ times per session) is wasteful since dead connections in this app are extremely rare (only when APScheduler recreates its thread). Running every _CLEANUP_INTERVAL_SECONDS is sufficient and efficient."

`_CLEANUP_INTERVAL_SECONDS = 60.0` (line 170, D-01 hardening).

### 3.3 D-01 Hardening

التعليق يشير إلى "D-01 hardening". يبدو هذا قرار design سابق (لم يُعرَف رقمه بدقة من الكود وحده) لتقليل التكلفة من O(عدد threads × عدد connections) لكل `get_connection` إلى O(...) كل 60 ثانية فقط.

---

## 4. Re-entrancy Guard (`_local.resolving_timeout`)

`_local` لا تحمل فقط `_local.conn`، بل أيضاً flag للـ re-entrancy:

```python
# database.py:202-217
if getattr(_local, 'resolving_timeout', False):
    return default
_local.resolving_timeout = True
try:
    from modules import settings_db
    key = ...
    raw = settings_db.get_int(key, default=default)
    value = int(raw)
except Exception:
    return default
finally:
    _local.resolving_timeout = False
```

### المشكلة المُحَلَّة (F-001)

الـ chain:
```
get_connection() 
  → _resolve_connection_timeout(is_main)
    → settings_db.get_int(key, default=default)
      → settings_db.get(key, default=default)
        → get_connection()              ← recursion
          → _resolve_connection_timeout
            → settings_db.get_int
              → ... → RecursionError
```

في **أول** `get_connection()` لأي thread، `_local.conn` يكون None، ولا يوجد short-circuit في الـ outer call. لذا الـ recursion ينشأ ويستهلك stack حتى `RecursionError`.

**الأسوأ**: في كل unwinding frame، `sqlite3.connect` ربما يكون أُنجز بالفعل، فينتج عنه ~1000 connection مسرَّبة قبل أن تَنفجر الـ recursion.

### الحل

`_local.resolving_timeout` flag:
- لو True (داخل recursion) → ارجع الـ default فوراً، لا تستدعِ `settings_db`.
- يَنكسر الـ cycle.
- التكلفة: في أول call لكل thread، الـ timeout يكون default (15 ثانية main / 30 ثانية bg)، حتى لو settings تقول قيمة مختلفة. الـ second call فصاعداً يقرأ القيمة الفعلية.

---

## 5. الـ Contract مع uvicorn worker threads

التعليق في `database.py:12-19`:

> "R3-7: uvicorn worker-thread compatibility.
>     Each FastAPI request runs in a worker thread from the anyio thread pool.
>     The thread-local pattern here creates a fresh connection per worker thread on first call (database.py:get_connection),
>     and `_cleanup_dead_connections` sweeps closed-thread connections every ~60 seconds — matching uvicorn's thread recycling cadence.
>     This contract is verified by tests/test_rpc_thread_lifecycle.py and tests/test_rpc_dispatch.py."

### الترتيب

1. uvicorn يستقبل request HTTP.
2. anyio يَخصّص worker thread من pool.
3. الـ request handler يستدعي `get_connection()` → connection جديد لهذا الـ worker thread.
4. الـ handler يكمل الـ request → الـ thread يعود إلى pool.
5. لو anyio يُدمّر الـ thread (recycle)، الـ connection يبقى في `_all_connections` حتى الـ next cleanup.
6. `_cleanup_dead_connections` بعد 60 ثانية يكتشف أن الـ thread ميت → يُغلق الـ connection.

### نقطة دقيقة: تكلفة الـ recycle

لو uvicorn يَستخدم thread pool ثابت (default 40 thread)، الاتصالات تُعاد استخدامها. لو الـ pool يُعاد بناؤه، تنشأ connections جديدة.

`workers=1` في `server/launcher.py` يعني عملية uvicorn واحدة. لكن داخل العملية، threads متعددة.

---

## 6. تحليل المشاكل المحتملة (مبني على الكود، لا تخمين)

### 6.1 Thread leakage عند shutdown غير منتظم

لو app يموت بـ `os._exit(0)` (مثلاً في `restart_app`)، `atexit` لا يَفِر، `close_all` لا يُستَدعى، الـ connections تبقى في memory حتى الـ OS يُحرّرها. غير ضارّ لأن العملية تموت.

### 6.2 Race بين `get_connection` و `close_all`

سيناريو:
1. Thread A في منتصف `get_connection`، أنشأ `_raw` لكن لم يضِفه بعد إلى `_all_connections`.
2. Thread B (main) يستدعي `close_all`، يَفحص `_all_connections`، لا يجد A's connection.
3. A يُكمل: `_all_connections.add(conn)` — لكن `_is_shutting_down` الآن True.
4. A يحاول استخدام الـ connection لاحقاً، يَجد `_is_shutting_down`، يَرفع.

في الحقيقة، A أصلاً تَجاوز الـ shutdown check في بداية `get_connection`. سيستخدم الـ connection. لكنه لن يُغلَق بـ `close_all` (فات الأوان). سيُغلَق فقط بـ `atexit` أو `_cleanup_dead_connections`.

**هل ضارّ؟** ربما — لو الـ thread يكتب على DB بعد `close_all` checkpoint، الكتابة تذهب إلى WAL لكن تُترَك للـ next launch. غير مذكور في الكود كمشكلة معروفة.

### 6.3 Cleanup throttle يفوّت dead threads قصيرة العمر

لو الـ scheduler ينشئ thread، يستخدمه لـ 5 ثوانٍ، يموت — الـ connection يبقى في `_all_connections` لـ ~55 ثانية أخرى. low impact لأن الـ connection مُغلَق فعلياً (الـ thread ميت)، الـ memory waste طفيف.

---

## 7. ملاحظات على التصميم

### 7.1 لماذا `set` بدلاً من `WeakSet`?

`WeakSet` كان سيُحرّر الاتصالات تلقائياً عند موت الخيط، لكن:
- الـ Connection حيّ في الـ thread-local، فلن يُحَرَّر حتى يموت الـ thread.
- بعد موت الخيط، الـ thread-local يَختفي، ولكن الـ Connection لا يزال محل reference من `_all_connections`.

لو كان `WeakSet`، الـ Connection كان سيُحَرَّر فوراً، لكن:
- لا يُغلَق فعلياً (`__del__` غير مُفَوَّض).
- WAL/SHM file handles قد لا تُحَرَّر بنظافة.

الـ `set` العادي + cleanup يدوي يُتيح نقطة تحكّم صريحة لإغلاق الـ connection.

### 7.2 تعقيد الـ recursion guard

الـ chain `get_connection → _resolve_connection_timeout → settings_db.get → get_connection` معقّد. حلّه بـ flag thread-local نظيف لكنه يخفي اعتماد دائري بين Engine و Repository.

### 7.3 شذوذ في "owner_thread" بدون "_obj"

التعليق في `_cleanup_dead_connections` يشير إلى "Legacy connection without `_owner_thread_obj`". لكن الكود الحالي **دائماً** يضع `_owner_thread_obj`. الـ branch الـ legacy تبدو dead code (إلا لو هناك مسار لا يعرفه التحليل).

---

## 8. الخلاصة

- Threading model = thread-local connection per thread + central `set` لتتبّعها.
- `_cleanup_dead_connections` يُنَظّف كل 60 ثانية (throttled).
- Owner-thread tagging مزدوج (ident + obj) لتجنّب ident reuse.
- Re-entrancy guard على `_local.resolving_timeout` لمنع recursion في `get_connection`.
- `check_same_thread=False` يسمح لـ main thread بإغلاق connections owned من workers.
- الـ contract مع uvicorn workers موثّق ومُختَبَر.
- نقطتا تعقيد: التعليق المضلِّل عن WeakSet، والـ legacy fallback غير الواضح المصدر.
