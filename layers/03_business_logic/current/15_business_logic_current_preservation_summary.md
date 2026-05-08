# 15 — Business Logic / current — Preservation Summary + Closure Note

> **هذا الملف هو أهم ملف لكاتب `future/`.**
> ليس مجرد تجميع للتقارير 01–14 — هو **filter قرار**: ماذا يَنتقل سلوكياً، وماذا يُتْرَك للحسم في `future/`.

---

## 0. ملاحظة الملكية (Cross-Layer Guarantees)

بعض الضمانات في هذا التقرير **لا تَملكها BL وحدها** — هي عُقود مُتَّقاسَمة:

| الضمان | المالك الفعلي | علاقة BL |
|--------|----------------|----------|
| Lock ordering `write_lock → cycle_lock` (F-001) | Cross-cutting (utils/write_lock + cases_db) | BL مُستَهلِك — يَجِب أن يَحترم الترتيب |
| All-or-nothing `mark_notified_batch` (F-011) | Repository (cases_db) | BL يَعتمد على contract — أي تَغيير cases_db يَكسر BL |
| Threshold cache shared (M-01) | Repository + Domain (cases_db ↔ logic) | circular bidirectional — مُلكية مُشتَرَكة |
| Dead-letter persistence schema (v22) | Engine (database.py migration) | BL يَكتب SQL مباشرة — كسر حدود |
| Reset chain ordering (atomic_reset_notified → reset_dead_letter) | Repository (cases_db) + BL | BL مُستَهلِك للـ atomic operation |
| `notify_expired` toggle semantics | Settings (settings_db) + BL | BL يُفَسِّر، Settings يَخزُن |

**القاعدة في `future/`**: كل ضمان مُتَّقاسَم يَجِب أن يَكون مَملوكاً لطبقة واحدة و معبَّراً عنه كـ contract صريح، أو مَحفوظاً بترتيب وحيد عبر الطبقات.

---

## 1. الـ Invariants التي يَجِب أن تَنتقل سلوكياً

### 1.1 Pure Classify (`deadline_status.py`)
- **Same inputs → same output** دائماً.
- **Threshold clamp invariants** (CR-4):
  - `alert >= 0`، `danger >= 0`.
  - `danger < alert` (مع collapse to `danger=0` لو `alert==0`).
- **5-state enum** بـ canonical ordering: `NA | EXPIRED | DANGER | WARNING | SAFE`.
- **0 dependencies** (stdlib only).
- **Inconsistency detection** (CLI-07): `is_na=True + days != None` → WARN log + dedup + bounded.

> الـ implementation الحالي accepted كـ role model. الشكل قد يَتغير، لكن الـ contract pure + clamp + bounded inconsistency detection **يَنتقل**.

### 1.2 Notification Cycle Invariants
- **No double notification** (load-bearing): combinations of:
  - DB-first ordering في cycle (mark→queue، not queue→mark).
  - All-or-nothing `mark_notified_batch` (F-011).
  - Dead-letter dedup + retry.
  - `added_ids` set في cycle (H-2).
  - **worst case = "delayed by one cycle"، never "double"**.
- **Lock ordering** (F-001): `write_lock (outer) → cycle_lock (inner)`. Inverse = deadlock مع `_daily_reset`.
- **Skip cycle on recoverable error** (CR-05): `DatabaseError + ImportValidationError` → log، no raise. Circuit breaker لا يُتَرَك.
- **Cycle straddling midnight** (F-03): `cycle_date` snapshot + post-fetch comparison → discard stale candidates.
- **Reset chain idempotency**: `atomic_reset_notified` + `reset_dead_letter` ordering. Atomic via cycle_lock.
- **SCH-01 idempotent guard**: `LAST_RESET_DATE` checked INSIDE `BEGIN IMMEDIATE`. Two callers (Qt tick + APScheduler cron) compete safely.
- **Tombstones excluded from reset** (Batch 01 / Snake.md 2.9): `WHERE deleted_at IS NULL`.

