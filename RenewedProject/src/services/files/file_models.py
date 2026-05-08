"""File operation boundary types (Phase 6 Step 5).

Per Services & Jobs Implementation Blueprint §17.1 + §28 Step 5 +
Architecture §6.10.
"""

from __future__ import annotations

from dataclasses import dataclass as _dc
from enum import StrEnum
from pathlib import Path


class FileOperationStatus(StrEnum):
    """Stable operation status codes."""

    OK = 'ok'
    SKIPPED = 'skipped'
    FAILED = 'failed'


@_dc(frozen=True, slots=True)
class CopyResult:
    """Result of a single file copy operation.

    Per Architecture §6.10 Public API.

    Attributes:
        status: ``OK`` / ``SKIPPED`` / ``FAILED``.
        src: Source path (input).
        dst: Final destination path (None on failure).
        bytes_copied: Bytes copied (0 for skipped / failed).
        reason: Human-readable reason for non-OK status.
        attempts: Retry attempts consumed.
    """

    status: FileOperationStatus
    src: Path
    dst: Path | None
    bytes_copied: int
    reason: str | None = None
    attempts: int = 1


@_dc(frozen=True, slots=True)
class DeleteResult:
    """Result of a delete operation (single or batch).

    Attributes:
        status: ``OK`` / ``SKIPPED`` / ``FAILED``.
        deleted_paths: Paths actually deleted.
        skipped_paths: Paths skipped (e.g. < 5-min age guard).
        failed_paths: Paths whose deletion failed (with reason).
        reason: Optional aggregate reason.
    """

    status: FileOperationStatus
    deleted_paths: tuple[Path, ...] = ()
    skipped_paths: tuple[Path, ...] = ()
    failed_paths: tuple[tuple[Path, str], ...] = ()
    reason: str | None = None


@_dc(frozen=True, slots=True)
class CleanupResult:
    """Result of a folder-cleanup pass (cleanup_orphaned_folders).

    Attributes:
        scanned_count: Total folders scanned.
        orphan_count: Folders identified as orphaned (no matching case_id).
        deleted_count: Folders actually deleted (after age guard + retry).
        skipped_age_guard: Folders skipped for being too young (< 5 min — F-028).
        failures: Failure descriptors `(path, reason)`.
    """

    scanned_count: int
    orphan_count: int
    deleted_count: int
    skipped_age_guard: int = 0
    failures: tuple[tuple[Path, str], ...] = ()


@_dc(frozen=True, slots=True)
class FileServiceConfig:
    """Service-level configuration for FileService.

    Attributes:
        files_root: Root directory under which case folders live.
        max_files_per_subfolder: F-14 file count limit per subfolder.
        orphan_age_guard_seconds: F-028 minimum folder age before cleanup
            considers it deletable (default 300 = 5 minutes).
        bounded_probe_attempts: Bounded probe attempts before falling back
            to UUID pattern (Batch 08 / Snake.md 7.21 default 5).
    """

    files_root: Path
    max_files_per_subfolder: int = 5000
    orphan_age_guard_seconds: int = 300
    bounded_probe_attempts: int = 5


@_dc(frozen=True, slots=True)
class FolderCacheEntry:
    """Internal cache entry for case folder paths.

    Per Architecture §6.10 (FM-01 folder cache + Issue 011 case-insensitive
    cache key). Stored inside ``FileService`` instance state, NOT a module
    global.

    Attributes:
        case_id: The case identifier (canonical lower-cased form).
        folder_path: Resolved folder path.
        ctime: Folder creation time (for verify-folder-gone semantics).
    """

    case_id: int
    folder_path: Path
    ctime: float


__all__ = [
    'CleanupResult',
    'CopyResult',
    'DeleteResult',
    'FileOperationStatus',
    'FileServiceConfig',
    'FolderCacheEntry',
]
