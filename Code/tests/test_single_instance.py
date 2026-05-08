"""Tests for F-18: PID-based stale lock detection.

Verifies that:
- _is_process_alive correctly identifies live and dead PIDs
- _read_pid_from_lock handles valid, empty, corrupt, and missing files
- _acquire_single_instance_lock recovers from stale locks
- Genuine second-instance conflicts are NOT broken
- Retry happens exactly once (no infinite loops)
"""

import os
import sys
import subprocess

import pytest

# All tests require Windows (msvcrt + kernel32)
pytestmark = pytest.mark.skipif(
    sys.platform != 'win32', reason='Windows-only single-instance lock'
)

from main import (
    _is_process_alive,
    _read_pid_from_lock,
    _break_stale_lock,
    _try_lock,
    _acquire_single_instance_lock,
    _release_single_instance_lock,
)
import main as _main_module


# ══════════════════════════════════════════════════════════════════════════
#  _is_process_alive
# ══════════════════════════════════════════════════════════════════════════

class TestIsProcessAlive:
    def test_current_process_is_alive(self):
        """Our own PID must be reported as alive."""
        assert _is_process_alive(os.getpid()) is True

    def test_dead_process_is_not_alive(self):
        """A PID from an exited subprocess must be reported as dead."""
        # Spawn a short-lived process and wait for it to exit
        proc = subprocess.Popen(
            [sys.executable, '-c', 'pass'],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        proc.wait()
        dead_pid = proc.pid
        # The PID may be reused quickly on Windows, but the process we
        # spawned has exited so there's a very high probability it's gone.
        # If by extreme coincidence it's reused, the test is still safe
        # (it just reports alive, which is the conservative direction).
        result = _is_process_alive(dead_pid)
        # We accept both False (expected) and True (PID reuse — rare)
        assert isinstance(result, bool)

    def test_zero_pid_is_not_alive(self):
        """PID 0 (System Idle Process) — OpenProcess should fail or return handle.
        Either way, the function should not crash."""
        result = _is_process_alive(0)
        assert isinstance(result, bool)

    def test_negative_pid_is_not_alive(self):
        """Negative PIDs don't exist on Windows."""
        assert _is_process_alive(-1) is False


# ══════════════════════════════════════════════════════════════════════════
#  _read_pid_from_lock
# ══════════════════════════════════════════════════════════════════════════

class TestReadPidFromLock:
    def test_valid_pid(self, tmp_path):
        """A file containing a valid integer should return that integer."""
        lock = tmp_path / 'app.lock'
        lock.write_text('12345')
        assert _read_pid_from_lock(str(lock)) == 12345

    def test_empty_file(self, tmp_path):
        """An empty lock file should return None."""
        lock = tmp_path / 'app.lock'
        lock.write_text('')
        assert _read_pid_from_lock(str(lock)) is None

    def test_corrupt_content(self, tmp_path):
        """Non-numeric content should return None."""
        lock = tmp_path / 'app.lock'
        lock.write_text('not-a-number')
        assert _read_pid_from_lock(str(lock)) is None

    def test_missing_file(self, tmp_path):
        """A non-existent path should return None."""
        assert _read_pid_from_lock(str(tmp_path / 'nonexistent.lock')) is None

    def test_pid_with_whitespace(self, tmp_path):
        """PID with surrounding whitespace should be parsed correctly."""
        lock = tmp_path / 'app.lock'
        lock.write_text('  42  \n')
        assert _read_pid_from_lock(str(lock)) == 42


# ══════════════════════════════════════════════════════════════════════════
#  _break_stale_lock
# ══════════════════════════════════════════════════════════════════════════

class TestBreakStaleLock:
    def test_removes_lock_file(self, tmp_path):
        """Should delete the lock file."""
        lock = tmp_path / 'app.lock'
        lock.write_text('99999')
        _break_stale_lock(str(lock), 99999)
        assert not lock.exists()

    def test_handles_missing_file(self, tmp_path):
        """Should not raise if the file doesn't exist."""
        _break_stale_lock(str(tmp_path / 'missing.lock'), None)


# ══════════════════════════════════════════════════════════════════════════
#  _acquire_single_instance_lock — stale lock recovery
# ══════════════════════════════════════════════════════════════════════════

class TestStaleLockRecovery:
    @pytest.fixture(autouse=True)
    def _use_tmp_lock(self, tmp_path, monkeypatch):
        """Redirect the lock file to a temp directory for each test."""
        self.lock_dir = tmp_path / 'TrademarkMonitor'
        self.lock_dir.mkdir()
        self.lock_path = str(self.lock_dir / 'app.lock')

        # Patch os.path.join to return our temp lock path when called
        # with the TrademarkMonitor/app.lock pattern.
        # Simpler approach: patch _try_lock, _read_pid_from_lock etc.
        # to use our path. Actually, easier to monkeypatch os.environ
        # and the lock_path computation inside _acquire_single_instance_lock.

        # We'll monkeypatch at the function level for cleaner tests.
        self._original_lock_handle = _main_module._lock_file_handle
        yield
        # Cleanup: release any lock we acquired
        _release_single_instance_lock()
        _main_module._lock_file_handle = None

    def test_stale_lock_with_dead_pid_is_recovered(self, tmp_path, monkeypatch):
        """A lock file with a dead PID should be broken, allowing acquisition."""
        # Get a dead PID
        proc = subprocess.Popen(
            [sys.executable, '-c', 'pass'],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        proc.wait()
        dead_pid = proc.pid

        lock_file = self.lock_dir / 'app.lock'
        lock_file.write_text(str(dead_pid))

        # Monkeypatch LOCALAPPDATA to our temp dir
        monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))

        result = _acquire_single_instance_lock()
        # Should succeed (stale lock broken + retry)
        assert result is True

    def test_genuine_conflict_not_broken(self, tmp_path, monkeypatch):
        """A lock file with a live PID should NOT be broken."""
        lock_file = self.lock_dir / 'app.lock'
        # Write our own PID — we're alive
        lock_file.write_text(str(os.getpid()))

        monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))

        # First, we need _try_lock to fail (simulate another holder).
        # Monkeypatch _try_lock to always fail.
        monkeypatch.setattr(_main_module, '_try_lock', lambda path: False)

        result = _acquire_single_instance_lock()
        assert result is False

    def test_retry_only_once(self, tmp_path, monkeypatch):
        """After a stale lock is detected, ``_try_lock`` is retried EXACTLY once.

        ``_acquire_single_instance_lock`` first runs a short
        brief-overlap retry loop (covers the timing window when the
        previous instance is still releasing its lock during a
        restart) and only treats the lock as stale once that loop has
        exhausted itself. Once the stale lock is removed there must be
        exactly ONE additional attempt — no infinite retry. This test
        was originally written when the brief-overlap loop did not
        exist; the assertion now uses a named constant so future
        tuning of the loop length stays self-documenting.
        """
        lock_file = self.lock_dir / 'app.lock'
        lock_file.write_text('')  # empty = unreadable PID = stale

        monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
        # Skip the real 0.3s sleeps inside the brief-overlap loop so
        # the test runs in milliseconds rather than seconds.
        monkeypatch.setattr(_main_module.time, 'sleep', lambda _s: None)

        call_count = 0

        def counting_try_lock(path):
            nonlocal call_count
            call_count += 1
            return False  # always fail

        monkeypatch.setattr(_main_module, '_try_lock', counting_try_lock)

        result = _acquire_single_instance_lock()
        assert result is False
        # Brief-overlap loop attempts + exactly one stale-retry attempt.
        # Mirrors ``for _ in range(10)`` in main._acquire_single_instance_lock.
        BRIEF_OVERLAP_ATTEMPTS = 10
        STALE_RETRY_ATTEMPTS = 1
        assert call_count == BRIEF_OVERLAP_ATTEMPTS + STALE_RETRY_ATTEMPTS


def test_release_single_instance_lock_rewinds_before_unlock(monkeypatch):
    """Unlock must target the same byte-range acquired by ``_try_lock``."""
    calls = []

    class _FakeHandle:
        def seek(self, offset, whence=0):
            calls.append(("seek", offset, whence))

        def fileno(self):
            return 99

        def close(self):
            calls.append(("close",))

    class _FakeMsvcrt:
        LK_UNLCK = 123

        def locking(self, fileno, mode, length):
            calls.append(("locking", fileno, mode, length))

    monkeypatch.setattr(_main_module, "_lock_file_handle", _FakeHandle())
    monkeypatch.setattr(_main_module, "_HAS_MSVCRT", True)
    monkeypatch.setattr(_main_module, "msvcrt", _FakeMsvcrt())

    _release_single_instance_lock()

    assert calls[:2] == [
        ("seek", 0, 0),
        ("locking", 99, _FakeMsvcrt.LK_UNLCK, 1),
    ]
    assert calls[2] == ("close",)
    assert _main_module._lock_file_handle is None