### 1.3 Dead-Letter Mechanism
- In-memory + persisted (v22 migration).
- **Survives process restart** — hydration على bootstrap.
- **Bounded set** (DEAD_LETTER_MAX).
- **Partial fill على near-capacity** (HI-3) — لا drop الكامل.
- **Separate persist lock** (LGC-01) — independent من in-memory lock.
- **Delivery confirmation pattern** (CLI-06): drain in-memory، ثم `_dead_letter_persist_remove(confirmed)` AFTER commit.
- **Reset post-commit** (H-1): `reset_dead_letter` بعد commit. لو commit raises → ids retained → next cycle يُسَلِّم.
- **Belt-and-braces في repeat mode** (Batch 07 / Snake.md 6.15).
- **Re-add only qualifying ids على no-candidates path** (F-006).

### 1.4 Threshold Cache
- **Generation guard** (M-01 + 2026-04-23 contract): `settings_db.get_generation()` comparison في `_get_thresholds`. Drift → `_refresh_thresholds_cache`.
- **Atomic snapshot** (3-attempt retry) — 4 keys read under same generation.
- **Self-heal على drift** — invalidate + refresh.
- **Back-off على failures** (L-4) — 30-second cool-down.
- **Extreme fallback to defaults** — لو DB كاملاً مَكسور.
- **Synchronous post-write hook** (HI-2) — primary path.
- **Event_bus secondary defensive** — backup channel.
- **Validation once-per-refresh** (L-2) — لا spam logs.
- **Refresh failure traceback included** (HI-1) — debuggable.

### 1.5 EXPIRED Unlimited By Design
- **Explicit user-facing contract** (audit 2026-04-19): "nag every day until I act".
- **3 explicit user actions** to silence: turn off `notify_expired`، disable monitoring، delete case.
- **"Grace window" rejected** + documented reasoning في `_should_notify` docstring.
- **"EXPIRED tier" rejected** — preserves app's purpose.
- **Tripwire**: لو user reports "too many expired notifications"، do **NOT** add grace window. consider improving `notify_expired` toggle UX (per-case، per-status، snooze).

### 1.6 DD/MM/YYYY Ambiguity Policy
- **DD/MM/YYYY** — locale convention (Arabic + European).
- `02/03/2026` → 2 March (NOT March 2).
- **Silent**: لا warning للـ user. policy decision documented.
- **Tripwire**: لو user reports unexpected dates، DO NOT switch to MM/DD silently. Add UI hint أو explicit toggle.

### 1.7 Time Conventions (3-Tier)
- **UTC events**: `created_at`، `updated_at`، logs، notifications.
- **Local concepts**: "today"، midnight reset، display.
- **Julianday math**: retention, stable arithmetic.
- **DST-safe filenames** (Issue 012): `utc_filename_stamp` returns UTC.
- **Format invariants**: matches SQLite native (`'YYYY-MM-DD HH:MM:SS'`).
- **Anti-pattern documented** (Batch 03 / Snake.md 6.2): NEVER chain `'localtime' → '-N days' → 'utc'`.

### 1.8 Defensive Date Parsing
- **12+ formats supported**.
- **Never raises على garbage** — preserves original on failure.
- **Arabic + English month support** (نيسان، أبريل، إلخ).
- **Excel serial number handling** (F-039): median heuristic.
- **DD/MM/YYYY clear policy**.

### 1.9 Color Cache Cosmetic Exception
- **Hot render path no generation probe** — deliberate trade-off (2026-04-23).
- **Never returns None** — double safety net (DEFAULTS fallback).
- **DI keeps utils/ framework-independent** — `set_settings_reader(fn)`.
- **In-place dict update preserves reference** — view consumers see live values.
- **Subscribes SETTINGS_CHANGED** for invalidation.

