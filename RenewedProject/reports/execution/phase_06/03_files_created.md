# Phase 6 — Files Created (per-sub-phase inventory)

> **Status**: 🟢 **Phase 6 complete — all sub-phases 6a / 6b / 6c / 6d closed + Sub-phase 6e cleanup applied.**
> **Per Phase 6 ``02_decisions_log.md`` D-02**: 12 sub-package layout under `src/services/` (extended to 13 sub-packages by D-09 — added `eventing/`).
> **Per Phase 6 ``02_decisions_log.md`` D-06**: tests mirror src layout per Gate §1.10.
> **Per Phase 6 ``02_decisions_log.md`` D-09**: every Service event uses `EventNames.X` (no local `_XEvents` constants).

---

## Sub-phase 6a — Configuration extension + Foundations (Steps 1–4)

### Configuration extension (Q-PH6-01 = Option-a split)

| File | Purpose |
|------|---------|
| `src/configuration/models/threshold_policy.py` | NEW — `ThresholdPolicy` Pydantic v2 frozen model. Satisfies BL `ThresholdPolicy` Protocol. Fields: `alert_threshold_days`, `danger_threshold_days`, `generation`. |
| `src/configuration/models/notification_policy.py` | NEW — `NotificationPolicy` Pydantic v2 frozen model. Satisfies BL `NotificationPolicy` Protocol. Fields: `notify_expired`, `repeat_notifications`, `enabled_globally`, `quiet_hours_start`, `quiet_hours_end`, `generation`. |
| `src/configuration/models/services_config.py` | EXTENDED — `NotificationConfig` extended (transitional aggregate) with `notify_expired`, `repeat_notifications`, `generation` fields + `to_threshold_policy()` + `to_notification_policy()` factory methods. |
| `src/configuration/models/__init__.py` | UPDATED — re-exports `ThresholdPolicy` + `NotificationPolicy`. |
| `src/configuration/__init__.py` | UPDATED — re-exports `ThresholdPolicy` + `NotificationPolicy` at top level. |

### Phase 5 BL Protocol carry-back (per D-08)

| File | Purpose |
|------|---------|
| `src/business_logic/contracts/policies.py` | REFACTORED — Protocol attributes converted to `@property` accessors per PEP-544 read-only pattern. Strictly compatible with frozen dataclass + Pydantic frozen impls. Required for mypy strict on services that bridge frozen impls into Protocol-typed parameters. |

### Step 1 — Service result + error envelopes

| File | Purpose |
|------|---------|
| `src/services/__init__.py` | REWRITTEN — public-API re-exports (Phase 0 placeholder replaced). |
| `src/services/results/__init__.py` | NEW — sub-package public surface. |
| `src/services/results/service_errors.py` | NEW — `ServiceErrorCode` StrEnum (54 codes grouped by concern) + `ServiceError` frozen dataclass. |
| `src/services/results/service_results.py` | NEW — `ServiceSuccess[T]` / `ServiceFailure` frozen dataclasses + `ServiceResult[T]` discriminated union + `ServiceWarning`. |

### Step 2 — Identity + Policy + Contracts foundation

| File | Purpose |
|------|---------|
| `src/services/identity/__init__.py` | NEW — sub-package public surface. |
| `src/services/identity/context_models.py` | NEW — `ServiceIdentityContext` (service-level projection of Phase 2 `IdentityContext`) + `from_phase2_identity()` factory. |
| `src/services/contracts/__init__.py` | NEW — sub-package public surface (Protocols re-exports). |
| `src/services/contracts/clock.py` | NEW — re-exports `ClockProvider` from `business_logic.contracts.clock`. |
| `src/services/contracts/eventing.py` | NEW — `EventPublisher` Protocol projection (Phase 1 cross-layer surface). |
| `src/services/contracts/reliability.py` | NEW — `RetryExecutor` / `FailureClassifier` / `CircuitBreakerHandle` / `BreakerRegistry` / `TimeoutPolicy` Protocol projections. |
| `src/services/contracts/repositories.py` | NEW — `CaseRepository` / `StatusRepository` / `NotificationStateRepository` / `DeadLetterRepository` Protocol projections (re-export Phase 4 DTOs as types). |
| `src/services/contracts/database_transactions.py` | NEW — `AtomicTransaction` + `TransactionContext` Protocol projections. |
| `src/services/contracts/audit.py` | NEW — `AuditPort` Protocol projection. |
| `src/services/contracts/backup.py` | NEW — `BackupPort` Protocol + `BackupResult` frozen dataclass (consumed by Step 15 MaintenanceService). |
| `src/services/contracts/file_safety.py` | NEW — `FileSafetyPort` Protocol projection. |

