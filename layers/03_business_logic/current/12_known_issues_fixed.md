# 12 — Known Issues — Fixed (Business Logic Historical)

## 1. الغرض

bugs تاريخية تم إصلاحها في BL، موثقة بـ markers.

## 2. الـ Marker Taxonomy في BL

| Prefix | المعنى |
|--------|--------|
| `F-NN` / `F-NNN` | Fix marker |
| `M-NN` / `ME-N` | Module/Memory fix |
| `CR-N` | Code review marker |
| `CLI-NN` | Client-related |
| `LGC-NN` | Logic-specific |
| `HI-N` | Hot Improvement |
| `H-N` | Hardening |
| `G-N` | General fix |
| `L-N` | Logic-related |
| `Batch NN / Snake.md X.Y` | Batched cleanup |

## 3. أهم الـ Fixes الموَثَّقة

### 3.1 F-01 / G-1 — Dead-letter mechanism
**المشكلة**: لو `mark_notified_batch` succeed → `queue.put_nowait` raises queue.Full → `unmark_notified_batch` raises → cases silently lost حتى midnight reset.
**الحل**: dead-letter set + retry per cycle + persist v22.
**أين**: `logic.py:83-293`.

### 3.2 CR-4 — Threshold clamp في classify
**المشكلة**: user input thresholds مَكسورة (`alert=0` → `danger=-1` → DANGER unreachable).
**الحل**: clamp invariants `alert>=0`، `danger>=0`، `danger<alert` (with collapse to `danger=0` if `alert==0`).
**أين**: `deadline_status.py:62-97`.

### 3.3 CR-5 — Skip cycle on recoverable DB error
**المشكلة**: scheduler `run_protected_cycle` trips circuit breaker بعد 5 transient hiccups.
**الحل**: `_run_cycle_locked` يَلتقط DatabaseError + ImportValidationError، logs، returns بدون raise.
**أين**: `logic.py:668-682`.

### 3.4 F-001 — Lock ordering write_lock → cycle_lock
**المشكلة**: deadlock مع `_daily_reset` الذي يَأخذ write_lock ثم `atomic_reset_notified` (cycle_lock).
**الحل**: `get_cases_to_notify` يَأخذ write_lock (outer) ثم cycle_lock (inner).
**أين**: `logic.py:656-658`.

### 3.5 F-011 — Cross-layer mark_notified_batch contract
**المشكلة**: tombstone race could bypass detection if cases_db returned status code instead of raising.
**الحل**: explicit "raise on any inability to mark every requested id as LIVE row" contract. cycle aborts on DatabaseError.
**أين**: `logic.py:828-855` (comment) + `cases_db.mark_notified_batch`.

### 3.6 F-03 — Midnight crossing guard
**المشكلة**: cycle starts at 23:59، midnight crosses، candidates stale.
**الحل**: `cycle_date` snapshot + post-fetch comparison. discard stale.
**أين**: `logic.py:795-810`.

### 3.7 F-25 + Batch 07 / Snake.md 6.15 — Repeat mode dead-letter belt-and-braces
**المشكلة**: queue.Full في repeat_mode لم يُسَجِّل dead-letter (relied on auto-retry).
**الحل**: belt-and-braces — dead-letter add حتى في repeat mode.
**أين**: `logic.py:942-958`.

### 3.8 F-006 — Re-add only qualifying ids on no-candidates path
**المشكلة**: dead-letter restored ALL ids even لو no longer qualify (status changed، notified_today=1).
**الحل**: re-apply filters قبل re-add.
**أين**: `logic.py:743-783`.

### 3.9 L-2 — Threshold validation موَقَّع
**المشكلة**: `classify` validation logged warning per-call، dedup set unbounded never cleared.
**الحل**: validation fires once per `_refresh_thresholds_cache` (per settings change).
**أين**: `logic.py:393-409`.

### 3.10 L-3 — Dead-letter snapshot restoration على failure paths
**المشكلة**: snapshot dropped في no-candidates / midnight crossing / queue.Full بدون analysis.
**الحل**: distinguish "deleted/no-longer-qualifies" من "still pending"، re-add only the latter.
**أين**: multiple paths في `_run_cycle_locked`.

