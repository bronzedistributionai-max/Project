"""F-004 (audit fix): backup restore must claim the import slot atomically.

═══ WHY THIS TEST EXISTS ════════════════════════════════════════════════
Pre-fix, ``ui/settings_window._on_restore_backup`` called
``app_state.set_import_active(True)`` unconditionally. ``set_import_active``
is a forced setter — it returns no value and raises no exception even
when an Excel import worker is ALREADY holding the flag. The restore
worker would then run ``database.close_all()`` followed by
``os.replace(backup, app.db)`` while the import worker was mid-write
to the same file. Result classes ranged from "import fails with a
cryptic OSError" through "WAL replays into a half-replaced DB" up to
full database corruption.

The matching cleanup was just as wrong: the restore's
``set_import_active(False)`` cleared the flag the import worker had
set. After restore finished, the import worker's own finally block
also called ``set_import_active(False)``, but the flag was ALREADY
False — completing the test-and-set race that lets two operations
believe they hold an exclusive slot.

Post-fix invariant:
  * The restore code path uses ``try_acquire_import_slot()`` —
    atomic test-and-set. Returns False when an import (or another
    restore) is already running; the restore aborts BEFORE touching
    the scheduler or the DB file.
  * Cleanup uses ``release_import_slot()`` — idempotent + paired
    with try_acquire so it cannot clear a slot a concurrent
    operation still holds.
  * If ``scheduler.stop()`` raises after the slot was claimed, the
    slot is released so the system isn't left half-stopped with the
    import slot blocked.

This test exercises the test-and-set path WITHOUT instantiating a
real QDialog (the GUI surface is heavy + GUI-thread-bound). It calls
the same app_state primitives the restore + import code paths use,
proves the race is closed at the primitive level, and asserts the
specific failure-mode invariants the audit captured.
"""

from __future__ import annotations

import threading

import pytest

from utils import app_state


@pytest.fixture
def fresh_slot():
    """Reset app_state.set_import_active(False) before/after each test."""
    app_state.set_import_active(False)
    yield
    app_state.set_import_active(False)


# ─────────────────────────────────────────────────────────────────────
# Primitive — try_acquire_import_slot is the building block both the
# import worker and the F-004 restore fix rely on.
# ─────────────────────────────────────────────────────────────────────


def test_F004_try_acquire_then_acquire_again_returns_false(fresh_slot):
    """Pre-fix this race was reachable: thread A and thread B both saw
    is_import_active()==False, both set_import_active(True), both
    proceeded thinking they were exclusive. The atomic helper closes
    that window — a second acquire MUST return False without flipping
    the flag back."""
    assert app_state.try_acquire_import_slot() is True, (
        "first acquire should succeed on a fresh slot"
    )
    assert app_state.try_acquire_import_slot() is False, (
        "F-004 REGRESSION: a second concurrent acquire returned True — "
        "two callers now both think they own the import slot."
    )
    # And is_import_active reflects the held state.
    assert app_state.is_import_active() is True


def test_F004_release_after_double_acquire_keeps_slot_consistent(fresh_slot):
    """release_import_slot is idempotent; calling it twice does NOT
    underflow into a state where the next try_acquire returns False
    while is_import_active reports False."""
    app_state.try_acquire_import_slot()
    app_state.release_import_slot()
    app_state.release_import_slot()  # idempotent
    assert app_state.is_import_active() is False
    # Slot is free again for a fresh acquirer.
    assert app_state.try_acquire_import_slot() is True