### Step 3 — Policy provider adapter

| File | Purpose |
|------|---------|
| `src/services/policies/__init__.py` | NEW — sub-package public surface. |
| `src/services/policies/policy_models.py` | NEW — `DomainPolicyBundle` frozen dataclass (composite, satisfies BL `DomainPolicy` Protocol) + `PolicyProvider` Protocol. |
| `src/services/policies/policy_provider.py` | NEW — `SettingsAwarePolicyProvider` concrete + `_DefaultStatusPolicy` / `_DefaultDedupPolicy` / `_DefaultDeadLetterPolicy` private defaults. Per-scope caching with `RLock` + `invalidate(scope=)`. |

### Step 4 — Worker primitives + Cancellation + Progress

| File | Purpose |
|------|---------|
| `src/services/workers/__init__.py` | NEW — sub-package public surface. |
| `src/services/workers/cancellation.py` | NEW — `CancellationToken` (read-only handle) + `CancellationTokenSource` (owner) + `CancellationError`. |
| `src/services/workers/progress_models.py` | NEW — `ProgressEvent` frozen dataclass (with `fraction_complete` derived property) + `ProgressReporter` Protocol. |
| `src/services/workers/worker_pool.py` | NEW — `WorkerPool` (bounded ThreadPoolExecutor wrapper with cancellation + back-pressure + drain) + `WorkerPoolStats` frozen snapshot. |

### Sub-package placeholders (used by Sub-phases 6b/6c/6d)

| File | Purpose |
|------|---------|
| `src/services/application/__init__.py` | DOCSTRING — Sub-phase 6b modules listed. |
| `src/services/jobs/__init__.py` | DOCSTRING — Sub-phase 6c modules listed (incl. APScheduler isolation note). |
| `src/services/notifications/__init__.py` | DOCSTRING — Sub-phase 6b modules listed. |
| `src/services/dead_letter/__init__.py` | DOCSTRING — Sub-phase 6b modules listed. |
| `src/services/files/__init__.py` | DOCSTRING — Sub-phases 6b + 6c modules listed. |
| `src/services/export/__init__.py` | DOCSTRING — Sub-phase 6d modules listed. |
| `src/services/export/formatters/__init__.py` | DOCSTRING — Sub-phase 6d formatters listed. |
| `src/services/import_pipeline/__init__.py` | DOCSTRING — Sub-phase 6b modules listed. |

### Tests — Sub-phase 6a (mirror layout per Gate §1.10)

| File | Test count |
|------|------------|
| `tests/unit/services/__init__.py` | NEW (empty package marker). |
| `tests/unit/services/conftest.py` | NEW — `StubConfigProvider` + `frozen_clock_2026` fixtures. |
| `tests/unit/services/results/test_service_envelopes.py` | 17 tests (ServiceErrorCode + ServiceError + ServiceWarning + ServiceResult discrimination). |
| `tests/unit/services/identity/test_identity_context.py` | 3 tests (ServiceIdentityContext + `from_phase2_identity`). |
| `tests/unit/services/contracts/test_protocols.py` | 11 tests (EventPublisher + Reliability Protocols + BackupPort + Clock re-export + Repository structural fit). |
| `tests/unit/services/policies/test_policy_provider.py` | 19 tests (Configuration extension + DomainPolicyBundle + SettingsAwarePolicyProvider caching + invalidation). |
| `tests/unit/services/workers/test_workers.py` | 23 tests (CancellationToken + WorkerPool back-pressure / drain / cancellation propagation + ProgressEvent + ProgressReporter Protocol). |

**Sub-phase 6a test count**: 73 tests, all passing.

### Phase 5 test update (per D-08 carry-back)

| File | Change |
|------|--------|
| `tests/unit/business_logic/contracts/test_policies.py` | UPDATED — `TestPhase6ConfigurationExtensionGapDocumented` renamed to `TestPhase6ConfigurationExtensionGapClosed` + assertions inverted (now verifies the gap is closed per D-07). |

---

## Sub-phase 6a — Verification snapshot

