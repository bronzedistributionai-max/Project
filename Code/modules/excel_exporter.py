"""
modules/excel_exporter.py
═════════════════════════════════════════════════════════════════════════════
Single responsibility:
    Export all cases from the database to an Excel (.xlsx) file.

Uses pandas + openpyxl to write a formatted spreadsheet with:
    - Human-readable column headers
    - Status name (not raw status_id)
    - Computed fields (days_remaining, deadline_status)
    - All 18 editable fields

Public interface:
    def export_cases(path) → int   — export all cases, returns count

The exported file is round-trip compatible with the import pipeline:
    column headers match what excel_importer expects.
═════════════════════════════════════════════════════════════════════════════
"""

from __future__ import annotations

import logging
import os
import tempfile
import time
from pathlib import Path

import pandas as pd

from utils.exceptions import UserVisibleValueError

logger = logging.getLogger(__name__)

# Characters that Excel interprets as formula start — must be sanitized.
_FORMULA_PREFIXES = ('=', '+', '@', '\t', '\r', '\n', '|')

# Batch 08 / Snake.md 7.24: Excel and LibreOffice Calc strip certain
# invisible characters BEFORE evaluating the cell. A value like
# ``"\ufeff=CMD()"`` therefore bypassed the original ``lstrip()``
# check which only removed ASCII whitespace. We normalise these
# lookalikes away BEFORE the prefix check so injection variants that
# hide behind a BOM / zero-width space / non-breaking space are
# caught. U+00A0 (NBSP) is mapped to a regular space so legitimate
# Arabic text that happens to use NBSP stays readable; the zero-width
# runs are stripped entirely.
_INVISIBLE_PREFIX_NORMALISE = str.maketrans({
    0xFEFF: None,      # BYTE ORDER MARK
    0x200B: None,      # ZERO-WIDTH SPACE
    0x200C: None,      # ZERO-WIDTH NON-JOINER
    0x200D: None,      # ZERO-WIDTH JOINER
    0x2060: None,      # WORD JOINER
    0x00A0: 0x20,      # NO-BREAK SPACE -> space
    # ASC-01 FIX (2026-04-17): widen the invisible-prefix stripset so
    # every control-adjacent hider Excel still evaluates through gets
    # mapped to None before the formula-prefix check. Each entry is a
    # Unicode codepoint Excel will walk past when matching leading
    # whitespace before a '=' / '+' / '@' / '-' prefix; without
    # mapping to None a crafted cell like ``"\u180E=SUM(...)"`` could
    # slip the check. Source: OWASP CSV Injection sheet + Unicode
    # "Default Ignorable Code Point" set.
    0x180E: None,      # MONGOLIAN VOWEL SEPARATOR (historic zero-width)
    0x2028: 0x20,      # LINE SEPARATOR → space
    0x2029: 0x20,      # PARAGRAPH SEPARATOR → space
    0x202A: None,      # LEFT-TO-RIGHT EMBEDDING
    0x202B: None,      # RIGHT-TO-LEFT EMBEDDING
    0x202C: None,      # POP DIRECTIONAL FORMATTING
    0x202D: None,      # LEFT-TO-RIGHT OVERRIDE
    0x202E: None,      # RIGHT-TO-LEFT OVERRIDE
    0x2066: None,      # LEFT-TO-RIGHT ISOLATE
    0x2067: None,      # RIGHT-TO-LEFT ISOLATE
    0x2068: None,      # FIRST STRONG ISOLATE
    0x2069: None,      # POP DIRECTIONAL ISOLATE
})

_REPLACE_RETRY_DELAYS = (0.1, 0.2, 0.4)
_SHARING_VIOLATION_MARKERS = (
    'winerror 32',
    'winerror 33',
    'used by another process',
    'sharing violation',
)


