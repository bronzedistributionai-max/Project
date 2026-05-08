"""
modules/import_validator.py
═════════════════════════════════════════════════════════════════════════════
Single responsibility:
    Validate import data, clean it, detect duplicates, split status/notes,
    and produce ImportReport — report only, no DB writing.

Receives list[dict] from excel_importer.read_file() and produces ImportReport.

Internal dependencies (read only):
    modules.status_db  — get_all() for matching status_types
    modules.cases_db   — get_all_keys() for duplicate detection
    utils.date_utils   — to_date() for parsing date fields
    utils.exceptions   — ImportValidationError (caught, not raised)

Does not write to DB. Does not read files. No UI. No event_bus.

Public interface elements:
    class WarningItem             — dataclass for fixable items
    class ImportReport            — dataclass that is exported
    def validate(rows) → ImportReport       — public function
    def apply_corrections(rows, corrections) → ImportReport  — apply corrections

Internal functions (prefixed with _):
    _clean_deadline(raw_value) → str
    _clean_country(raw_value) → str | None
    _split_status(raw_status_notes, status_types_list) → tuple
    _make_key(row) → tuple
    _process_date_field(row, field_name, row_index, warnings, fixable_items) → None
═════════════════════════════════════════════════════════════════════════════
"""

from __future__ import annotations

import logging
import copy
from dataclasses import dataclass, field

import modules.cases_db as cases_db
import modules.status_db as status_db
from utils.date_utils import clean_deadline as _clean_deadline, to_date
from utils.exceptions import ImportValidationError

logger = logging.getLogger(__name__)

# ──────────────────────────────────────────────────────────────────────────────
# Report data structures
# ──────────────────────────────────────────────────────────────────────────────

@dataclass
class WarningItem:
    """A fixable warning item — represents a value that failed parsing in a given row.

    Used in the issue inspector (fixable mode) to display the original value
    and receive the corrected value from the user.
    """

    row_index: int
    """Row index in the rows list (zero-based)."""

    field_name: str
    """Field name (e.g. 'exp_date', 'app_date', 'reg_date')."""

    original_value: str
    """Original value from Excel as-is — before any cleaning."""

    reason: str
    """Reason for failure — for display in the correction window."""

    display_row_num: int
    """Row number for display (1-based) — row_index + 1."""

    case_trademark: str
    """Trademark name — to identify rows in the correction window."""


@dataclass
class ImportReport:
    """Result of import data validation — passed to import_writer.

    Fields:
        new:           New cases ready for writing.
        duplicate:     Duplicate cases (against DB or within file).
        invalid:       Corrupt rows that cannot be imported.
        new_statuses:  Status names that did not match status_types — for display only.
        warnings:      Non-blocking text warnings.
        fixable_items: Fixable items — displayed in the issue inspector.
                       Each WarningItem represents a date field that failed parsing.
        essential_mapping_snapshot:
                       Frozen {role: column_name} captured at validation time.
                       import_writer.write() uses this snapshot instead of
                       re-reading column_meta_db so a metadata change between
                       analyze and write cannot redirect rows into a different
                       column. None for legacy callers / tests.
        cache_generation_at_capture:
                       column_meta_db._cache_generation at the moment the
                       snapshot was taken. import_writer compares this against
                       the current generation; a mismatch aborts the write
                       with a clear error instead of silently using stale data.
    """

    new: list[dict] = field(default_factory=list)
    duplicate: list[dict] = field(default_factory=list)
    invalid: list[dict] = field(default_factory=list)
    new_statuses: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    fixable_items: list['WarningItem'] = field(default_factory=list)
    """Fixable items — date fields that failed parsing. Displayed in the issue inspector."""
    essential_mapping_snapshot: dict[str, str] | None = None
    cache_generation_at_capture: int | None = None


# ──────────────────────────────────────────────────────────────────────────────
# Internal constants
# ──────────────────────────────────────────────────────────────────────────────


# Fallback date fields — used only when column_meta_db is unavailable
_FALLBACK_DATE_FIELDS = frozenset({'exp_date', 'app_date', 'reg_date'})


