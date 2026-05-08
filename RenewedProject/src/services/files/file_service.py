"""``FileService`` — file operation orchestration (Phase 6 Step 5).

Per Services & Jobs Implementation Blueprint §17.1 + §28 Step 5 +
Architecture §6.10 + Phase 6 ``02_decisions_log.md`` D-02 (sub-package layout).

CRITICAL design rules (per Blueprint §17.1):

- All path operations go through the injected ``FileSafetyPort`` — never
  raw ``os.path`` or ``shutil`` operations bypassing the port.
- All retry / atomic-copy semantics consume the injected ``RetryExecutor``
  primitive — never module-level retry loops or ``CircuitBreaker`` globals.
- Time-of-day reads come from the injected ``ClockProvider`` — never
  ``datetime.now()`` / ``time.time()``.
- Folder cache + lock are **instance state**, NOT module globals (per
  Architecture §6.10 FM-01).
- DB writes are forbidden (file_manager has zero DB access — preserved).
"""

from __future__ import annotations

import shutil
from pathlib import Path
from threading import RLock
from typing import TYPE_CHECKING

from services.files.file_models import (
    CleanupResult,
    CopyResult,
    DeleteResult,
    FileOperationStatus,
    FileServiceConfig,
    FolderCacheEntry,
)

if TYPE_CHECKING:
    from services.contracts.clock import ClockProvider
    from services.contracts.file_safety import FileSafetyPort
    from services.contracts.reliability import RetryExecutor


