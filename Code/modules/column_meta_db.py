"""Column metadata management for the dynamic cases table.

The column_meta table is the single source of truth for which columns
are visible in each workspace tab, their display names, types, and
essential roles.

Schema v17 made this table scope-aware: each workspace ('trademarks',
'law') has its own independent set of column_meta rows. The same
*physical* column on the ``cases`` table can be exposed under different
labels in each workspace, or be invisible in one workspace entirely.
Functions in this module accept an optional ``scope`` argument; when
omitted they resolve the active workspace from ``utils.app_state`` so
existing call sites continue to work without explicit scope plumbing.

Essential roles tie dynamic columns to system features:
    - 'trademark_name': Required field, duplicate detection, FTS search
    - 'deadline':        Notification system, deadline classification
    - 'status':          Status filtering, monitoring (always 'status_id')
    - 'app_no':          Duplicate detection
    - 'country':         Duplicate detection, filtering

Usage:
    from modules import column_meta_db
    cols = column_meta_db.get_all()                     # active scope
    cols_law = column_meta_db.get_all(scope='law')      # explicit scope
    mapping = column_meta_db.get_essential_mapping()
"""

import logging
import re
import threading

from modules.database import get_connection
from utils.column_names import sanitize_column_name as _sanitize_column_name

logger = logging.getLogger(__name__)

_cache_lock = threading.Lock()
# v17: caches are now per-scope dicts keyed by scope name. Each entry
# stores the value for ONE workspace so a UI switch between tabs reads
# the right schema without an extra round trip to the DB.
_cached_columns: dict[str, list[dict]] = {}
_cached_essential: dict[str, dict[str, str]] = {}
_cache_generation: int = 0  # incremented on every invalidation to detect stale reads


def _resolve_scope(scope: str | None) -> str:
    """Return ``scope`` or fall back to the active workspace scope.

    Mirrors the convention used by ``cases_db._resolve_scope`` so the
    two modules can be called interchangeably during a save flow.
    """
    if scope is not None:
        return scope
    try:
        from utils import app_state
        return app_state.get_active_scope()
    except Exception:
        # Defensive: fall back to the database default if app_state is
        # unavailable (e.g. during very early startup or in tests).
        from modules.database import DEFAULT_SCOPE
        return DEFAULT_SCOPE

# System columns that are NOT user-editable and should never appear in column_meta
SYSTEM_COLUMNS = frozenset({
    'id', 'version', 'notified_today', 'last_notified',
    'exp_date_is_na', 'created_at', 'status_id',
    'scope',  # v16: workspace partition column — never user-editable
})

# Valid column name pattern — letters, digits, underscores only
_COL_NAME_PATTERN = re.compile(r'^[a-zA-Z_][a-zA-Z0-9_]*$')

# M-7: SQL reserved words that must never be used as column identifiers.
# Even though we always quote columns with double quotes, accepting reserved
# words still produces confusing errors in user-written queries, breaks FTS5
# external content tables, and can shadow built-in expressions in expression
# indexes. Rejecting them at insert time is cheaper than fixing later.
_SQL_RESERVED_WORDS = frozenset({
    'abort', 'action', 'add', 'after', 'all', 'alter', 'always', 'analyze',
    'and', 'as', 'asc', 'attach', 'autoincrement', 'before', 'begin',
    'between', 'by', 'cascade', 'case', 'cast', 'check', 'collate', 'column',
    'commit', 'conflict', 'constraint', 'create', 'cross', 'current',
    'current_date', 'current_time', 'current_timestamp', 'database',
    'default', 'deferrable', 'deferred', 'delete', 'desc', 'detach',
    'distinct', 'do', 'drop', 'each', 'else', 'end', 'escape', 'except',
    'exclude', 'exclusive', 'exists', 'explain', 'fail', 'filter', 'first',
    'following', 'for', 'foreign', 'from', 'full', 'generated', 'glob',
    'group', 'groups', 'having', 'if', 'ignore', 'immediate', 'in', 'index',
    'indexed', 'initially', 'inner', 'insert', 'instead', 'intersect',
    'into', 'is', 'isnull', 'join', 'key', 'last', 'left', 'like', 'limit',
    'match', 'natural', 'no', 'not', 'nothing', 'notnull', 'null', 'nulls',
    'of', 'offset', 'on', 'or', 'order', 'others', 'outer', 'over',
    'partition', 'plan', 'pragma', 'preceding', 'primary', 'query', 'raise',
    'range', 'recursive', 'references', 'regexp', 'reindex', 'release',
    'rename', 'replace', 'restrict', 'returning', 'right', 'rollback', 'row',
    'rows', 'savepoint', 'select', 'set', 'table', 'temp', 'temporary',
    'then', 'ties', 'to', 'transaction', 'trigger', 'unbounded', 'union',
    'unique', 'update', 'using', 'vacuum', 'values', 'view', 'virtual',
    'when', 'where', 'window', 'with', 'without', 'rowid',
})

# Essential roles that the system recognizes
ESSENTIAL_ROLES = frozenset({
    'trademark_name', 'deadline', 'status', 'app_no', 'country',
})

# Centralized fallback defaults for essential role → DB column name.
# Used when column_meta_db is unavailable (e.g. during early init or tests).
# Every module that needs an essential role column MUST use these defaults
# instead of defining its own — ensures consistency across the codebase.
ESSENTIAL_ROLE_DEFAULTS: dict[str, str] = {
    'trademark_name': 'mark_text',
    'deadline': 'exp_date',
    'app_no': 'app_no',
    'country': 'country',
}


