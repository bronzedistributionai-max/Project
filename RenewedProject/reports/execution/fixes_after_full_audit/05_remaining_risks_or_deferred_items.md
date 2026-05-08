# Remaining Risks + Deferred Items

> Anything from the audit that is **not closed** by `03_fixes_applied.md`.
> For each entry: severity, status, why deferred, owner phase, escalation
> trigger.
>
> Default policy: items in this file do NOT block Phase 4 sign-off but MUST
> be revisited at the phase indicated. Each entry has a concrete "do this
> action" attached so future-me can pick up without rereading the audit.

---

## 1. Deferred WARNINGS

### W-03 — Phase 2 tests have ~60 mypy errors

**Severity**: WARNING (not a Phase-4 blocker).
**Status**: ⏸ DEFERRED.

**Context**: The project's documented mypy gate scope is `src/` only (per
`reports/execution/phase_02/99_completion.md §4.3`). Pre-commit also targets
`src/`. The Phase-2 test files contain mypy violations (mostly missing return
type annotations + a few `Any` propagations through pydantic dataclass
factories) that do not surface in any current gate.

**Why deferred**: Expanding the strict mypy gate to `tests/` is a project-wide
policy decision, not a Phase-4 fix. Doing it now would (a) create churn
across all 552 tests, and (b) risk masking cross-phase work that has not yet
been done.

**Owner phase**: Phase 9 (Lifecycle composition) — when the static-check
gates are promoted from WARNING-mode to ERROR-mode (per Cross-Cutting
Blueprint §25.2 Step 29 + `phase_01_cross_cutting_primitives.md §9.1` note).

**Action when picked up**:
1. Run `mypy --config-file pyproject.toml tests` against the current main.
2. Categorize errors (missing return types, dataclass `Any` propagation,
   third-party stubs).
3. Land a project-wide fix in a single dedicated commit/PR; expand the
   pre-commit hook scope to `tests/` simultaneously.

**Escalation trigger**: if any `tests/` mypy violation actually masks a
production bug. None observed so far.

---

### W-05 — Phase 3 + Phase 4 99_completion.md missing pre-commit block

**Severity**: WARNING (documentation drift).
**Status**: ⏸ DEFERRED — implicitly addressed by this report's footer in
04_verification_results.md (which records the post-fix `pre-commit run --all-files`
green outcome).

**Why deferred**: Documentation drift on completed phases. The next time
either `phase_03/99_completion.md` or `phase_04/99_completion.md` is
updated for any reason, append the missing pre-commit block.

**Owner phase**: opportunistic — next edit to either file.

**Action when picked up**: copy the verbatim pre-commit output from
`04_verification_results.md §4` into the appropriate completion report's
"Quality Gates Run" section.

---

### W-06 — `AuditFailureLatch` reset semantics ambiguous

**Severity**: WARNING (no observed bug; ambiguity in the spec).
**Status**: ⏸ DEFERRED.

**Context**: Blueprint §9.4 lines 770-771 describe the latch as «trips when
counter reaches threshold; resets on success». The current implementation
(`src/database/audit/audit_failure_latch.py`) trips on **every** time the
counter hits the threshold (i.e. counter is reset to 0 on the trip itself,
not only on success). Both readings are defensible.

**Why deferred**: Resolving this needs a re-read of the Logging architecture
§4.4 (which subscribes to `audit_log.failure`) plus possibly a clarifying
decisions-log entry. It is not material to any other Phase 4 invariant.

**Owner phase**: Phase 9 pre-cutover (when Logging composition is finalized
and the operator-side handler for `audit_log.failure` is exercised).

**Action when picked up**:
1. Re-read Logging Blueprint §4.4 to confirm the subscriber's expectation
   (does it want exactly-one event per N consecutive failures, or one event
   per failure-once-tripped-until-recovered?).
2. Add a decisions-log entry pinning the chosen semantics.
3. Update either the latch implementation or the Blueprint wording so they
   converge.

**Escalation trigger**: if an operator reports either tray-balloon spam or
silent audit failures after threshold trip in dogfooding.

---

## 2. Deferred INFO

### I-01 / I-02 / I-03 / I-04

**Severity**: INFO (informational only).
**Status**: ⏸ DEFERRED — no action required.

