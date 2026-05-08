# Phase 6 — Services & Jobs — Report Index

> **Status**: 🟢 **CLOSED** — all 4 sub-phases complete; 1016/1016 full project regression.
> **Phase**: 6 / 10.
> **Source-of-Truth**: `reports/roadmap/phases/phase_06_services_jobs.md` + `layers/05_services_and_jobs/future/00_*.md` (4178 lines) + `01_*.md` (5028 lines) — total **9206 lines** of canonical source.
> **Reading scope** (corrected per reviewer audit 2026-05-08): scope-driven order, NOT verbatim every-line. See `01_evidence_log.md §0` for the precise read-vs-cross-reference breakdown.
> **Started**: 2026-05-08 (Phase 5 acceptance approved by user).

---

## Files in this folder

| File | Purpose | Status |
|------|---------|--------|
| `00_INDEX.md` | This file — fix progress map. | 🟢 CLOSED |
| `01_evidence_log.md` | What was read before any code; cited verbatim per source-of-truth. | ✅ Done |
| `02_decisions_log.md` | Per-decision: source + rationale + alternatives + risk + STOP gates for user input. | ✅ Done (D-01..D-08 + Q-PH6-01/02 resolved) |
| `03_files_created.md` | Per-file inventory of production code added. | ✅ Done (all 4 sub-phases) |
| `99_completion.md` | 10-section completion report. | ✅ Done |

---

## Order of operations (per user directive 2026-05-08)

1. ✅ **Read first** — all 9206 lines of canonical source (Architecture + Blueprint) + Manifest sections + Cross-Cutting §19 Services row + Phase 1-5 carry-overs + selected Services current/ files. **Done** — see `01_evidence_log.md`.
2. ✅ **Document evidence** in `01_evidence_log.md`. **Done**.
3. ✅ **Apply Phase 5 D-11 sub-package convention** (per `policies/02_layer_layout_policy.md` + Master Roadmap §3.8 Principle-8 + Acceptance Gates §1.10) **from the start** — `src/services/` MUST be sub-package-organized; flat modules forbidden. **Layout decided** — see `02_decisions_log.md D-02` (originally 12 sub-packages; **extended to 13 by D-09** — see D-09 §"Sub-package count amendment").
4. ✅ **Identify open questions** — Phase 6 prerequisite (`new_findings/03_*.md`) Configuration extension, plus any conflicts found while reading. **Done** — see `02_decisions_log.md §Open Questions` (Q-PH6-01 + Q-PH6-02).
5. ✅ **Resolution applied (Auto Mode)** — Q-PH6-01 = Option α (split), Q-PH6-02 = sub-phase decomposition (6a/6b/6c/6d).
6. ✅ **Code in sub-phases** (Auto Mode):
   - ✅ **Sub-phase 6a** — Configuration extension + Foundations (Steps 1-4). 73 new tests; 933/933 full project regression. D-07 + D-08 applied.
   - ✅ **Sub-phase 6b** — Domain Application Services (Steps 5-11). +37 new tests; 970/970 full project regression. FileService + Case[Application/Query]Service + NotificationDispatcher port + DeadLetterService + NotificationCycleService + ImportApplicationService.
   - ✅ **Sub-phase 6c** — Jobs + Maintenance + Upload Staging (Steps 12-16). +28 new tests; 998/998 full project regression. JobRegistry + SchedulerPort + InMemory + APScheduler adapters + MaintenanceService + UploadStagingService (3-layer defense).
   - ✅ **Sub-phase 6d** — Export + Static checks + Integration (Steps 17-19). +18 new tests; **1016/1016 full project regression**. ExportApplicationService + Excel/iCal formatters + 12 token-aware static-invariant tests.
7. ✅ Tests + gates (mirror sub-package convention in `tests/unit/services/`) — verified per sub-phase + final.
8. ✅ Final completion report — see `99_completion.md`.

---

## Phase 6 boundaries (per roadmap + Blueprint §28)

**Steps 1-19 land in Phase 6** (Step 20 = Migration cutover — N/A in rewrite per II-12):