def get_column_for_role_safe(role: str, scope: str | None = None) -> str:
    """Return DB column name for an essential role, with guaranteed fallback.

    Unlike get_column_for_role() which returns None when the role is unassigned,
    this function always returns a usable column name by falling back to
    ESSENTIAL_ROLE_DEFAULTS. Safe to call during init or when DB is unavailable.
    """
    try:
        col = get_column_for_role(role, scope)
        if col:
            return col
    except Exception as exc:
        logger.debug('get_column_for_role_safe(%r): falling back to default: %s', role, exc)
    return ESSENTIAL_ROLE_DEFAULTS.get(role, role)


def _invalidate_cache(scope: str | None = None) -> None:
    """Drop cached column metadata so the next read hits the DB.

    Args:
        scope: When provided, only the named scope's cache is cleared
            (used after a write that targets one workspace). When
            ``None``, EVERY scope's cache is cleared — the conservative
            choice for bulk operations.
    """
    global _cache_generation
    with _cache_lock:
        if scope is None:
            _cached_columns.clear()
            _cached_essential.clear()
        else:
            _cached_columns.pop(scope, None)
            _cached_essential.pop(scope, None)
        _cache_generation += 1

# R2-4: public alias so RPC clients (and UI code) do not depend on a private
# leading-underscore name. Forwards to the original implementation.
def sanitize_column_name(name: str) -> str:
    """Public alias of ``_sanitize_column_name`` (R2-4)."""
    return _sanitize_column_name(name)


_VALID_COLUMN_TYPES = frozenset({'text', 'date', 'integer', 'boolean'})


def _validate_column_type(column_type: str) -> None:
    """Raise ValueError if column_type is not one of the allowed types."""
    if column_type not in _VALID_COLUMN_TYPES:
        raise ValueError(
            f'Invalid column_type: {column_type!r}. '
            f'Allowed: {sorted(_VALID_COLUMN_TYPES)}'
        )


def get_all(scope: str | None = None) -> list[dict]:
    """Return all column metadata for ``scope``, ordered by sort_order.

    Args:
        scope: Workspace to query. ``None`` (default) resolves to the
            currently active workspace from ``app_state``.

    Returns:
        List of dicts with keys: column_name, display_name, column_type,
        essential_role, sort_order, is_visible.
    """
    resolved_scope = _resolve_scope(scope)
    with _cache_lock:
        cached = _cached_columns.get(resolved_scope)
        if cached is not None:
            return list(cached)
        gen_before = _cache_generation

    conn = get_connection()
    rows = conn.execute(
        'SELECT column_name, display_name, column_type, essential_role, '
        'sort_order, is_visible FROM column_meta '
        'WHERE scope = ? '
        'ORDER BY sort_order, column_name',
        (resolved_scope,),
    ).fetchall()
    result = [dict(r) for r in rows]
    with _cache_lock:
        # Only write cache if no invalidation happened during DB read
        if _cache_generation == gen_before:
            _cached_columns[resolved_scope] = result
    return list(result)


def get_essential_mapping(scope: str | None = None) -> dict[str, str]:
    """Return ``{role: column_name}`` for all essential columns in ``scope``.

    Example: ``{'trademark_name': 'mark_text', 'deadline': 'exp_date'}``.

    Each scope keeps its own role mapping so the trademarks workspace
    can have ``trademark_name -> mark_text`` while the law workspace
    points the same role at a different physical column.
    """
    resolved_scope = _resolve_scope(scope)
    with _cache_lock:
        cached = _cached_essential.get(resolved_scope)
        if cached is not None:
            return dict(cached)
        gen_before = _cache_generation

    conn = get_connection()
    rows = conn.execute(
        'SELECT essential_role, column_name FROM column_meta '
        'WHERE scope = ? AND essential_role IS NOT NULL',
        (resolved_scope,),
    ).fetchall()
    result = {r['essential_role']: r['column_name'] for r in rows}
    with _cache_lock:
        if _cache_generation == gen_before:
            _cached_essential[resolved_scope] = result
    return dict(result)


def get_column_for_role(role: str, scope: str | None = None) -> str | None:
    """Return the column_name serving ``role`` in ``scope``, or None."""
    mapping = get_essential_mapping(scope)
    return mapping.get(role)


