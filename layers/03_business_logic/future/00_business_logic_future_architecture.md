# 00 — Business Logic Future Architecture

> **هذا الملف = future architecture لطبقة Business Logic. ليس implementation. ليس Services design. ليس Database design. ليس UI design. ليس notification dispatch design.**
>
> القَرارات strong مع justification من `current/` evidence. الـ guarantees تَنتَقِل، الـ implementations مَفتوحَة.

---

## 1. Purpose

`current/` يَكشِف 4 ملفات تَخدِم Business Logic + 9+ كَسر حُدود. الـ ownership of domain rules **مُمَزَّق عبر 6 ملفات** (logic + deadline_status + cases_db + import_validator + record_form + setting_keys).

هذا الملف يُحَدِّد:
- ما تَملِك Business Logic في future (rules + decisions، NOT orchestration / storage / UI / transport).
- ما لا تَملِكه (للحَدّ من scope creep).
- الـ contracts التي تُقَدِّمها للطبقات الأخرى.
- الـ representation direction (pure functions + typed result objects + injected policies).
- الـ failure behavior (typed errors + decision tables).
- الـ acceptance criteria.

**الهَدَف الأَساسي**: 
> **Business Logic must become the single owner of domain rules — not orchestration، not storage، not UI، not transport.**

**لا يَكتُب هنا**:
- Python code أو domain class definitions.
- decision table implementations.
- pure function bodies.
- test files.

**يَلتَزِم بـ**:
- `00_FUTURE_OWNERSHIP_MANIFEST.md` (single-owner rule + Manifest §4).
- `00_FUTURE_ARCHITECTURE_RULES.md` (5 إِلزامية + dependency direction).
- `00_INITIAL_LAYER_MAP.md` (BL = "تحسب، تصنّف، وتطبّق قواعد").
- `02_database/future/00 + 01` (Database boundary، Repository contracts، audit context).
- `06_configuration_and_identity/future/00 + 01` (typed config، SettingsDefinitionRegistry، IdentityContext).

---

## 2. Current Lessons

### 2.1 Current files + ownership

من قراءة فعلية لـ `current/15` + `current/00_index` + `current/10_boundary_violations`:

| ملف | أَسطُر | المُلكية الحالية | المُشكِلَة |
|-----|--------|--------------------|-----------|
| `modules/logic.py` | 1,029 | "fat module" — pure rules + cycle orchestration + threshold cache + dead-letter management | 4 concerns مَخلوطَة، imports cases_db + settings_db + database (Engine direct) |
| `utils/deadline_status.py` | 139 | pure classify function | **role model** — no I/O، no imports beyond stdlib، purest module |
| `utils/date_utils.py` | 811 | parsing + normalization + timezone conventions | **role model** — clean module، wide consumption |
| `utils/colors.py` | 194 | per-status color cache | DI pattern (set_settings_reader)، subscribes SETTINGS_CHANGED event |

**Plus rules scattered in**:
- `cases_db._build_enriched_cases` — computed fields (days_remaining، deadline_status enriched).
- `cases_db._validate_case_fields` — validation rules (deadline + exp_date_is_na consistency).
- `cases_db._normalize_deadline_fields` — domain normalization مُكَرَّرَة.
- `import_validator` — row-level validation rules.
- `import_writer` — duplicate-of-validation-rules.
- `record_form._validate_fields` — UI-level validation duplicate.
- `setting_keys` — `DEFAULT_ALERT_THRESHOLD_DAYS = 30`، `DEAD_LETTER_MAX = 10000` كـ business constants في cross-cutting module.

### 2.2 Deadline classification

**Current** (per `current/02`):
- `classify(days, is_na, thresholds) → DeadlineStatus` enum.
- 5 states: `NA | EXPIRED | DANGER | WARNING | SAFE`.
- canonical ordering preserved.
- pure function، 0 dependencies (stdlib only).
- **CR-4 clamp invariants**: `alert >= 0`, `danger >= 0`, `danger < alert` (collapse to `danger=0` لو `alert==0`).
- **CLI-07 inconsistency detection**: `is_na=True + days != None` → WARN log + dedup + bounded.

**Lesson**: this is the role model. Future must preserve purity + clamp + inconsistency detection.

### 2.3 Date parsing / normalization

**Current** (per `current/06 + 07`):
- **12+ formats supported** (DD/MM/YYYY priority، Excel serial dates، Arabic months — full preserved scope enumerated in Blueprint §8.4 per RCG-005 / F-024 resolution).
- `to_date(value) → datetime | None، never raises`.
- `clean_deadline(value) → normalized string`.
- `days_remaining(deadline) → int | None`.
- **DD/MM/YYYY** locale convention (silent، documented).
- **Excel serial F-039**: median heuristic للـ detection.
- **Canonical Excel serial epoch base = `1899-12-30`** (per `current/06_date_parsing.md:13, 35, 61` + `current/_drafts/08_date_utils.md:109`). This preserves Microsoft Excel's documented 1900-date-system behaviour including the historical Lotus-1-2-3-compat leap-year quirk (Excel treats 1900-02-29 as a valid date even though it is not). The example `45000 → 2023-03-15` is correct ONLY under this base. **Active future text MUST use `1899-12-30`**; any active reference to `1900-01-01` as the active base is a regression (RCG-005 / F-019). See Blueprint §8.8 + §8.15.
- **Arabic months**: نيسان، أبريل، إلخ — hardcoded in current; future replaces with `DatePolicy.locale_months`.
- **Hardcoded prefixes** (current `06_date_parsing.md:75 §3.7`: `"NEW DEADLINE:"`, `"Due:"`, `"Renewal Date:"`) — future replaces with `DatePolicy.input_prefixes` (per §6.3 + Blueprint §8.4).
- **Two-digit year cutoff**: 1970/2069 — hardcoded in current; future replaces with `DatePolicy.two_digit_year_cutoff`.
- **3-tier time conventions** (UTC، local، julianday) — documented في docstring فقط، لا type-safety.

**Anti-pattern documented**: `'localtime' → '-N days' → 'utc'` chain (Batch 03 / Snake.md 6.2).

**Lesson**: behavioral guarantees strong. Implementation has hardcoded locale + cutoffs + no type-safety. Locale tables + typed time wrappers candidates for future.

### 2.4 Threshold caching

**Current** (per `current/04`):
- `_cached_thresholds` global dict في `logic.py`.
- shared with `cases_db._build_enriched_cases` via lazy import (M-01).
- `_get_thresholds()` reads cache، falls back to settings_db.
- **2026-04-23 contract**: generation snapshot via `settings_db.get_generation()`.
- **3-attempt retry** under same generation.
- **Self-heal على drift** — invalidate + refresh.
- **L-4 back-off** على failures (30-second cool-down).
- **HI-2 synchronous post-write hook** primary path.
- **L-2 validate once per refresh** (not per classify).
- **HI-1 refresh failure traceback**.

**Lesson**: cache pattern strong. But cache lives في BL while it's infrastructure concern. Future = caches owned by infrastructure، BL receives policy snapshot via injection.

### 2.5 Notification decision rules

**Current** (per `current/03`):
- `_should_notify(case_status, notify_expired, repeat_notifications, notified_today) → bool`.
- decision table per (status × notify_expired × repeat_notifications × notified_today).
- **EXPIRED behavior**: unlimited (audit 2026-04-19) — nag every day until user acts.
- **DANGER/WARNING**: notify if not notified today.
- **NOTIFY_EXPIRED toggle**: settings-driven، interpreted by `_should_notify`.
- **REPEAT_NOTIFICATIONS toggle**: settings-driven.
- **DB-first ordering** (mark→queue، not queue→mark).
- **All-or-nothing `mark_notified_batch`** (F-011).
- **Dead-letter dedup + retry** (F-01 / G-1).
- **`added_ids` set في cycle** (H-2).

**Lesson**: decision rules strong. But mixed with cycle orchestration + dead-letter management + DB writes. Future = pure decision، orchestration elsewhere.

### 2.6 EXPIRED behavior (audit-pinned design)

**Current** (per `current/03 §1.5` + `current/15 §1.5`):
- **Explicit user-facing contract** (audit 2026-04-19): "nag every day until I act".
- **3 explicit user actions** to silence: turn off `notify_expired`، disable monitoring، delete case.
- **"Grace window" rejected** + documented reasoning.
- **"EXPIRED tier" rejected** — preserves app's purpose.
- **Tripwire**: لو user reports "too many expired notifications"، do NOT add grace window.

**Lesson**: design decision pinned. Future MUST preserve OR explicitly replace with documented justification.

**EXPIRED dedup model (canonical — Batch 6 / RCG-006 / F-025 resolution)**. Future blueprint MUST distinguish three independently-named dedup concepts; conflating them caused the §9.7-vs-§9.11 internal contradiction:

| Dedup concept | Scope | Applies to EXPIRED? |
|---------------|-------|---------------------|
| **Daily-notification dedup** (`notified_today=True` from Repository) | One calendar day per case | **NO** — when `policy.notify_expired == True`, EXPIRED bypasses `notified_today` (per audit 2026-04-19 unlimited-nag contract). DANGER / WARNING are subject to `notified_today` per `policy.repeat_notifications`. |
| **Same-cycle idempotency** (`cycle_context.added_ids` set) | One run of a notification cycle | **YES** — applies to EVERY case including EXPIRED. Prevents double-emission of the same case_id within a single cycle (e.g., dead-letter retry path + main loop both surface the same case in one run — H-2 invariant). |
| **UI duplicate-row prevention / dispatch retry dedup / event idempotency_key** | Display, transport, eventing | Owned outside Business Logic (UI / Communication / Cross-Cutting Eventing). NOT a Business Logic decision. |

The phrase "no daily dedup for EXPIRED" in Blueprint §9.7 means **only the daily `notified_today` row** — it does NOT mean "no dedup of any kind". Same-cycle idempotency (§9.11 `added_ids`) applies uniformly to all cases including EXPIRED. SAFE / NA never notify regardless. `policy.notify_expired == False` short-circuits to SUPPRESSED at §9.7 BEFORE reaching §9.11.

### 2.7 Dead-letter management

**Current** (per `current/05`):
- in-memory + persisted (v22 migration: `notification_dead_letter` table).
- **Survives process restart** — hydration على bootstrap.
- **Bounded set** (DEAD_LETTER_MAX = 10000).
- **Partial fill على near-capacity** (HI-3) — لا drop الكامل.
- **Separate persist lock** (LGC-01) — independent من in-memory lock.
- **Delivery confirmation** (CLI-06): drain in-memory، ثم `_dead_letter_persist_remove(confirmed)` AFTER commit.
- **Reset post-commit** (H-1).
- **F-006 re-add only qualifying ids** على no-candidates path.
- **logic.py writes raw SQL** to `notification_dead_letter` table — Engine direct (`from modules import database; conn = database.get_connection()`).

**Lesson**: dead-letter behavior strong (queue + retry + persistence). But mixed concerns — domain rules + queue infrastructure + raw SQL. Future = classification rule (BL) separate from queue persistence (Database/Services).

### 2.8 Check cycle orchestration mixed with logic

**Current** (per `current/03`):
- `run_check_cycle()` = entry point called by APScheduler.
- `_run_cycle_locked()` = serialized cycle body.
- holds `cases_db._cycle_lock` (Repository internal lock).
- imports `cases_db, settings_db, database` directly.
- mixes: cycle ordering + lock acquisition + classify call + decide call + DB write + dead-letter management + event publish + Sentry forward.

