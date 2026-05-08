# 11 — Known Issues — Active (Business Logic)

## 1. الغرض

مشاكل حالية مَعروفة في BL. لم تُحلّ بعد. توصيف فقط.

## 2. KNOWN LIMITATIONs / TRIPWIREs / TODOs (من الكود)

### 2.1 EXPIRED branch design REJECTED proposals
موَثَّق في `_should_notify` docstring (audit 2026-04-19، GOOD.md):
- "grace window" silencing rejected.
- "EXPIRED tier" rejected.

> Tripwire: لو user reports "too many expired notifications"، do **NOT** add grace window. consider improving `notify_expired` toggle UX.

### 2.2 partial-retry path REJECTED (L-6 design note)
لو 95/100 marked successfully، الـ 5 raised → entire cycle aborts. partial-success path rejected intentionally.

> Tripwire: لو "delayed cycle" frequency reports surface، consider partial-retry بدلاً من cycle abort.

### 2.3 hardcoded prefix patterns في date_utils
"Due:"، "NEW DEADLINE:"، إلخ. لا configurable.

> Tripwire: لو import support reports "wrong prefix" frequency، add configurable prefix list.

### 2.4 hardcoded Arabic month names
نيسان، أبريل، إلخ. لا locale support beyond Arabic + English.

### 2.5 Two-digit year cutoff hardcoded (1970/2069)
لو app يَستمر بعد 2069، interpretation تَنكسر.

### 2.6 `_INCONSISTENCY_SEEN` set in deadline_status.py
bounded 1000. cleared على process restart فقط. لو user fixes inconsistency بعد warning، next session يَكشف ثانية.

### 2.7 stale generation warning dedup ad-hoc
`_last_stale_generation_warned: tuple[old, new]` single-pair dedup. 3 distinct drifts → second re-logs.

### 2.8 Persist failures swallowed at debug level
`_dead_letter_persist_*` swallow on exception، log at debug. لو DB consistently broken، dead-letter لا يَنجو الـ restart بصمت.

### 2.9 No metrics on dead-letter health
hit rate، saturation، delivery success — غير مُتاحة.

### 2.10 Cycle straddling midnight = full re-evaluation
F-03 detected → discard candidates. simple but coarse — لو 1000 candidates، all dropped.

### 2.11 Repeat mode complications
- `_run_cycle_locked` branches في repeat_mode.
- Batch 07 / Snake.md 6.15 added belt-and-braces.
- coupling مع dead-letter logic.

### 2.12 No cache statistics for thresholds
`threshold_cache_health` shows generation, لكن hit/miss rates غير مُتاحة.

### 2.13 RLock re-entrancy = invisible
`_thresholds_lock = RLock`. caller can recursively acquire. invisible bug if developer relies on it.

### 2.14 Excel serial detection = heuristic (F-039)
median_year < 1970 = suspicious. legitimate historic data flagged.

### 2.15 DD/MM ambiguity silent
`02/03/2026` → 2 March. user may mean March 2 (US). silent.

### 2.16 Hex color validation absent in colors.py
malformed colors get through. settings_window must validate UI-side.

### 2.17 5-status enum hardcoded
لو `DeadlineStatus` extended (e.g. EXPIRED_LONG)، multiple files need updates:
- `deadline_status.py` (enum + classify).
- `colors.py` (DEFAULTS + KEY_MAP).
- `setting_keys.ColorKeys`.
- `_should_notify` decision table.
- table_widget `_STATUS_SORT_ORDER`.

### 2.18 No partial threshold update support
4-key snapshot atomic. لو only `notify_expired` changed، still re-fetches all 4.

### 2.19 Dead-letter no expiration / TTL
ids stay until midnight reset أو drain. case deleted → id stays in DB ~24 hours.

### 2.20 No exponential back-off for retries
every cycle retries failed cases. لو 1000 cases failed، 1000 retried each cycle.

### 2.21 `_should_notify` unknown enum L-5
fail-safe (return False) + ERROR log. relies on developer noticing log.

### 2.22 `notify_expired` silences ALL expired
blunt instrument. cannot silence specific case.

### 2.23 NTP drift not addressed
host clock drift can invert ordering of UTC events. logs may show "B before A".

### 2.24 Time convention violations not enforced
3-tier convention documented in docstring فقط. typo doesn't fail at runtime.

### 2.25 Cross-layer contracts silent
F-011 (mark_notified_batch raises) = silent. لو developer changes cases_db return-status، logic block silently breaks.

## 3. مشاكل بنيوية

### 3.1 الحجم
- `logic.py`: 1,029 سطر — monolithic.
- `date_utils.py`: 811 سطر — 12+ formats.

### 3.2 لا فَصل بين Rules و Orchestration
`logic.py` يَخلط Domain Logic + Orchestration + Caching + Persistence. clear split غائب. الشكل التنفيذي للحَل مَفتوح في `future/`.

### 3.3 Domain ← Repository imports
`logic ← cases_db, settings_db`. circular مع `cases_db._build_enriched_cases`.

### 3.4 Schema awareness في BL
`notification_dead_letter` table SQL كُتِب في `logic.py`.

### 3.5 No automated tests for cycle integrity
multi-stage cycle. failure paths complex. tests exist but coverage unclear.

### 3.6 Module-level globals
`_cached_thresholds`، `_dead_letter`، `_INCONSISTENCY_SEEN`. testing requires setup/teardown.

### 3.7 Hidden implicit contracts
- F-011 mark_notified_batch raises.
- Lock ordering write_lock → cycle_lock.
- Reset chain ordering.
- M-01 cache shared with cases_db.

documented in code comments فقط.

### 3.8 No internationalization
Arabic months hardcoded. dates user-facing displays لا تَتغير لـ locale.

## 4. Tripwires موَثَّقة

من الكود:
- "DO NOT REFACTOR mark_notified_batch to return a status code without also updating this block" (F-011 contract).
- "DO NOT add grace window" (EXPIRED audit 2026-04-19).
- "DO NOT chain `'localtime' → '-N days' → 'utc'`" (Batch 03 / Snake.md 6.2).

## 5. Gaps في التوثيق

- Tests integrity للـ cycle (multi-stage failure paths).
- circuit_breaker.py interaction مع run_check_cycle.
- scheduler.py protected_cycle wrapper.
- reset chain timing constraints.
- per-locale month support gaps.

## 6. Documentation gaps في الكود

- L-6 design note (partial-retry rejection) referenced لكن full reasoning في external GOOD.md.
- 2026-04-23 contract (generation guard) أُضيف لكن لا centralized doc.
- HI-2 hook contract documented في settings_db، logic depends silently.

## 7. الخلاصة

25 مشكلة active موَثَّقة + 8 مشاكل بنيوية + 3 tripwires.
معظم الـ active issues = config rigidity أو missing observability.
الـ structural issues = monolithic + Domain ← Repo coupling — تُعالَج في `future/`.
