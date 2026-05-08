# 05 — Dead-Letter Management

## 1. الغرض

تَفصيل الـ dead-letter mechanism في `modules/logic.py`: in-memory + persisted، LGC-01، CLI-06، Batch 07 / Snake.md 6.6، F-01.

## 2. الفكرة الأساسية

case تَفشل في mark/unmark/queue path → تُسَجَّل في dead-letter set. cycle التالي يُعيد المحاولة قبل الـ main loop.

> **F-01 / G-1**: holds case IDs that DB believes were notified (notified_today=1) but the user never actually saw because both queue.put_nowait AND the rollback unmark_notified_batch raised. Without retry these cases would be silently lost until midnight reset.

## 3. السلوكيات الموجودة

### 3.1 Two-tier persistence

```
in-memory: _dead_letter: set[int]   ← fast path
DB table: notification_dead_letter   ← survives restart (v22 schema)
```

### 3.2 Module state

```python
_dead_letter: set[int] = set()
_dead_letter_lock = threading.Lock()                  # in-memory protection
_dead_letter_persist_lock = threading.Lock()          # LGC-01: DB-side serialize
_DEAD_LETTER_MAX = DEAD_LETTER_MAX                    # from setting_keys (LO-1)
_dead_letter_hydrated: bool = False                   # one-shot hydrate latch
```

### 3.3 Operations

#### `_dead_letter_add(case_ids)` (HI-3)

```python
incoming = list(case_ids)
with _dead_letter_lock:
    remaining = _DEAD_LETTER_MAX - len(_dead_letter)
    if remaining <= 0:
        log error "set is full" — drop all
        return
    if len(incoming) > remaining:
        log error "near capacity — keeping K/N، dropping M"
        incoming = incoming[:remaining]
    _dead_letter.update(incoming)
# Persist OUTSIDE lock (DB write serialized by persist_lock)
_dead_letter_persist_add(incoming)
```

> **HI-3**: Pre-fix dropped الـ entire incoming batch لو near capacity. Post-fix: insert as many as fit، log overflow only.

#### `_dead_letter_drain() → set` (CLI-06)

```python
with _dead_letter_lock:
    ids = set(_dead_letter)
    _dead_letter.clear()
return ids
```

> **CLI-06**: drain in-memory ONLY. **DO NOT clear persisted copy here** — caller responsible to call `_dead_letter_persist_remove(confirmed_ids)` ONLY after delivery succeeds.

#### `_dead_letter_persist_add(case_ids)` (LGC-01)

```python
with _dead_letter_persist_lock:
    try:
        conn.executemany(
            'INSERT OR IGNORE INTO notification_dead_letter (case_id) VALUES (?)',
            [(int(cid),) for cid in case_ids]
        )
        conn.commit()
    except Exception:
        log debug, swallow
```

silent on failure — DB hiccup must not abort cycle.

#### `_dead_letter_persist_remove(case_ids)` (CLI-06)

```python
with _dead_letter_persist_lock:
    chunked DELETE WHERE case_id IN (?,?,...)
```

remove **only** delivered ids. preserve un-delivered.

#### `_dead_letter_persist_clear()`

`DELETE FROM notification_dead_letter`. used by `reset_dead_letter` (midnight).

#### `_dead_letter_hydrate_from_db()` (Batch 07 / Snake.md 6.6)

```python
if _dead_letter_hydrated:
    return  # idempotent
_dead_letter_hydrated = True

rows = conn.execute('SELECT case_id FROM notification_dead_letter ORDER BY added_at').fetchall()
ids = [int(r[0]) for r in rows]
remaining = _DEAD_LETTER_MAX - len(_dead_letter)
_dead_letter.update(ids[:remaining])  # bounded
```

نُودِيَ once في `subscribe_cache_refresh`.

#### `reset_dead_letter()`

```python
with _dead_letter_lock:
    _dead_letter.clear()
_dead_letter_persist_clear()
```

نُودِيَ من `cases_db.atomic_reset_notified` (midnight) بعد commit.

## 4. القواعد والضمانات

### 4.1 In-memory lock + persist lock (LGC-01)
- in-memory protected by `_dead_letter_lock`.
- DB write serialized by `_dead_letter_persist_lock`.
- separated to avoid widening in-memory critical section with disk I/O.

### 4.2 Bounded set (`_DEAD_LETTER_MAX`)
prevents unbounded growth. centralized in `setting_keys.DEAD_LETTER_MAX` (LO-1).

### 4.3 Survives process restart (Batch 07 / Snake.md 6.6)
v22 schema. hydrate on startup.

### 4.4 CLI-06 invariant: persist not cleared until delivery confirmed
**Pre-fix**: drain cleared both in-memory + DB. لو delivery فشلت بعد ذلك (mark_notified_batch raised، process killed)، الـ retry queue lost forever.

**Post-fix**: drain ONLY in-memory. caller responsible للـ `_dead_letter_persist_remove(confirmed)` AFTER commit.

### 4.5 LGC-01 persist serialization
**Pre-fix**: 2 threads doing `_dead_letter_persist_add` could interleave INSERTs against same connection. concurrency artifacts.

**Post-fix**: single mutex around entire DB write+commit.

### 4.6 HI-3 partial-fill على capacity
**Pre-fix**: full batch dropped لو near capacity → defeats dead-letter في exactly the situation it's designed for.

**Post-fix**: fill remaining capacity، log overflow only.

### 4.7 Idempotent hydrate
`_dead_letter_hydrated` latch. Safe to call multiple times.

### 4.8 Persist failures don't abort
all `_dead_letter_persist_*` swallow exceptions. logged at debug. in-memory remains authoritative.