def get_essential_mapping_with_generation(
    scope: str | None = None,
    *,
    max_retries: int = 8,
) -> tuple[dict[str, str], int]:
    """F-017 (2026-04-22): capture ``(essential_mapping, cache_generation)``
    as a SINGLE atomic snapshot under ``_cache_lock``.

    Consumed by :func:`modules.import_validator.validate` to freeze the
    role → column mapping that :func:`modules.import_writer.write` will
    later verify via its generation-equality guard. Without this helper,
    the validator collected the mapping via 4 independent
    ``_get_essential_col`` calls (each briefly holding ``_cache_lock``)
    and then read ``_cache_generation`` separately — a concurrent
    ``_invalidate_cache`` between those steps could produce an
    internally inconsistent snapshot (old mapping paired with new
    generation, OR mixed-generation mapping) that nonetheless PASSED
    the writer's equality guard, causing import rows to land in the
    wrong physical columns silently.

    ═══ CRITICAL INVARIANT (F-017) ═══
    The returned ``(mapping, generation)`` pair MUST be observed under
    the SAME ``_cache_lock`` acquisition. If a future refactor splits
    the capture — populating the mapping outside the lock and reading
    the generation separately — the atomicity guarantee is broken and
    the writer's guard becomes defeatable the same way it was pre-fix.
    Cache-miss paths retry (bounded) so the snapshot is always taken
    against a steady-state cache value.
    ═══════════════════════════════════

    Implementation notes:
      * Fast path (cache hit): both mapping and generation are read
        inside one ``with _cache_lock:`` block. Nothing else can land
        an ``_invalidate_cache`` between them.
      * Slow path (cache miss): DB read happens OUTSIDE the lock (same
        as :func:`get_essential_mapping`) to avoid blocking every
        reader during I/O. After the read, we re-acquire the lock,
        compare the generation to the pre-read snapshot, and only
        commit+return if unchanged. If an invalidation landed during
        the DB read, we loop and try again with a fresh read.
      * Bounded retry: ``max_retries`` caps the loop so a pathological
        workload (continuous invalidations) cannot wedge the caller.
        Default 8 is massively more than needed — invalidations are
        driven by operator settings actions, not automatic processes.

    Args:
        scope: Workspace to capture for. ``None`` → active scope.
        max_retries: Cap on the cache-miss retry loop. Default 8.

    Returns:
        ``(mapping, generation)`` — dict copy of the essential role →
        column mapping, and the generation value at which that mapping
        was valid. Callers pass ``generation`` to the writer's guard,
        which compares against the live value and aborts the import if
        it has changed.

    Raises:
        RuntimeError: if ``max_retries`` consecutive cache-miss reads
            all raced an invalidation. Surfaces continuous metadata
            churn to the operator instead of spinning silently.
    """
    resolved_scope = _resolve_scope(scope)
    for _attempt in range(max_retries):
        with _cache_lock:
            cached = _cached_essential.get(resolved_scope)
            if cached is not None:
                # Fast path: mapping and generation captured atomically
                # under the same lock acquisition. No invalidation can
                # land between the two reads.
                return dict(cached), _cache_generation
            gen_before = _cache_generation

        # Cache-miss DB read — OUTSIDE the lock so concurrent readers
        # don't block on our I/O. We re-verify generation below before
        # trusting the result.
        conn = get_connection()
        rows = conn.execute(
            'SELECT essential_role, column_name FROM column_meta '
            'WHERE scope = ? AND essential_role IS NOT NULL',
            (resolved_scope,),
        ).fetchall()
        result = {r['essential_role']: r['column_name'] for r in rows}

        with _cache_lock:
            if _cache_generation == gen_before:
                # No invalidation landed during DB read. The pair
                # (result, gen_before) reflects a consistent point in
                # time — safe to cache and return atomically.
                _cached_essential[resolved_scope] = result
                return dict(result), gen_before
            # Invalidation landed → the DB read may or may not reflect
            # the post-invalidation state (depends on timing relative
            # to the writer's COMMIT). Discarding + retrying is the
            # only way to guarantee atomicity. Loop continues.

    raise RuntimeError(
        f'get_essential_mapping_with_generation: {max_retries} consecutive '
        f'invalidations during DB read (scope={resolved_scope!r}). Column '
        f'metadata is being mutated continuously — retry the import after '
        f'the mutations settle.'
    )


def get_user_columns(scope: str | None = None) -> list[str]:
    """Return list of user-editable column names visible in ``scope``."""
    return [m['column_name'] for m in get_all(scope)]


def get_allowed_fields(scope: str | None = None) -> frozenset[str]:
    """Dynamic replacement for the old _ALLOWED_CASE_FIELDS.

    Returns all user-editable column names visible in ``scope`` plus
    ``status_id`` and ``exp_date_is_na`` which are system-managed but
    writable during import/edit.

    Note: when computing the whitelist for a multi-scope operation
    (e.g. notification scheduler that scans both workspaces) the caller
    should union the result for every relevant scope rather than relying
    on the active scope alone.
    """
    cols = set(get_user_columns(scope))
    cols.add('status_id')
    cols.add('exp_date_is_na')
    return frozenset(cols)


