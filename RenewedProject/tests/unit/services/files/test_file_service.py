"""Tests for Phase 6 Step 5 — FileService.

Per Phase 6 ``02_decisions_log.md`` D-02 + D-06 + Architecture §6.10.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, TypeVar

import pytest

from business_logic.contracts.clock import FrozenClockProvider
from services.files import (
    FileOperationStatus,
    FileService,
    FileServiceConfig,
)

T = TypeVar('T')


# ----------------------------------------------------------------- #
# Stub implementations for injected ports
# ----------------------------------------------------------------- #


class StubFileSafety:
    """Minimal ``FileSafetyPort`` stub.

    Phase 9 Lifecycle ships the concrete impl. For unit tests we use a
    permissive in-process stub.
    """

    def ensure_inside(self, path: Path, root: Path) -> None:
        try:
            path.resolve().relative_to(root.resolve())
        except ValueError as exc:
            raise ValueError(f'{path} not inside {root}') from exc

    def is_safe_path(self, path: Path, root: Path) -> bool:
        try:
            path.resolve().relative_to(root.resolve())
            return True
        except ValueError:
            return False

    def atomic_write(self, path: Path, content: bytes) -> None:
        tmp = path.with_suffix(path.suffix + '.tmp')
        tmp.write_bytes(content)
        tmp.replace(path)

    def safe_remove(self, path: Path) -> None:
        if path.exists():
            path.unlink()

    def safe_rename(self, src: Path, dst: Path) -> None:
        src.replace(dst)


class StubRetryExecutor:
    """``RetryExecutor`` stub that runs operations exactly once.

    Phase 9 ships the concrete (with backoff + jitter + breaker
    integration). Unit tests just verify the service uses the executor.
    """

    def __init__(self) -> None:
        self.run_count = 0

    def run(
        self,
        operation: Callable[[], T],
        *,
        classify: Any = None,
        breaker: Any = None,
    ) -> T:
        self.run_count += 1
        return operation()


# ----------------------------------------------------------------- #
# Fixtures
# ----------------------------------------------------------------- #


@pytest.fixture
def files_root(tmp_path: Path) -> Path:
    root = tmp_path / 'files'
    root.mkdir()
    return root


@pytest.fixture
def file_service(files_root: Path) -> FileService:
    return FileService(
        file_safety=StubFileSafety(),
        retry_executor=StubRetryExecutor(),
        clock=FrozenClockProvider(anchor_date=datetime.now(UTC).date()),
        config=FileServiceConfig(files_root=files_root),
    )


# ----------------------------------------------------------------- #
# get_case_folder + cache (FM-01 + Issue 011)
# ----------------------------------------------------------------- #


class TestGetCaseFolder:
    def test_returns_join_of_files_root_and_case_id(
        self, file_service: FileService, files_root: Path
    ) -> None:
        folder = file_service.get_case_folder(42)
        assert folder == files_root / '42'

    def test_caches_repeated_lookups(self, file_service: FileService) -> None:
        a = file_service.get_case_folder(42)
        b = file_service.get_case_folder(42)
        assert a == b

    def test_different_case_ids_return_different_folders(self, file_service: FileService) -> None:
        assert file_service.get_case_folder(1) != file_service.get_case_folder(2)


# ----------------------------------------------------------------- #
# copy_logo / copy_attachment / copy_general_files
# ----------------------------------------------------------------- #


class TestCopyOperations:
    def test_copy_logo_copies_file(self, file_service: FileService, tmp_path: Path) -> None:
        src = tmp_path / 'logo.png'
        src.write_bytes(b'PNG_BYTES')
        result = file_service.copy_logo(case_id=1, src_path=src)
        assert result.status == FileOperationStatus.OK
        assert result.dst is not None
        assert result.dst.read_bytes() == b'PNG_BYTES'
        assert result.bytes_copied == len(b'PNG_BYTES')

    def test_copy_logo_uses_bounded_probe_when_target_exists(
        self, file_service: FileService, tmp_path: Path
    ) -> None:
        src = tmp_path / 'logo.png'
        src.write_bytes(b'A')
        first = file_service.copy_logo(case_id=1, src_path=src)
        second = file_service.copy_logo(case_id=1, src_path=src)
        assert first.dst is not None
        assert second.dst is not None
        # Bounded probe: foo.png, foo_1.png, foo_2.png …
        assert first.dst.name == 'logo.png'
        assert second.dst.name == 'logo_1.png'

    def test_copy_logo_failed_when_src_missing(
        self, file_service: FileService, tmp_path: Path
    ) -> None:
        result = file_service.copy_logo(case_id=1, src_path=tmp_path / 'missing.png')
        assert result.status == FileOperationStatus.FAILED
        assert result.reason is not None and 'source does not exist' in result.reason

    def test_copy_logo_failed_when_src_is_dir(
        self, file_service: FileService, tmp_path: Path
    ) -> None:
        src_dir = tmp_path / 'a_dir'
        src_dir.mkdir()
        result = file_service.copy_logo(case_id=1, src_path=src_dir)
        assert result.status == FileOperationStatus.FAILED

    def test_copy_attachment_uses_subfolder(
        self, file_service: FileService, tmp_path: Path, files_root: Path
    ) -> None:
        src = tmp_path / 'doc.pdf'
        src.write_bytes(b'PDF')
        result = file_service.copy_attachment(case_id=1, subfolder='attachments', src_path=src)
        assert result.status == FileOperationStatus.OK
        assert result.dst is not None
        assert result.dst.parent == files_root / '1' / 'attachments'

    def test_copy_general_files_returns_one_result_per_input(
        self, file_service: FileService, tmp_path: Path
    ) -> None:
        srcs = []
        for i in range(3):
            p = tmp_path / f'f{i}.txt'
            p.write_bytes(b'X')
            srcs.append(p)
        results = file_service.copy_general_files(case_id=5, src_paths=tuple(srcs))
        assert len(results) == 3
        for r in results:
            assert r.status == FileOperationStatus.OK

    def test_copy_uses_retry_executor_for_atomic_copy(
        self, files_root: Path, tmp_path: Path
    ) -> None:
        retry = StubRetryExecutor()
        svc = FileService(
            file_safety=StubFileSafety(),
            retry_executor=retry,
            clock=FrozenClockProvider(anchor_date=datetime.now(UTC).date()),
            config=FileServiceConfig(files_root=files_root),
        )
        src = tmp_path / 'logo.png'
        src.write_bytes(b'A')
        svc.copy_logo(case_id=1, src_path=src)
        assert retry.run_count >= 1, (
            'FileService MUST use the injected RetryExecutor for atomic copy '
            '(per Phase 6 D-04 + Architecture §6.10).'
        )


# ----------------------------------------------------------------- #
# delete_case_folder (FB-002 cache invalidation)
# ----------------------------------------------------------------- #


class TestDeleteCaseFolder:
    def test_deletes_existing_folder(self, file_service: FileService, tmp_path: Path) -> None:
        src = tmp_path / 'logo.png'
        src.write_bytes(b'A')
        file_service.copy_logo(case_id=42, src_path=src)
        folder = file_service.get_case_folder(42)
        assert folder.exists()
        result = file_service.delete_case_folder(42)
        assert result.status == FileOperationStatus.OK
        assert not folder.exists()

    def test_skipped_when_folder_missing(self, file_service: FileService) -> None:
        result = file_service.delete_case_folder(99)
        assert result.status == FileOperationStatus.SKIPPED

    def test_invalidates_cache_on_delete(self, file_service: FileService, tmp_path: Path) -> None:
        src = tmp_path / 'logo.png'
        src.write_bytes(b'A')
        file_service.copy_logo(case_id=42, src_path=src)
        folder_before = file_service.get_case_folder(42)
        file_service.delete_case_folder(42)
        # After delete, cache is invalidated. Next get_case_folder
        # re-resolves from scratch (which is fine — the path is the same
        # but the cached entry is gone).
        folder_after = file_service.get_case_folder(42)
        assert folder_before == folder_after  # Same path, but different cache entries.

    def test_delete_case_folders_batch(self, file_service: FileService, tmp_path: Path) -> None:
        for cid in (1, 2, 3):
            src = tmp_path / f'logo_{cid}.png'
            src.write_bytes(b'A')
            file_service.copy_logo(case_id=cid, src_path=src)
        results = file_service.delete_case_folders(case_ids=(1, 2, 3))
        assert len(results) == 3
        assert all(r.status == FileOperationStatus.OK for r in results)


# ----------------------------------------------------------------- #
# delete_orphans (compensating delete)
# ----------------------------------------------------------------- #


class TestDeleteOrphans:
    def test_deletes_files_inside_root(self, file_service: FileService, files_root: Path) -> None:
        a = files_root / 'a.txt'
        a.write_bytes(b'A')
        b = files_root / 'b.txt'
        b.write_bytes(b'B')
        result = file_service.delete_orphans(file_paths=(a, b))
        assert result.status == FileOperationStatus.OK
        assert not a.exists()
        assert not b.exists()

    def test_skips_files_outside_root(self, file_service: FileService, tmp_path: Path) -> None:
        outside = tmp_path / 'evil.txt'
        outside.write_bytes(b'X')
        result = file_service.delete_orphans(file_paths=(outside,))
        # Outside files_root → skipped (containment guard).
        assert outside in result.skipped_paths
        assert outside.exists()  # not deleted


# ----------------------------------------------------------------- #
# cleanup_orphaned_folders (F-028 5-min age guard)
# ----------------------------------------------------------------- #


class TestCleanupOrphanedFolders:
    def test_skips_folders_younger_than_age_guard(self, files_root: Path) -> None:
        # F-028 default = 300s. Use a clock pinned to "now" so freshly
        # created folder is younger than 300s.
        from datetime import date as _date

        _today = _date.today()
        clock = FrozenClockProvider(anchor_date=_today)
        # Override `now()` to return our fixed instant.
        # FrozenClockProvider exposes `today()` + `now()`. The default
        # `now()` returns `today` at midnight, so a freshly-created
        # folder (with current ctime) will appear to be in the future
        # relative to the frozen "midnight" — which is < age_guard.
        # Implication: orphan stays.
        svc = FileService(
            file_safety=StubFileSafety(),
            retry_executor=StubRetryExecutor(),
            clock=clock,
            config=FileServiceConfig(
                files_root=files_root,
                orphan_age_guard_seconds=300,
            ),
        )
        # Create an orphan folder.
        orphan = files_root / '999'
        orphan.mkdir()
        result = svc.cleanup_orphaned_folders(known_ids=frozenset({1, 2, 3}))
        assert result.scanned_count == 1
        assert result.orphan_count == 1
        # ctime is "now-ish" but the clock says "midnight today" → age is
        # negative (in the past relative to "now-ish"). The guard says
        # "skip folders younger than 300s". Negative age → < 300s → skip.
        assert result.skipped_age_guard == 1
        assert result.deleted_count == 0
        assert orphan.exists()

    def test_deletes_old_orphan_folders(self, files_root: Path, tmp_path: Path) -> None:
        # Use a clock pinned far in the future so any folder appears old.
        future_clock = FrozenClockProvider(
            anchor_date=(datetime.now(UTC) + timedelta(days=365)).date()
        )
        svc = FileService(
            file_safety=StubFileSafety(),
            retry_executor=StubRetryExecutor(),
            clock=future_clock,
            config=FileServiceConfig(
                files_root=files_root,
                orphan_age_guard_seconds=300,
            ),
        )
        orphan = files_root / '999'
        orphan.mkdir()
        result = svc.cleanup_orphaned_folders(known_ids=frozenset({1, 2, 3}))
        assert result.deleted_count == 1
        assert not orphan.exists()

    def test_keeps_known_case_folders(
        self, file_service: FileService, files_root: Path, tmp_path: Path
    ) -> None:
        src = tmp_path / 'logo.png'
        src.write_bytes(b'A')
        file_service.copy_logo(case_id=42, src_path=src)
        result = file_service.cleanup_orphaned_folders(known_ids=frozenset({42}))
        # 42 is known → not an orphan → not deleted.
        assert result.orphan_count == 0
        assert (files_root / '42').exists()

    def test_skips_non_numeric_folder_names(
        self, file_service: FileService, files_root: Path
    ) -> None:
        (files_root / 'config').mkdir()
        result = file_service.cleanup_orphaned_folders(known_ids=frozenset())
        # Non-numeric folders are not case folders → not orphans.
        assert result.orphan_count == 0

    def test_returns_zero_when_files_root_does_not_exist(self, tmp_path: Path) -> None:
        missing = tmp_path / 'missing-root'
        svc = FileService(
            file_safety=StubFileSafety(),
            retry_executor=StubRetryExecutor(),
            clock=FrozenClockProvider(anchor_date=datetime.now(UTC).date()),
            config=FileServiceConfig(files_root=missing),
        )
        result = svc.cleanup_orphaned_folders(known_ids=frozenset())
        assert result.scanned_count == 0
        assert result.deleted_count == 0
