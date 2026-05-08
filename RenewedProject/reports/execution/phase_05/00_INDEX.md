# Phase 5 — Business Logic — Report Index

> **Status**: 🟢 **COMPLETED CLEAN** (2026-05-08).
> **Phase**: 5 / 10.
> **Source-of-Truth**: `reports/roadmap/phases/phase_05_business_logic.md` + `layers/03_business_logic/future/00_*.md` + `layers/03_business_logic/future/01_*.md §22.1` Steps 1-10 (Step 11 → Phase 6).
> **Started**: 2026-05-08 (Phase 4 acceptance approved by user).
> **Completed**: 2026-05-08 (10 BL steps + 306 tests + all gates green).

---

## Files in this folder

| File | Purpose | Status |
|------|---------|--------|
| `00_INDEX.md` | This file — progress map + open-questions pointer. | 🟡 In progress |
| `01_evidence_log.md` | What was read before writing any code. Sources + section ranges + key findings. | 🟢 Drafted (pre-code phase) |
| `02_decisions_log.md` | Per-decision: source-of-truth + rationale + alternatives + risk. | 🟡 First entries drafted; STOP gate at D-01 + D-02 (need user) |
| `03_files_created.md` | Per-file inventory of production code added. | ⏸ Empty (no code yet) |
| `99_completion.md` | 10-section completion report (written at end). | ⏸ Empty |

---

## Order of operations (followed strictly per user directive 2026-05-08)

1. ✅ **Read first** — `reports/roadmap/phases/phase_05_business_logic.md` + Phase 5 evidence + Phase 1-4 carry-overs + BL Architecture + BL Implementation Blueprint + Manifest §3-§8 + Cross-Cutting §19.2 + BL preservation summary + BL current 02 + 06 + TW-06 detail.
2. ✅ **Document evidence** — `01_evidence_log.md`.
3. 🟡 **Draft decisions log** — `02_decisions_log.md` (every decision with citation).
4. 🛑 **STOP at first open question that needs user input** — `02_decisions_log.md §Open Questions` (this section is the gate).
5. ⏸ Code (after user resolves Open Questions).
6. ⏸ Tests + gates.
7. ⏸ Final completion report.

---

## Phase 5 boundaries (per roadmap + Blueprint §22.1)

**Steps 1-10 land in Phase 5** (pure BL functions):

1. Domain enums + result models (`results.py` + `errors.py` + status/category/reason enums).
2. Policy Protocol contracts (`policies.py`).
3. ClockProvider boundary (`clock.py`).
4. Deadline classification (`deadlines.py`).
5. Date parsing + DatePolicy (`dates.py`).
6. Notification decision (`notifications.py`).
7. Deduplication rules (`deduplication.py`).
8. Status validation (`status_rules.py`).
9. Import validation (`import_validation.py`).
10. Dead-letter decision (`dead_letter_rules.py`).

**Step 11 explicitly defers to Phase 6** (Application Service boundary adapters under Services & Jobs).

**Steps 12-14 = cross-phase**:
- Step 12 (Static checks) → distributed across Phase 5 + Phase 6.
- Step 13 (Table-driven tests) → Phase 5.
- Step 14 (Integration tests) → Phase 6.

---

## Hard constraints (per Cross-Cutting §19.2 + BL §3 + BL Blueprint §3 + Manifest §6)

Zero of the following inside `src/business_logic/`:

- ❌ Repository imports (`from database.repositories import ...`).
- ❌ Database engine / SQL imports.
- ❌ Configuration internals imports (`from configuration.stores import ...`).
- ❌ Cross-Cutting Eventing imports (`event_bus.publish` / `EventPublisher` / `EventSubscriber`).
- ❌ Cross-Cutting Reliability primitive imports (`RetryPolicy` / `RetryExecutor` / `TimeoutPolicy` / `CircuitBreaker` / `BreakerRegistry` / `NestedRetryGuard` / `FailureClassifier` / `FailureCategory`).
- ❌ PyQt6 imports.
- ❌ `from utils.app_config` / `from utils.settings_db` / `from utils.setting_keys` (legacy patterns).
- ❌ `date.today()` / `datetime.now()` / `time.time()` (must inject `current_date` via `ClockProvider`).
- ❌ Mutable module-level state (no `_cached_thresholds`, no `_dead_letter`, no `_INCONSISTENCY_SEEN`).

---

## Open questions — RESOLVED 2026-05-08

Both questions resolved by user (verbatim: «Q-PH5-01: اعتمد Option A (بنعطي المستخدم حرية الاختيار لو اراد العمود تاريخ اولا) / Q-PH5-02: اعتمد Option A»):

1. ✅ **Q-PH5-01 RESOLVED**: TW-06 (F-039 1970 false-positive) — Option A approved. BL emits typed `DateParseResult(success=False, parse_reason='SUSPICIOUS_F039_MEDIAN_PRE_1970')` for unconfirmed columns. Application Service surfaces a fixable warning; user decides whether to interpret the column as Excel-serial dates. Recorded in `02_decisions_log.md D-09` + `reports/decisions/new_findings/02_tw06_f039_ux_policy.md`.
2. ✅ **Q-PH5-02 RESOLVED**: BL Phase 5 defines `ThresholdPolicy` / `NotificationPolicy` / `DatePolicy` / `DomainPolicy` as `typing.Protocol` shapes; Phase 5 does NOT modify Configuration. Phase 6 prerequisite tracked in `reports/decisions/new_findings/03_phase6_configuration_extension_for_bl_policies.md`. Recorded in `02_decisions_log.md D-10`.

---

## Final gate run (verbatim, post Phase 5 D-11 sub-package refactor)

```
$ ruff check src tests        → All checks passed!
$ ruff format --check src tests → 339 files already formatted
$ mypy --config-file pyproject.toml src → Success: no issues found in 223 source files
$ pytest tests -q             → 858 passed in 13.99s
$ pre-commit run --all-files  → all hooks Passed (12 / 12)
```

(Phase 5 added 306 tests — 552 prior tests still passing → zero regressions; sub-package refactor introduced zero behavioral change.)

---

## Decisions made (11)

| ID | Title |
|----|-------|
| D-01 | Phase 5 deliverables = Steps 1-10 of Blueprint §22.1 (Step 11 → Phase 6) |
| D-02 | Module layout per Blueprint §5.1 (11 modules + `__init__.py`) |
| D-03 | Frozen dataclasses + Enums + Pydantic via Protocol duck-typing |
| D-04 | Pure functions; no I/O; no `date.today()` (ClockProvider injection) |
| D-05 | Respect Batch-6 reconciliation boundaries (F-018 + F-019 + F-023 + F-024 + F-025) |
| D-06 | Forbidden patterns enforced via static checks + structural-discipline tests |
| D-07 | Table-driven + Hypothesis tests per `02_decisions_log.md` |
| D-08 | DatePolicy consumed via Protocol duck-typing |
| D-09 | Q-PH5-01 RESOLVED — F-039 UX = Option A (typed warning + user choice) |
| D-10 | Q-PH5-02 RESOLVED — BL Protocols only; Phase 6 extends Configuration |
| **D-11** | **Sub-package layout** (post user feedback 2026-05-08) — widen Blueprint §5.1's flat layout into 8 sub-packages (`contracts/` + 7 rule sub-packages) matching Phase 1 / 2 / 3 / 4 convention. Tests mirror. Public API stable; zero behavioral change. |

---

> **التاريخ**: 2026-05-08.
> **الحالة**: 🟢 **COMPLETED CLEAN** — Phase 5 closure + Phase 6 progression authorized.