These were observations carried through the audit for completeness (e.g.
"this docstring could be shorter", "this import order works on every linter
but is not strictly canonical"). They have no behavioral or correctness
impact and require no action. Listed here only so that the audit
findings → fixes mapping is exhaustive.

---

## 3. Genuinely-residual risks (not in the original audit)

### RR-01 — pg_trgm acceptance tests use synthetic Arabic + English samples; real-world ranking not load-tested

**Severity**: WARNING.
**Status**: ⏸ DEFERRED to Phase 9 pre-cutover.

**Context**: `SearchRepository.search()` is exercised at the unit-test level
with a small handful of fixed strings. Blueprint §15.2 + §11.9 require the
full pre-cutover acceptance — pg_trgm-backed substring search returns
expected rows for Arabic + English queries on a representative dataset.

**Owner phase**: Phase 9 (load test against a seeded dataset). Tracked in
`docs/database_runbook.md §7` (Pre-Cutover Verification Checklist) as the
"pg_trgm-backed substring search returns expected rows for Arabic + English
queries (Blueprint §11.9 acceptance test)" line.

**Action when picked up**: seed a representative dataset (≥10k rows with
realistic name/address/note distributions); run the existing
`test_search_repository.py` tests but parametrize with the seeded scope; add
a perf budget assertion (similarity query under 100 ms p95).

---

### RR-02 — Connection pool sizing not load-tested

**Severity**: WARNING.
**Status**: ⏸ DEFERRED to Phase 9 pre-cutover.

**Context**: Default `pool_size = 10` in `DatabaseConfig` (Phase 2). Blueprint
§14.6 marks final pool sizing as an open question. Current scope = simple
desktop deployment.

**Owner phase**: Phase 9.

**Action when picked up**: per `docs/database_runbook.md §5` and §7.

---

### RR-03 — Alembic round-trip exercises only the initial revision

**Severity**: INFO.
**Status**: ⏸ DEFERRED until the second revision lands (Phase 9 or later).

**Context**: There is exactly one revision (`0001_initial`). Round-trip
testing is therefore trivial. As soon as a second revision exists (e.g. for
a JSONB-shape change or a new CHECK constraint), the round-trip needs to be
exercised across both revisions, not just upgrade-from-base.

**Owner phase**: whichever phase introduces the second revision.

**Action when picked up**: add `tests/_db_harness/test_alembic_round_trip.py`
that programmatically iterates `upgrade head` → `downgrade base` → `upgrade head`
and asserts schema equivalence after each upgrade.

---

### RR-04 — Phase 4 audit findings mention 8 WARNING items; only 5 were addressed in this fix cycle

**Severity**: meta-tracking, not a real risk.
**Status**: ⏸ documented for completeness.

**Context**: The original `01_findings_to_fix.md` listed 8 WARNINGs. This
fix cycle closed 5 (W-01, W-02, W-04, W-07, W-08). The other 3 (W-03, W-05,
W-06) are deferred per §1 above. So the "8 of 8 closed" claim is **false**;
the correct claim is "**5 of 8 closed; 3 deferred with explicit owner-phase
assignment.**"

This entry exists only to forestall any future reader claiming a
discrepancy between the fix-plan and the closed-warnings count.

---

## 4. Items NOT relevant to the Database layer but worth flagging

None. Every audit finding lives entirely inside Phase 4 + the Phase 1
roadmap path drift. No cross-layer fallout was discovered during the fix
cycle.

---

## 5. Summary

| Item | Severity | Status | Owner phase |
|------|----------|--------|-------------|
| W-03 (Phase 2 tests mypy debt) | WARNING | DEFERRED | Phase 9 |
| W-05 (Phase 3 + 4 99_completion.md missing pre-commit block) | WARNING | DEFERRED | opportunistic |
| W-06 (AuditFailureLatch reset semantics) | WARNING | DEFERRED | Phase 9 pre-cutover |
| I-01 / I-02 / I-03 / I-04 | INFO | DEFERRED | none |
| RR-01 (pg_trgm load test) | WARNING | DEFERRED | Phase 9 |
| RR-02 (pool sizing load test) | WARNING | DEFERRED | Phase 9 |
| RR-03 (Alembic round-trip across multiple revisions) | INFO | DEFERRED | future revision |
| RR-04 (meta — 5/8 not 8/8) | tracking | documented | n/a |

**Bottom line**: 0 BLOCKERS deferred. 0 REQUIRED FIX deferred. 5 of the 8
audit-time WARNINGs closed; 3 deferred with explicit owner-phase
assignment. 4 INFO items are informational and do not require action. 3
residual risks newly surfaced during the fix cycle are documented with
owner phases.

---

> **التاريخ**: 2026-05-08.
> **Verdict**: 🟢 **No deferred item blocks Phase 4 sign-off or progression to subsequent phases.**
