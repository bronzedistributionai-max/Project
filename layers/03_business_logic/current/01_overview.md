# 01 — Business Logic: نظرة عامة

## 1. الغرض

صورة كلية لطبقة Business Logic قبل التَفصيل: ما الذي تَحويه، كيف تَترتَّب، أين تَتفاعل، أين تَتعقَّد.

## 2. الفكرة الأساسية

Business Logic = **قواعد العمل النقية + المُنَسِّق الزمني للإشعارات**.

تَتَكوَّن من:
1. **Pure rules**: تَصنيف case إلى deadline status (NA/EXPIRED/DANGER/WARNING/SAFE).
2. **Date utilities**: parsing مُتَسَامِح + canonical conventions (UTC vs local vs julianday).
3. **Notification cycle orchestration**: `run_check_cycle` يَجمَع cases، يُصَنِّفها، يَختار المُسْتَحِقّين، يَنقلهم إلى queue.
4. **Threshold cache**: تَجَنُّب 3-4 reads لـ DB في كل cycle عبر cache مع generation guard.
5. **Dead-letter management**: حماية ضد فقدان notifications عند queue full أو DB failure.
6. **Color mapping**: per-status colors للـ table rendering (cosmetic-but-business-adjacent).

## 3. السلوكيات الموجودة (high-level)

### 3.1 Pure classify

```
classify(days, is_na, danger_threshold, alert_threshold) → DeadlineStatus
```

ترتيب الفحص إلزامي:
1. NA لو is_na=True (regardless of days).
2. NA لو days is None.
3. EXPIRED لو days < 0.
4. DANGER لو days <= danger_threshold.
5. WARNING لو days <= alert_threshold.
6. SAFE لكل ما تَبَقَّى.

### 3.2 Threshold caching

`_get_thresholds()`:
- يَقرأ من cache أولاً.
- generation guard ضد stale: `settings_db.get_generation()`.
- self-heals لو generation drift.
- fallback إلى defaults لو DB فشل (back-off 30s).

### 3.3 Check cycle

```
run_check_cycle(queue) →
  get_cases_to_notify(queue) →
    [acquire write_lock → cycle_lock]
    _run_cycle_locked(...):
      1. fetch cases (skip cycle on DB error)
      2. fetch thresholds
      3. drain dead-letter snapshot
      4. iterate cases: filter (notified_today، N/A، is_monitored)، _should_notify
      5. midnight crossing guard (F-03)
      6. mark_notified_batch (DB first)
      7. queue.put_nowait (Queue second)
      8. handle queue.Full → unmark + dead-letter
      9. midnight reset → reset_dead_letter
```

### 3.4 Dead-letter (F-01 / G-1)

case تَفشل delivery → in-memory + persisted set. retry في cycle التالي. cleared عند midnight.

### 3.5 Date parsing

`to_date(value)` يَتعامل مع:
- ISO، European numeric، two-digit year، named months (En + Ar)، ordinals.
- Excel serial numbers، pandas Timestamp/NaT.
- Arabic-Indic / Persian digits، NBSP، prefixed strings.
- DD/MM/YYYY policy (no MM/DD support).

### 3.6 Color cache

per-status hex colors. Double-Check Locking. SETTINGS_CHANGED subscription.

## 4. القواعد الكلية والضمانات الجوهرية (تُفصَّل في تقاريرها)

### 4.1 DB-first ordering في cycle
```
cases_db.mark_notified_batch (DB first) → queue.put_nowait (Queue second)
```
**Worst case**: missing one notification (acceptable).
**The reverse** (Queue first then DB): double notification (unacceptable).

### 4.2 No double notification invariant
F-01 / dead-letter mechanism + DB-first + all-or-nothing batch = "delayed by one cycle" max، never "permanently missing"، never "double-fired".

### 4.3 Lock ordering: write_lock → cycle_lock
F-001 fix. الـ inverse مَكسور (deadlock مع `_daily_reset` / `atomic_reset_notified`).

### 4.4 EXPIRED has no upper bound (DESIGN DECISION، audit 2026-04-19)
case expired N days ago يَستَحِقّ daily notification ما لم:
- user يُحَدِّث `exp_date` (renewal).
- status → `is_monitored=0`.
- toggle "Notify for expired" يُغلَق.

