"""
modules/file_manager.py
═══════════════════════════════════════════════════════════════════════════════
Single responsibility:
    Copy files into per-case folders, open folders, and clean up on case deletion.

Does NOT modify the database.
Does NOT import any UI framework.

Folder structure:
    CASE_FILES_DIR / {case_id} / {filename}
    case_id = INTEGER PRIMARY KEY AUTOINCREMENT → unique, never reused.

File operations:
    copy_files()         → shutil.copy2 (COPY, not MOVE — original stays)
    delete_case_folder() → shutil.rmtree (called when case is deleted from DB)
    open_case_folder()   → os.startfile (Windows Explorer)
    get_file_count()     → count files in case folder
═══════════════════════════════════════════════════════════════════════════════
"""

import logging
import os
import shutil
from pathlib import Path

from utils import files_root


def _root() -> Path:
    """Returns the active attachments root (server local or client UNC).

    Step 18 / Component D: routes through utils.files_root so client mode
    reads/writes attachments via the configured UNC share, while server
    and standalone modes use the local CASE_FILES_DIR.
    """
    return files_root.get()


class _CaseFilesDirProxy:
    """Backwards-compat name preserving the existing ``CASE_FILES_DIR / x``
    syntax used throughout this module. Resolved per call so a config
    change at runtime is picked up immediately.
    """

    def __truediv__(self, other):
        return _root() / other

    def exists(self) -> bool:
        return _root().exists()

    def iterdir(self):
        return _root().iterdir()

    def __fspath__(self):
        return str(_root())

    def __str__(self) -> str:
        return str(_root())

    def __repr__(self) -> str:
        return f"_CaseFilesDirProxy({_root()!r})"


CASE_FILES_DIR = _CaseFilesDirProxy()

logger = logging.getLogger(__name__)

# FM-01 FIX (2026-04-17): cache case folders we already confirmed exist
# so ``get_case_folder`` stops round-tripping ``Path.mkdir`` on every
# call. On a UNC / SMB share, each mkdir hits the server to check
# EEXIST — multiple hundreds of those during a batch import serialise
# behind the remote metadata ops and meaningfully slow the import. The
# cache is keyed on ``(root, case_id)`` so tests that swap
# ``CASE_FILES_DIR`` between runs (and any legitimate runtime change
# of the root via reconfigure) bypass stale entries from the previous
# root. The backing store is cheap (a set + a threading.Lock).
import threading as _fm_threading
_known_case_folders: set[tuple[str, int]] = set()
_known_case_folders_lock: _fm_threading.Lock = _fm_threading.Lock()


def _unlink_with_smb_retry(
    path: Path,
    *,
    retries: int = 3,
    initial_delay_s: float = 0.2,
    context: str = '',
) -> bool:
    """Unlink ``path`` with short exponential back-off for SMB / Windows oplocks.

    Issue 016 FIX (2026-04-18): on Windows and on SMB shares, a file
    handle is released a few hundred milliseconds after the logical
    close — Explorer, the antivirus scanner, or the SMB redirector
    oplock. A plain ``path.unlink()`` inside that window raises
    ``PermissionError`` / ``OSError``. The previous cleanup paths here
    swallowed those exceptions with a bare ``pass`` and leaked orphan
    ``.tmp`` files on the share. Three retries at 0.2s / 0.4s / 0.8s
    cover the common case; the ``copy_attachment`` replace path
    already uses this cadence for its ``os.replace`` retry loop
    (FM-02 FIX) — this helper generalises the same discipline to every
    cleanup ``unlink``.

    ``missing_ok=True`` is passed so a race with an external delete
    (user removed the file in Explorer between copy and cleanup) is a
    no-op success, not an error.

    Returns True on success (including "already gone"), False if every
    retry failed. A False return is logged at WARNING so an operator
    scanning logs can spot a leaked temp file.
    """
    import time as _tm
    last_exc: Exception | None = None
    for attempt in range(retries):
        try:
            path.unlink(missing_ok=True)
            return True
        except (PermissionError, OSError) as exc:
            last_exc = exc
            _tm.sleep(initial_delay_s * (2 ** attempt))
    logger.warning(
        '%sunlink failed after %d retries for %s — file remains on '
        'disk: %s',
        f'{context}: ' if context else '', retries, path, last_exc,
    )
    return False


