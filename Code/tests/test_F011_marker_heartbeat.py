"""F-011 (audit fix): _copy_with_progress refreshes the lock marker mtime.

═══ WHY THIS TEST EXISTS ════════════════════════════════════════════════
Pre-fix, the lock marker (``<unc_dir>/<sub>.lock``) was written ONCE
by ``_create_marked_and_promote`` at staging start and never touched
again. ``cleanup_orphans`` Category 2 reaps marked staging
directories whose marker mtime is older than ``max_age_seconds``
(1 h default). Any copy whose wall-clock exceeded that window was
racing the server-side sweep — the sweeper would ``shutil.rmtree``
the in-progress ``.part`` file mid-write and the user's import died
with an opaque ``FileNotFoundError``.

Post-fix invariants:
  * ``_copy_with_progress`` accepts a ``marker_path`` parameter and
    spawns a daemon heartbeat thread that bumps marker.mtime every
    ``staging_heartbeat_interval_seconds`` (default 60s, clamped
    [5, 900]).
  * The heartbeat is CLEANUP-RACE MITIGATION ONLY. A failed os.utime
    is logged + retried; the copy is free to continue. The audit
    explicitly required this property so a temporarily-flaky share
    does not abort otherwise-successful uploads.
  * The heartbeat thread is stopped + joined in the copy's finally
    block so it does not outlive the staging operation.
"""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path

import pytest


def test_F011_heartbeat_bumps_marker_mtime_during_copy(tmp_path):
    """End-to-end: a slow copy must see its marker.mtime advance
    while the copy is in flight."""
    from utils import upload_staging as us

    src = tmp_path / "src.bin"
    src.write_bytes(b"X" * (8 * 1024 * 1024))  # 8 MB so threshold path runs

    dst_dir = tmp_path / "uuiddir"
    dst_dir.mkdir()
    dst = dst_dir / "out.bin"
    marker = dst_dir / "marker.lock"
    marker.write_text("locked")

    initial_mtime = marker.stat().st_mtime

    # Force the copy to take longer than the heartbeat interval so we
    # observe at least one bump.
    slow_progress_calls: list[tuple[int, int]] = []

    def _slow_progress(copied: int, total: int) -> None:
        slow_progress_calls.append((copied, total))
        # Stretch the per-callback time so total copy spans > 0.5s.
        time.sleep(0.1)

    # Use a very short heartbeat interval (clamped to >= 5s normally
    # but the parameter override bypasses the config-clamp for tests).
    us._copy_with_progress(
        src,
        dst,
        progress_callback=_slow_progress,
        marker_path=marker,
        heartbeat_interval_seconds=0.05,
    )

    # The copy must have produced a finished file at dst.
    assert dst.exists()
    assert dst.read_bytes() == src.read_bytes()

    # And the marker mtime should have moved forward — the heartbeat
    # ran at least once while the copy was streaming.
    final_mtime = marker.stat().st_mtime
    assert final_mtime > initial_mtime, (
        f"F-011 REGRESSION: marker mtime did not advance during copy "
        f"({initial_mtime} → {final_mtime}). The cleanup-orphans race "
        f"window is open again — long uploads can be reaped mid-copy."
    )


def test_F011_heartbeat_failure_does_not_abort_copy(tmp_path, monkeypatch):
    """The audit explicitly requires the heartbeat to be NON-load-
    bearing for copy correctness. A failing os.utime must NOT abort
    the in-flight copy — log + continue."""
    from utils import upload_staging as us

    src = tmp_path / "src.bin"
    src.write_bytes(b"Y" * (1024 * 1024))  # 1 MB

    dst_dir = tmp_path / "uuiddir2"
    dst_dir.mkdir()
    dst = dst_dir / "out.bin"
    marker = dst_dir / "marker.lock"
    marker.write_text("locked")

    # Patch os.utime to ALWAYS fail.
    real_utime = os.utime

    def _failing_utime(path, times):
        if str(marker) in str(path):
            raise OSError("synthetic heartbeat failure")
        return real_utime(path, times)

    monkeypatch.setattr(os, "utime", _failing_utime)

    # Copy must still succeed despite heartbeat failures.
    us._copy_with_progress(
        src, dst, progress_callback=None,
        marker_path=marker,
        heartbeat_interval_seconds=0.05,
    )
    assert dst.exists(), (
        "F-011 REGRESSION: heartbeat failure aborted the copy. The "
        "audit explicitly requires the heartbeat to be a cleanup-race "
        "mitigation only — copy correctness must survive heartbeat "
        "outages."
    )
    assert dst.read_bytes() == src.read_bytes()