**Lesson**: cycle = orchestration concern (Services & Jobs). Decision = domain rule (BL). Future split.

### 2.9 Colors / user preference logic

**Current** (per `current/08`):
- `colors.get_row_color(status) → hex string، never None`.
- per-status color cache.
- DI pattern: `set_settings_reader(fn)` keeps utils/ framework-independent.
- Subscribes `SETTINGS_CHANGED` event for invalidation.
- **2026-04-23 cosmetic exception**: hot render path no generation probe — deliberate trade-off.
- **Double safety net**: never returns None (DEFAULTS fallback).

**Lesson**: color mapping is **cosmetic-but-business-adjacent**. Per-status color = display concern, not business rule. Future = UI / display concern unless evidence shows business semantic.

### 2.10 Validation currently split across UI / DB / import

**Current** (per `current/10 §3.12 + §4.6`):
- `record_form._validate_fields` (UI level).
- `cases_db._validate_case_fields` (Repository level).
- `import_validator` (Services level).
- `import_writer` validation (Services level).
- DB CHECK constraints (Database level).
- Each duplicates partial logic. **No single owner**.

**Lesson**: validation **must** consolidate. Domain rules = BL. Storage constraints = Database. UI form validation = read from BL contract.

### 2.11 logic.py importing repositories

**Current** (per `current/10 §3.1`):
- `from modules import cases_db, settings_db` (line 42).
- `from modules import database` (lines 133, 153, 182 in `_dead_letter_persist_*`).
- circular: `cases_db._build_enriched_cases` lazy-imports `logic._get_thresholds()` (M-01).

**Lesson**: **Domain → Repository = anti-pattern** (Architecture Rules §3). Future = Application Services orchestrate، Domain doesn't import Repository.

### 2.12 Settings / config read patterns

**Current**:
- `logic.py` imports `settings_db` for thresholds + `notify_expired` flag.
- `setting_keys` module declares `DEFAULT_ALERT_THRESHOLD_DAYS = 30`، `DEAD_LETTER_MAX = 10000` as business constants in cross-cutting module.
- Threshold cache reads from settings_db.
- `notify_expired` passed as threshold dict member to `_should_notify`.

**Lesson**: per Configuration/future §4 + §13 — BL must NOT import config modules. Future = typed `ThresholdPolicy` / `NotificationPolicy` / `DatePolicy` injected.

### 2.13 Scheduler / notifier coupling

**Current** (per `current/03 + 14`):
- scheduler calls `logic.run_check_cycle` on tick.
- notifier dispatches modal QDialog + tray balloon.
- queue (notification_queue) shared between logic and notifier.
- direct dependencies: scheduler → logic → cases_db → notifier (chain).

**Lesson**: orchestration chain currently lives in BL via globals + shared queue. Future = Services owns orchestration، BL provides decisions.

### 2.14 Strengths to preserve

من `current/13`:
1. `deadline_status.py` purity (role model).
2. `date_utils.py` clean module pattern.
3. `colors.py` DI pattern.
4. CR-4 threshold clamp invariants.
5. CLI-07 inconsistency detection (bounded).
6. EXPIRED unlimited design (audit-pinned).
7. DB-first ordering (no double notification).
8. All-or-nothing batch semantics (F-011).
9. Dead-letter survives restart (v22).
10. Synchronous post-write hook (HI-2).
11. Generation guard (M-01).
12. DD/MM/YYYY policy (silent، locale-aware).
13. 3-tier time conventions documented.

### 2.15 Weaknesses to remove

من `current/14`:
1. `logic.py` 1,029-line fat module (4 concerns mixed).
2. logic → cases_db / settings_db / database imports.
3. Module-level globals (`_cached_thresholds`، `_dead_letter`، `_INCONSISTENCY_SEEN`، `_settings_reader`).
4. Hidden cross-layer contracts (F-011، lock ordering، reset chain).
5. Circular cases_db ↔ logic (lazy imports).
6. Schema awareness في BL (`notification_dead_letter` SQL).
7. No type-safety on time conventions.
8. Hardcoded prefix patterns + Arabic months + year cutoffs. **Resolution direction (Batch 6 / RCG-004 / F-018)**: prefix tolerance migrates from English-only hardcoded regex (`"Due:"`, `"NEW DEADLINE:"`, `"Renewal Date:"` per `current/06_date_parsing.md:75 §3.7`) to a `DatePolicy.input_prefixes` policy field — see §6.3 below + Blueprint §8.4 / §13.1. Hardcoded English prefix lists in parser code = ❌ FORBIDDEN under future.
9. Coarse cycle granularity (schedule-driven only).
10. Domain logic scattered across 6 files.
11. `_validate_case_fields` in Repository (domain rule في storage).
12. Computed fields in `_build_enriched_cases` (Repository computes domain).

### 2.16 Historical bugs to remember

من `current/15 §5` (35+ markers، أَهَم ones):

**Atomicity**:
- F-001: Lock ordering `write_lock → cycle_lock`.
- F-011: All-or-nothing `mark_notified_batch` (raises on tombstone race).
- LGC-01: Persist serialization separate from in-memory lock.
- C-1: Rollback marks على queue full.

**Failure Recovery**:
- F-01 / G-1: Dead-letter mechanism.
- CLI-06: Drain in-memory، persist remove post-commit.
- L-3: Dead-letter snapshot restoration على failure paths.
- L-4: Refresh failure back-off (30-sec).
- F-006: Re-add only qualifying ids على no-candidates path.
- H-1: Reset dead-letter post-commit.
- H-2: added_ids dedup.

**Cache Correctness**:
- M-01: Shared threshold cache.
- HI-1: Refresh failure traceback.
- HI-2: Synchronous post-write hooks.
- HI-3: Partial-fill على dead-letter.
- 2026-04-23: Generation guard correctness.

**Validation**:
- CR-4: Threshold clamp في classify.
- L-2: Validate once per refresh.
- L-5: Unknown enum → fail-safe.
- CLI-07: Inconsistency detection.

**Resilience**:
- CR-05: Skip cycle على recoverable error.
- F-03: Midnight crossing guard.
- F-25 / Batch 07: Repeat mode belt-and-braces.
- L-7: Clear deadline warnings على role change.

---

## 3. Future Responsibility (ما تَملِك Business Logic)

من `00_INITIAL_LAYER_MAP.md §3`:
> "Business Logic — تحسب، تصنّف، وتطبّق قواعد التطبيق."

### 3.1 ما تَملِك في future:

1. **Deadline classification rules** — pure function/decision table mapping (days، is_na، policy) → DeadlineStatus.
2. **Deadline status semantics** — 5-state enum + canonical ordering + invariants (CR-4 clamp).
3. **Days remaining calculation rules** — pure function (deadline_date، current_date) → int | None.
4. **Notification eligibility rules** — pure function (status، notify_expired، repeat_notifications، notified_today) → NotificationDecision.
5. **Notification category rules** — what category of notification (URGENT / NORMAL / SUPPRESSED).
6. **EXPIRED behavior** — unlimited nag (audit-pinned، documented).
7. **DANGER / WARNING / SAFE / NA semantics** — invariants + ordering.
8. **Date normalization policy as domain rule** — DD/MM/YYYY policy، Excel serial heuristic، Arabic/English month support.
9. **Domain validation rules** — required fields، deadline + is_na consistency، threshold ranges، format requirements.
10. **Import domain validation semantics** — row-level domain validation: which rows are blocking errors vs fixable warnings vs OK.
11. **Duplicate detection semantics** — domain definition of "duplicate" (3-tuple lower(trim) vs case-insensitive vs scope-aware).
12. **Status transition rules** — if any future workflow restrictions.
13. **Dead-letter domain disposition rules** — domain definition of whether a domain failure outcome is "worth re-queueing" (RETRY_REQUESTED) vs "permanent" (GIVE_UP) vs "not a real failure" (LOG_ONLY). NOT a Cross-Cutting Reliability primitive — per RCG-005 / F-023 + Blueprint §14.0.
14. **Pure decision tables** — for notification + classification + validation.
15. **Rule outputs consumed by Services / UI / Database** — typed result objects.
16. **Domain inconsistency detection** — invariant violations surfaced as typed errors (CLI-07).
17. **Threshold clamp invariants** — domain-enforced (CR-4).
18. **Per-scope rule application** — rules applied per workspace where applicable (consume IdentityContext.scope).

### 3.2 Business Logic owns the rule، not the execution

BL يَملِك:
- **What's the rule** (decision table، classification function، invariant constraint).
- **What inputs it requires** (typed input objects).
- **What outputs it returns** (typed result objects).
- **How rule failures surface** (typed errors / warnings).

BL **لا يَلزَم** أن يَنَفِّذ:
- Storage of decisions (Database).
- Dispatch of notifications (Services & Jobs).
- Display of results (UI).
- Transport of decisions across processes (Communication).

### 3.3 Color / category mapping

**Decision**: color/category mapping is **NOT Business-owned**. Per `current/10 §3.9` + `current/15 §1.9` + Manifest §3.2:
- Per-status color = **display concern** (UI / styling).
- "Color cache cosmetic exception" = explicit current acknowledgment.
- BL owns status semantics (which case is DANGER); UI owns visual mapping (DANGER → red).
- This may shift if evidence shows color drives a real business decision (e.g., printed reports). [يحتاج تأكيد عند كتابة UI/future].

---

## 4. Out of Scope (ما لا تَفعَل Business Logic)

### 4.1 BL لا تَملِك (per Manifest + current evidence):

- ❌ **Database storage** — Database/future §3.
- ❌ **SQL** — Architecture Rules §3 forbidden direct calls.
- ❌ **Transactions** — Database orchestrates، BL provides rules.
- ❌ **Repositories** — Database owns Repository contracts.
- ❌ **UI rendering** — UI/future.
- ❌ **QMessageBox / dialog behavior** — UI.
- ❌ **Communication transport** — Communication/future.
- ❌ **Scheduler execution** — Services & Jobs / Lifecycle.
- ❌ **Background job orchestration** — Services & Jobs.
- ❌ **Notification dispatch** — Services & Jobs (notifier).
- ❌ **File I/O** — Services & Jobs / file_manager.
- ❌ **Excel reading / writing** — Services & Jobs / import pipeline.
- ❌ **Config storage** — Configuration & Identity.
- ❌ **Secret storage** — Configuration & Identity / SecretProvider.
- ❌ **Current user / current IP / scope storage** — Configuration & Identity (per `06_configuration_and_identity/future`).
- ❌ **Audit row storage** — Database (per Manifest §4.1).
- ❌ **Logging infrastructure** — Logging & Diagnostics.

### 4.2 BL may DEFINE a rule used by another layer، but does not EXECUTE that layer's responsibility

Examples:
- BL defines duplicate semantics → Database enforces uniqueness constraint at storage level.
- BL defines "should notify" → Services dispatches notification.
- BL defines "deadline expired" → UI displays color.
- BL defines "row valid for import" → Services orchestrates import pipeline.

### 4.3 BL does NOT own threshold caching infrastructure

- Caching = infrastructure concern.
- BL receives `ThresholdPolicy` snapshot (immutable typed object).
- Cache invalidation + generation guard = Configuration concern (per `06_configuration_and_identity/future` §16).
- BL may have read-time pure cache for performance، but authoritative source = Configuration.