def _get_date_fields(scope: str | None = None) -> frozenset[str]:
    """Get date fields from column_meta for ``scope`` (single source of truth).

    Falls back to hardcoded names only when column_meta_db is unavailable.
    F-005: ``scope`` is now plumbed through so cross-workspace imports
    detect date columns from the TARGET workspace, not the active one.
    """
    try:
        from modules import column_meta_db
        metas = column_meta_db.get_all(scope)
        return frozenset(
            m['column_name'] for m in metas if m.get('column_type') == 'date'
        )
    except Exception:
        return _FALLBACK_DATE_FIELDS


def _get_simple_text_fields(all_fields: set[str], scope: str | None = None) -> set[str]:
    """All fields that are not date fields and not special.

    F-021 (2026-04-28): also exclude internal markers prefixed with '_'
    (e.g. ``_row_num``, ``_raw_status``, ``_resolution``). Pre-fix the
    text-cleaning loop converted ``_row_num`` (int) to its str form,
    which then propagated as the wrong type into WarningItem.display_row_num
    and broke equality / formatting expectations downstream.
    """
    date_fields = _get_date_fields(scope)
    special = {'country', 'status_id', 'exp_date_is_na'} | date_fields
    internal = {f for f in all_fields if f.startswith('_')}
    return (all_fields - special) - internal


def _get_essential_col(role: str, scope: str | None = None) -> str:
    """Return the DB column name for an essential role, with guaranteed fallback.

    Uses column_meta_db.get_column_for_role_safe() which centralizes all
    fallback defaults in ESSENTIAL_ROLE_DEFAULTS — single source of truth.
    F-005: ``scope`` resolves the column from the requested workspace
    instead of always falling through to the active scope.
    """
    from modules.column_meta_db import get_column_for_role_safe
    return get_column_for_role_safe(role, scope)


# ──────────────────────────────────────────────────────────────────────────────
# Internal helper functions
# ──────────────────────────────────────────────────────────────────────────────

def _clean_country(raw_value) -> str | None:
    """Cleans the country field: strip + remove newlines + remove multiple spaces.

    Args:
        raw_value: The raw value (any type).

    Returns:
        Cleaned str, or None if the value is None or empty.

    Examples:
        _clean_country('United\\nStates')     → 'United States'
        _clean_country('United\\r\\nStates')  → 'United States'
        _clean_country('  UAE  ')             → 'UAE'
        _clean_country('United  \\n  States') → 'United States'
        _clean_country(None)                  → None
        _clean_country('')                    → None
    """
    if raw_value is None:
        return None
    cleaned = str(raw_value).strip().replace('\r', '').replace('\n', ' ')
    # Remove multiple spaces resulting from replace
    cleaned = ' '.join(cleaned.split())
    return cleaned if cleaned else None


def _normalize_line_endings(text: str) -> str:
    """Converts \\r\\n and \\r to \\n."""
    return text.replace('\r\n', '\n').replace('\r', '\n')


def _split_status(
    raw_status_notes,
    status_types_list: list[dict],
) -> tuple[int | None, str | None, str | None]:
    """Splits the status_notes field into status_id + notes.

    Algorithm:
    1. Extract the first line from the text.
    2. Compare it with status_types (case-insensitive).
    3. If matched:
        → (status_id, None, 'remaining_text_after_first_line')
    4. If not matched:
        → (None, 'first_line', 'remaining_text_after_first_line')
       The first line is returned as unmatched_name to be recorded in new_statuses.

    Args:
        raw_status_notes: The full text from Excel (may contain multiple lines).
        status_types_list: List of status_types from DB.
                           Each element is a dict with 'id' and 'name'.

    Returns:
        tuple: (status_id, unmatched_first_line_or_None, remaining_notes_or_None)
        - matched:    (int_id, None, str_or_None)
        - not matched: (None, str_first_line, str_remaining_or_None)
        - empty:      (None, None, None)
    """
    if not raw_status_notes:
        return (None, None, None)

    text = str(raw_status_notes).strip()
    if not text:
        return (None, None, None)

    # normalize line endings to ensure correct split
    text = _normalize_line_endings(text)
    lines = text.split('\n')
    first_line = lines[0].strip()
    rest_lines = [ln.strip() for ln in lines[1:] if ln.strip()]
    rest = '\n'.join(rest_lines) if rest_lines else None

    if not first_line:
        return (None, None, None)

    # Case-insensitive search in status_types
    first_line_lower = first_line.lower()
    for st in status_types_list:
        if str(st.get('name', '')).lower() == first_line_lower:
            # Match — first line = status, rest = notes
            return (st['id'], None, rest)

    # No match — first line as unmatched, rest (after first line) as notes
    return (None, first_line, rest)


