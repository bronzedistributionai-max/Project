"""tests/test_upload_staging_atomicity.py
============================================================================
Coverage for hardening Phase 4 — rename-based atomic staging in
``utils/upload_staging.py``.

The atomicity contract we assert:

    1. ``stage_for_upload`` creates a quarantine dir (``.inprogress_<uuid>/``),
       writes the lock marker INSIDE it, and only then ``os.rename``-s to
       the final ``<uuid>/`` name. After rename, ``<uuid>/`` exists AND
       already contains its ``.lock`` marker — there is no window where
       an external observer sees a marker-less ``<uuid>/`` directory.

    2. A SIGKILL between mkdir and rename would leave only the quarantine
       prefix on disk. We simulate that by invoking the internal closure
       as far as mkdir+marker and then raising — the dir must stay under
       the ``.inprogress_`` prefix; ``<uuid>/`` must not exist.

    3. ``cleanup_orphans`` reaps quarantine dirs after
       ``_INPROGRESS_ORPHAN_TTL_SECONDS`` — and only after — while
       leaving young ones alone.
"""

from __future__ import annotations

import os
import re
import threading
from pathlib import Path
from unittest.mock import patch

import pytest

from utils import upload_staging


_INPROGRESS_RE = re.compile(r'^\.inprogress_[0-9a-f]{32}$')
_UUID_RE = re.compile(r'^[0-9a-f]{32}$')


@pytest.fixture
def staged_env(tmp_path, monkeypatch):
    """Stand up a minimal client-mode staging environment backed by tmp_path.

    Patches ``_get_config`` + ``_is_client_mode`` so the module thinks it
    is in client mode and redirects all paths to the temp directory.
    Returns ``(unc_root, local_root, source_file_path)``.
    """
    unc_root = tmp_path / "unc_share" / "staging"
    local_root = tmp_path / "local_mirror" / "staging"
    unc_root.mkdir(parents=True)
    local_root.mkdir(parents=True)

    src_file = tmp_path / "payload.txt"
    src_file.write_text("hello-atomicity", encoding="utf-8")

    monkeypatch.setattr(upload_staging, "_is_client_mode", lambda: True)
    monkeypatch.setattr(
        upload_staging, "_get_config",
        lambda: (str(unc_root), str(local_root)),
    )
    # ``_to_unc_path`` bridges the local-view path back to the UNC view.
    # For a tmp-backed fixture, the two roots are disjoint; we swap the
    # prefix so cleanup_staged can still resolve paths correctly.
    def _to_unc(local_path: str) -> str:
        return local_path.replace(str(local_root), str(unc_root), 1)
    monkeypatch.setattr(upload_staging, "_to_unc_path", _to_unc)

    yield unc_root, local_root, src_file


def _subdirs(root: Path) -> list[Path]:
    return sorted(p for p in root.iterdir() if p.is_dir())


def test_happy_path_leaves_uuid_dir_with_marker(staged_env) -> None:
    """After a successful stage, the UNC root must contain exactly ONE
    uuid-named dir, and that dir MUST already contain its ``.lock`` marker."""
    unc_root, _local_root, src = staged_env

    result = upload_staging.stage_for_upload(str(src))
    assert result  # return value is the local-view path

    dirs = _subdirs(unc_root)
    assert len(dirs) == 1, f'expected one staging dir, got {dirs}'
    final_dir = dirs[0]
    # No quarantine prefix left behind.
    assert _UUID_RE.match(final_dir.name), (
        f'final dir {final_dir.name!r} does not match uuid4-hex shape'
    )
    # Marker is present AND non-empty.
    markers = list(final_dir.glob('*.lock'))
    assert len(markers) == 1
    assert markers[0].read_text(encoding='ascii') == 'locked'


def test_sigkill_between_mkdir_and_rename_leaves_quarantine_only(
    staged_env,
) -> None:
    """Simulate a process death after marker write but BEFORE os.rename.

    Under the atomic-rename design, at most a ``.inprogress_<uuid>/``
    directory survives — the final ``<uuid>/`` name is never observable.
    """
    unc_root, _local_root, src = staged_env

    real_rename = os.rename

    def _rename_fails(src_path: str, dst_path: str) -> None:
        # Simulate the process dying at the rename boundary: mkdir +
        # marker have completed, but os.rename never gets to run.
        raise KeyboardInterrupt('simulated SIGKILL at rename boundary')

    with patch.object(upload_staging.os, 'rename', side_effect=_rename_fails):
        with pytest.raises(KeyboardInterrupt):
            upload_staging.stage_for_upload(str(src))

    # After the simulated crash + best-effort cleanup: either nothing is
    # left, or what remains is under the .inprogress_ prefix. The final
    # uuid4 name MUST NOT be present.
    dirs = _subdirs(unc_root)
    for d in dirs:
        assert d.name.startswith('.inprogress_'), (
            f'observed final-name directory {d.name!r} after simulated '
            f'crash — the rename window is NOT atomic.'
        )
    assert real_rename is os.rename  # sanity: patch unwound correctly


