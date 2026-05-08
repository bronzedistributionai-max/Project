"""``UploadStagingService`` — staging orchestrator (Phase 6 Step 16).

Per Services & Jobs Implementation Blueprint §17.2 + Architecture §6.11 +
TW-03 (3-layer defense: state-file gate + hard-timeout + heartbeat).

CRITICAL invariants (per Architecture §13.19 + TW-03):

- **Layer 1 — heartbeat fast-path** (Manifest §4.9 mitigation):
  fresh heartbeat → ACTIVE → not eligible for cleanup.
- **Layer 2 — hard-timeout floor** (CORRECTNESS):
  even if heartbeat is stale OR state file says ACTIVE, a folder under
  ``max_upload_duration_seconds`` since creation is NEVER cleaned up.
  This guarantees no active-upload-deletion race regardless of heartbeat
  reliability.
- **Layer 3 — state-file gate** (authoritative ordering primitive):
  ``read_state(folder)`` returns the persisted state. ``transition_state``
  uses atomic `.state.tmp` + ``os.replace``.

This 3-layer defense is the resolution to the F-011 known limitation
(heartbeat alone is not sufficient; the active-upload-deletion-race
correctness invariant requires layers 2 + 3 in addition).
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from services.files.staging_models import (
    CleanupResult,
    StagedPath,
    StagingConfig,
    StagingState,
)

if TYPE_CHECKING:
    from services.contracts import ClockProvider, FileSafetyPort


class UploadStagingService:
    """Upload staging orchestrator with 3-layer defense.

    Constructor:

    - ``file_safety`` — injected ``FileSafetyPort``.
    - ``clock`` — injected ``ClockProvider``.
    - ``config`` — ``StagingConfig`` per Architecture §13.19.
    """

    def __init__(
        self,
        *,
        file_safety: FileSafetyPort,
        clock: ClockProvider,
        config: StagingConfig,
    ) -> None:
        self._fs = file_safety
        self._clock = clock
        self._config = config

    # ----------------------------------------------------------------- #
    # State file helpers (Layer 3 — authoritative ordering primitive)
    # ----------------------------------------------------------------- #

    def read_state(self, folder: Path) -> StagingState:
        """Read the persisted state from the folder.

        Returns ``ORPHANED`` if state file missing or unreadable (per
        Architecture §13.19 fail-safe semantics).
        """
        state_file = folder / '.state'
        if not state_file.exists():
            return StagingState.ORPHANED
        try:
            text = state_file.read_text(encoding='utf-8').strip()
        except OSError:
            return StagingState.ORPHANED
        try:
            return StagingState(text)
        except ValueError:
            return StagingState.ORPHANED

    def transition_state(self, folder: Path, new_state: StagingState) -> None:
        """Atomic state transition via `.state.tmp` + ``os.replace``.

        Per Architecture §13.19. ``FileSafetyPort.atomic_write`` handles
        the write-temp-rename sequence.
        """
        state_file = folder / '.state'
        self._fs.atomic_write(state_file, new_state.value.encode('utf-8'))

    # ----------------------------------------------------------------- #
    # Stage operations
    # ----------------------------------------------------------------- #

    def stage_for_upload(
        self,
        local_path: Path,
        target_dir: Path,
    ) -> StagedPath:
        """Create a staging directory for a file slated for upload.

        Per Architecture §13.19 lifecycle: PENDING → ACTIVE during write.

        ``local_path`` is the source file. ``target_dir`` is the final
        destination after commit. The staging directory is `target_dir.parent
        / f'.staging_{target_dir.name}'`.
        """
        staging_dir = target_dir.parent / f'.staging_{target_dir.name}'
        staging_dir.mkdir(parents=True, exist_ok=True)
        # Initialize state to PENDING.
        self.transition_state(staging_dir, StagingState.PENDING)
        return StagedPath(
            staging_dir=staging_dir,
            target_dir=target_dir,
            state_file=staging_dir / '.state',
        )

    def is_already_staged(self, path: Path) -> bool:
        """Quick existence check (used by callers to short-circuit)."""
        return path.exists() and self.read_state(path) != StagingState.ORPHANED

    # ----------------------------------------------------------------- #
    # 3-layer cleanup
    # ----------------------------------------------------------------- #

    def cleanup_orphans(
        self,
        staging_root: Path,
    ) -> CleanupResult:
        """Walk staging_root + delete orphans per 3-layer defense.

        Per Architecture §13.19 + TW-03:

        1. **Layer 2 — hard-timeout floor**: skip folders younger than
           ``max_upload_duration_seconds``. CORRECTNESS guarantee.
        2. **Layer 3 — state-file gate**: skip folders whose state is
           ``ACTIVE`` / ``PENDING`` / ``COMMITTING``.
        3. **Layer 1 — heartbeat fast-path**: skip folders whose state file
           was modified within ``heartbeat_threshold_seconds``.

        Only ``ORPHANED`` (or missing-state-file) folders past the
        hard-timeout floor are cleaned up.
        """
        if not staging_root.exists():
            return CleanupResult(scanned=0)

        now = self._clock.now_utc().timestamp()
        scanned = 0
        cleaned = 0
        skipped_active = 0
        skipped_under_timeout = 0
        failures: list[tuple[Path, str]] = []

        for entry in staging_root.iterdir():
            if not entry.is_dir():
                continue
            scanned += 1
            try:
                ctime = entry.stat().st_ctime
            except OSError as exc:
                failures.append((entry, f'stat failed: {exc}'))
                continue

            # Layer 2 — hard-timeout floor (CORRECTNESS).
            age = now - ctime
            if age < self._config.max_upload_duration_seconds:
                skipped_under_timeout += 1
                continue

            # Layer 3 — state-file gate.
            state = self.read_state(entry)
            if state in {
                StagingState.ACTIVE,
                StagingState.PENDING,
                StagingState.COMMITTING,
            }:
                skipped_active += 1
                continue

            # Layer 1 — heartbeat fast-path.
            state_file = entry / '.state'
            if state_file.exists():
                try:
                    mtime = state_file.stat().st_mtime
                except OSError:
                    mtime = 0.0
                if (now - mtime) < self._config.heartbeat_threshold_seconds:
                    skipped_active += 1
                    continue

            # All 3 layers cleared — clean up.
            try:
                import shutil

                shutil.rmtree(entry, ignore_errors=False)
                cleaned += 1
            except OSError as exc:
                failures.append((entry, str(exc)))

        return CleanupResult(
            scanned=scanned,
            cleaned=cleaned,
            skipped_active=skipped_active,
            skipped_under_timeout=skipped_under_timeout,
            failures=tuple(failures),
        )


__all__ = [
    'UploadStagingService',
]