### 4.4 BL does NOT own dead-letter persistence

- Dead-letter **domain disposition rule** (whether a kind of domain-failure outcome should be re-queued for a later domain cycle) = BL (pure rule, NOT a Cross-Cutting Reliability primitive — per RCG-005 / F-023).
- Dead-letter queue persistence (storage + restart hydration + delivery confirmation) = **Services & Jobs** OR **Database** [ownership decision in §5].
- Operational reliability primitives (`RetryPolicy` / `RetryExecutor` / `TimeoutPolicy` / `CircuitBreaker` / `BreakerRegistry`) = **Cross-Cutting Primitives only** (per Cross-Cutting Architecture §11–§17). BL does NOT own these — they are stacked above BL's domain disposition by Services & Jobs.

---

## 5. Ownership Decisions

> **هذا الجَدول يَحسِم ownership questions من `current/` + Manifest. كل entry: Owner + Consumers + ما لا يُنقَل + Future contract + Risk + Acceptance.**

| # | Concern | Owner in future | Consumers | Current behavior | Future decision | Risk | Acceptance criteria |
|---|---------|------------------|-----------|------------------|------------------|------|---------------------|
| 1 | **Deadline classification** | Business Logic (pure function) | Database (enrichment via Application Service)، UI (display via Application Service)، Services (cycle decisions) | `deadline_status.classify(days, is_na, thresholds)` pure function — role model. | preserved as pure deterministic function. inputs typed. policy injected. | None — current pattern preserved. | Pure function test: same inputs → same output. |
| 2 | **Days remaining calculation** | Business Logic (pure function) | Database (enrichment)، UI (display) | `date_utils.days_remaining(deadline)` reads "today" implicitly. | Pure function: `(deadline_date، current_date) → int | None`. Current date INJECTED، not implicit. | Caller must provide current_date | لا hidden `date.today()` call inside BL. CI grep test. |
| 3 | **Deadline date parsing policy** | Business Logic (DatePolicy contract) | Services (import)، UI (form validation) | `date_utils.to_date / clean_deadline` with hardcoded DD/MM/YYYY + Arabic months + Excel heuristic. | Pure function with `DatePolicy` parameter (locale، format priority، Excel handling). policy injected by Configuration. | Locale support requires DatePolicy expansion | DD/MM tested + Excel serial tested + Arabic months tested. Policy change drives behavior. |
| 4 | **DD/MM vs other date formats** | Business Logic (DatePolicy) | All date consumers | DD/MM/YYYY hardcoded، silent، documented. | DatePolicy.format_priority configurable. Default = DD/MM/YYYY (preserved). | Adding format = DatePolicy change | Format priority test: changing DatePolicy switches behavior. |
| 5 | **Threshold interpretation** | Business Logic (pure rule) | Database (`_build_enriched_cases`)، Services (cycle)، UI (display) | `_should_notify` reads thresholds dict + interprets. | Pure rule: `(case_status، NotificationPolicy) → NotificationDecision`. Policy = typed object. | None | NotificationDecision typed result. |
| 6 | **Threshold values source** | Configuration & Identity (per `06_configuration_and_identity/future` §4 entry 4) | Business Logic consumes | `setting_keys.DEFAULT_ALERT_THRESHOLD_DAYS = 30` + settings_db override + `_cached_thresholds` global في BL. | SettingsDefinitionRegistry owns defaults + ranges. Configuration produces `ThresholdPolicy`. BL receives via Application Service. | Coupling via injection | لا `from utils import setting_keys` في BL. لا `from modules import settings_db` في BL. |
| 7 | **Notification decision** | Business Logic (pure rule + decision table) | Services (dispatcher) | `_should_notify` mixes decision + cycle context (added_ids set، notified_today snapshot). | Pure decision: `NotificationDecisionInput → NotificationDecision`. Cycle context (added_ids، notified_today) passed as input، not global. | Refactor cycle | لا notification rule logic outside BL contract. Static check. |
| 8 | **Notification dispatch** | Services & Jobs (notifier) | UI (renders dialog)، tray (balloon) | notifier.py creates QDialog + tray balloon. | Services dispatches، BL does not call notifier. | Coupling via event-driven dispatch | لا `from modules import notifier` in BL. |
| 9 | **Mark-notified persistence** | Database (Repository) | Services (cycle calls Repository) | `cases_db.mark_notified_batch` called from logic. | Application Service composes BL decision + Repository call. لا `from modules import cases_db` in BL. | Refactor logic.run_check_cycle | Static check. |
| 10 | **Dead-letter domain disposition** (RCG-005 / F-023) | Business Logic (pure domain rule — NOT a Cross-Cutting Reliability primitive) | Services (orchestrates retry; consumes BL disposition AND, separately, Cross-Cutting Reliability primitives) | `_dead_letter` global في BL + classification logic mixed with persistence. | Pure rule: `(case_id، failure_reason) → DeadLetterDisposition`. Disposition action = "RETRY_REQUESTED" / "GIVE_UP" / "LOG_ONLY". | Disposition must be typed; name distinct from Cross-Cutting `FailureClassifier` / `RetryPolicy` | لا queue management في BL. Pure rule test. لا Cross-Cutting Reliability primitives in BL (CI grep). |
| 11 | **Dead-letter persistence** | **Services & Jobs / Queue infrastructure** (NOT Database) | Services orchestrates، Database stores entries via Storage Repository | `notification_dead_letter` table في DB + raw SQL في `logic.py`. | Services owns queue lifecycle (add، remove، hydrate، deliver). Database stores via SettingsStorageRepository-like contract. | Implementation coordination across Services queue lifecycle + Database storage | لا `from modules import database` in BL. لا raw SQL in BL. |
| 12 | **Import validation semantics** | Business Logic (per-row validation rules) | Services (import_validator orchestrates) | `import_validator` partially in Services، duplicates in `cases_db._validate_case_fields` + `record_form._validate_fields`. | Single source: BL `validate_case_row(row، DomainPolicy) → ValidationResult` (errors + warnings + fixable). Consumers receive typed result. | Refactor wide | Single ownership: per-row validation = BL. Duplicates eliminated. |
| 13 | **Import orchestration** | Services & Jobs (per `02_database/future` §10 + Manifest §4.17) | Database (transactions)، UI (wizard) | `import_writer` orchestrates + duplicates BL validation. | Services orchestrates pipeline: read (Stage 1) → validate (Stage 2 calls BL) → write (Stage 3 calls Database). | Refactor scope | لا validation logic in import_writer outside BL contract. |
| 14 | **Duplicate detection semantics** | Business Logic (rule definition) | Database (uniqueness constraint enforces) | 3-tuple `(LOWER(TRIM(trademark_name))، LOWER(TRIM(app_no))، LOWER(TRIM(country)))` per-scope. NULLIF semantics. | BL defines tuple + comparison rules. Database storage layer enforces via constraint. | Schema migration if rules change | BL produces canonical key، Database matches. |
| 15 | **Database uniqueness enforcement** | Database | Application Service writes | partial unique index `WHERE deleted_at IS NULL`. | preserved per `02_database/future` §5. | None (already split correctly) | Database CHECK + partial unique index. |
| 16 | **Status validation** | Business Logic (rule definition) | Database (FK + storage constraints)، UI (form validation) | `cases_db._validate_case_fields` partial + DB CHECK + UI form. | BL defines status validation rule. Database enforces FK + length constraint. UI displays errors via i18n catalog. | Three-layer validation must agree | Single source = BL rule. Storage constraint matches BL rule. |
| 17 | **Status storage** | Database (status_meta table) | Application Service writes | `status_meta` table + cases.status_id FK. | preserved per `02_database/future` §12.2. | None | FK enforced. |
| 18 | **Color / category mapping** | **UI / Display** (NOT Business-owned) | UI consumers | `colors.get_row_color(status)` with DI pattern + cosmetic exception. | UI / Display owns visual mapping. BL provides status semantics (DANGER، EXPIRED). UI maps to color. | Edge case: printed reports may need shared mapping | لا `colors` import in BL core. UI/future decision on shared mapping. |
| 19 | **Settings consumption** | Configuration & Identity produces typed policies; Business Logic consumes via injection | Application Service composes | `logic.py` imports `settings_db` directly + reads `setting_keys` constants. | BL receives typed `ThresholdPolicy`، `NotificationPolicy`، `DatePolicy` via Application Service. لا config imports. | Coupling via injection contracts | لا `from utils import setting_keys / app_config` in BL. لا `from modules import settings_db` in BL. Static check. |
| 20 | **Audit context usage** | Business Logic does NOT own audit storage. May receive IdentityContext for rule decisions if relevant. | Database stores، Logging owns semantics | logic.py doesn't directly write audit; calls cases_db which writes audit row. | BL does not directly handle audit. Decisions returned to Application Service which composes audit + storage. | None | لا `history_db.log()` calls in BL. |
| 21 | **Scope-aware rule behavior** | Business Logic | per-scope rule consumers | scope-aware via cases_db queries + per-scope settings. | BL rules accept `IdentityContext.scope` as parameter for per-scope behavior. لا global active scope read. | Refactor wide | لا `current_scope.get()` in BL. Scope passed explicitly. |
| 22 | **Computed / enriched case fields** | Business Logic (pure functions) | Database calls via Application Service | `cases_db._build_enriched_cases` computes `days_remaining`، `deadline_status` inline + lazy-imports logic. | Application Service calls BL pure functions to enrich data after Repository read. لا computation في Repository. | Performance: enrichment per-row | لا `_build_enriched_cases` in Repository. Application Service composes Repository read + BL enrichment. |
| 23 | **Purge / cleanup decision rules** | Business Logic (retention policy interpretation) + Configuration (retention values) + Services (orchestration) | Services & Jobs (cleanup scheduler) | `purge_old_deletions` in Database + retention from settings. | BL interprets RetentionPolicy. Services schedules. Database executes. | Three-layer boundary | Retention policy = typed object passed to Services. |
| 24 | **Scheduler check-cycle rules** | Services & Jobs owns scheduling + execution. Business Logic provides rule decisions per cycle. | scheduler runs، BL decides، Services dispatches | logic.py has cycle orchestration. | Services owns cycle control. BL provides `should_notify` rule + classify rule. Application Service composes. | Refactor logic.run_check_cycle | لا `cycle_lock` acquisition in BL. لا APScheduler imports in BL. |
| 25 | **Retry / circuit-breaker decisions (operational primitives)** | **Cross-Cutting Reliability primitives** (per Cross-Cutting Architecture §11–§17 + Manifest §4.2) own the operational state machines: `RetryPolicy`، `RetryExecutor`، `TimeoutPolicy`، `CircuitBreaker`، `BreakerRegistry`، operational `FailureClassifier` / `FailureCategory`. Business Logic does **NOT** own any of these primitives. **Domain dead-letter disposition** (NOT a Reliability primitive — a pure-function domain rule classifying *whether a domain failure is worth retrying*) MAY live in Business Logic — see Blueprint §14 `classify_dead_letter` returning `DeadLetterDisposition`. | Services & Jobs consumers (Services consumes BL `DeadLetterDisposition` AND, separately, invokes Cross-Cutting Reliability primitives) | scheduler + circuit_breaker + dead-letter retry mixed. | Operational Reliability primitives owned by Cross-Cutting (state machine: CLOSED/OPEN/HALF_OPEN; backoff; timeout execution). BL provides a **pure domain-disposition rule only** — `classify_dead_letter(input) → DeadLetterDisposition` (RETRY_REQUESTED / GIVE_UP / LOG_ONLY). Services orchestrates: receives BL's domain disposition AND, where retry is actually executed, invokes Cross-Cutting `RetryExecutor` against the appropriate `RetryPolicy`. The two responsibilities are non-overlapping: BL says "domain-wise this is worth retrying"; Cross-Cutting says "operationally execute this retry per policy". | Multi-layer ownership boundary | (a) BL imports zero Reliability primitives (CI grep: no `RetryPolicy`، `RetryExecutor`، `TimeoutPolicy`، `CircuitBreaker`، `BreakerRegistry` references inside `business_logic/`). (b) BL `FailureReason` enum (Blueprint §14.3) is a domain enum — distinct from Cross-Cutting `FailureCategory` (16 operational categories per Cross-Cutting Architecture §13.1). The two enums never collide because they live in different modules and answer different questions. (c) BL output type is named `DeadLetterDisposition` (NOT "Reliability classification" / NOT "FailureClassifier output"). |