### 3.11 L-4 — Refresh failure back-off
**المشكلة**: 1 failed refresh → every reader hammers DB.
**الحل**: 30-second back-off via `_last_refresh_failed_at`.
**أين**: `logic.py:69-71، 470-475`.

### 3.12 L-5 — Unknown DeadlineStatus → fail-safe
**المشكلة**: enum value outside dispatch silently returned False.
**الحل**: ERROR log + return False (fail-safe).
**أين**: `logic.py:594-601`.

### 3.13 L-6 — Partial-retry path rejected
**المشكلة**: 95/100 marks succeed، 5 fail → cycle aborts.
**Design**: rejected partial-retry. all-or-nothing simpler + safer.
**أين**: `logic.py:816-825` (design note comment).

### 3.14 L-7 — Clear deadline warnings on role change
**المشكلة**: `_warned_invalid_deadline` set in cases_db keyed by case_id. لو deadline role changes → set still suppresses warnings against new column.
**الحل**: `column_meta_db.set_essential_role` calls `cases_db._clear_deadline_warnings()` on deadline role change.
**أين**: `column_meta_db.py:906-914`.

### 3.15 CLI-06 — Drain doesn't clear persisted
**المشكلة**: `_dead_letter_drain` cleared both in-memory + DB. crash before successful delivery → ids lost forever.
**الحل**: drain in-memory only. `_dead_letter_persist_remove(confirmed)` AFTER commit.
**أين**: `logic.py:271-286`.

### 3.16 CLI-07 — Inconsistency state detection
**المشكلة**: case marked `is_na=True` بدون مَسْح exp_date silently excluded from notifications.
**الحل**: `classify` detects + WARN log (deduped + bounded).
**أين**: `deadline_status.py:99-126`.

### 3.17 LGC-01 — Persist serialization
**المشكلة**: 2 threads doing `_dead_letter_persist_add` could interleave INSERTs.
**الحل**: `_dead_letter_persist_lock` separate from in-memory lock.
**أين**: `logic.py:90-100، 131، 152، 180`.

### 3.18 HI-2 — Synchronous post-write hooks
**المشكلة**: `event_bus.publish(SETTINGS_CHANGED)` async via `QTimer.singleShot(0)`. scheduler tick reads stale cache.
**الحل**: `register_post_write_hook` synchronous — fires before set_value returns.
**أين**: `logic.py:328-340` (subscriber side) + `settings_db.py` (publisher side).

### 3.19 HI-1 — Refresh failure traceback included
**المشكلة**: settings DB hiccup logged as one-liner، not debuggable.
**الحل**: `logger.warning(..., exc_info=True)`.
**أين**: `logic.py:425-428`.

### 3.20 HI-3 — Partial-fill dead-letter
**المشكلة**: full batch dropped لو near capacity.
**الحل**: insert remaining، log overflow only.
**أين**: `logic.py:233-263`.

### 3.21 H-1 — Reset dead-letter post-commit
**المشكلة**: `atomic_reset_notified` cleared dead-letter قبل commit. لو commit raises → notified_today=1 in DB but dead-letter empty → silent permanent loss.
**الحل**: `reset_dead_letter` called AFTER commit. lo retry safe (idempotent).
**أين**: `cases_db.atomic_reset_notified` (cases_db.py).

### 3.22 H-2 — added_ids dedup
**المشكلة**: dead-letter case + main loop add same case twice (repeat_mode bypasses notified_today).
**الحل**: `added_ids: set[int]` tracker.
**أين**: `logic.py:701-739`.

### 3.23 G-1 — Restore dead-letter on mark failure
**المشكلة**: `mark_notified_batch` raises → dead-letter snapshot lost.
**الحل**: `_dead_letter_add(dead_ids_snapshot)` في exception handler.
**أين**: `logic.py:874-876، 885-887`.

### 3.24 G-5 — Include case ids in error log
**المشكلة**: "failed to mark N cases" — operator can't identify.
**الحل**: include `ids[:50]` cap في log.
**أين**: `logic.py:868-872`.

