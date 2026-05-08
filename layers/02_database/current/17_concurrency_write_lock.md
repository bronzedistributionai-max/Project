# 17 — Concurrency: write_lock + Lock Ordering

> **النطاق**: الـ Concurrency primitive المركَّزي الذي يُسلسل كل الـ writes في النظام.
> **الملف**: `utils/write_lock.py` — 384 سطر.
> **يُستَخدَم من**: كل repository، كل service، كل RPC handler يَكتب على DB.

---

## 1. الـ Single Shared Lock (A.1, A.4, F-9)

```python
write_lock: _TrackedLock = track('write_lock', reentrant=True)
```

- **module-level singleton**.
- `RLock` (reentrant) — نفس الـ thread يُمكنه أخذه عدة مرات بدون deadlock.
- يُستَورَد من `from utils.write_lock import write_lock`.

### 1.1 الـ contract

> "Both the FastAPI RPC dispatcher AND the scheduler import this same module-level `write_lock` object so that all SQLite writes are serialized through exactly one critical section. This is the foundation of the one-process architecture: it makes the cross-process write trap impossible."

كل write على DB يَجب أن يَأخذ هذا الـ lock. لا exceptions.

---

## 2. الـ Lock Ordering Contract (F-6 — Binding)

```
write_lock 
  → cases_db._cycle_lock 
  → cases_db._cache_lock
  → history_db._failure_lock 
  → app_state._lock
  → database._lock
```

> "No code path may acquire these locks in inverse order."

### 2.1 السبب
كل lock في الـ chain يَأخذه code paths متعددة. لو path A يَأخذ X ثم Y، و path B يَأخذ Y ثم X → deadlock.

ترتيب canonical يَمنع كل deadlocks.

### 2.2 Subsystem-Local Lock Orders

```python
_ISOLATED_SUBSYSTEMS: dict[str, frozenset[str]] = {
    'rpc_app._persist_lock': frozenset({
        'rpc_app._changes_lock', 'rpc_app._changes_cv',
    }),
}
```

- `rpc_app._persist_lock` و `rpc_app._changes_cv` لـ change-log critical section.
- isolated — لا تَتداخل مع الـ canonical chain.
- ordering داخلي: `_persist_lock → _changes_cv`.
- **لا يجوز** أخذ `_persist_lock` أثناء حمل أي canonical lock.

---

## 3. `_TrackedLock` Class (line 179)

Wrapper حول `threading.RLock` يَفرض الـ contract في debug mode.

```python
class _TrackedLock:
    __slots__ = ('_name', '_inner')
    
    def __init__(self, name, *, reentrant=True):
        self._name = name
        self._inner = threading.RLock() if reentrant else threading.Lock()
    
    def acquire(self, blocking=True, timeout=-1):
        if _DEBUG_LOCKS:
            _validate_acquire(self._name)  # ← يَرفع AssertionError على violation
        ok = self._inner.acquire(blocking, timeout)
        if _DEBUG_LOCKS and ok:
            counts = _held_counts()
            counts[self._name] = counts.get(self._name, 0) + 1
        return ok
    
    def release(self):
        if _DEBUG_LOCKS:
            counts = _held_counts()
            counts[self._name] -= 1
            if counts[self._name] <= 0:
                del counts[self._name]
        self._inner.release()
```

### 3.1 الـ Production cost
صفر تقريباً — `_DEBUG_LOCKS` bool check واحد. لا dict lookups، لا per-thread storage.

### 3.2 Debug mode
`TRADEM_DEBUG_LOCKS=1` (مَعَيَّن من `conftest.py` لكل pytest run). الـ tracker:
- يَتعقَّب الـ held locks per thread.
- يَرفض acquisitions تَخالف الـ canonical order.
- يَرفض isolated locks مع غير-allowed-partners.

### 3.3 `_is_owned()` للـ threading.Condition
يُمَرَّر إلى الـ inner lock — يَدعم `wait()`.

---

## 4. ثلاث طرق للـ Acquisition

### 4.1 `with write_lock:` (نمط أساسي)

```python
with write_lock:
    conn.execute('UPDATE ...')
    conn.commit()
```

أبسط. ينتظر بدون timeout (للأبد إن لزم).

### 4.2 `acquire(timeout=N)` (raises) — F-11

```python
from utils.write_lock import acquire, WriteLockTimeout

try:
    with acquire(timeout=5.0):
        # ... write ...
except WriteLockTimeout:
    # handle
```

- F-10 fix: الـ acquire داخل الـ try → KeyboardInterrupt آمن.
- F-11 fix: timeout يَرفع `WriteLockTimeout` (subclass of `TimeoutError`).
- **الـ yielded value هو None** (ليس bool — تنبَّه!).

### 4.3 `try_acquire(timeout=N)` (returns bool) — F-11 companion

```python
from utils.write_lock import try_acquire

with try_acquire(timeout=5.0) as got:
    if not got:
        logger.warning('lock busy — skipping')
        return
    # ... write ...
```

opt-in boolean. أكثر أماناً من القديم (`write_lock.acquire(timeout=N)` returns bool).

### 4.4 ⚠️ F-11 PATCH WARNING

التعليق `write_lock.py:266-284`:

