"""Services & Jobs layer (Phase 6).

Per Services & Jobs Architecture (full) + Implementation Blueprint (full)
+ Phase 6 ``02_decisions_log.md`` D-02 (sub-package layout — Principle-8).

This package owns:

- Application Services (CaseApplicationService, CaseQueryService,
  ImportApplicationService, NotificationCycleService, MaintenanceService,
  ExportApplicationService).
- Job orchestration (JobRegistry / SchedulerPort / SchedulerAdapter).
- Notification dispatcher port + cycle internals.
- Dead-letter service.
- File services (FileService + UploadStagingService).
- Export formatters (Excel + iCal).
- Import pipeline support services.
- Worker primitives (WorkerPool / CancellationToken / ProgressReporter).
- Policy provider adapter (SettingsAwarePolicyProvider).
- Service-level identity context projection.
- Service result + error envelopes.
- Cross-layer Protocol contracts consumed by services.

Layout (12 sub-packages — Phase 6 D-02):

    services/
    +-- application/      # Application Services (Steps 6, 7, 8, 11, 15, 17)
    +-- jobs/             # Job orchestration (Steps 12, 13, 14)
    +-- notifications/    # Dispatcher port + cycle internals (Step 9)
    +-- dead_letter/      # DeadLetterService (Step 10)
    +-- files/            # FileService + UploadStagingService (Steps 5, 16)
    +-- export/           # Export formatters (Step 17)
    +-- import_pipeline/  # Import support services (Step 8)
    +-- workers/          # Worker primitives (Step 4)
    +-- policies/         # PolicyProvider adapter (Step 3)
    +-- identity/         # IdentityContext projection (Step 2)
    +-- results/          # ServiceResult + ServiceError envelopes (Step 1)
    +-- contracts/        # Cross-layer Protocol contracts (Step 2)

Public API: re-export only the most-frequently-imported names. Deeper
sub-package members are imported by their fully-qualified path.

Source-of-Truth:

- ``layers/00_FUTURE_OWNERSHIP_MANIFEST.md`` §4.3 (heartbeat split),
  §4.9 (upload_staging), §4.10 (notifier 4-way),
  §4.14 (DR drill = MaintenanceService),
  §4.17 (import pipeline 5-way), §4.18 (file_manager).
- ``layers/05_services_and_jobs/future/00_*.md`` (architecture).
- ``layers/05_services_and_jobs/future/01_*.md §28`` (19 build steps;
  step 20 N/A in rewrite).
"""

from __future__ import annotations

from services.identity import ServiceIdentityContext
from services.policies import (
    DomainPolicyBundle,
    PolicyProvider,
    SettingsAwarePolicyProvider,
)
from services.results import (
    ServiceError,
    ServiceErrorCode,
    ServiceFailure,
    ServiceResult,
    ServiceSuccess,
    ServiceWarning,
)
from services.workers import (
    CancellationError,
    CancellationToken,
    CancellationTokenSource,
    ProgressEvent,
    ProgressReporter,
    WorkerPool,
    WorkerPoolStats,
)

__all__ = [
    'CancellationError',
    'CancellationToken',
    'CancellationTokenSource',
    'DomainPolicyBundle',
    'PolicyProvider',
    'ProgressEvent',
    'ProgressReporter',
    'ServiceError',
    'ServiceErrorCode',
    'ServiceFailure',
    'ServiceIdentityContext',
    'ServiceResult',
    'ServiceSuccess',
    'ServiceWarning',
    'SettingsAwarePolicyProvider',
    'WorkerPool',
    'WorkerPoolStats',
]