def _make_key(
    row: dict,
    tm_col: str | None = None,
    app_col: str | None = None,
    country_col: str | None = None,
    row_index: int | None = None,
    scope: str | None = None,
    *,
    origin: str = 'incoming',
) -> tuple[str, str, str]:
    """Builds a duplicate comparison key: (trademark, app_no, country).

    Each value: converted to str → strip → lower.

    Rule: if ANY of the three essential values (trademark, app_no, country)
    is empty, this row is treated as **non-deduplicable** — the function
    returns a unique per-row sentinel so the row is never grouped with any
    other. Rationale: matching on partial keys produces false positives
    (e.g. two distinct trademarks with empty country are not duplicates).

    DB-side counterpart: ``idx_cases_unique`` is built with
    ``NULLIF(LOWER(TRIM(col)), '')`` so empty values become NULL, and
    SQLite treats each NULL as distinct in unique indexes. Validator
    behaviour and DB behaviour therefore stay in lock-step:
    a row with any empty essential field is unique to itself.

    Args:
        row: Row dict.
        tm_col / app_col / country_col: Pre-resolved column names.
        row_index: Used to build the per-row sentinel when one of the
            essentials is empty. If None, falls back to ``id(row)`` (only
            stable within a single validate() invocation).
        origin: F-30 fix (2026-04-19) — namespace the per-row sentinel by
            origin so a DB row id (``origin='existing'``) cannot collide
            with an incoming row index (``origin='incoming'``) when both
            happen to be the same integer AND both rows have any empty
            essential. Pre-fix: both produced ``('__unique__', '5', '')``
            → import classified the new row as a duplicate of an unrelated
            DB case → silent overwrite in update mode. Default
            ``'incoming'`` preserves the legacy semantic for callers that
            don't pass it (existing tests, ad-hoc usage).

    Returns:
        Either ``(tm, app, country)`` for fully-populated rows, or a
        ``('__unique__', '<origin>:<sentinel>', '')`` tuple guaranteed
        unique per (origin, row).
    """
    def _norm(val) -> str:
        if val is None:
            return ''
        return str(val).strip().lower()

    _tm = tm_col or _get_essential_col('trademark_name', scope)
    _app = app_col or _get_essential_col('app_no', scope)
    _country = country_col or _get_essential_col('country', scope)

    tm_v = _norm(row.get(_tm))
    app_v = _norm(row.get(_app))
    country_v = _norm(row.get(_country))

    # If any essential value is empty, the row is unique to itself —
    # never grouped with any other row regardless of the other two values.
    # G-4: keep the tuple shape consistent (always 3 elements) so callers
    # that rely on positional indexing or tuple-of-3 typing don't break.
    # F-30: prefix the sentinel with origin so existing/incoming sentinels
    # live in disjoint namespaces — see docstring above.
    if not tm_v or not app_v or not country_v:
        sentinel = row_index if row_index is not None else id(row)
        return ('__unique__', f'{origin}:{sentinel}', '')

    return (tm_v, app_v, country_v)


_COMPARE_SKIP_FIELDS = frozenset({
    'id', 'status_id', 'exp_date_is_na', 'days_remaining',
    'deadline_status', 'notified_until', 'status_notes',
    'created_at', 'updated_at', '_raw_status',
})


def _norm_cell(val) -> str:
    """Normalize a cell value for equality comparison."""
    if val is None:
        return ''
    s = str(val).strip()
    if not s:
        return ''
    return s.lower()