### 4.9 Re-delivery before main loop (in `_run_cycle_locked`)
dead-letter cases prepended to candidates. `added_ids` set prevents double-add.

## 5. الحالات الخاصة والـ edge cases

### 5.1 Process crash between drain + delivery
- in-memory dead-letter wiped (drain ran).
- DB table untouched (CLI-06).
- next launch: hydrate restores DB → in-memory.
- next cycle: re-delivery attempted.
- ✅ no loss.

### 5.2 Process crash between delivery + persist_remove
- mark_notified_batch committed.
- queue.put succeeded.
- persist_remove pending.
- next launch: hydrate restores ids.
- next cycle: re-delivery attempts mark_notified_batch.
- mark_notified_batch raises (notified_today already 1).
- cycle aborts، dead-letter restored.
- harmless — eventually persist_remove runs successfully.
- ✅ no double notification. ⚠️ transient cycle abort.

### 5.3 Set full (1000 ids)
- INFO/ERROR log.
- new dead-letter ids dropped silently.
- existing ids retried.
- midnight reset clears all.

### 5.4 dead-letter id whose case deleted
- next cycle: `cases_by_id.get(cid) is None` → skip.
- dead_ids_snapshot drained but no candidate added.
- L-3 + F-006: re-add only qualifying ids → deleted ids dropped from snapshot.

### 5.5 dead-letter id whose case status changed to is_monitored=0
- L-3 + F-006: re-apply filters → drop from dead-letter.
- "no longer qualifies" log.

### 5.6 Hydrate exceeds capacity
- bounded by `remaining = _DEAD_LETTER_MAX - len(_dead_letter)`.
- excess from DB ignored (next hydrate after process restart).

### 5.7 Two cycles overlapping (impossible in practice)
write_lock serializes. lock ordering invariant.

### 5.8 atomic_reset_notified runs while drain mid-flight
- write_lock outermost — cycle holds it.
- atomic_reset_notified can't acquire until cycle releases.
- correct ordering enforced.

### 5.9 Hook keys filter doesn't include dead-letter
dead-letter set lifecycle isn't tied to settings changes. only midnight reset clears (atomic_reset_notified) + retries each cycle.

## 6. المشاكل أو التعقيدات

### 6.1 Two-tier persistence = race-prone
in-memory + DB. coordination via 2 separate locks. bug-prone if invariant violated.

### 6.2 Persistence "best-effort" hides bugs
all `_dead_letter_persist_*` log at debug on failure. لو DB consistently broken، dead-letter لا يَنجو الـ restart بصمت.

### 6.3 Hydrate is one-shot only
لو DB writes happen DURING runtime (other processes editing DB)، hydrate لا يُعَيَّد. acceptable لأن single-process model.

### 6.4 LGC-01 + lock ordering
`_dead_letter_persist_lock` خارج canonical lock chain. لكن documented "isolated from canonical". لا overlap.

### 6.5 Dead-letter لا يُسَجَّل إلا في cycle path
لو queue.put fails outside cycle (rare)، dead-letter unused.

### 6.6 No expiration on dead-letter ids
ids stay until midnight reset أو drain. لو case deleted، id يَبقى في DB لـ ~24 hours.

### 6.7 No metrics on dead-letter health
لا hit rate، saturation، delivery success rate. observability gap.

## 7. الكسور الحدودية

- `from modules import database` (للـ persist) — Domain ← Engine.
- `notification_dead_letter` table في DB schema (v22) — Domain owns table directly.
- `cases_db.atomic_reset_notified` calls `reset_dead_letter` — bidirectional coupling.

## 8. الدليل المختصر

- الملف: `modules/logic.py` lines 83-293.
- Module state: `_dead_letter`، `_dead_letter_lock`، `_dead_letter_persist_lock`، `_dead_letter_hydrated`.
- Functions: `_dead_letter_add`، `_dead_letter_drain`، `_dead_letter_persist_add`/`clear`/`remove`، `_dead_letter_hydrate_from_db`، `reset_dead_letter`.
- Schema: `notification_dead_letter` (v22): `(case_id INTEGER PRIMARY KEY, added_at DATETIME DEFAULT CURRENT_TIMESTAMP)` + `idx_dead_letter_added_at`.
- Markers: F-01، G-1، LGC-01، CLI-06، HI-3، LO-1، Batch 07 / Snake.md 6.6.

## 9. ملاحظات للمستقبل

### 9.1 ما يَجب نقله (الضمان)
- **Persistent retry queue** (لا in-memory only).
- **In-memory cache + persist serialized** للـ fast path performance.
- **Drain not equal to clear-persist** (CLI-06 invariant).
- **Best-effort persist** (cycle لا تَفشل بسبب persist).
- **Bounded set** (capacity protection).
- **Partial fill on near-capacity** (HI-3).
- **Idempotent hydrate** على startup.
- **Reset on midnight** (synchronized مع notification reset).
- **Re-delivery before main loop** (priority queue semantics).
- **Reapply filters on retry** (L-3 + F-006).

### 9.2 ما لا يَجب نسخه
- two-tier in-memory + DB ad-hoc — قد يَكون proper queue (Redis، RabbitMQ، DB-as-queue).
- 2 separate locks — coordination overhead.
- silent persist failures — قد يَكون observability stream.
- midnight reset coupling — قد يَكون TTL-based.

### 9.3 الـ open questions
- TTL على dead-letter ids بدلاً من midnight reset؟
- exponential back-off (current = retry every cycle)؟
- max retries (current = unlimited until reset)؟
- distributed dead-letter (multi-server)؟
- monitoring/alerting on saturation؟
- per-failure-reason categorization (queue full vs DB failure vs other)؟
