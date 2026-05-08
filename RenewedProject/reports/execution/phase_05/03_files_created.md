# Phase 5 — Files Created

> Per-file inventory of production code + tests added by Phase 5.
> **Status**: 🟢 COMPLETE — 8 sub-packages (post Phase 5 D-11 refactor)
> matching Phase 1 / 2 / 3 / 4 convention.

---

## Production files (`src/business_logic/`)

Per Phase 5 D-11 — 8 sub-packages mirroring the project-wide convention
established by Phase 1 (`shared_primitives/`) + Phase 2 (`configuration/`)
+ Phase 3 (`logging_diagnostics/`) + Phase 4 (`database/`).

### Top level

| File | Lines | Purpose |
|------|-------|---------|
| `__init__.py` | ~190 | Public API re-exports — 53 names from `__all__`. Downstream consumers (Phase 6 Application Services + tests) import from here without knowing sub-package layout (`from business_logic import classify, parse_date, ...`). |

### `contracts/` — cross-cutting types (Phase 1 convention)

| File | Lines | Step | Purpose |
|------|-------|------|---------|
| `__init__.py` | ~70 | — | Re-exports the 4 module surfaces (clock, errors, policies, results). |
| `clock.py` | ~95 | Step 3 | `ClockProvider` Protocol + `FrozenClockProvider` test fixture. |
| `errors.py` | ~200 | Step 1 | `Severity` + `ReasonCode` (54 codes) + `DomainValidationError` + `DomainValidationWarning` + `ConsistencyWarning`. |
| `policies.py` | ~190 | Step 2 | 7 `@runtime_checkable Protocol`s (`ThresholdPolicy`, `NotificationPolicy`, `DatePolicy`, `StatusPolicy`, `DedupPolicy`, `DeadLetterPolicy`, `DomainPolicy`). Re-exports Phase 2's `ExcelDateHandling` + `MonthLocale` types. |
| `results.py` | ~310 | Step 1 | 15 typed result objects + canonical Enums (`DeadlineStatus`, `NotificationCategory`, `MatchQuality`, `FailureReason`, `DeadLetterDispositionAction`). |

### Per-rule sub-packages (Step 4-10)

| Sub-package | File(s) | Step | Purpose |
|-------------|---------|------|---------|
| `deadlines/` | `__init__.py` + `deadlines.py` (~165 lines) | Step 4 | `CaseDeadlineInput` + `classify(input_) → DeadlineStatusResult`. CR-4 clamp + CLI-07 inconsistency + canonical 6-step ordering. |
| `dates/` | `__init__.py` + `dates.py` (~485 lines) | Step 5 | `parse_date(value, policy, *, column_confirmed_as_date) → DateParseResult` (13 format groups + F-018 prefix + F-019 epoch base 1899-12-30 + F-039 confirmation flow per Phase 5 D-09) + `is_likely_excel_serial` + `days_remaining`. |
| `notifications/` | `__init__.py` + `notifications.py` (~190 lines) | Step 6 | `NotificationDecisionInput` + `decide_notification(input_) → NotificationDecision`. Canonical 5-step evaluation order per F-025. |
| `deduplication/` | `__init__.py` + `deduplication.py` (~110 lines) | Step 7 | `CaseDedupInput` + `compute_dedup_key(input_) → DedupKey`. Per-field `str → strip → lower → NFC` normalization. |
| `status/` | `__init__.py` + `status_rules.py` (~250 lines) | Step 8 | `StatusValidationInput` + `validate_status_value` + `StatusMappingInput` + `map_status_for_import` (EXACT → CASE_INSENSITIVE → FUZZY → UNMATCHED). |
| `import_pipeline/` | `__init__.py` + `import_validation.py` (~330 lines) | Step 9 | `ColumnMapping` + `ImportRowInput` + `validate_case_row(input_) → ImportValidationResult`. Composes Steps 5 + 7 + 8. F-039 + CLI-07 fixable warnings. |
| `dead_letter/` | `__init__.py` + `dead_letter_rules.py` (~210 lines) | Step 10 | `DeadLetterDecisionInput` + `classify_dead_letter(input_) → DeadLetterDisposition` (RCG-005 / F-023 boundary + naming discipline). Always-GIVE_UP / Always-LOG_ONLY / retry-eligible × max_attempts. |

---

## Test files (`tests/unit/business_logic/`)

Per Phase 5 D-11 — mirrors `src/business_logic/` (8 sub-packages + a
`property/` sub-package for Hypothesis property tests).

### Top level

| File | Purpose |
|------|---------|
| `__init__.py` | empty package marker |
| `conftest.py` | Shared fixtures: `StubThresholdPolicy`, `StubNotificationPolicy`, `StubDedupPolicy`, `StubStatusPolicy`, `StubDeadLetterPolicy`, `date_policy_default`. Trivial `@dataclass(frozen=True, slots=True)` implementations of BL Protocols (per Phase 5 D-10 — BL tests use stdlib dataclasses, NOT Pydantic). |

### `contracts/` — cross-cutting test surface

