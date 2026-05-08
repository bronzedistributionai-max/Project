# 09 — Business Logic Consumers

## 1. الغرض

من يَستهلك Business Logic من خارجها؟ كيف؟ ما الـ contracts؟

## 2. الـ Consumers الرئيسية

### 2.1 `modules/scheduler.py` (1,405 سطر)

**يَستهلك**: `logic.run_check_cycle(notification_queue)`.

**الـ Pattern**:
- APScheduler `BackgroundScheduler` يُشَغِّل جدولاً (typically كل ساعة).
- `run_protected_cycle()` wrapper مع circuit breaker + retry logic.
- على circuit breaker open → publishes `CIRCUIT_BREAKER_OPENED` event.

**الاعتمادات**:
- `from modules import logic, settings_db`.
- `from utils.circuit_breaker import CircuitBreaker`.
- `notification_queue` يُمَرَّر من main.py (initialized في `_RootWindow.AppState`).

**Cross-layer contract**:
- scheduler يَفترض `run_check_cycle` لا يَرفع unhandled exceptions (أو على الأقل يُسجِّل).
- circuit breaker = 5 transient failures → open. CR-05: logic skips cycle on recoverable DB error بدون raise → لا يُحَفِّز breaker.

### 2.2 `modules/cases_db._build_enriched_cases`

**يَستهلك**: `logic._get_thresholds()` لكل row enrichment.

**الـ Pattern**:
- `get_all_with_status()` يُحَمِّل cases من DB.
- لكل row: `classify(days, is_na, danger, alert)` → `deadline_status`.
- thresholds من cache (M-01 shared).

**الاعتمادات**:
- `from modules import logic` (lazy import داخل دالة).
- `from utils.deadline_status import classify` (M-01 cache shared via logic.py).

**Cross-layer contract**:
- `_get_thresholds()` لا يَرفع. يَرجع defaults على failure.
- shared cache بين logic و cases_db (M-01).
- `_clear_deadline_warnings()` (في cases_db) يُسْتَدْعَى من `column_meta_db.set_essential_role` عند تَغيير deadline role (L-7).

### 2.3 `ui/redesign/main_window.py` و `ui/redesign/table_widget.py`

**يَستهلكان**:
- `colors.get_row_color(DeadlineStatus.X)` للـ row tinting.
- `DeadlineStatus` enum للـ sort order.

**الـ Pattern**:
- `_get_row_status_tint()` cached colors بـ alpha=30.
- `invalidate_row_tint_cache()` على SETTINGS_CHANGED.
- table_widget `_STATUS_SORT_ORDER` hardcoded 5 statuses.

### 2.4 `ui/redesign/record_form.py`

**يَستهلك**: `to_date`، `validate_deadline_value` من `date_utils`.

**الـ Pattern**:
- live validation أثناء user edit.
- على submit: `validate_deadline_value(input)` → raises ImportValidationError لو invalid.

### 2.5 `modules/import_validator.py`

**يَستهلك**: `to_date`، `clean_deadline` من `date_utils`.

**الـ Pattern**:
- per-row date parsing.
- failure → `WarningItem` للـ Issue Inspector.
- F-039 date column detection يَستخدم heuristics.

### 2.6 `modules/import_writer.py`

**يَستهلك**: `normalize_deadline_field` (shared with cases_db) من `date_utils`.

**الـ Pattern**:
- per-row normalization قبل INSERT.
- single source of truth (M-02 / CF-02).

### 2.7 `modules/cases_db._validate_case_fields`

**يَستهلك**: `column_meta_db.get_column_for_role_safe('deadline')` للـ deadline column resolution.

(Note: cases_db نفسها validation لا تَستهلك BL مباشرة، لكن validation rules مَنطقية BL).

### 2.8 `modules/notifier.py`

**يَستهلك**: cases passed via queue (already enriched by `_build_enriched_cases`).

**الـ Pattern**:
- استلام list من main.py main thread.
- per-case display formatting.
- لا re-classify (uses pre-computed `deadline_status`).

### 2.9 `main.py`

**يَستهلك**:
- `logic.subscribe_cache_refresh()` (مرة واحدة في `_setup_services`).
- `logic._refresh_thresholds_cache()` (مرة واحدة في `_setup_services`).
- `cases_db.atomic_reset_notified(today)` (يَستدعي `logic.reset_dead_letter()`).