---

## 6. Domain Model and Rule Boundaries

> **Conceptual data structures، ليس code. Describe shape only.**

### 6.1 Domain inputs (data BL receives)

#### `CaseDeadlineInput`
- `deadline_date: date | None` (already parsed)
- `is_na: bool` (deadline marked not-applicable)
- `current_date: date` (injected)
- `policy: ThresholdPolicy`
- `scope: str | None` (if rules scope-aware)

#### `NotificationDecisionInput`
- `case_id: int` (for dedup tracking only، NOT for rule logic)
- `case_status: DeadlineStatus`
- `notified_today: bool`
- `policy: NotificationPolicy`
- `cycle_context: CycleContext` (added_ids set passed as immutable snapshot)

#### `ImportRowInput`
- `row_data: dict[str, Any]` (raw row from Excel)
- `column_mapping: ColumnMapping`
- `policy: DomainPolicy` (validation rules + DatePolicy)
- `scope: str` (target workspace)

#### `RuleContext`
- Optional general-purpose context wrapping IdentityContext + Policies + current_date.
- Used when rule needs multiple injected values.

### 6.2 Domain outputs (data BL returns)

#### `DeadlineStatusResult`
- `status: DeadlineStatus` enum (NA | EXPIRED | DANGER | WARNING | SAFE)
- `days_remaining: int | None`
- `consistency_warning: ConsistencyWarning | None` (CLI-07 inconsistency detection)

#### `NotificationDecision`
- `should_notify: bool`
- `category: NotificationCategory` (URGENT | NORMAL | SUPPRESSED)
- `reason_code: str` (e.g., 'EXPIRED_NAG'، 'ALREADY_NOTIFIED'، 'NOT_NOTIFY_EXPIRED')

#### `ImportValidationResult`
- `is_valid: bool`
- `errors: list[DomainValidationError]` (blocking)
- `warnings: list[DomainValidationWarning]` (fixable / informational)
- `normalized_row: dict[str, Any]` (post-normalization، ready for storage)

#### `DomainValidationError`
- `code: str` (e.g., `'DEADLINE_INVALID'`، `'TM_COL_EMPTY'`)
- `field: str`
- `message_key: str` (i18n catalog key، NOT pre-formatted string)
- `context: dict` (for i18n interpolation)

#### `DomainValidationWarning`
- same shape as Error + `is_fixable: bool` + `suggested_fix: dict | None`.

#### `DeadLetterDisposition` (renamed from `DeadLetterDecision` per RCG-005 / F-023 — domain disposition, NOT a Cross-Cutting Reliability primitive)
- `action: 'RETRY_REQUESTED' | 'GIVE_UP' | 'LOG_ONLY'` (per Blueprint §14.5 `DeadLetterDispositionAction` enum).
- `next_attempt_after: timedelta | None` (domain hint — Services may override per queue capacity / load).
- `reason_code: str`.

### 6.3 Domain policies (immutable typed objects injected from Configuration)

#### `ThresholdPolicy` (from Configuration)
- `alert_threshold_days: int` (≥ 0، CR-4 clamp applied)
- `danger_threshold_days: int` (≥ 0، < alert OR collapse to 0 if alert==0)
- `generation: int` (for stale-detection by infrastructure)

#### `NotificationPolicy` (from Configuration)
- `notify_expired: bool`
- `repeat_notifications: bool`
- `quiet_hours: tuple[time, time] | None` (future feature)

#### `DatePolicy` (from Configuration)
- `format_priority: list[str]` (e.g., `['DD/MM/YYYY'، 'YYYY-MM-DD'، 'DD-MM-YYYY']`).
- `excel_handling: ExcelDateHandling` (median heuristic threshold + canonical Excel epoch base `1899-12-30` per Blueprint §8.8 — Excel 1900-date-system + Lotus-compat preservation).
- `locale_months: list[MonthLocale]` (Arabic + English etc.).
- `two_digit_year_cutoff: int` (default 2069).
- `input_prefixes: tuple[str, ...]` **(NEW — RCG-004 / F-018 resolution)**. Configurable list of accepted incoming-deadline-text prefixes (e.g., `("Due:", "NEW DEADLINE:", "Renewal Date:")` defaults preserving `current/06_date_parsing.md:75 §3.7` behavior). Matching is **case-insensitive**; trailing colon **is part of** the prefix string; whitespace after the prefix is consumed before format parsing. Arabic equivalents (e.g., `"الموعد:"`، `"الموعد النهائي:"`) added to the same tuple — adding a language is a Configuration-data change, NOT a parser code change. Prefixes are **stripped before format parsing only**; an unknown prefix does NOT silently turn invalid text into a valid date — the prefix-stripping step does not fabricate a date, it only removes a recognised leading token. **This field is for parsing inputs only**; UI display labels (e.g., "Deadline", "Due date") are owned by UI / i18n catalog (per Manifest §4.7) and are NOT mirrored into `DatePolicy`.
- `generation: int`.

#### `DomainPolicy` (composite)
- bundles ThresholdPolicy + NotificationPolicy + DatePolicy + ValidationRules.
- single object passed to Application Services for full domain rule evaluation.

### 6.4 What should NOT be included in domain inputs