| Gate | Result |
|------|--------|
| `ruff check src/services/ src/business_logic/ src/configuration/ tests/unit/services/` | All checks passed |
| `mypy src/services/ src/business_logic/ src/configuration/` (105 source files) | Success: no issues found |
| `pytest tests/` (full project regression) | 933 passed (was 858 in Phase 5; Sub-phase 6a adds 75 net new tests) |
| Sub-package layout (Gate §1.10) | 12 sub-packages × 12 mirrored test sub-packages — verified at this snapshot (later extended to 13 by D-09 — see Sub-phase 6e). |
| APScheduler isolation invariant | Holds (no `from apscheduler` import outside the future Sub-phase 6c adapter) |
| PyQt6 banned in services | Holds |
| `event_bus.publish('` raw strings forbidden | Holds |
| Module-level CircuitBreaker globals forbidden | Holds |
| `for attempt in range(` retry pattern forbidden | Holds |
| Bare clock calls (`date.today()` / `datetime.now()` / `time.time()`) in src/services/ | Holds (must use ClockProvider) |

---

## Sub-phase 6b — Domain Application Services (Steps 5–11)

🟢 **COMPLETE** — 970/970 full project regression after Sub-phase 6b.

### Step 5 — FileService (file operation orchestration)

| File | Purpose |
|------|---------|
| `src/services/files/__init__.py` | UPDATED — re-exports FileService + boundary types. |
| `src/services/files/file_models.py` | NEW — `CopyResult` / `DeleteResult` / `CleanupResult` / `FileServiceConfig` / `FolderCacheEntry` / `FileOperationStatus` enum. |
| `src/services/files/file_service.py` | NEW — `FileService` class with FM-01 cache, BUG-08 path containment, FB-002 cache invalidation, F-028 5-min age guard, F-14 file-count limit, bounded-probe naming, atomic copy via injected `RetryExecutor`. |

### Step 6 — CaseApplicationService (case CRUD orchestration)

| File | Purpose |
|------|---------|
| `src/services/application/__init__.py` | UPDATED — sub-package public surface. |
| `src/services/application/case_models.py` | NEW — `CreateCaseInput` / `UpdateCaseInput` / `FileSpec` / `CreateCaseResult` / `UpdateCaseResult` / `CaseDeleteResult` / `CaseRestoreResult` boundary types. |
| `src/services/application/case_service.py` | NEW — `CaseApplicationService` class with create_case / update_case / soft_delete_case / restore_case + DB-row authoritative + F-21 batched + CR-3 chain version threading + CLI-14 / CAS-01 compensating delete + best-effort audit + best-effort post-commit event publish. |

### Step 7 — CaseQueryService (read-side orchestration)

| File | Purpose |
|------|---------|
| `src/services/application/case_query_service.py` | NEW — `CaseQueryService` class with `list_cases(...)` + `get_case_detail(...)` + BL `classify(...)` enrichment for `deadline_status` + `days_remaining` computed fields. |

### Step 8 — ImportApplicationService + import_pipeline support

| File | Purpose |
|------|---------|
| `src/services/import_pipeline/__init__.py` | UPDATED — re-exports parsed-models. |
| `src/services/import_pipeline/parsed_models.py` | NEW — `ParsedRow` / `ColumnStatistics` / `ImportPlan` / `ImportRunResult` boundary types. |
| `src/services/application/import_service.py` | NEW — `ImportApplicationService` with Stage 2 `execute_plan(...)` orchestration: row validation, persistence, DeadLetterService failover for failed rows, cancellation token check, ProgressReporter wiring, F-039 user-confirmed Excel-serial conversion (via Phase 5 D-09 surfaces). |

### Step 9 — NotificationDispatcher port + UI adapter contract

| File | Purpose |
|------|---------|
| `src/services/notifications/__init__.py` | UPDATED — re-exports dispatcher + request types. |
| `src/services/notifications/request_models.py` | NEW — `NotificationRequest` / `ToastRequest` / `DispatchResult` / `NotificationSeverity` enum. |
| `src/services/notifications/dispatcher_port.py` | NEW — `NotificationDispatcher` Protocol (port). UI ships the concrete adapter (Phase 10). |
| `src/services/notifications/cycle_context.py` | NEW — `CycleContext` (mutable per-cycle state for same-cycle dedup per F-025). |

### Step 10 — DeadLetterService (domain disposition)

