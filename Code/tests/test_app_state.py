"""Tests for utils.app_state — pause/resume notifications and import lock.

Priority 11: Thread-safe state management.
"""

import pytest
import threading

from utils import app_state


@pytest.fixture(autouse=True)
def reset_state():
    """Reset app_state to clean state before each test."""
    with app_state._lock:
        app_state._pause_count = 0
        app_state._import_active = False
    yield
    with app_state._lock:
        app_state._pause_count = 0
        app_state._import_active = False


# ══════════════════════════════════════════════════════════════════════════
#  pause / resume notifications
# ══════════════════════════════════════════════════════════════════════════

def test_initial_state_not_paused():
    assert app_state.is_notifications_paused() is False


def test_pause_once():
    app_state.pause_notifications()
    assert app_state.is_notifications_paused() is True


def test_resume_after_pause():
    app_state.pause_notifications()
    app_state.resume_notifications()
    assert app_state.is_notifications_paused() is False


def test_multiple_pauses_need_multiple_resumes():
    """Opening 3 windows = 3 pauses; need 3 resumes to unpause."""
    app_state.pause_notifications()
    app_state.pause_notifications()
    app_state.pause_notifications()

    app_state.resume_notifications()
    assert app_state.is_notifications_paused() is True

    app_state.resume_notifications()
    assert app_state.is_notifications_paused() is True

    app_state.resume_notifications()
    assert app_state.is_notifications_paused() is False


def test_resume_below_zero_clamped():
    """Extra resume calls don't go negative."""
    app_state.resume_notifications()  # already at 0
    assert app_state.is_notifications_paused() is False
    # Verify internal counter didn't go negative
    with app_state._lock:
        assert app_state._pause_count == 0


# ══════════════════════════════════════════════════════════════════════════
#  import active flag
# ══════════════════════════════════════════════════════════════════════════

def test_import_initially_inactive():
    assert app_state.is_import_active() is False


def test_set_import_active():
    app_state.set_import_active(True)
    assert app_state.is_import_active() is True


def test_clear_import_active():
    app_state.set_import_active(True)
    app_state.set_import_active(False)
    assert app_state.is_import_active() is False


# ══════════════════════════════════════════════════════════════════════════
#  Thread safety smoke test
# ══════════════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════════════
#  try_acquire_import_slot / release_import_slot (THREAD-02)
# ══════════════════════════════════════════════════════════════════════════

def test_try_acquire_when_free_returns_true():
    assert app_state.try_acquire_import_slot() is True
    assert app_state.is_import_active() is True


def test_try_acquire_when_held_returns_false():
    assert app_state.try_acquire_import_slot() is True
    assert app_state.try_acquire_import_slot() is False  # second call denied


def test_release_after_acquire_clears_slot():
    app_state.try_acquire_import_slot()
    app_state.release_import_slot()
    assert app_state.is_import_active() is False
    # Slot can be re-acquired after release
    assert app_state.try_acquire_import_slot() is True


def test_release_when_free_is_noop():
    app_state.release_import_slot()  # must not raise
    assert app_state.is_import_active() is False


def test_concurrent_try_acquire_only_one_winner():
    """Atomic test-and-set: under heavy contention exactly one thread wins."""
    winners: list[bool] = []
    barrier = threading.Barrier(20)

    def attempt():
        barrier.wait()
        if app_state.try_acquire_import_slot():
            winners.append(True)

    threads = [threading.Thread(target=attempt) for _ in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(winners) == 1


def test_concurrent_pause_resume():
    """Multiple threads pausing/resuming should not corrupt state."""
    errors = []

    def pause_and_resume():
        try:
            for _ in range(100):
                app_state.pause_notifications()
            for _ in range(100):
                app_state.resume_notifications()
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=pause_and_resume) for _ in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert errors == []
    assert app_state.is_notifications_paused() is False