### 3.25 LO-1 — Centralized DEAD_LETTER_MAX
**المشكلة**: bound scattered.
**الحل**: `setting_keys.DEAD_LETTER_MAX` shared.
**أين**: `logic.py:101-105`.

### 3.26 ME-3 — Centralized threshold defaults
**المشكلة**: defaults duplicated.
**الحل**: `DEFAULT_ALERT_THRESHOLD_DAYS` و `DEFAULT_DANGER_THRESHOLD_DAYS` في `setting_keys`.
**أين**: `logic.py:489-494`.

### 3.27 ME-9 — Event_bus publish failure debug-only
**المشكلة**: shutdown spam لو event_bus dead.
**الحل**: log at debug.
**أين**: `logic.py:973-979، 994-1000`.

### 3.28 M-01 — Shared threshold cache (logic + cases_db)
**المشكلة**: both modules cached thresholds independently.
**الحل**: cases_db imports logic._get_thresholds (lazy).
**أين**: `cases_db.py:1194-1197`.

### 3.29 M-02 / CF-02 — Single source for normalize_deadline_field
**المشكلة**: `cases_db._normalize_deadline_fields` و `import_writer` divergent.
**الحل**: shared via `utils/date_utils.normalize_deadline_field`.
**أين**: `date_utils.py` + `cases_db.py:191-204` + `import_writer.py:124-126`.

### 3.30 Batch 03 / Snake.md 2.12، 6.2 — Time conventions
**Documentation**: 3-tier UTC/local/julianday. NEVER chain localtime → -N days → utc.
**أين**: `date_utils.py` docstring lines 25-57.

### 3.31 Issue 012 — UTC filename stamps
**المشكلة**: DST fall-back duplicates filenames.
**الحل**: `utc_filename_stamp` returns UTC.
**أين**: `date_utils.py:85-103`.

### 3.32 Batch 07 / Snake.md 6.6 — Persisted dead-letter
**المشكلة**: in-memory dead-letter lost on restart.
**الحل**: `notification_dead_letter` table (v22 migration) + hydrate.
**أين**: `logic.py` + `database.py` v22 migration.

### 3.33 F-039 — Date column detection
**المشكلة**: SQLite Excel-serial converts small ints as 1900-01-XX silent.
**الحل**: `DetectedDateColumn` heuristics + user confirmation in import.
**أين**: `import_window.py` (uses `date_utils` heuristics).

### 3.34 EXPIRED design (audit 2026-04-19، F-09-withdrawn)
**Context**: proposed grace window for old expired cases.
**Decision**: REJECTED. "nag every day until I act".
**أين**: `logic.py:546-572` (design comment) + `GOOD.md`.

### 3.35 2026-04-23 contract — Generation guard correctness boundary
**المشكلة**: relying on hooks/events alone للـ cache freshness was fragile.
**الحل**: `settings_db.get_generation()` comparison في `_get_thresholds`.
**أين**: `logic.py:308-315` (comment).

## 4. ملخّص

35+ marker موَثَّق في BL. الأنماط الأهم:
- **Atomicity**: F-001، F-011، C-1، LGC-01.
- **Failure recovery**: F-01، G-1، CLI-06، L-3، L-4.
- **Cache correctness**: M-01، HI-1، HI-2، HI-3، 2026-04-23.
- **Design decisions**: L-6 partial-retry rejected، EXPIRED unlimited (2026-04-19).
- **Validation**: CR-4 clamp، L-2 once-per-change، CLI-07 inconsistency.
- **Time conventions**: Batch 03، Issue 012.
- **Persistence**: Batch 07 / Snake.md 6.6 (v22 dead-letter).

## 5. ملاحظات للمستقبل

كل bug تاريخي = invariant خفي يَنتقل سلوكياً. الـ implementations تُحَسَّم في future/. لكن الـ guarantees:
- "DB-first ordering = no double notification".
- "All-or-nothing batch = no partial state".
- "Lock ordering = no deadlock".
- "Dead-letter persists = restart-safe".
- "Threshold cache = generation-guarded".
- "Pure classify = thresholds clamped".
- "Cycle on recoverable error = skip، not raise".
- "Inconsistency state = warn، not silent".
- "EXPIRED = unlimited by design".
- "Time conventions = 3-tier strict".