| File | Purpose |
|------|---------|
| `src/services/dead_letter/__init__.py` | UPDATED — re-exports DeadLetterService + types. |
| `src/services/dead_letter/models.py` | NEW — `DeadLetterEntry` / `DeadLetterStatus` / `DeadLetterDispositionAction` enum (per BL Blueprint §14.5 + F-023 boundary). |
| `src/services/dead_letter/service.py` | NEW — `DeadLetterService` with add_entry / list_pending / apply_disposition (requeue / discard / give_up). Best-effort `dead_letter.added` + `dead_letter.disposed` events. |

### Step 11 — NotificationCycleService (5-step F-025 evaluation)

| File | Purpose |
|------|---------|
| `src/services/application/notification_cycle_service.py` | NEW — `NotificationCycleService` with `run_cycle(context)` + per-cycle `CycleContext` + 5-step F-025 evaluation order (quiet-hours/disabled gate, no-deadline gate, same-cycle dedup, BL classify, daily dedup, dispatch, notified_today persist, event publish). DeadLetterService failover for unexpected exceptions. |

### Sub-phase 6b — Tests

| File | Test count |
|------|------------|
| `tests/unit/services/files/test_file_service.py` | 21 tests (cache, copy, bounded-probe, F-028 age guard, FB-002 invalidation, retry-executor usage, delete-orphans containment). |
| `tests/unit/services/application/test_application_services.py` | 16 tests (CaseApplicationService create/update/version-conflict/soft-delete/restore + CaseQueryService list/get + ImportApplicationService persist/skip-on-parse-error + DeadLetterService add/list/requeue/discard + NotificationCycleService dispatch/dedup/skip-already-notified). |

**Sub-phase 6b test count**: 37 new tests, all passing.

### Sub-phase 6b — Verification snapshot

| Gate | Result |
|------|--------|
| `ruff check src/services/ tests/unit/services/ src/business_logic/ src/configuration/` | All checks passed |
| `mypy src/services/ src/business_logic/ src/configuration/` (118 source files) | Success: no issues found |
| `pytest tests/` (full project regression) | 970 passed (was 933 after Sub-phase 6a; +37 from Sub-phase 6b) |
| Sub-package layout (Gate §1.10) | 12 sub-packages × 12 mirrored test sub-packages — verified at this snapshot (later extended to 13 by D-09 — see Sub-phase 6e). |
| APScheduler / PyQt6 / event-bus-raw-string / module-globals / clock-bare-call invariants | All hold (no `from apscheduler` import yet — adapter ships in Sub-phase 6c). |

## Sub-phase 6c — Jobs + Maintenance + Upload Staging (Steps 12–16)

🟢 **COMPLETE** — 998/998 full project regression after Sub-phase 6c.

### Step 12 — JobRegistry + JobDescriptor

| File | Purpose |
|------|---------|
| `src/services/jobs/__init__.py` | UPDATED — sub-package public surface. |
| `src/services/jobs/job_registry.py` | NEW — `JobDescriptor` frozen dataclass + `JobTrigger` StrEnum + `JobRegistry` (dup-detection, sorted iteration, `__contains__`/`__len__`). |

### Step 13 — SchedulerPort + in-memory adapter

| File | Purpose |
|------|---------|
| `src/services/jobs/scheduler_port.py` | NEW — `SchedulerPort` Protocol + `JobExecution` snapshot type. |
| `src/services/jobs/scheduler_adapter_in_memory.py` | NEW — `InMemorySchedulerAdapter` for tests / dev (manual fire via `trigger_now`). |

### Step 14 — APScheduler adapter (single-file constraint per Phase 6 D-03)

| File | Purpose |
|------|---------|
| `src/services/jobs/scheduler_adapter_apscheduler.py` | NEW — `APSchedulerAdapter` wrapping `BackgroundScheduler` with cron / interval / date triggers + graceful shutdown. **Only file in `src/services/` allowed `from apscheduler` (CI-grep enforced)**. |

### Step 15 — MaintenanceService (DR drill TW-01 / Manifest §4.14)

| File | Purpose |
|------|---------|
| `src/services/application/maintenance_service.py` | NEW — `MaintenanceService` orchestrator with `run_backup`, `run_dr_drill` (dry-run restore + verify per TW-01), `purge_tombstones`, `reset_notified_today` (BL §9.7 daily dedup midnight reset), `cleanup_orphaned_case_folders`. |

### Step 16 — UploadStagingService (3-layer defense per TW-03)

