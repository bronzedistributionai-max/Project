"""Export boundary types (Phase 6 Step 17).

Per Services & Jobs Implementation Blueprint §16 + Architecture §6.12.
"""

from __future__ import annotations

from dataclasses import dataclass as _dc
from dataclasses import field as _dc_field
from datetime import datetime
from enum import StrEnum
from pathlib import Path


class ExportFormat(StrEnum):
    """Supported export formats."""

    EXCEL = 'excel'
    ICAL = 'ical'


@_dc(frozen=True, slots=True)
class ExportRequest:
    """Request to produce an export file.

    Attributes:
        format: ``ExportFormat`` enum.
        target_path: Destination file path.
        filter_status_id: Optional filter — only include cases with this status.
        include_deleted: Include tombstoned cases (rare; admin-only).
    """

    format: ExportFormat
    target_path: Path
    filter_status_id: int | None = None
    include_deleted: bool = False


@_dc(frozen=True, slots=True)
class ExportRow:
    """A single row in the export.

    Attributes:
        case_id: Identifier.
        mark_name: Trademark name (or whatever serves as the row title).
        deadline: Deadline datetime (or None).
        status_label: Resolved status name (post-Repository lookup).
        deadline_status: BL-classified status string.
        days_remaining: BL-computed days remaining.
        user_fields: Raw user_fields dict (full row).
    """

    case_id: int
    mark_name: str
    deadline: datetime | None
    status_label: str
    deadline_status: str
    days_remaining: int | None
    user_fields: dict[str, object] = _dc_field(default_factory=dict)


@_dc(frozen=True, slots=True)
class ExportResult:
    """Successful result of an export operation.

    Attributes:
        target_path: Where the export was written.
        format: ``ExportFormat`` used.
        row_count: Total rows written.
        bytes_written: File size on disk.
    """

    target_path: Path
    format: ExportFormat
    row_count: int
    bytes_written: int


__all__ = [
    'ExportFormat',
    'ExportRequest',
    'ExportResult',
    'ExportRow',
]