def invalidate_case_folder_cache(case_id: int | None = None) -> None:
    """Drop the "folder exists" cache entry for ``case_id`` (or clear
    everything when None). Call from code paths that delete or rename
    the case folder so the next ``get_case_folder`` re-verifies via
    mkdir."""
    with _known_case_folders_lock:
        if case_id is None:
            _known_case_folders.clear()
        else:
            # Drop any root-qualified entry for this case_id.
            _known_case_folders.difference_update(
                {k for k in _known_case_folders if k[1] == case_id}
            )


def get_case_folder(case_id: int) -> Path:
    """Return the folder path for a case, creating it if it does not exist."""
    folder = CASE_FILES_DIR / str(case_id)
    # Fast path: the cache says we already mkdir'd this case in this
    # process under the CURRENT root. A concurrent external delete
    # could invalidate that but the cache is only a hint — if the
    # downstream I/O fails because the folder vanished, the caller's
    # error path retries / reports.
    #
    # Issue 011 FIX (2026-04-18): ``os.path.normcase`` the root before
    # using it as a cache key. On Windows (and on SMB shares) the
    # filesystem is case-insensitive, but ``str(path)`` preserves the
    # case of the input. A config change or a ``Path.realpath`` round-
    # trip that returned the canonical share case would produce a
    # second cache key for the same logical directory and cause
    # redundant ``mkdir`` round-trips to the server. ``normcase`` is a
    # no-op on POSIX so this is safe cross-platform. Invalidation at
    # line 83 iterates by ``case_id`` alone so it remains correct
    # whether or not a stale casing lingers in the set.
    _root_key = os.path.normcase(str(CASE_FILES_DIR))
    _cache_key = (_root_key, case_id)
    with _known_case_folders_lock:
        if _cache_key in _known_case_folders:
            return folder
    folder.mkdir(parents=True, exist_ok=True)
    with _known_case_folders_lock:
        _known_case_folders.add(_cache_key)
    return folder


_MAX_FILES_PER_CASE: int = 50
_MAX_FILE_SIZE_BYTES: int = 50 * 1024 * 1024  # 50 MB per file


