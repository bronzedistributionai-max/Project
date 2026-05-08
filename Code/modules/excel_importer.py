"""
modules/excel_importer.py
═════════════════════════════════════════════════════════════════════════════
Single responsibility:
    Read an Excel file and convert rows into list[dict] based on column mapping.
    Read only — no processing, no value validation, no DB writing.

External dependencies only:
    pandas   — read Excel file
    openpyxl — pandas engine for .xlsx (implicit)
    logging  — event logging
    pathlib  — file path handling
    math     — isnan for NaN detection
    datetime — datetime → ISO string conversion

Does not import any project file — fully independent.

Public functions:
    get_headers(path) -> list[str]
    read_file(path, column_mapping) -> list[dict]

Internal functions:
    _clean_header(raw) -> str | None
    _clean_value(value) -> any
═════════════════════════════════════════════════════════════════════════════
"""

from __future__ import annotations

import logging
import math
from datetime import datetime
from pathlib import Path

import pandas as pd

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────────────────
# CLI-10 FIX (2026-04-17): lightweight row-count probe.
#
# A compressed .xlsx at 50 MB on disk can expand to >1 GB in pandas RAM
# (repetitive shared-strings, wide sheets). Checking len(df) AFTER
# pd.read_excel is too late — the OOM already happened, and in server
# mode that kills every RPC client at once. We probe via openpyxl's
# read_only mode which only parses metadata, BEFORE the heavy load.
# ─────────────────────────────────────────────────────────────────────────
def _count_rows_lightweight(path: Path, sheet_name) -> int | None:
    """Return estimated max_row from xlsx metadata (no full load).

    Returns None if openpyxl is unavailable or fails. Over-counts on
    crafted sheets with sparse trailing rows — acceptable; we prefer
    over-reject to under-allow.
    """
    try:
        from openpyxl import load_workbook as _load_wb_readonly
    except Exception:  # pragma: no cover — openpyxl is a hard dep of pandas[xlsx]
        return None
    try:
        with open(path, 'rb') as _fh:
            wb = _load_wb_readonly(_fh, read_only=True, data_only=True)
            try:
                if isinstance(sheet_name, str):
                    ws = wb[sheet_name]
                else:
                    ws = wb.worksheets[sheet_name]
                return int(ws.max_row or 0)
            finally:
                wb.close()
    except Exception as exc:
        logger.debug('CLI-10: _count_rows_lightweight failed: %s', exc)
        return None


# Peak-memory budget for an import read. 500 MB is generous enough
# for legitimate large files (200k rows × 30 cols ≈ 200 MB), but
# refuses xlsx-bomb shapes that would OOM the process.
_IMPORT_PEAK_MEMORY_MB_BUDGET = 500

# Average bytes per cell in pandas after read_excel. Measured on typical
# text-heavy legal data; intentionally conservative to bias refusal.
_BYTES_PER_CELL_ESTIMATE = 1024  # 1 KB/cell

# ──────────────────────────────────────────────────────────────────────────────
# Internal helper functions
# ──────────────────────────────────────────────────────────────────────────────


def _clean_header(raw) -> str | None:
    """Cleans a single column name from an Excel file.

    Strips leading and trailing whitespace, converts newlines to spaces,
    and converts the result to str. Returns None if empty after cleaning.

    Args:
        raw: The raw value of the column name (any type).

    Returns:
        str: The cleaned column name, or None if empty or None.

    Examples:
        _clean_header('  Name  ')   → 'Name'
        _clean_header('Due\\nDate') → 'Due Date'
        _clean_header(None)         → None
        _clean_header('   ')        → None
        _clean_header(123)          → '123'
    """
    if raw is None:
        return None
    cleaned = str(raw).strip().replace('\n', ' ').replace('\r', '')
    return cleaned if cleaned else None


