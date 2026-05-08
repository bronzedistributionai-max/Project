# Phase 6 — Services & Jobs

> Source: `05_services_and_jobs/future/01_services_jobs_implementation_blueprint.md §28` — 20 steps.

---

## 1. Goal

كِتابَة Application Services orchestration: result/error models + Identity/Policy/Contracts + WorkerPool + FileService + CaseApplicationService + CaseQueryService + ImportApplicationService + NotificationDispatcher + DeadLetterService + NotificationCycleService + JobRegistry + SchedulerPort + APScheduler adapter + MaintenanceService + UploadStagingService + ExportApplicationService + static checks + integration tests.

---

## 2. Source Citation

- **Primary**: `05_services_and_jobs/future/01_services_jobs_implementation_blueprint.md §28` (lines 4084-4360) — 20 steps.
- **Architecture**: `05_services_and_jobs/future/00_services_jobs_future_architecture.md` — full architecture.
- **Manifest**: §4.3 (heartbeat split), §4.9 (upload_staging), §4.10 (notifier 4-way), §4.14 (DR drill = MaintenanceService), §4.17 (import pipeline 5-way), §4.18 (file_manager).
- **Baseline**: `decisions/baseline/D12_apscheduler.md` + `G17_openpyxl.md`.
- **Manifest closures**: `decisions/manifest_closures/02_apscheduler_closure.md`.

---

## 3. Coding-Time Dependencies

**Phase 1, Phase 2, Phase 4, Phase 5**.

- Phase 1: `EventPublisher`, `EventSubscriber`, `RetryExecutor`, `BreakerRegistry`, `CancelToken`, `ProgressCallback`, `MainThreadDispatcher` Protocol.
- Phase 2: `IdentityContext`, `RoleProfile`, `SecretProvider`, `SettingsPolicy` Protocol.
- Phase 4: Repository contracts (CaseRepository, StatusRepository, ColumnMetaRepository, SettingsStorageRepository, HistoryRepository).
- Phase 5: BL functions (validate_case_row, classify, decide_notification, classify_dead_letter, dates, etc.).

---

## 4. Deliverables

| Component | File | Source Step |
|-----------|------|-------------|
| Service result + error models | `src/services/results/service_results.py` + `service_errors.py` | Step 1 |
| Identity + Policy + Contracts foundation | `src/services/identity/context_models.py` + `services/policies/policy_models.py` + `services/contracts/*` | Step 2 |
| PolicyProvider adapter | `src/services/policies/policy_provider.py` | Step 3 |
| Worker / Cancellation / Progress primitives | `src/services/workers/*` | Step 4 |
| FileService | `src/services/files/file_service.py` | Step 5 |
| CaseApplicationService | `src/services/application/case_service.py` | Step 6 |
| CaseQueryService | `src/services/application/case_query_service.py` | Step 7 |
| ImportApplicationService + import_pipeline | `src/services/application/import_service.py` + `services/imports/*` | Step 8 |
| NotificationDispatcher port + UI adapter contract | `src/services/notifications/dispatcher.py` + `dispatcher_contract.py` | Step 9 |
| DeadLetterService | `src/services/notifications/dead_letter_service.py` | Step 10 |
| NotificationCycleService | `src/services/application/notification_cycle_service.py` | Step 11 |
| JobRegistry + JobDescriptor | `src/services/jobs/job_registry.py` + `job_descriptor.py` | Step 12 |
| SchedulerPort + in-memory adapter | `src/services/jobs/scheduler_port.py` + `scheduler_adapter_in_memory.py` | Step 13 |
| **APScheduler adapter** | `src/services/jobs/scheduler_adapter_apscheduler.py` | Step 14 |
| MaintenanceService (includes DR drill per Manifest §4.14) | `src/services/application/maintenance_service.py` | Step 15 |
| UploadStagingService | `src/services/uploads/upload_staging_service.py` | Step 16 |
| ExportApplicationService | `src/services/application/export_service.py` | Step 17 |
| Static checks + CI integration | (CI config updates) | Step 18 |
| Full integration tests | `tests/services/integration/*.py` | Step 19 |
| Migration cutover (N/A in rewrite) | (per II-07 — N/A) | Step 20 — N/A |

> **Step 20 (Migration cutover)**: per blueprint = legacy migration. **N/A** في rewrite-from-scratch (per `policies/01_legacy_code_policy.md` Rule-2).

---

## 5. Steps

per `05_services_and_jobs/future/01_*.md §28`:

| Step | Component | Citation |
|------|-----------|----------|
| 1 | Service result / error models | line 4088 |
| 2 | Identity + Policy + Contracts foundation | line 4101 |
| 3 | PolicyProvider adapter | line 4115 |
| 4 | Worker / Cancellation / Progress primitives | line 4128 |
| 5 | FileService | line 4141 |
| 6 | CaseApplicationService | line 4155 |
| 7 | CaseQueryService | line 4171 |
| 8 | ImportApplicationService + import_pipeline | line 4183 |
| 9 | NotificationDispatcher port + UI adapter contract | line 4198 |
| 10 | DeadLetterService | line 4210 |
| 11 | NotificationCycleService | line 4225 |
| 12 | JobRegistry + JobDescriptor | line 4241 |
| 13 | SchedulerPort + in-memory adapter | line 4254 |
| 14 | APScheduler adapter | line 4267 |
| 15 | MaintenanceService | line 4282 |
| 16 | UploadStagingService | line 4296 |
| 17 | ExportApplicationService | line 4311 |
| 18 | Static checks + CI integration | line 4325 |
| 19 | Full integration tests | line 4337 |
| 20 | **N/A** (Migration cutover — rewrite-from-scratch per II-07) | line 4349 |

---

## 6. Acceptance Criteria

