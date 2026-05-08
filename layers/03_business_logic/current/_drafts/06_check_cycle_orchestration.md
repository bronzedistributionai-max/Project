# 06 — Check Cycle Orchestration

## 1. الغرض

`run_check_cycle` و `_run_cycle_locked` — orchestrator أكبر sub-system في `logic.py`. يُجَمَّع: data fetching، filtering، decision، DB writes، queue delivery، dead-letter retry، rollback. core contract: **DB first ← Queue second**.

## 2. الفكرة الأساسية

scheduler يُنادي `run_check_cycle` كل N دقائق. cycle يَجب أن:
- يَكون atomic (لا partial failures).
- يَلتزم بـ canonical lock order.
- يَتعامل مع data race (case deleted mid-cycle، threshold change mid-cycle).
- يَدعم repeat_mode (وضع يُكرر notifications يومياً بدون mark).
- يُعالج queue.full بـ rollback.
- يَستفيد من dead-letter retry.

## 3. السلوكيات الموجودة

### 3.1 Entry: `run_check_cycle`

```python
def run_check_cycle(notification_queue, *, cases_fetcher=None, thresholds_fetcher=None):
    logger.info('starting check cycle')
    get_cases_to_notify(...)
    logger.info('check cycle finished')
```

simple wrapper مع logging. injection points للـ tests.

### 3.2 Public: `get_cases_to_notify`

```python
def get_cases_to_notify(notification_queue, *, cases_fetcher=None, thresholds_fetcher=None):
    _fetch_cases = cases_fetcher or cases_db.get_all_with_status
    _fetch_thresholds = thresholds_fetcher or _get_thresholds
    
    # F-001: lock ordering — write_lock OUTSIDE cycle_lock
    with write_lock:
        with cases_db.acquire_cycle_lock():
            _run_cycle_locked(notification_queue, _fetch_cases, _fetch_thresholds)
```

### 3.3 F-001 — Lock Ordering Critical

> "Lock-ordering contract from utils/write_lock.py is: write_lock → cases_db._cycle_lock → ..."
>
> "The previous ordering (cycle_lock outside، write_lock inside) was the inverse and could deadlock against main._daily_reset which already holds write_lock then enters atomic_reset_notified (which itself acquires cycle_lock)."

post-fix: write_lock يُؤخَذ خارج. cycle_lock داخل. internal mark/unmark calls don't re-acquire (RLock semantics).

### 3.4 _run_cycle_locked — Body

5 phases:

#### Phase A: Snapshot date + fetch
```
cycle_date = date.today().isoformat()  # F-03
cases = _fetch_cases()
thresholds = _fetch_thresholds()
```

DatabaseError → log + return (لا propagation للـ scheduler — CR-05).

#### Phase B: Drain dead-letter snapshot
```
dead_ids_snapshot = _dead_letter_drain()
added_ids = set()
if dead_ids_snapshot:
    cases_by_id = {c['id']: c for c in cases if c.get('id') in dead_ids_snapshot}
    for cid in dead_ids_snapshot:
        case = cases_by_id.get(cid)
        if case is not None:
            candidates.append(case)
            added_ids.add(cid)
```

dead-letter ids restored from previous cycle. drained into snapshot — restorable on failure.

#### Phase C: Main filter loop
```
for case in cases:
    cid = case.get('id')
    
    # H-2: skip if already added via dead-letter
    if cid in added_ids: continue
    
    # Filter 1: notified_today (skipped in repeat_mode)
    if not repeat_mode and case.get('notified_today'): continue
    
    # Filter 2: deadline N/A
    if case.get('exp_date_is_na'): continue
    
    # Filter 3: status monitored
    is_monitored = case.get('is_monitored')
    if is_monitored is not None and int(is_monitored) == 0: continue
    
    # Decision: should notify?
    deadline_status = case.get('deadline_status')
    if deadline_status is not None and _should_notify(deadline_status, thresholds):
        candidates.append(case)
        added_ids.add(cid)
```

#### Phase D: No-op exit (with dead-letter restore)
```
if not candidates:
    if dead_ids_snapshot:
        # L-3 fix: re-add dead-letter only if cases STILL QUALIFY
        qualifying_ids = set()
        for c in cases:
            cid = c.get('id')
            if cid not in dead_ids_snapshot: continue
            if c.get('exp_date_is_na'): continue
            _im = c.get('is_monitored')
            if _im is not None and int(_im) == 0: continue
            _ds = c.get('deadline_status')
            if _ds is not None and _should_notify(_ds, thresholds):
                qualifying_ids.add(cid)
        if qualifying_ids:
            _dead_letter_add(qualifying_ids)
    return
```

