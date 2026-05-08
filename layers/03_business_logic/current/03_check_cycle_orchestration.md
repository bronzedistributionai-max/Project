# 03 — Check Cycle Orchestration

## 1. الغرض

`modules/logic.py` (1,029 سطر) — الـ heart للـ notification system. هذا التقرير يُغَطّي: `run_check_cycle`، `get_cases_to_notify`، `_run_cycle_locked`، `_should_notify`.

## 2. الفكرة الأساسية

كل scheduler tick (typically كل ساعة):
1. Fetch cases من DB.
2. Filter بحسب: notified_today، N/A، is_monitored، deadline_status.
3. Mark candidates as notified (DB first).
4. Push to queue (Queue second).
5. Handle failures: queue full، DB failure، midnight crossing.
6. Restore dead-letter on failure.

النَموذج الأساسي:

```
Data flow:
    cases_db ──┐
               ├──► logic.py ──► notification_queue ──► main.py ──► notifier.py
    settings_db ┘                                        (main thread)
```

## 3. السلوكيات الموجودة

### 3.1 الـ entry point: `run_check_cycle`

```
run_check_cycle(queue) → get_cases_to_notify(queue)
```

wrapper بسيط مع logging "starting" / "finished". مَكان للـ future extensions (DB health check، temp cleanup).

### 3.2 `get_cases_to_notify(queue)`

acquire locks بترتيب canonical:
```
write_lock (outer) → cycle_lock (inner) → _run_cycle_locked(...)
```

> **F-001 fix**: ترتيب الـ locks load-bearing. الـ inverse (cycle_lock outer، write_lock inner) كان يَتَسبَّب deadlock مع `_daily_reset` الذي يَأخذ `write_lock` ثم يَدخل `atomic_reset_notified` (الذي يَأخذ `cycle_lock`).

### 3.3 `_run_cycle_locked(queue، _fetch_cases، _fetch_thresholds)`

#### Stage 1: Snapshot cycle_date
```python
cycle_date = date.today().isoformat()
```
يُسْتَخدَم بعد للـ midnight crossing guard (F-03).

#### Stage 2: Fetch cases
```python
try:
    cases = _fetch_cases()
except (DatabaseError, ImportValidationError):
    skip cycle (logged، no re-raise)
except Exception:
    skip cycle (logged with traceback)
```

> **CR-05**: لا re-raise. recoverable DB errors يَجب ألاّ تُحَفِّز circuit breaker بعد 5 transient hiccups.

#### Stage 3: Fetch thresholds
```python
thresholds = _fetch_thresholds()  # _get_thresholds (with cache + generation guard)
```

#### Stage 4: Drain dead-letter snapshot

```python
dead_ids_snapshot = _dead_letter_drain()
```

snapshot — لو فشل لاحقاً، نَستعيد للـ dead-letter set.

#### Stage 5: Re-deliver dead-letter cases

```python
if dead_ids_snapshot:
    cases_by_id = {c['id']: c for c in cases if c.get('id') in dead_ids_snapshot}
    for cid in dead_ids_snapshot:
        case = cases_by_id.get(cid)
        if case is not None:
            candidates.append(case)
            added_ids.add(cid)
```

> **H-2**: track `added_ids` لمنع dead-letter case من add مرتين. repeat_mode يَتَجاوز notified_today filter لذا لو الـ dead-letter case مَوْجود بعد، يُضاف ثانية. الـ set يَمنع.

#### Stage 6: Iterate cases (filter)

```python
for case in cases:
    cid = case.get('id')
    
    # H-2: skip already-added (dead-letter)
    if cid in added_ids: continue
    
    # Filter 1: notified_today (skipped في repeat_mode)
    if not repeat_mode and case.get('notified_today'): continue
    
    # Filter 2: N/A
    if case.get('exp_date_is_na'): continue
    
    # Filter 3: monitored?
    is_monitored = case.get('is_monitored')
    if is_monitored is not None and int(is_monitored) == 0: continue
    
    # Main check
    deadline_status = case.get('deadline_status')
    if deadline_status and _should_notify(deadline_status, thresholds):
        candidates.append(case)
        if cid: added_ids.add(cid)
```

#### Stage 7: No candidates? Restore dead-letter

L-3 + F-006 fixes:

```python
if not candidates:
    if dead_ids_snapshot:
        # Re-add ONLY ids whose cases STILL QUALIFY for notification
        qualifying_ids = filter cases against same filters
        if qualifying_ids:
            _dead_letter_add(qualifying_ids)
    return
```

> **L-3**: pre-fix كان يُسقِط الـ snapshot كاملاً. القرار: drop only ids whose cases truly disappeared (deleted)، re-add the qualifying.
> **F-006**: pre-fix كان يُعيد كل ids. القرار: only ids that **still qualify** (re-apply filters).

#### Stage 8: Midnight crossing guard (F-03)

```python
if date.today().isoformat() != cycle_date:
    logger.warning('date changed during cycle — discarding stale candidates')
    if dead_ids_snapshot:
        _dead_letter_add(dead_ids_snapshot)  # L-3: restore
    return
```