def copy_files(case_id: int, file_paths: list[str]) -> tuple[int, list[str]]:
    """Copy files into the case folder.

    Uses shutil.copy2 (COPY, not MOVE) — the original file stays in place.
    If a file with the same name already exists in the destination,
    appends _1, _2, etc. to avoid overwriting.
    Enforces a maximum of _MAX_FILES_PER_CASE files per case folder.

    Args:
        case_id:    The case ID (used as folder name).
        file_paths: List of absolute source file paths chosen by the user.

    Returns:
        (success_count, error_messages) tuple.
    """
    folder = get_case_folder(case_id)
    success = 0
    errors: list[str] = []

    current_count = get_file_count(case_id)
    if current_count >= _MAX_FILES_PER_CASE:
        errors.append(f"File limit reached ({_MAX_FILES_PER_CASE} files per case)")
        return 0, errors

    # F-14: track processed iterations explicitly so the "remaining"
    # count when the per-case limit is hit cannot drift relative to
    # successes + errors (rejections inside the loop both increment
    # ``errors`` and ``continue`` without touching ``success``).
    processed = 0
    for src_path in file_paths:
        if current_count + success >= _MAX_FILES_PER_CASE:
            remaining = len(file_paths) - processed
            if remaining > 0:
                errors.append(f"File limit reached ({_MAX_FILES_PER_CASE}) — {remaining} file(s) skipped")
            break
        processed += 1

        src = Path(src_path)
        if not src.is_file():
            errors.append(f"Not found: {src.name}")
            continue
        if src.is_symlink():
            errors.append(f"Symlinks not allowed: {src.name}")
            logger.warning('copy_files: rejected symlink "%s" for case #%d', src.name, case_id)
            continue
        file_size = src.stat().st_size
        if file_size > _MAX_FILE_SIZE_BYTES:
            size_mb = file_size / (1024 * 1024)
            limit_mb = _MAX_FILE_SIZE_BYTES / (1024 * 1024)
            errors.append(f"{src.name}: file too large ({size_mb:.1f} MB, limit {limit_mb:.0f} MB)")
            continue

        # Batch 08 / Snake.md 7.1: refuse reserved device names, trailing
        # dots/spaces, NUL bytes, path separators, and ADS colons BEFORE
        # constructing the destination path. A crafted ``src.name`` like
        # ``CON``, ``evil..pdf.``, or ``\\attacker\share`` would otherwise
        # reach ``shutil.copy2`` and create undeletable / out-of-folder
        # writes.
        try:
            from utils.path_safety import sanitize_user_filename, UnsafeFilenameError
            safe_name = sanitize_user_filename(src.name)
        except UnsafeFilenameError as sanitise_exc:
            errors.append(f"{src.name}: unsafe filename — {sanitise_exc}")
            logger.warning(
                'copy_files: rejected unsafe filename "%s" for case #%d: %s',
                src.name, case_id, sanitise_exc,
            )
            continue

        dest = folder / safe_name
        # Belt-and-braces: resolved dest must still live under the case
        # folder. Catches the ``pathlib.Path('C:/root') / '\\evil\\share'``
        # -> ``\\evil\\share`` absorbent-rhs behaviour even though the
        # sanitiser should have already rejected it.
        try:
            from utils.path_safety import assert_inside
            assert_inside(dest, folder)
        except Exception as escape_exc:
            errors.append(f"{src.name}: path escape — {escape_exc}")
            logger.warning(
                'copy_files: path escape attempt "%s" for case #%d: %s',
                src.name, case_id, escape_exc,
            )
            continue

        # Handle duplicate file names (F-06: bounded + Windows MAX_PATH guard)
        if dest.exists():
            stem, suffix = Path(safe_name).stem, Path(safe_name).suffix
            counter = 1
            _MAX_RENAME_ATTEMPTS = 5  # small sequential probe first
            _MAX_PATH_LEN = 240  # leave headroom under Windows 260-char limit
            # Batch 08 / Snake.md 7.21: probe ``foo_1``...``foo_5`` first
            # (covers the common "a few duplicates" case), then fall
            # back to a uuid4-hex suffix. The previous 999-step
            # sequential probe performed 500 UNC round-trips on
            # pathological input; the uuid fallback is O(1).
            while dest.exists() and counter <= _MAX_RENAME_ATTEMPTS:
                dest = folder / f"{stem}_{counter}{suffix}"
                if len(str(dest)) > _MAX_PATH_LEN:
                    errors.append(f"{src.name}: destination path too long")
                    dest = None
                    break
                counter += 1
            if dest is not None and dest.exists():
                # Still colliding after 5 tries — drop to uuid.
                import uuid as _uuid
                dest = folder / f"{stem}_{_uuid.uuid4().hex[:6]}{suffix}"
                if len(str(dest)) > _MAX_PATH_LEN:
                    errors.append(f"{src.name}: destination path too long")
                    dest = None
        if dest is None:
            continue

        try:
            shutil.copy2(src, dest)
            success += 1
            logger.info('Copied "%s" → case #%d folder', src.name, case_id)
        except Exception as exc:
            errors.append(f"{src.name}: {exc}")
            logger.error('Failed to copy "%s" to case #%d: %s', src.name, case_id, exc)

    return success, errors


