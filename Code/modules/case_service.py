"""modules/case_service.py — transactional façade for case CRUD.

Single responsibility:
    Orchestrate the multi-step Save operation (insert/update + file copy
    + history log + event publish) so the UI never sees partial state
    and version bookkeeping is centralized.

Why this file exists (CR-2 / CR-3 / HI-5):
    Before this façade, ``ui/record_form.py`` called ``cases_db``,
    ``file_manager``, ``history_db``, and ``event_bus`` directly. That
    arrangement caused two problems the audit flagged:

    * **CR-3 — stale version reuse.** The form passed
      ``self._original_version + 1`` into both ``_copy_pending_logo``
      and ``_copy_pending_attachments``. Each successful update bumps
      the row version, so the second helper sent a stale value and
      relied on the optimistic-lock retry inside ``cases_db.update_case``
      to recover. That worked in practice but doubled the DB traffic and
      hid the architectural smell that the version was no longer
      threaded correctly through the chain.

    * **HI-5 — UI imports DB modules directly.** Business invariants
      (atomic file/history pairing, warning aggregation) lived inside
      UI code, so any new view that wanted to save a case had to
      reimplement them from scratch.

Design rationale:
    *No automatic rollback on file failure.* The audit's CR-2 fix
    proposed deleting the freshly inserted row if a logo copy failed.
    That is the wrong tradeoff for this product: a user who has spent
    minutes filling in trademark details should not lose all that work
    because their PDF was locked by another application. Instead the
    service follows the standard CRUD pattern used by mature business
    apps:

        1. The DB row is the authoritative artefact and is committed
           first (atomic at the cases_db layer).
        2. Secondary operations (file copy, history log) are
           best-effort and their warnings are *aggregated* into the
           returned ``SaveResult`` so the UI can show them.
        3. The UI surfaces those warnings prominently rather than
           letting them disappear into ``logger.error``.

    The result is a save flow where the user always knows exactly what
    succeeded and what didn't, without ever losing typed data.

Public surface:
    ``create_case(fields, file_specs, general_files=None)`` → SaveResult
    ``update_case(case_id, fields, original_version, file_specs,
                  general_files=None, old_case=None)`` → SaveResult

The ``FileSpec`` dataclass describes a pending file operation and is
the only structured input the UI needs to construct.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from modules import cases_db, file_manager, history_db
from utils import event_bus
from utils.exceptions import DatabaseError
from utils.setting_keys import ChangeType, Events

logger = logging.getLogger(__name__)


# ──────────────────────────────────────────────────────────────────────
# Public data structures
# ──────────────────────────────────────────────────────────────────────

@dataclass
class FileSpec:
    """A single pending file operation tied to a case field.

    Attributes:
        field_name: The DB column to populate with the resulting filename
            (e.g. ``'logo'``, ``'receipts_certificates'``).
        src_path: Source file path. Three sentinel values are recognized:
            * ``None`` — leave the field unchanged (no operation).
            * ``''`` (empty string) — clear the field on the row (set
              the column to ``None`` via ``cases_db.update_case``). This
              is how the UI signals "the user removed the existing
              attachment".
            * any other string — absolute path to copy from.
        kind: Either ``'logo'`` or ``'attachment'``. Determines which
            ``file_manager`` helper is invoked.
        subfolder: Only used when ``kind == 'attachment'``. Defaults to
            ``field_name`` if blank.
    """
    field_name: str
    src_path: str | None
    kind: str  # 'logo' | 'attachment'
    subfolder: str = ''


@dataclass
class SaveResult:
    """Result of ``create_case`` or ``update_case``.

    Attributes:
        case_id: The id of the case that was just saved.
        version: The row version after the last successful update. The
            UI can use this if it wants to perform further updates
            without re-reading the row.
        file_warnings: Human-readable warnings for any file operation
            that did not complete cleanly. Empty list ⇒ everything
            succeeded. The UI is expected to show these to the user
            (e.g. via ``QMessageBox.warning``).
    """
    case_id: int
    version: int
    file_warnings: list[str] = field(default_factory=list)


# ──────────────────────────────────────────────────────────────────────
# Public API
# ──────────────────────────────────────────────────────────────────────

def create_case(
    fields: dict,
    file_specs: list[FileSpec] | None = None,
    general_files: list[str] | None = None,
    *,
    scope: str | None = None,
) -> SaveResult:
    """Insert a new case and apply its file/history side effects.

    Steps:
        1. ``cases_db.insert_case`` (atomic transaction at the DB layer).
        2. Apply each ``FileSpec`` sequentially, threading the row
           version forward (CR-3 fix).
        3. Copy general attachments via ``file_manager.copy_files``.
        4. Log a history entry per non-null field (best-effort).
        5. Publish ``Events.CASE_ADDED``.

    File-copy failures are recorded in ``SaveResult.file_warnings`` but
    do *not* roll back the case. See the module docstring for the
    rationale behind this choice.

    Args:
        fields: Validated dict of case columns to insert.
        file_specs: Pending file operations (logo + attachments). May
            be ``None`` or empty.
        general_files: Extra files to drop into the case folder via
            ``file_manager.copy_files``. May be ``None``.
        scope: Optional explicit workspace scope. When omitted, the
            data layer falls back to the active per-request scope.

    Returns:
        ``SaveResult`` describing the new case_id, version, and any
        non-fatal warnings the UI should surface.

    Raises:
        DatabaseError: If the initial ``insert_case`` fails. Validation
            errors propagate from ``cases_db`` unchanged.
    """
    target_scope = _resolve_service_scope(scope, fields)
    case_id = cases_db.insert_case(fields, scope=target_scope)
    # F-008: log the trademark from the dynamic column for the row's
    # scope so production diagnostics carry the real name instead of
    # ``None`` whenever the workspace renamed the trademark column.
    try:
        from modules import column_meta_db
        _tm_col = column_meta_db.get_column_for_role_safe(
            'trademark_name', scope=target_scope,
        )
    except Exception:
        _tm_col = 'mark_text'
    logger.info(
        'case_service.create_case: id=%s trademark=%s',
        case_id, fields.get(_tm_col) or fields.get('mark_text'),
    )

    file_warnings: list[str] = []
    # F-22: read the real version from the freshly inserted row rather
    # than hardcoding 1, so a future change to the column default cannot
    # silently break OCC on the first _apply_file_specs update.
    try:
        _row = cases_db.get_case_by_id(case_id)
        version = _row['version'] if _row and 'version' in _row.keys() else 1
    except Exception:
        version = 1
    version = _apply_file_specs(case_id, version, file_specs or [], file_warnings)
    if general_files:
        _copy_general_files(case_id, general_files, file_warnings)

    _log_insert_history(case_id, fields)
    _publish_event(Events.CASE_ADDED)

    return SaveResult(case_id=case_id, version=version, file_warnings=file_warnings)


def update_case(
    case_id: int,
    fields: dict,
    original_version: int,
    file_specs: list[FileSpec] | None = None,
    general_files: list[str] | None = None,
    old_case: dict | None = None,
    *,
    scope: str | None = None,
) -> SaveResult:
    """Update a case and apply its file/history side effects.

    Steps:
        1. ``cases_db.update_case`` (optimistic lock; the new version
           returned by that call seeds the file-spec chain).
        2. Apply each ``FileSpec`` sequentially with correct version
           threading (CR-3 fix).
        3. Copy general attachments via ``file_manager.copy_files``.
        4. Log a history entry per changed field (best-effort).
        5. Publish ``Events.CASE_UPDATED``.

    Args:
        case_id: Case identifier.
        fields: Modified fields.
        original_version: Version the form read at open time.
        file_specs: Pending file operations.
        general_files: Extra files for the case folder.
        old_case: Snapshot of the case BEFORE this update (for history
            diffing). When ``None`` no history entries are written —
            callers that care about history must pass it in.
        scope: Optional explicit workspace scope for service-layer role
            lookups. The data layer still validates against the row's
            persisted scope.

    Returns:
        ``SaveResult`` with the new version and any file warnings.

    Raises:
        DatabaseError: If the row update or any chained file-related
            update fails irrecoverably.
    """
    target_scope = _resolve_service_scope(scope, fields, old_case)

    # CLI-07 FIX (2026-04-17): auto-clear deadline when exp_date_is_na=True.
    # Without this guard, a UI that toggles the "N/A deadline" checkbox
    # without clearing the date field leaves a contradictory row
    # (exp_date='2025-12-31', exp_date_is_na=1). DeadlineStatus.classify
    # then returns NA → the case is silently excluded from notifications,
    # and the deadline passes without alert. The deadline column name is
    # dynamic per scope, so resolve it via column_meta_db.
    is_na_val = fields.get('exp_date_is_na')
    if is_na_val is True or is_na_val == 1:
        try:
            from modules import column_meta_db
            _deadline_col = column_meta_db.get_column_for_role_safe(
                'deadline', scope=target_scope,
            ) or 'exp_date'
        except Exception:
            _deadline_col = 'exp_date'
        # Only auto-clear if caller didn't already set the deadline field
        # explicitly in this update (respect explicit user input).
        if _deadline_col not in fields:
            try:
                current = cases_db.get_case_by_id(case_id)
                if current is not None:
                    try:
                        current_deadline = current[_deadline_col] if _deadline_col in current.keys() else None
                    except Exception:
                        current_deadline = None
                    if current_deadline:
                        fields = dict(fields)
                        fields[_deadline_col] = None
                        logger.info(
                            'case_service.update_case(%d): exp_date_is_na=True '
                            '→ auto-clearing %s (was %r) to maintain consistency',
                            case_id, _deadline_col, current_deadline,
                        )
            except Exception as exc:
                logger.debug(
                    'case_service.update_case: auto-clear deadline skipped: %s', exc,
                )

    new_version = cases_db.update_case(case_id, fields, original_version)
    logger.info(
        'case_service.update_case: id=%s fields=%s',
        case_id, list(fields.keys()),
    )

    file_warnings: list[str] = []
    new_version = _apply_file_specs(
        case_id, new_version, file_specs or [], file_warnings,
    )
    if general_files:
        _copy_general_files(case_id, general_files, file_warnings)

    if old_case is not None:
        _log_update_history(case_id, old_case, fields)
    _publish_event(Events.CASE_UPDATED)

    return SaveResult(
        case_id=case_id, version=new_version, file_warnings=file_warnings,
    )


# ──────────────────────────────────────────────────────────────────────
# Internal helpers
# ──────────────────────────────────────────────────────────────────────

def _resolve_service_scope(
    explicit_scope: str | None,
    fields: dict | None = None,
    old_case: dict | None = None,
) -> str | None:
    """Resolve the best available scope hint for service-layer helpers."""
    if explicit_scope is not None:
        return explicit_scope
    if fields:
        try:
            field_scope = fields.get('scope')
        except Exception:
            field_scope = None
        if field_scope is not None:
            return field_scope
    if old_case:
        try:
            old_scope = old_case.get('scope')
        except Exception:
            old_scope = None
        if old_scope is not None:
            return old_scope
    return None


def _apply_file_specs(
    case_id: int,
    version: int,
    specs: list[FileSpec],
    warnings: list[str],
) -> int:
    """Apply each FileSpec sequentially, threading the row version.

    CR-3: Each successful ``cases_db.update_case`` returns the new row
    version, which becomes the ``original_version`` for the next call.
    Without this threading, every iteration after the first would hit
    a stale-version conflict and rely on the internal retry inside
    ``cases_db.update_case`` to recover (doubling DB traffic and
    hiding the architectural fragility).

    File copy failures are appended to ``warnings`` and the loop
    continues — see module docstring for rationale.

    Args:
        case_id: Target case.
        version: Current row version (will be returned advanced).
        specs: List of FileSpec objects.
        warnings: Mutable list to which human-readable warnings are
            appended.

    Returns:
        The row version after the last successful update.
    """
    # F-21: collapse all file-related column writes into a SINGLE
    # update_case call after every copy succeeds. The previous loop
    # issued one update per spec, each one bumping the row version
    # and racing against any concurrent writer; a save with a logo +
    # 2 attachments paid 3 OCC version checks and would fail mid-way
    # under contention even though all 3 were the user's own writes.
    pending_updates: dict[str, object | None] = {}

    for spec in specs:
        # ``None`` means "no change requested for this field".
        if spec.src_path is None:
            continue

        # ``''`` (empty string) means "clear the field on the row".
        if spec.src_path == '':
            pending_updates[spec.field_name] = None
            continue

        # Otherwise, copy the file via the appropriate file_manager helper.
        if spec.kind == 'logo':
            filename = file_manager.copy_logo(case_id, spec.src_path)
        elif spec.kind == 'attachment':
            sub = spec.subfolder or spec.field_name
            filename = file_manager.copy_attachment(case_id, sub, spec.src_path)
        else:
            warnings.append(
                f'Unknown file kind "{spec.kind}" for "{spec.field_name}"'
            )
            logger.error(
                'case_service: unknown FileSpec kind=%r for field=%r',
                spec.kind, spec.field_name,
            )
            continue

        if filename is None:
            # file_manager already logged the underlying cause.
            warnings.append(
                f'Could not copy file for "{spec.field_name}" — '
                f'check that the source file exists and is readable.'
            )
            continue

        # File copied successfully → queue the filename for the
        # single batched update below.
        pending_updates[spec.field_name] = filename

    if pending_updates:
        try:
            version = cases_db.update_case(case_id, pending_updates, version)
        except DatabaseError as exc:
            warnings.append(
                f'Saved files but the database update failed: {exc}'
            )
            logger.error(
                'case_service: file copies succeeded but batched DB update '
                'failed for case #%d (fields=%s): %s',
                case_id, list(pending_updates.keys()), exc,
            )
            # ───────────────────────────────────────────────────────
            # CLI-14 FIX (2026-04-17): compensating delete so the file
            # copies that landed on disk but aren't referenced by any
            # DB row do not accumulate as orphans in the case folder.
            # The user will need to re-select the files on retry, but
            # that is a better tradeoff than silent disk bloat of
            # partially-attached files that never get cleaned up.
            # ───────────────────────────────────────────────────────
            # CAS-01 FIX (2026-04-17): the original cleanup swallowed
            # any per-file delete failure at DEBUG level, which meant a
            # file locked by Explorer / antivirus would silently remain
            # on disk with no record in the returned warnings — the
            # caller thought "we reported partial failure" while the
            # orphan it thought was cleaned up was still there. We now
            # accumulate delete-failure paths and surface them in the
            # warnings list so the user sees EXACTLY what remains and
            # can clean up manually.
            _undeleted_orphans: list[str] = []
            try:
                from modules import file_manager as _fm
                case_folder = _fm.CASE_FILES_DIR / str(case_id)
                for field_name, filename in pending_updates.items():
                    if not filename:
                        continue
                    # Logo lives in <case>/logo/<filename>; attachments
                    # live in <case>/<field_name>/<filename>.
                    if field_name == 'logo':
                        _target = case_folder / _fm._LOGO_FOLDER_NAME / str(filename)
                    else:
                        _target = case_folder / str(field_name) / str(filename)
                    try:
                        if _target.exists():
                            _target.unlink()
                            logger.info(
                                'case_service: compensating delete removed '
                                'orphan file %s for case #%d',
                                _target.name, case_id,
                            )
                    except Exception as _rm_exc:
                        logger.warning(
                            'case_service: compensating delete FAILED for '
                            '%s (case #%d): %s — file remains orphaned on '
                            'disk and is surfaced in the save warnings.',
                            _target, case_id, _rm_exc,
                        )
                        _undeleted_orphans.append(str(_target))
            except Exception as _compensate_exc:
                logger.warning(
                    'case_service: compensating cleanup failed wholly '
                    'for case #%d: %s — any copied files may remain on disk.',
                    case_id, _compensate_exc,
                )
            if _undeleted_orphans:
                warnings.append(
                    'Some orphan files could not be removed after the '
                    'database save failed and remain on disk. You may '
                    'delete them manually if you do not retry: '
                    + '; '.join(_undeleted_orphans[:5])
                    + ('…' if len(_undeleted_orphans) > 5 else '')
                )

    return version


def _copy_general_files(
    case_id: int,
    files: list[str],
    warnings: list[str],
) -> None:
    """Copy general (non-typed) attachments into the case folder."""
    success, errors = file_manager.copy_files(case_id, files)
    if errors:
        warnings.extend(errors)
    if success > 0:
        logger.info(
            'case_service: attached %d general file(s) to case #%d',
            success, case_id,
        )


def _log_insert_history(case_id: int, fields: dict) -> None:
    """Best-effort history entries for newly inserted fields.

    Issue 005 note (2026-04-18): intentionally uses the best-effort
    legacy path (no ``conn=``). The case row was already committed by
    ``cases_db.insert_case`` before this helper runs, so there is no
    open transaction the audit could join atomically — the legacy
    path's "audit failure must not block the business write" contract
    is the correct semantics here. The transactional path
    (``conn=…, in_transaction=True``) is used by call sites that own
    their BEGIN-IMMEDIATE envelope (see ``cases_db.delete_case`` /
    ``delete_cases_batch`` / ``undelete_case``). If this service is
    ever refactored to own its own transaction around ``insert_case``
    + history, flip to the transactional path in the same change.
    """
    for field_name, value in fields.items():
        if value is None:
            continue
        try:
            history_db.log(
                case_id=case_id,
                field_name=field_name,
                old_value=None,
                new_value=str(value),
                change_type=ChangeType.INSERT,
            )
        except Exception as exc:
            logger.error(
                'case_service: history INSERT failed (%s): %s',
                field_name, exc, exc_info=True,
            )


def _log_update_history(case_id: int, old_case: dict, new_fields: dict) -> None:
    """Best-effort diff history for an update.

    Issue 005 note (2026-04-18): see ``_log_insert_history`` above —
    same architectural reason for using the legacy path here. The
    case row is already committed via ``cases_db.update_case`` before
    we arrive; the audit rows are written in a separate per-field
    commit by design.
    """
    for field_name, new_value in new_fields.items():
        old_value = old_case.get(field_name)
        old_str = str(old_value) if old_value is not None else None
        new_str = str(new_value) if new_value is not None else None
        if old_str == new_str:
            continue
        try:
            history_db.log(
                case_id=case_id,
                field_name=field_name,
                old_value=old_str,
                new_value=new_str,
                change_type=ChangeType.UPDATE,
            )
        except Exception as exc:
            logger.error(
                'case_service: history UPDATE failed (%s): %s',
                field_name, exc, exc_info=True,
            )


def _publish_event(event_name: str) -> None:
    """Publish a save-related event without crashing the save path."""
    try:
        event_bus.publish(event_name)
    except Exception as exc:
        # event_bus.publish swallows subscriber exceptions internally
        # via _safe_dispatch, so the only way we land here is if the
        # bus itself is shutting down. Log and continue.
        logger.error(
            'case_service: event_bus.publish(%s) failed: %s',
            event_name, exc, exc_info=True,
        )