def add_column(
    display_name: str,
    column_type: str = 'text',
    column_name: str | None = None,
    essential_role: str | None = None,
    scope: str | None = None,
) -> str:
    """Add a new column to ``column_meta`` (scoped) and the cases table.

    The physical ``cases`` table is shared across workspaces, so adding
    a column performs ``ALTER TABLE`` only when the column does not yet
    exist on the table. The metadata row, however, is always inserted
    *for the requested scope only* — a column added in the law
    workspace stays invisible in the trademarks workspace and vice
    versa, which is the whole point of v17.

    Args:
        display_name: User-facing label.
        column_type: 'text', 'date', 'integer', or 'boolean'.
        column_name: Optional explicit DB column name. Auto-generated if None.
        essential_role: Optional essential role to assign in this scope.
        scope: Workspace to register the column in. Defaults to active.

    Returns:
        The actual column_name used.

    Raises:
        ValueError: If column_name is invalid or already exists in the
            target scope.
    """
    if essential_role and essential_role not in ESSENTIAL_ROLES:
        raise ValueError(f'Unknown essential role: {essential_role}')

    _validate_column_type(column_type)
    resolved_scope = _resolve_scope(scope)

    if column_name is None:
        column_name = _sanitize_column_name(display_name)

    if not _COL_NAME_PATTERN.match(column_name):
        raise ValueError(f'Invalid column name: {column_name}')

    if column_name in SYSTEM_COLUMNS:
        raise ValueError(f'Cannot use system column name: {column_name}')

    # M-7: reject SQL reserved words even though we always quote identifiers.
    if column_name.lower() in _SQL_RESERVED_WORDS:
        raise ValueError(
            f'Cannot use SQL reserved word as column name: {column_name}'
        )

    # F-015 (2026-04-24): role assignment is split into TWO steps so
    # the role-at-creation path goes through the SAME rebuild +
    # compensating-rollback pipeline ``set_essential_role`` owns. Before
    # this split, ``_add_column_locked`` wrote the role straight into
    # ``column_meta`` and returned without rebuilding
    # ``idx_cases_unique`` / FTS triggers / deadline indexes — so metadata
    # pointed at the new column while the DB still enforced uniqueness /
    # indexed searches against the old one.
    #
    # Step 1: create the physical column + metadata row WITHOUT a role.
    # ``essential_role`` is still forwarded to ``_add_column_locked``
    # because it gates the auto-suffix behaviour (role-bearing columns
    # intentionally share physical storage across scopes; non-role ones
    # must not).
    #
    # Step 2: if a role was requested, route through ``set_essential_role``
    # which owns the authoritative rebuild + rollback. On rebuild failure
    # its compensating rollback clears the role on the new column and
    # restores the prior owner; the new physical column + metadata row
    # stay (degraded state: column exists without a role — user-recoverable
    # by calling ``set_essential_role`` again, strictly better than the
    # pre-fix silent index drift).
    # Batch 04 / Snake.md 2.5: column_meta writes go through write_lock
    # to honour the "one critical section" invariant. RLock is reentrant,
    # so the nested ``set_essential_role`` (step 2) takes the lock a
    # second time on this thread safely — and crucially, no other
    # writer can observe the intermediate "column exists without role"
    # state between the two steps.
    from utils.write_lock import write_lock
    with write_lock:
        actual_name = _add_column_locked(
            display_name, column_type, column_name, essential_role,
            resolved_scope,
        )
        if essential_role:
            set_essential_role(
                actual_name, essential_role, scope=resolved_scope,
            )
    return actual_name


def _add_column_locked(
    display_name: str,
    column_type: str,
    column_name: str,
    essential_role: str | None,
    resolved_scope: str,
) -> str:
    """Internal: the original add_column body, factored out so batch 04
    can wrap the critical section with ``write_lock`` without deepening
    the indentation level unreadably. The public ``add_column`` above
    validates inputs then delegates here."""
    conn = get_connection()

    # v17 / M-8: case-insensitive collision check is now scoped. The
    # same physical column may legitimately exist for both workspaces
    # (e.g. ``mark_text`` essential row), so we only reject the insert
    # if the SAME scope already has the same name.
    existing = conn.execute(
        'SELECT column_name FROM column_meta '
        'WHERE scope = ? AND LOWER(column_name) = LOWER(?)',
        (resolved_scope, column_name),
    ).fetchone()
    if existing:
        raise ValueError(
            f'Column already exists in workspace "{resolved_scope}" '
            f'(case-insensitive match): {column_name} collides with '
            f'{existing[0]}'
        )

    # Physical-table check stays global because the cases table is
    # shared. If the column already exists physically (because the
    # other workspace registered it earlier) we skip the ALTER and
    # only insert a new metadata row for this scope.
    physical_cols = {
        r[1].lower() for r in conn.execute('PRAGMA table_info(cases)').fetchall()
    }
    physical_exists = column_name.lower() in physical_cols

    # Bug-fix (post-Snake.md): if the column already exists physically
    # AND another scope owns it WITHOUT an essential_role mapping, the
    # two scopes would silently share the same underlying SQLite column
    # — every write in one tab would overwrite the other tab's data.
    # That contradicts the v17 "workspaces are independent" promise.
    # Auto-suffix the column name with the scope so both tabs get their
    # own physical storage. Essential-role columns (mark_text, country,
    # etc.) are intentionally shared and skip this guard.
    if physical_exists and essential_role is None:
        cross_scope = conn.execute(
            'SELECT scope FROM column_meta '
            'WHERE LOWER(column_name) = LOWER(?) AND scope != ? '
            'AND essential_role IS NULL LIMIT 1',
            (column_name, resolved_scope),
        ).fetchone()
        if cross_scope:
            scope_suffix = _sanitize_column_name(resolved_scope)
            candidate = f'{column_name}_{scope_suffix}'
            n = 1
            while candidate.lower() in physical_cols:
                n += 1
                candidate = f'{column_name}_{scope_suffix}_{n}'
            logger.info(
                'add_column: %r already exists in scope %r — using %r '
                'in scope %r to avoid data leak',
                column_name, cross_scope[0], candidate, resolved_scope,
            )
            column_name = candidate
            physical_exists = False  # the new name needs ALTER TABLE

    # Sort order is per-scope so a new column appears at the end of
    # the active workspace's column list (not after every column
    # across both workspaces).
    max_order = conn.execute(
        'SELECT COALESCE(MAX(sort_order), 0) FROM column_meta WHERE scope = ?',
        (resolved_scope,),
    ).fetchone()[0]

    # Wrap DDL (ALTER TABLE ADD COLUMN) + metadata INSERT in a single
    # atomic transaction (F-16). This eliminates orphan physical columns
    # when metadata INSERT fails after ALTER TABLE succeeds.
    #
    # F-015 (2026-04-24): the metadata row is ALWAYS inserted with
    # ``essential_role=NULL``. Role assignment has moved up into the
    # public ``add_column`` wrapper, which calls ``set_essential_role``
    # after this function returns so the role change + index rebuild +
    # compensating rollback stay in one place. The ``essential_role``
    # parameter here is now a pure "intent signal" used only by the
    # auto-suffix decision above.
    from modules.database import atomic_ddl_transaction
    with atomic_ddl_transaction(conn):
        if not physical_exists:
            _add_physical_column(conn, column_name, column_type)

        # Add to column_meta scoped to the requested workspace. Role is
        # intentionally NULL here — see F-015 comment above.
        conn.execute(
            'INSERT INTO column_meta (scope, column_name, display_name, '
            'column_type, essential_role, sort_order, is_visible) '
            'VALUES (?, ?, ?, ?, NULL, ?, 1)',
            (resolved_scope, column_name, display_name, column_type,
             max_order + 1),
        )
    _invalidate_cache(resolved_scope)
    logger.info(
        'Column added to scope %s: %s (%s) type=%s pending_role=%s',
        resolved_scope, column_name, display_name, column_type, essential_role,
    )
    return column_name


