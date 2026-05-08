# Phase 5 — Business Logic

> Source: `03_business_logic/future/01_business_logic_implementation_blueprint.md §22.1` — steps 1-10 (pure BL; step 11 → Phase 6).

---

## 1. Goal

كِتابَة Business Logic pure functions: domain enums + Policy Protocols + Clock + Deadline classification + Date parsing + Notification decisions + Deduplication + Status validation + Import validation + Dead-letter classification.

> **CRITICAL**: BL = pure functions. لا I/O، لا state، لا Repository imports، لا Eventing، لا Reliability primitives (per `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md §19.2`).

---

## 2. Source Citation

- **Primary**: `03_business_logic/future/01_business_logic_implementation_blueprint.md §22.1` (lines 2183-2199) — 14 steps total، Phase 5 = steps 1-10.
- **Architecture**: `03_business_logic/future/00_business_logic_future_architecture.md §3` (BL pure deterministic).
- **Cross-Cutting**: `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md §19.2` (BL stays out of Eventing + Reliability primitives).

---

## 3. Coding-Time Dependencies

**Phase 2** (Configuration's typed Policy Protocol contracts).

> Phase 5 لا يَعتَمِد على Phase 4 (Database) عند coding-time. BL = pure functions، لا Repository imports.

> Phase 5 **parallel-eligible** with Phase 3 + Phase 4 بَعد Phase 2.

**Source**:
- `03_business_logic/future/01_*.md §22.1 step 2`: «Policy Protocol contracts ... يَستَهلِك Configuration's Pydantic models».
- `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md §3.11`: «BL doesn't consume primitives».
- `research/11_implicit_inferences.md II-04`.

---

## 4. Deliverables

| Component | File | Source Step |
|-----------|------|-------------|
| Domain enums + result models | `src/business_logic/results.py` + `errors.py` + `enums.py` | Step 1 |
| Policy Protocol contracts | `src/business_logic/policies.py` | Step 2 |
| ClockProvider boundary | `src/business_logic/clock.py` | Step 3 |
| Deadline classification | `src/business_logic/deadlines.py` | Step 4 |
| Date parsing + DatePolicy | `src/business_logic/dates.py` | Step 5 |
| Notification decision | `src/business_logic/notifications.py` | Step 6 |
| Deduplication rules | `src/business_logic/deduplication.py` | Step 7 |
| Status validation | `src/business_logic/status_rules.py` | Step 8 |
| Import validation | `src/business_logic/import_validation.py` | Step 9 |
| Dead-letter decision | `src/business_logic/dead_letter_rules.py` | Step 10 |

> **Step 11 (Application Service boundary adapters) → Phase 6** (per `§22.1` line 2195: «Application Service boundary adapters (under Services & Jobs، compose BL + Repository)»).

> **Steps 12-14 (static checks + tests + integration tests) = cross-phase**:
> - Step 12 (Static checks) → distributed across Phase 5 (BL static rules) + Phase 6 (Services boundary checks).
> - Step 13 (Table-driven tests) → Phase 5 (BL pure function coverage).
> - Step 14 (Integration tests) → Phase 6 (Application Services integration).

---

## 5. Steps

per `03_business_logic/future/01_*.md §22.1`:

| Step | Component | Citation |
|------|-----------|----------|
| 1 | Domain enums and result models | line 2185 |
| 2 | Policy Protocol contracts | line 2186 |
| 3 | ClockProvider boundary | line 2187 |
| 4 | Deadline classification | line 2188 |
| 5 | Date parsing and DatePolicy | line 2189 |
| 6 | Notification decision | line 2190 |
| 7 | Deduplication rules | line 2191 |
| 8 | Status validation | line 2192 |
| 9 | Import validation | line 2193 |
| 10 | Dead-letter decision | line 2194 |

### 5.1 Forbidden Orderings (per `§22.3`)

- ❌ Pure BL functions قبل result models defined (line 2221).
- ❌ Application Service composition قبل BL + Repository contracts ready (Step 11 = Phase 6).
- ❌ Integration tests قبل unit tests pass.
- ❌ Coding قبل static checks enforced (regression risk).
- ❌ Dead-letter queue orchestration قبل Services & Jobs queue lifecycle contract reviewed.
- ❌ Import validation قبل date parsing + deduplication + status rules.

---

## 6. Acceptance Criteria

per `03_business_logic/future/00_*.md` § Acceptance + `01_*.md §22.2`:

### 6.1 BL Purity

- [ ] zero Repository imports (per `§3` + `§22.1 step 11` deferred).
- [ ] zero `event_bus` imports (per Cross-Cutting §19.2).
- [ ] zero Reliability primitive imports (RetryExecutor / CircuitBreaker — per Cross-Cutting §19.2).
- [ ] zero `from utils.app_config` / `from utils.settings_db` imports.
- [ ] zero `from PyQt6` imports.

### 6.2 Domain Logic Behavior

- [ ] Deadline classification deterministic + clamp + CLI-07 (per `§22.2 step 4`).
- [ ] DatePolicy.input_prefixes field present (per Manifest §4.17 + Batch 6 / F-018).
- [ ] Date parsing supports ≥ 13 format groups (per `01_*.md §22` formats).
- [ ] Excel epoch base **1899-12-30** (NOT 1900-01-01) per `05_services_and_jobs/future/01_*.md:880`.
- [ ] Notification decision considers daily-dedup + same-cycle idempotency (per Services Blueprint §9).
- [ ] DeadLetterDisposition pure-function output (per BL Architecture §5 entry 25).

### 6.3 Test Coverage

- [ ] Table-driven tests for every BL function (per `§22.1 step 13`).
- [ ] Hypothesis property-based tests for date parsing + deadline arithmetic + idempotency keys (per `decisions/baseline/I21_hypothesis.md`).
- [ ] BL coverage ≥ 95% (BL is pure — easy to test).

---

## 7. Tripwires

| Tripwire | Mitigation in Phase 5 |
|----------|------------------------|
| **TW-06** (F-039 1970 false-positive) | UX policy decision via `decisions/user_overrides/` أَو `decisions/new_findings/` قبل Step 5 (Date parsing). Phase 5 يَنتَظِر decision لو needed. |
| **TW-09** (anti-patterns) | Static checks: forbid Repository imports, forbid event_bus imports, forbid Reliability primitive imports. |

---

## 8. Risks

| Risk | Mitigation in Phase 5 |
|------|------------------------|
| **R-10** (Test coverage drift) | Step 13 (Table-driven tests) + Hypothesis (per I21). BL is pure → high coverage achievable. |

---

## 9. Static Checks / CI

### 9.1 New Static Checks (WARNING → ERROR after step 10)

per `03_business_logic/future/01_*.md §29` Forbidden Imports table:

- Forbid `from database` / `from src.database` imports.
- Forbid `event_bus` imports.
- Forbid `circuit_breaker` / `retry` / `BreakerRegistry` / `RetryExecutor` imports.
- Forbid `from PyQt6` imports.
- Forbid `from configuration.stores` (use Policy Protocol injection).
- Forbid `from utils.app_config` / `from utils.settings_db` (legacy patterns).

### 9.2 RCG-005 / F-023 Boundary Discipline

- BL MAY own pure-function domain disposition rules (`classify_dead_letter` → `DeadLetterDisposition`) — NOT Reliability primitives.
- Naming discipline: `DeadLetterDisposition` (NOT `DeadLetterDecision` / `RetryClassification` / `FailureClassifier output`) per Cross-Cutting §19.2.
- BL `FailureReason` enum ≠ Cross-Cutting `FailureCategory` (16-value operational enum). Keep في separate modules.

**Source**: `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md §19.2` line 1827-1830.

---

## 10. Phase Completion Gate

- [ ] §6 Acceptance Criteria كلها ✅.
- [ ] Universal Quality Gates §1.1-1.9.
- [ ] phase report مَكتوب في `reports/execution/phase_05_business_logic_completion.md`.
- [ ] BL static checks active (WARNING mode initially، ERROR mode بَعد all 10 steps complete).
- [ ] Step 11 explicitly NOT in this phase (deferred to Phase 6).

---

> **التاريخ**: 2026-05-07.
> **الحالة**: Phase 5 spec مَكتوبَة. parallel-eligible مع Phase 3 + Phase 4 بَعد Phase 2.
