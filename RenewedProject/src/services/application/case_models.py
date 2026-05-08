"""Boundary types for ``CaseApplicationService`` (Phase 6 Step 6).

Per Services & Jobs Implementation Blueprint §5.2 + Architecture §6.3.
"""

from __future__ import annotations

from dataclasses import dataclass as _dc
from datetime import datetime
from pathlib import Path
from typing import Any


@_dc(frozen=True, slots=True)
class FileSpec:
    """Spec for a file column update.

    Attributes:
        field_name: Target column name (e.g. ``'logo'``, ``'attachment_1'``).
        src_path: Source path. ``None`` = no change. Empty string semantics
            are encoded as ``Path('')`` to mean "clear the field".
    """

    field_name: str
    src_path: Path | None


@_dc(frozen=True, slots=True)
class CreateCaseInput:
    """Input payload for ``create_case``.

    Attributes:
        scope: Target workspace / data scope (None → use context.scope).
        fields: User-field dict (passed into Repository.insert).
        deadline: Optional deadline datetime.
        status_id: Optional status_meta foreign key.
        file_specs: File operations to perform alongside row insert.
        general_files: Additional general files (no specific field column).
    """

    fields: dict[str, Any]
    scope: str | None = None
    deadline: datetime | None = None
    status_id: int | None = None
    file_specs: tuple[FileSpec, ...] = ()
    general_files: tuple[Path, ...] = ()


@_dc(frozen=True, slots=True)
class UpdateCaseInput:
    """Input payload for ``update_case``.

    Attributes:
        case_id: Target case identifier.
        original_version: Expected version (for OCC).
        fields: Field updates (subset of full row).
        scope: Target scope.
        file_specs: File operations.
        old_case: Optional snapshot for audit-diff write.
    """

    case_id: int
    original_version: int
    fields: dict[str, Any]
    scope: str | None = None
    file_specs: tuple[FileSpec, ...] = ()
    old_case: dict[str, Any] | None = None


@_dc(frozen=True, slots=True)
class CreateCaseResult:
    """Successful result of ``create_case``.

    Attributes:
        case_id: Newly inserted row identifier.
        version: Initial version (== 1 typically; F-22 real version read).
        file_warnings: Per-file copy warnings (DB-row authoritative).
        copied_paths: Successfully copied file paths.
    """

    case_id: int
    version: int
    file_warnings: tuple[str, ...] = ()
    copied_paths: tuple[Path, ...] = ()


@_dc(frozen=True, slots=True)
class UpdateCaseResult:
    """Successful result of ``update_case``.

    Attributes:
        version: New version after update (CR-3 chain version threading).
        file_warnings: Per-file copy warnings.
        copied_paths: Successfully copied file paths.
    """

    version: int
    file_warnings: tuple[str, ...] = ()
    copied_paths: tuple[Path, ...] = ()


@_dc(frozen=True, slots=True)
class CaseDeleteResult:
    """Result of ``soft_delete_case``.

    Distinct name (vs. ``services.results.ServiceFailure``) to avoid
    name clash within services/.

    Attributes:
        case_id: Tombstoned case identifier.
        deleted_at: Tombstone timestamp.
    """

    case_id: int
    deleted_at: datetime


@_dc(frozen=True, slots=True)
class CaseRestoreResult:
    """Result of ``restore_case``.

    Attributes:
        case_id: Restored case identifier.
        restored: True if a tombstone was found and restored; False if the
            case was not actually tombstoned (idempotent).
    """

    case_id: int
    restored: bool


__all__ = [
    'CaseDeleteResult',
    'CaseRestoreResult',
    'CreateCaseInput',
    'CreateCaseResult',
    'FileSpec',
    'UpdateCaseInput',
    'UpdateCaseResult',
]