def _rows_equal(a: dict, b: dict) -> bool:
    """Return True if two rows are identical across all non-internal fields.

    Compares every field that exists in either row, except internal markers
    (prefixed with '_'), computed columns, and status/timestamp fields.
    Values are normalized via _norm_cell (str → strip → lower) so minor
    formatting differences are ignored.
    """
    keys = (set(a.keys()) | set(b.keys())) - _COMPARE_SKIP_FIELDS
    for k in keys:
        if k.startswith('_'):
            continue
        if _norm_cell(a.get(k)) != _norm_cell(b.get(k)):
            return False
    return True


def _process_date_field(
    row: dict,
    field_name: str,
    row_index: int,
    warnings: list[str],
    fixable_items: list[WarningItem],
    *,
    deadline_col: str | None = None,
    tm_col: str | None = None,
    scope: str | None = None,
) -> None:
    """Processes a single date field: clean prefixes (exp_date only) + to_date() + ISO string.

    Modifies row[field_name] directly (in-place).
    If the value is None or empty → row[field_name] = None (no behavioral change).
    If to_date() succeeds → row[field_name] = 'YYYY-MM-DD' (ISO string).
    If to_date() fails → warning in warnings + WarningItem in fixable_items
                         + row[field_name] = None.

    Args:
        row: Row dict — modified directly.
        field_name: Name of the date field ('exp_date', 'app_date', 'reg_date').
        row_index: Row number (0-based) — 1 is added for display.
        warnings: Warnings list — items appended when needed.
        fixable_items: WarningItem list — items appended on parse failure.
        deadline_col: Pre-resolved deadline column name (avoids repeated lookups).
        tm_col: Pre-resolved trademark column name (avoids repeated lookups).
    """
    raw = row.get(field_name)

    # Empty value → None and done
    if raw is None:
        return
    raw_str = str(raw).strip()
    if not raw_str:
        row[field_name] = None
        return

    # ⚠️ Save original value before any cleaning (for display in correction window)
    original_value = raw_str

    # Prefix cleaning specific to deadline only
    _deadline_col = deadline_col or _get_essential_col('deadline', scope)
    if field_name == _deadline_col:
        raw_str = _clean_deadline(raw_str)

    # F-021 (2026-04-28): read the pre-stamped ``_row_num`` for display
    # so warnings + fixable items survive a re-validation on a filtered
    # subset of rows. Falls back to ``row_index + 1`` for callers that
    # don't pre-stamp (legacy unit tests, ad-hoc usage).
    human_row = row.get('_row_num', row_index + 1)

    # Parsing via to_date()
    try:
        parsed = to_date(raw_str, row_index)
        # CLI-21 FIX (2026-04-17): surface the "interpreted as empty" case
        # so the user knows that values like 'TBD', 'pending', 'N/A' were
        # treated as no-date. Previously these silently became None and
        # the user had no way to distinguish between "I meant no date"
        # and "the validator couldn't parse my placeholder".
        if parsed is None:
            warnings.append(
                f'Row {human_row}: {field_name} value {original_value!r} '
                f'interpreted as empty (no date). If this was a real date '
                f'in a custom format, please correct it.'
            )
            row[field_name] = None
        else:
            row[field_name] = parsed.isoformat()
    except ImportValidationError as exc:
        # ── Text warning (as before — backward compatible) ──
        warnings.append(
            f'Row {human_row}: failed to parse {field_name} — {exc.reason}'
        )
        # ── Structured fixable item (new) ──
        fixable_items.append(WarningItem(
            row_index=row_index,
            field_name=field_name,
            original_value=original_value,
            reason=exc.reason,
            display_row_num=human_row,
            case_trademark=str(row.get(tm_col or _get_essential_col('trademark_name', scope), '—')),
        ))
        row[field_name] = None


# ──────────────────────────────────────────────────────────────────────────────
# Single public function
# ──────────────────────────────────────────────────────────────────────────────