| File | Tests | Coverage |
|------|-------|----------|
| `test_errors_and_results.py` | 45 | `ReasonCode` enum coverage; `Severity` 3 levels; frozen + slots invariants; `DomainValidationError` / `DomainValidationWarning` / `ConsistencyWarning`; `DeadlineStatus` canonical ordering; `DateParseResult` success/failure shape (incl. F-039); `DedupKey` equality + hash; `FailureReason` distinct from Cross-Cutting `FailureCategory`; `DeadLetterDispositionAction` naming. |
| `test_policies.py` | 9 | Per-Protocol structural-fit (each stub satisfies); Phase 2's Pydantic `DatePolicy` satisfies BL `DatePolicy` Protocol (regression guard for the BL-Configuration boundary); Phase 6 prerequisite gap documented (`NotificationConfig` does NOT yet satisfy `NotificationPolicy`). |
| `test_clock.py` | 13 | `ClockProvider` Protocol; `FrozenClockProvider` `today()` / `now_utc()` / `now_local()` + tzinfo invariants + determinism; **static-discipline scan**: zero `date.today()` / `datetime.now()` / `time.time()` / `datetime.utcnow()` / `time.monotonic()` calls anywhere in `src/business_logic/` (sub-packages included — uses `Path(__file__).resolve().parents[4]` to walk to the project root). |

### Per-rule test sub-packages

| Sub-package / file | Tests | Coverage |
|---|---|---|
| `deadlines/test_deadlines.py` | 24 | 5 status branches (NA / EXPIRED / DANGER / WARNING / SAFE) + boundary tests + CR-4 clamp tests (negative, danger ≥ alert, alert==0 collapse) + CLI-07 inconsistency warning + NA-wins ordering + determinism + system-clock independence. |
| `dates/test_dates.py` | 76 | All 13 format groups acceptance tests (per Blueprint §8.15) — each group has at least one test. F-019 load-bearing test: `parse_date(45000) → date(2023, 3, 15)`. F-019 boundary tests (serials 1, 61). F-018 prefix tests (default + case-insensitive + custom Arabic + unknown-prefix-no-fabrication). F-039 confirmation flow (Phase 5 D-09): unconfirmed numeric → `SUSPICIOUS_F039_MEDIAN_PRE_1970`; confirmed → F-019 conversion. `is_likely_excel_serial` heuristic. DD/MM acid test. Two-digit year cutoff boundary. Public API never raises. `days_remaining` pure subtraction. |
| `notifications/test_notifications.py` | 37 | RCG-006 / F-025 dedup-distinction regression guards (load-bearing): EXPIRED + notify_expired=True + notified_today=True still URGENT; EXPIRED + cycle dedup → SUPPRESSED; EXPIRED + notify_expired=False precedes cycle dedup. DANGER / WARNING decision branches × notified_today × repeat. Cycle dedup uniform across statuses. **Decision-table coverage matrix** (parametrized 18-row): exhaustive (status × notify_expired × repeat × notified_today × in_cycle) test. Determinism. CycleContext immutability. |
| `deduplication/test_deduplication.py` | 17 | Lower / trim normalization. NFC normalization (composed vs decomposed Arabic). NULLIF semantics (essential field empty → `is_essential_complete=False`). Scope-awareness. Hash-as-set-key invariant. Field ordering follows policy. |
| `status/test_status_rules.py` | 23 | Validation: empty / whitespace / missing / too-long / null-byte / disallowed-chars rejection. Arabic + English + composite names accepted. Mapping: exact / case-insensitive / fuzzy (with threshold tuning) / unmatched (suggestions surfaced). Determinism. |
| `import_pipeline/test_import_validation.py` | 20 | Required-field check. Deadline parse: valid → ISO normalized; failure → blocking; missing-with-not-NA → blocking; is_na with valid deadline → CLI-07 fixable warning. F-039: unconfirmed column produces fixable warning (NOT blocking); confirmed column converts per F-019. Status mapping: exact match → status_id; unmappable + create-disabled → blocking; unmappable + create-enabled → fixable warning. Dedup hint propagated to `normalized_row['_dedup_key']`. Determinism + invalid-input returns `normalized_row=None`. |
| `dead_letter/test_dead_letter_rules.py` | 31 | Always-GIVE_UP categories (AUTH_ERROR / SERVER_REJECTED / CASE_NOT_FOUND / PERMANENT_ERROR) regardless of attempt count. Always-LOG_ONLY categories (TOMBSTONE_RACE / USER_CANCELLED). Retry-eligible categories (NETWORK_TIMEOUT / TRANSPORT_ERROR / SERVER_ERROR / UNKNOWN) × attempt-count boundary. SERVER_ERROR uses longer backoff (thundering herd avoidance). Exponential backoff growth. Determinism. **F-023 boundary discipline regression guards**: action enum naming (`RETRY_REQUESTED`, `GIVE_UP`, `LOG_ONLY`); CI-grep-style scan that NO Cross-Cutting Reliability primitive imports appear; BL `FailureReason` distinct from Cross-Cutting `FailureCategory`. Cross-layer consumer pattern smoke. |

### `property/` — Hypothesis property-based tests