def delete_case_folder(case_id: int) -> bool:
    """Delete the entire file folder for a case.

    Called from common_actions.confirm_and_delete() AFTER the case
    is deleted from the DB. If this fails, we have an orphaned folder
    (acceptable) rather than a missing DB record (unacceptable).

    Returns:
        True if deleted or folder didn't exist, False on failure.
    """
    folder = CASE_FILES_DIR / str(case_id)
    if not folder.exists():
        return True
    try:
        import sys as _sys

        if _sys.version_info >= (3, 12):
            def _on_rm_exc(_func, _path, exc):
                logger.warning('Cannot remove %s: %s', _path, exc)
            shutil.rmtree(folder, onexc=_on_rm_exc)
        else:
            def _on_rm_error(_func, path, exc_info):
                logger.warning('Cannot remove %s: %s', path, exc_info[1])
            shutil.rmtree(folder, onerror=_on_rm_error)
        # Batch 08 / Snake.md 7.11: the legacy ``onexc`` callback only
        # logs — ``shutil.rmtree`` then returns normally and this
        # function used to claim success even when a WinError 32
        # (Explorer / Defender grip) left the directory on disk. Now
        # we verify before returning True. If the folder survived,
        # the caller (scheduler purge / common_actions) learns the
        # truth and can retry on the next run.
        if folder.exists():
            logger.warning(
                'Delete folder for case #%d: rmtree returned but folder '
                'still present on disk (Explorer / AV grip likely) — '
                'reporting failure so the caller can retry.',
                case_id,
            )
            return False
        # FB-002 (2026-04-24): invalidate the "folder exists" cache so
        # a subsequent ``get_case_folder(case_id)`` re-mkdir's instead
        # of serving the stale hit + returning a path to a directory
        # that no longer exists on disk. SQLite AUTOINCREMENT never
        # reuses case_ids so in practice no caller hits the stale
        # entry, but (a) a future schema change could reuse ids and
        # (b) tests that manually reuse case_id would trip the trap.
        # Keeping the cache consistent with reality is cheap hygiene.
        invalidate_case_folder_cache(case_id)
        logger.info('Deleted file folder for case #%d', case_id)
        return True
    except Exception as exc:
        logger.error('Failed to delete folder for case #%d: %s', case_id, exc)
        return False


def open_case_folder(case_id: int) -> bool:
    """Open the case folder in Windows Explorer.

    Creates the folder if it doesn't exist yet (so the user sees
    an empty folder rather than an error).

    Returns:
        True if opened successfully, False on failure.
    """
    folder = get_case_folder(case_id)
    try:
        os.startfile(str(folder))
        return True
    except Exception as exc:
        logger.error('Failed to open folder for case #%d: %s', case_id, exc)
        return False


_LOGO_FOLDER_NAME = 'logo'


def copy_logo(case_id: int, src_path: str) -> str | None:
    """Copy a logo image into the case's logo subfolder.

    Replaces any existing logo (only one logo per case).
    Returns the filename on success, None on failure.

    TOCTOU note: symlink check and copy are not atomic. Acceptable for a
    single-user desktop app where file selection comes from a trusted native
    file dialog. If deployed on shared/network storage, consider additional
    hardening.
    """
    src = Path(src_path)
    if not src.is_file():
        logger.error('copy_logo: file not found: %s', src_path)
        return None
    if src.is_symlink():
        logger.warning('copy_logo: rejected symlink: %s', src_path)
        return None
    file_size = src.stat().st_size
    if file_size > _MAX_FILE_SIZE_BYTES:
        logger.error('copy_logo: file too large (%d bytes): %s', file_size, src_path)
        return None

    logo_folder = get_case_folder(case_id) / _LOGO_FOLDER_NAME
    logo_folder.mkdir(exist_ok=True)

    # Batch 08 / Snake.md 7.1: same sanitiser as copy_files.
    try:
        from utils.path_safety import sanitize_user_filename, UnsafeFilenameError
        safe_name = sanitize_user_filename(src.name)
    except UnsafeFilenameError as sanitise_exc:
        logger.warning(
            'copy_logo: rejected unsafe filename "%s" for case #%d: %s',
            src.name, case_id, sanitise_exc,
        )
        return None

    # Copy new file first, THEN remove old logos — prevents data loss if copy fails
    dest = logo_folder / safe_name
    try:
        from utils.path_safety import assert_inside
        assert_inside(dest, logo_folder)
    except Exception as escape_exc:
        logger.warning(
            'copy_logo: path escape attempt "%s" for case #%d: %s',
            src.name, case_id, escape_exc,
        )
        return None
    # CLI-12 FIX (2026-04-17): copy to .tmp then atomically os.replace
    # so a failed or partial copy cannot destroy an existing valid logo
    # at the destination path. Before this fix, shutil.copy2 opened the
    # dest with 'wb' (truncating) and a mid-write ENOSPC/permission
    # failure left dest as a short corrupt file while the user's
    # original logo was gone — irrecoverable without a backup.
    tmp_dest = logo_folder / (safe_name + '.tmp')
    try:
        shutil.copy2(src, tmp_dest)
        os.replace(tmp_dest, dest)
    except Exception as exc:
        # Clean up tmp if it exists; leave the OLD dest untouched.
        # Issue 016 FIX (2026-04-18): retry via shared helper so an
        # SMB oplock that briefly blocks the unlink does not leak a
        # ``.tmp`` onto the user's share.
        _unlink_with_smb_retry(tmp_dest, context='copy_logo tmp cleanup')
        logger.error('Failed to copy logo for case #%d: %s', case_id, exc)
        return None

    # Remove old logo files (only one logo allowed) — skip the file we just copied
    # Issue 016 FIX (2026-04-18): same retry helper — a stale old logo
    # locked by Explorer preview used to linger as "ghost" logo next to
    # the new one in the case folder.
    for old in logo_folder.iterdir():
        if old.is_file() and old.name != dest.name:
            _unlink_with_smb_retry(old, context='copy_logo old-logo cleanup')
    logger.info('Logo copied "%s" → case #%d', safe_name, case_id)
    return safe_name


