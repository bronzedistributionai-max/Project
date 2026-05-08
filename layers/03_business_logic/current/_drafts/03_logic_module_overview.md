# 03 — logic.py: نظرة عامة على Sub-Systems

## 1. الغرض

`modules/logic.py` (1,029 سطر) — أكبر ملف Business Logic. يُجَمَّع 5 sub-systems داخل ملف واحد. هذا التقرير يَرسم الخريطة قبل الدخول في التَفاصيل.

## 2. الفكرة الأساسية

> "Single responsibility: Determine which cases deserve notification and deliver them to notification_queue."

> "The 'heart' of the monitoring system — gathers data from DB + settings from settings and applies check logic and delivers the result to Queue."

> "Does not know about scheduling (scheduler.py). Does not know about display (notifier.py)."

ironically، الـ "single responsibility" نَما إلى 5 sub-systems داخل ملف واحد.

## 3. السلوكيات الموجودة (high-level)

### 3.1 Sub-system 1: Threshold cache (lines ~55-530)

(تُفصَّل في تقرير 04)
- module-level cache لـ alert / danger / notify_expired / repeat_notifications.
- generation guard ضد stale snapshots.
- L-4 back-off على failed refresh.
- post-write hook + event_bus subscription (HI-2).

### 3.2 Sub-system 2: Dead-letter management (lines ~83-293)

(تُفصَّل في تقرير 05)
- in-memory set + persisted DB table (Batch 07).
- 2 locks: `_dead_letter_lock` + `_dead_letter_persist_lock` (LGC-01).
- hydrate at startup.
- CLI-06 ordering: drain in-memory → deliver → confirm → persist remove.

### 3.3 Sub-system 3: Check cycle orchestration (lines ~608-980)

(تُفصَّل في تقرير 06)
- `get_cases_to_notify` — public entry.
- `_run_cycle_locked` — cycle body.
- 3 filters: notified_today، is_na، is_monitored.
- DB-first ← Queue-second contract.
- F-011 cross-layer contract مع `mark_notified_batch`.
- F-03 date freshness guard.

### 3.4 Sub-system 4: Decision table (lines ~533-602)

(تُفصَّل في تقرير 07)
- `_should_notify(deadline_status, thresholds)` → bool.
- EXPIRED design decision (no upper bound).
- L-5 unknown enum value protection.

### 3.5 Sub-system 5: Helpers (lines ~982-1028)

- `_publish_mark_failure(count, exc)` — event_bus AUDIT_LOG_FAILURE.
- `run_check_cycle` — wrapper مع logging.

## 4. القواعد والضمانات الكلية في logic.py

### 4.1 DB first ← Queue second
`mark_notified_batch` قبل `queue.put_nowait`. لو queue full، rollback عبر `unmark_notified_batch`. لو unmark أيضاً فشل، dead-letter retry.

### 4.2 Lock ordering F-001
`write_lock` → `cases_db.acquire_cycle_lock()` → cycle body. inverse = deadlock.

### 4.3 Cross-layer contract F-011
> "On ANY inability to mark every requested id as a LIVE row، mark_notified_batch MUST: roll back AND raise DatabaseError."
>
> "DO NOT REFACTOR mark_notified_batch to return a status code without also updating this block."

`tests/test_F011_mark_notified_tombstone.py` pin.

### 4.4 Generation guard على threshold cache
`settings_db.get_generation()` يُسْتَدعى قبل وبعد الـ snapshot reads. mismatch → retry 3x → exception.

### 4.5 Dead-letter atomicity contract
- `_dead_letter_drain` يَخلي in-memory **فقط** (CLI-06).
- `_dead_letter_persist_remove` يُنادى بعد delivery confirmed.
- crash بين drain و persist_remove → next startup يَستعيد من DB.

### 4.6 Date freshness guard (F-03)
`cycle_date = date.today().isoformat()` يُلتَقط في بداية cycle. لو date تَغيَّر أثناء cycle، candidates يُتَجاوزون.

### 4.7 Repeat mode handling
لو `repeat_notifications=True`:
- selection لا يَستثني `notified_today=1`.
- cycle لا يُنادي mark_notified_batch (already marked).
- فقط queue.put_nowait.

### 4.8 EXPIRED daily until action
`_should_notify(EXPIRED, ...)` = `thresholds['notify_expired']`. لا upper bound.