def _add_physical_column(conn, column_name: str, column_type: str) -> None:
    """Add a physical column to the cases table if it doesn't exist."""
    if not _COL_NAME_PATTERN.match(column_name):
        raise ValueError(f'Invalid column name: {column_name}')
    # Check if column already exists in cases table
    existing_cols = {r[1] for r in conn.execute('PRAGMA table_info(cases)').fetchall()}
    if column_name in existing_cols:
        return

    sql_type = 'TEXT'
    if column_type == 'integer':
        sql_type = 'INTEGER'
    elif column_type == 'date':
        sql_type = 'DATE'
    elif column_type == 'boolean':
        sql_type = 'INTEGER DEFAULT 0'

    conn.execute(f'ALTER TABLE cases ADD COLUMN "{column_name}" {sql_type}')
    logger.info('Physical column added to cases: %s %s', column_name, sql_type)


def rename_column(column_name: str, new_display_name: str,
                  scope: str | None = None) -> None:
    """Rename a column's display label inside one workspace.

    The DB column name is unchanged — only the user-facing
    ``display_name`` for the requested ``scope`` is updated. The other
    workspace keeps whatever label it had assigned to the same physical
    column.
    """
    # F-007 fix: validate display_name against SQL reserved words for
    # defense-in-depth, consistent with add_column().
    if new_display_name and new_display_name.lower() in _SQL_RESERVED_WORDS:
        raise ValueError(
            f'Cannot use SQL reserved word as display name: {new_display_name}'
        )
    resolved_scope = _resolve_scope(scope)
    # Batch 04 / Snake.md 2.5: writer takes write_lock.
    from utils.write_lock import write_lock
    with write_lock:
        conn = get_connection()
        try:
            cursor = conn.execute(
                'UPDATE column_meta SET display_name = ? '
                'WHERE scope = ? AND column_name = ?',
                (new_display_name, resolved_scope, column_name),
            )
            if cursor.rowcount == 0:
                raise ValueError(
                    f'Column not found in workspace "{resolved_scope}": {column_name}'
                )
            conn.commit()
        except ValueError:
            raise
        except Exception:
            conn.rollback()
            raise
        _invalidate_cache(resolved_scope)
    logger.info(
        'Column renamed in scope %s: %s -> display_name=%s',
        resolved_scope, column_name, new_display_name,
    )


def delete_column(column_name: str, scope: str | None = None) -> None:
    """Hide a column from one workspace, dropping its physical column
    from ``cases`` only when no other workspace still uses it.

    v17 semantics:
        * The metadata row for the requested ``scope`` is always
          removed — the column disappears from that workspace.
        * The physical column on ``cases`` is dropped only when the
          deleted row was the LAST reference across all scopes. If
          another workspace still has a row pointing to the same
          physical column, the table schema is left intact so that
          workspace's data is preserved.
        * Essential columns within the target scope cannot be deleted
          (the constraint still protects each workspace independently).

    Raises:
        ValueError: If the column is essential in this scope, or not
            found in this scope.
    """
    resolved_scope = _resolve_scope(scope)

    # Validate column name before DDL interpolation (defense-in-depth)
    if not _COL_NAME_PATTERN.match(column_name):
        raise ValueError(f'Invalid column name: {column_name}')

    # Batch 04 / Snake.md 2.5: writer takes write_lock.
    from utils.write_lock import write_lock
    with write_lock:
        return _delete_column_locked(column_name, resolved_scope)