def get_logo_path(case_id: int) -> Path | None:
    """Return the full path to the case's logo image, or None if no logo exists."""
    logo_folder = CASE_FILES_DIR / str(case_id) / _LOGO_FOLDER_NAME
    if not logo_folder.exists():
        return None
    for f in logo_folder.iterdir():
        if f.is_file():
            return f
    return None


def copy_attachment(case_id: int, subfolder: str, src_path: str) -> str | None:
    """Copy an attachment file into a case's named subfolder.

    Replaces any existing file in the subfolder (only one file per attachment type).
    Returns the filename on success, None on failure.

    TOCTOU note: symlink check and copy are not atomic. Acceptable for a
    single-user desktop app where file selection comes from a trusted native
    file dialog.

    Args:
        case_id: The case ID.
        subfolder: Subfolder name (e.g. 'receipts_certificates', 'ip_office_extract').
        src_path: Absolute path to the source file.
    """
    src = Path(src_path)
    if not src.is_file():
        logger.error('copy_attachment: file not found: %s', src_path)
        return None
    if src.is_symlink():
        logger.warning('copy_attachment: rejected symlink: %s', src_path)
        return None
    file_size = src.stat().st_size
    if file_size > _MAX_FILE_SIZE_BYTES:
        logger.error('copy_attachment: file too large (%d bytes): %s', file_size, src_path)
        return None
    # Batch 08 / Snake.md 7.2: subfolder validation via shared allowlist
    # regex. The previous check only looked at '..' and path separators,
    # missing NTFS ADS colons ('logo:evil') and NUL-byte injection
    # through SMB drivers. The new predicate accepts Unicode word
    # characters + safe separators and rejects everything else.
    from utils.path_safety import is_safe_subfolder_name
    if not is_safe_subfolder_name(subfolder):
        logger.error('copy_attachment: invalid subfolder name: %r', subfolder)
        return None

    case_root = get_case_folder(case_id).resolve()
    attachment_folder = get_case_folder(case_id) / subfolder
    # Resolve symlinks and verify the target stays within the case folder.
    # Using the cached ``case_root`` avoids a second round-trip through
    # get_case_folder (which itself calls ``resolve``).
    resolved = attachment_folder.resolve()
    try:
        resolved.relative_to(case_root)
    except ValueError:
        logger.error('copy_attachment: path traversal detected — %s escapes %s', resolved, case_root)
        return None
    attachment_folder.mkdir(exist_ok=True)

    # Batch 08 / Snake.md 7.1: same filename sanitiser as copy_files/copy_logo.
    try:
        from utils.path_safety import sanitize_user_filename, UnsafeFilenameError
        safe_name = sanitize_user_filename(src.name)
    except UnsafeFilenameError as sanitise_exc:
        logger.warning(
            'copy_attachment: rejected unsafe filename "%s" for case #%d: %s',
            src.name, case_id, sanitise_exc,
        )
        return None

    # Copy new file first, THEN remove old attachments — prevents data loss if copy fails
    dest = attachment_folder / safe_name
    try:
        from utils.path_safety import assert_inside
        assert_inside(dest, attachment_folder)
    except Exception as escape_exc:
        logger.warning(
            'copy_attachment: path escape attempt "%s" for case #%d: %s',
            src.name, case_id, escape_exc,
        )
        return None
    # BUG-07 FIX: copy to .tmp then os.replace — same CLI-12 pattern already
    # used by copy_logo. Writing directly to `dest` opens it with O_TRUNC and
    # a mid-copy failure (ENOSPC, SMB drop, antivirus lock) would leave the
    # destination truncated while the user's original attachment was gone,
    # irrecoverable without a backup. The stale-leftover cleanup loop below
    # removes any `.tmp` by virtue of `old.name != dest.name`.
    tmp_dest = attachment_folder / (safe_name + '.tmp')
    try:
        shutil.copy2(src, tmp_dest)
        # FM-02 FIX (2026-04-17): retry the atomic rename a few times
        # with a short back-off. On Windows, ``os.replace`` fails with
        # ``PermissionError`` whenever Explorer / antivirus briefly
        # holds a handle on ``dest`` — that window is typically under
        # a second, so three retries at 0.2s / 0.4s / 0.8s cover the
        # common case without adding meaningful latency to the happy
        # path.
        _last_replace_exc: Exception | None = None
        for _attempt in range(3):
            try:
                os.replace(tmp_dest, dest)
                _last_replace_exc = None
                break
            except PermissionError as _pexc:
                _last_replace_exc = _pexc
                import time as _tm
                _tm.sleep(0.2 * (2 ** _attempt))
        if _last_replace_exc is not None:
            raise _last_replace_exc
    except Exception as exc:
        # FM-02 FIX (2026-04-17) → generalised in Issue 016 FIX
        # (2026-04-18). The previously-inlined retry loop is now
        # ``_unlink_with_smb_retry``; every cleanup unlink in this
        # module uses the same discipline.
        _unlink_with_smb_retry(
            tmp_dest, context='copy_attachment .tmp cleanup',
        )
        logger.error('Failed to copy attachment for case #%d/%s: %s', case_id, subfolder, exc)
        return None

    # Remove old attachment files — skip the file we just copied
    # Issue 016 FIX (2026-04-18): retry so an SMB oplock on an old
    # attachment does not leave "ghost" siblings next to the new copy.
    for old in attachment_folder.iterdir():
        if old.is_file() and old.name != dest.name:
            _unlink_with_smb_retry(
                old, context='copy_attachment old-attachment cleanup',
            )
    logger.info('Attachment copied "%s" → case #%d/%s', safe_name, case_id, subfolder)
    return safe_name