| # | Step |
|---|------|
| 1 | Service result / error models |
| 2 | Identity + Policy + Contracts foundation |
| 3 | PolicyProvider adapter |
| 4 | Worker / Cancellation / Progress primitives |
| 5 | FileService |
| 6 | CaseApplicationService |
| 7 | CaseQueryService |
| 8 | ImportApplicationService + import_pipeline support |
| 9 | NotificationDispatcher port + UI adapter contract |
| 10 | DeadLetterService |
| 11 | NotificationCycleService |
| 12 | JobRegistry + JobDescriptor |
| 13 | SchedulerPort + in-memory adapter |
| 14 | APScheduler adapter (CONSTRAINT: only file allowed `from apscheduler`) |
| 15 | MaintenanceService (includes DR drill — Manifest §4.14) |
| 16 | UploadStagingService (3-layer defense per TW-03) |
| 17 | ExportApplicationService |
| 18 | Static checks + CI integration |
| 19 | Full integration tests |
| 20 | **N/A** (Migration cutover — rewrite-from-scratch per II-12) |

---

## Hard constraints (per Cross-Cutting §19 Services row + Manifest §6 anti-patterns + Phase 6 roadmap §9.1)

- ✅ Services is **PRIMARY publisher** (cases.* / import.* / notification.* / dead_letter.* / cycle.* / midnight_reset.requested / heartbeat.triggered / backup.* / deletions.purged / job.*).
- ✅ Services is **PRIMARY consumer of Reliability** (RetryExecutor + BreakerRegistry + TimeoutPolicy).
- ❌ ZERO `from apscheduler` outside `services/jobs/scheduler_adapter_apscheduler.py` (per D12 baseline + manifest_closure 02).
- ❌ ZERO `from PyQt6` in services/ (per Manifest §6 + UI architecture §27.1).
- ❌ ZERO `from server import rpc_app` (Manifest §6 anti-pattern).
- ❌ ZERO Service → `tray.show_balloon` direct call.
- ❌ ZERO `event_bus.publish('` raw strings (use `EventNames.X` + injected `EventPublisher`).
- ❌ ZERO `breaker = CircuitBreaker(` module-level globals.
- ❌ ZERO `for attempt in range(` retry patterns (use injected `RetryExecutor`).
- ❌ ZERO flat modules under `src/services/` (per Phase 5 D-11 + Policy-02 + Principle-8 + Gate §1.10).

---

## Phase 6 carry-forward tripwires (from `04_carry_forward_tripwires.md`)

| TW | Topic | Phase 6 step |
|----|-------|---------------|
| TW-01 | DR drill = MaintenanceService | Step 15 |
| TW-02 | Reliability primitive consumers (no adapter wrapping legacy) | Steps 5, 6, 8, 11, 16 |
| TW-03 | Heartbeat is mitigation, NOT invariant — 3-layer defense | Step 16 (UploadStagingService) |
| TW-06 | F-039 1970 false-positive UX policy | Step 8 (ImportApplicationService) — wires user prompt per Phase 5 D-09 + `new_findings/02_*.md` |
| TW-09 | Anti-patterns enforced via static checks | Step 18 |

---

## Phase 6 prerequisites (from `decisions/new_findings/03_phase6_configuration_extension_for_bl_policies.md`)

🟡 **OPEN — must close before Application Service composition can proceed**:

1. Extend Configuration to expose `notify_expired` + `repeat_notifications` + `generation` fields (either as new Pydantic models alongside `DatePolicy` OR by extending `NotificationConfig`).
2. Add `generation: int` to whatever object becomes `ThresholdPolicy`.
3. Register the new fields in `SettingsDefinitionRegistry` per Configuration Blueprint §5.10 pattern.
4. Construct `DomainPolicy` (composite) inside `SettingsAwarePolicyProvider` (Step 3 of Phase 6).

**This is a known Phase 6 deliverable** — surfaced explicitly in Phase 5 D-10 + the `new_findings/03_*.md`. Does NOT need user re-approval (already chosen Option A in Phase 5).

---

## Open questions

✅ All resolved per `02_decisions_log.md §Open Questions`:

- **Q-PH6-01** (Configuration extension shape) — RESOLVED via D-07 = Option-α (split into `ThresholdPolicy` + `NotificationPolicy` Pydantic models).
- **Q-PH6-02** (Phase 6 execution pacing) — RESOLVED via sub-phase decomposition (6a/6b/6c/6d).

---

> **التاريخ**: 2026-05-08.
> **الحالة**: 🟢 **PHASE 6 CLOSED** — all 4 sub-phases complete; 1016/1016 full project regression; mypy clean (129 files); ruff clean. Ready for Phase 7.
