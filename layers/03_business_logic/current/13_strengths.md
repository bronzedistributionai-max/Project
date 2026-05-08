# 13 — Business Logic Strengths

## 1. الغرض

ما يَعمل بشكل صحيح في BL ويَستحق الحفاظ عليه كسلوك أو ضمان (لا كتنفيذ).

## 2. السلوكيات والضمانات

### 2.1 Pure classify function (`deadline_status.py`)
- 0 dependencies (stdlib only).
- pure function: same inputs → same output دائماً.
- 5-state enum بـ canonical ordering.
- threshold clamp invariants (CR-4).

### 2.2 No double notification invariant (load-bearing)
combinations of:
- DB-first ordering في cycle.
- All-or-nothing `mark_notified_batch` (F-011).
- Dead-letter dedup + retry.
- `added_ids` set في cycle (H-2).

worst case = "delayed by one cycle"، never "double".

### 2.3 EXPIRED unlimited by design (audit 2026-04-19)
- explicit user-facing contract: "nag every day until I act".
- 3 explicit user actions to silence.
- "grace window" rejected with documented reasoning.
- preserves the app's purpose: prevent forgetting deadlines.

### 2.4 Lock ordering invariant (F-001)
write_lock → cycle_lock. inverse = deadlock with `_daily_reset`.

### 2.5 Threshold cache with generation guard (M-01 + 2026-04-23 contract)
- shared cache between logic + cases_db.
- post-write hook (HI-2) = synchronous primary.
- event_bus = secondary defensive.
- generation comparison = correctness boundary.
- self-heal on drift.
- atomic snapshot (3-attempt retry).
- back-off على failures.
- extreme fallback to defaults.

### 2.6 Dead-letter mechanism (F-01 + Batch 07 / Snake.md 6.6)
- in-memory + persisted.
- survives process restart.
- bounded set.
- partial fill على near-capacity (HI-3).
- separate persist lock (LGC-01).
- delivery confirmation pattern (CLI-06).
- midnight reset (synchronized).

### 2.7 Multi-stage cycle resilience
6 protection layers في `_run_cycle_locked`:
1. Skip on recoverable DB error (CR-05).
2. Snapshot date for midnight crossing (F-03).
3. Drain dead-letter into snapshot.
4. Filter cases (notified、N/A、is_monitored).
5. Re-evaluate dead-letter on no-candidates (L-3 + F-006).
6. Rollback marks on queue full (C-1).

### 2.8 Clean modules (date_utils + deadline_status)
- `date_utils.py` & `deadline_status.py` = no imports from modules/.
- consumers free to use without coupling concerns.

### 2.9 Defensive date parsing (`to_date`)
- 12+ formats supported.
- never raises on garbage.
- preserves original on failure.
- clear DD/MM/YYYY product decision.
- Arabic + English month support.
- Excel serial number handling.

### 2.10 Time conventions explicit (Batch 03)
- 3-tier UTC/local/julianday documented.
- DST-safe filenames (Issue 012).
- format invariants (matches SQLite native).
- anti-pattern documented (NEVER chain localtime → -N days → utc).

### 2.11 Single source of truth for normalization (M-02)
`normalize_deadline_field` shared by cases_db + import_writer.

### 2.12 Color cache cosmetic exception (2026-04-23)
- deliberate trade-off: hot render path no generation probe.
- never returns None (double safety net).
- DI keeps utils/ framework-independent.
- in-place dict update preserves reference.

### 2.13 Inconsistency detection (CLI-07)
- `classify` detects `is_na=True + days != None`.
- WARN log + dedup + bounded.
- prevents silent notification loss.

### 2.14 Cross-layer contracts pinned by tests
- F-011 cross-layer contract documented + tested.
- `tests/test_F011_mark_notified_tombstone.py`.

### 2.15 Skip cycle on recoverable error (CR-05)
- DatabaseError + ImportValidationError caught.
- logs، doesn't re-raise.
- circuit breaker not tripped by transient hiccups.

### 2.16 Configurable thresholds via DB
- 4 settings (`ALERT_THRESHOLD`، `DANGER_THRESHOLD`، `NOTIFY_EXPIRED`، `REPEAT_NOTIFICATIONS`).
- user-customizable via Settings UI.
- centralized defaults (ME-3).

### 2.17 Repeat mode supported
- `notify_expired` toggle.
- `repeat_notifications` toggle.
- belt-and-braces dead-letter (Batch 07 / Snake.md 6.15).

### 2.18 Threshold cache health observability
`threshold_cache_health()` returns has_cache、gen، stale، age. observation-only (no side effects).

### 2.19 Partial fill على dead-letter (HI-3)
- defeats nothing — fills as many as possible.
- log overflow only.

### 2.20 Generation snapshot atomicity (3-retry)
4-key threshold reads under same generation. retry لو drift detected.

### 2.21 Logger discipline
- L-2: validate once per refresh، not per classify.
- ME-9: event_bus failures at debug (avoid shutdown spam).
- HI-1: refresh failures with traceback (debuggable).
- L-5: unknown enum at ERROR (fail-safe).
- G-5: case ids included in error log (operator can identify).

### 2.22 Reset chain idempotency
`atomic_reset_notified` + `reset_dead_letter` ordering. atomic via cycle_lock.

### 2.23 Cleared on midnight (atomic)
- `notified_today=0` for all live cases.
- `LAST_RESET_DATE` updated.
- dead-letter cleared.
- all in single transaction.

### 2.24 SCH-01 idempotent guard
- `atomic_reset_notified` checks LAST_RESET_DATE INSIDE BEGIN IMMEDIATE.
- two callers (Qt tick + APScheduler cron) compete safely.

### 2.25 Defensive clamp (Tombstones excluded from reset)
`UPDATE cases SET notified_today = 0 WHERE deleted_at IS NULL` (Batch 01 / Snake.md 2.9).

### 2.26 H-1 reset ordering
clear dead-letter AFTER commit. لو commit raises، dead-letter retains ids → next cycle delivers.

### 2.27 Logger context-rich
- function names، case ids، threshold values، attempt counts.
- enables ops debugging without grep'ing DB.

### 2.28 Threshold keys filter
`_THRESHOLD_KEYS` frozenset. hook fires only for relevant keys.

### 2.29 Defensive parsing on dead-letter persist
swallowed exceptions، logs at debug. cycle never aborts due to persist.

### 2.30 No silent miss
unknown enum (L-5)، inconsistent state (CLI-07)، threshold mismatch (L-2) all loud + logged.

## 3. ملخّص نقاط القوة

30 سلوك load-bearing. الأنماط الأقوى:
- **Atomicity discipline** (F-011، F-001، C-1).
- **Failure recovery** (F-01، G-1، CLI-06، L-3).
- **Pure rules** (deadline_status، classify).
- **Cache correctness** (generation guard، snapshot retry، self-heal).
- **Time conventions** (3-tier strict، DST-safe).
- **Defensive parsing** (date_utils).
- **Loud failures** (L-5، CLI-07، L-2).
- **Dependency inversion via DI** (colors).
- **Logger discipline** (right level for right thing).
- **Cross-layer contracts** (pinned by tests).

الـ "stack" يَكشف عن **production-hardened business logic** — كل safety measure له marker تاريخي يَشرحه.