def _delete_column_locked(column_name: str, resolved_scope: str) -> None:
    """Internal — body of ``delete_column`` wrapped by write_lock."""
    conn = get_connection()

    # Check essential role within this scope.
    row = conn.execute(
        'SELECT essential_role FROM column_meta '
        'WHERE scope = ? AND column_name = ?',
        (resolved_scope, column_name),
    ).fetchone()
    if row is None:
        raise ValueError(
            f'Column not found in workspace "{resolved_scope}": {column_name}'
        )
    if row['essential_role']:
        raise ValueError(
            f'Cannot delete essential column in workspace "{resolved_scope}": '
            f'{column_name} (role: {row["essential_role"]})'
        )

    # Wrap metadata DELETE + optional DDL in a single atomic transaction.
    from modules.database import atomic_ddl_transaction
    with atomic_ddl_transaction(conn):
        conn.execute(
            'DELETE FROM column_meta WHERE scope = ? AND column_name = ?',
            (resolved_scope, column_name),
        )

        # v17: only drop the physical column when no other workspace
        # still references it. Otherwise we would silently delete the
        # other workspace's data.
        still_referenced = conn.execute(
            'SELECT 1 FROM column_meta WHERE column_name = ? LIMIT 1',
            (column_name,),
        ).fetchone()

        if not still_referenced:
            try:
                conn.execute(f'ALTER TABLE cases DROP COLUMN "{column_name}"')
                logger.info('Physical column dropped from cases: %s', column_name)
            except Exception as exc:
                # SQLite < 3.35 doesn't support DROP COLUMN — column stays
                # but metadata is removed so it becomes invisible to the app.
                logger.warning(
                    'Could not drop physical column %s (SQLite may be too old): %s. '
                    'Column hidden but still exists in DB.',
                    column_name, exc,
                )

    _invalidate_cache(resolved_scope)

    # Rebuild FTS triggers only when the physical column actually went
    # away — otherwise the trigger definitions are still correct.
    if not still_referenced:
        try:
            from modules.database import rebuild_fts_triggers
            rebuild_fts_triggers()
        except Exception as exc:
            logger.warning('delete_column: FTS trigger rebuild failed: %s', exc)

    logger.info(
        'Column deleted from scope %s: %s', resolved_scope, column_name,
    )


def delete_non_essential_columns(scope: str | None = None) -> list[str]:
    """Drop every non-essential column from one workspace.

    A non-essential column is any row in column_meta (within ``scope``)
    whose ``essential_role`` is ``NULL``. The metadata rows for the
    requested scope are removed; the physical column on ``cases`` is
    dropped only when no other scope still references it. FTS triggers
    are rebuilt afterwards if any physical drops occurred.

    Intended for use after a full table wipe so the schema does not
    retain stale column definitions left over from previous imports
    in the active workspace.

    Returns:
        List of column_names that were removed from this scope.
    """
    resolved_scope = _resolve_scope(scope)
    conn = get_connection()
    rows = conn.execute(
        'SELECT column_name FROM column_meta '
        'WHERE scope = ? AND essential_role IS NULL',
        (resolved_scope,),
    ).fetchall()
    targets = [r['column_name'] for r in rows]
    if not targets:
        return []

    physical_dropped = False
    from modules.database import atomic_ddl_transaction
    with atomic_ddl_transaction(conn):
        for col in targets:
            if not _COL_NAME_PATTERN.match(col):
                logger.warning('Skipping invalid column name: %s', col)
                continue

            conn.execute(
                'DELETE FROM column_meta WHERE scope = ? AND column_name = ?',
                (resolved_scope, col),
            )

            # v17: only physically drop when no other scope still uses it.
            still_referenced = conn.execute(
                'SELECT 1 FROM column_meta WHERE column_name = ? LIMIT 1',
                (col,),
            ).fetchone()
            if still_referenced:
                continue

            try:
                conn.execute(f'ALTER TABLE cases DROP COLUMN "{col}"')
                physical_dropped = True
                logger.info('Physical column dropped from cases: %s', col)
            except Exception as exc:
                logger.warning(
                    'Could not drop physical column %s: %s. '
                    'Metadata is still removed for scope %s.',
                    col, exc, resolved_scope,
                )
    _invalidate_cache(resolved_scope)

    if physical_dropped:
        try:
            from modules.database import rebuild_fts_triggers
            rebuild_fts_triggers()
        except Exception as exc:
            logger.warning(
                'delete_non_essential_columns: FTS trigger rebuild failed: %s',
                exc,
            )

    logger.info(
        'Non-essential columns deleted from scope %s: %d (%s)',
        resolved_scope, len(targets), targets,
    )
    return targets


