# Required Fixes

This is the recommended repair order before continuing to Phase 7.

## 1. Fix event registry completeness

Related findings: F-004, F-005, F-011

Required action:

- Add event definitions for implemented database audit events.
- Register them through an appropriate layer registration function.
- Add a test that implemented publish/subscribe event names are all registered.
- Extend static raw-event checks beyond `src/services`.

Why first:

Real event bus wiring currently fails for implemented database/logging audit paths.

## 2. Resolve audit ownership and transaction semantics

Related finding: F-008

Required action:

- Decide whether repositories or Services own audit writes.
- Remove duplicate audit writes or make transaction context explicit.
- Stop silently swallowing audit failures unless this is an explicitly approved degradation policy.
- Add tests that prove the chosen model.

Why second:

Audit trail correctness is a persistence invariant, not a cosmetic service concern.

## 3. Put Services under strict typing

Related finding: F-006

Required action:

- Add `services.*` strict mypy override.
- Fix resulting type errors.
- Keep exceptions small and documented.

Why third:

Phase 6 Protocol claims depend on strong type checking.

## 4. Correct governance status

Related findings: F-001, F-002, F-003

Required action:

- Update `reports/execution/00_INDEX.md`.
- Close or reopen new finding 03 consistently.
- Amend Phase 4 completion/files-created docs with D-24 supersession notes.

Why fourth:

The team needs a reliable map before doing more phased work.

## 5. Produce real coverage evidence

Related finding: F-007

Required action:

- Run coverage commands required by acceptance gates.
- Record line and branch coverage.
- Remove unsupported claims if thresholds are not met.

Why fifth:

Test count does not prove decision-table/invariant coverage.

## 6. Clarify F-039 import pipeline scope

Related finding: F-009

Required action:

- Either implement the import analysis/confirmation boundary, or amend Phase 6 reports to say the service accepts pre-parsed rows and does not own user confirmation.

Why sixth:

Communication/UI phases need to know whether they must still build the user-choice flow.

## 7. Narrow Services Ruff ignores

Related finding: F-010

Required action:

- Replace broad package-level ignores with file-specific or line-specific justifications.
- Prefer typed exceptions and smaller methods.

Why seventh:

This reduces future hidden complexity and silent failure risk.

