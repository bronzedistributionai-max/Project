"""Upload staging boundary types (Phase 6 Step 16).

Per Services & Jobs Implementation Blueprint §17.2 + Architecture §6.11 +
TW-03 (3-layer defense — state-file gate + hard-timeout + heartbeat).
"""

from __future__ import annotations

from dataclasses import dataclass as _dc
from enum import StrEnum
from pathlib import Path


class StagingState(StrEnum):
    """Per Architecture §13.19 active-upload deletion-race correctness invariant.

    The state file is the **authoritative** ordering primitive.
    Heartbeat is **mitigation** (per Manifest §4.9 + TW-03 layer 1).
    Hard-timeout is **floor** (TW-03 layer 2).
    """

    PENDING = 'pending'
    """``mkdir`` done; no payload write yet."""

    ACTIVE = 'active'
    """Payload write in progress; heartbeat thread alive."""

    COMMITTING = 'committing'
    """Payload complete; awaiting promote-to-target rename."""

    COMPLETED = 'completed'
    """Rename succeeded; staging entry retired."""

    ORPHANED = 'orphaned'
    """Eligible for cleanup (subject to hard-timeout floor)."""


@_dc(frozen=True, slots=True)
class StagingConfig:
    """Operator-tunable staging thresholds per Architecture §13.19.

    Attributes:
        max_upload_duration_seconds: Hard-timeout floor (CORRECTNESS layer 2).
            Default 3600s (1h). Cleanup MUST respect this.
        heartbeat_threshold_seconds: Heartbeat fast-path (MITIGATION per
            Manifest §4.9). Default 60s.
        heartbeat_interval_seconds: How often the heartbeat thread bumps
            the marker mtime. Default 15s.
    """

    max_upload_duration_seconds: int = 3600
    heartbeat_threshold_seconds: int = 60
    heartbeat_interval_seconds: int = 15


@_dc(frozen=True, slots=True)
class StagedPath:
    """A staged file or folder ready for promote-to-target.

    Attributes:
        staging_dir: The staging folder (contains state file + payload).
        target_dir: Final target after commit.
        state_file: Path to the state file (authoritative ordering primitive).
    """

    staging_dir: Path
    target_dir: Path
    state_file: Path


@_dc(frozen=True, slots=True)
class CleanupResult:
    """Result of a cleanup pass.

    Attributes:
        scanned: Folders scanned.
        cleaned: Folders cleaned up.
        skipped_active: Folders skipped because they are still ACTIVE
            (heartbeat or state file says so).
        skipped_under_timeout: Folders skipped for being under
            ``max_upload_duration_seconds`` even when their state is
            stale (TW-03 hard-timeout floor).
        failures: Cleanup failures `(path, reason)`.
    """

    scanned: int
    cleaned: int = 0
    skipped_active: int = 0
    skipped_under_timeout: int = 0
    failures: tuple[tuple[Path, str], ...] = ()


__all__ = [
    'CleanupResult',
    'StagedPath',
    'StagingConfig',
    'StagingState',
]