def _clean_value(
    value,
    *,
    formula_cells_out: list | None = None,
    _row_idx: int | None = None,
    _column: str | None = None,
):
    """Cleans a single cell value and converts incompatible pandas types.

    Conversions applied in order:
        1. None → None
        2. float NaN / pd.NaT / any isna → None
        3. pd.Timestamp or datetime → ISO string 'YYYY-MM-DD'
        4. whole float (12345.0) → int (12345)
        5. any other type → as-is

    Args:
        value: The raw value from an Excel cell as returned by pandas.
        formula_cells_out: F-37 fix (2026-04-19). Optional list — if
            provided, every formula cell scrubbed by step 5 is appended
            as a dict ``{'row_index', 'column', 'sample'}``. Lets the
            caller surface "we dropped N cells with formulas" to the UI
            so users notice silent data loss instead of seeing only an
            obscure log warning. Default ``None`` preserves the legacy
            silent behaviour for callers that don't opt in.
        _row_idx, _column: Context for the formula_cells_out entries.
            Underscore-prefixed because they are diagnostic context, not
            value-transformation inputs.

    Returns:
        The converted value:
        - None if empty.
        - str in ISO format if a date.
        - int if a whole float (e.g. 12345.0).
        - The original value for any other type.

    Examples:
        _clean_value(None)                      → None
        _clean_value(float('nan'))              → None
        _clean_value(pd.Timestamp('2026-04-26'))→ '2026-04-26'
        _clean_value(datetime(2026, 4, 26))     → '2026-04-26'
        _clean_value(12345.0)                   → 12345
        _clean_value(1500.50)                   → 1500.50
        _clean_value('hello')                   → 'hello'
        _clean_value(True)                      → True
    """
    # ── 1. Direct None ────────────────────────────────────────────────────────
    if value is None:
        return None

    # ── 2. float NaN / Inf ──────────────────────────────────────────────────
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return None

    # ── 2b. pandas NA / NaT / any other empty value ───────────────────────────
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        # Some types (e.g. list or bytes) do not support pd.isna → ignore
        pass

    # ── 3. Timestamp / datetime → ISO string ─────────────────────────────────
    if isinstance(value, pd.Timestamp):
        return value.strftime('%Y-%m-%d')
    if isinstance(value, datetime):
        return value.strftime('%Y-%m-%d')

    # ── 4. whole float → int ─────────────────────────────────────────────────
    # NaN was already handled in step 2 — no need to re-check here
    if isinstance(value, float):
        if value == int(value):
            return int(value)

    # ── 5. empty / whitespace-only string → None ──────────────────────────────
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return None
        # ─────────────────────────────────────────────────────────────────
        # TODO(F-37b — cached formula values, deferred):
        # The current F-37 fix detects formulas only when pandas hands
        # back the formula text as a string (e.g. ``"=TODAY()"``). When
        # Excel saves a workbook, it can also cache the LAST EVALUATED
        # VALUE alongside the formula. pandas + openpyxl by default
        # returns the cached value (a number or NaN) rather than the
        # formula text — those rows are accepted as legitimate data
        # with NO indication to the user that the underlying cell was
        # a formula.
        #
        # Risk: silent SEMANTIC corruption — the imported value may be
        # stale (cached from a prior recalculation) or may have been
        # ``=#REF!`` / ``=#NAME?`` rendered as NaN. The user sees clean
        # data; the formula provenance is lost.
        #
        # Future fix (F-37b, medium severity, deferred to a separate
        # PR — would push past the audit hard-PR limit if combined with
        # F-37):
        #   * Open the workbook through openpyxl directly with
        #     ``data_only=False`` AND ``data_only=True`` to compare
        #     evaluated-vs-formula cells.
        #   * Surface a warning per cell where the value originated from
        #     a formula, even if the value itself was numeric.
        #   * Document the limitation in the import-window UI for users
        #     who knowingly rely on cached values.
        #
        # See PLANS_v2.md / AUDIT_FIXES_LOG.md for the deferral record.
        # ─────────────────────────────────────────────────────────────────
        # Batch 08 / Snake.md 7.10: pandas' openpyxl backend does NOT
        # currently set ``data_only=True`` on the workbook, so a cell
        # containing an unresolved formula reaches this function as
        # the literal string ``"=TODAY()"``. Storing that as-is means
        # a later round-trip through ``excel_exporter`` would output
        # the formula — which the sanitiser catches — but we can
        # also surface the problem early by refusing the value here.
        # A future streaming migration (Snake.md 7.9) should open
        # the workbook via ``openpyxl.load_workbook(read_only=True,
        # data_only=True)`` so Excel's last-cached value arrives in
        # place of the formula string.
        if stripped.startswith('=') and len(stripped) > 1:
            # Raw formula leak — treat as None so downstream code
            # doesn't persist the formula text.
            #
            # IMP-01 FIX (2026-04-17): log the formula body (truncated)
            # so operators investigating "why did my import drop X
            # cells?" can see the exact formulas that were scrubbed.
            # F-37 FIX (2026-04-19): also append to ``formula_cells_out``
            # if the caller opted in. The log warning alone never reaches
            # the UI in production (logs are usually invisible); the list
            # lets the import dialog surface a non-blocking warning so
            # users notice the silent data loss BEFORE committing.
            logger.warning(
                "excel_importer: cell contained an unevaluated formula "
                "(%s…) — replacing with empty. Open the source file in "
                "Excel, convert the formula to its computed value "
                "(Copy → Paste Values), and re-import to preserve the "
                "data.", stripped[:80],
            )
            if formula_cells_out is not None:
                formula_cells_out.append({
                    'row_index': _row_idx,
                    'column': _column,
                    'sample': stripped[:80],
                })
            return None
        return stripped

    # ── 6. numpy scalars (int64 / float64 / bool_ / etc.) → Python primitives ─
    # pandas.read_excel yields numpy scalars for numeric columns. These pass
    # the Python-int / Python-float isinstance checks above (numpy scalar
    # types do NOT inherit from Python's built-in numeric types), so they
    # reach the caller untouched and blow up at the RPC serialisation
    # boundary with ``TypeError: Cannot encode object of type int64``
    # (rpc.log correlation 33b06c3ac332 on 2026-04-23). Convert at source
    # via ``.item()`` — numpy's native escape hatch to the Python equivalent
    # — and recurse so a numpy whole-float still becomes an ``int`` via
    # step 4 above.
    if hasattr(value, 'item') and hasattr(value, 'dtype'):
        return _clean_value(
            value.item(),
            formula_cells_out=formula_cells_out,
            _row_idx=_row_idx,
            _column=_column,
        )

    # ── 7. any other type → as-is ─────────────────────────────────────────────
    return value