> **Silencing expired cases via grace window** = REJECTED (GOOD.md). الـ نموذج: "nag every day until I act".

### 4.5 Threshold clamp invariant
`classify` يَضمن:
- `alert >= 0`، `danger >= 0`.
- `danger < alert` (لو alert > 0)، وإلا `danger = 0`.
- DANGER reachable حتى لو user يُدخل thresholds مَكسورة.

### 4.6 DD/MM/YYYY policy
Intentional product decision. MM/DD US-style **not supported**. ambiguous parsing → DD/MM.

### 4.7 Time storage conventions (Batch 03)
- UTC timestamps لـ events (changed_at، sent_at، إلخ).
- Local dates لـ "today" concepts (last_notified، LAST_RESET_DATE).
- julianday / UTC-vs-UTC للـ retention math.

### 4.8 EXPIRED notification toggle
`notify_expired` setting يَضبط متى تُرسَل expired notifications. السلوك الافتراضي: True.

## 5. الهيكل المعماري الحالي

```
┌─────────────────────────────────────────────────────────────────┐
│                  Business Logic Layer                           │
│                                                                 │
│  Pure rules:                                                    │
│    ├── DeadlineStatus enum (NA/EXPIRED/DANGER/WARNING/SAFE)     │
│    └── classify(days, is_na, danger, alert) → DeadlineStatus    │
│       (utils/deadline_status.py — 139 lines، pure function)     │
│                                                                 │
│  Notification cycle orchestration (modules/logic.py — 1,029):   │
│    ├── run_check_cycle(queue)                                   │
│    ├── get_cases_to_notify(queue)                                │
│    ├── _run_cycle_locked(queue, fetch_cases, fetch_thresholds)  │
│    ├── _should_notify(deadline_status, thresholds) → bool       │
│    │                                                             │
│    ├── Threshold cache (M-01 + L-2 + L-4):                       │
│    │   ├── _refresh_thresholds_cache()                           │
│    │   ├── _read_thresholds_snapshot() → (dict، generation)      │
│    │   ├── _get_thresholds() → dict                              │
│    │   ├── threshold_cache_health() → {has، gen، stale، age}     │
│    │   ├── subscribe_cache_refresh() → wires hooks + events      │
│    │   ├── _on_settings_written(keys)                            │
│    │   └── _on_settings_changed(_)                               │
│    │                                                             │
│    └── Dead-letter management (F-01 / Batch 07 / LGC-01):        │
│        ├── _dead_letter: set[int] (in-memory)                    │
│        ├── notification_dead_letter table (v22 persisted)        │
│        ├── _dead_letter_add(case_ids)                            │
│        ├── _dead_letter_drain() → set                             │
│        ├── _dead_letter_persist_add/clear/remove(...)            │
│        ├── _dead_letter_hydrate_from_db()                         │
│        └── reset_dead_letter()                                    │
│                                                                  │
│  Date utilities (utils/date_utils.py — 811 lines):              │
│    ├── to_date(value) → date | None (defensive parsing)          │
│    ├── clean_deadline(value) → str (normalization)               │
│    ├── days_remaining(target_date) → int                         │
│    ├── normalize_deadline_field(fields، dl_col) (in-place)       │
│    ├── validate_deadline_value(value) → raises                   │
│    ├── utc_now_iso() / utc_filename_stamp() / today_local_iso()  │
│    │                                                             │
│  Color cache (utils/colors.py — 194 lines):                     │
│    ├── _DEFAULTS: dict[DeadlineStatus, str]                      │
│    ├── _cache: dict (Double-Check Locking)                       │
│    ├── set_settings_reader(fn)                                   │
│    ├── subscribe_cache_refresh()                                 │
│    ├── get_row_color(status) → hex string                        │
│    └── refresh_cache()                                           │
└─────────────────────────────────────────────────────────────────┘
```

## 6. الاعتمادات على طبقات أخرى

