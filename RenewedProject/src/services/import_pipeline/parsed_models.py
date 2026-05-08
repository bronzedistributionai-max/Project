"""Boundary types for import pipeline support services (Phase 6 Step 8).

Per Services & Jobs Implementation Blueprint §8 + Architecture §6.7.
"""

from __future__ import annotations

from dataclasses import dataclass as _dc
from dataclasses import field as _dc_field
from pathlib import Path
from typing import Any


@_dc(frozen=True, slots=True)
class ParsedRow:
    """A single parsed row from an Excel / CSV import.

    Attributes:
        row_index: 1-based row number in the source file.
        raw_values: Raw cell values keyed by source-file column header.
        parsed_values: Post-parse dict (after BL ``parse_date`` etc.).
        parse_errors: Per-cell parse error list (column → reason).
    """

    row_index: int
    raw_values: dict[str, Any] = _dc_field(default_factory=dict)
    parsed_values: dict[str, Any] = _dc_field(default_factory=dict)
    parse_errors: tuple[tuple[str, str], ...] = ()


@_dc(frozen=True, slots=True)
class ColumnStatistics:
    """Per-column statistics computed during Stage 1 (analysis).

    Used by ``ImportApplicationService`` for F-039 1970 false-positive
    UX policy (per Phase 5 D-09 + ``new_findings/02_*.md``).

    Attributes:
        column_name: Source-file column header.
        total_count: Total cells (excluding blanks).
        serial_count: Count of cells matching the Excel-serial heuristic.
        median_year: Median year if interpreted as Excel-serial dates.
            None if not enough numeric cells to compute.
    """

    column_name: str
    total_count: int
    serial_count: int = 0
    median_year: int | None = None


@_dc(frozen=True, slots=True)
class ImportPlan:
    """Plan for an import run (post-mapping, pre-execution).

    Attributes:
        source_file: Source file path.
        sheet_name: Sheet name (Excel only; None for CSV).
        column_mappings: Source-column → BL-field mapping.
        column_statistics: Per-column statistics (Stage 1).
        f039_confirmations: Set of column names where the user has
            explicitly confirmed Excel-serial interpretation despite
            median_year < 1970 (per Phase 5 D-09).
        total_rows: Total rows the import will process.
    """

    source_file: Path
    sheet_name: str | None
    column_mappings: dict[str, str] = _dc_field(default_factory=dict)
    column_statistics: tuple[ColumnStatistics, ...] = ()
    f039_confirmations: frozenset[str] = frozenset()
    total_rows: int = 0


@_dc(frozen=True, slots=True)
class ImportRunResult:
    """Aggregate result of an import run.

    Attributes:
        run_id: Stable identifier for the run.
        rows_attempted: Total rows attempted.
        rows_committed: Rows successfully persisted.
        rows_skipped: Rows skipped (validation warnings; F-039 unconfirmed).
        rows_failed: Rows that failed validation / persistence.
        warnings: Aggregate warnings.
    """

    run_id: str
    rows_attempted: int
    rows_committed: int
    rows_skipped: int = 0
    rows_failed: int = 0
    warnings: tuple[str, ...] = ()


__all__ = [
    'ColumnStatistics',
    'ImportPlan',
    'ImportRunResult',
    'ParsedRow',
]