def validate(
    rows: list[dict],
    *,
    extra_date_fields: frozenset[str] | None = None,
    scope: str | None = None,
) -> ImportReport:
    """Validates import data and produces a classified ImportReport.

    Stages in order:
    1. Fetch reference data from DB (status_types + existing cases).
    2. For each row:
       a. Validate the required field (trademark_name role column).
       b. Clean simple text fields (strip).
       c. Clean country role column (strip + normalize newlines).
       d. Process date fields (dynamically detected from column_meta).
       e. Determine exp_date_is_na (0 or 1).
       f. Resolve status_id.
       g. Warn if app_no role column is empty.
       h. Detect duplicates (against DB + within file).
       i. Classify: new / duplicate / invalid.
    3. Aggregate new_statuses (unique, sorted) and return ImportReport.

    Args:
        rows: list[dict] from excel_importer.read_file().
              Each dict contains DB column names (mapped via import_window).
              Values are raw (not yet cleaned) — cleaning happens here.
        extra_date_fields: Optional additional date field names detected at
              runtime (e.g. auto-detected date columns that haven't been
              committed to column_meta yet). Merged with the date fields
              from column_meta for validation.

    Returns:
        ImportReport: Fully classified report.
        Empty report if rows = [].
    """
    report = ImportReport()

    if not rows:
        logger.info('validate: rows list is empty — empty report')
        return report

    # ══════════════════════════════════════════════════════════════════
    # Stage 1: Cache essential column names + fetch reference data
    # ══════════════════════════════════════════════════════════════════

    # F-005: resolve every essential column against the TARGET scope
    # the import is going into, not the (possibly different) active
    # workspace. The validator now reads its own column metadata from
    # the same workspace it will later compare duplicates against.
    #
    # F-017 FIX (2026-04-22) — atomic (mapping, generation) capture
    # ───────────────────────────────────────────────────────────────
    # Pre-fix, the four essential columns were resolved via independent
    # ``_get_essential_col`` calls, each briefly holding ``_cache_lock``
    # and releasing it. The generation counter was then read in a
    # SEPARATE ``with _cmdb._cache_lock:`` block. A concurrent
    # ``_invalidate_cache`` (fired by ``set_essential_role`` on another
    # thread) could land between those reads and produce an internally
    # inconsistent snapshot — most commonly: old mapping values paired
    # with a NEW generation. The writer's equality guard
    # (``_current_gen != _snapshot_gen``) then PASSED because both
    # values were new, and the import silently wrote rows into the
    # wrong physical columns.
    #
    # ``get_essential_mapping_with_generation`` captures BOTH the
    # mapping and the generation under ONE lock acquisition, so the
    # snapshot is atomic by construction. The writer's equality guard
    # keeps working unchanged — it now compares two values that were
    # genuinely observed at the same instant.
    #
    # NOTE on ``date_fields`` below: this is also read from mutable
    # column metadata (via ``column_meta_db.get_all`` which sees the
    # same cache), and is NOT part of the atomic snapshot. That is
    # accepted because ``date_fields`` is consumed entirely within
    # ``validate()`` — it drives per-row date normalization and is
    # never stored in the snapshot or checked by the writer's guard.
    # The worst case of a stale ``date_fields`` is a type-drift where
    # a column flipped between ``date`` and ``text`` while analyze
    # ran: imported rows land in the correct physical column but the
    # per-row normalization is done against the pre-flip column_type.
    # That is a cosmetic / display-level issue, strictly less severe
    # than the wrong-physical-column bug F-017 closes.
    # TRIPWIRE: if imports surface user-visible "wrong date format in
    # a column whose type just changed" complaints, extend the atomic
    # snapshot helper to include date_fields in the captured tuple.
    try:
        from modules import column_meta_db as _cmdb
        _mapping, _snapshot_gen = _cmdb.get_essential_mapping_with_generation(scope)
        tm_col = _mapping.get('trademark_name') or _cmdb.ESSENTIAL_ROLE_DEFAULTS['trademark_name']
        country_col = _mapping.get('country') or _cmdb.ESSENTIAL_ROLE_DEFAULTS['country']
        deadline_col = _mapping.get('deadline') or _cmdb.ESSENTIAL_ROLE_DEFAULTS['deadline']
        app_col = _mapping.get('app_no') or _cmdb.ESSENTIAL_ROLE_DEFAULTS['app_no']
        report.essential_mapping_snapshot = {
            'trademark_name': tm_col,
            'country': country_col,
            'deadline': deadline_col,
            'app_no': app_col,
        }
        report.cache_generation_at_capture = _snapshot_gen
    except Exception as exc:
        # Atomic capture failed (pathological metadata churn, DB
        # unavailable, tests mocking partial objects) — fall back to
        # the legacy per-role lookup so the import can proceed.
        # Snapshot is best-effort — writer falls back to live lookup
        # if missing, same as the pre-F-017 contract.
        #
        # ─ KNOWN TRADE-OFF (F-017 review follow-up) ─
        # This branch chooses AVAILABILITY over strict fail-fast.
        # In this branch the snapshot + generation are NOT set, so
        # the writer's guard check is SKIPPED (it is gated on both
        # values being non-None at import_writer.py:922). Rationale:
        # * the exception path is hit only on pathological metadata
        #   churn (>8 consecutive invalidations during a single DB
        #   read) or a hard DB failure — neither is a steady-state
        #   production condition,
        # * aborting every import on these rare conditions would
        #   convert a transient operator action into a repeat-of-
        #   analyze user experience.
        #
        # TRIPWIRE: if support reports user-visible "wrong column"
        # data loss after a metadata churn episode, flip this branch
        # to ``raise`` — the import will then abort with a clear
        # message instead of running with no snapshot guard.
        logger.debug('validate: failed to capture atomic mapping snapshot: %s', exc)
        tm_col = _get_essential_col('trademark_name', scope)
        country_col = _get_essential_col('country', scope)
        deadline_col = _get_essential_col('deadline', scope)
        app_col = _get_essential_col('app_no', scope)

    date_fields = _get_date_fields(scope)
    if extra_date_fields:
        date_fields = date_fields | extra_date_fields

    # Fetch status_types for matching status names
    try:
        status_types_list: list[dict] = status_db.get_all()
    except Exception as exc:
        logger.error('validate: failed to fetch status_types: %s', exc)
        status_types_list = []
        report.warnings.append(
            'Failed to fetch status types from database — status splitting will be skipped'
        )

    # Fetch existing cases for duplicate detection against DB.
    # v16: scope-aware — only compare against rows in the target workspace,
    # so the same trademark can legitimately exist in trademarks AND law.
    try:
        existing_cases: list[dict] = cases_db.get_all_keys(scope=scope)
    except Exception as exc:
        logger.error('validate: failed to fetch existing cases: %s', exc)
        existing_cases = []
        report.warnings.append(
            'WARNING: Failed to fetch existing cases from database — '
            'duplicate detection is DISABLED for this import. '
            'Duplicate cases will NOT be detected and may be inserted as new records. '
            'Consider cancelling and retrying.'
        )

    # Build key map for existing cases: key → case_id
    # (we need id to include it in duplicate[] as _existing_case_id)
    existing_keys: dict[tuple, int | None] = {}
    for case in existing_cases:
        # F-30 fix: use ``origin='existing'`` so the sentinel for a DB row
        # with id=N cannot collide with an incoming row at index=N (both
        # would have produced the same '__unique__:<N>' key under the
        # legacy code → silent overwrite of unrelated DB cases in update
        # mode).
        key = _make_key(
            case, tm_col, app_col, country_col,
            row_index=case.get('id'),
            scope=scope,
            origin='existing',
        )
        existing_keys[key] = case.get('id')

    # Set for detecting duplicates within the file itself: key → (first_seen_row_index, cleaned_row)
    seen_keys: dict[tuple, tuple[int, dict]] = {}

    # Counter for empty app_no rows — summarized as a single warning after the loop
    _empty_app_no_count = 0

    # Set for tracking new (unmatched) status names — deduplicated, sorted before return
    _new_statuses_set: set[str] = set()

    # ══════════════════════════════════════════════════════════════════
    # Stage 2: Process each row
    # ══════════════════════════════════════════════════════════════════

    for i, raw_row in enumerate(rows):
        # Work on a copy of the row to protect original data in invalid[]
        row = raw_row.copy()
        # F-021 (2026-04-28): honour a pre-stamped ``_row_num`` so the
        # original Excel row number survives across re-validations of a
        # FILTERED subset of rows. The import_window pre-stamps this
        # value once at read time (``_on_done``); on subsequent
        # validations of a subset (after the user excludes some rows)
        # ``i`` is no longer the original Excel row index. Falling back
        # to ``i + 1`` preserves legacy behaviour for callers that
        # don't pre-stamp (existing tests, ad-hoc usage).
        human_row = raw_row.get('_row_num', i + 1)

        # ── 2a. Validate required field: trademark_name (if role is assigned) ──
        if tm_col in row:
            mark_text_raw = row.get(tm_col)
            if not mark_text_raw or not str(mark_text_raw).strip():
                # NOTE: ``row_index=i`` here is the index INTO ``rows`` as
                # passed to validate(), which may already be a filtered
                # subset of the original Excel file. The displayed
                # ``row_num=human_row`` reads from the pre-stamped
                # ``_row_num`` and remains the original Excel row number.
                # Callers that mutate via ``apply_corrections`` use
                # ``row_index`` to address the correct slot in their copy
                # of ``rows`` — they MUST pass the same filtered list
                # back, or translate filtered → original index themselves.
                report.invalid.append({
                    'row_num': human_row,
                    'row_index': i,
                    'field_name': tm_col,
                    'row': raw_row.copy(),
                    'reason': (
                        f'{tm_col} field is empty — '
                        f'cannot import a case without a trademark name'
                    ),
                })
                logger.debug('validate: row %d — %s empty → invalid', human_row, tm_col)
                continue  # Skip this row

        # ── 2b. Clean simple text fields (strip only) ─────────────────
        simple_text = _get_simple_text_fields(set(row.keys()), scope)
        for text_field in simple_text:
            if text_field in row and row[text_field] is not None:
                cleaned = str(row[text_field]).strip()
                row[text_field] = cleaned if cleaned else None

        # ── 2c. Clean country ─────────────────────────────────────────
        if country_col in row:
            row[country_col] = _clean_country(row.get(country_col))

        # ── 2d. Process date fields ───────────────────────────────────
        for date_field in date_fields:
            if date_field in row:
                _process_date_field(
                    row, date_field, i, report.warnings, report.fixable_items,
                    deadline_col=deadline_col, tm_col=tm_col, scope=scope,
                )

        # ── 2e. Determine exp_date_is_na ──────────────────────────────
        row['exp_date_is_na'] = 0 if row.get(deadline_col) is not None else 1

        # ── 2f. Resolve status via _split_status if _raw_status present ──
        if '_raw_status' in row:
            raw_status = row.pop('_raw_status')
            if raw_status and str(raw_status).strip():
                sid, unmatched, notes = _split_status(raw_status, status_types_list)
                if sid is not None:
                    row['status_id'] = sid
                elif unmatched:
                    row['_unmatched_status_name'] = unmatched
                    _new_statuses_set.add(unmatched)
                if notes:
                    # Preserve existing status_notes from a dedicated Excel column;
                    # only set from split if the row doesn't already have notes.
                    existing_notes = row.get('status_notes')
                    if existing_notes and str(existing_notes).strip():
                        # Both sources have notes — merge: imported first, split second
                        row['status_notes'] = (
                            str(existing_notes).strip() + '\n' + notes
                        )
                    else:
                        row['status_notes'] = notes
        if 'status_id' not in row:
            row['status_id'] = None

        # ── 2g. Track empty app_no (summarized after loop) ────────────
        if not row.get(app_col):
            _empty_app_no_count += 1

        # ── 2h-i. Detect duplicates and classify ──────────────────────
        # F-30 fix: explicit ``origin='incoming'`` (also the default) — pairs
        # with the ``origin='existing'`` above so per-row sentinels for DB
        # rows and incoming rows live in disjoint namespaces.
        key = _make_key(
            row, tm_col, app_col, country_col,
            row_index=i, scope=scope,
            origin='incoming',
        )

        if key in existing_keys:
            # Duplicate against DB — key fields collide with an existing case
            row['_existing_case_id'] = existing_keys[key]
            row['_row_num'] = human_row
            report.duplicate.append(row)
            logger.debug(
                'validate: row %d — duplicate against DB (case_id=%s)',
                human_row, existing_keys[key],
            )

        elif key in seen_keys:
            # Duplicate within file — key fields collide with a previous row
            first_idx, _first_row = seen_keys[key]
            # F-021: read the first row's pre-stamped ``_row_num`` so the
            # cross-row reference also survives filtering. With a filtered
            # subset, ``first_idx + 1`` would point to the wrong physical
            # row in the user's Excel.
            first_human = _first_row.get('_row_num', first_idx + 1)
            row['_duplicate_of_row'] = first_human
            row['_row_num'] = human_row
            report.duplicate.append(row)
            logger.debug(
                'validate: row %d — duplicate within file (first seen: row %d)',
                human_row, first_human,
            )

        else:
            # New case
            row['_row_num'] = human_row
            seen_keys[key] = (i, row)
            report.new.append(row)

    # ── Summarize empty app_no rows as a single warning ─────────────
    if _empty_app_no_count > 0:
        report.warnings.append(
            f'{_empty_app_no_count} row(s) have an empty app_no field'
        )

    # ══════════════════════════════════════════════════════════════════
    # Stage 3: Aggregate results
    # ══════════════════════════════════════════════════════════════════

    # Aggregate new statuses (unique, sorted) for display in Step 2
    report.new_statuses = sorted(_new_statuses_set)

    logger.info(
        'validate: %d new | %d duplicate | %d invalid | %d warnings | %d new statuses',
        len(report.new),
        len(report.duplicate),
        len(report.invalid),
        len(report.warnings),
        len(report.new_statuses),
    )

    return report