def _sanitize_cell(value):
    """Sanitize a cell value to prevent Excel formula injection.

    If a string value starts with a character that Excel treats as a formula
    prefix (=, +, @, tab, carriage return), prepend a single quote to
    force Excel to treat it as plain text.

    F-014 fix: strip leading whitespace before checking — Excel ignores
    leading whitespace when evaluating formulas, so " =CMD(...)" would
    bypass a check that only examines value[0].

    Batch 08 / Snake.md 7.24: also normalise invisible prefix
    characters (U+FEFF BOM, U+200B ZWSP, U+200C/D/2060, U+00A0 NBSP)
    so ``"\ufeff=CMD()"`` no longer slips past the sanitizer. Excel
    treats these as insignificant when evaluating formulas — our
    check needs to do the same before comparing the first char.

    The '-' character is handled separately: it is only treated as a formula
    prefix when followed by another formula character (e.g., -=, -+, -@).
    This avoids corrupting normal data like names (Al-Rashid) or numbers (-500).

    Non-string values (int, float, None, bool) are returned unchanged.
    """
    if isinstance(value, str) and value:
        # Normalise invisible prefix characters first, THEN lstrip.
        stripped = value.translate(_INVISIBLE_PREFIX_NORMALISE).lstrip()
        if stripped and stripped[0] in _FORMULA_PREFIXES:
            return "'" + value
        # '-' is only dangerous when followed by another formula prefix
        if len(stripped) > 1 and stripped[0] == '-' and stripped[1] in _FORMULA_PREFIXES:
            return "'" + value
    return value


def _write_excel_workbook(
    df: pd.DataFrame,
    headers: list[str],
    path: Path,
) -> None:
    """Write the workbook to ``path`` with the standard formatting."""
    with pd.ExcelWriter(str(path), engine='openpyxl') as writer:
        df.to_excel(writer, index=False, sheet_name='Cases')

        # CLI-11 FIX (2026-04-17): vectorize column-width calc via
        # pandas. The previous double loop walked rows×headers twice
        # (once to build df, once to compute widths) — O(N*M) with
        # full Python dict lookups. For a 200k-row × 30-col export
        # that was 6M scalar ops + str() calls before we even
        # started writing the workbook, pushing total export time
        # past the 120s RPC timeout and triggering client retries.
        worksheet = writer.sheets['Cases']
        try:
            # Cast everything to str once; take per-column max length.
            lengths = df.astype(str).apply(lambda col: col.map(len).max())
            for col_idx, header in enumerate(headers, start=1):
                hdr_len = len(str(header))
                val_len = int(lengths.get(header, 0)) if header in df.columns else 0
                width_hint = max(hdr_len, val_len)
                adjusted_width = min(50, max(10, width_hint + 2))
                col_letter = worksheet.cell(row=1, column=col_idx).column_letter
                worksheet.column_dimensions[col_letter].width = adjusted_width
        except Exception as _width_exc:
            # Width calc is cosmetic; never abort export over it.
            logger.debug('export_cases: width calc skipped: %s', _width_exc)


def _is_probable_sharing_violation(exc: PermissionError) -> bool:
    """Best-effort detector for Windows "file is open elsewhere" failures."""
    if getattr(exc, 'winerror', None) in {32, 33}:
        return True
    message = str(exc).lower()
    return any(marker in message for marker in _SHARING_VIOLATION_MARKERS)


def _replace_export_file(tmp_path: Path, path: Path) -> None:
    """Atomically replace ``path`` with ``tmp_path``, retrying transient locks."""
    last_exc: PermissionError | None = None
    for delay in (0.0,) + _REPLACE_RETRY_DELAYS:
        try:
            os.replace(tmp_path, path)
            return
        except PermissionError as exc:
            last_exc = exc
            if delay:
                time.sleep(delay)
    if last_exc is not None:
        raise last_exc


def _raise_export_permission_error(
    path: Path,
    exc: PermissionError,
    *,
    during_replace: bool,
) -> PermissionError:
    """Map raw PermissionError to a user-actionable export message."""
    if during_replace and _is_probable_sharing_violation(exc):
        return PermissionError(
            f'Cannot write to "{path.name}" — the file is open in another program.\n'
            f'Please close it and try again.'
        )
    return PermissionError(
        f'Cannot save "{path.name}" in the selected folder.\n'
        f'Check that you have permission to write there and try again.'
    )


# ──────────────────────────────────────────────────────────────────────────────
# Column configuration: (app_field, Excel header, include in export)
# Order determines column order in the output file.
# ──────────────────────────────────────────────────────────────────────────────
_EXPORT_COLUMNS: list[tuple[str, str]] = [
    ('id',                      'ID'),
    ('continent',               'CONTINENT'),
    ('country',                 'COUNTRIES OF REGISTRARY'),
    ('registration_office',     'Registration office'),
    ('mark_text',               'Mark text'),
    ('classes',                 'Classes'),
    ('no_of_tm_reg_per_class',  'NO. OF TM REG. PER CLASS'),
    ('app_no',                  'App. no.'),
    ('transaction_type',        'Type'),
    ('app_date',                'App. date'),
    ('reg_date',                'Reg. date'),
    ('reg_no',                  'Reg. no.'),
    ('exp_date',                'Exp. date'),
    ('exp_date_is_na',          'Exp. Date N/A'),
    ('days_remaining',          'Days Remaining'),
    ('deadline_status',         'Deadline Status'),
    ('status_name',             'Status'),
    ('owner_name',              'Owner Name'),
    ('comments_observations',   'Comments/Observations'),
    ('logo',                    'Logo'),
    ('receipts_certificates',   'Receipts/Certificates'),
    ('ip_office_extract',       'IP Office Extract'),
]