| File | Purpose |
|------|---------|
| `src/services/files/staging_models.py` | NEW — `StagingState` enum (PENDING / ACTIVE / COMMITTING / COMPLETED / ORPHANED), `StagingConfig` (max_upload_duration_seconds + heartbeat_threshold_seconds + heartbeat_interval_seconds), `StagedPath`, `CleanupResult`. |
| `src/services/files/upload_staging_service.py` | NEW — `UploadStagingService` with `read_state` / `transition_state` (atomic .state.tmp + os.replace per Architecture §13.19) + `stage_for_upload` + `cleanup_orphans` implementing **3-layer defense**: Layer 1 = heartbeat fast-path (mitigation per Manifest §4.9), Layer 2 = hard-timeout floor (CORRECTNESS), Layer 3 = state-file gate (authoritative ordering primitive). |

### Sub-phase 6c Tests

| File | Test count |
|------|------------|
| `tests/unit/services/jobs/test_jobs.py` | 12 tests (JobRegistry register/duplicate-error/sorted/missing + InMemorySchedulerAdapter satisfies-Protocol/schedule_all/trigger_now/shutdown/list_pending + APScheduler isolation invariant + APSchedulerAdapter constructible). |
| `tests/unit/services/application/test_maintenance_service.py` | 7 tests (backup success/failure + DR drill success/failure with dry_run=True invariant + purge_tombstones + reset_notified_today + cleanup_orphaned_case_folders). |
| `tests/unit/services/files/test_upload_staging.py` | 9 tests (state-file ops + stage_for_upload PENDING transition + 3-layer defense layer-by-layer: layer 2 hard-timeout floor + layer 3 ACTIVE state gate + layer 1 fresh heartbeat + truly-orphaned cleanup + missing-root no-op). |

**Sub-phase 6c test count**: 28 new tests, all passing.

### Sub-phase 6c Verification snapshot

| Gate | Result |
|------|--------|
| `ruff check src/services/ tests/unit/services/` | All checks passed |
| `mypy src/services/ src/business_logic/ src/configuration/` (125 source files) | Success: no issues found |
| `pytest tests/` (full project regression) | 998 passed (was 970 after Sub-phase 6b; +28 from Sub-phase 6c) |
| APScheduler isolation | Holds — only `scheduler_adapter_apscheduler.py` imports `from apscheduler` |
| 3-layer staging defense | Holds — Layer 2 hard-timeout floor blocks cleanup of fresh folders even when state is missing/ORPHANED |

---

## Sub-phase 6d — Export + Static checks + Integration (Steps 17–19)

🟢 **COMPLETE** — 1016/1016 full project regression after Sub-phase 6d.

### Step 17 — ExportApplicationService + formatters

| File | Purpose |
|------|---------|
| `src/services/export/__init__.py` | UPDATED — sub-package public surface. |
| `src/services/export/export_models.py` | NEW — `ExportFormat` StrEnum + `ExportRequest` + `ExportRow` + `ExportResult` boundary types. |
| `src/services/export/formatters/__init__.py` | UPDATED — formatter sub-package surface. |
| `src/services/export/formatters/excel_formatter.py` | NEW — `write_excel_export` writes 6-column .xlsx via openpyxl. Lazy-import keeps non-Excel consumers free of the dependency. |
| `src/services/export/formatters/ical_formatter.py` | NEW — `write_ical_export` writes RFC-5545 compliant .ics with VEVENT per case-with-deadline + RFC-5545 §3.3.11 text escaping. |
| `src/services/application/export_service.py` | NEW — `ExportApplicationService` orchestrator: query Phase 4 cases + statuses, classify via BL `classify(...)`, build ExportRow list, dispatch to format-specific formatter. |

### Step 18 — Static-check CI integration

| File | Purpose |
|------|---------|
| `tests/unit/services/test_static_invariants.py` | NEW — 12 unit tests using ``tokenize`` to scan executable code only (skipping docstrings + comments) for forbidden patterns: APScheduler isolation, PyQt6 ban, RPC anti-pattern, tray.show_balloon direct call ban, raw event_bus.publish strings, module-level CircuitBreaker globals, `for attempt in range(...)` retry loops, bare clock calls. Sub-package layout invariants per Gate §1.10. |

### Step 19 — Integration tests (Sub-phase 6d test count: 18)

| File | Test count |
|------|------------|
| `tests/unit/services/export/test_export_service.py` | 6 tests (Excel write + event publish + status_label resolution; iCal write + skip-no-deadline + summary-with-deadline-status). |
| `tests/unit/services/test_static_invariants.py` | 12 tests (8 forbidden-pattern checks + 4 sub-package layout checks). |