> L-3 + F-006: re-add only **still-qualifying** cases. previously re-added everything → set filled with ineligible IDs.

#### Phase E: Date freshness guard (F-03)
```
if date.today().isoformat() != cycle_date:
    logger.warning('date changed during cycle — discarding %d stale candidates')
    if dead_ids_snapshot:
        _dead_letter_add(dead_ids_snapshot)  # L-3 fix
    return
```

midnight crossing detected → discard. dead-letter restored (idempotent against atomic_reset_notified).

#### Phase F: DB first ← Queue second
```
if not repeat_mode:
    case_ids = [c['id'] for c in candidates]
    try:
        cases_db.mark_notified_batch(case_ids)
    except DatabaseError as exc:
        logger.error('failed to mark %d cases', len(case_ids))
        if dead_ids_snapshot: _dead_letter_add(dead_ids_snapshot)
        _publish_mark_failure(len(candidates), exc)
        return
    except Exception as exc:
        ...

try:
    notification_queue.put_nowait(candidates)
    if dead_ids_snapshot:
        _dead_letter_persist_remove(dead_ids_snapshot)  # CLI-06: confirm delivery
except queue.Full:
    # rollback
    ...
```

## 4. القواعد والضمانات

### 4.1 DB first ← Queue second invariant
لو reverse، queue receives candidates، delivery نَجح للـ user، لكن DB لا يَعرف → next cycle يُكرر.

### 4.2 F-011 cross-layer contract
`mark_notified_batch` MUST:
- rollback على ANY failure to mark every requested LIVE id.
- raise DatabaseError.

> "DO NOT REFACTOR mark_notified_batch to return a status code without also updating this block. A silent switch to a return-value API would leave the try/except swallowing the new signal and cause F-011 to regress as a silent bug: the except block never fires، queue.put_nowait runs، deleted cases get notified."

### 4.3 H-2 — added_ids dedup
dead-letter case + main loop both add same id → mark_notified_batch receives duplicate → rowcount != len(case_ids) → rollback. H-2 prevents.

### 4.4 L-6 — All-or-nothing rollback
لو mark_notified_batch فشل (race vs delete)، whole cycle rolled back. cost: at most one delayed cycle. benefit: no double notification.

### 4.5 F-03 date freshness guard
midnight crossing detected → candidates discarded. dead-letter restored.

### 4.6 L-3 / F-006 — Restore qualifying-only
no-op exit: re-add **only** still-qualifying ids. previously: re-added all → filled set with ineligible.

### 4.7 F-001 lock ordering
write_lock → cycle_lock → body. inverse = deadlock against `_daily_reset`.

### 4.8 Repeat mode skips mark
`thresholds['repeat_notifications'] = True`:
- Filter 1 skipped (notified_today not gate).
- mark_notified_batch not called (already=1).
- only queue.put_nowait.

### 4.9 Queue.Full rollback
- normal mode: unmark_notified_batch.
- repeat mode: dead-letter merge candidates (Snake.md 6.15 belt-and-braces).
- لو unmark also failed → dead-letter merge.

### 4.10 NOTIFICATION_DROPPED event
queue.full → publish. UI/health monitoring يَستجيب.

### 4.11 mark_notified_batch failure → AUDIT_LOG_FAILURE event
`_publish_mark_failure` → user sees dialog "Failed to record N notifications".

## 5. الحالات الخاصة والـ edge cases

### 5.1 No cases at all
- candidates empty.
- Phase D no-op exit.
- لو dead-letter snapshot exists، L-3 logic restores qualifying.

### 5.2 All cases have notified_today=1 (typical mid-day)
- Filter 1 skips all.
- Phase D no-op exit.
- L-3 re-adds dead-letter qualifying.

### 5.3 Threshold change mid-cycle
- generation mismatch detected في next call to `_get_thresholds`.
- current cycle uses old thresholds (snapshot at Phase A).
- next cycle uses new.
- acceptable race.

