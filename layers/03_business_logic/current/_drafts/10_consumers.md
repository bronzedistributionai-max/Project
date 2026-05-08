# 10 — Consumers (من يَستهلك Business Logic)

## 1. الغرض

تَجميع الـ caller paths التي تَدخل إلى Business Logic.

## 2. الـ Consumers الرئيسيون

### 2.1 `modules/scheduler.py` (1,405 سطر)

أكبر consumer:
- `logic.run_check_cycle(notification_queue)` — كل N دقائق.
- `logic.subscribe_cache_refresh()` — مرة واحدة عند startup.
- `logic.threshold_cache_health()` — observability checks.

السلوك:
- APScheduler cron triggers.
- circuit breaker حول `run_check_cycle` (CR-05).
- `_run_history_cleanup()`، `_run_purge_deletions()` — ليست BL، paths منفصلة.

### 2.2 `modules/cases_db.py:_build_enriched_cases`

```python
from modules import logic
_thr = logic._get_thresholds()
danger_threshold = _thr['danger']
alert_threshold = _thr['alert']
...
case['deadline_status'] = classify(
    case['days_remaining'],
    bool(case.get('exp_date_is_na')),
    danger_threshold,
    alert_threshold,
)
```

`classify` يُسْتَدعى لكل row. `_get_thresholds` يُسْتَدعى مرة per call (cached).

### 2.3 `ui/redesign/table_widget.py`

```python
from utils.deadline_status import DeadlineStatus
from utils import colors
hex_color = colors.get_row_color(status)
```

table tinting per row.

### 2.4 `modules/case_service.py` (potential — needs verification)

likely uses `validate_deadline_value` from date_utils للـ CRUD validation.

### 2.5 `modules/import_validator.py`

uses `to_date`, `clean_deadline` from date_utils for input parsing.

### 2.6 `modules/import_writer.py`

uses `normalize_deadline_field` (M-02 / CF-02 shared with cases_db).

### 2.7 `ui/redesign/record_form.py`

uses `to_date`, `validate_deadline_value` from date_utils for form validation.

### 2.8 `main.py`

```python
# in _setup_services
event_bus.subscribe(Events.MIDNIGHT_RESET_REQUESTED, _on_midnight_reset_requested)
# _on_midnight_reset_requested calls _daily_reset which calls cases_db.atomic_reset_notified
# atomic_reset_notified calls logic.reset_dead_letter()
```

indirect consumer via reset path.

## 3. الـ flow Diagram

```
scheduler ──→ logic.run_check_cycle ──→ get_cases_to_notify ──→ _run_cycle_locked
                                                                       │
                                                                       ├─→ cases_db.get_all_with_status
                                                                       │   (which calls _build_enriched_cases)
                                                                       │
                                                                       ├─→ _get_thresholds (cached)
                                                                       │
                                                                       ├─→ _should_notify (decision table)
                                                                       │
                                                                       ├─→ cases_db.mark_notified_batch
                                                                       │
                                                                       └─→ notification_queue.put_nowait

cases_db._build_enriched_cases ──→ classify(days, is_na, thresholds)

UI table_widget ──→ colors.get_row_color(status)

import_validator ──→ to_date, clean_deadline
import_writer    ──→ normalize_deadline_field
record_form      ──→ to_date, validate_deadline_value

main.py daily reset ──→ cases_db.atomic_reset_notified ──→ logic.reset_dead_letter
```

## 4. الـ Boundaries

### 4.1 Consumers يَعرفون عن BL
- `scheduler` يَعرف عن `logic.run_check_cycle` API.
- `cases_db._build_enriched_cases` يَعرف عن `logic._get_thresholds` و `classify`.
- UI يَعرف عن `colors.get_row_color`.
- import paths يَعرفون عن date_utils functions.

### 4.2 BL يَعرف عن Repositories (الكسر الكبير)
- `logic.py` ← `from modules import cases_db, settings_db`.
- `logic.py` ← `from modules import database` (lazy، لـ dead-letter persistence).

تُفصَّل في 11.

### 4.3 Cross-cutting consumed by BL
- `utils/event_bus` — colors و logic.
- `utils/write_lock` — logic.py.
- `utils/setting_keys` — كل الطبقة.

## 5. الـ APIs المُسْتَهْلَكة

### 5.1 من `logic.py`
- `run_check_cycle(notification_queue)` — public.
- `subscribe_cache_refresh()` — startup wiring.
- `_get_thresholds()` — internal but consumed by cases_db.
- `threshold_cache_health()` — observability.
- `reset_dead_letter()` — daily reset.

### 5.2 من `deadline_status.py`
- `classify(days, is_na, danger, alert)` — public pure function.
- `DeadlineStatus` enum — used everywhere.

### 5.3 من `date_utils.py`
- `to_date(value)`، `clean_deadline(value)`، `days_remaining(d)`.
- `validate_deadline_value(value)`.
- `normalize_deadline_field(fields, col)`.
- `utc_now_iso()`، `today_local_iso()`، `utc_filename_stamp()`.

### 5.4 من `colors.py`
- `set_settings_reader(fn)` — startup injection.
- `subscribe_cache_refresh()` — startup wiring.
- `get_row_color(status)` — public hot path.

## 6. ملاحظات

### 6.1 scheduler.py = خارج BL، داخل Application Services
scheduler يَستدعي logic لكنه لا يَنتمي لـ BL. cron management + circuit breaker + retry policy = Application Service concerns.

### 6.2 cases_db's `_build_enriched_cases` = ironic
يَستهلك `classify` (BL pure)، لكنه نفسه في Repository. computed fields في Repository = anti-pattern (تُفَصَّل في Database/current).

### 6.3 imports تَكشف الـ "fat layer" reality
الـ Domain Logic موَزَّع:
- `logic.py` (أكبر سهم).
- `cases_db._build_enriched_cases` (computed fields).
- `cases_db._validate_case_fields` (validation rules).
- `import_validator` (parsing rules).
- `record_form._validate_fields` (UI-level checks).

كل واحد يُكَرِّر بعض القواعد. true Business Logic layer would consolidate.

## 7. الدليل المختصر

- 8+ consumers across modules + ui + main.
- scheduler = main caller of run_check_cycle.
- cases_db = caller of classify + _get_thresholds.
- UI = caller of get_row_color.
- import paths = callers of date_utils.
