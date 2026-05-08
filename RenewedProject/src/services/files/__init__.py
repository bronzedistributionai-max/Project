"""Files sub-package (Sub-phase 6b/6c — Steps 5, 16).

Per Phase 6 ``02_decisions_log.md`` D-02 (sub-package layout). Modules:

- ``file_service`` — FileService (Step 5 — Sub-phase 6b).
- ``upload_staging_service`` — 3-layer defense per TW-03 (Step 16 — Sub-phase 6c).
- ``staging_models`` — Boundary types for upload-staging flow.
- ``file_models`` — Boundary types (CopyResult, DeleteResult, CleanupResult,
  FileServiceConfig).
"""

from __future__ import annotations

from services.files.file_models import (
    CleanupResult,
    CopyResult,
    DeleteResult,
    FileOperationStatus,
    FileServiceConfig,
)
from services.files.file_service import FileService
from services.files.staging_models import CleanupResult as StagingCleanupResult
from services.files.staging_models import (
    StagedPath,
    StagingConfig,
    StagingState,
)
from services.files.upload_staging_service import UploadStagingService

__all__ = [
    'CleanupResult',
    'CopyResult',
    'DeleteResult',
    'FileOperationStatus',
    'FileService',
    'FileServiceConfig',
    'StagedPath',
    'StagingCleanupResult',
    'StagingConfig',
    'StagingState',
    'UploadStagingService',
]