def get_attachment_path(case_id: int, subfolder: str) -> Path | None:
    """Return the full path to an attachment file in a case's subfolder, or None.

    Args:
        case_id: The case ID.
        subfolder: Subfolder name (e.g. 'receipts_certificates', 'ip_office_extract').
    """
    attachment_folder = CASE_FILES_DIR / str(case_id) / subfolder
    if not attachment_folder.exists():
        return None
    for f in attachment_folder.iterdir():
        if f.is_file():
            return f
    return None


def list_files(case_id: int) -> list[Path]:
    """Return a list of file paths in a case folder.

    Returns an empty list if the folder does not exist.
    Does NOT create the folder.
    """
    folder = CASE_FILES_DIR / str(case_id)
    if not folder.exists():
        return []
    return sorted(f for f in folder.iterdir() if f.is_file())


def get_file_count(case_id: int) -> int:
    """Return the number of files in a case folder.

    Returns 0 if the folder does not exist.
    Does NOT create the folder.
    """
    folder = CASE_FILES_DIR / str(case_id)
    if not folder.exists():
        return 0
    return sum(1 for f in folder.iterdir() if f.is_file())


# Maximum folder size in bytes before a warning is logged (100 MB)
_MAX_FOLDER_SIZE_BYTES: int = 100 * 1024 * 1024


def get_folder_size(case_id: int) -> int:
    """Return the total size (in bytes) of all files in a case folder.

    Uses rglob to include files in subdirectories (logo/, attachments/).
    Returns 0 if the folder does not exist.
    """
    folder = CASE_FILES_DIR / str(case_id)
    if not folder.exists():
        return 0
    return sum(f.stat().st_size for f in folder.rglob('*') if f.is_file())