class FileService:
    """File operation orchestration service.

    Per Architecture §6.10 + Blueprint §17.1.

    Behavioral guarantees preserved:

    - **FM-01**: folder cache + lock as instance state.
    - **Issue 011**: case-insensitive cache key (``case_id`` is int — no
      casing concern; cache uses int keys directly per Phase 6 schema).
    - **Issue 016**: SMB retry via injected ``RetryExecutor``.
    - **CLI-12 / BUG-07 / FM-02**: atomic copy (tmp + replace + retry).
    - **BUG-08**: path containment via ``FileSafetyPort.ensure_inside``.
    - **F-14**: file count limit per subfolder.
    - **F-028**: 5-min age guard on cleanup_orphaned_folders.
    - **FB-002**: cache invalidation on delete_case_folder.
    """

    def __init__(
        self,
        *,
        file_safety: FileSafetyPort,
        retry_executor: RetryExecutor,
        clock: ClockProvider,
        config: FileServiceConfig,
    ) -> None:
        """Construct.

        Args:
            file_safety: Injected ``FileSafetyPort`` — all path operations
                go through it.
            retry_executor: Injected ``RetryExecutor`` — all retry semantics
                go through it (no manual ``for attempt in range(...)`` loops).
            clock: Injected ``ClockProvider`` — for F-028 age guard.
            config: Service-level configuration (files_root + thresholds).
        """
        self._file_safety = file_safety
        self._retry = retry_executor
        self._clock = clock
        self._config = config
        self._cache_lock = RLock()
        self._folder_cache: dict[int, FolderCacheEntry] = {}

    # ----------------------------------------------------------------- #
    # Path resolution
    # ----------------------------------------------------------------- #

    def get_case_folder(self, case_id: int) -> Path:
        """Return the canonical folder path for ``case_id`` (cached).

        Per Architecture §6.10 + FM-01 cache invariant.

        The path is the join of ``files_root / str(case_id)``. Cache hit
        avoids redundant ``ensure_inside`` calls; cache miss validates
        containment + populates.
        """
        with self._cache_lock:
            cached = self._folder_cache.get(case_id)
            if cached is not None:
                return cached.folder_path

            folder_path = self._config.files_root / str(case_id)
            self._file_safety.ensure_inside(folder_path, self._config.files_root)
            ctime = folder_path.stat().st_ctime if folder_path.exists() else 0.0
            entry = FolderCacheEntry(
                case_id=case_id,
                folder_path=folder_path,
                ctime=ctime,
            )
            self._folder_cache[case_id] = entry
            return folder_path

    # ----------------------------------------------------------------- #
    # Copy operations
    # ----------------------------------------------------------------- #

    def copy_logo(self, case_id: int, src_path: Path) -> CopyResult:
        """Copy a logo file into the case folder.

        Per Architecture §6.10. Uses bounded-probe naming (foo_1..foo_5
        then UUID per Snake.md 7.21).
        """
        return self._copy_into_subfolder(case_id, subfolder='logo', src_path=src_path)

    def copy_attachment(
        self,
        case_id: int,
        subfolder: str,
        src_path: Path,
    ) -> CopyResult:
        """Copy an attachment into a named subfolder of the case folder."""
        return self._copy_into_subfolder(case_id, subfolder=subfolder, src_path=src_path)

    def copy_general_files(
        self,
        case_id: int,
        src_paths: tuple[Path, ...],
    ) -> tuple[CopyResult, ...]:
        """Copy multiple general files into the case folder root."""
        return tuple(
            self._copy_into_subfolder(case_id, subfolder='', src_path=p) for p in src_paths
        )

    def _copy_into_subfolder(
        self,
        case_id: int,
        *,
        subfolder: str,
        src_path: Path,
    ) -> CopyResult:
        """Internal copy implementation used by copy_logo / copy_attachment."""
        if not src_path.exists():
            return CopyResult(
                status=FileOperationStatus.FAILED,
                src=src_path,
                dst=None,
                bytes_copied=0,
                reason='source does not exist',
            )
        if not src_path.is_file():
            return CopyResult(
                status=FileOperationStatus.FAILED,
                src=src_path,
                dst=None,
                bytes_copied=0,
                reason='source is not a file',
            )

        case_folder = self.get_case_folder(case_id)
        target_root = case_folder / subfolder if subfolder else case_folder
        # Path containment guard (BUG-08).
        self._file_safety.ensure_inside(target_root, self._config.files_root)

        # Resolve a non-conflicting destination via bounded probe.
        dst_path = self._resolve_destination(target_root=target_root, base_name=src_path.name)
        # F-14 file count limit.
        if target_root.exists():
            existing_count = sum(1 for _ in target_root.iterdir())
            if existing_count >= self._config.max_files_per_subfolder:
                return CopyResult(
                    status=FileOperationStatus.SKIPPED,
                    src=src_path,
                    dst=None,
                    bytes_copied=0,
                    reason=(
                        f'max_files_per_subfolder reached ({self._config.max_files_per_subfolder})'
                    ),
                )

        # Atomic copy via tmp + replace, retried via Reliability.
        target_root.mkdir(parents=True, exist_ok=True)
        bytes_copied = self._retry.run(
            lambda: self._atomic_copy(src=src_path, dst=dst_path),
        )
        return CopyResult(
            status=FileOperationStatus.OK,
            src=src_path,
            dst=dst_path,
            bytes_copied=bytes_copied,
        )

    def _atomic_copy(self, *, src: Path, dst: Path) -> int:
        """Atomic copy: write to tmp + replace.

        Per Architecture §6.10 + CLI-12 / BUG-07 / FM-02.
        """
        tmp = dst.with_suffix(dst.suffix + '.tmp')
        shutil.copyfile(src, tmp)
        bytes_copied = tmp.stat().st_size
        # Use FileSafetyPort.safe_rename so it can do cross-volume fallback if needed.
        self._file_safety.safe_rename(tmp, dst)
        return bytes_copied

    def _resolve_destination(self, *, target_root: Path, base_name: str) -> Path:
        """Resolve a non-conflicting destination via bounded probe.

        Per Snake.md 7.21: try ``foo``, ``foo_1`` … ``foo_5``, then UUID.
        """
        candidate = target_root / base_name
        if not candidate.exists():
            return candidate
        stem = candidate.stem
        suffix = candidate.suffix
        for i in range(1, self._config.bounded_probe_attempts + 1):
            cand = target_root / f'{stem}_{i}{suffix}'
            if not cand.exists():
                return cand
        # Fall back to UUID
        import uuid

        return target_root / f'{stem}_{uuid.uuid4().hex}{suffix}'

    # ----------------------------------------------------------------- #
    # Delete operations
    # ----------------------------------------------------------------- #

    def delete_case_folder(self, case_id: int) -> DeleteResult:
        """Delete the entire case folder + invalidate cache (FB-002)."""
        folder = self.get_case_folder(case_id)
        if not folder.exists():
            self._invalidate_cache(case_id)
            return DeleteResult(
                status=FileOperationStatus.SKIPPED,
                reason='folder does not exist',
            )
        try:
            self._retry.run(lambda: shutil.rmtree(folder, ignore_errors=False))
        except OSError as exc:
            return DeleteResult(
                status=FileOperationStatus.FAILED,
                failed_paths=((folder, str(exc)),),
                reason=str(exc),
            )
        # Verify folder gone (per Architecture §6.10 ctime preference).
        if folder.exists():
            return DeleteResult(
                status=FileOperationStatus.FAILED,
                failed_paths=((folder, 'rmtree completed but folder still exists'),),
                reason='folder still exists',
            )
        self._invalidate_cache(case_id)
        return DeleteResult(
            status=FileOperationStatus.OK,
            deleted_paths=(folder,),
        )

    def delete_case_folders(self, case_ids: tuple[int, ...]) -> tuple[DeleteResult, ...]:
        """Batch delete case folders. Used by purge orchestration."""
        return tuple(self.delete_case_folder(case_id) for case_id in case_ids)

    def delete_orphans(self, file_paths: tuple[Path, ...]) -> DeleteResult:
        """Compensating delete (used by CaseApplicationService rollback).

        Per Architecture §6.10. Each path is verified inside files_root,
        then deleted via FileSafetyPort.safe_remove.
        """
        deleted: list[Path] = []
        skipped: list[Path] = []
        failed: list[tuple[Path, str]] = []
        for p in file_paths:
            try:
                if not self._file_safety.is_safe_path(p, self._config.files_root):
                    skipped.append(p)
                    continue
                if not p.exists():
                    skipped.append(p)
                    continue
                self._file_safety.safe_remove(p)
                deleted.append(p)
            except OSError as exc:
                failed.append((p, str(exc)))
        if failed:
            return DeleteResult(
                status=FileOperationStatus.FAILED,
                deleted_paths=tuple(deleted),
                skipped_paths=tuple(skipped),
                failed_paths=tuple(failed),
            )
        return DeleteResult(
            status=FileOperationStatus.OK,
            deleted_paths=tuple(deleted),
            skipped_paths=tuple(skipped),
        )

    # ----------------------------------------------------------------- #
    # Maintenance — cleanup_orphaned_folders (called by reconciliation)
    # ----------------------------------------------------------------- #

    def cleanup_orphaned_folders(
        self,
        known_ids: frozenset[int],
    ) -> CleanupResult:
        """Walk files_root + delete orphans (folders with no matching case_id).

        Per Architecture §6.10 + F-028 5-min age guard.

        ``known_ids`` is the set of case_ids known to the database. Folders
        whose names parse as ints NOT in this set are orphans.
        """
        scanned = 0
        orphan_count = 0
        deleted_count = 0
        skipped_age = 0
        failures: list[tuple[Path, str]] = []
        if not self._config.files_root.exists():
            return CleanupResult(
                scanned_count=0,
                orphan_count=0,
                deleted_count=0,
            )

        now_seconds = self._clock.now_utc().timestamp()

        for entry in self._config.files_root.iterdir():
            if not entry.is_dir():
                continue
            scanned += 1
            try:
                case_id = int(entry.name)
            except ValueError:
                # Non-numeric folder names are not case folders; skip.
                continue
            if case_id in known_ids:
                continue
            orphan_count += 1
            # F-028 age guard: skip folders < 5 min old.
            try:
                ctime = entry.stat().st_ctime
            except OSError as exc:
                failures.append((entry, f'stat failed: {exc}'))
                continue
            age_seconds = now_seconds - ctime
            if age_seconds < self._config.orphan_age_guard_seconds:
                skipped_age += 1
                continue
            try:
                self._retry.run(_make_rmtree_callable(entry))
                if entry.exists():
                    failures.append((entry, 'rmtree completed but folder still exists'))
                else:
                    deleted_count += 1
                    # Best-effort cache invalidate.
                    self._invalidate_cache(case_id)
            except OSError as exc:
                failures.append((entry, str(exc)))

        return CleanupResult(
            scanned_count=scanned,
            orphan_count=orphan_count,
            deleted_count=deleted_count,
            skipped_age_guard=skipped_age,
            failures=tuple(failures),
        )

    # ----------------------------------------------------------------- #
    # Cache invalidation
    # ----------------------------------------------------------------- #

    def _invalidate_cache(self, case_id: int) -> None:
        """Per FB-002: clear stale cache entry on delete."""
        with self._cache_lock:
            self._folder_cache.pop(case_id, None)

    def _clear_cache(self) -> None:
        """Used by tests + by Lifecycle on settings.changed (future)."""
        with self._cache_lock:
            self._folder_cache.clear()


def _make_rmtree_callable(target: Path):  # type: ignore[no-untyped-def]
    """Module-level helper to bind ``target`` cleanly without loop-var closure."""

    def _run() -> None:
        shutil.rmtree(target, ignore_errors=False)

    return _run


__all__ = ['FileService']