### 1.10 Single Source for Normalization
- **`normalize_deadline_field`** (M-02) shared by cases_db + import_writer.
- **Centralized defaults** (ME-3): `DEFAULT_ALERT_THRESHOLD_DAYS` + `DEFAULT_DANGER_THRESHOLD_DAYS` + `DEAD_LETTER_MAX` (LO-1) في `setting_keys`.

### 1.11 Logger Discipline
- **L-2**: validate once per refresh، not per classify.
- **ME-9**: event_bus failures at debug (avoid shutdown spam).
- **HI-1**: refresh failures with traceback (debuggable).
- **L-5**: unknown enum at ERROR (fail-safe).
- **G-5**: case ids included in error log (operator can identify).
- **No silent miss**: unknown enum، inconsistent state، threshold mismatch all loud + logged.

### 1.12 Cross-Layer Contracts Pinned by Tests
- **F-011** mark_notified_batch raises (silent contract documented + tested في `tests/test_F011_mark_notified_tombstone.py`).
- **L-7** clear deadline warnings on role change.

---

## 2. الـ Behaviors المَطلوب الحفاظ عليها (Observable Contract)

| السلوك | المصدر | التقرير |
|--------|--------|---------|
| classify(days, is_na, thresholds) → DeadlineStatus | `deadline_status.py` | 02 |
| run_check_cycle() → no double notification ever | `logic._run_cycle_locked` | 03 |
| `_should_notify` decision table per (status × notify_expired × repeat_notifications × notified_today) | `logic._should_notify` | 03 |
| Threshold cache hit/miss/refresh transparent to caller | `logic._get_thresholds` | 04 |
| Dead-letter survives restart | `logic._hydrate_dead_letter` | 05 |
| `to_date(value)` → datetime|None، never raises | `date_utils.to_date` | 06 |
| `clean_deadline(value)` → normalized string | `date_utils.clean_deadline` | 06 |
| `days_remaining(deadline)` → int|None | `date_utils.days_remaining` | 06 |
| `get_row_color(status)` → hex string، never None | `colors.get_row_color` | 08 |
| Cycle skips على recoverable DB error | `logic._run_cycle_locked` exception block | 03 |
| Midnight reset atomic + idempotent | `cases_db.atomic_reset_notified` (مُستَهلَك من logic) | 03 |

---

## 3. أنماط لا تَنتقل بشكلها الحالي (Anti-Patterns To Refactor)

> هذه ليست قرارات للـ `future/` — لكنها **مرشحة للحسم**. الشكل التنفيذي مفتوح.

### 3.1 Domain ← Repository imports
`logic.py:42` يَستورد `cases_db, settings_db`. اتجاه معكوس.
- **مرشح للحسم**: عقد/وسيط واضح بين Business Logic وPersistence. الشكل التنفيذي مَفتوح.
- **التَحدي**: circular مع `cases_db._build_enriched_cases` (lazy import M-01).

### 3.2 logic.py monolithic (1,029 lines)
يَخلط 4+ مسؤوليات: pure rules + threshold cache + dead-letter management + cycle orchestration.
- **مرشح للحسم**: فَصل المسؤوليات. الشكل التنفيذي مَفتوح.
- **التَحدي**: shared state (globals)، lock ordering، test setup.

### 3.3 BL writes raw SQL (Engine direct)
`logic.py` يَستورد `database` للـ `notification_dead_letter` SQL.
- **مرشح**: queue infrastructure مَملوكة لـ infrastructure layer. BL يُسَلِّم intent، layer يَكتب SQL.

### 3.4 Module-level globals
`_cached_thresholds`, `_dead_letter`, `_INCONSISTENCY_SEEN`, `_settings_reader` — testing requires setup/teardown.
- **مرشح**: scoped state (instance، context manager، DI).

### 3.5 Hidden cross-layer contracts
F-011 (mark_notified_batch raises)، lock ordering، reset chain — all silent.
- **مرشح**: explicit interface (Protocol، abstract base، typed contract).

### 3.6 Circular cases_db ↔ logic
M-01 cache shared via lazy imports.
- **مرشح**: shared cache layer منفصل، أو dependency inversion.