> "After the F-10/F-11 fixes the module exposes THREE acquisition paths with DIFFERENT failure semantics. Footgun for new callers:
>
>   acquire(timeout=N)            → RAISES WriteLockTimeout on timeout.
>   try_acquire(timeout=N)        → YIELDS False on timeout (boolean).
>   write_lock.acquire(timeout=N) → RETURNS False on timeout (legacy).
>
> The 4 known direct callers (server/launcher.py:686, server/rpc_app.py ×2, modules/history_db.py:622) all check the boolean correctly. New code MUST prefer `acquire` (raising) or `try_acquire` (boolean, explicit). NEVER add a new `write_lock.acquire(timeout=...)` direct call without auditing the contract — the silent-False footgun is exactly what F-11 was meant to close."

### 4.5 CI gate suggestion

```bash
grep -rn 'write_lock\.acquire(timeout' Trademark/ \
     | grep -v -E 'launcher\.py:686|rpc_app\.py:179[05]|history_db\.py:622'
# أي output → reject الـ PR
```

---

## 5. `with_write_lock` Decorator (line 378)

```python
@with_write_lock
def some_writer_function():
    # ... auto-wrapped في with write_lock: ...
```

Convenient لو كامل الدالة critical section.

---

## 6. الـ `track()` Factory (line 242)

```python
def track(name: str, *, reentrant: bool = True) -> _TrackedLock:
    return _TrackedLock(name, reentrant=reentrant)
```

استخدام: subsystem-local locks تَفعل nfس debug-mode validation.

```python
# server/rpc_app.py
from utils.write_lock import track
_persist_lock = track('rpc_app._persist_lock', reentrant=False)
```

> **التحذير**: الـ `name` يَجب أن يَكون في `_CHAIN_ORDER` أو `_ISOLATED_SUBSYSTEMS`. اسم خاطئ يَمر صامتاً (intentional).

---

## 7. `WriteLockTimeout` Exception (line 290) — F-11

```python
class WriteLockTimeout(TimeoutError):
    """Raised by acquire(timeout=...) when the lock could not be obtained."""
```

- subclass من `TimeoutError` → generic handlers تَلتقطه.
- يَفرض على الـ caller التعامل مع timeout صراحة.

---

## 8. الـ Validate Acquire Logic (line 127)

3 cases:

### Case A — acquiring an isolated lock
لو الـ thread يَحمل أي lock آخر **ليس** في الـ allowed-partners → AssertionError.

### Case B — holding an isolated lock
لو الـ thread يَحمل isolated lock، يَستطيع فقط أخذ الـ allowed-partners → غيره AssertionError.

### Case C — both in canonical chain
الـ index الجديد يَجب أن يَكون **أعلى أو يساوي** كل held indices → غيره inversion AssertionError.

---

## 9. ما يُحَلّ هذا الـ design

### 9.1 Cross-process write trap (مستحيل)
لأن كل writes تَمر بـ single in-process lock، لا اثنين كاتبَين متزامنَين على DB.

### 9.2 Lock ordering deadlocks
الـ contract canonical + tracker = صفر ordering bugs مرَّت إلى production.

### 9.3 Test confidence
كل pytest run يَفعَل الـ tracker → ordering bugs تُكتَشَف فوراً.

---

## 10. الـ Production cost

- معدوم تقريباً.
- bool check واحد per acquire.
- الـ tracker code يَجلس في memory لكن لا يَنفَّذ.

---

## 11. ملاحظات على التصميم

### 11.1 single global lock = bottleneck
نظام كاتب واحد على مستوى العملية. لا concurrent writes حتى لو كانت على tables مختلفة. ثمن واضح للـ correctness.

### 11.2 RLock للـ re-entrancy
RLock أكثر مرونة من Lock — caller يَستطيع نداء دالة كاتبة أخرى من داخل critical section بدون deadlock.

### 11.3 الـ tracker = excellent investment
الـ debug-mode tracker كَلَفَ ~100 سطر من الكود لكنه يَمنع class كامل من bugs (lock ordering inversions).

### 11.4 3 acquisition paths = footgun
الـ inconsistency بين الـ 3 paths سَبب حقيقي للأخطاء. F-11 documentation حاولت تَخفيف هذا بـ CI gate.

### 11.5 الـ lock ordering يَمتد عبر طبقات
- write_lock في طبقة Concurrency.
- cycle_lock، cache_lock في Repository (cases_db).
- failure_lock في Repository (history_db).
- app_state._lock في Cross-cutting.
- database._lock في Engine.

> هذا يَدلّ على أن الـ "Database layer" متشابكة مع Cross-cutting infrastructure (write_lock + app_state) عبر الـ lock chain.

---

## 12. الخلاصة

- 384 سطر.
- single global RLock (`write_lock`) يُسلسل كل الـ writes.
- Lock ordering chain canonical + isolated subsystems documented.
- `_TrackedLock` wrapper يَفرض الـ contract في debug mode (zero prod cost).
- 3 acquisition paths مع footgun موثق (F-11).
- F-10 + F-11 fixes جوهرية للـ structural safety.
- `WriteLockTimeout` exception للـ explicit timeout handling.
- يُستَخدَم في كل repository، service، RPC handler.
- Single-writer design = bottleneck لكنه foundation للـ one-process architecture.
