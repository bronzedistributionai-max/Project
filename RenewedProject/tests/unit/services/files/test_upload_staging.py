"""Tests for Sub-phase 6c UploadStagingService (Step 16).

Per Phase 6 ``02_decisions_log.md`` D-02 + D-06 + Architecture §13.19 +
TW-03 (3-layer defense: state-file gate + hard-timeout + heartbeat).
"""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from business_logic.contracts.clock import FrozenClockProvider
from services.files import (
    StagingConfig,
    StagingState,
    UploadStagingService,
)


class _NoopFileSafety:
    def ensure_inside(self, path, root):
        pass

    def is_safe_path(self, path, root):
        return True

    def atomic_write(self, path, content):
        tmp = path.with_suffix(path.suffix + '.tmp')
        tmp.write_bytes(content)
        os.replace(tmp, path)

    def safe_remove(self, path):
        if path.exists():
            path.unlink()

    def safe_rename(self, src, dst):
        os.replace(src, dst)


@pytest.fixture
def staging_root(tmp_path: Path) -> Path:
    root = tmp_path / 'staging'
    root.mkdir()
    return root


@pytest.fixture
def now_clock() -> FrozenClockProvider:
    """Real-time clock: returns "now" (UTC midnight today)."""
    from datetime import date

    return FrozenClockProvider(anchor_date=date.today())


def _make_service(
    *, clock: FrozenClockProvider, config: StagingConfig | None = None
) -> UploadStagingService:
    return UploadStagingService(
        file_safety=_NoopFileSafety(),
        clock=clock,
        config=config or StagingConfig(),
    )


# ----------------------------------------------------------------- #
# State-file operations
# ----------------------------------------------------------------- #


class TestStagingStateOperations:
    def test_read_state_returns_orphaned_when_missing(self, tmp_path, now_clock):
        svc = _make_service(clock=now_clock)
        folder = tmp_path / 'folder'
        folder.mkdir()
        # No state file → ORPHANED.
        assert svc.read_state(folder) == StagingState.ORPHANED

    def test_transition_state_atomic_write(self, tmp_path, now_clock):
        svc = _make_service(clock=now_clock)
        folder = tmp_path / 'folder'
        folder.mkdir()
        svc.transition_state(folder, StagingState.PENDING)
        assert (folder / '.state').read_text() == 'pending'
        svc.transition_state(folder, StagingState.ACTIVE)
        assert svc.read_state(folder) == StagingState.ACTIVE

    def test_invalid_state_text_returns_orphaned(self, tmp_path, now_clock):
        svc = _make_service(clock=now_clock)
        folder = tmp_path / 'folder'
        folder.mkdir()
        (folder / '.state').write_text('garbage_value')
        assert svc.read_state(folder) == StagingState.ORPHANED


# ----------------------------------------------------------------- #
# stage_for_upload
# ----------------------------------------------------------------- #


class TestStageForUpload:
    def test_creates_staging_dir_with_pending_state(self, tmp_path, now_clock):
        svc = _make_service(clock=now_clock)
        local = tmp_path / 'src.txt'
        local.write_bytes(b'X')
        target = tmp_path / 'final' / 'src.txt'
        target.parent.mkdir(parents=True, exist_ok=True)
        staged = svc.stage_for_upload(local, target)
        assert staged.staging_dir.exists()
        assert svc.read_state(staged.staging_dir) == StagingState.PENDING


# ----------------------------------------------------------------- #
# 3-layer cleanup defense (TW-03 — Architecture §13.19)
# ----------------------------------------------------------------- #