per `05_services_and_jobs/future/01_*.md §28` per-step "Proven" sections:

### 6.1 Cross-Layer Invariants (Manifest §4 + §5)

- [ ] **Manifest §4.3** heartbeat split: scheduler publishes `heartbeat.triggered` event; Communication subscribes (NOT direct `rpc_app.record_change`).
- [ ] **Manifest §4.9** upload_staging: F-011 KNOWN LIMITATION preserved as **mitigation**, NOT invariant. 3-layer defense (state-file gate + hard-timeout floor + heartbeat).
- [ ] **Manifest §4.10** notifier 4-way split: Services dispatch + UI render + BL decide + Database mark_notified.
- [ ] **Manifest §4.14** DR drill = MaintenanceService (step 15) — multi-layer split.
- [ ] **Manifest §4.17** import pipeline 5-way split: Services orchestration + BL validation + Database transaction + Configuration settings + UI wizard.
- [ ] **Manifest §4.18** file_manager: FileService consumes File Safety primitive.

### 6.2 Step-Specific Proven (verbatim from blueprint)

- [ ] Step 1: All result DTOs frozen + all errors extend ServiceError + round-trip pickle test.
- [ ] Step 2: IdentityContext immutable + SYSTEM_CONTEXT singleton + all Protocols defined as `typing.Protocol`.
- [ ] Step 3: PolicyProvider returns frozen policies + SETTINGS_CHANGED subscription invalidates cache + generation freshness test.
- [ ] Step 4: CancelToken thread-safe + ProgressCallback Protocol implementations + WorkerPool bounded drain test.
- [ ] Step 5: SMB retry via Reliability `SMB_FILE_OPERATION_RETRY` + atomic copy via `ATOMIC_FILE_REPLACE_RETRY` + path containment via File Safety + cache invalidation FB-002.
- [ ] Step 6: Create/update/restore/soft-delete flows + F-21 batched updates + F-22 real version read + CR-3 chain version threading + CLI-14/CAS-01 compensating delete + CASES_ADDED/UPDATED published post-commit.
- [ ] Step 14: APScheduler adapter constraint: `from apscheduler` ONLY in this file (per `decisions/baseline/D12_apscheduler.md` + manifest_closures/02).

### 6.3 IMPORT_COMPLETED Post-Commit

- [ ] ImportApplicationService uses `publish_after_commit(event, commit_hook=txn.commit_hook())` (per Cross-Cutting §7.11 + Manifest §4.17).
- [ ] لا caller-publishes pattern (resolves current KNOWN LIMITATION).

### 6.4 Test Coverage

- [ ] Each Application Service has integration test (Service ↔ Repository ↔ Database).
- [ ] Hypothesis tests for retry classifier + idempotency key generation.

---

## 7. Tripwires

| Tripwire | Mitigation in Phase 6 |
|----------|------------------------|
| **TW-01** (DR drill = MaintenanceService) | Step 15 (MaintenanceService) implements DR drill execution per Manifest §4.14. |
| **TW-02** (Reliability consumers) | Steps 5, 6, 8, 11, 16 consume `RetryExecutor` + `BreakerRegistry` from Phase 1. لا adapter wrapping legacy. |
| **TW-03** (heartbeat = mitigation) | Step 16 (UploadStagingService) implements 3-layer defense (state-file + hard-timeout + heartbeat). تَجاوُز heartbeat = test fails. |
| **TW-06** (F-039 1970) | Step 8 (ImportApplicationService) consumes BL import_validator (Phase 5). UX policy decision applied here. |
| **TW-09** (anti-patterns) | Step 18 static checks active. |

---

## 8. Risks

| Risk | Mitigation in Phase 6 |
|------|------------------------|
| **R-03** (Atomic import implementation) | Step 8 single transaction wrapping + audit-with-operation atomicity. |
| **R-05** (Lock chain ordering consumers) | Services don't manage locks directly (Repository contracts handle). |
| **R-08** (Persist-first change_log consumers) | Application Services request `append_change` via Database `ChangeLogWriter`. لا direct `INSERT INTO change_log` في Services. |

---

## 9. Static Checks / CI (Step 18)

### 9.1 New Static Checks (WARNING → ERROR after step 17)

per `05_services_and_jobs/future/01_*.md §28 step 18`:

- Forbid `from apscheduler` خارج `services/jobs/scheduler_adapter_apscheduler.py` (per D12).
- Forbid `from PyQt6` في `services/` (per Manifest §6 anti-pattern + UI architecture §27.1).
- Forbid `from server import rpc_app` (Manifest §6 anti-pattern).
- Forbid Service → tray.show_balloon direct call (per Manifest §6 anti-pattern + Cross-Cutting §10.1).
- Forbid `event_bus.publish('` raw strings (use `EventNames.X` + `EventPublisher`).
- Forbid `breaker = CircuitBreaker(` module-level globals.
- Forbid `for attempt in range(` retry patterns (use `RetryExecutor`).

### 9.2 Manifest Closure Compliance

- APScheduler usage يَلتَزِم بـ `decisions/manifest_closures/02_apscheduler_closure.md`.

---

## 10. Phase Completion Gate

- [ ] §6 Acceptance Criteria كلها ✅.
- [ ] Universal Quality Gates §1.1-1.9.
- [ ] phase report مَكتوب في `reports/execution/phase_06_services_jobs_completion.md`.
- [ ] Static checks promoted من WARNING → ERROR (Step 18).
- [ ] Cross-Cutting §25.2 Step 21 (Services integration hooks) accounted for.

---

> **التاريخ**: 2026-05-07.
> **الحالة**: Phase 6 spec مَكتوبَة. تَنفيذ بَعد Phase 5 + Phase 4 + Phase 2 + Phase 1.