### Sub-phase 6d Verification snapshot

| Gate | Result |
|------|--------|
| `ruff check src/services/ tests/unit/services/ src/business_logic/ src/configuration/` | All checks passed |
| `mypy src/services/ src/business_logic/ src/configuration/` (129 source files) | Success: no issues found |
| `pytest tests/` (full project regression) | **1016 passed** (was 998 after Sub-phase 6c; +18 from Sub-phase 6d) |
| 8 forbidden-pattern static checks | All pass (token-aware scanner skips docstring/comment mentions) |
| 4 sub-package layout checks | All pass (12 sub-packages × 12 mirrored test sub-packages — at this Sub-phase 6d snapshot. Sub-phase 6e extends to 13 — see below). |
| Excel + iCal exports produce non-empty files | Verified |

---

## Sub-phase 6e — Reviewer-audit cleanup (Phase 6 D-09 + report drift)

🟢 **COMPLETE** — closes 4 reviewer audit findings before Final Acceptance.

### Trigger

User-relayed reviewer audit (2026-05-08) flagged 4 closure issues:

1. `00_INDEX.md` claimed "read every line" but `01_evidence_log.md §0` documented reference passes — contradiction.
2. `03_files_created.md` header still said "Sub-phase 6a complete; 6b/6c/6d to follow" while body had all sub-phases closed — documentation drift.
3. `99_completion.md` final-gates section was scoped (services/BL/configuration) and missing `ruff format --check`, `pre-commit`, full `mypy src` evidence.
4. **D-05 EventNames not actually enforced** — `_CaseEvents` / `_MaintenanceEvents` / etc. were local raw-string wrappers; static check only blocked `event_bus.publish('` literal calls.

User accepted **Option A** (full registration) and rejected deferral to Phase 9.

### EventNames extension (Phase 6 D-09)

| File | Purpose |
|------|---------|
| `src/shared_primitives/events/event_names.py` | EXTENDED — added 6 Phase 6-owned events: `BACKUP_STARTED`, `DR_DRILL_STARTED`, `MIDNIGHT_RESET_REQUESTED`, `DEAD_LETTER_DISPOSED`, `NOTIFICATION_CYCLE_COMPLETED`, `NOTIFICATION_SUPPRESSED`. Other Phase 6 emissions (cases.* / import.* / export.* / backup.created / backup.failed / dr_drill.completed / dr_drill.failed / deletions.purged / notification.cycle.started / notification.dispatch.completed / dead_letter.added) already existed in EventNames. |

### New `services/eventing/` sub-package (13th sub-package; D-02 → D-09 extension)

| File | Purpose |
|------|---------|
| `src/services/eventing/__init__.py` | NEW — sub-package public surface. |
| `src/services/eventing/payloads.py` | NEW — 23 frozen-dataclass payload schemas (one per Phase 6 event) per Phase 5 D-03 representation framework. |
| `src/services/eventing/registration.py` | NEW — `SERVICES_EVENT_DEFINITIONS` tuple (24 `EventDefinition` instances, all `owner_layer='services'`) + `register_services_events(registry)` helper. Phase 9 Lifecycle calls this at composition root. Mirrors `configuration.provider.config_provider.register_configuration_events`. |

### Service migrations (delete `_XEvents` wrappers; use `EventNames.X` directly)