### 4.9 Inconsistency tolerance
`classify` يَدير inconsistencies (CLI-07). `logic` يَتعامل معها كحالة طبيعية (NA → skip).

### 4.10 Defensive imports
كل DB/event_bus imports lazy داخل دوال. السبب: avoid circular imports + compatibility مع client mode proxies.

## 5. الحالات الخاصة والـ edge cases

### 5.1 First call ever
- threshold cache empty → `_get_thresholds` populates عبر `_refresh_thresholds_cache`.
- لو DB unavailable: defaults from setting_keys (ME-3).

### 5.2 Threshold change mid-cycle
- generation mismatch detected في `_get_thresholds`.
- self-heal force refresh.
- cycle قد يَستخدم old thresholds (snapshot at start) — acceptable.

### 5.3 Database error mid-cycle
- DatabaseError → log + return (لا exception propagation للـ scheduler).
- circuit breaker won't trip (CR-05).
- next scheduled cycle retries.

### 5.4 Queue.full
- unmark rollback.
- لو unmark فشل → dead-letter merge.
- NOTIFICATION_DROPPED event published.

### 5.5 Process restart with dead-letter
- hydrate from DB.
- next cycle drains in-memory + delivers + persist_remove confirmed.

### 5.6 Daily reset clears dead-letter
- `atomic_reset_notified` يُنادي `reset_dead_letter()`.
- in-memory cleared + persisted DELETE.

## 6. المشاكل أو التعقيدات

### 6.1 5 sub-systems في ملف واحد
1,029 سطر، 30+ public/private functions. صعب navigation.

### 6.2 lazy imports كثيرة
`from modules import database` داخل `_dead_letter_persist_*`. acceptable للـ proxy timing لكن inconsistent.

### 6.3 Module-level globals
- `_cached_thresholds`، `_cached_thresholds_generation`.
- `_dead_letter`، `_dead_letter_hydrated`.
- `_last_refresh_failed_at`، `_last_stale_generation_warned`.
- 2 locks.

testing isolated يَتطلَّب reset module state.

### 6.4 Cross-layer contracts implicit
- F-001 lock ordering.
- F-011 mark_notified_batch exception protocol.
- HI-2 settings cache invalidation.
كلها documented في docstrings لكن غير enforced بـ types أو tests خارجية.

### 6.5 Dual storage for dead-letter (in-memory + DB)
- complexity.
- 2 locks مع subtle ordering.
- failure modes متعددة (in-memory drained لكن persist remove فشل).

## 7. الكسور الحدودية

- `from modules import cases_db, settings_db` — **Domain ← Repository**.
- `from utils.write_lock import write_lock` — Cross-cutting (acceptable).
- `from utils.exceptions import DatabaseError` — acceptable.
- `from modules import database` (lazy) — Engine direct (للـ dead-letter persistence).

> الكسر الكبير: `logic.py` يَعرف عن schema و repository APIs. domain pure يَستحق dependency injection. تُفَصَّل في 11.

## 8. الدليل المختصر

- الملف: `modules/logic.py` (1,029 سطر).
- 5 sub-systems موَثَّقة في تقارير 04-07 + helpers.
- 30+ functions (15 public-ish، 15+ private).
- 6 module-level globals + 2 locks.

## 9. ملاحظات للمستقبل

### 9.1 ما يَجب نقله (الضمانات)
- **DB first ← Queue second contract**.
- **Lock ordering حسب canonical chain**.
- **F-011 cross-layer exception-driven contract**.
- **Generation guard على cached settings**.
- **Dead-letter mechanism** (atomicity contract).
- **Date freshness guard**.
- **Repeat mode skip mark**.
- **EXPIRED daily until action**.
- **Defensive lazy imports** (لو client/server transparency لا تَزال محتاجة workaround).

### 9.2 ما لا يَجب نسخه (التنفيذ)
- 5 sub-systems في ملف واحد — split إلى components.
- module-level globals — قد يَكون scoped state.
- `from modules import cases_db` direct — يَستحق dependency injection.
- 2 locks لـ dead-letter — قد يَكون abstraction أنظف.
- lazy imports as workaround — يَستحق stable contracts.

### 9.3 الـ open questions
- هل threshold cache + dead-letter + check cycle = 3 services منفصلة؟
- هل cross-layer contracts (F-011) تَستحق typed protocols؟
- هل dead-letter persistence مَكان مناسب في BL، أم Application Service؟