### 5.4 Case deleted mid-cycle (race)
- candidates list has case A.
- delete happens (other thread + write_lock contention — actually serialized with cycle's write_lock).
- under write_lock، delete blocked until cycle releases.
- so race window outside write_lock: between fetch and write_lock acquire — small.

### 5.5 mark_notified_batch raises DatabaseError
- log + dead-letter restore + return.
- next cycle retries.

### 5.6 queue.put_nowait fails (full)
- normal mode: unmark + dead-letter merge على double failure.
- repeat mode: dead-letter merge unconditional (Snake.md 6.15).

### 5.7 unmark_notified_batch raises (rollback failure)
- merged dead-letter (candidates + snapshot) added.
- DB still says notified_today=1، user never saw.
- next cycle retries via dead-letter snapshot.

### 5.8 Case in dead-letter no longer exists
- `cases_by_id.get(cid)` returns None.
- skipped silently.
- dropped from dead-letter (drain already cleared).

### 5.9 Repeat mode + queue.full
- candidates merged into dead-letter.
- next cycle re-fetches، still notified_today=1، repeat mode skips Filter 1، re-adds candidates.
- dead-letter belt-and-braces ensures retry even if scheduler stops.

## 6. المشاكل أو التعقيدات

### 6.1 Single function ~370 سطر
`_run_cycle_locked` is mega-function. 5 phases not extracted.

### 6.2 5 markers في hot path
F-001، F-011، F-03، L-3، L-6، H-2. each يَخدم edge case. removing any = regression.

### 6.3 Implicit ordering contract مع mark_notified_batch
exception-driven protocol. صعب enforce على refactoring.

### 6.4 dead-letter snapshot semantics subtle
- drain → snapshot.
- restore conditions in 3 paths (no-op exit، date stale، mark failure).
- each path has L-3 / F-006 logic.

### 6.5 repeat_mode adds branches everywhere
- Filter 1 conditional.
- mark_notified_batch conditional.
- queue.full handling conditional.
- belt-and-braces dead-letter unconditional.

### 6.6 fetcher injection للـ tests
`cases_fetcher`، `thresholds_fetcher` parameters. but `_dead_letter_*` direct module access — tests can't inject mock dead-letter easily.

## 7. الكسور الحدودية

- `from modules import cases_db` — Domain ← Repository.
- `cases_db.get_all_with_status()` direct call — knows Repository API.
- `cases_db.acquire_cycle_lock()` — knows Repository's lock.
- `cases_db.mark_notified_batch / unmark_notified_batch` — knows Repository signatures.
- `from utils.write_lock import write_lock` — Cross-cutting.
- `cases_db.atomic_reset_notified` indirectly (clears dead-letter from cases_db).

## 8. الدليل المختصر

- الملف: `modules/logic.py` (lines ~608-980).
- Functions: `run_check_cycle`, `get_cases_to_notify`, `_run_cycle_locked`, `_publish_mark_failure`.
- State (per-cycle): `cycle_date`, `dead_ids_snapshot`, `added_ids`, `candidates`.
- Markers: F-001 (lock ordering), F-011 (cross-layer mark contract), F-03 (date freshness), F-006 (qualifying-only restore), L-3 (dead-letter restore on no-op), L-6 (all-or-nothing), H-2 (added_ids dedup), CR-05 (DB error doesn't trip CB), CR-03 (bounded queue), C-1 (rollback path), G-1 (dead-letter), G-5 (log IDs), Snake.md 6.15 (belt-and-braces).

## 9. ملاحظات للمستقبل

### 9.1 ما يَجب نقله (الضمانات)
- **DB first ← Queue second** — never reversed.
- **Lock ordering canonical chain** — write_lock outside، cycle_lock inside.
- **All-or-nothing cycle** — no partial state.
- **F-011 mark_notified semantics** — exception-driven، rollback على any failure.
- **Repeat mode skip Filter 1 + skip mark**.
- **Date freshness guard** — discard candidates lo midnight crossing.
- **Dead-letter restore على failures** — qualifying-only، not blanket.
- **AUDIT_LOG_FAILURE event** — user dialog لو mark failed.
- **NOTIFICATION_DROPPED event** — queue.full visibility.
- **DB error doesn't trip circuit breaker** (CR-05).

### 9.2 ما لا يَجب نسخه
- 370-line function — extract phases into named operations.
- direct repository imports — يَستحق dependency injection / Application Service.
- exception-driven cross-layer contract — قد يَكون typed Result protocol.
- snapshot/restore logic in 3 paths — قد يَكون transaction abstraction.

### 9.3 الـ open questions
- هل cycle يَستحق state machine صريح (Phase A → B → C → D | E | F)؟
- هل F-011 contract يَستحق Protocol typing بدلاً من docstring?
- هل dead-letter integration in cycle يَستحق separation (cycle delegates to retry-aware adapter)?
- هل scheduler integration يَستحق abstraction (cycle لا يَعرف عن queue.put_nowait specifically)?