# ──────────────────────────────────────────────────────────────────────────────
# Public functions
# ──────────────────────────────────────────────────────────────────────────────


def _check_file_size(path: Path, max_mb: int | None) -> None:
    """Raise ValueError if the file exceeds max_mb megabytes.

    No-op when max_mb is None (size check disabled).
    """
    if max_mb is not None:
        size_mb = path.stat().st_size / (1024 * 1024)
        if size_mb > max_mb:
            raise ValueError(
                f'File too large ({size_mb:.1f} MB). Maximum allowed: {max_mb} MB.'
            )


def _detect_header_row(
    path: Path, sheet_name: str | int, *, scan_rows: int = 10
) -> int:
    """Detect which row in the sheet contains the actual column headers.

    Some Excel files have a merged title row (e.g. "SPAIN") above the real
    headers (S.No, Brand, ...). Reading row 0 as the header in those files
    yields only one column. This helper scans the first `scan_rows` rows
    and returns the index of the row with the most non-empty text cells —
    that row is then used as the header.

    Returns 0 if no better candidate is found.
    """
    # CLI-09 FIX (2026-04-17): route through an explicit file-handle so
    # openpyxl cannot keep an OS handle open on the source .xlsx after
    # pandas finishes. Without this, Windows users could not rename or
    # delete the file they just imported until the process exited.
    try:
        with open(path, 'rb') as _fh:
            preview = pd.read_excel(
                _fh, engine='openpyxl', sheet_name=sheet_name,
                header=None, nrows=scan_rows,
            )
    except Exception:
        return 0

    best_row = 0
    best_score = -1
    for i in range(len(preview)):
        row = preview.iloc[i]
        score = 0
        for val in row:
            if val is None:
                continue
            try:
                if pd.isna(val):
                    continue
            except (TypeError, ValueError):
                pass
            if str(val).strip():
                score += 1
        if score > best_score:
            best_score = score
            best_row = i
    return best_row