# ──────────────────────────────────────────────────────────────────────────────
# Public function
# ──────────────────────────────────────────────────────────────────────────────

def export_cases(
    path: str | Path,
    cases: list[dict] | None = None,
    *,
    scope: str | None = None,
) -> int:
    """Export cases to an Excel file.

    If cases is provided, exports those specific cases.
    Otherwise fetches all cases via cases_db.get_all_with_status() restricted
    to the active workspace (or the explicit ``scope`` argument).

    F-015 fix: previously this function used a hardcoded
    ``_EXPORT_COLUMNS`` list of physical column names AND defaulted to
    a cross-scope ``cases_db.get_all_with_status()`` call. For any user
    who customised columns in the v17 law workspace, the spreadsheet
    silently dropped trademark names and deadlines because the row
    dicts used the law-workspace's physical column names while the
    static export list was hardcoded to ``mark_text`` / ``exp_date``.
    The fix:

      * Build the export column list per scope from
        ``column_meta_db.get_all(scope)``, with the same human-friendly
        labels seeded in the v10 migration.
      * Default the row fetch to ``scope=None`` (the active workspace
        in app_state) so an export from inside a tab matches what the
        user sees in that tab.
      * Always append the computed columns (id, days_remaining,
        deadline_status, status_name, exp_date_is_na) at the end so
        downstream consumers still get them.

    Args:
        path: Destination file path. Must end with .xlsx.
              Parent directory must exist.
        cases: Optional pre-fetched list of case dicts to export.
               If None, cases are fetched from the database for ``scope``.
        scope: Workspace whose columns drive the export header layout.
               When None (default) the active workspace is used.

    Returns:
        int: Number of cases exported.

    Raises:
        ValueError: If no cases to export. In RPC/client mode this is
            transported as ``UserVisibleValueError``, which still behaves like
            ``ValueError`` to the UI while remaining on the server's safe
            exception path.
        OSError: If the file cannot be written (permissions, disk full, etc.).
        Exception: Any pandas/openpyxl error during writing.
    """
    path = Path(path)

    # Read the data layer lazily at call time. In client mode the real
    # excel_exporter module now stays local so the chosen save-path is
    # written on the CLIENT machine, while these lookups still resolve
    # through the RPC-installed cases_db / column_meta_db proxies.
    #
    # Known limitation: this assumes proxy installation is complete by
    # the time export_cases() is invoked. That is true in today's
    # bootstrap order. If a future refactor introduces delayed / async
    # proxy install, this path must be revisited; a local export
    # running against the real uninitialized data layer in client mode
    # would be incorrect.
    if cases is None:
        from modules import cases_db as _cases_db
        cases = _cases_db.get_all_with_status(scope=scope)

    if not cases:
        raise UserVisibleValueError(
            'No cases to export — the database is empty.'
        )

    # F-015 fix: build the export column list from column_meta for
    # the target scope, then append the system-computed columns.
    export_columns: list[tuple[str, str]] = [('id', 'ID')]
    try:
        from modules import column_meta_db as _column_meta_db
        meta_rows = _column_meta_db.get_all(scope)
    except Exception:
        meta_rows = []
        logger.debug('Could not load dynamic columns for export — using legacy defaults')

    if meta_rows:
        # EXP-01 FIX (2026-04-17): sort by display_order / sort_order so
        # the exported file matches what the user sees on screen. The
        # column_meta_db rows carry an explicit ordering column (v17+);
        # without applying it here, ``get_all`` returned rows in the
        # SQLite insertion order which only coincidentally matched the
        # UI on fresh installs. Users who reordered columns in Settings
        # then exported a file whose column layout differed from the
        # table they were looking at. Defensive: accept either key name
        # and default to 0 for rows that pre-date the column.
        def _order_key(col: dict) -> tuple[int, int]:
            _ord = col.get('display_order')
            if _ord is None:
                _ord = col.get('sort_order', 0)
            try:
                _ord_int = int(_ord) if _ord is not None else 0
            except (TypeError, ValueError):
                _ord_int = 0
            _id = col.get('id', 0)
            try:
                _id_int = int(_id) if _id is not None else 0
            except (TypeError, ValueError):
                _id_int = 0
            return (_ord_int, _id_int)
        try:
            meta_rows_sorted = sorted(meta_rows, key=_order_key)
        except Exception as _sort_exc:
            logger.debug(
                'excel_exporter: column sort failed (%s) — '
                'falling back to insertion order.', _sort_exc,
            )
            meta_rows_sorted = meta_rows
        for col in meta_rows_sorted:
            col_name = col['column_name']
            display = col.get('display_name') or col_name
            export_columns.append((col_name, display))
    else:
        # Legacy fallback: only used when column_meta_db is unavailable
        # (e.g. very early init or tests). Mirrors the historical layout.
        export_columns.extend([
            ('continent',               'CONTINENT'),
            ('country',                 'COUNTRIES OF REGISTRARY'),
            ('registration_office',     'Registration office'),
            ('mark_text',               'Mark text'),
            ('classes',                 'Classes'),
            ('no_of_tm_reg_per_class',  'NO. OF TM REG. PER CLASS'),
            ('app_no',                  'App. no.'),
            ('transaction_type',        'Type'),
            ('app_date',                'App. date'),
            ('reg_date',                'Reg. date'),
            ('reg_no',                  'Reg. no.'),
            ('exp_date',                'Exp. date'),
            ('owner_name',              'Owner Name'),
            ('comments_observations',   'Comments/Observations'),
            ('logo',                    'Logo'),
            ('receipts_certificates',   'Receipts/Certificates'),
            ('ip_office_extract',       'IP Office Extract'),
        ])

    # System-computed columns appended at the end so every export sheet
    # carries the deadline summary regardless of workspace.
    _existing = {field for field, _ in export_columns}
    for field, header in (
        ('exp_date_is_na',  'Exp. Date N/A'),
        ('days_remaining',  'Days Remaining'),
        ('deadline_status', 'Deadline Status'),
        ('status_name',     'Status'),
    ):
        if field not in _existing:
            export_columns.append((field, header))

    # Build rows for DataFrame
    rows: list[dict] = []
    for case in cases:
        row: dict = {}
        for field, header in export_columns:
            value = case.get(field)
            # Convert DeadlineStatus enum to string for readability
            if field == 'deadline_status' and value is not None:
                row[header] = value.value if hasattr(value, 'value') else str(value)
            # Convert deadline_is_na from 0/1 to Yes/No for readability
            elif field == 'exp_date_is_na':
                row[header] = 'Yes' if value else 'No'
            else:
                row[header] = _sanitize_cell(value)
        rows.append(row)

    # Create DataFrame with ordered columns
    headers = [header for _, header in export_columns]
    df = pd.DataFrame(rows, columns=headers)

    # Write to a sibling temp file first, then atomically replace the
    # target. This preserves the existing workbook if the write fails
    # mid-export and mirrors the project's other file-output paths.
    tmp_fd: int | None = None
    tmp_path: Path | None = None
    try:
        tmp_fd, tmp_name = tempfile.mkstemp(
            prefix=f'.{path.stem}.tmp.',
            suffix=path.suffix,
            dir=str(path.parent),
        )
        os.close(tmp_fd)
        tmp_fd = None
        tmp_path = Path(tmp_name)

        try:
            _write_excel_workbook(df, headers, tmp_path)
        except PermissionError as exc:
            raise _raise_export_permission_error(
                path, exc, during_replace=False,
            ) from exc

        try:
            _replace_export_file(tmp_path, path)
        except PermissionError as exc:
            raise _raise_export_permission_error(
                path, exc, during_replace=True,
            ) from exc
    finally:
        if tmp_fd is not None:
            try:
                os.close(tmp_fd)
            except OSError:
                pass
        if tmp_path is not None and tmp_path.exists():
            try:
                tmp_path.unlink()
            except Exception as cleanup_exc:
                logger.debug(
                    'export_cases: tmp cleanup skipped for %s: %s',
                    tmp_path, cleanup_exc,
                )

    logger.info('export_cases: exported %d cases to %s', len(cases), path)
    return len(cases)