def test_F011_heartbeat_thread_is_joined_in_finally(tmp_path):
    """The heartbeat thread must NOT outlive _copy_with_progress.
    A leaked thread would race the surrounding cleanup which may
    unlink the marker file the thread is still touching."""
    from utils import upload_staging as us

    src = tmp_path / "src.bin"
    src.write_bytes(b"Z" * 1024)

    dst_dir = tmp_path / "uuiddir3"
    dst_dir.mkdir()
    dst = dst_dir / "out.bin"
    marker = dst_dir / "marker.lock"
    marker.write_text("locked")

    # Snapshot the thread set BEFORE the copy.
    pre_threads = {t.ident for t in threading.enumerate()}

    us._copy_with_progress(
        src, dst, progress_callback=None,
        marker_path=marker,
        heartbeat_interval_seconds=0.05,
    )

    # Allow Python a brief moment to GC the joined thread.
    time.sleep(0.2)

    # No new heartbeat thread survives.
    post_threads = {t for t in threading.enumerate()
                    if t.ident not in pre_threads}
    leaked = [t for t in post_threads if "stage-marker-heartbeat" in t.name]
    assert not leaked, (
        f"F-011 REGRESSION: heartbeat thread(s) leaked past the copy: "
        f"{[t.name for t in leaked]}. The finally-block stop+join is "
        f"missing or broken."
    )


def test_F011_no_heartbeat_when_marker_path_is_none(tmp_path):
    """The legacy code path (no marker_path) MUST NOT spawn a
    heartbeat thread — the helper is also used by direct callers
    that have no marker to refresh."""
    from utils import upload_staging as us

    src = tmp_path / "src.bin"
    src.write_bytes(b"W" * 1024)
    dst = tmp_path / "out.bin"

    pre_threads = {t.ident for t in threading.enumerate()}

    us._copy_with_progress(src, dst, progress_callback=None)

    time.sleep(0.1)
    post = [t for t in threading.enumerate()
            if t.ident not in pre_threads
            and "stage-marker-heartbeat" in t.name]
    assert not post, (
        f"F-011: heartbeat thread spawned even though marker_path is "
        f"None: {[t.name for t in post]}"
    )


def test_F011_stage_for_upload_passes_marker_path(monkeypatch):
    """Source-level guard: the call from stage_for_upload to
    _copy_with_progress must include marker_path=marker_unc.
    Without it the heartbeat is silently disabled even though the
    code is in place."""
    from pathlib import Path
    src = (
        Path(__file__).resolve().parent.parent
        / "utils" / "upload_staging.py"
    ).read_text(encoding="utf-8")

    # Find the stage_for_upload's _copy_with_progress call.
    idx = src.find("def stage_for_upload(")
    assert idx != -1
    body = src[idx: idx + 30000]
    call_idx = body.find("_copy_with_progress(")
    assert call_idx != -1
    # Take a generous slice past the call site so we capture all kwargs.
    call_block = body[call_idx: call_idx + 600]

    assert "marker_path=marker_unc" in call_block, (
        "F-011 REGRESSION: stage_for_upload no longer passes "
        "marker_path=marker_unc into _copy_with_progress. The "
        "heartbeat will not start; long copies are racing "
        "cleanup_orphans Category 2 again."
    )


def test_F011_get_staging_heartbeat_interval_clamps_invalid_values(monkeypatch):
    """A typo / hostile config value cannot disable the heartbeat
    (would re-introduce the race) nor make it absurdly small."""
    from utils import upload_staging as us

    # Patch app_config.get to return invalid values.
    class _FakeAppConfig:
        @staticmethod
        def get(key, default=None):
            if key == "staging_heartbeat_interval_seconds":
                # Below the floor — must clamp to MIN.
                return 0.01
            return default

    import sys
    monkeypatch.setitem(sys.modules, "utils.app_config", _FakeAppConfig)
    assert us._get_staging_heartbeat_interval() >= us._STAGING_HEARTBEAT_INTERVAL_MIN_SECONDS

    class _FakeAppConfig2:
        @staticmethod
        def get(key, default=None):
            if key == "staging_heartbeat_interval_seconds":
                # Above the ceiling — must clamp to MAX.
                return 99999
            return default

    monkeypatch.setitem(sys.modules, "utils.app_config", _FakeAppConfig2)
    assert us._get_staging_heartbeat_interval() <= us._STAGING_HEARTBEAT_INTERVAL_MAX_SECONDS