def test_F004_restore_simulation_aborts_when_import_holds_slot(fresh_slot):
    """Mirrors the F-004 restore-while-import scenario at the primitive
    level. The 'import worker' acquires the slot; the 'restore code'
    then tries to claim it and MUST return False without touching the
    flag. Pre-fix the restore used set_import_active(True), which would
    have set the flag a second time and proceeded to corrupt the DB."""
    # Step 1 — simulate an Excel import worker holding the slot.
    import_acquired = app_state.try_acquire_import_slot()
    assert import_acquired is True

    # Step 2 — the F-004 fix path attempts to claim the slot. MUST fail.
    restore_acquired = app_state.try_acquire_import_slot()
    assert restore_acquired is False, (
        "F-004 REGRESSION: restore claimed the slot while an Excel "
        "import was running — the two operations would now race the "
        "same DB file via close_all + os.replace."
    )

    # Step 3 — slot stays in the state the import worker established.
    assert app_state.is_import_active() is True

    # Step 4 — when the import worker finishes and releases, a fresh
    # restore can now claim the slot cleanly. This proves the abort
    # path didn't leak any state.
    app_state.release_import_slot()
    assert app_state.is_import_active() is False
    assert app_state.try_acquire_import_slot() is True
    app_state.release_import_slot()


def test_F004_concurrent_acquirers_under_real_threads(fresh_slot):
    """Stress the atomic test-and-set under real threads. Of N
    concurrent try_acquires, EXACTLY ONE must return True. Pre-fix
    set_import_active had no test-and-set semantics so multiple
    threads could each believe they had exclusive ownership."""
    N = 32
    results: list[bool] = []
    barrier = threading.Barrier(N)
    lock = threading.Lock()

    def worker():
        barrier.wait()  # all threads start at the same moment
        got = app_state.try_acquire_import_slot()
        with lock:
            results.append(got)

    threads = [threading.Thread(target=worker, name=f"f004-{i}") for i in range(N)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=5)

    successes = sum(1 for r in results if r)
    assert successes == 1, (
        f"F-004 REGRESSION: {successes} threads claimed the import slot "
        f"out of {N} (expected exactly 1). The atomic test-and-set "
        f"primitive has been broken; the restore-vs-import race is "
        f"reachable again."
    )

    app_state.release_import_slot()


def test_F004_restore_path_uses_try_acquire_not_unconditional_set():
    """Source-level guard: settings_window._on_restore_backup MUST call
    try_acquire_import_slot, NOT set_import_active(True). If a future
    refactor swaps it back to the unsafe primitive, this test trips
    immediately at code-grep level and surfaces the regression BEFORE
    runtime corruption occurs."""
    from pathlib import Path
    src = (
        Path(__file__).resolve().parent.parent / "ui" / "settings_window.py"
    ).read_text(encoding="utf-8")
    # The restore handler is _on_restore_backup. We require the new
    # atomic primitive to appear inside its body.
    handler_start = src.find("def _on_restore_backup(self)")
    assert handler_start != -1, "could not locate restore handler in settings_window.py"
    # The handler is ~350 lines long because it constructs the dialog
    # inline and embeds the QThread subclass. Slice generously to
    # cover both the slot-claim and the cleanup paths regardless of
    # future formatting churn.
    handler_body = src[handler_start: handler_start + 20000]
    assert "try_acquire_import_slot" in handler_body, (
        "F-004 REGRESSION: the restore handler no longer calls "
        "try_acquire_import_slot. The atomic primitive must be the "
        "first import_active touch in the restore flow."
    )
    # Belt-and-braces: the unsafe legacy call must NOT appear as
    # executable code in the handler body. The string can still
    # legitimately appear inside a comment / docstring (the F-004
    # rationale references it by name), so we strip Python comments
    # before the check. Anything matching ``app_state.set_import_active(True)``
    # outside a comment is the exact pre-fix call that ships the bug.
    import re as _re
    code_only = _re.sub(r"#[^\n]*", "", handler_body)
    assert "app_state.set_import_active(True)" not in code_only, (
        "F-004 REGRESSION: the restore handler still contains "
        "app_state.set_import_active(True) — that's the unconditional "
        "setter the audit caught. Use try_acquire_import_slot instead."
    )
    # Cleanup must use release_import_slot (idempotent + paired).
    assert "release_import_slot" in handler_body, (
        "F-004 REGRESSION: the restore handler does not release the "
        "slot via release_import_slot. Cleanup must call the matching "
        "release primitive, not set_import_active(False), so a "
        "concurrent import's slot is not silently cleared."
    )