# ──────────────────────────────────────────────────────────────────────────────
# Apply corrections and re-validate
# ──────────────────────────────────────────────────────────────────────────────

def apply_corrections(
    rows: list[dict],
    corrections: list[dict],
    *,
    extra_date_fields: frozenset[str] | None = None,
    scope: str | None = None,
) -> tuple[list[dict], ImportReport]:
    """Applies user corrections to a copy of rows then performs full re-validation.

    Creates a deep copy of rows before applying corrections to prevent
    in-place mutation of the original list. This ensures that if validate()
    raises an exception, the caller's original rows remain unchanged and
    consistent with the existing report.

    Args:
        rows: Original list of rows from read_file() — NOT modified.
        corrections: List of corrections, each dict:
            {
                'row_index': int,   # Row index (0-based)
                'field_name': str,  # Field name
                'new_value': str,   # Corrected value from user
            }
        extra_date_fields: Optional additional date field names (passed through
            to validate() for deferred auto-detected date columns).

    Returns:
        tuple: (modified_rows, ImportReport)
            - modified_rows: New list with corrections applied (original rows untouched).
            - ImportReport: Full re-validation result based on modified_rows.
    """
    # Work on a deep copy — original rows remain untouched until success
    modified_rows = copy.deepcopy(rows)

    # Apply corrections to the copy only
    for correction in corrections:
        idx = correction.get('row_index')
        field = correction.get('field_name')
        value = correction.get('new_value')
        if idx is not None and field and 0 <= idx < len(modified_rows):
            modified_rows[idx][field] = value
            logger.debug(
                'apply_corrections: row %d — %s = %r', idx + 1, field, value
            )

    # Full re-validation on the modified copy
    new_report = validate(
        modified_rows,
        extra_date_fields=extra_date_fields,
        scope=scope,
    )
    logger.info(
        'apply_corrections: %d corrections → %d fixable items remaining',
        len(corrections),
        len(new_report.fixable_items),
    )
    return modified_rows, new_report