def test_cleanup_orphans_reaps_aged_quarantine_dir(staged_env) -> None:
    """A quarantine dir older than ``_INPROGRESS_ORPHAN_TTL_SECONDS`` is removed."""
    unc_root, local_root, _src = staged_env

    # Create a simulated quarantine crash-orphan directly in local_root
    # (cleanup_orphans scans the local view).
    orphan = local_root / ('.inprogress_' + 'a' * 32)
    orphan.mkdir()
    # Mark the dir as older than the TTL by backdating mtime.
    age_threshold = upload_staging._INPROGRESS_ORPHAN_TTL_SECONDS + 10
    os.utime(orphan, (orphan.stat().st_atime, orphan.stat().st_mtime - age_threshold))

    removed = upload_staging.cleanup_orphans(max_age_seconds=3600)

    assert removed >= 1
    assert not orphan.exists()


def test_cleanup_orphans_leaves_young_quarantine_alone(staged_env) -> None:
    """A freshly-created quarantine dir is left alone (a rename is likely in flight)."""
    unc_root, local_root, _src = staged_env

    fresh = local_root / ('.inprogress_' + 'b' * 32)
    fresh.mkdir()
    # Default mtime is "now" — should be YOUNGER than the 60 s TTL.

    removed = upload_staging.cleanup_orphans(max_age_seconds=3600)

    assert removed == 0
    assert fresh.exists(), 'fresh quarantine dir was reaped prematurely'


def test_cleanup_orphans_still_reaps_aged_marked_final_dir(staged_env) -> None:
    """Category 2 — old uuid dir with an aged marker is still reaped."""
    unc_root, local_root, _src = staged_env

    final = local_root / ('c' * 32)
    final.mkdir()
    marker = final / (('c' * 32) + '.lock')
    marker.write_text('locked', encoding='ascii')
    # Backdate both dir and marker past max_age_seconds.
    old_ts = marker.stat().st_mtime - 7200  # 2 hours
    os.utime(marker, (marker.stat().st_atime, old_ts))
    os.utime(final, (final.stat().st_atime, old_ts))

    removed = upload_staging.cleanup_orphans(max_age_seconds=3600)

    assert removed >= 1
    assert not final.exists()


def test_cleanup_orphans_leaves_young_marked_dir_alone(staged_env) -> None:
    """Category 2 negative — a fresh marker means the dir is in use."""
    unc_root, local_root, _src = staged_env

    active = local_root / ('d' * 32)
    active.mkdir()
    marker = active / (('d' * 32) + '.lock')
    marker.write_text('locked', encoding='ascii')
    # Default mtime is now — within 3600 s.

    removed = upload_staging.cleanup_orphans(max_age_seconds=3600)

    assert removed == 0
    assert active.exists()
    assert marker.exists()


def test_F09_timeout_after_rename_does_not_destroy_promoted_dir(
    staged_env, monkeypatch,
) -> None:
    """F-09: timeout that fires AFTER os.rename completed must NOT delete
    the just-promoted ``<uuid>/`` directory.

    Pre-fix behavior: ``_run_with_timeout`` could raise
    ``UNCOperationTimeout`` after the worker thread had already returned
    from ``os.rename`` but before the main thread observed the result
    (GIL contention on slow SMB, executor latency, AV scan). The except
    handler then unconditionally wiped ``unc_dir`` and ``marker_unc``,
    silently destroying a legitimately-promoted upload.

    Post-fix behavior (this test): a ``threading.Event`` is latched
    immediately after ``os.rename`` returns. The except handler checks
    the flag and treats the exception as a slow-path warning — the
    final-name directory survives.

    Why monkeypatch ``_run_with_timeout``: the real timeout fires on a
    wall-clock race that is hard to reproduce reliably in CI. We replace
    it with a stub that runs the inner closure to completion (so the
    rename + ``promotion_done.set()`` execute) and then raises the same
    exception type the real path would emit — this is the exact F-09
    scenario.
    """
    unc_root, _local_root, src = staged_env

    def _fake_timeout_after_completion(fn, *, timeout, label):
        # Match real signature so monkeypatch keyword-binds correctly.
        # ``timeout`` is intentionally unused: this stub overrides the
        # real wall-clock with a deterministic raise after fn() runs.
        del timeout
        # F-010 (audit fix): the recovery branch now uses
        # ``_path_exists_bounded`` which itself calls
        # ``_run_with_timeout`` (e.g. label='promote-check-unc_dir').
        # Those probes MUST run their underlying fn so the F-09
        # promotion-done check can read the real disk state.
        if label != "stage-atomic-promote":
            return fn()
        # Execute the closure to completion: mkdir, marker, os.rename,
        # _promotion_done.set(), and timing capture all happen before
        # we simulate the wall-clock timeout.
        fn()
        raise upload_staging.UNCOperationTimeout(
            f"Simulated timeout AFTER {label!r} closure completed (F-09)"
        )

    monkeypatch.setattr(
        upload_staging, '_run_with_timeout',
        _fake_timeout_after_completion,
    )

    # Pre-fix: this raised UNCOperationTimeout AND wiped the promoted dir.
    # Post-fix: returns the staged path normally; exception is absorbed
    # because _promotion_done.is_set() is True at the except handler.
    result = upload_staging.stage_for_upload(str(src))
    assert result, (
        f'F-09: stage_for_upload returned falsy {result!r} — the timeout-'
        f'after-success path should fall through to a successful return.'
    )

    dirs = _subdirs(unc_root)
    assert len(dirs) == 1, (
        f'F-09: expected exactly one promoted directory to survive the '
        f'timeout-after-success race; got {dirs}. The pre-fix cleanup '
        f'wiped the final dir; the fix must preserve it.'
    )
    final_dir = dirs[0]
    assert _UUID_RE.match(final_dir.name), (
        f'F-09: surviving dir {final_dir.name!r} is not a uuid4-shape '
        f'final name — quarantine prefix should not be visible after '
        f'a successful rename.'
    )
    markers = list(final_dir.glob('*.lock'))
    assert len(markers) == 1, (
        f'F-09: expected the .lock marker to survive alongside the '
        f'promoted dir; got {markers}. A missing marker would let '
        f'cleanup_orphans reap the dir on the next sweep.'
    )
    assert markers[0].read_text(encoding='ascii') == 'locked'