### 3.7 Schema awareness في BL
`notification_dead_letter` table SQL في `logic.py`.
- **مرشح**: BL يَملك queue intent، Engine يَملك schema.

### 3.8 No type-safety
- Time conventions documented في docstring فقط.
- 3-tier (UTC، local، julianday) all stored as TEXT.
- `classify` accepts `int | None`، `bool` دون wrapper types.
- **مرشح**: NewType، Literal، typed dataclasses.

### 3.9 Hardcoded configurations
- prefix patterns ("Due:"، "NEW DEADLINE:"، إلخ).
- Arabic months (نيسان، أبريل، إلخ).
- Two-digit year cutoff (1970/2069).
- 5-status enum hardcoded.
- 4-key threshold snapshot hardcoded.
- **مرشح**: locale tables، configuration injection.

### 3.10 Coarse cycle granularity
- Schedule-driven only (no event-driven).
- Single notification queue (CR-03 bounded).
- Cycle lock contention (1 cycle at a time).
- No multi-server coordination.
- **مرشح**: event-driven candidates + distributed coordination (لو HA يُطلب).

---

## 4. Trade-offs المَحسومة في current (لا تُعاد المُساوَمة)

### 4.1 EXPIRED unlimited (audit 2026-04-19)
- **القرار**: nag every day until I act.
- **البديل المرفوض**: grace window، EXPIRED tier.
- **الحفاظ**: المَنطق يَنتقل. الـ UX قد يَتَحَسَّن (per-case snooze) بدون كسر "unlimited by design".

### 4.2 Partial-retry rejected (L-6)
- **القرار**: All-or-nothing batch. 95/100 succeed → 5 fail → cycle aborts.
- **السبب**: simpler + safer. partial-success state ambiguous.
- **الحفاظ**: المَنطق يَنتقل. مرشح للـ revisit لو "delayed cycle" frequency reports surface.

### 4.3 DD/MM/YYYY policy
- **القرار**: Arabic/European convention. silent.
- **السبب**: target audience.
- **الحفاظ**: المَنطق يَنتقل. مرشح للـ explicit toggle لو internationalization تَكبُر.

### 4.4 Color cache no generation probe
- **القرار**: cosmetic exception (2026-04-23).
- **السبب**: hot render path. SETTINGS_CHANGED subscription كافٍ.
- **الحفاظ**: المَنطق يَنتقل. الـ trade-off documented.

### 4.5 Schedule-driven cycle
- **القرار**: APScheduler tick.
- **السبب**: simpler than event-driven. acceptable for single-server.
- **الحفاظ**: المَنطق يَنتقل. مرشح للـ revisit لو HA setup يُطلب.

### 4.6 Persist failures swallowed at debug
- **القرار**: cycle لا يَفشل على persist hiccup.
- **السبب**: cycle integrity > persist integrity at runtime.
- **الحفاظ**: المَنطق يَنتقل. مرشح للـ enhancement (metric، escalation) لو data loss يَحدث.

---

## 5. الـ Bugs التاريخية (Hidden Invariants)

> 35+ marker موَثَّق. الأهم — كل bug يَكشف invariant خفي يَجِب الحفاظ عليه:

### 5.1 Atomicity Markers
| Marker | الـ Invariant |
|--------|---------------|
| F-001 | Lock ordering `write_lock → cycle_lock` |
| F-011 | All-or-nothing `mark_notified_batch` (raises on tombstone race) |
| LGC-01 | Persist serialization separate from in-memory lock |
| C-1 | Rollback marks على queue full |

### 5.2 Failure Recovery Markers
| Marker | الـ Invariant |
|--------|---------------|
| F-01 / G-1 | Dead-letter mechanism |
| CLI-06 | Drain in-memory، persist remove post-commit |
| L-3 | Dead-letter snapshot restoration على failure paths |
| L-4 | Refresh failure back-off (30-sec) |
| F-006 | Re-add only qualifying ids على no-candidates path |
| H-1 | Reset dead-letter post-commit |
| H-2 | added_ids dedup |

