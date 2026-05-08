# 02 — Finding: TW-06 (F-039 1970 false-positive) — UX Policy

> **🟢 RESOLVED 2026-05-08**: User chose Option A — BL emits a typed warning + the user keeps the choice. See §Resolution at bottom.

---

## Phenomenon

The legacy `utils/date_utils.py` parser includes a heuristic: if a column is dominated by serial-shaped numbers and the median resulting year is < 1970, the column is "suspicious" — likely Excel-serial misinterpretation of small ints (e.g., a "version number" column being read as Excel-serials). The legacy code surfaces this as a UX concern that needs operator confirmation.

The Phase 5 roadmap §7 carries this forward as Tripwire **TW-06**:
> «UX policy decision via `decisions/user_overrides/` أَو `decisions/new_findings/` قبل Step 5 (Date parsing). Phase 5 يَنتَظِر decision لو needed.»

The audit gate (`audit/final_readiness_gate.md §6.5`) lists it as «UX policy decision pending. Not pre-roadmap blocker.» — but pre-Phase-5 blocker per the roadmap.

## Evidence

- `layers/03_business_logic/current/06_date_parsing.md §3.4` line 60-63: «Detection heuristic: pure number 0-100000-ish range. F-039 fix added user confirmation لو median_year < 1970 (suggests serial misinterpretation of small ints).»
- `layers/03_business_logic/future/01_business_logic_implementation_blueprint.md §8.8` lines 756-772:
  - «**F-039 median heuristic**: rule = `is_likely_excel_serial(value, column_context) → bool`. Heuristic input: column-level statistics (median, count of serial-shaped values). Result: BL classifies "likely serial" but **does NOT** decide user prompt — Application Service surfaces fixable warning. Suspicious column (median_year < 1970) triggers F-039 confirmation flow, NOT silent conversion.»
- `layers/03_business_logic/future/01_business_logic_implementation_blueprint.md §8.4` group 7: Excel serial number formats are conditional on user / Application Service confirmation.
- `audit/final_readiness_gate.md §6.5` row 7: «F-039 1970 false-positive — UX policy decision pending per audit cross-reference §F-027. Not pre-roadmap blocker.»

## Impact

| Concern | Impact |
|---------|--------|
| Phase 5 Step 5 (Date parsing) | **CANNOT BEGIN** without UX policy decision |
| BL Blueprint §8.4 Group 7 (Excel serial) acceptance | Test surface depends on UX policy |
| Phase 6 Application Service wiring | Application Service flow depends on what BL emits |
| Operator UX | Wrong choice = silent corruption (Option B) OR over-warning (Option C) |

## Options Considered

| # | Description | Pros | Cons |
|---|---|---|---|
| **A** ✅ | BL emits `DateParseResult(success=False, parse_reason='SUSPICIOUS_F039_MEDIAN_PRE_1970')` for unconfirmed columns. Application Service surfaces fixable warning. User decides whether the column should be interpreted as Excel-serial dates. | Matches Blueprint §8.8 explicit rule. No silent corruption. User has agency. F-039 confirmation flow preserved from current. | Application Service must wire the user-prompt flow correctly (Phase 6 deliverable). |
| B | Auto-convert with logged WARNING when median < 1970. | No user friction. | **Silent corruption risk**. User never sees the warning unless they read logs. Violates Blueprint §8.8 «NOT silent conversion». |
| C | Refuse the column entirely as blocking error. | Strong protection. | Over-warning — even legitimate Excel-export columns with mixed dates get rejected. Worse UX than A. |

## My Stance (As Executor)

**Option A** is the only option consistent with BL Blueprint §8.8 + the user's product principle of «giving the user the freedom to choose». The Blueprint is explicit that BL classifies suspicion but never silently converts — that's exactly Option A.

## Resolution

🟢 **RESOLVED 2026-05-08 — User chose Option A.**

### User input (verbatim)

> «Q-PH5-01: اعتمد Option A (بنعطي المستخدم حرية الاختيار لو اراد العمود تاريخ اولا)».

The clarification "بنعطي المستخدم حرية الاختيار لو اراد العمود تاريخ اولا" makes the product intent explicit: when the parser is uncertain, the user gets to decide whether the column should be interpreted as date-typed. No silent conversion. No silent rejection. A fixable warning prompts the user, and the user's answer drives the next step.

### Implementation

**Phase 5 (BL)**:
1. `business_logic/dates.py` exports two pure helpers:
   - `is_likely_excel_serial(value: int | float, column_context: ColumnContext) → bool` — pure rule taking column-level statistics.
   - `parse_date(value, policy: DatePolicy) → DateParseResult` — public parser. For numeric values, it consults `policy.excel_handling.column_confirmed_as_date` (a flag set by the Application Service after user confirmation):
     - `True` → convert per F-019 epoch base (`1899-12-30 + timedelta(days=int(value))`).
     - `False` (default) → return `DateParseResult(success=False, parse_reason='SUSPICIOUS_F039_MEDIAN_PRE_1970', original_value=str(value), parsed_date=None)`.
2. `business_logic/errors.py:ReasonCode.SUSPICIOUS_F039_MEDIAN_PRE_1970` — stable enum value. UI maps to user-facing i18n message via catalog (Phase 8).

**Phase 6 (Application Service / Import pipeline)**:
1. Stage 1 (read): excel_importer reads file.
2. Stage 1.5 (column statistics): Application Service computes column-level statistics (median, serial_count, total_count) per date-typed column candidate. Uses `business_logic.dates.is_likely_excel_serial(...)` to classify each column as suspicious or not.
3. Stage 2 (validate): Application Service surfaces suspicious columns as fixable warnings to the user via UI (which uses ReasonCode → i18n catalog).
4. User responds: «yes, interpret as dates» OR «no, keep as numbers».
5. Stage 2.5 (re-validate): with user choice known, Application Service re-runs `parse_date` per row using `policy.excel_handling.column_confirmed_as_date` set per the user's response.
6. Stage 3 (write): rows commit with the correct date interpretation.

### Acceptance Test (must land in Phase 5 tests)

- [ ] `parse_date(45000, DatePolicy.with_f039_unconfirmed())` → `DateParseResult(success=False, parse_reason='SUSPICIOUS_F039_MEDIAN_PRE_1970', original_value='45000', parsed_date=None)`.
- [ ] `parse_date(45000, DatePolicy.with_f039_confirmed())` → `DateParseResult(success=True, parsed_date=date(2023, 3, 15), original_value='45000', parse_reason=None)`.
- [ ] `is_likely_excel_serial(45000, ColumnContext(median_year=1965, serial_count=42, total_count=50))` → `True`.
- [ ] `is_likely_excel_serial(45000, ColumnContext(median_year=2020, serial_count=42, total_count=50))` → `False`.
- [ ] `parse_date(45000, DatePolicy.with_f039_unconfirmed())` does NOT raise an exception (BL public API never raises on parse failure).

### Status

🟢 **RESOLVED 2026-05-08** — implementation begins immediately.

---

## References

- `reports/execution/phase_05/02_decisions_log.md D-09` — full implementation decision recorded with cross-phase impact analysis.
- `layers/03_business_logic/future/01_business_logic_implementation_blueprint.md §8.8`.
- `reports/roadmap/phases/phase_05_business_logic.md §7`.
- `reports/roadmap/04_carry_forward_tripwires.md TW-06`.

---

> **التاريخ**: 2026-05-08.
> **Severity**: ~~BLOCKER~~ → **RESOLVED** (Option A approved by user).
> **Closure**: F-039 UX policy implemented in Phase 5 + wired in Phase 6 import pipeline.