def test_F09_timeout_before_rename_still_cleans_and_raises(
    staged_env, monkeypatch,
) -> None:
    """F-09 regression: timeout that fires BEFORE rename completes must
    STILL clean up final paths and re-raise.

    This is the genuine-failure path that the pre-fix code handled
    correctly. The fix must not break it: when ``_promotion_done`` is
    NOT set, the except handler must wipe both quarantine AND final
    paths defensively, then re-raise so the caller sees the failure.
    """
    unc_root, _local_root, src = staged_env

    def _fake_timeout_before_rename(fn, *, timeout, label):
        # Match real signature for monkeypatch keyword-binding. Both
        # ``fn`` and ``timeout`` are intentionally unused: this stub
        # simulates the timeout firing BEFORE fn() runs at all (the
        # original wall-clock-expired-during-mkdir scenario).
        del fn, timeout
        raise upload_staging.UNCOperationTimeout(
            f"Simulated timeout BEFORE {label!r} closure ran (F-09)"
        )

    monkeypatch.setattr(
        upload_staging, '_run_with_timeout',
        _fake_timeout_before_rename,
    )

    with pytest.raises(upload_staging.UNCOperationTimeout):
        upload_staging.stage_for_upload(str(src))

    # No directories should remain — the failure path must wipe both
    # quarantine and final paths.
    dirs = _subdirs(unc_root)
    assert dirs == [], (
        f'F-09 regression: timeout-before-rename left debris {dirs}. The '
        f'pre-fix cleanup should still run when _promotion_done is False.'
    )


def test_final_name_never_observed_without_marker_concurrently(
    staged_env,
) -> None:
    """Concurrent observer races stage_for_upload; must NEVER see an
    unmarked ``<uuid>/`` directory.

    We start ``stage_for_upload`` in one thread and, from the main
    thread, poll the unc_root looking for a uuid-shape dir without its
    marker. With the rename-based design such an observation is
    impossible by construction; this test would fail under the old
    mkdir-then-write-marker design.
    """
    unc_root, _local_root, src = staged_env

    violations: list[str] = []
    stop = threading.Event()

    def _poll() -> None:
        while not stop.is_set():
            try:
                for d in unc_root.iterdir():
                    if not d.is_dir():
                        continue
                    if _INPROGRESS_RE.match(d.name):
                        # Quarantine dir is allowed to be marker-less
                        # briefly — that is the whole point of the prefix.
                        continue
                    if _UUID_RE.match(d.name):
                        # Final name — must already have its marker.
                        has_marker = any(d.glob('*.lock'))
                        if not has_marker:
                            violations.append(d.name)
            except OSError:
                pass

    poller = threading.Thread(target=_poll, daemon=True)
    poller.start()
    try:
        for _ in range(30):  # 30 back-to-back stages to raise the odds
            upload_staging.stage_for_upload(str(src))
    finally:
        stop.set()
        poller.join(timeout=2.0)

    assert violations == [], (
        f'observed {len(violations)} final-name directories without '
        f'a marker — atomicity violation: {violations[:5]}'
    )