**الـ Pattern**:
- main يُهَيِّئ BL caches قبل scheduler يَبدأ.
- _daily_reset → atomic_reset_notified → reset_dead_letter (chain).

## 3. حالة Consumer Boundary

| Consumer | Pattern | Boundary |
|----------|---------|----------|
| scheduler | calls run_check_cycle | acceptable (Service → BL) |
| cases_db._build_enriched | shared M-01 cache | ⚠️ tight coupling |
| UI table_widget | colors + enum | acceptable (UI → BL) |
| UI record_form | date_utils | acceptable |
| import_validator | date_utils | acceptable |
| import_writer | date_utils | acceptable |
| notifier | enriched cases (no re-classify) | acceptable |
| main.py | bootstrap + reset chain | acceptable (Lifecycle → BL) |

## 4. Cross-Layer Contracts الواضحة

### 4.1 `mark_notified_batch` raises على tombstone race (F-011)
- `logic._run_cycle_locked` يَفترض هذا.
- silent contract — لو cases_db يَتغير لـ return-status، logic block يَكسر.
- pinned by `tests/test_F011_mark_notified_tombstone.py`.

### 4.2 `_get_thresholds` never raises
- `cases_db._build_enriched_cases` يَفترض هذا.
- على DB failure، defaults returned.

### 4.3 `classify` is pure
- callers can compute on any (days, is_na، threshold) tuple.
- no hidden state.

### 4.4 Lock ordering: write_lock → cycle_lock
- enforced by `get_cases_to_notify`.
- callers (scheduler) لا يَأخذون cycle_lock independently.

### 4.5 `colors.get_row_color` never returns None
- contract honored by double-safety-net.

### 4.6 `to_date` never raises
- defensive parsing. None for unparseable.

### 4.7 reset chain at midnight
```
main._daily_reset → cases_db.atomic_reset_notified(today) → logic.reset_dead_letter()
```
- atomic via cycle_lock.
- ordering critical: reset cases first, then dead-letter.

## 5. الـ "Anti-consumers" — يَجب ألاّ تَستهلك BL

- `utils/event_bus.py` — cross-cutting، لا يَعرف عن BL.
- `utils/write_lock.py` — primitive، لا يَعرف.
- `modules/database.py` — Engine، لا يَعرف.

> **lo: لا انعكاس direction** — cross-cutting + Engine + Repos النقية لا تَستهلك BL.

## 6. الـ Anti-pattern: cases_db ↔ logic mutual dependency

- `logic.py:42` ← `from modules import cases_db, settings_db` (Domain ← Repo).
- `cases_db._build_enriched_cases` ← `from modules import logic` (lazy).

> circular reference managed via lazy imports. fragile.

## 7. الدليل المختصر

- Files consuming BL: 8+ (scheduler، cases_db، UI، import pipeline، notifier، main).
- BL exports:
  - `logic.run_check_cycle`، `logic._get_thresholds`، `logic.reset_dead_letter`، `logic.subscribe_cache_refresh`، `logic.threshold_cache_health`.
  - `deadline_status.classify`، `deadline_status.DeadlineStatus`.
  - `date_utils.to_date`، `clean_deadline`، `days_remaining`، `validate_deadline_value`، `normalize_deadline_field`، `utc_now_iso`، `today_local_iso`.
  - `colors.get_row_color`، `colors.refresh_cache`، `colors.set_settings_reader`، `colors.subscribe_cache_refresh`.

## 8. ملاحظات للمستقبل

### 8.1 ما يَجب نقله (الضمان)
- **Public API stable**: classify، to_date، get_row_color تَبقى نفس shape.
- **`_get_thresholds` never raises**.
- **Lock ordering** معروف لكل caller.
- **Reset chain** ordering invariant.
- **F-011 cross-layer contract** documented.
- **M-02 / CF-02 single source for normalization**.

### 8.2 ما لا يَجب نسخه
- circular cases_db ↔ logic via lazy imports — يَستحق DI.
- shared M-01 cache via global module — قد يَكون scoped service.
- consumers تَعرف عن BL internal state (`_get_thresholds`).
- silent contracts (F-011) — يَستحق explicit interface.

### 8.3 الـ open questions
- typed BL API (Protocol / ABC)?
- BL as standalone library (no DB knowledge)?
- async cycle (vs sync)?
- batch classify (instead of per-row)?
- caching strategies (per-process vs distributed)?
