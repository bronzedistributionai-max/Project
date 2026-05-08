# Fixes After Full Audit — Index

> **Triggered by**: User instruction 2026-05-08 — "ابدأ بمرحلة التصحيح".
> **Source**: `reports/execution/full_audit_after_phase_04/` (audit findings).
> **Mandate**: Real, clean, evidence-based fixes. No silent fixes. No workarounds.
> **Hard rule (Phase 4)**: PostgreSQL is the only source of truth for the
> Database layer. SQLite is forbidden as acceptance test. Any code added solely
> to satisfy SQLite must be removed or downgraded to optional smoke (and
> documented as such).

---

## Files in this folder

| File | Purpose | Status |
|------|---------|--------|
| `00_INDEX.md` | This file — fix progress map + final verdict pointer. | 🟢 Updated |
| `01_findings_to_fix.md` | Catalog of every finding from the audit, classified. | 🟢 Final |
| `02_fix_plan.md` | Per-finding plan: problem / file / source-of-truth / proposed fix / impact. | 🟢 Final |
| `03_fixes_applied.md` | Per-fix: file changed, what changed, why, evidence, tests. | 🟢 Final |
| `04_verification_results.md` | Raw command outputs from gate runs after each group. | 🟢 Final |
| `05_remaining_risks_or_deferred_items.md` | Findings deliberately deferred + why + owner. | 🟢 Final |
| `06_final_fix_verdict.md` | Per-phase verdict + go/no-go for next phase. | 🟢 Final — see file for the seven verdicts. |

---

## Order of operations

1. Build the catalog (`01`) and the plan (`02`) **before** any code edit.
2. Fix BLOCKERs first (B-01 → B-05) — all in Phase 4 SQLite removal.
3. Fix REQUIRED FIX (R-01 → R-05).
4. Fix WARNINGs that are cheap + safe (W-01 / W-04 / W-08 / W-02).
5. Run gates after each group; capture raw output in `04`.
6. Anything not fixed lands in `05` with reason + future owner.
7. Final verdict in `06`.

---

## Severity classification

| Severity | Meaning |
|----------|---------|
| **BLOCKER** | Phase cannot be accepted until fixed. |
| **REQUIRED FIX** | Must be fixed before phase closure stands. |
| **WARNING** | Document or fix; non-blocking but tracked. |
| **INFO** | Observation; no action required. |

---

## Final verdict (one-glance)

| Question | Answer |
|----------|--------|
| All BLOCKERS closed? | ✅ Yes (5 / 5) |
| All REQUIRED FIX closed? | ✅ Yes (5 / 5) |
| Any WARNINGs left? | 🟡 3 deferred (W-03 / W-05 / W-06), 5 closed |
| Phase 0 approved? | ✅ Yes (unchanged) |
| Phase 1 approved? | ✅ Yes (docs follow-up applied) |
| Phase 2 approved? | ✅ Yes (unchanged in substance) |
| Phase 3 approved? | ✅ Yes (unchanged) |
| Phase 4 allowed to complete? | ✅ Yes |
| Allowed to progress to Phase 5? | ✅ Yes |

Full reasoning + per-fix evidence in `06_final_fix_verdict.md`.

---

## Gate run summary (post-fix, against PostgreSQL canonical engine)

| Gate | Result |
|------|--------|
| `ruff check src tests` | ✅ All checks passed |
| `ruff format --check src tests` | ✅ 299 files already formatted |
| `mypy --config-file pyproject.toml src` | ✅ No issues found in 204 source files |
| `pytest tests/unit/database` | ✅ 89 / 89 passed (Phase 4) |
| `pytest tests` | ✅ 552 / 552 passed (full project) |
| `pre-commit run --all-files` | ✅ All hooks pass |
| `alembic upgrade head` (PG) | ✅ Clean |
| `alembic downgrade base + upgrade head` (PG) | ✅ Clean round-trip |

Raw outputs in `04_verification_results.md`.

---

## The constitutional rule (now formally captured)

> **(A) PostgreSQL is the only source of truth for the Database layer.
>     SQLite is forbidden as an acceptance test.**
>
> **(B) In CI / acceptance / Phase-4 approval: PostgreSQL must be running,
>     and tests must NOT be considered passing if Database tests were
>     silently skipped.**

Anchors: `phase_04/02_decisions_log.md` D-24 + D-24 §B (governing
decisions) + `docs/database_runbook.md §11` (operator runbook —
§11.1-§11.5 for rule A, §11.6 for rule B) + this folder (per-fix
evidence + raw gates including the four-cell strict-acceptance truth
table).

The CI workflow (`.github/workflows/ci.yml`) sets
`REQUIRE_POSTGRES: "1"`, which makes a missing PG container a
**hard failure** (pytest exits non-zero, no green ticks) rather than a
silent skip. Local developers can run `pytest` without setting the env
var and get loud-skip behavior so unrelated unit tests still run.

---

> **التاريخ**: 2026-05-08.
> **الحالة**: 🟢 **COMPLETED CLEAN** — Phase 4 closure + Phase 5 progression authorized.
