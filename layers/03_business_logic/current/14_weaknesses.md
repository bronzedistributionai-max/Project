# 14 — Business Logic Weaknesses

## 1. الغرض

ما يَجعَل الـ BL الحالية صعبة أو هشّة. توصيف فقط، لا future design.

## 2. الـ Coupling Issues (الأخطر)

### 2.1 Domain ← Repository (logic ← cases_db، settings_db)
- `logic.py:42` ← `from modules import cases_db, settings_db`.
- yes circular مع cases_db._build_enriched_cases.
- يَمنع testing logic بمعزل.

### 2.2 Domain ← Engine direct (dead-letter persistence)
- `from modules import database` للـ `notification_dead_letter` SQL.
- BL writes raw SQL.
- BL يَملك schema awareness.

### 2.3 Domain ← Repository internal lock (cycle_lock)
- `cases_db._cycle_lock` exposed.
- coupling tight cross-layer.

### 2.4 cases_db._build_enriched_cases ← logic (lazy)
- Repository ← Domain (circular).
- managed via lazy imports.
- fragile.

### 2.5 لا فَصل بين Rules و Orchestration
`logic.py` يَخلط:
- Pure rules.
- Threshold cache (infrastructure).
- Dead-letter management (infrastructure).
- Cycle orchestration.

→ "fat module" anti-pattern. الشكل التنفيذي للحَل مَفتوح في `future/`.

## 3. Code Structure Issues

### 3.1 logic.py monolithic
1,029 سطر يَخلط 4+ مسؤوليات.

### 3.2 date_utils.py monolithic
811 سطر، 12+ formats parsing logic.

### 3.3 Module-level globals
- `_cached_thresholds`، `_cached_thresholds_generation`، `_thresholds_lock`.
- `_dead_letter`، `_dead_letter_lock`، `_dead_letter_persist_lock`.
- `_INCONSISTENCY_SEEN`.
- `_settings_reader`، `_cache` (colors).

testing requires setup/teardown.

### 3.4 Hidden contracts
- F-011 mark_notified_batch raises (silent contract).
- Lock ordering write_lock → cycle_lock.
- Reset chain ordering (atomic_reset_notified → reset_dead_letter post-commit).
- M-01 cache shared with cases_db.
- Time conventions documented في docstring فقط.

documented في code comments. typo doesn't fail at runtime.

### 3.5 No type-safety on time conventions
3-tier (UTC، local، julianday) all stored as TEXT. compiler can't catch wrong-convention writes.

### 3.6 No type-safety on classify inputs
- `days: int | None`.
- `is_na: bool`.
- `danger_threshold: int`، `alert_threshold: int`.

caller can pass nonsensical combos. CR-4 clamp helps but doesn't prevent caller errors.

## 4. Configuration Rigidity

### 4.1 Hardcoded prefix patterns في date_utils
"Due:"، "NEW DEADLINE:"، إلخ. لا configurable.

### 4.2 Hardcoded Arabic months
- نيسان، أبريل، إلخ.
- لا locale support beyond Arabic + English.
- Persian، Turkish، Spanish، إلخ → fails.

### 4.3 Two-digit year cutoff hardcoded (1970/2069)
post-2069 لن يَعمل صحيحاً.

### 4.4 5-status enum hardcoded
extending → multiple files need updates (deadline_status، colors، setting_keys、decision table، table_widget sort).

### 4.5 4-key threshold snapshot hardcoded
new threshold = code change in `_THRESHOLD_KEYS` + `_read_thresholds_snapshot`.

### 4.6 EXPIRED toggle blunt
`notify_expired` silences ALL expired. cannot silence specific case.

### 4.7 No per-status snooze
user can't snooze specific case ("not until next month").

## 5. Robustness Concerns

### 5.1 Persist failures swallowed at debug
`_dead_letter_persist_*` log at debug. لو DB consistently broken، dead-letter لا يَنجو الـ restart بصمت.

### 5.2 Stale generation warning dedup ad-hoc
single tuple — 3rd distinct drift re-logs.

### 5.3 RLock re-entrancy invisible
recursive acquire لا يُفَعِّل deadlock detection. invisible bug if developer relies on it.