| تَستهلك من | الغرض | حالة الحدود |
|----------|------|---------------|
| `modules.cases_db` | `get_all_with_status`، `mark_notified_batch`، `unmark_notified_batch`، `acquire_cycle_lock` | ⚠️ كسر حدود (Domain → Repository) |
| `modules.settings_db` | `get_int`، `get_bool`، `get_generation`، `register_post_write_hook` | ⚠️ كسر حدود (Domain → Repository) |
| `modules.database` | `get_connection` (للـ dead-letter persistence) | ⚠️ كسر حدود (Domain → Engine) |
| `utils.write_lock` | serialize cycle | acceptable (cross-cutting) |
| `utils.deadline_status` | enum + classify | internal |
| `utils.exceptions` | DatabaseError، ImportValidationError | acceptable |
| `utils.event_bus` | publish AUDIT_LOG_FAILURE، NOTIFICATION_DROPPED | acceptable (cross-cutting) |
| `utils.setting_keys` | constants (NotificationKeys، DEAD_LETTER_MAX، defaults) | acceptable |
| `queue` (stdlib) | notification_queue | acceptable |
| `threading` | locks | acceptable |

> **القاعدة المعمارية**: Domain Logic يَجب أن يَكون pure — لا I/O، لا DB. الواقع: `logic.py` يَستهلك repositories مباشرة. **انعكاس للاتجاه** موَثَّق في 10.

## 7. ما يَجعَل هذه الطبقة معقّدة

### 7.1 تشابك Logic + Orchestration
`logic.py` يَخلط:
- Pure rules (`_should_notify`).
- Threshold caching (DB-aware).
- Dead-letter (DB-persisted).
- Cycle orchestration (write_lock، cycle_lock).
- Date freshness guard (F-03).
- Event publishing.

في تَصميم أنقى، `_should_notify` فقط = pure rule. الباقي (orchestration، caching، queue management) ينفصل عنه. الشكل التنفيذي مَفتوح للحسم في `future/`.

### 7.2 Multi-stage cache + generation guard
`_get_thresholds`:
1. Check cache.
2. Compare generation.
3. Refresh لو drift.
4. Snapshot retry لو unstable mid-read.
5. Fallback to defaults لو DB failed.
6. Back-off لو retry يَفشل.

5 طبقات حماية للـ correctness.

### 7.3 Dead-letter = 3-tier persistence
- in-memory set.
- DB table (v22 schema).
- separate persist lock.
- delivery confirmation pattern (CLI-06 + LGC-01).

### 7.4 Date parsing = 12+ formats
to_date يَتَعامَل مع 12+ format صريحاً. كل واحد له test case. ambiguity policy DD/MM hardcoded.

### 7.5 EXPIRED design decision (audit 2026-04-19)
الـ branch له معاملة خاصة (no upper bound by design). user-facing contract: "nag every day". rejected proposals (grace window) موَثَّقة في الكود.

### 7.6 Cycle = 6 protection layers
- midnight crossing guard (F-03).
- date freshness guard.
- dead-letter snapshot restoration.
- queue.Full rollback.
- mark failure rollback.
- circuit breaker awareness (CR-05).

### 7.7 Repeat mode complexity
`repeat_notifications=True` يُغَيِّر filter logic + dead-letter handling. F-25 + Batch 07 / Snake.md 6.15 عَدَّلوا behaviors.

## 8. خلاصة الـ behaviors load-bearing (لا تتنازل)

(تُفَصَّل في 15)

1. **Pure classify** مع clamp invariant.
2. **DB-first ordering** في cycle (no double notification).
3. **Lock ordering**: write_lock → cycle_lock.
4. **All-or-nothing mark_notified_batch** (cross-layer contract F-011).
5. **Dead-letter dedup + restore** على failure paths.
6. **Persisted dead-letter** (v22) — survives process restart.
7. **EXPIRED unlimited** by design.
8. **Threshold generation guard** + self-heal.
9. **DD/MM/YYYY policy** explicit.
10. **Time conventions** (UTC events، local dates، julianday retention).
11. **Midnight crossing detection** + stale candidate discard.
12. **Color cache event-driven** (per-machine acceptable).

## 9. ما لا يحويه هذا التقرير

- تَفاصيل أي function (تُفَصَّل في 02-08).
- Bugs تاريخية (12).
- نقاط القوة والضعف (13، 14).
- Preservation Summary (15).
- التصميم المستقبلي.

## 10. ترتيب القراءة للتعمّق

- **Pure rules**: 02.
- **Cycle orchestration**: 03.
- **Caching**: 04.
- **Dead-letter**: 05.
- **Date utilities**: 06 + 07.
- **Colors**: 08.
- **Cross-cutting**: 09 + 10.
- **Issues + summary**: 11-15.