### 5.3 Cache Correctness Markers
| Marker | الـ Invariant |
|--------|---------------|
| M-01 | Shared threshold cache (logic + cases_db) |
| HI-1 | Refresh failure traceback |
| HI-2 | Synchronous post-write hooks |
| HI-3 | Partial-fill على dead-letter |
| 2026-04-23 | Generation guard correctness boundary |

### 5.4 Validation Markers
| Marker | الـ Invariant |
|--------|---------------|
| CR-4 | Threshold clamp في classify |
| L-2 | Validate once per refresh |
| L-5 | Unknown enum → fail-safe |
| CLI-07 | Inconsistency detection (is_na=True + days≠None) |

### 5.5 Resilience Markers
| Marker | الـ Invariant |
|--------|---------------|
| CR-05 | Skip cycle على recoverable error |
| F-03 | Midnight crossing guard |
| F-25 / Batch 07 | Repeat mode belt-and-braces |
| L-7 | Clear deadline warnings على role change |

### 5.6 Time Conventions Markers
| Marker | الـ Invariant |
|--------|---------------|
| Batch 03 / Snake.md 2.12, 6.2 | 3-tier UTC/local/julianday + anti-pattern documented |
| Issue 012 | UTC filename stamps (DST-safe) |

### 5.7 Persistence Markers
| Marker | الـ Invariant |
|--------|---------------|
| Batch 07 / Snake.md 6.6 | Persisted dead-letter (v22 migration) |

### 5.8 Infrastructure Markers
| Marker | الـ Invariant |
|--------|---------------|
| LO-1 | Centralized DEAD_LETTER_MAX |
| ME-3 | Centralized threshold defaults |
| ME-9 | Event_bus publish failure debug-only |
| M-02 / CF-02 | Single source for normalize_deadline_field |
| F-039 | Date column detection (Excel serial heuristic) |

> كل marker = test case للـ `future/`. لو الـ refactor يَكسر marker → الـ refactor مَكسور.

---

## 6. Acid Test للـ `future/`

> أي تصميم في `future/` يَجِب أن يَجتاز هذه الأسئلة. لو فَشِل → التصميم لا يَحفظ السلوك.

### 6.1 Pure classify
- [ ] هل `classify(days, is_na, thresholds)` لا يَزال pure (no I/O)؟
- [ ] هل clamp invariants (CR-4) مَحفوظة؟
- [ ] هل 5-state enum مَحفوظ بـ canonical ordering؟
- [ ] هل inconsistency detection (CLI-07) موجود + bounded؟

### 6.2 No double notification
- [ ] هل DB-first ordering مَحفوظ (mark→queue، not queue→mark)؟
- [ ] هل All-or-nothing batch مَحفوظ (F-011 raises)؟
- [ ] هل dead-letter retry مَحفوظ + persists على restart؟
- [ ] هل cycle straddling midnight يُكتَشَف + يُتَجاهَل (F-03)؟
- [ ] هل added_ids dedup مَحفوظ (H-2)؟

### 6.3 Lock ordering
- [ ] هل write_lock → cycle_lock مَحفوظ (F-001)؟
- [ ] هل deadlock مع `_daily_reset` مُسْتَحيل؟
- [ ] هل reset chain post-commit مَحفوظ (H-1)؟
- [ ] هل SCH-01 idempotent guard مَحفوظ (LAST_RESET_DATE داخل BEGIN IMMEDIATE)؟

### 6.4 Threshold cache
- [ ] هل generation guard مَحفوظ (drift detection + self-heal)؟
- [ ] هل atomic snapshot (3-retry) مَحفوظ؟
- [ ] هل synchronous post-write hook مَحفوظ (HI-2)؟
- [ ] هل event_bus defensive layer موجود؟
- [ ] هل back-off على failure (L-4) مَحفوظ؟
- [ ] هل extreme fallback to defaults مَحفوظ؟