def set_essential_role(column_name: str, role: str | None,
                       scope: str | None = None) -> None:
    """Assign or clear an essential role for a column within ``scope``.

    Each workspace has its own set of role assignments — clearing
    ``trademark_name`` in the law scope does not touch the trademarks
    scope's mapping. After changing key roles
    (``trademark_name`` / ``app_no`` / ``country``) the global unique
    index on ``cases`` is rebuilt because that index reads role
    mappings from column_meta.
    """
    if role and role not in ESSENTIAL_ROLES:
        raise ValueError(f'Unknown essential role: {role}')

    resolved_scope = _resolve_scope(scope)
    # Batch 04 / Snake.md 2.5: writer takes write_lock.
    from utils.write_lock import write_lock
    # ─────────────────────────────────────────────────────────────────
    # DB-07 FIX (2026-04-17): compensating rollback of the role
    # assignment when the downstream index rebuild fails. Previously
    # the update committed first (step 2) and the index rebuild ran
    # OUTSIDE the transaction (step 4). A failure at step 4 left
    # column_meta pointing at the NEW physical column while the
    # indexes still keyed off the OLD one — every subsequent query
    # that relied on the unique/FTS/deadline indexes silently chose
    # a wrong plan. Log said "Restart required" but no restart would
    # reconcile the state without manual SQL.
    #
    # The fix: snapshot the previous role assignment for the affected
    # column AND any column currently owning the target role, apply
    # the update, attempt the rebuild; on rebuild failure restore the
    # snapshot and rebuild again with the restored state so column_meta
    # and indexes stay in lock-step. The compensation itself can fail
    # (two things broken at once) but we log LOUD + re-raise so the
    # operator sees a precise state description rather than a vague
    # "may be inconsistent".
    # ─────────────────────────────────────────────────────────────────
    with write_lock:
        conn = get_connection()

        # Verify the column exists in this scope.
        existing = conn.execute(
            'SELECT 1 FROM column_meta WHERE scope = ? AND column_name = ?',
            (resolved_scope, column_name),
        ).fetchone()
        if not existing:
            raise ValueError(
                f'Column not found in workspace "{resolved_scope}": {column_name}'
            )

        # DB-07 FIX: snapshot previous role state for potential rollback.
        _prev_self_role = conn.execute(
            'SELECT essential_role FROM column_meta '
            'WHERE scope = ? AND column_name = ?',
            (resolved_scope, column_name),
        ).fetchone()
        _prev_self_role = _prev_self_role[0] if _prev_self_role else None
        _prev_owner: str | None = None
        if role:
            _row = conn.execute(
                'SELECT column_name FROM column_meta '
                'WHERE scope = ? AND essential_role = ? AND column_name != ?',
                (resolved_scope, role, column_name),
            ).fetchone()
            _prev_owner = _row[0] if _row else None

        try:
            conn.execute('BEGIN IMMEDIATE')
            if role:
                # Unset role from any OTHER column within the same scope
                # only — the other workspace keeps its assignment.
                conn.execute(
                    'UPDATE column_meta SET essential_role = NULL '
                    'WHERE scope = ? AND essential_role = ?',
                    (resolved_scope, role),
                )

            conn.execute(
                'UPDATE column_meta SET essential_role = ? '
                'WHERE scope = ? AND column_name = ?',
                (role, resolved_scope, column_name),
            )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        _invalidate_cache(resolved_scope)
    logger.info(
        'Essential role set in scope %s: %s -> %s',
        resolved_scope, column_name, role,
    )

    # L-7 fix: when the deadline role moves to a different physical
    # column, the case_id dedup set in cases_db references warnings
    # raised against the OLD column. Those entries would silence the
    # log for the SAME case_id even though it now points at a
    # completely different value. Clearing the set drops at most one
    # warning per affected case (it'll re-fire on the next read if the
    # new column also has bad data) and keeps diagnostics honest.
    if role == 'deadline' or (role is None and column_name):
        try:
            from modules import cases_db
            cases_db._clear_deadline_warnings()
        except Exception as exc:
            logger.debug(
                'set_essential_role: could not clear deadline warnings: %s',
                exc,
            )

    # Rebuild DB-level structures that depend on essential role columns.
    # DB-07 FIX (2026-04-17): added 'deadline' — without it, remapping
    # the deadline role to a different physical column left
    # idx_exp_date, idx_cases_status_deadline, and idx_cases_notify_pending
    # pointing at the OLD column. get_filtered ORDER BY and the
    # notification query silently lost their index, performance
    # collapsing as the table grew with no warning.
    _INDEX_ROLES = {'trademark_name', 'app_no', 'country', 'deadline'}
    if role in _INDEX_ROLES or role is None:
        try:
            from modules.database import rebuild_dynamic_indexes
            rebuild_dynamic_indexes()
        except Exception as exc:
            # DB-07 FIX (2026-04-17): compensating rollback so
            # column_meta never diverges from the physical indexes.
            # We already captured _prev_self_role / _prev_owner before
            # the update; now reverse them in a fresh transaction and
            # retry the rebuild with the restored state so the indexes
            # match the (original) role assignment. The caller still
            # sees the rebuild failure re-raised — the compensation
            # just stops the state from ending up half-migrated.
            logger.critical(
                'set_essential_role: index rebuild FAILED for scope=%r '
                'column=%r role=%r — rolling back role assignment to '
                'keep column_meta consistent with the existing indexes. '
                'Error: %s', resolved_scope, column_name, role, exc,
            )
            try:
                with write_lock:
                    _conn2 = get_connection()
                    _conn2.execute('BEGIN IMMEDIATE')
                    # Restore the previous owner first (if any) so the
                    # role is unique when we assign it back.
                    _conn2.execute(
                        'UPDATE column_meta SET essential_role = NULL '
                        'WHERE scope = ? AND column_name = ?',
                        (resolved_scope, column_name),
                    )
                    if _prev_owner is not None and role is not None:
                        _conn2.execute(
                            'UPDATE column_meta SET essential_role = ? '
                            'WHERE scope = ? AND column_name = ?',
                            (role, resolved_scope, _prev_owner),
                        )
                    if _prev_self_role is not None:
                        _conn2.execute(
                            'UPDATE column_meta SET essential_role = ? '
                            'WHERE scope = ? AND column_name = ?',
                            (_prev_self_role, resolved_scope, column_name),
                        )
                    _conn2.commit()
                    _invalidate_cache(resolved_scope)
                # Retry the rebuild with the restored role state so the
                # indexes reflect the rolled-back column_meta.
                try:
                    rebuild_dynamic_indexes()
                    logger.info(
                        'set_essential_role: compensating rebuild OK — '
                        'column_meta and indexes restored to pre-change state.'
                    )
                except Exception as _retry_exc:
                    logger.critical(
                        'set_essential_role: COMPENSATING rebuild ALSO failed '
                        '(%s). Database is in a partially-migrated state: '
                        'column_meta reflects the OLD role but indexes may '
                        'be incomplete. Restore from the most recent backup '
                        'or re-run set_essential_role after resolving the '
                        'underlying I/O issue.', _retry_exc,
                    )
            except Exception as _rollback_exc:
                logger.critical(
                    'set_essential_role: role rollback FAILED (%s). '
                    'column_meta now shows role=%r on %r in scope %r but '
                    'indexes were not rebuilt. MANUAL RECOVERY: set role '
                    'back to %r on %r (and re-assign %r to %r if it was '
                    'reassigned) then call rebuild_dynamic_indexes().',
                    _rollback_exc, role, column_name, resolved_scope,
                    _prev_self_role, column_name, role, _prev_owner,
                )
            raise


