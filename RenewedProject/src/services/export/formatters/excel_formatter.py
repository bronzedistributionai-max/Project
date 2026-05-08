"""Excel (.xlsx) formatter (Phase 6 Step 17 — Sub-phase 6d).

Per Services & Jobs Implementation Blueprint §16 + Architecture §6.12.

Writes a list of ``ExportRow`` entries to an .xlsx file. Uses ``openpyxl``
which is already a Phase 4 dependency for Excel imports.

The formatter is a pure-function: given rows + target path, write the file.
The Application Service (``ExportApplicationService``) orchestrates: query
Phase 4, classify via BL, build rows, then call this formatter.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from services.export.export_models import ExportRow


# Column headers for the Excel export. Stable order (clients may parse by
# column index for downstream automation).
_HEADERS: tuple[str, ...] = (
    'case_id',
    'mark_name',
    'deadline',
    'status_label',
    'deadline_status',
    'days_remaining',
)


def write_excel_export(
    rows: tuple[ExportRow, ...],
    target_path: Path,
) -> int:
    """Write rows to an Excel file.

    Returns the file size in bytes.

    Imports ``openpyxl`` lazily so consumers without the dependency don't
    pay the import cost.
    """
    from openpyxl import Workbook  # type: ignore[import-untyped]

    wb = Workbook()
    ws = wb.active
    ws.title = 'cases'

    # Header row.
    for col_idx, header in enumerate(_HEADERS, start=1):
        ws.cell(row=1, column=col_idx, value=header)

    # Data rows.
    for row_idx, row in enumerate(rows, start=2):
        ws.cell(row=row_idx, column=1, value=row.case_id)
        ws.cell(row=row_idx, column=2, value=row.mark_name)
        ws.cell(
            row=row_idx,
            column=3,
            value=row.deadline.isoformat() if row.deadline else '',
        )
        ws.cell(row=row_idx, column=4, value=row.status_label)
        ws.cell(row=row_idx, column=5, value=row.deadline_status)
        ws.cell(
            row=row_idx,
            column=6,
            value=row.days_remaining if row.days_remaining is not None else '',
        )

    target_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(target_path)
    return target_path.stat().st_size


__all__ = ['write_excel_export']