> **L-3 reason**: لو cycle بَدَأ في يوم A ومَرَّ midnight قبل الـ commit، الـ candidates stale (notified_today سَيُعاد reset). مَنع الـ delivery.

#### Stage 9: Mark notified (DB first)

```python
if not repeat_mode:
    case_ids = [c['id'] for c in candidates]
    try:
        cases_db.mark_notified_batch(case_ids)
    except DatabaseError as exc:
        if dead_ids_snapshot:
            _dead_letter_add(dead_ids_snapshot)
        _publish_mark_failure(len(candidates), exc)
        return
```

> **CROSS-LAYER CONTRACT (F-011)**: mark_notified_batch raises على ANY inability to mark every requested id as a LIVE row (deleted_at IS NULL). cycle aborts على exception، dead-letter restored.

#### Stage 10: Queue (Queue second)

```python
try:
    notification_queue.put_nowait(candidates)
    if dead_ids_snapshot:
        _dead_letter_persist_remove(dead_ids_snapshot)  # CLI-06
except queue.Full:
    # Roll back marks (C-1):
    if not repeat_mode:
        try:
            cases_db.unmark_notified_batch([c['id'] for c in candidates])
        except Exception:
            # rollback failed → push everything to dead-letter
            merged = {c['id'] for c in candidates} | dead_ids_snapshot
            _dead_letter_add(merged)
    else:
        # Batch 07 / Snake.md 6.15: belt-and-braces — also dead-letter في repeat_mode
        new_ids = {c['id'] for c in candidates}
        merged = new_ids | dead_ids_snapshot
        _dead_letter_add(merged)
    
    # Restore unconsumed snapshot
    if not snapshot_consumed and dead_ids_snapshot:
        _dead_letter_add(dead_ids_snapshot)
    
    event_bus.publish(NOTIFICATION_DROPPED, {count, reason})
```

### 3.4 `_should_notify(deadline_status, thresholds) → bool`

decision table:

| Status | Result |
|--------|--------|
| EXPIRED | `thresholds['notify_expired']` (toggle) |
| DANGER | True دائماً |
| WARNING | True دائماً |
| SAFE | False دائماً |
| NA | False دائماً |
| (unknown) | False + ERROR log (L-5) |

### 3.5 EXPIRED branch design (audit 2026-04-19، F-09-withdrawn)

> "EXPIRED has NO upper bound BY DESIGN."

case expired N days ago (whether N=1 or N=365) fires daily as long as:
1. `notify_expired` toggle ON.
2. case status `is_monitored=1`.

stops only when user:
1. Updates `exp_date` (renewal) → days_remaining > 0 → SAFE → silent.
2. Changes status → `is_monitored=0` → filter 3 excludes.
3. Disables `notify_expired` toggle → all expired silent.

> **Silencing expired cases via grace window** = REJECTED (GOOD.md). لـ legal-deadline tracker: "nag every day until I act".

## 4. القواعد والضمانات

### 4.1 DB-first ordering (load-bearing)
```
mark_notified_batch (DB) → put_nowait (Queue)
```
worst case = missed notification. reverse = double notification (unacceptable).

### 4.2 All-or-nothing batch (cross-layer contract F-011)
mark_notified_batch atomic. على tombstone race، entire cycle aborts، dead-letter restored.

### 4.3 Lock ordering invariant (F-001)
write_lock → cycle_lock. inverse = deadlock.

### 4.4 No double notification (load-bearing invariant)
- F-01 dead-letter mechanism.
- DB-first ordering.
- All-or-nothing batch.
- H-2 added_ids dedup.

كل هذه معاً = no double notification ever.

### 4.5 Midnight crossing guard (F-03)
cycle straddling midnight → discard candidates. avoid stale notifications على day جديد.

### 4.6 Dead-letter snapshot restoration (L-3 + F-006)
على ANY failure path في cycle، restore the snapshot. قد يَكون sub-set (qualifying only) أو full set.

### 4.7 Queue.Full rollback (C-1)
queue full بعد mark_notified_batch نَجح → unmark_notified_batch. لو unmark أيضاً فشل → dead-letter add.

### 4.8 NOTIFICATION_DROPPED event
on queue.Full، event_bus.publish لـ UI awareness. count + reason في payload.

### 4.9 Repeat mode behaviors
`repeat_notifications=True`:
- bypass filter 1 (notified_today).
- بدلاً من mark_notified_batch، الـ flag remains 1.
- Batch 07 / Snake.md 6.15: dead-letter add في repeat mode أيضاً (belt-and-braces ضد scheduler shutdown).

### 4.10 ME-9 event_bus failure debug-only
`event_bus.publish` failures أثناء shutdown logged at debug، لا spam.

## 5. الحالات الخاصة والـ edge cases

### 5.1 cases empty
no cases → no candidates → return early. dead-letter snapshot lost (no restore needed since no qualifying ids).

### 5.2 thresholds DB failure
`_fetch_thresholds` لا يَرفع — يُعيد defaults. cycle يَستمر مع safe values.