### 6.5 Dead-letter
- [ ] هل in-memory + persisted dual-store مَحفوظ؟
- [ ] هل bounded (DEAD_LETTER_MAX) مَحفوظ؟
- [ ] هل partial-fill على overflow (HI-3) مَحفوظ؟
- [ ] هل drain → persist remove post-commit (CLI-06) مَحفوظ؟
- [ ] هل reset post-commit (H-1) مَحفوظ؟
- [ ] هل re-add only qualifying ids على no-candidates path (F-006) مَحفوظ؟

### 6.6 EXPIRED unlimited
- [ ] هل EXPIRED nag-every-day مَحفوظ؟
- [ ] هل grace window غائب؟
- [ ] هل 3 explicit user actions to silence مَحفوظة؟

### 6.7 Date parsing
- [ ] هل to_date لا يَرفع abnormal على garbage؟
- [ ] هل DD/MM/YYYY policy مَحفوظ؟
- [ ] هل Arabic + English months مَحفوظة؟
- [ ] هل Excel serial heuristic (F-039) مَحفوظ؟
- [ ] هل clean_deadline ينتج format SQLite-compatible؟

### 6.8 Time conventions
- [ ] هل 3-tier (UTC، local، julianday) مَحفوظة؟
- [ ] هل DST-safe filenames (Issue 012) مَحفوظة؟
- [ ] هل anti-pattern (`localtime → -N days → utc`) لا يُسْتَخدَم؟

### 6.9 Resilience
- [ ] هل skip cycle على DatabaseError + ImportValidationError مَحفوظ (CR-05)؟
- [ ] هل circuit breaker لا يُتَرَك على transient hiccups؟
- [ ] هل rollback marks على queue full (C-1) مَحفوظ؟
- [ ] هل tombstones excluded from reset (Batch 01 / Snake.md 2.9) مَحفوظ؟

### 6.10 Logger discipline
- [ ] هل L-2 (once per refresh) مَحفوظ؟
- [ ] هل ME-9 (event_bus debug only) مَحفوظ؟
- [ ] هل HI-1 (traceback included) مَحفوظ؟
- [ ] هل L-5 (unknown enum ERROR) مَحفوظ؟
- [ ] هل G-5 (ids in error log) مَحفوظ؟

### 6.11 Cross-layer contracts
- [ ] هل F-011 contract pinned by test؟
- [ ] هل lock ordering pinned by test أو static analyzer؟
- [ ] هل reset chain ordering pinned by test؟

---

## 7. Closure Note

### 7.1 ما تَم توثيقه بثقة

**Pure logic**:
- `classify` function + `DeadlineStatus` enum (02).
- Threshold clamp invariants (CR-4).
- Inconsistency detection (CLI-07).

**Cycle orchestration**:
- `run_check_cycle` + `_run_cycle_locked` flow (03).
- `_should_notify` decision table.
- 6-layer cycle resilience.
- Lock ordering invariant (F-001).
- Cross-layer contract (F-011).

**Caching**:
- Threshold cache + generation guard (04).
- Dual-channel hook + event_bus.
- Back-off + retry + self-heal.
- Color cache cosmetic exception (08).

**Dead-letter**:
- In-memory + persisted (v22) (05).
- Persist lock separation (LGC-01).
- Drain pattern (CLI-06).
- Reset chain (H-1).
- Belt-and-braces في repeat mode.

**Date utilities**:
- 12+ formats parsing (06).
- DD/MM/YYYY policy.
- Arabic/English months.
- Excel serial heuristic (F-039).

**Time conventions**:
- 3-tier UTC/local/julianday (07).
- DST-safe filenames (Issue 012).
- Anti-pattern documented.

**Cross-cutting**:
- Consumers (09).
- Boundary violations (10).