class TestThreeLayerCleanup:
    def test_layer2_skip_under_hard_timeout_floor(self, staging_root, now_clock) -> None:
        """Layer 2 — hard-timeout floor is the CORRECTNESS guarantee.

        A folder under ``max_upload_duration_seconds`` is NEVER cleaned up,
        even if its state file is missing or its heartbeat is stale.
        """
        # Use real-time clock; folder is "now-ish" so age << max_duration.
        from datetime import date as _date

        # FrozenClockProvider returns midnight UTC today; freshly-created
        # folders have ctime "now" which is after midnight → age is
        # negative (under timeout floor → skip).
        svc = _make_service(
            clock=FrozenClockProvider(anchor_date=_date.today()),
            config=StagingConfig(max_upload_duration_seconds=3600),
        )
        orphan = staging_root / '.staging_orphan'
        orphan.mkdir()
        # No state file → would be ORPHANED if past timeout, but layer 2
        # blocks cleanup since the folder is fresh.
        result = svc.cleanup_orphans(staging_root)
        assert result.scanned == 1
        assert result.cleaned == 0
        assert result.skipped_under_timeout == 1
        assert orphan.exists()

    def test_layer3_skip_active_state(self, staging_root, now_clock) -> None:
        """Layer 3 — state-file gate: ACTIVE state is never cleaned up."""
        # Pin clock far in the future so age guard passes.
        future_clock = FrozenClockProvider(
            anchor_date=(datetime.now(UTC) + timedelta(days=365)).date()
        )
        svc = _make_service(
            clock=future_clock,
            config=StagingConfig(max_upload_duration_seconds=60),
        )
        active = staging_root / '.staging_active'
        active.mkdir()
        svc.transition_state(active, StagingState.ACTIVE)
        result = svc.cleanup_orphans(staging_root)
        # Past the hard-timeout floor BUT state is ACTIVE → skip.
        assert result.cleaned == 0
        assert result.skipped_active >= 1
        assert active.exists()

    def test_layer1_skip_fresh_heartbeat(self, staging_root, now_clock) -> None:
        """Layer 1 — heartbeat fast-path: fresh state-file mtime → skip."""
        # Pin clock far in the future so age guard passes.
        future_clock = FrozenClockProvider(
            anchor_date=(datetime.now(UTC) + timedelta(days=365)).date()
        )
        # Heartbeat threshold = 60s. We touch the state file just now (fresh
        # mtime), so even though state value is ORPHANED, the heartbeat
        # fast-path should skip it.
        svc = _make_service(
            clock=future_clock,
            config=StagingConfig(
                max_upload_duration_seconds=60,
                heartbeat_threshold_seconds=999_999_999,  # Always fresh.
            ),
        )
        folder = staging_root / '.staging_orphan'
        folder.mkdir()
        # State value is still default (missing → ORPHANED), but write
        # the state file with a fresh mtime.
        (folder / '.state').write_text(StagingState.ORPHANED.value)
        result = svc.cleanup_orphans(staging_root)
        # Fresh heartbeat → skip.
        assert result.cleaned == 0
        assert result.skipped_active >= 1

    def test_truly_orphaned_folder_is_cleaned(
        self,
        staging_root,
    ) -> None:
        """All 3 layers cleared → cleanup proceeds."""
        # Pin clock far in the future so age guard passes (Layer 2 cleared).
        future_clock = FrozenClockProvider(
            anchor_date=(datetime.now(UTC) + timedelta(days=365)).date()
        )
        # No state file (so state.value == ORPHANED, Layer 3 cleared).
        # No heartbeat (no state file → no fresh mtime, Layer 1 cleared).
        svc = _make_service(
            clock=future_clock,
            config=StagingConfig(
                max_upload_duration_seconds=60,
                heartbeat_threshold_seconds=60,
            ),
        )
        orphan = staging_root / '.staging_orphan'
        orphan.mkdir()
        # Don't write a state file; folder is truly orphaned.
        result = svc.cleanup_orphans(staging_root)
        assert result.scanned == 1
        assert result.cleaned == 1
        assert not orphan.exists()

    def test_cleanup_returns_zero_when_root_does_not_exist(self, tmp_path, now_clock) -> None:
        svc = _make_service(clock=now_clock)
        missing = tmp_path / 'no-such-root'
        result = svc.cleanup_orphans(missing)
        assert result.scanned == 0
        assert result.cleaned == 0