### 5.3 case fetched في cycle لكن deleted أثناء mark
F-011 covers: mark_notified_batch raises DatabaseError → cycle aborts → dead-letter restored → next cycle re-fetches.

### 5.4 case في dead-letter لكن status تَغَيَّر بحيث not monitored
L-3 + F-006: re-apply filters. لو لا يَستحِقّ، drop من dead-letter.

### 5.5 case في dead-letter لكن exp_date_is_na = 1 الآن
نفس L-3 + F-006: drop.

### 5.6 dead-letter يَحوي 100 cases لكن queue size = 50
- ALL candidates pushed بـ put_nowait single call (الـ queue يَأخذ list as one item).
- لو queue full في put_nowait، rollback + dead-letter add.

### 5.7 cycle_lock release timing
cycle_lock مَحجوز طوال الـ cycle. midnight reset (`atomic_reset_notified`) ينتظر. لو cycle طويل (slow DB)، midnight reset مُؤَجَّل.

### 5.8 mark_notified_batch raises non-DatabaseError
broad except clause يَلتقط، logs traceback، dead-letter add، publish AUDIT_LOG_FAILURE.

## 6. المشاكل أو التعقيدات

### 6.1 طول `_run_cycle_locked` (~320 سطر)
multi-stage logic مع failure paths متَفَرِّعة. صعب للـ refactoring.

### 6.2 dead-letter restoration logic معقد
3 paths مختلفة (no candidates، midnight crossing، queue.Full). كل واحد له branching خاص.

### 6.3 repeat_mode interactions
Batch 07 / Snake.md 6.15 أَضاف belt-and-braces لـ dead-letter في repeat_mode. عقَّد الـ logic.

### 6.4 Hidden cross-layer contract (F-011)
`mark_notified_batch` MUST raise على tombstone race. silent contract — لو developer يَ refactor cases_db لـ return status code، هذا الـ block يَكسر.

### 6.5 dead-letter persistence outside locks
`_dead_letter_persist_add/remove` خارج `_dead_letter_lock`. logic يَفصل in-memory (fast) من disk (slow). لكن LGC-01 added separate persist lock للـ DB-side serialization.

### 6.6 EXPIRED notification toggle tied to settings
`notify_expired` setting في `app_settings`. لو user يُغَيِّر mid-cycle، threshold cache يُفَعَّل، next cycle يَستخدم الـ new value.

### 6.7 No partial-retry path
لو 95/100 cases marked successfully، الـ 5 raised — entire cycle aborts. partial-success path رفض intentionally (L-6 design note).

## 7. الكسور الحدودية

### 7.1 logic ← cases_db (Domain ← Repository)
`logic.py:42` ← `from modules import cases_db, settings_db`. invariant violation. `logic` يَجب أن يَكون pure.

### 7.2 logic ← database (Engine direct)
`from modules import database` للـ dead-letter persistence. Domain → Engine direct.

### 7.3 logic ← write_lock (Cross-cutting)
acceptable.

### 7.4 logic publishes events
`event_bus.publish(NOTIFICATION_DROPPED، AUDIT_LOG_FAILURE)`. acceptable cross-cutting.

### 7.5 logic acquires `cases_db._cycle_lock`
internal repository lock مَكشوف للـ Domain. coupling tight.

## 8. الدليل المختصر

- الملف: `modules/logic.py` (1,029 سطر).
- Functions: `run_check_cycle`، `get_cases_to_notify`، `_run_cycle_locked`، `_should_notify`، `_publish_mark_failure`.
- Markers: F-001، F-011، F-03، F-25، F-006، F-09-withdrawn، C-1، C-2، A-3، CR-05، L-3، L-5، L-6، G-1، G-5، H-2، Batch 07 / Snake.md 6.15، ME-9، GOOD.md.

## 9. ملاحظات للمستقبل

### 9.1 ما يَجب نقله (الضمان)
- **DB-first ordering** (no double notification).
- **All-or-nothing batch** (load-bearing).
- **Lock ordering** invariant (write_lock → cycle_lock).
- **Dead-letter snapshot + restore** على failure paths.
- **Midnight crossing guard**.
- **EXPIRED unlimited** (audit-approved).
- **NOTIFICATION_DROPPED** event للـ UI.
- **Repeat mode dead-letter** belt-and-braces.
- **Skip cycle on recoverable DB error** (لا circuit breaker trip).
- **Reapply filters** على dead-letter restore (L-3 + F-006).
- **Decision table for _should_notify**.
- **L-5 unknown enum** → fail-safe.

### 9.2 ما لا يَجب نسخه
- monolithic 320-line `_run_cycle_locked` — split إلى stages.
- Domain ← Repository imports.
- in-memory + persisted dead-letter parallel — قد يَكون event sourcing.
- queue Full rollback لـ unmark — قد يَكون transactional outbox pattern.

### 9.3 الـ open questions
- partial-retry on tombstone race (rejected في L-6 — يَنتقل كـ trade-off)?
- circuit breaker integration (currently CR-05 = skip cycle silently)?
- distributed cycle (multiple servers، one source of truth)?
- queue replacement (Redis، Kafka، آخر)?
- "snooze per case" feature (vs current daily nag)?