| File | Tests | Coverage |
|------|-------|----------|
| `property/test_property.py` | 11 | Hypothesis property tests (per Phase 5 D-07 + I21 baseline): `parse_date` never raises on any input; `classify` deterministic across 200 random samples + status is always canonical enum member; `compute_dedup_key` deterministic + ASCII lower/trim idempotent; `classify_dead_letter` always-GIVE_UP categories never produce RETRY_REQUESTED + always-LOG_ONLY categories always produce LOG_ONLY; `decide_notification` SAFE/NA always SUPPRESSED; F-025 regression guard (EXPIRED + notify_expired=True never dedupes via notified_today). |

---

## Configuration files updated

| File | Change |
|------|--------|
| `pyproject.toml` | Added `[[tool.mypy.overrides]]` block for `business_logic.*` (strict mode + `disallow_any_explicit = false` for `Mapping[str, Any]` in `row_data` / `context` / `normalized_row` / `status_data` per Phase 5 D-03). Added `[tool.ruff.lint.per-file-ignores]` for `src/business_logic/**/*.py` (C901 / S110 / RUF003 / PLR0911 / PLR0912 / E501 — justified per Blueprint §3 + §8.4 decision-table complexity + §14 boundary tables) and `tests/unit/business_logic/**/*.py` (S101 / RUF003 / SLF001 / RUF002 / RUF001 / PLR2004). |

---

## Decisions documents updated / created

| File | Change |
|------|--------|
| `reports/execution/phase_05/00_INDEX.md` | Created (pre-code) — fix progress map. |
| `reports/execution/phase_05/01_evidence_log.md` | Created (pre-code) — 11-section evidence log; cited every primary source read before any code was written. |
| `reports/execution/phase_05/02_decisions_log.md` | Created (pre-code) — 10 decisions (D-01 … D-10) including 2 user-resolved questions (Q-PH5-01 + Q-PH5-02). |
| `reports/execution/phase_05/03_files_created.md` | This file. |
| `reports/execution/phase_05/99_completion.md` | Created at completion. |
| `reports/decisions/new_findings/00_INDEX.md` | Updated — added 2 new findings (F-039 UX policy, Phase 6 prerequisite). |
| `reports/decisions/new_findings/02_tw06_f039_ux_policy.md` | Created — RESOLVED (Option A, user-approved). |
| `reports/decisions/new_findings/03_phase6_configuration_extension_for_bl_policies.md` | Created — OPEN as Phase 6 prerequisite. |

---

## File counts summary

- **Production source structure**: 8 sub-packages under `src/business_logic/` (`contracts/` + 7 rule sub-packages); 20 Python files total (top `__init__.py` + 8 sub-package `__init__.py` + 11 module files).
- **Test structure**: 9 sub-packages under `tests/unit/business_logic/` (mirrors src + `property/`); 22 Python files total (top `__init__.py` + 1 conftest + 9 sub-package `__init__.py` + 11 test modules).
- **Decision / evidence / finding documents**: 8 files (5 under `phase_05/` + 3 under `new_findings/`).
- **Configuration changes**: 1 (pyproject.toml — mypy override + ruff per-file-ignores for `business_logic.*`).
- **Tests added**: 306 BL tests (244 unit + 11 Hypothesis property + 51 decision-table parametrized rows).
- **Tests project-wide**: 858 (552 prior + 306 new) — all green.

---

## Sub-package convention summary (post Phase 5 D-11)

`src/business_logic/` now follows the same layout pattern as Phase 1 / Phase 2 / Phase 3 / Phase 4:

| Project layer | Sub-packages | Top-level convention |
|---|---|---|
| `src/shared_primitives/` (Phase 1) | 5 (`contracts/` + `correlation/` + `events/` + `reliability/` + `threading/`) | `__init__.py` re-exports from sub-packages |
| `src/configuration/` (Phase 2) | 10+ (`cache/` + `contracts/` + `firstrun/` + `identity/` + `migration/` + `models/` + `provider/` + `registry/` + `role/` + `secrets/`) | `__init__.py` re-exports from sub-packages |
| `src/logging_diagnostics/` (Phase 3) | 10+ (`bootstrap/` + `correlation/` + `diagnostics/` + `external/` + `health/` + `loggers/` + `markers/` + `metrics/` + `observers/` + `records/`) | `__init__.py` re-exports from sub-packages |
| `src/database/` (Phase 4) | 9 (`audit/` + `contracts/` + `dynamic_fields/` + `engine/` + `lifecycle/` + `migrations/` + `repositories/` + `schema/` + `search/`) | `__init__.py` re-exports from sub-packages |
| **`src/business_logic/` (Phase 5 — D-11)** | **8** (`contracts/` + `dates/` + `dead_letter/` + `deadlines/` + `deduplication/` + `import_pipeline/` + `notifications/` + `status/`) | **`__init__.py` re-exports from sub-packages** |

---

> **التاريخ**: 2026-05-08 (refactor applied per user feedback).
> **Status**: 🟢 COMPLETE — every step shipped per Blueprint §22.1 (1-10) + sub-package layout per Phase 5 D-11.
