# 05 — Business Logic Evidence

## المصدر

`layers/03_business_logic/future/01_business_logic_implementation_blueprint.md` — **§22 Build Sequencing** (lines 2181-2227).

## §22.1 Order — 14 Steps (verbatim)

| Step | Component | Source line |
|------|-----------|-------------|
| 1 | Domain enums and result models (`business_logic/results.py` + `errors.py` + status/category/reason enums) | 2185 |
| 2 | Policy Protocol contracts (`business_logic/policies.py`) | 2186 |
| 3 | ClockProvider boundary (`business_logic/clock.py`) | 2187 |
| 4 | Deadline classification (`business_logic/deadlines.py`) | 2188 |
| 5 | Date parsing and DatePolicy (`business_logic/dates.py`) | 2189 |
| 6 | Notification decision (`business_logic/notifications.py`) | 2190 |
| 7 | Deduplication rules (`business_logic/deduplication.py`) | 2191 |
| 8 | Status validation (`business_logic/status_rules.py`) | 2192 |
| 9 | Import validation (`business_logic/import_validation.py` — depends on dates، deduplication، status_rules) | 2193 |
| 10 | Dead-letter decision (`business_logic/dead_letter_rules.py`) | 2194 |
| 11 | Application Service boundary adapters (under Services & Jobs، compose BL + Repository) | 2195 |
| 12 | Static checks (CI grep rules، import linter config) | 2196 |
| 13 | Table-driven tests (BL pure function coverage) | 2197 |
| 14 | Integration tests (Application Services with Database + Configuration) | 2198 |

## §22.3 What must NOT happen out of order (verbatim)

- ❌ Pure BL functions before result models defined.
- ❌ Application Service composition before BL + Repository contracts ready.
- ❌ Integration tests before unit tests pass.
- ❌ Coding before static checks enforced (regression risk).
- ❌ Dead-letter queue orchestration before Services & Jobs queue lifecycle contract is reviewed.
- ❌ Import validation before date parsing + deduplication + status rules.

## Critical Step 11

**Verbatim**: «Application Service boundary adapters (**under Services & Jobs**، compose BL + Repository).»

→ Application Services في BL Phase **تَنتَقِل** إلى Services & Jobs Phase (Phase 6).

## استخلاص للـ Roadmap

- **Phase 5 = BL pure** = **Steps 1-10**.
- **Step 11 → Phase 6** (Services & Jobs).
- **Step 12 (Static checks) → distributed**: BL static rules in Phase 5، Services boundary checks في Phase 6.
- **Step 13 (Table-driven tests) → Phase 5** (BL pure function coverage).
- **Step 14 (Integration tests) → Phase 6** (Application Services integration).

## القَرارات المَدعومَة بهذا الـ Evidence

1. **Phase 5 = BL steps 1-10** (pure functions).
2. **BL يَعتَمِد على Phase 2 (Configuration)** للـ Policy Protocol contracts (step 2).
3. **Application Services boundary = Phase 6** (step 11 صَريحاً).
4. **BL parallel-eligible مع Database (Phase 4) + Logging (Phase 3)** (per II-04 + Cross-Cutting §3.11 + BL §3 zero state/I/O).
5. **BL pure** — لا Repository imports، لا Eventing imports، لا Reliability primitive imports (per Cross-Cutting §19.2).

## تاريخ القراءَة

2026-05-07 — Read lines 2181-2240 (verbatim).
