# 06 — Services & Jobs Evidence

## المصدر

`layers/05_services_and_jobs/future/01_services_jobs_implementation_blueprint.md` — **§28 Build Sequencing for Later Coding** (lines 4084-4360).

## §28 Steps — 20 Steps (verbatim summary)

| Step | Component | Source line |
|------|-----------|-------------|
| 1 | Service result / error models | 4088 |
| 2 | Identity + Policy + Contracts foundation | 4101 |
| 3 | PolicyProvider adapter | 4115 |
| 4 | Worker / Cancellation / Progress primitives | 4128 |
| 5 | FileService | 4141 |
| 6 | CaseApplicationService | 4155 |
| 7 | CaseQueryService | 4171 |
| 8 | ImportApplicationService + import_pipeline support | 4183 |
| 9 | NotificationDispatcher port + UI adapter contract | 4198 |
| 10 | DeadLetterService | 4210 |
| 11 | NotificationCycleService | 4225 |
| 12 | JobRegistry + JobDescriptor | 4241 |
| 13 | SchedulerPort + in-memory adapter | 4254 |
| 14 | APScheduler adapter | 4267 |
| 15 | MaintenanceService | 4282 |
| 16 | UploadStagingService | 4296 |
| 17 | ExportApplicationService | 4311 |
| 18 | Static checks + CI integration | 4325 |
| 19 | Full integration tests | 4337 |
| 20 | Migration cutover | 4349 |

## Critical Constraints

- **Step 14 (APScheduler adapter)**: `from apscheduler` import محصور هنا (per `decisions/baseline/D12_apscheduler.md` + `decisions/manifest_closures/02_apscheduler_closure.md`).
- **Step 9 (NotificationDispatcher)**: UI adapter contract — UI Phase 8 يستهلكه.
- **Step 15 (MaintenanceService)**: includes DR drill execution (per Manifest §4.14 = Services & Jobs / MaintenanceService).

## استخلاص للـ Roadmap

- **Phase 6 = Services & Jobs** = **Steps 1-19**.
- **Step 20 N/A** (Migration cutover — rewrite-from-scratch per II-12).
- **Step 4 (Worker/Cancellation/Progress primitives)** يَستَخدِم Cross-Cutting `CancelToken` + `ProgressCallback` (per Cross-Cutting §11 + §12).
- **Step 6 (CaseApplicationService)** يَستَخدِم BL (Phase 5) + Repository (Phase 4) + Cross-Cutting EventPublisher (Phase 1).
- **Step 8 (ImportApplicationService)** يَستَخدِم Database transactions + BL import_validation + Reliability primitives.
- **Step 14 (APScheduler adapter)** = الـ adapter الوَحيد الذي يُسمَح فيه بـ `from apscheduler`.

## القَرارات المَدعومَة بهذا الـ Evidence

1. **Phase 6 = Services & Jobs** (Steps 1-19).
2. **Application Services orchestrate Database + BL + Cross-Cutting** (Step 6 + Step 8).
3. **APScheduler adapter location**: `services/jobs/scheduler_adapter_apscheduler.py` (Step 14).
4. **NotificationDispatcher port (Step 9)** — UI adapter contract (UI Phase 8 يستهلكه).
5. **DR drill = MaintenanceService** (Step 15) — per Manifest §4.14 + TW-01.

## تاريخ القراءَة

2026-05-07 — Read lines 4084-4360 (verbatim summary).