def check_folder_size_warning(case_id: int) -> str | None:
    """Check if a case folder exceeds the size limit.

    Returns a warning message string if the folder exceeds _MAX_FOLDER_SIZE_BYTES,
    or None if within limits.
    """
    size = get_folder_size(case_id)
    if size > _MAX_FOLDER_SIZE_BYTES:
        size_mb = size / (1024 * 1024)
        limit_mb = _MAX_FOLDER_SIZE_BYTES / (1024 * 1024)
        msg = f'Case #{case_id} file folder is {size_mb:.1f} MB (limit: {limit_mb:.0f} MB)'
        logger.warning(msg)
        return msg
    return None


def cleanup_orphaned_folders(valid_case_ids: set[int]) -> tuple[int, int]:
    """Delete case_files folders whose case_id no longer exists in the DB.

    Compares folder names (numeric) under CASE_FILES_DIR against the
    provided set of valid case IDs. Removes folders that have no
    corresponding case.

    The caller is responsible for providing the set of IDs — this function
    does not access the database (keeping file_manager DB-free).

    F-014 (2026-04-22): previously returned only ``removed`` which hid
    partial failures from operators — a run that removed 5 folders
    and failed on 3 looked identical in the scheduler's INFO log to
    a clean 5-of-5 run. The per-folder failures WERE logged at
    WARNING, but there was no aggregate signal, so chronic Explorer /
    AV grip on a single folder was invisible unless someone grepped
    and counted lines across runs.

    Return value is now ``(removed, failed)`` so the caller can:
      * surface an aggregate WARNING + event_bus signal when
        ``failed > 0``,
      * distinguish "no orphans to remove" from "orphans remain
        because we could not remove them this pass."

    Args:
        valid_case_ids: Set of all case IDs currently in the database,
            including soft-deleted (tombstoned) rows. Folders whose id
            is NOT in this set are treated as orphans (subject to the
            5-minute age guard below).

    Returns:
        ``(removed, failed)`` — count of folders successfully removed
        and count of orphan-eligible folders whose removal raised an
        exception this pass. ``attempted == removed + failed``.
    """
    if not CASE_FILES_DIR.exists():
        return (0, 0)

    removed = 0
    failed = 0
    for entry in CASE_FILES_DIR.iterdir():
        if not entry.is_dir():
            continue
        try:
            folder_id = int(entry.name)
        except ValueError:
            # Non-numeric folder name — skip (not a case folder)
            continue
        if folder_id not in valid_case_ids:
            # F-028 audit fix: only delete folders older than 5 minutes to
            # avoid racing with a concurrent insert that just created both
            # the case and its file folder.
            # Batch 08 / Snake.md 7.22: directory mtime on Windows gets
            # bumped every time a file inside changes, so a busy orphan
            # (e.g. incoming attachments that arrived after DB delete)
            # would LOOK young and never get reaped. We now prefer the
            # directory's ``ctime`` (creation time on Windows) which is
            # immutable post-creation. Falls back to mtime on platforms
            # where ctime is "inode change time" (POSIX).
            try:
                import time as _time
                import sys as _sys
                st = entry.stat()
                if _sys.platform == 'win32':
                    folder_age = _time.time() - st.st_ctime
                else:
                    folder_age = _time.time() - st.st_mtime
                if folder_age < 300:
                    logger.debug(
                        'cleanup_orphaned_folders: skipping %s (age=%.0fs < 300s)',
                        entry.name, folder_age,
                    )
                    continue
            except OSError:
                continue
            try:
                shutil.rmtree(entry)
                logger.info('cleanup_orphaned_folders: removed orphaned folder %s', entry.name)
                removed += 1
            except Exception as exc:
                logger.warning('cleanup_orphaned_folders: failed to remove %s: %s', entry.name, exc)
                failed += 1
    if removed:
        logger.info('cleanup_orphaned_folders: removed %d orphaned folder(s)', removed)
    if failed:
        # F-014 aggregate signal: a per-folder WARNING fires above for
        # each failure, but those are easy to miss in a busy log. This
        # summary line gives operators a single grep-able signal with
        # the attempted/removed/failed ratio so chronic OS-grip issues
        # surface at a glance.
        logger.warning(
            'cleanup_orphaned_folders: %d folder(s) could not be '
            'removed this pass (attempted=%d, removed=%d, failed=%d) '
            '— likely transient Explorer / AV / SMB grip; will retry '
            'on next reconciliation pass',
            failed, removed + failed, removed, failed,
        )
    return (removed, failed)