- ❌ Repository instances (Domain doesn't import Repository).
- ❌ Connection objects.
- ❌ ContextVars (passed as IdentityContext explicit parameter).
- ❌ Settings dict / config dict (passed as typed Policy).
- ❌ Database row IDs without context (raw dict).
- ❌ UI state (form values، validation feedback).

### 6.5 How settings / policies enter rules

Per `06_configuration_and_identity/future` §4 + §13:
- Configuration produces typed `ThresholdPolicy / NotificationPolicy / DatePolicy`.
- Application Service receives policies + IdentityContext.
- Application Service calls BL pure function with policies as parameters.
- BL does NOT import config modules.

### 6.6 How IdentityContext / scope influences rules

- **Most rules are scope-agnostic** (classify is pure on numbers + thresholds).
- **Per-scope rules** (e.g., scope-specific notification policy) receive `scope` parameter explicitly.
- BL never reads `IdentityContext.scope` from ContextVar — Application Service passes scope to BL.
- BL never makes user-attribution decisions (audit attribution = Database).

---

## 7. Deadline Classification Architecture

### 7.1 Decision

**Pure deterministic function: `classify(input: CaseDeadlineInput) → DeadlineStatusResult`.**

### 7.2 Inputs

- `deadline_date: date | None`.
- `is_na: bool`.
- `current_date: date` (INJECTED، not `date.today()`).
- `policy: ThresholdPolicy` (immutable، CR-4 clamp pre-applied).

### 7.3 Date normalization

- Input `deadline_date` already parsed (parsing = separate function، §9).
- `is_na = True` overrides any deadline value (returns NA status).
- Internal: convert `deadline_date` to `date` only (no datetime، no timezone).

### 7.4 Today / current date source

- **Injected by caller** (Application Service).
- Application Service obtains via `ClockProvider.today()` (injected utility).
- BL never calls `date.today()` directly.
- لا hidden global current date.

### 7.5 Timezone / date-only policy

- Deadline = local-date (per current pattern preserved).
- "Today" = local-date.
- Comparison = pure date arithmetic (no timezone math).
- Hour/minute ignored (deadline = end-of-day implicit).

### 7.6 Days remaining calculation

- `days_remaining = (deadline_date - current_date).days`.
- Returns `int | None`:
  - None if `deadline_date is None` OR `is_na = True`.
- Pure subtraction، no rounding.

### 7.7 EXPIRED

- `days_remaining < 0` AND `not is_na` → EXPIRED.
- **No grace window** (audit-pinned، §2.6).

### 7.8 DANGER

- `0 <= days_remaining <= policy.danger_threshold_days` → DANGER.
- inclusive of 0 (today is DANGER if threshold is 0).

### 7.9 WARNING

- `policy.danger_threshold_days < days_remaining <= policy.alert_threshold_days` → WARNING.

### 7.10 SAFE

- `days_remaining > policy.alert_threshold_days` → SAFE.

### 7.11 Invalid / missing deadline behavior

- `is_na = True` → NA (regardless of `deadline_date`).
- `deadline_date is None AND is_na = False` → NA (cannot classify without date).
- `is_na = True AND deadline_date is not None` → NA + `consistency_warning = INCONSISTENT_NA_WITH_DATE` (CLI-07).
- `is_na = False AND days_remaining = None (parser failed)` → NA + warning (cannot classify).

### 7.12 Edge cases

- `deadline_date == current_date` → DANGER (days = 0، threshold = 7 → DANGER).
- `policy.alert_threshold_days == 0 AND policy.danger_threshold_days == 0` → CR-4 collapse: DANGER if `0 <= days <= 0`، WARNING never fires.
- `policy.danger_threshold_days >= policy.alert_threshold_days` → CR-4 clamp: `danger = alert - 1` OR `danger = 0` if alert == 0.

### 7.13 Output contract

`DeadlineStatusResult`:
- `status: DeadlineStatus`.
- `days_remaining: int | None`.
- `consistency_warning: ConsistencyWarning | None`.

### 7.14 Who consumes output

- Database (`_build_enriched_cases` replaced with Application Service composition).
- UI (display row color + status label).
- Services (notification cycle decisions).

### 7.15 Pure + deterministic + injected

- ✅ **Pure**: no I/O، no globals، no module-level state.
- ✅ **Deterministic**: same inputs → same output.
- ✅ **Current date injected**: لا `date.today()`.
- ✅ **Thresholds injected**: لا config read.
- ✅ **No settings access**: لا `from utils import setting_keys`.

### 7.16 Acceptance criteria

- [ ] `classify(same_inputs) == classify(same_inputs)` (deterministic).
- [ ] `classify(... current_date=X)` independent of system clock.
- [ ] CR-4 clamp test: invalid policy → clamped behavior.
- [ ] CLI-07 test: `is_na=True + days≠None` → consistency_warning surfaced.
- [ ] EXPIRED test: `days < 0 AND not is_na` → EXPIRED.
- [ ] No `date.today()` in BL code (CI grep).
- [ ] No settings reads in BL code (CI grep).

---

## 8. Notification Decision Architecture

### 8.1 Decision

**Pure rule: `decide_notification(input: NotificationDecisionInput) → NotificationDecision`.**

### 8.2 Notification category decision

- Based on `case_status` + `policy`:
  - EXPIRED + `notify_expired=True` → URGENT (always notify).
  - DANGER → URGENT.
  - WARNING → NORMAL.
  - SAFE → SUPPRESSED (not notified).
  - NA → SUPPRESSED.

### 8.3 EXPIRED behavior

- `case_status == EXPIRED`:
  - `policy.notify_expired == True` → notify (URGENT) regardless of `notified_today` (per audit 2026-04-19 unlimited nag).
  - `policy.notify_expired == False` → SUPPRESSED.
- **No grace window**.
- **No daily dedup** for EXPIRED (audit-pinned).

### 8.4 DANGER / WARNING behavior

- `case_status in {DANGER, WARNING}`:
  - `notified_today == True` AND `policy.repeat_notifications == False` → SUPPRESSED.
  - else → notify (DANGER=URGENT، WARNING=NORMAL).

### 8.5 NOTIFY_EXPIRED setting interpretation

- Boolean from Configuration.
- BL reads via `policy.notify_expired`.
- Toggling switches behavior immediately (next cycle decision).

### 8.6 notified_today / mark-notified relationship

- BL receives `notified_today: bool` as input (snapshot from Repository).
- BL does NOT mutate notified_today.
- Application Service: BL decides → if `should_notify=True`، Application Service calls Repository.mark_notified.
- Mark + dispatch order (per current `current/15 §1.2`):
  - DB-first: Repository.mark_notified_batch first.
  - On success: Services dispatches.
  - F-011 atomicity: rowcount mismatch → rollback whole batch.
- لو dispatch fails after mark: dead-letter classification kicks in.

### 8.7 Duplicate suppression

- Cycle context `added_ids: frozenset[int]` passed to BL (case_ids already decided this cycle).
- BL refuses second decision in same cycle for same case_id (returns SUPPRESSED with reason `'ALREADY_DECIDED_IN_CYCLE'`).
- Cycle context = immutable snapshot، not global mutation by BL.

### 8.8 Decision result contract

`NotificationDecision`:
- `should_notify: bool`.
- `category: NotificationCategory`.
- `reason_code: str` (auditable).

### 8.9 What Services does after decision

- If `should_notify=True`:
  - Call Repository.mark_notified (atomic).
  - On success: dispatch via notifier.
  - On dispatch failure: queue in dead-letter.
  - On success+dispatch: publish event (e.g., `CASE_NOTIFIED`).

### 8.10 What Database persists

- `notified_today`، `last_notification_date` columns.
- Audit row via Application Service composition.
- Dead-letter persistence (entry queue).

### 8.11 What UI displays

- Modal QDialog OR tray balloon (URGENT vs NORMAL).
- Subscribed to `CASE_NOTIFIED` event.

### 8.12 Separation summary

- **Decision rule** = Business Logic.
- **Dispatch** = Services & Jobs.
- **Persistence** = Database.
- **Display** = UI.
- **User preference source** = Configuration.

### 8.13 Preserved current guarantees

- ✅ EXPIRED unlimited (audit 2026-04-19) — preserved.
- ✅ DANGER/WARNING dedup via notified_today — preserved.
- ✅ DB-first ordering — preserved.
- ✅ No double notification per cycle — preserved (added_ids snapshot).
- ✅ All-or-nothing batch — preserved (Repository contract).

### 8.14 Acceptance criteria

- [ ] Decision is pure: same input → same output.
- [ ] EXPIRED + notify_expired=True → URGENT regardless of notified_today.
- [ ] DANGER + notified_today=True + repeat=False → SUPPRESSED.
- [ ] Same cycle، second call for same case_id → SUPPRESSED with reason `'ALREADY_DECIDED_IN_CYCLE'`.
- [ ] لا `from modules import notifier` in BL.
- [ ] لا `from modules import cases_db` in BL.

---

## 9. Date Parsing and Normalization Architecture

### 9.1 Decision

**Pure parsing function: `parse_date(input: str | None، policy: DatePolicy) → DateParseResult`.**

### 9.2 Accepted input formats

**Canonical parser scope lives in Blueprint §8.4.** Batch 6 / F-024 expanded the preserved parser scope to **13 canonical format groups** covering the full current-supported date parsing behavior. This Architecture file MUST NOT maintain a separate shorter active list; any implementation worker should treat Blueprint §8.4 as the canonical preserved parser-scope table.

**Canonical acceptance-test surface lives in Blueprint §8.15.** Architecture-level examples below are smoke checks only; shrinking the implementation back to the old 6-format summary is a regression.

### 9.3 DD/MM policy

- Default = DD/MM/YYYY.
- 02/03/2026 → 2 March (NOT March 2).
- Silent (no warning to user — locale-aware audience).
- Override via DatePolicy.format_priority.

### 9.4 Excel date handling

- Excel serial number (e.g., 45000) → date conversion using **canonical epoch base `1899-12-30`** (per Blueprint §8.8 / RCG-005 / F-019). This preserves Excel's 1900-date-system + Lotus-compat behaviour. The example `45000 → 2023-03-15` is correct only under this base.
- F-039 median heuristic: column dominated by serial-looking numbers + median_year < 1970 = suspicious → user confirmation required (Application Service surfaces).
- BL provides `is_likely_excel_serial(value، column_context)` rule.
- **Forbidden**: any active text using `1900-01-01` as the conversion base (regression — that base produces results 2 days off Excel's display).

### 9.5 Invalid date behavior

- Parsing failure → returns `DateParseResult(success=False, original=input, parsed=None, reason=...)`.
- Never raises (invariant from current `to_date(value)` pattern).

### 9.6 Timezone / date-only semantics

- All dates = local-date (date object، not datetime).
- لا timezone math في BL.
- Time conventions documented (UTC for events، local for "today"، julianday for math).
- 3-tier preserved as **documented contract**، not type-enforced (open question §22).

### 9.7 Current date provider

- Injected via Application Service.
- `ClockProvider.today() → date` (utility).
- BL functions accept `current_date: date` parameter.
- لا `date.today()` direct call.

### 9.8 Display formatting vs internal normalized date

- BL produces **normalized internal date** (date object).
- Display format = UI/i18n concern.
- Excel export format = Services/export concern.
- Database storage format = Database (typically ISO YYYY-MM-DD).

### 9.9 Preserving current bug fixes

- DD/MM priority preserved.
- Excel serial heuristic (F-039) preserved.
- Two-digit year cutoff (1970/2069) configurable via DatePolicy.
- Arabic months (نيسان، أبريل...) configurable via DatePolicy.locale_months.

### 9.10 Separation summary

- **Parsing/normalization rule** = Business Logic.
- **UI display formatting** = UI (consumes normalized date).
- **Excel import extraction** = Services (uses BL parser via injection).
- **Database storage format** = Database (Configuration-driven).

### 9.11 Acceptance criteria

> Canonical parser acceptance tests live in Blueprint §8.15. The checks below are architecture smoke tests only, not the complete parser-scope test matrix.

- [ ] `parse_date('02/03/2026', DatePolicy.default()) → 2 March 2026`.
- [ ] `parse_date('15 نيسان 2026', DatePolicy.default()) → 15 April 2026`.
- [ ] Excel serial: `parse_date('45000', DatePolicy.default()) → 2023-03-15`.
- [ ] Invalid: `parse_date('garbage', ...)` returns success=False، never raises.
- [ ] Format priority change in DatePolicy switches DD/MM ↔ MM/DD.

---

## 10. Import Validation Rule Architecture

### 10.1 Decision

**Pure per-row validation function: `validate_case_row(input: ImportRowInput) → ImportValidationResult`.**

### 10.2 Row-level validation rules

- Required field validation (e.g., trademark name not empty).
- Deadline + is_na consistency.
- Threshold ranges (per Configuration).
- Format validation (e.g., country code).
- Status validation (status_id resolves OR fixable).

### 10.3 Required field validation

- Per role + scope (RoleProfile.required_fields).
- Each missing required field → blocking error.
- Reason code per field.

### 10.4 Deadline / date validation

- Calls `parse_date` for deadline column.
- Parse failure → blocking error (or fixable warning if fallback exists).
- `is_na=True + deadline_date set` → consistency warning (fixable).

### 10.5 Duplicate detection semantics

- BL provides `compute_dedup_key(row, scope) → DedupKey` rule.
- 3-tuple (LOWER(TRIM(trademark_name))، LOWER(TRIM(app_no))، LOWER(TRIM(country))) per current.
- NULLIF semantics: empty essential → unique by itself.
- Database storage layer enforces uniqueness via constraint (per `02_database/future` §5 entry 14-15).
- **Detection** = BL rule. **Enforcement** = Database storage.

### 10.6 Fixable warnings vs blocking errors

- **Blocking errors**: prevent import row commit.
  - Required field missing.
  - Deadline parse failure (no fallback).
  - Invalid status reference.
- **Fixable warnings**: row commits، user prompted to fix later.
  - Inconsistent is_na + deadline.
  - Suspicious Excel serial date.
  - Format ambiguity.
- **Informational**: no action required.
  - Default value applied.

### 10.7 Role mapping validation

- column_meta-driven: each row's column → essential_role mapping.
- BL validates that mapping satisfies RoleProfile requirements.
- Invalid mapping → blocking error.

### 10.8 Dynamic field validation

- Per `02_database/future` §10 + JSONB direction:
- BL validates user_fields JSONB shape against column_meta definition.
- Type mismatch → blocking error.
- Out-of-range JSONB value → fixable or blocking (per ValidationRules).

### 10.9 Interaction with Database uniqueness

- BL detects "potential duplicate" → returns ValidationResult.warnings (with action='check_uniqueness').
- Application Service queries Database for actual duplicates (Repository.find_duplicates).
- Database storage layer enforces uniqueness constraint at write time.

### 10.10 Interaction with Services orchestration

- Services owns import pipeline (per `02_database/future` §10 + Manifest §4.17).
- Stage 2 (validate) calls BL `validate_case_row` per row.
- Stage 3 (write) calls Database transactions.
- BL provides decisions، Services orchestrates.

### 10.11 Separation summary

- **Business Logic validation** = per-row domain rules.
- **Services import orchestration** = pipeline (Stage 1 read, Stage 2 BL.validate، Stage 3 Database.write).
- **Database transaction / storage** = atomic write per `02_database/future` §8.1.
- **UI import wizard display** = user-facing presentation of validation results.

### 10.12 Acceptance criteria

- [ ] Single-source validation: BL.validate_case_row covers all current `cases_db._validate_case_fields` + `record_form._validate_fields` + `import_validator` rules.
- [ ] Static check: لا duplicate validation logic in Repository or UI.
- [ ] Per-row: invalid required field → blocking error.
- [ ] Per-row: parse failure → blocking error OR fixable warning (per policy).
- [ ] Duplicate detection: BL.compute_dedup_key matches Database constraint.

---

## 11. Status and Domain Validation Architecture

### 11.1 Status value validation

- BL provides `validate_status_value(status_data، policy) → ValidationResult`.
- Validates: name length (1-100)، character set (letters، digits، spaces، hyphens، Arabic chars)، NULL bytes / control chars (F-15).
- Case-insensitive comparison (per current `COLLATE NOCASE` pattern).

### 11.2 Allowed transitions

- Initial scope: لا transition restrictions (any status to any). Status transitions = open question if workflow needed (§22).

### 11.3 Fallback / unknown behavior

- L-5: unknown enum → fail-safe (treated as NA / SAFE depending on context).
- BL surfaces `unknown_value_reason` in result.

### 11.4 Reference integrity relationship with Database

- BL defines status validation rule.
- Database storage enforces FK (`cases.status_id → status_meta.id`).
- BL produces canonical status value، Database stores reference.
- Mismatch (BL says valid، Database FK says invalid) = bug — fail loud.

### 11.5 UI labels / display relationship

- UI displays status name from Database via Repository read.
- UI translates errors via i18n catalog (per Manifest §4.7).
- BL produces structured validation results، not user-facing strings.

### 11.6 Import / status mapping rules

- BL.validate_status_mapping(import_status_value، scope) → MappingResult.
- Resolves user-supplied status text to status_id.
- Fuzzy matching policy configurable (lowercase trim، similarity threshold).
- Unmappable → fixable warning (user picks from list).

### 11.7 Ownership split

| Aspect | Owner |
|--------|-------|
| Status name validation rule | Business Logic |
| Status transition rule (if any) | Business Logic |
| Status storage + FK enforcement | Database |
| Status display label / color | UI |
| Status reference integrity | Database |
| Status mapping for import | Business Logic |

### 11.8 Acceptance criteria

- [ ] BL.validate_status_value returns structured result.
- [ ] Database FK matches BL rule (no drift).
- [ ] UI consumes via Application Service، not direct DB read.

---

## 12. Settings / Policy Consumption Contract

### 12.1 BL must NOT import config modules

- ❌ `from utils import setting_keys`.
- ❌ `from utils import app_config`.
- ❌ `from modules import settings_db`.
- ❌ `from utils import secret_store`.
- ❌ `from utils import local_settings`.

Static check: CI grep enforced.

### 12.2 How thresholds enter Business Logic

- Configuration produces `ThresholdPolicy` (immutable typed object، per `06_configuration_and_identity/future` §6.1).
- Application Service receives `ThresholdPolicy` via injection.
- Application Service passes `ThresholdPolicy` to BL function as parameter.

### 12.3 How notification preferences enter

- Configuration produces `NotificationPolicy`.
- Same injection pattern as thresholds.

### 12.4 How date policy enters

- Configuration produces `DatePolicy`.
- Same injection pattern.

### 12.5 How per-scope settings enter

- Per-scope settings = scope-keyed (e.g., `workspace.{scope}.alert_threshold_days`).
- Configuration produces per-scope policy object based on scope passed by Application Service.
- BL receives scope-resolved policy، not raw key lookup.

### 12.6 How cache / generation affects Business Logic

- Per `02_database/future` §7.4 + `06_configuration_and_identity/future` §16:
- ThresholdPolicy includes `generation` field.
- Application Service may cache policy.
- On stale-detection (generation mismatch)، Application Service refreshes.
- BL does NOT cache policy internally — receives fresh snapshot per call.

### 12.7 Whether Business Logic caches anything

- **Pure rules**: no caching (functions deterministic).
- **Memoization**: acceptable for expensive calculations (e.g., locale-month parsing tables built once)، **internal to BL function** + invalidated on policy change.
- **Cross-call cache** (current `_cached_thresholds` global) **REMOVED** — caching = infrastructure concern.

### 12.8 What happens on settings change

- Configuration publishes change event (per `06_configuration_and_identity/future` §16).
- Application Service subscribes (or polls generation).
- Next BL call receives updated policy.
- BL has لا state to invalidate (no caching).

### 12.9 Configuration future compliance

- ✅ BL receives typed policies.
- ✅ لا config imports.
- ✅ لا raw config reads.
- ✅ لا global threshold cache.
- ✅ لا generation tracking inside BL.

### 12.10 Acceptance criteria

- [ ] Static check: لا config imports in BL modules.
- [ ] Static check: لا `_cached_thresholds` or similar global state in BL.
- [ ] Policy change test: BL output changes when injected policy changes.
- [ ] Pure function test: same policy + inputs → same output.

---

## 13. Repository / Database Boundary Contract

### 13.1 Business Logic does NOT import repositories

Static checks:
- ❌ `from modules import cases_db` in BL modules.
- ❌ `from modules import history_db` in BL modules.
- ❌ `from modules import column_meta_db` in BL modules.
- ❌ `from modules import settings_db` in BL modules.
- ❌ `from modules import status_db` in BL modules.

### 13.2 Business Logic does NOT write SQL

Static check: لا SQL strings in BL modules (regex match for `SELECT`، `INSERT`، `UPDATE`، `DELETE` followed by table-like identifier).

### 13.3 Business Logic does NOT own transactions

- BL functions are pure — no side effects، no transaction boundaries.
- Application Service composes: Repository read + BL evaluate + Repository write within transaction.

### 13.4 Business Logic does NOT call cases_db directly

- لا `cases_db.X(...)` calls in BL.
- Application Service mediates.

### 13.5 Application Services call Business Logic and Repositories in sequence

```
ApplicationService.process_case(case_id، identity_ctx):
  with repo.transaction() as txn:
    case = case_repo.get(case_id، scope=identity_ctx.scope، transaction=txn)
    
    # BL is called with typed inputs
    result = business_logic.classify_deadline(
        CaseDeadlineInput(
            deadline_date=case.deadline,
            is_na=case.exp_date_is_na,
            current_date=clock.today(),
            policy=threshold_policy,
        )
    )
    
    # Application Service decides what to do with result
    if result.consistency_warning:
        history_repo.append(audit_payload، transaction=txn)
    
    return result
```

### 13.6 Repositories may enforce storage constraints, not domain decisions

- Database CHECK constraints: enforce storage invariants (e.g., status_name length).
- Database FK constraints: enforce reference integrity.
- BL: domain rules (which deadline classification، which notification decision).
- Database storage doesn't classify deadlines، doesn't decide notifications.

### 13.7 Computed fields

- Currently `cases_db._build_enriched_cases` computes `days_remaining`، `deadline_status` inline.
- Future: Application Service composes Repository read + BL.classify_deadline + adds enriched fields to result.
- لا computation في Repository.

### 13.8 Enrichment

- Per `02_database/future` §7.1: cases table has typed columns + JSONB user_fields.
- Application Service reads case، calls BL functions for derived fields، returns composite to UI.
- BL pure functions، Repository pure storage.

### 13.9 Validation that currently lives in repositories

- `cases_db._validate_case_fields` rules → moved to BL.validate_case_row.
- Repository may still enforce storage-level constraints (NOT NULL، CHECK).
- Domain rules removed from Repository.

### 13.10 OCC interaction

- OCC version check = Repository (per `02_database/future` §8.4).
- Application Service reads case (with version) → calls BL → calls Repository.update(... version=X).
- BL does NOT see version.

### 13.11 Generation guard interaction

- Per `02_database/future` §8.5 + `06_configuration_and_identity/future` §16:
- Application Service captures `column_meta_version` snapshot.
- Calls BL with policy snapshot.
- Calls Repository.write within transaction with version verification.
- BL never directly verifies generation — Application Service mediates.

### 13.12 Duplicate uniqueness constraints

- BL.compute_dedup_key produces canonical key.
- Database storage enforces unique partial index `WHERE deleted_at IS NULL` per `02_database/future` §5.
- Constraint matches BL rule by construction.

### 13.13 Acceptance criteria

- [ ] Static check: لا Repository imports in BL.
- [ ] Static check: لا SQL in BL modules.
- [ ] Application Service test: composes Repository + BL correctly.
- [ ] Constraint match test: Database enforces what BL computes.

---

## 14. Services & Jobs Boundary Contract

### 14.1 Scheduler check cycle

- scheduler runs APScheduler tick.
- Application Service `CheckCycleService.run(scope, identity_ctx)`:
  1. Read pending cases via Repository.
  2. For each case: call BL.classify_deadline + BL.decide_notification.
  3. Mark notified via Repository (BL-decision-driven).
  4. Dispatch via notifier (Services).
- BL provides decisions، Services orchestrates.

### 14.2 Notification dispatch

- Services & Jobs / notifier owns dispatch (per Manifest §4.10).
- BL.decide_notification → if `should_notify=True`: Services dispatches.
- لا `from modules import notifier` in BL.

### 14.3 Import pipeline

- Per `02_database/future` §10 + Manifest §4.17:
- Stage 1 (read): Services & Jobs / excel_importer.
- Stage 2 (validate): Services calls BL.validate_case_row per row.
- Stage 3 (write): Services calls Database transaction.
- BL provides validation rules، Services orchestrates pipeline.

### 14.4 Cleanup / purge jobs

- Services schedules.
- BL.compute_purge_eligibility(case، RetentionPolicy) → bool.
- Database executes via Repository.purge_tombstones().

### 14.5 Backup-related decisions

- Out of BL scope (operational concern).
- BL does not own backup logic.

### 14.6 Dead-letter persistence

- **Dead-letter domain disposition rule** = BL (pure-function, NOT a Reliability primitive — per RCG-005 / F-023).
- Dead-letter queue persistence = Services & Jobs (queue infrastructure) + Database (storage).
- `BL.classify_dead_letter(case_id، failure_reason) → DeadLetterDisposition` (renamed from `DeadLetterDecision` per Blueprint §14.4).
- Services queues based on the disposition.

### 14.7 Retry logic / circuit breaker (RCG-005 / F-023 boundary)

- **Cross-Cutting Reliability primitives** own the operational state machines: `RetryPolicy`, `RetryExecutor`, `TimeoutPolicy`, `CircuitBreaker` (CLOSED / OPEN / HALF_OPEN), `BreakerRegistry`, operational `FailureClassifier` / `FailureCategory`. BL does NOT own any of these (per Cross-Cutting Architecture §11–§17 + Manifest §4.2).
- BL provides only the **domain disposition rule** (`classify_dead_letter` returning `DeadLetterDisposition`) — a pure function that says, domain-wise, whether a *kind of* failure outcome is worth re-queueing for a later cycle. This is NOT a Reliability classification (it does not decide WHEN to retry, HOW to back off, or WHETHER a breaker is open).
- Services orchestrates BOTH layers: at dispatch time, Cross-Cutting `RetryExecutor` handles operational retry per `RetryPolicy`; on exhaustion / non-retryable, Services calls BL `classify_dead_letter` to decide domain-level re-queueing. The two retry loops are stacked, not duplicated. See Blueprint §14.0 for the full consumer pattern.

### 14.8 Separation summary

| Concern | Owner |
|---------|-------|
| Decision (rule) | Business Logic |
| Orchestration (cycle، pipeline) | Services & Jobs |
| Persistence | Database |
| Observability (logs، events) | Logging & Diagnostics |
| Display | UI |
| Transport | Communication |

### 14.9 Acceptance criteria

- [ ] Static check: لا scheduler/APScheduler imports in BL.
- [ ] Static check: لا notifier imports in BL.
- [ ] Application Service test: cycle composes BL + Services + Database correctly.
- [ ] No double notification per cycle (cycle context test).

---

## 15. UI Boundary Contract

### 15.1 UI gets decision / result objects

- UI consumes typed BL outputs via Application Service.
- لا BL imports in UI.

### 15.2 UI displays status / category

- BL.classify_deadline → DeadlineStatus enum.
- UI maps status to color + label (UI/i18n owns).

### 15.3 UI does NOT recalculate deadline categories

- Static check: لا `classify(...)` calls in UI modules.
- لا BL imports in UI.

### 15.4 UI does NOT duplicate validation rules

- UI form validation calls Application Service which calls BL.validate.
- لا hardcoded rules in UI form code.
- UI receives ValidationResult from Configuration write API or Application Service.

### 15.5 UI does NOT own notification decision

- BL decides، Services dispatches، UI displays.

### 15.6 UI submits user input via Application Service

- Form submit → Application Service (NOT directly to BL).
- Application Service calls BL.validate + Repository.write.
- لا direct BL function calls from UI handler.

### 15.7 First-run wizard validation

- Per `06_configuration_and_identity/future` §14: wizard captures input.
- Configuration validates via Configuration's validation (not BL).
- BL not involved in first-run unless domain rules apply (rare).

### 15.8 Acceptance criteria

- [ ] Static check: لا BL imports in UI modules.
- [ ] Static check: لا `classify(...)` or `validate_case_row(...)` direct calls in UI.
- [ ] UI form validation receives ValidationResult from Application Service.

---

## 16. Communication Boundary Contract

### 16.1 Communication does NOT expose raw domain internals

- RPC endpoints expose Application Service operations، not BL functions directly.
- لا `/rpc` endpoint accepts raw `classify(days, is_na, thresholds)` call.

### 16.2 Communication exposes Application Service operations

- e.g., `/rpc cases.update_with_validation` → Application Service → BL.validate + Database.write.
- `/rpc cases.list_with_status` → Application Service → Repository.find + BL.classify enrichment.

### 16.3 Communication does NOT call BL directly unless via service boundary

- Static check: لا BL imports in `server/rpc_app.py`.
- BL accessed only via Application Service composition.

### 16.4 Transport does NOT decide rules

- RPC endpoint validates input format (per Communication contract).
- Domain rule validation = BL via Application Service.
- لا rule logic in RPC endpoint.

### 16.5 RPC endpoints must NOT duplicate validation / notification logic

- Static check: لا duplicated validation logic in `rpc_app.py`.
- Validation = single source (BL).

### 16.6 Acceptance criteria

- [ ] Static check: لا BL imports in Communication modules.
- [ ] Static check: لا rule logic in RPC endpoint handlers.

---

## 17. Error and Failure Behavior

| Failure | BL behavior | Owner | Consumer-visible |
|---------|-------------|-------|-------------------|
| **Invalid deadline** (parse fails) | DateParseResult(success=False، reason). For classify: NA + warning. | BL | Application Service surfaces to UI as fixable warning OR blocking error per policy |
| **Missing deadline** | classify returns NA (deadline_date=None، is_na=False) + warning. | BL | UI displays "deadline missing" |
| **Invalid status** | validate_status_value returns blocking error. | BL | UI displays error via i18n |
| **Invalid threshold policy** | classify clamps per CR-4 (alert>=0، danger<alert). Logs WARN once. | BL | لا user-visible error (clamping is silent) |
| **Duplicate violation** (BL detects) | validate_case_row returns warning + suggested action. | BL detects، Database enforces | UI prompts user to fix |
| **Import row warning** | ValidationResult.warnings (fixable). | BL | UI import wizard displays، user fixes |
| **Import row blocking error** | ValidationResult.errors (blocking). | BL | UI import wizard prevents commit، user fixes |
| **Unknown category** | L-5: fail-safe (treat as NA / SUPPRESSED). Log ERROR. | BL | لا user-visible error (graceful degradation) |
| **Inconsistent settings** (e.g., danger > alert) | CR-4 clamp + log WARN once per refresh (L-2). | BL | لا user-visible (auto-clamped) |
| **Impossible state** (CLI-07: is_na=True + days≠None) | Return result with consistency_warning + log WARN bounded. | BL | UI may surface for user confirmation |

### 17.1 BL failure summary

- ✅ Pure functions never raise.
- ✅ Errors / warnings = typed result fields، not exceptions.
- ✅ Logs at WARN/ERROR level for invariant violations (bounded dedup).
- ✅ Application Service decides user-visible response.

### 17.2 Acceptance criteria

- [ ] BL functions never raise (return typed results).
- [ ] Invariant violations logged + bounded (CLI-07 dedup preserved).
- [ ] Typed errors include code + i18n key، not pre-formatted strings.

---

## 18. Anti-patterns Avoided

| Anti-pattern | Current location | How future avoids |
|--------------|------------------|-------------------|
| Business Logic importing repositories | `logic.py:42` (`from modules import cases_db, settings_db`) | Application Service mediates. Static check forbids Repository imports in BL. |
| Repository containing domain decisions | `cases_db._build_enriched_cases` + `_validate_case_fields` + `_normalize_deadline_fields` | Application Service composes Repository read + BL pure function. Repository pure storage. |
| UI duplicating validation | `record_form._validate_fields` duplicates `cases_db._validate_case_fields` | Single source = BL. UI calls Application Service which calls BL. |
| Services inventing business rules | scheduler / notifier / import_writer have rule fragments | All rules in BL. Services orchestrates، doesn't decide. |
| Direct settings reads from BL | `logic.py` reads `settings_db` + `setting_keys` constants | Typed Policy injected via Application Service. لا config imports in BL. |
| Global caches without generation contract | `_cached_thresholds` global + lazy import circular with cases_db | لا BL caches. Configuration owns cache (per `06_configuration_and_identity/future` §16). |
| Hidden current date / time | `date_utils.days_remaining` reads "today" implicitly | `current_date` injected via ClockProvider. لا `date.today()` in BL. |
| Hardcoded thresholds | `setting_keys.DEFAULT_ALERT_THRESHOLD_DAYS = 30` consumed by BL via constants | SettingsDefinitionRegistry single source. ThresholdPolicy injected. |
| Mixed orchestration + rule logic | `logic.run_check_cycle` 1,029 lines mixing 4 concerns | BL = pure rules. Services = orchestration. Application Service = composition. |
| Dead-letter persistence mixed with decision | `logic.py` writes raw SQL to `notification_dead_letter` table | BL = classification rule only. Services & Jobs = queue persistence. |
| Notification dispatch mixed with decision | `logic.py` calls `notifier.notify(...)` | BL = decision. Services = dispatch. لا `notifier` import in BL. |
| Date parsing scattered | `date_utils` + `import_validator` + `record_form` + ad-hoc | Single source = BL.parse_date. All consumers via injection. |
| Color / category mapping duplicated | `colors.py` + UI-specific mappings | UI / Display owns visual mapping. BL provides status semantics. |
| Comment-only invariants | F-NNN markers as enforcement | Tests + types + assertions. Markers = documentation only. |
| Marker names replacing tests | F-001، F-011، CLI-07 inline | Each invariant has test (per Architecture Rules §7.2). |

---

## 19. Required Behavioral Guarantees

| Guarantee | Current behavior | Future requirement | Owner / consumer | Acceptance criteria |
|-----------|------------------|---------------------|-------------------|---------------------|
| **Deterministic deadline classification** | `classify(days, is_na, thresholds)` pure | preserved as pure function with typed inputs | BL produces، Application Service consumes | Same inputs → same output (test) |
| **Injected current date** | `date_utils` reads "today" implicitly in some paths | `current_date` MUST be parameter، NOT global | Application Service injects via ClockProvider | لا `date.today()` in BL (CI grep) |
| **Threshold-policy driven classification** | thresholds dict member driven | typed `ThresholdPolicy` parameter | Configuration produces، BL consumes | Policy change → behavior change (test) |
| **EXPIRED behavior preserved** | unlimited nag (audit 2026-04-19) | preserved exactly | BL rule | EXPIRED + notify_expired=True → URGENT regardless of notified_today (test) |
| **DANGER / WARNING behavior preserved** | based on (status × notified_today × repeat_notifications) | preserved | BL rule | Decision table tested |
| **Invalid date handling** | `to_date` returns None، never raises | preserved | BL parser | Garbage input → success=False (test) |
| **DD/MM policy preserved or explicitly replaced** | DD/MM hardcoded silent | DatePolicy.format_priority configurable، default DD/MM/YYYY | BL parser + Configuration | Policy switch tested |
| **Notification decision no double-send** | DB-first ordering + added_ids set + F-011 atomicity | preserved via cycle context immutable snapshot | BL rule + Application Service composition | Same case_id twice in cycle → SUPPRESSED |
| **Notification category consistency** | EXPIRED=URGENT، DANGER=URGENT، WARNING=NORMAL | preserved | BL rule | Category test per status |
| **Import validation warnings vs blocking errors** | partial: `import_validator` + `cases_db._validate_case_fields` + `record_form` | single source: BL.validate_case_row returns ValidationResult | BL produces، Services / UI consume | Single source test (CI grep duplicate elim) |
| **Duplicate semantics** | 3-tuple (LOWER(TRIM)) per-scope | preserved as BL.compute_dedup_key + Database constraint match | BL rule + Database constraint | Constraint matches BL rule |
| **Status validation** | partial: `cases_db._validate_case_fields` + DB CHECK + UI form | single source: BL.validate_status_value | BL produces، Database enforces، UI displays | Single source test |
| **No domain imports of Database** | violated (logic.py:42) | static check forbids | BL never imports Repository | CI grep |
| **No UI duplicate rules** | violated (record_form duplicates cases_db) | UI calls Application Service which calls BL | UI never duplicates rules | Static check |
| **No settings direct read** | violated (logic.py reads settings_db) | typed Policy injected | BL receives، Configuration produces | CI grep |
| **Generation-aware policy refresh** | `_get_thresholds` + 2026-04-23 generation contract | Configuration owns cache + generation. BL stateless. | Configuration produces fresh policy، BL stateless | Stale-detection at Application Service level |
| **Dead-letter classification** | mixed in `logic.py` | BL.classify_dead_letter pure rule | BL classifies، Services persists | لا queue management in BL |

---

## 20. Technology / Representation Decisions

### 20.1 Pure functions vs class-based domain services

**Decision**: **Pure functions for deterministic rules + immutable data classes (Pydantic / dataclass / attrs — framework deferred to implementation blueprint) for typed inputs/outputs.**

**Why**:
- Current `deadline_status.classify` is pure function — role model.
- Pure functions = trivial testing، no hidden state، no mocking.
- Classes (when needed): for Policy objects + Result objects (immutable typed).
- لا "DomainService" class with methods + dependencies — that's Application Service concern.

**Rejected alternatives**:
- Class-based `DomainService` with methods: introduces state + dependencies + testing complexity.
- Function-based with hidden globals: current anti-pattern.

### 20.2 Typed result objects

**Decision**: **Typed immutable result objects (frozen dataclass-style or Pydantic frozen BaseModel).**

**Why**:
- `DeadlineStatusResult`، `NotificationDecision`، `ImportValidationResult` are typed objects.
- Immutability prevents accidental mutation post-decision.
- IDE autocomplete + type checking improves callsite correctness.
- Framework choice deferred — Pydantic v2 likely (consistency with Configuration/future) but final decision in implementation blueprint.

### 20.3 Decision tables

**Decision**: **Explicit decision tables for notification + classification decisions (as opposed to scattered if/else).**

**Why**:
- Notification decision = (status × notify_expired × repeat_notifications × notified_today) → outcome.
- Decision table = readable + testable + auditable.
- Implementation may use match/case، dict-driven، or rule engine — framework deferred.

### 20.4 Policy objects

**Decision**: **Typed immutable Policy objects (ThresholdPolicy، NotificationPolicy، DatePolicy، DomainPolicy).**

**Why**:
- Policies = configuration injected as typed objects.
- Immutable = same Policy + same inputs → same output (deterministic).
- لا raw dict parameters.

### 20.5 Error objects

**Decision**: **Typed immutable error / warning result fields (NOT exceptions for domain errors).**

**Why**:
- Pure functions never raise.
- Errors as result fields = composable (e.g., aggregate validation results).
- Exceptions reserved for true programming errors (invariant violations، not domain failures).

### 20.6 Current date provider

**Decision**: **`ClockProvider` utility provides `today() → date`. BL functions accept `current_date` parameter.**

**Why**:
- Injected = testable (freeze clock for tests).
- لا hidden global current date.
- DST / timezone considerations explicit.

### 20.7 Domain validation result structure

**Decision**: **`ValidationResult(is_valid، errors، warnings، normalized_row)` typed object.**

**Why**:
- Single shape for all validation paths.
- Aggregate results across rules.
- UI/Services consume uniformly.

### 20.8 Summary

- ✅ Pure functions for deterministic rules.
- ✅ Typed immutable result objects.
- ✅ Explicit policy inputs.
- ✅ لا hidden globals.
- ✅ لا direct settings / database access.
- ✅ Decision tables for complex rules.
- ✅ Errors as typed result fields، not exceptions.
- ✅ ClockProvider for current date.

---

## 21. Acceptance Criteria

### 21.1 Purity + determinism

- [ ] BL functions are pure (no I/O، no globals، no module-level mutation).
- [ ] Same input + same policy + same date = same result.
- [ ] لا `date.today()` in BL code (CI grep).
- [ ] لا global state in BL modules (no module-level dict mutated at runtime).

### 21.2 Static checks (CI grep)

- [ ] No direct Database imports in BL: `from modules import (cases_db|history_db|column_meta_db|settings_db|status_db|database)`.
- [ ] No direct Configuration imports: `from utils import (app_config|local_settings|setting_keys|secret_store)`.
- [ ] No UI imports in BL: `from PyQt6 import` OR `from ui import`.
- [ ] No Services orchestration imports: `from modules import (notifier|scheduler)`.
- [ ] لا SQL strings in BL modules.

### 21.3 Validation single-source

- [ ] No duplicate validation logic between BL + Repository + UI.
- [ ] BL.validate_case_row covers all current `cases_db._validate_case_fields` + `record_form._validate_fields` + `import_validator` rules.
- [ ] Database CHECK matches BL rule by construction.

### 21.4 Domain rule tests

- [ ] EXPIRED test: `days < 0 AND not is_na` → EXPIRED.
- [ ] DANGER test: `0 <= days <= danger_threshold` → DANGER.
- [ ] WARNING test: `danger < days <= alert_threshold` → WARNING.
- [ ] SAFE test: `days > alert_threshold` → SAFE.
- [ ] NA test: `is_na=True` OR `deadline=None AND not is_na` → NA.
- [ ] CR-4 clamp test: invalid policy → clamped behavior.
- [ ] CLI-07 test: `is_na=True + days≠None` → consistency_warning.
- [ ] Import row blocking error test.
- [ ] Import row fixable warning test.
- [ ] Duplicate detection test (matches Database constraint).
- [ ] Status validation test.

### 21.5 Notification decision tests

- [ ] Same cycle، same case_id twice → SUPPRESSED ("ALREADY_DECIDED_IN_CYCLE").
- [ ] EXPIRED + notify_expired=True → URGENT regardless of notified_today.
- [ ] EXPIRED + notify_expired=False → SUPPRESSED.
- [ ] DANGER + notified_today=True + repeat=False → SUPPRESSED.
- [ ] DANGER + notified_today=False → URGENT.
- [ ] WARNING + notified_today=False → NORMAL.

### 21.6 Date policy tests

- [ ] DD/MM/YYYY parsing default.
- [ ] Excel serial parsing.
- [ ] Arabic month parsing (نيسان → April).
- [ ] Invalid date → success=False (never raises).
- [ ] Format priority change → behavior change.

### 21.7 Settings / policy injection tests

- [ ] Threshold change → classification result changes.
- [ ] DatePolicy change → parsing behavior changes.
- [ ] NotificationPolicy change → decision changes.
- [ ] Generation refresh test (Application Service level، NOT inside BL).

### 21.8 Layer boundary tests

- [ ] لا direct Database imports in BL (CI grep).
- [ ] لا direct Configuration imports in BL (CI grep).
- [ ] لا UI duplicate validation (CI grep).
- [ ] لا Services duplicate notification rules (CI grep).

### 21.9 Cycle context tests

- [ ] No double notification per cycle.
- [ ] Cycle context immutable (BL doesn't mutate added_ids).

### 21.10 Composability tests

- [ ] Application Service composes Repository.read + BL.classify + Repository.write correctly.
- [ ] Constraint matches BL rule (Database CHECK reflects BL validation).

---

## 22. Open Questions

| Question | Why not decidable now | What evidence resolves it | Blocks implementation? | Owner |
|----------|----------------------|---------------------------|------------------------|-------|
| **Color / category mapping ownership** | `colors.py` currently DI-pattern utility. Per §5 entry 18، UI/Display likely owns visual mapping. But edge cases: printed reports may need shared mapping. | UI/future review of color usage patterns. | No (default = UI/Display owns، BL provides status semantics). | UI team. |
| **Status transition rules** | Initial scope = no transitions (any status to any). If future workflow requires restrictions، BL needs transition rules. | Product / workflow requirement. | No (default = open transitions). | Product. |
| **DeadLetterDisposition.next_attempt_after timing hint vs Services override details** | Ownership is resolved by Batch 6 / F-023: BL owns pure domain disposition only (`classify_dead_letter -> DeadLetterDisposition`); Cross-Cutting owns operational Reliability primitives; Services owns orchestration / queue lifecycle; Database owns persistence. The remaining detail is whether BL's `next_attempt_after` is only a domain hint or whether Services always overrides timing from queue/backoff policy. | Services & Jobs implementation review of queue lifecycle + timing semantics. | No (ownership resolved; pure BL disposition rule can be coded with nullable hint). | Services & Jobs + Business Logic. |
| **Time conventions type-safety** | Current 3-tier (UTC، local، julianday) documented in docstring only. Type-safe wrappers (`UTCDateTime`، `LocalDate`، `JulianDay`) candidate but adds complexity. | Implementation phase trial. | No (docstring contract sufficient initial). | Implementation team. |
| **Policy framework choice** | Pydantic v2 likely (consistency with Configuration/future). dataclass / attrs alternatives. | Implementation blueprint. | No (architecture-level OK). | Implementation team. |
| **Validation framework reuse** | BL validation may share rules with Configuration validation (e.g., range checks). Code reuse vs separation. | Implementation experience. | No (default = separate per-layer). | Implementation team. |
| **Decision table representation** | match/case (Python 3.10+) vs dict-driven vs rule engine. | Implementation phase. | No (architecture-level OK). | Implementation team. |
| **Per-scope rule variation** | Some rules may differ per workspace (e.g., scope-specific notification policy). Scope-aware policies. | Product / per-scope feature requirements. | No (default = scope-agnostic، scope-aware via Configuration policies). | Product + Configuration team. |
| **ClockProvider implementation** | Singleton vs DI. Test fixture support. | Implementation phase. | No (architecture-level OK). | Implementation team. |

### 22.1 Lazy open questions explicitly rejected

- ❌ "Should BL import repositories?" — decided No (§13).
- ❌ "Should BL read settings?" — decided No (§12).
- ❌ "Should UI duplicate validation?" — decided No (§15).
- ❌ "Should colors be Business-owned?" — decided No (§5 entry 18).
- ❌ "Should we add a grace window for EXPIRED?" — decided No (audit-pinned، §7.7).

---

## 23. Closure

### 23.1 Status

`00_business_logic_future_architecture.md` = جاهز للمُراجَعَة.

الملف:
- ✅ يَتَّخِذ ownership decisions strong مع justification.
- ✅ يَلتَزِم بـ Manifest + Architecture Rules + Database/future + Configuration/future.
- ✅ يَفصِل بين guarantee و implementation لكل decision.
- ✅ كل decision له risk + acceptance test.
- ✅ open questions كُلّها مع reason + resolution path + ownership.
- ✅ يَستَهدِف الهَدَف: **BL = single owner of domain rules، not orchestration / storage / UI / transport**.

### 23.2 Decisions made

- Pure functions for deterministic rules.
- Typed immutable result objects + Policy objects.
- Decision tables for complex rules.
- ClockProvider for current date (NOT `date.today()`).
- DatePolicy / ThresholdPolicy / NotificationPolicy / DomainPolicy injected from Configuration.
- لا Repository / Configuration / UI / Services imports in BL.
- Application Services compose Repository + BL.
- Validation single source = BL.
- EXPIRED unlimited preserved (audit-pinned).
- DD/MM/YYYY policy preserved (configurable via DatePolicy).
- Color / category mapping = UI/Display، NOT Business-owned.
- Dead-letter persistence = Services / Database، NOT BL.
- Cycle orchestration = Services & Jobs، NOT BL.

### 23.3 What remains open

- Status transition rules (default = no restrictions).
- DeadLetterDisposition `next_attempt_after` timing hint vs Services override details (ownership resolved by Batch 6 / F-023).
- Time conventions type-safety (default = docstring contract).
- Policy framework specifics (Pydantic v2 likely).
- Decision table representation.
- Per-scope rule variation.
- ClockProvider implementation specifics.
- Validation framework reuse with Configuration.

### 23.4 Next step

After approval:
1. **Implementation blueprint** for Business Logic (analogous to `02_database/future/01` and `06_configuration_and_identity/future/01`):
   - Pure function organization.
   - Typed result object framework choice.
   - Policy injection mechanics.
   - Decision table representation choice.
   - ClockProvider implementation.
   - Validation single-source migration plan.
   - Test strategy.
2. **Cross-layer review with Application Services design** (Services & Jobs/future) — composition patterns of Repository + BL + Communication.

### 23.5 Other layers to consult before implementation

- **Services & Jobs/future** (Application Service composition، cycle orchestration، dispatch).
- **UI/future** (display of decisions، form validation flow، color mapping).
- **Configuration & Identity/future** (Policy production، generation contract — already approved).
- **Database/future** (Repository contract، constraint match — already approved).

### 23.6 Confirmation

- ✅ no application code modified.
- ✅ no `current/` reports modified.
- ✅ no `02_database/future` files modified.
- ✅ no `06_configuration_and_identity/future` files modified.
- ✅ no governance files modified.
- ✅ exactly one file created: `layers/03_business_logic/future/00_business_logic_future_architecture.md`.
- ✅ no implementation written (no Python code، no schemas، no migrations).

---

> **`03_business_logic/future/00_business_logic_future_architecture.md`** = ownership + contracts + boundaries + behavioral guarantees + acceptance criteria.
>
> **يَنتَظِر اعتِماد المُستَخدِم قَبل بَدء implementation blueprint.**