| File | Change |
|------|--------|
| `src/services/application/case_service.py` | REFACTORED — deleted `_CaseEvents` inner class + `_safe_publish` wrapper. Inlined 4 best-effort `try: self._events.publish(EventNames.X, ...) except Exception: pass` blocks. Uses `EventNames.CASES_ADDED` / `CASES_UPDATED` / `CASES_SOFT_DELETED` (was `'cases.deleted'`) / `CASES_RESTORED`. |
| `src/services/application/maintenance_service.py` | REFACTORED — deleted `_MaintenanceEvents`. Uses `EventNames.BACKUP_STARTED` / `BACKUP_CREATED` (was `'backup.completed'`) / `BACKUP_FAILED` / `DR_DRILL_STARTED` / `DR_DRILL_COMPLETED` (was `'maintenance.dr_drill_completed'`) / `DR_DRILL_FAILED` (was `'maintenance.dr_drill_failed'`) / `DELETIONS_PURGED` / `MIDNIGHT_RESET_REQUESTED`. |
| `src/services/dead_letter/service.py` | REFACTORED — deleted `_DeadLetterEvents`. Uses `EventNames.DEAD_LETTER_ADDED` / `DEAD_LETTER_DISPOSED`. |
| `src/services/application/notification_cycle_service.py` | REFACTORED — deleted `_CycleEvents`. Uses `EventNames.NOTIFICATION_CYCLE_STARTED` (was `'cycle.started'`) / `NOTIFICATION_CYCLE_COMPLETED` (was `'cycle.completed'`) / `NOTIFICATION_DISPATCH_COMPLETED` (was `'notification.dispatched'`) / `NOTIFICATION_SUPPRESSED`. |
| `src/services/application/import_service.py` | REFACTORED — deleted `_ImportEvents`. Uses `EventNames.IMPORT_STARTED` / `IMPORT_COMPLETED` / `IMPORT_FAILED`. |
| `src/services/application/export_service.py` | REFACTORED — deleted `_ExportEvents`. Uses `EventNames.EXPORT_STARTED` / `EXPORT_COMPLETED` / `EXPORT_FAILED`. |

### Static check upgraded to AST-based enforcement

| File | Change |
|------|--------|
| `tests/unit/services/test_static_invariants.py` | REWRITTEN — added `TestEventNamesEnforcement` class with 2 AST-based checks: (1) every `.publish(arg, ...)` call's first positional arg MUST be `EventNames.X` Attribute access (no string literals, no variables, no other Attribute access roots); (2) no class named `_XEvents` may contain string-literal class attributes. The token-based forbidden-pattern checks remain. `EXPECTED_SUBPACKAGES` extended to 13 (added `eventing`). |

### New tests

| File | Test count |
|------|------------|
| `tests/unit/services/eventing/__init__.py` | NEW (empty package marker). |
| `tests/unit/services/eventing/test_eventing_registration.py` | 7 tests (definitions tuple non-empty + every-def-uses-EventNames + every-def-owner-services + every-def-has-payload-schema + register-on-fresh-registry + double-registration-raises + lookup-round-trip + 6 new D-09 events registered). |

### Test updates (downstream of D-09 event-value changes)

| File | Change |
|------|--------|
| `tests/unit/services/application/test_maintenance_service.py` | UPDATED — assertions changed from `'backup.completed'` → `'backup.created'` and from `'maintenance.dr_drill_failed'` → `'dr_drill.failed'` (matches canonical EventNames values). |

### Report fixes (4 of 4 reviewer findings closed)

| File | Change |
|------|--------|
| `reports/execution/phase_06/00_INDEX.md` | UPDATED — replaced "read every line, no shortcuts" with "scope-driven, NOT verbatim every-line" + reference to `01_evidence_log.md §0` for the precise breakdown. |
| `reports/execution/phase_06/01_evidence_log.md` | UPDATED — §0 rewritten with explicit reading-mode-per-source table (full-line-by-line vs cross-reference) + honest scope statement + commentary on where the contradiction came from. |
| `reports/execution/phase_06/03_files_created.md` | UPDATED — header reflects "Phase 6 complete — all sub-phases closed + Sub-phase 6e cleanup applied"; this section appended. |
| `reports/execution/phase_06/02_decisions_log.md` | UPDATED — D-09 added (canonical EventNames registration). |
| `reports/execution/phase_06/99_completion.md` | UPDATED — full-gates section now includes verbatim outputs from `ruff check src tests` + `ruff format --check src tests` + `mypy src` (full src) + `pytest tests` + invariant-check pass. |

### Sub-phase 6e Verification snapshot

| Gate | Result |
|------|--------|
| `ruff check src tests` (full project) | All checks passed |
| `ruff format --check src tests` (full project) | 426 files already formatted |
| `mypy src` (full project, **281 files**) | Success: no issues found |
| `pytest tests/` (full project regression) | **1025 passed** (was 1016 after Sub-phase 6d; +9 new tests for eventing registration + AST static check + maintenance assertion updates) |
| AST EventNames check | Pass — every `.publish()` call uses `EventNames.X`; zero `_XEvents` local classes remain |
| Sub-package layout (Gate §1.10) | 13 sub-packages × 13 mirrored test sub-packages |

---

> **التاريخ**: 2026-05-08.
> **الحالة**: 🟢 **Phase 6 Final Acceptance closure** — all 4 reviewer findings resolved; ready for Phase 7.