**Quality**:
- 25 active issues + 8 structural + 3 tripwires (11).
- 35+ historical fixes (12).
- 30 strengths (13).
- 32 weaknesses (14).

### 7.2 الـ Gaps المُتَبَقِّية

- **circuit_breaker.py interaction**: تُغَطَّى في Communication layer documentation. هنا فقط تَفاعل سطحي.
- **scheduler.py protected_cycle wrapper**: تُغَطَّى في Communication/Reliability.
- **Tests integrity للـ cycle**: failure injection coverage غير مَوثَّقة بشكل كامل.
- **Reset chain timing constraints**: cycle داخل midnight reset edge cases.
- **per-locale month support**: gaps موَثَّقة في 11.
- **L-6 design note (partial-retry rejection)**: full reasoning في external `GOOD.md`.
- **2026-04-23 contract (generation guard)**: لا centralized doc — مَنشور عبر comments.
- **HI-2 hook contract**: documented في settings_db، logic depends silently.

### 7.3 ترتيب القراءة لكاتب `future/`

> هذه التَوصية للقراءة الأولى — لكن كاتب `future/` حُرّ في إعادة الترتيب.

1. **15** (هذا الملف) — Filter القرار + Acid Test.
2. **14** — Weaknesses (ما يَجِب تَحسينه).
3. **13** — Strengths (ما يَجِب الحفاظ عليه).
4. **10** — Boundary Violations (ما يَجِب فَكّه).
5. **11** — Active Issues (tripwires + KNOWN LIMITATIONs).
6. **12** — Fixed Issues (historical invariants).
7. **03** — Check Cycle Orchestration (الـ heart).
8. **02** — Pure Classify (role model).
9. **04, 05** — Caching + Dead-letter (sub-systems).
10. **06, 07, 08** — Helpers (date_utils، time conventions، colors).
11. **09** — Consumers (ما يَتَأثَّر بـ refactor).
12. **01** — Overview (للسياق الكلي).

### 7.4 ما ليس قراراً مُسْبَقاً للـ `future/`

> الشكل التنفيذي **مَفتوح للنقاش**. كاتب `future/` يُقَرِّر:

- ما الشكل التنفيذي لـ BL؟ (الـ pattern مَفتوح)
- هل cycle orchestration تُفْصَل عن domain rules؟
- هل threshold cache يَكون في layer منفصل (e.g. settings cache layer)؟
- هل dead-letter يَكون في queue infrastructure منفصلة؟
- هل classify يَكون stateless service أم module function؟
- هل rules تَكون declarative (config) أم imperative (code)؟
- هل event-driven cycle يُسْتَبْدَل بـ schedule-driven؟
- هل multi-server HA setup يُدْعَم؟
- هل event sourcing يُستْبْدَل بـ direct UPDATE؟
- هل circuit_breaker integration يَتَغَيَّر؟
- هل DI replaces module-level globals؟
- هل typed wrappers (NewType، Literal) تُسْتَخْدَم لـ time conventions؟
- هل persistence schema (notification_dead_letter) يَنتقل لـ Engine layer كامل؟

كل ما سَبَق **مفتوح**. الـ `future/` يَقرر بناءً على trade-offs لم تَكُن واضحة في current.

### 7.5 الضمانات التي يَجِب أن تَنتقل إلى `future/` أو تُسْتَبْدَل بضمان مكافئ

> **ملاحظة الملكية**: بعض هذه الضمانات لا تَملكها BL وحدها (راجع §0). الـ `future/` يَجِب أن يُحَدِّد المالك الجديد لكل ضمان.

#### A. Behavioral Guarantees (BL مَملوكة)
1. `classify` pure + clamped + bounded inconsistency detection.
2. `_should_notify` decision table semantics (status × notify_expired × repeat × notified_today).
3. EXPIRED unlimited by design.
4. Threshold cache generation guard (correctness boundary).
5. Dead-letter retry + persistence + dedup.
6. DB-first ← Queue-second ordering (no double notification).
7. Cycle skips على recoverable error.
8. Midnight crossing guard.
9. Date parsing defensive (never raises).
10. DD/MM/YYYY ambiguity policy (silent).
11. Time conventions 3-tier + anti-pattern.
12. Color cache cosmetic exception (or its replacement).
13. Logger discipline (level + content).