### 5.4 No metrics on dead-letter health
hit rate، saturation، delivery success — غير مُتاحة.

### 5.5 No metrics on threshold cache
hit/miss rates، refresh frequency، failure counts — غير مُتاحة.

### 5.6 NTP drift not addressed
host clock drift inverts UTC ordering.

### 5.7 Excel serial heuristic fragile (F-039)
median_year < 1970 = suspicious. legitimate historic data flagged.

### 5.8 DD/MM ambiguity silent
`02/03/2026` → 2 March. user may mean March 2 (US) — silent.

### 5.9 No partial threshold update
4-key snapshot atomic. لو only `notify_expired` changed، still re-fetches all 4.

### 5.10 No exponential back-off for retries
every cycle retries failed cases.

### 5.11 No max retries
ids stay until midnight or success.

### 5.12 Dead-letter no TTL
case deleted → id stays in DB ~24 hours.

### 5.13 Cycle straddling midnight = full re-evaluation
1000 candidates → all dropped.

## 6. Concurrency Issues

### 6.1 Lock chain depth 2 (write_lock → cycle_lock)
not deep but invariant is invisible في caller signature.

### 6.2 Persist lock separate from in-memory lock
2 locks coordinated. invariant must hold (LGC-01).

### 6.3 Two refresh channels (hook + event)
post-write hook (sync) + event_bus (async). dual ownership.

### 6.4 Concurrent _refresh_thresholds_cache
- 2 threads call _get_thresholds simultaneously.
- both see drift.
- both call _refresh.
- first acquires lock، refreshes.
- second acquires، sees fresh، early-exits.
- no harm but wasted work.

## 7. Validation/Quality

### 7.1 Hex color validation absent in colors.py
malformed colors get through.

### 7.2 No live validation of inconsistency state
`is_na=True + days != None` detected في classify but only logged. no UI feedback.

### 7.3 EXPIRED notification toggle = blunt
silences all. user expects per-case OR per-status granularity.

### 7.4 No "deadline approaching" preview
user can't see "if I leave threshold at X، Y cases will fire".

## 8. Structural Limitations

### 8.1 Schedule-driven cycle (no event-driven)
runs on schedule. لو user inserts case mid-day، notification waits until next cycle.

### 8.2 Single notification queue
single queue. لو UI thread stalled، queue grows. CR-03 bounded but loses notifications.

### 8.3 Cycle lock contention
1 cycle at a time. لو cycle takes 10 seconds (slow DB)، midnight reset delayed.

### 8.4 No multi-server coordination
multi-client + single server: server runs cycle. لو 2 servers (HA setup)، both run cycle → double notifications. not supported.

### 8.5 No event sourcing
state mutation via direct UPDATE. لا audit trail of "case-was-classified-X-on-day-Y".

## 9. Documentation Gaps

### 9.1 GOOD.md referenced لكن extern
EXPIRED design rationale في `GOOD.md` (assumed external doc).

### 9.2 Time conventions documented in docstring فقط
no IDE enforcement.

### 9.3 Cross-layer contracts (F-011) silent
documented in code comments. typo doesn't fail at runtime.

### 9.4 No automated tests for cycle integrity walkthrough
multi-stage cycle. unit tests exist for parts. integration tests cover happy path. failure-injection tests mostly missing.

## 10. ملخّص

~32 weakness في 8 فئات. الأكثر إيلاماً:
1. **Domain ← Repository coupling** (boundary violation).
2. **logic.py + date_utils.py monolithic** (testing + maintenance).
3. **Hidden contracts** (F-011، lock ordering، time conventions).
4. **Module-level globals** (testing complexity).
5. **Configuration rigidity** (locales، prefixes، statuses).
6. **No metrics** (dead-letter health، cache stats).
7. **Silent failures** (persist swallow، DD/MM ambiguity).
8. **No type safety** (time conventions، classify inputs).

الـ trade-off: BL handled growing complexity successfully via patches، لكن **technical debt واضح**. الـ behaviors load-bearing (تقرير 13) تَستحق الحفاظ — الـ implementations تُحَسَّم في `future/`.
