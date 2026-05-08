# Documentation Drift

## Drift 1: Central execution index says Phase 5/6 pending

Evidence:

- `reports/execution/00_INDEX.md` lists Phase 5 as pending.
- `reports/execution/00_INDEX.md` lists Phase 6 as pending.
- `reports/execution/phase_05/99_completion.md` says Phase 5 completed clean.
- `reports/execution/phase_06/99_completion.md` says Phase 6 final acceptance completed.

Impact:

Future work cannot safely use the central index as the source of truth.

## Drift 2: Finding 03 open and closed simultaneously

Evidence:

- `reports/decisions/new_findings/00_INDEX.md` lists finding 03 as open.
- `reports/decisions/new_findings/03_phase6_configuration_extension_for_bl_policies.md` says open.
- `reports/execution/phase_06/99_completion.md` says the finding is closed/resolved.

Impact:

Governance cannot prove Phase 6 prerequisite closure.

## Drift 3: SQLite fallback remains in Phase 4 completion docs

Evidence:

- `reports/execution/phase_04/99_completion.md` still describes SQLite fallback and SQLite acceptance behavior.
- `reports/execution/phase_04/03_files_created.md` still lists SQLite fixtures/fallbacks.
- `reports/execution/phase_04/02_decisions_log.md` D-24 revokes SQLite as acceptance proof.
- `docs/database_runbook.md` forbids SQLite fallback.

Impact:

The database evidence trail contradicts itself. A future implementer could incorrectly reintroduce SQLite acceptance.

## Drift 4: Coverage claims without coverage evidence

Evidence:

- `reports/roadmap/06_acceptance_gates.md` requires coverage thresholds.
- `reports/execution/phase_05/99_completion.md` claims BL coverage >=95%.
- The same report says coverage measurement is deferred to Phase 9.

Impact:

Acceptance evidence overstates what was actually measured.

## Drift 5: F-039 "pipeline wired" overstatement

Evidence:

- F-039 decision requires user confirmation before numeric date conversion.
- Business Logic implements the policy.
- `src/services/application/import_service.py` consumes already parsed rows and does not implement the analysis/prompt stage.
- Reports describe the finding as wired through the import pipeline.

Impact:

The code preserves the policy boundary, but the full user-facing flow is not proven.