#### B. Cross-Layer Contracts (مَملوكة عبر طبقات)
14. **Lock ordering write_lock → cycle_lock** — owner: cross-cutting + Repository.
15. **All-or-nothing mark_notified_batch (F-011)** — owner: Repository (cases_db).
16. **Reset chain ordering** — owner: Repository (cases_db.atomic_reset_notified) + BL consumer.
17. **Threshold cache shared (M-01)** — owner: cross-layer (Repository ↔ Domain).
18. **Dead-letter persistence (v22 schema)** — owner: Engine (database.py) + BL writer.
19. **Synchronous post-write hooks (HI-2)** — owner: Settings (settings_db) + BL subscriber.

> كل ضمان في B يَجِب أن يُكْتَب صراحة في `future/` كـ contract بين الطبقات. لو الـ refactor يَنقل المَلكية، الـ test الذي يُحَفِّظ contract يَجِب أن يَنتقل أيضاً.

#### C. Anti-patterns مَطْلوب فَكّها (لكن السلوك يَنتقل)
20. Domain ← Repository imports → استبدال بـ عقد/وسيط واضح أو DI. الشكل التنفيذي مَفتوح.
21. Module-level globals → استبدال بـ scoped state.
22. Schema awareness في BL → استبدال بـ queue infrastructure layer.
23. Hidden contracts → استبدال بـ explicit Protocol/abstract base.
24. logic.py monolithic → استبدال بـ فَصل المسؤوليات (rules vs orchestration vs persistence). الشكل التنفيذي مَفتوح.
25. Circular cases_db ↔ logic → استبدال بـ shared cache layer أو DI.

> الأنماط في C تُفَكّ، لكن **السلوك المُغَطّى بـ A + B لا يَتَغَيَّر**.

### 7.6 قائمة الـ Readiness

- [x] جميع الـ 16 تقرير (00–15) مَكتوبة.
- [x] الـ markers تاريخية مَوَثَّقة (35+).
- [x] الـ invariants مَفصولة عن الـ implementation.
- [x] الـ ownership notes للـ cross-layer guarantees مَكتوبة.
- [x] الـ Acid Test مَوَثَّق (11 sections × 60+ check items).
- [x] الـ anti-patterns مَفصولة عن الـ behaviors التي تَنتقل.
- [x] الـ trade-offs المَحسومة موَثَّقة + مُمَيَّزة عن الـ open decisions.
- [x] الـ tripwires موَثَّقة (3 من الكود + extras في 11).
- [x] الـ gaps المُتَبَقِّية مُعْتَرَف بها (§7.2).
- [x] ترتيب القراءة مُقْتَرَح (§7.3).
- [x] قائمة "ما ليس قراراً" مَكتوبة (§7.4) — كاتب `future/` حر.

### 7.7 البيان الرسمي للإغلاق

`business_logic/current/` **مَكتمل توصيفاً**.

السلوك المَطلوب الحفاظ عليه = §1 + §2 + §5 (35+ markers) + §7.5 (A + B + C).
الـ trade-offs المَحسومة = §4 (لا تُعاد المُساوَمة).
الـ Acid Test = §6 (شرط قبول لأي تصميم في `future/`).
الأنماط المَطلوب فَكّها = §3 + §7.5.C (لكن السلوك يَنتقل).

> `business_logic/future/` يُكْتَب بناءً على **هذا الملف** وليس بناءً على `logic.py` الحالي.
> الـ `logic.py` الحالي = implementation history. هذا الملف = behavioral contract.

**الـ Closure**: عند اعتماد المُسْتَخْدِم لهذا التقرير، يَنفتح المَجال لكتابة `business_logic/future/`.