def reorder_columns(ordered_names: list[str], scope: str | None = None) -> None:
    """Update sort_order for ``scope`` based on the provided ordering.

    Each workspace keeps its own column ordering — rearranging columns
    in the law tab does not move the same physical column in the
    trademarks tab.
    """
    resolved_scope = _resolve_scope(scope)
    # Batch 04 / Snake.md 2.5: writer takes write_lock.
    from utils.write_lock import write_lock
    with write_lock:
        conn = get_connection()
        conn.execute('BEGIN IMMEDIATE')
        try:
            # F-25: verify every ordered name belongs to this scope so a
            # stale UI cannot silently no-op a "save order" click.
            existing = {
                r['column_name'] for r in conn.execute(
                    'SELECT column_name FROM column_meta WHERE scope = ?',
                    (resolved_scope,),
                ).fetchall()
            }
            unknown = set(ordered_names) - existing
            if unknown:
                raise ValueError(
                    f'unknown columns in scope {resolved_scope!r}: {sorted(unknown)}'
                )
            for i, name in enumerate(ordered_names):
                conn.execute(
                    'UPDATE column_meta SET sort_order = ? '
                    'WHERE scope = ? AND column_name = ?',
                    (i, resolved_scope, name),
                )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        _invalidate_cache(resolved_scope)


def ensure_column_exists(column_name: str, display_name: str,
                         column_type: str = 'text',
                         scope: str | None = None) -> bool:
    """Ensure a column exists for the given workspace.

    If the column already has a metadata row in the requested ``scope``,
    nothing happens. Otherwise ``add_column`` is invoked which will
    register the column for that scope and reuse the existing physical
    column on ``cases`` if another workspace already created it.

    Returns:
        True if the column exists (or was created successfully).
        False if creation failed (logged as warning).
    """
    resolved_scope = _resolve_scope(scope)
    conn = get_connection()
    existing = conn.execute(
        'SELECT 1 FROM column_meta WHERE scope = ? AND column_name = ?',
        (resolved_scope, column_name),
    ).fetchone()
    if existing:
        return True

    try:
        add_column(display_name, column_type,
                   column_name=column_name, scope=resolved_scope)
        return True
    except ValueError as exc:
        logger.warning(
            'ensure_column_exists: failed to create column %r (%r) '
            'in scope %s: %s',
            column_name, display_name, resolved_scope, exc,
        )
        return False


def update_column_type(column_name: str, column_type: str,
                       scope: str | None = None) -> bool:
    """Update the column_type for an existing column inside ``scope``.

    Args:
        column_name: The DB column name to update.
        column_type: New type ('text', 'date', 'integer', 'boolean').
        scope: Workspace whose metadata row should be updated.

    Returns:
        True if the column was found and updated, False otherwise.
    """
    _validate_column_type(column_type)
    resolved_scope = _resolve_scope(scope)
    # Batch 04 / Snake.md 2.5: writer takes write_lock.
    from utils.write_lock import write_lock
    with write_lock:
        conn = get_connection()
        try:
            cursor = conn.execute(
                'UPDATE column_meta SET column_type = ? '
                'WHERE scope = ? AND column_name = ?',
                (column_type, resolved_scope, column_name),
            )
            if cursor.rowcount > 0:
                conn.commit()
                _invalidate_cache(resolved_scope)
                logger.info(
                    'Column type updated in scope %s: %s -> %s',
                    resolved_scope, column_name, column_type,
                )
                return True
        except Exception:
            conn.rollback()
            raise
    logger.warning(
        'update_column_type: column %s not found in scope %s',
        column_name, resolved_scope,
    )
    return False


def set_visibility(column_name: str, visible: bool,
                   scope: str | None = None) -> None:
    """Set the ``is_visible`` flag for a column inside ``scope``."""
    resolved_scope = _resolve_scope(scope)
    # Batch 04 / Snake.md 2.5: writer takes write_lock.
    from utils.write_lock import write_lock
    with write_lock:
        conn = get_connection()
        try:
            cursor = conn.execute(
                'UPDATE column_meta SET is_visible = ? '
                'WHERE scope = ? AND column_name = ?',
                (1 if visible else 0, resolved_scope, column_name),
            )
            if cursor.rowcount == 0:
                raise ValueError(
                    f'Column not found in workspace "{resolved_scope}": {column_name}'
                )
            conn.commit()
        except ValueError:
            raise
        except Exception:
            conn.rollback()
            raise
        _invalidate_cache(resolved_scope)
    logger.info(
        'Column visibility in scope %s: %s -> %s',
        resolved_scope, column_name, visible,
    )


def refresh_cache(scope: str | None = None) -> None:
    """Force cache invalidation.

    Args:
        scope: When ``None`` (default) all cached scopes are dropped —
            the safe choice after bulk operations or migrations. Pass
            an explicit scope to invalidate just that workspace.
    """
    _invalidate_cache(scope)