def get_sheet_names(path: str | Path, *, max_mb: int | None = None) -> list[str]:
    """Return the list of sheet names in an Excel workbook.

    Used by the import UI to let the user pick which sheet(s) to import
    when a workbook contains more than one sheet.

    Raises:
        FileNotFoundError: If the file does not exist.
        ValueError: If the file is too large, .xls, corrupt, or unreadable.
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f'File not found: {path}')
    _check_file_size(path, max_mb)
    if path.suffix.lower() == '.xls':
        raise ValueError(
            'Unsupported file format (.xls). '
            'Please save the file as .xlsx (Excel 2007 or newer) and try again.'
        )
    # CLI-09 FIX (2026-04-17): open via file-handle so openpyxl releases
    # the OS lock even on an exception. The explicit xl.close() in the
    # happy path already worked, but errors left the underlying zip
    # reader holding the file.
    try:
        with open(path, 'rb') as _fh:
            xl = pd.ExcelFile(_fh, engine='openpyxl')
            try:
                names = list(xl.sheet_names)
            finally:
                xl.close()
    except Exception as exc:
        raise ValueError(
            f'Failed to read sheet names — make sure it is a valid Excel file (.xlsx): {exc}'
        ) from exc
    if not names:
        raise ValueError('The file contains no sheets.')
    logger.info('get_sheet_names: %d sheet(s) in %s', len(names), path.name)
    return names


def get_headers(
    path: str | Path,
    *,
    sheet_name: str | int = 0,
    max_mb: int | None = None,
) -> list[str]:
    """Reads the first row of an Excel file and returns cleaned column names.

    Uses nrows=0 to read headers only without loading any data — fast and efficient.
    Cleans each column name (strip whitespace, convert newlines, convert to str).
    Ignores columns that are empty or become empty after cleaning.

    Used by import_window.py in the first step after selecting the file,
    before the user decides on column mapping.

    Args:
        path (str | Path): Path to the Excel file (.xlsx).
        max_mb: Optional file size limit in megabytes. When provided,
                raises ValueError if the file exceeds this size.

    Returns:
        list[str]: List of cleaned column names, without empty columns.

    Raises:
        FileNotFoundError: If the file does not exist at the specified path.
        ValueError: If the file exceeds max_mb, is corrupt, not a valid Excel
                    file, or contains no columns (completely empty file).

    Examples:
        >>> get_headers('cases.xlsx')
        ['Trademark Name', 'CASE No.', 'Due Date', 'Country/Region']

        >>> get_headers('bad.pdf')
        # → ValueError: Failed to read file ...

        >>> get_headers('missing.xlsx')
        # → FileNotFoundError: File not found: missing.xlsx
    """
    path = Path(path)

    # ── 1. Check file exists and size ──────────────────────────────────────────
    if not path.exists():
        raise FileNotFoundError(f'File not found: {path}')
    _check_file_size(path, max_mb)

    # ── 2. Read first row only (nrows=0 → headers only, no data) ─────────────
    if path.suffix.lower() == '.xls':
        raise ValueError(
            'Unsupported file format (.xls). '
            'Please save the file as .xlsx (Excel 2007 or newer) and try again.'
        )
    header_row = _detect_header_row(path, sheet_name)
    # CLI-09 FIX (2026-04-17): route through file-handle to release FD on
    # exception — matches the pattern in read_file() (F-09).
    try:
        with open(path, 'rb') as _fh:
            df = pd.read_excel(
                _fh, engine='openpyxl', nrows=0,
                sheet_name=sheet_name, header=header_row,
            )
    except Exception as exc:
        raise ValueError(
            f'Failed to read file — make sure it is a valid Excel file (.xlsx): {exc}'
        ) from exc

    # ── 3. Clean headers and filter empty ones ────────────────────────────────
    headers: list[str] = []
    removed_count = 0
    for col in df.columns:
        cleaned = _clean_header(col)
        if cleaned:
            headers.append(cleaned)
        else:
            removed_count += 1
    if removed_count:
        logger.debug('get_headers: removed %d unnamed/empty columns from: %s', removed_count, path.name)

    # ── 4. File with no columns ───────────────────────────────────────────────
    if not headers:
        raise ValueError(
            'The file contains no columns — make sure the first row contains column names'
        )

    logger.info('get_headers: read %d columns from: %s', len(headers), path.name)
    return headers


def read_file(
    path: str | Path,
    column_mapping: dict[str, str] | None = None,
    *,
    sheet_name: str | int = 0,
    max_mb: int | None = None,
    formula_cells_out: list | None = None,
) -> list[dict]:
    """Reads an Excel file and returns rows as a list of dicts.

    Two modes:
        1. With column_mapping (dict): Applies mapping to convert Excel column
           names to app field names. Columns not in mapping are ignored.
        2. Without column_mapping (None): Reads ALL columns using sanitized
           header names as dict keys. Used for direct/dynamic import.

    Value conversions (via _clean_value):
        - NaN / NaT / None -> None
        - pd.Timestamp / datetime -> '2026-04-26' (ISO string)
        - whole float (12345.0) -> int (12345)
        - any other type -> as-is

    Args:
        path: Path to the Excel file (.xlsx).
        column_mapping: Optional column mapping.
            Keys: Excel column names (after cleaning).
            Values: App field names.
            When None, all columns are read with cleaned header names as keys.
        max_mb: Optional file size limit in megabytes.

    Returns:
        list[dict]: List of dicts, each representing one row.
            Empty list [] if no data or all rows are empty.

    Raises:
        FileNotFoundError: If the file does not exist.
        ValueError: If the file exceeds max_mb, is corrupt, or no columns found.
    """
    path = Path(path)

    # ── 1. Check file exists and size ──────────────────────────────────────────
    if not path.exists():
        raise FileNotFoundError(f'File not found: {path}')
    _check_file_size(path, max_mb)

    # ── 2. Read headers ─────────────────────────────────────────────────────────
    header_row = _detect_header_row(path, sheet_name)
    try:
        df_empty = pd.read_excel(
            path, engine='openpyxl', nrows=0,
            sheet_name=sheet_name, header=header_row,
        )
    except Exception as exc:
        raise ValueError(
            f'Failed to read file — make sure it is a valid Excel file (.xlsx): {exc}'
        ) from exc

    raw_columns = list(df_empty.columns)

    # Map cleaned names to raw names
    clean_to_raw: dict[str, str] = {}
    for raw in raw_columns:
        cleaned = _clean_header(raw)
        if cleaned:
            clean_to_raw[cleaned] = raw

    # ── 3. Determine mode and build extraction map ─────────────────────────────
    if column_mapping is None:
        # Direct mode: read all columns, use cleaned header names as keys
        cols_to_load = list(clean_to_raw.values())
        col_to_field: dict = {}
        for cleaned_name, raw_col in clean_to_raw.items():
            col_to_field[raw_col] = cleaned_name

        if not cols_to_load:
            raise ValueError('The file contains no usable columns')

        logger.info('read_file: direct mode — reading all %d columns', len(cols_to_load))

    else:
        # Mapping mode (legacy)
        if not column_mapping:
            raise ValueError(
                'column_mapping is empty — at least one column must be mapped'
            )

        # Reject duplicate target fields — two Excel columns cannot map to
        # the same app field (the second would silently overwrite the first).
        targets = list(column_mapping.values())
        seen: set[str] = set()
        dups: set[str] = set()
        for t in targets:
            if t in seen:
                dups.add(t)
            else:
                seen.add(t)
        if dups:
            raise ValueError(
                f'Duplicate target fields in column_mapping: {sorted(dups)}'
            )

        cols_to_load = []
        for mapped_col in column_mapping.keys():
            if mapped_col in clean_to_raw:
                cols_to_load.append(clean_to_raw[mapped_col])

        if not cols_to_load:
            raise ValueError(
                f'No column in the file matches the specified mapping. '
                f'Mapping columns: {list(column_mapping.keys())}'
            )

        # Build extraction map
        clean_columns: dict = {}
        for raw_col in cols_to_load:
            cleaned = _clean_header(raw_col)
            if cleaned:
                clean_columns[raw_col] = cleaned

        col_to_field = {}
        mapped_pairs: list[str] = []
        missing_cols: list[str] = []

        for excel_col, app_field in column_mapping.items():
            found = False
            for original_label, cleaned_name in clean_columns.items():
                if cleaned_name == excel_col:
                    col_to_field[original_label] = app_field
                    mapped_pairs.append(f"'{excel_col}' -> '{app_field}'")
                    found = True
                    break
            if not found:
                missing_cols.append(excel_col)

        if missing_cols:
            logger.warning(
                'read_file: columns in mapping not found in file: %s '
                '(will be ignored)', missing_cols,
            )

        if not col_to_field:
            available = list(clean_columns.values())
            requested = list(column_mapping.keys())
            raise ValueError(
                f'No column in the file matches the specified mapping. '
                f'File columns: {available}. Mapping columns: {requested}'
            )

        logger.info('read_file: column mapping: [%s]', ', '.join(mapped_pairs))

    # ── 4. Read file and convert rows ────────────────────────────────────────
    rows: list[dict] = []
    skipped_empty = 0

    # ─────────────────────────────────────────────────────────────────────
    # CLI-10 FIX (2026-04-17): probe row count BEFORE pd.read_excel so
    # a compressed xlsx-bomb cannot expand to gigabytes in RAM and OOM
    # the process. _check_file_size only bounds on-disk bytes; .xlsx is
    # a zip file and compression ratio can exceed 20:1 for repetitive
    # text. We use openpyxl read_only metadata probe which is O(1) work.
    # ─────────────────────────────────────────────────────────────────────
    try:
        from modules import settings_db
        max_rows = int(settings_db.get_int('IMPORT_MAX_ROWS', default=200_000))
    except Exception:
        max_rows = 200_000

    estimated_rows = _count_rows_lightweight(path, sheet_name)
    if estimated_rows is not None:
        if max_rows > 0 and estimated_rows > max_rows:
            raise ValueError(
                f'File has approximately {estimated_rows:,} rows '
                f'(maximum allowed: {max_rows:,}). Please split the file '
                f'or raise the IMPORT_MAX_ROWS setting.'
            )
        # Memory-budget estimate (rows × cols × bytes_per_cell).
        num_cols = len(cols_to_load) if cols_to_load else max(1, len(raw_columns))
        estimated_cells = estimated_rows * num_cols
        estimated_mb = (estimated_cells * _BYTES_PER_CELL_ESTIMATE) / (1024 * 1024)
        if estimated_mb > _IMPORT_PEAK_MEMORY_MB_BUDGET:
            raise ValueError(
                f'File would require approximately {estimated_mb:.0f} MB '
                f'of RAM to load ({estimated_cells:,} cells across '
                f'{estimated_rows:,} rows × {num_cols} columns). '
                f'Refusing to load — server OOM protection. '
                f'Please split the file into smaller chunks.'
            )

    # F-09: open via a file handle so openpyxl cannot keep an OS handle on
    # the source after pandas finishes — otherwise the user cannot move or
    # delete the original file on Windows until the process exits.
    try:
        with open(path, 'rb') as _fh:
            df = pd.read_excel(
                _fh, engine='openpyxl', usecols=cols_to_load,
                sheet_name=sheet_name, header=header_row,
            )
    except MemoryError as exc:
        # CLI-10 defense in depth: even if the pre-check missed (openpyxl
        # metadata was wrong or unavailable), catch the OOM cleanly.
        raise ValueError(
            f'File too large to load into memory: {exc}. '
            f'Split into smaller chunks.'
        ) from exc
    except Exception as exc:
        raise ValueError(
            f'Failed to read file data — make sure it is a valid Excel file (.xlsx): {exc}'
        ) from exc

    # Row count guard — defensive final check AFTER load (in case the
    # pre-load probe above missed the sheet).
    if max_rows > 0 and len(df) > max_rows:
        raise ValueError(
            f'File has {len(df)} rows; maximum allowed is {max_rows}.'
        )

    df.dropna(how='all', inplace=True)
    df.reset_index(drop=True, inplace=True)

    for idx in range(len(df)):
        record: dict = {}
        for original_label, field_name in col_to_field.items():
            raw_value = df.at[idx, original_label]
            # F-37 fix (2026-04-19): forward the optional formula sink so
            # the caller (e.g. import_window) can surface a non-blocking
            # warning when formula cells are silently scrubbed.
            record[field_name] = _clean_value(
                raw_value,
                formula_cells_out=formula_cells_out,
                _row_idx=idx,
                _column=field_name,
            )

        if all(v is None for v in record.values()):
            skipped_empty += 1
            continue
        rows.append(record)

    del df  # free memory

    if skipped_empty:
        logger.info('read_file: skipped %d empty rows', skipped_empty)

    # F-37: emit a single aggregate warning if any formulas were scrubbed.
    # The per-cell warnings inside _clean_value remain (they help operators
    # diagnose individual cells); this aggregate gives a one-line summary
    # in the log alongside the row count.
    if formula_cells_out:
        logger.warning(
            'read_file: scrubbed %d formula cell(s) — caller should surface '
            'this to the UI so users notice the silent data loss.',
            len(formula_cells_out),
        )

    logger.info('read_file: read %d rows from: %s', len(rows), path.name)
    return rows